"""SP-61: Qualitätsprüflauf über die echten, in der App gespeicherten Portraits (Q15).

Zweck: Prüfen, ob die fertigen Vorlagen (``data/jobs/<id>/cutout.png``) einheitlich sind – gleicher Bildausschnitt,
saubere Freistellung –, und Ausreißer sowie Unterschiede zwischen Freistellungsmodellen sichtbar machen
(z. B. BiRefNet vs. isnet seit SP-90).

Eingabe: SQLite-DB (nur lesend geöffnet, ``mode=ro``) + Job-Ordner. Es werden nur Portraits aus der Tabelle
``portraits`` geprüft (ADR-009), keine verwaisten Ordner.
Ausgabe: ``report.json``, ``report.md`` und ``sheet.jpg`` (Kontaktbogen) im Zielordner – gedacht für
``data/qa/real/`` (gitignored). Nichts wird an externe Dienste geschickt, nichts in der App verändert.

Datenschutz: Bericht nennt nur Portrait-ID, Bereich und Status – keine Namen. Der Kontaktbogen zeigt Gesichter und
bleibt deshalb lokal in ``data/``.

Ethik: Alle Kennzahlen sind Geometrie (Landmarken, Alpha-Maske). Es gibt bewusst KEINE Kennzahl zu Hautfarbe
oder Gesichtshelligkeit – der Prüflauf soll nie dazu verleiten, Hauttöne anzugleichen (CLAUDE.md).

Grenzen: Die Schwellen (``LIMITS``) sind Richtwerte aus Korpus/Testbildern; ein Befund heißt „ansehen“, nicht „falsch“.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from .pipeline import detect, eyes

# Richtwerte für Befunde. Abweichungen relativ zum Zielrahmen (config.eye_center_x/y, eye_distance).
LIMITS = {
    "eye_pos": 0.02,        # Augenmitte weicht > 2 % der Bildbreite/-höhe ab
    "eye_dist": 0.08,       # Augenabstand weicht > 8 % vom Soll ab
    "roll_deg": 3.0,        # Augenlinie schief
    "top_margin": 0.02,     # weniger als 2 % Luft über dem Kopf -> angeschnitten
    "hole_frac": 0.002,     # Löcher in der Person (z. B. Hemd/Haare als Hintergrund erkannt)
    "island_frac": 0.001,   # abgetrennte Flecken neben der Person
    "soft_frac": 0.12,      # Anteil halbtransparenter Pixel an der Person (verwaschene Kante / Schleier)
    "eyes_open": 64.0,      # SP-53: EyesOpen (OFIQ, 0..100) darunter -> „Augen geschlossen“ (wie config.eyes_open_min)
}

FINDING_TEXT = {
    "no_face": "Kein Gesicht in der Vorlage erkennbar",
    "misaligned": "Augen nicht an der Sollposition (Bildausschnitt uneinheitlich)",
    "scale": "Kopfgröße weicht vom Soll ab",
    "tilted": "Kopf schief",
    "head_cropped": "Kopf oben angeschnitten",
    "mask_holes": "Löcher in der Freistellung",
    "mask_islands": "Flecken neben der Person",
    "soft_edge": "Viele halbtransparente Pixel (Kante verwaschen)",
    "eyes_closed": "Augen wirken geschlossen",
}


def _hard(alpha: np.ndarray) -> np.ndarray:
    return (alpha > 127).astype(np.uint8)


def mask_metrics(alpha: np.ndarray) -> dict:
    """Kennzahlen der Alpha-Maske (0..255). Reine Geometrie."""
    h, w = alpha.shape
    hard = _hard(alpha)
    fg = int(hard.sum())
    if fg == 0:
        return {"fg_frac": 0.0, "hole_frac": 0.0, "island_frac": 0.0, "soft_frac": 0.0, "top_margin": 1.0}
    # Inseln: alles außer der größten zusammenhängenden Fläche
    n, labels, stats, _ = cv2.connectedComponentsWithStats(hard, connectivity=8)
    areas = stats[1:, cv2.CC_STAT_AREA]
    biggest = 1 + int(np.argmax(areas))
    island = int(areas.sum() - areas[biggest - 1])
    person = (labels == biggest).astype(np.uint8)
    # Löcher: Hintergrund-Pixel, die vom Bildrand aus nicht erreichbar sind (rundum von der Person umschlossen).
    # Der untere Rand gehört bei Kopf-Schulter-Bildern zur Person -> Flutfüllung über einen 1-px-Rahmen.
    bgm = np.pad(1 - person, 1, constant_values=1)
    ff = bgm.copy()
    cv2.floodFill(ff, np.zeros((h + 4, w + 4), np.uint8), (0, 0), 2)
    holes = int((ff[1:-1, 1:-1] == 1).sum())
    soft = int(((alpha > 16) & (alpha < 240)).sum())
    rows = np.flatnonzero(person.any(axis=1))
    return {"fg_frac": round(fg / (h * w), 4), "hole_frac": round(holes / fg, 5),
            "island_frac": round(island / fg, 5), "soft_frac": round(soft / fg, 4),
            "top_margin": round(float(rows[0]) / h, 4)}


def face_metrics(rgba: np.ndarray, cfg) -> dict | None:
    """Lage der Augen im fertigen Rahmen relativ zum Soll. None, wenn kein Gesicht erkennbar."""
    h, w = rgba.shape[:2]
    a = rgba[..., 3:4].astype(np.float32) / 255
    # Auf neutrales Grau legen: YuNet braucht ein deckendes RGB-Bild
    rgb = np.ascontiguousarray((rgba[..., :3] * a + 128 * (1 - a)).astype(np.uint8))
    try:
        f = detect.detect_face(rgb, cfg.models_dir / cfg.yunet_model, cfg.face_score_threshold)
    except detect.NoFaceError:
        return None
    cx, cy = f.eye_center
    return {"eye_dx": round(float(cx) / w - cfg.eye_center_x, 4), "eye_dy": round(float(cy) / h - cfg.eye_center_y, 4),
            "eye_dist_rel": round(f.eye_distance / w / cfg.eye_distance - 1, 4), "roll_deg": round(f.roll_deg, 2),
            "n_faces": f.n_faces,
            # SP-53: Lidöffnung (Geometrie der Landmarken, keine Farbkennzahl); None, wenn das Modell fehlt
            "eyes_open": eyes.eyes_open(rgb, f, cfg.models_dir / cfg.adnet_model)}


def findings(m: dict) -> list[str]:
    """Befund-Codes aus den Kennzahlen (siehe FINDING_TEXT)."""
    out = []
    face = m.get("face")
    if face is None:
        out.append("no_face")
    else:
        if max(abs(face["eye_dx"]), abs(face["eye_dy"])) > LIMITS["eye_pos"]:
            out.append("misaligned")
        if abs(face["eye_dist_rel"]) > LIMITS["eye_dist"]:
            out.append("scale")
        if abs(face["roll_deg"]) > LIMITS["roll_deg"]:
            out.append("tilted")
        if face.get("eyes_open") is not None and face["eyes_open"] < LIMITS["eyes_open"]:
            out.append("eyes_closed")
    mk = m["mask"]
    if mk["top_margin"] < LIMITS["top_margin"]:
        out.append("head_cropped")
    if mk["hole_frac"] > LIMITS["hole_frac"]:
        out.append("mask_holes")
    if mk["island_frac"] > LIMITS["island_frac"]:
        out.append("mask_islands")
    if mk["soft_frac"] > LIMITS["soft_frac"]:
        out.append("soft_edge")
    return out


def check_cutout(rgba: np.ndarray, cfg) -> dict:
    m = {"mask": mask_metrics(rgba[..., 3]), "face": face_metrics(rgba, cfg)}
    m["findings"] = findings(m)
    return m


def _portraits(db: Path) -> list[dict]:
    # Nur lesend öffnen: der Prüflauf darf die App-Daten nie verändern
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT id, grp, status, created FROM portraits ORDER BY created").fetchall()
    finally:
        con.close()
    return [dict(r) for r in rows]


def run(db: Path, jobs_dir: Path, out_dir: Path, cfg) -> dict:
    """Prüft alle Portraits und schreibt report.json, report.md, sheet.jpg nach ``out_dir``. Gibt den Bericht zurück."""
    items = []
    for p in _portraits(db):
        f = jobs_dir / p["id"] / "cutout.png"
        if not f.is_file():
            items.append({**p, "missing": True, "findings": ["missing"]})
            continue
        rgba = np.asarray(Image.open(f).convert("RGBA"))
        meta = {}
        try:
            meta = json.loads((jobs_dir / p["id"] / "meta.json").read_text())
        except (OSError, ValueError):
            pass
        items.append({**p, "seg_model": meta.get("seg_model", "?"), "pipeline_warnings": meta.get("warnings", []),
                      **check_cutout(rgba, cfg)})
    report = {"n": len(items), "limits": LIMITS, "by_model": _by_model(items),
              "with_findings": sum(1 for i in items if i["findings"]), "items": items}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    (out_dir / "report.md").write_text(_markdown(report))
    _sheet(items, jobs_dir, out_dir / "sheet.jpg", cfg.eye_center_y)
    return report


def _by_model(items: list[dict]) -> dict:
    """Mittelwerte je Freistellungsmodell – Vergleich BiRefNet vs. isnet auf echten Fotos (Q22)."""
    groups: dict[str, list[dict]] = {}
    for i in items:
        if "mask" in i:
            groups.setdefault(i["seg_model"], []).append(i["mask"])
    return {k: {"n": len(v), **{f: round(float(np.mean([m[f] for m in v])), 5)
                                for f in ("soft_frac", "hole_frac", "island_frac")}} for k, v in groups.items()}


def _markdown(r: dict) -> str:
    lines = ["# Qualitätsprüflauf echte Portraits (SP-61)", "",
             f"{r['n']} Portraits geprüft, {r['with_findings']} mit Befund. Nur lokal – enthält keine Namen.", "",
             "## Je Freistellungsmodell (Mittelwerte)", "", "| Modell | n | halbtransparent | Löcher | Flecken |",
             "|---|---|---|---|---|"]
    for k, v in r["by_model"].items():
        lines.append(f"| {k} | {v['n']} | {v['soft_frac']:.3f} | {v['hole_frac']:.4f} | {v['island_frac']:.4f} |")
    lines += ["", "## Befunde", "", "| ID | Bereich | Status | Modell | Befunde |", "|---|---|---|---|---|"]
    for i in r["items"]:
        txt = "; ".join(FINDING_TEXT.get(c, c) for c in i["findings"]) or "–"
        lines.append(f"| {i['id']} | {i['grp'] or '–'} | {i['status']} | {i.get('seg_model', '?')} | {txt} |")
    return "\n".join(lines) + "\n"


def _sheet(items: list[dict], jobs_dir: Path, path: Path, eye_y: float, tw: int = 160, th: int = 200) -> None:
    """Kontaktbogen: Vorlage auf Grau, Soll-Augenlinie als Hilfslinie, roter Rahmen bei Befund."""
    tiles = []
    for i in items:
        f = jobs_dir / i["id"] / "cutout.png"
        if not f.is_file():
            continue
        im = Image.open(f).convert("RGBA").resize((tw, th))
        base = Image.new("RGB", (tw, th), (128, 128, 128))
        base.paste(im, mask=im)
        d = ImageDraw.Draw(base)
        d.line([(0, int(th * eye_y)), (tw, int(th * eye_y))], fill=(0, 200, 255))
        if i["findings"]:
            d.rectangle([0, 0, tw - 1, th - 1], outline=(230, 30, 30), width=3)
        d.text((4, th - 14), i["id"][:8], fill=(255, 255, 0))
        tiles.append(base)
    if not tiles:
        return
    cols = min(6, len(tiles))
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (tw * cols, th * rows), "black")
    for k, t in enumerate(tiles):
        sheet.paste(t, (tw * (k % cols), th * (k // cols)))
    sheet.save(path, quality=85)
