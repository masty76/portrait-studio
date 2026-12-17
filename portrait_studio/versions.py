"""SP-65/SP-67: Master und Versionen (ADR-027, ADR-028).

Master = bereinigte, freigestellte Vorlage eines Portraits (``cutout.png`` + optional ``adjust.json``): ausgerichtet,
Belichtung/Weißabgleich normalisiert. Versionen ohne KI (Format, Größe, DPI, Hintergrund, Retusche) berechnet
``render.py`` beim Abruf – sie sind immer aktuell.

KI-Versionen werden aus dem Master mit dem aktuellen Standard-Hintergrund erzeugt und gespeichert. Seit 1.3 gibt es
je Bild bis zu ZWEI, unabhängig voneinander (ADR-028):

- ``ai``       – KI-Veredelung (Licht, Schärfe; Kleidung bleibt) -> ``enhanced.jpg``
- ``clothing`` – zusätzlich vereinheitlichte Kleidung            -> ``clothing.jpg`` (nur ausdrücklich, ADR-022)
- SP-79 (ADR-034): je weiterem Kleidungsstil ``clothing-<id>`` -> ``clothing-<id>.jpg`` (clothing_styles.py)

Reihenfolge (2026-12-14, ADR-030): IMMER zuerst die Veredelung aus dem Master; die Kleidungs-Version entsteht
nur, wenn es die Veredelung gibt, und zwar AUS ihr (Prompt nur noch die Kleidungsvorgabe). ``basis.source`` merkt sich,
aus welcher Veredelung (Zeitstempel) sie stammt – wird die Veredelung neu erzeugt oder entfernt, ist sie veraltet.

``meta.json`` -> ``ai_versions`` = {variante: {basis, generated, label?}}. ``basis`` (Hintergrund, Prompt-Prüfsumme)
zeigt, ob die Version veraltet ist. Ältere Ordner (eine KI-Version in ``enhanced.jpg`` + ``ai_basis``/``ai_options``)
stellt ``migrate`` einmalig um (idempotent).

Hintergrund wechseln ohne KI (2026-12-13): ``make_cutout`` stellt jede KI-Version einmalig LOKAL frei
(gleiches Freistellungsmodell wie bei der Aufnahme) -> ``*_cutout.png``. render.py setzt die KI-Person damit auf jeden
anderen Hintergrund; ein neuer Standard-Hintergrund macht KI-Versionen deshalb nicht mehr „veraltet“.

Eingabe/Ausgabe: Job-Ordner + Konfiguration; schreibt nur die KI-Dateien (+ Freistellung) und ``meta.json``.
Grenzen: KI-Aufruf über ``pipeline.enhance_openai`` (Netz, Kosten); Fehler werden gemeldet, der Master und eine
bestehende Version bleiben unberührt. Hautton/Identität: der Prompt verbietet Änderungen daran.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import numpy as np

from .pipeline import compose
from .pipeline.io import encode_image
from .render import VARIANT_FILES, cutout_file, is_variant, load_rgba, variant_file

VARIANTS = tuple(VARIANT_FILES)          # ("ai", "clothing") – feste Grundvarianten; SP-79: dazu clothing-<stil>
LABELS = {"ai": "KI-Veredelung", "clothing": "Kleidung"}


def is_clothing(variant: str) -> bool:
    """Kleidungs-Version (clothing = Stil „standard“, clothing-<id> = weitere Stile, SP-79)."""
    return variant != "ai" and is_variant(variant)


def _ordered(keys) -> list[str]:
    """Gültige Varianten, Veredelung zuerst (Kleidung baut darauf auf, ADR-030), dann Kleidung alphabetisch."""
    return sorted((k for k in keys if is_variant(k)), key=lambda v: (v != "ai", v != "clothing", v))


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(" ".join((prompt or "").split()).encode()).hexdigest()[:16]


def basis(background: str, prompt: str) -> dict:
    """Grundlage einer KI-Version: daraus wird „veraltet“ abgeleitet."""
    return {"background": background, "prompt": prompt_hash(prompt)}


def _write_meta(job_dir: Path, meta: dict) -> None:
    meta["ai_enhanced"] = bool(meta.get("ai_versions"))
    meta["ai_options"] = [v for v in _ordered(meta.get("ai_versions") or {}) if v != "ai"]
    (job_dir / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))


def migrate(job_dir: Path) -> dict:
    """Alt -> neu (eine KI-Version in enhanced.jpg, ``ai_basis``/``ai_options``) und Meta zurückgeben. Idempotent."""
    try:
        meta = json.loads((job_dir / "meta.json").read_text())
    except (OSError, ValueError):
        return {}
    if "ai_versions" in meta:
        return meta
    out: dict = {}
    old = meta.pop("ai_basis", None)
    generated = meta.pop("ai_generated", None) or meta.get("created")
    enhanced = job_dir / VARIANT_FILES["ai"]
    if enhanced.exists():
        variant = "clothing" if "clothing" in (meta.get("ai_options") or []) else "ai"
        if variant == "clothing":
            enhanced.replace(job_dir / VARIANT_FILES["clothing"])
        entry: dict = {"basis": {k: old[k] for k in ("background", "prompt") if k in old} if old else None,
                       "generated": generated}
        if old and old.get("clothing_label"):
            entry["label"] = old["clothing_label"]
        out[variant] = entry
    meta["ai_versions"] = out
    _write_meta(job_dir, meta)
    return meta


def migrate_all(jobs_dir: Path) -> int:
    """Beim Start: alle Ordner umstellen. Gibt die Anzahl der Ordner mit KI-Version zurück."""
    if not jobs_dir.is_dir():
        return 0
    return sum(bool(migrate(d).get("ai_versions")) for d in jobs_dir.iterdir() if (d / "meta.json").exists())


def read_meta(job_dir: Path) -> dict:
    return migrate(job_dir)


def present(job_dir: Path) -> list[str]:
    """Vorhandene KI-Varianten (Datei existiert), Veredelung zuerst."""
    meta = read_meta(job_dir)
    return [v for v in _ordered(meta.get("ai_versions") or {}) if (job_dir / variant_file(v)).exists()]


def clothing_labels(meta: dict, labels: dict[str, str]) -> list[dict]:
    """SP-79: alle Kleidungs-Versionen eines Bildes mit Galerie-Label (gemerktes Label, sonst Stil-Bezeichnung)."""
    out = []
    for v in _ordered(meta.get("ai_versions") or {}):
        if v == "ai":
            continue
        entry = meta["ai_versions"][v] or {}
        out.append({"variant": v, "label": entry.get("label") or labels.get(v) or "Kleidung"})
    return out


def clothing_label(meta: dict, fallback: str) -> str | None:
    """Galerie-Label der Kleidungs-Version: das bei der Erzeugung gemerkte Label, sonst ``fallback``; None ohne."""
    entry = (meta.get("ai_versions") or {}).get("clothing")
    if entry is None:
        return None
    return entry.get("label") or fallback or "Kleidung"


def state(job_dir: Path, variant: str, current: dict) -> dict | None:
    """None ohne diese Version, sonst {outdated, reasons, created, label}. ``current`` = basis() mit dem heutigen
    Stand (Hintergrund, Prompt der Gruppe [+ Kleidungsvorgabe bei ``clothing``])."""
    meta = read_meta(job_dir)
    entry = (meta.get("ai_versions") or {}).get(variant)
    if entry is None or not is_variant(variant) or not (job_dir / variant_file(variant)).exists():
        return None
    old = entry.get("basis")
    reasons = []
    if old is None:
        # Vor 1.1 erzeugt: nur der Hintergrund der Aufnahme ist bekannt
        if meta.get("background") and meta["background"] != current["background"]:
            reasons.append("Standard-Hintergrund geändert")
        else:
            reasons.append("Grundlage unbekannt (vor Version 1.1 erzeugt)")
    else:
        # Hintergrund zählt nur, solange die KI-Version noch nicht freigestellt ist (danach wird er beim Abruf getauscht)
        if old.get("background") != current["background"] and not (job_dir / cutout_file(variant)).exists():
            reasons.append("Standard-Hintergrund geändert")
        if is_clothing(variant):
            ai = (meta.get("ai_versions") or {}).get("ai")
            if ai is None or not (job_dir / VARIANT_FILES["ai"]).exists():
                reasons.append("KI-Veredelung fehlt")
            elif "source" not in old:
                reasons.append("noch aus dem Master erzeugt – neu aus der KI-Veredelung erzeugen")
            elif old["source"] != ai.get("generated"):
                reasons.append("KI-Veredelung wurde neu erzeugt")
        if old.get("prompt") != current["prompt"] and "noch aus dem Master erzeugt" not in " ".join(reasons):
            reasons.append("Kleidungsvorgabe bzw. KI-Anweisung geändert" if is_clothing(variant)
                           else "KI-Anweisung geändert")
    return {"outdated": bool(reasons), "reasons": reasons, "created": entry.get("generated"),
            "label": entry.get("label")}


class NeedsEnhancement(ValueError):
    """Kleidungs-Version ohne vorhandene KI-Veredelung angefordert (ADR-030)."""


NEEDS_AI = "Zuerst die KI-Veredelung erzeugen – die Kleidungs-Version baut darauf auf."


def master_rgb(job_dir: Path, bg_name: str, backgrounds_dir: Path) -> np.ndarray:
    """Master auf Hintergrund, volles Format, OHNE Nachjustierung (die wendet render.py später auf die KI-Version
    genauso an wie auf den Master – sonst würde sie doppelt wirken)."""
    rgba = load_rgba(job_dir / "cutout.png")
    h, w = rgba.shape[:2]
    bg = compose.render_background(bg_name, w, h, backgrounds_dir)
    if bg is None:
        raise ValueError("KI-Versionen brauchen einen Hintergrund (Standard-Hintergrund ist transparent).")
    return compose.composite(rgba[..., :3], rgba[..., 3], bg)


def enhanced_rgb(job_dir: Path, bg_name: str, backgrounds_dir: Path) -> np.ndarray:
    """Grundlage der Kleidungs-Version: die KI-Veredelung auf dem Hintergrund ``bg_name`` (ohne Nachjustierung).
    Liegt sie auf einem anderen Hintergrund und ist freigestellt, wird die Person lokal umgesetzt (ADR-029)."""
    import cv2
    meta = read_meta(job_dir)
    src = job_dir / VARIANT_FILES["ai"]
    if "ai" not in (meta.get("ai_versions") or {}) or not src.exists():
        raise NeedsEnhancement(NEEDS_AI)
    baked = ((meta["ai_versions"]["ai"].get("basis") or {}).get("background")) or meta.get("background")
    cut = job_dir / cutout_file("ai")
    if baked != bg_name and cut.exists():
        rgba = load_rgba(cut)
        h, w = rgba.shape[:2]
        bg = compose.render_background(bg_name, w, h, backgrounds_dir)
        if bg is not None:
            return compose.composite(rgba[..., :3], rgba[..., 3], bg)
    return cv2.cvtColor(cv2.imread(str(src)), cv2.COLOR_BGR2RGB)


def source_rgb(job_dir: Path, variant: str, bg_name: str, backgrounds_dir: Path) -> np.ndarray:
    """Eingabebild für die KI: Master für die Veredelung, die Veredelung für die Kleidungs-Version (ADR-030)."""
    if is_clothing(variant):
        return enhanced_rgb(job_dir, bg_name, backgrounds_dir)
    return master_rgb(job_dir, bg_name, backgrounds_dir)


def store(job_dir: Path, variant: str, image: np.ndarray, bg_name: str, prompt: str, label: str = "") -> None:
    """KI-Bild einer Variante atomar speichern und in meta.json vermerken (auch beim Hochladen benutzt)."""
    if not is_variant(variant):
        raise ValueError("Variante muss ai, clothing oder clothing-<stil> sein")
    tmp = job_dir / (variant_file(variant) + ".tmp")
    tmp.write_bytes(encode_image(np.ascontiguousarray(image), "JPEG", quality=95, ai_edited=True))
    tmp.replace(job_dir / variant_file(variant))  # atomar: Abrufe sehen nie eine halbe Datei
    (job_dir / cutout_file(variant)).unlink(missing_ok=True)  # alte Freistellung passt nicht mehr
    meta = read_meta(job_dir)
    entry: dict = {"basis": basis(bg_name, prompt), "generated": time.time()}
    if is_clothing(variant):
        if label:
            entry["label"] = label
        # aus welcher Veredelung erzeugt (ADR-030)
        entry["basis"]["source"] = ((meta.get("ai_versions") or {}).get("ai") or {}).get("generated")
    meta.setdefault("ai_versions", {})[variant] = entry
    _write_meta(job_dir, meta)


def regenerate(job_dir: Path, variant: str, bg_name: str, backgrounds_dir: Path, cfg, prompt: str,
               enhance_fn=None, label: str = "", send_prompt: str | None = None,
               refs: list[bytes] | None = None) -> dict:
    """Eine KI-Variante neu erzeugen – Veredelung aus dem Master, Kleidung aus der Veredelung (ADR-030).
    Rückgabe: usage-Dict für ai_usage (ok/error/Tokens). Wirft bei KI-Fehlern NICHT – Master und bisherige Version
    bleiben (Aufrufer meldet den Fehler). Ohne Veredelung wirft die Kleidungs-Variante ``NeedsEnhancement``.
    SP-76: ``prompt`` ist der Stand für „veraltet“ (bei Vorgabebildern inkl. Bild-Fingerabdruck), ``send_prompt``
    der Text an die KI (Standard = prompt), ``refs`` die Vorgabebilder."""
    from .pipeline import ai_provider
    if enhance_fn is None:
        enhance_fn = ai_provider.enhance_fn(cfg)   # SP-77: OpenAI oder lokale KI
    rgb = source_rgb(job_dir, variant, bg_name, backgrounds_dir)
    usage: dict = {"model": ai_provider.model_name(cfg)}
    try:
        extra = {"refs": refs} if refs else {}   # Test-Attrappen ohne refs-Parameter bleiben gültig
        out = enhance_fn(rgb, cfg.openai_api_key, cfg.openai_image_model, send_prompt or prompt, usage_out=usage, **extra)
    except Exception as exc:  # noqa: BLE001 – externer Dienst: jeder Fehler wird gemeldet, nichts überschrieben
        usage.update(ok=False, error=str(exc)[:300])
        return usage
    usage["ok"] = True
    store(job_dir, variant, out, bg_name, prompt, label)
    return usage


def remove(job_dir: Path, variant: str) -> None:
    """Eine KI-Variante verwerfen – die anderen bleiben; ohne KI-Version gilt wieder der Master."""
    (job_dir / variant_file(variant)).unlink(missing_ok=True)
    (job_dir / cutout_file(variant)).unlink(missing_ok=True)
    meta = read_meta(job_dir)
    (meta.get("ai_versions") or {}).pop(variant, None)
    _write_meta(job_dir, meta)


def make_cutout(job_dir: Path, variant: str, seg_model: str, refine_eps: float | None = None, seg_fn=None) -> bool:
    """KI-Version lokal freistellen (Maske + Kantenverfeinerung + Farbsaum entfernen) -> ``*_cutout.png`` (RGBA).
    Gleiches Vorgehen wie die Pipeline (ADR-004/SP-07). Schwere Modelle laufen über segment._HEAVY_LOCK nacheinander.
    Gibt False zurück, wenn die KI-Version fehlt."""
    import cv2

    from .pipeline import matting, segment
    src = job_dir / variant_file(variant)
    if not src.exists():
        return False
    rgb = cv2.cvtColor(cv2.imread(str(src)), cv2.COLOR_BGR2RGB)
    alpha = (seg_fn or segment.person_mask)(rgb, seg_model)
    if refine_eps:
        alpha = matting.refine_alpha(rgb, alpha, eps=refine_eps)
    fg = matting.estimate_foreground(rgb, alpha)
    tmp = job_dir / (cutout_file(variant) + ".tmp")
    tmp.write_bytes(encode_image(np.dstack([fg, alpha]).astype(np.uint8), "PNG"))
    if not src.exists():          # währenddessen entfernt -> verwerfen
        tmp.unlink(missing_ok=True)
        return False
    tmp.replace(job_dir / cutout_file(variant))
    return True


def missing_cutouts(jobs_dir: Path) -> list[tuple[Path, str]]:
    """(Ordner, Variante) aller KI-Versionen ohne Freistellung – für die Nacharbeit nach dem Start."""
    if not jobs_dir.is_dir():
        return []
    return [(d, v) for d in sorted(jobs_dir.iterdir()) if (d / "meta.json").exists()
            for v in present(d) if not (d / cutout_file(v)).exists()]
