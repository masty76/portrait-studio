"""SP-20/SP-31: Portraits beim Abruf/Export aus der gespeicherten Vorlage erzeugen (ADR-010).

Gespeichert wird pro Portrait nur die freigestellte Vorlage ``cutout.png`` (RGBA, ausgerichtet auf den 4:5-Master,
Weißabgleich/Belichtung schon normalisiert). Hintergrund, Seitenverhältnis und Dateityp werden erst hier gewählt –
so kann man später mit neuen Hintergründen/Formaten exportieren, ohne neu zu fotografieren.

Ausnahme KI-Veredelung (OpenAI): sie arbeitet auf dem fertigen Bild (siehe enhance_openai) und lässt sich nicht von
der Person trennen. Dafür liegt ``enhanced.jpg`` im Ordner; mit ihr bleibt der Hintergrund der Aufnahme fest
(``render`` nutzt sie für jpg/png, die Vorlage nur für ``cutout``). Mit ``ai=False`` (SP-11) wird auch bei
veredelten Portraits die unveränderte Vorlage verwendet – das Original ohne KI bleibt so immer abrufbar.

Retusche-Typ (SP-20/SP-22): ``retouch='light'`` wendet ``pipeline.retouch`` beim Rendern auf die Vorlage an
(Gesicht wird dazu in der Vorlage neu erkannt, ~0.3 s). Die Vorlage selbst bleibt unverändert, also ist die Retusche
pro Ausgabeprofil wählbar und jederzeit umkehrbar. Auf KI-veredelte Bilder wird sie nicht zusätzlich angewendet.

Ein-/Ausgabe: reine Funktionen auf Arrays/Pfaden -> (Bytes, MIME-Typ). Keine DB, kein HTTP.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import cv2
import numpy as np

from .pipeline import compose, detect
from .pipeline import retouch as retouch_mod
from .pipeline.io import encode_image

# Q2: 4:5 Standard, Ableitungen 1:1 und 2:3 (Breite:Höhe)
FORMATS: dict[str, tuple[int, int]] = {"4:5": (4, 5), "1:1": (1, 1), "2:3": (2, 3)}
TYPES = {"jpg": "image/jpeg", "png": "image/png", "cutout": "image/png"}
# Augenhöhe im zugeschnittenen Bild, wenn oben/unten beschnitten wird (1:1): etwas tiefer als im 4:5-Master,
# damit über dem Kopf Luft bleibt und die Schultern nicht ganz verschwinden.
EYE_Y_SQUARE = 0.42
MAX_THUMB = 600
# SP-67 (ADR-028): gespeicherte KI-Versionen je Bild. Ohne ausdrückliche Wahl gilt eine Kleidungs-Version (sie wurde
# bewusst bestellt), sonst die Veredelung, sonst der Master. SP-79: je Kleidungsstil eine Version (``clothing`` =
# Stil „standard“, ``clothing-<id>`` = weitere Stile, clothing_styles.py).
VARIANT_FILES = {"ai": "enhanced.jpg", "clothing": "clothing.jpg"}   # feste Namen (ältere Aufrufer/Tests)
VARIANT_ORDER = ("clothing", "ai")
# Freigestellte KI-Versionen (RGBA, lokal aus der KI-Version berechnet, versions.make_cutout): damit wirkt ein anderer
# Hintergrund sofort auch auf KI-Bilder, ohne neuen KI-Aufruf (2026-12-13).
CUTOUT_FILES = {"ai": "enhanced_cutout.png", "clothing": "clothing_cutout.png"}
_CLOTHING = re.compile(r"^clothing(?:-[a-z0-9]{1,20})?$")


def is_variant(variant: str) -> bool:
    """Gültiger Schlüssel einer KI-Version (ai, clothing, clothing-<stil>) – schützt auch vor Pfad-Tricks."""
    return variant == "ai" or bool(_CLOTHING.match(variant or ""))


def variant_file(variant: str) -> str:
    if not is_variant(variant):
        raise ValueError(f"Unbekannte Version: {variant}")
    return VARIANT_FILES["ai"] if variant == "ai" else f"{variant}.jpg"


def cutout_file(variant: str) -> str:
    if not is_variant(variant):
        raise ValueError(f"Unbekannte Version: {variant}")
    return CUTOUT_FILES["ai"] if variant == "ai" else f"{variant}_cutout.png"


def variant_of(path: Path) -> str:
    """Datei einer KI-Version -> Varianten-Schlüssel."""
    return "ai" if path.name == VARIANT_FILES["ai"] else path.stem


def clothing_present(job_dir: Path) -> list[str]:
    """Kleidungs-Versionen mit Datei (``clothing`` zuerst, dann alphabetisch)."""
    found = [f.stem for f in job_dir.glob("clothing*.jpg") if _CLOTHING.match(f.stem)]
    return sorted(found, key=lambda v: (v != "clothing", v))


def baked_background(job_dir: Path, variant: str) -> str | None:
    """Hintergrund, der im KI-Bild eingebacken ist (aus meta.json; alte Ordner: Hintergrund der Aufnahme)."""
    try:
        meta = json.loads((job_dir / "meta.json").read_text())
    except (OSError, ValueError):
        return None
    entry = (meta.get("ai_versions") or {}).get(variant) or {}
    return (entry.get("basis") or {}).get("background") or meta.get("background")


def ai_file(job_dir: Path, variant: str = "", prefer: list[str] | None = None) -> Path | None:
    """Datei der zu verwendenden KI-Version. variant: "" = Standard (Kleidung > Veredelung), "ai"/"clothing[-x]" =
    genau diese (fehlt sie: Master), "master" = keine KI. ``prefer`` (SP-79): Reihenfolge der Kleidungsstile laut
    Einstellungen – die erste vorhandene ist die Standard-Version; ohne Angabe ``clothing`` zuerst, dann alphabetisch."""
    if variant == "master":
        return None
    if variant:
        if not is_variant(variant):
            return None
        order = [variant]
    else:
        have = clothing_present(job_dir)
        order = [v for v in (prefer or []) if v in have] + [v for v in have if v not in (prefer or [])] + ["ai"]
    for v in order:
        f = job_dir / variant_file(v)
        if f.exists():
            return f
    return None


def crop_box(w: int, h: int, fmt: str, eye_y: float) -> tuple[int, int, int, int]:
    """Ausschnitt (x0, y0, cw, ch) im Master (w x h) für das Zielformat. Nur zuschneiden, nie auffüllen:
    unterhalb des Masters gibt es keine Person mehr (Bildrand), daher wird bei schmaleren Formaten seitlich
    und bei breiteren Formaten oben/unten beschnitten."""
    a, b = FORMATS[fmt]
    ratio = a / b
    if ratio >= w / h:  # breiter als Master -> volle Breite, Höhe kürzen
        ch = round(w / ratio)
        y0 = int(np.clip(round(eye_y * h - EYE_Y_SQUARE * ch), 0, h - ch))
        return 0, y0, w, ch
    cw = round(h * ratio)  # schmaler -> volle Höhe, seitlich mittig kürzen (Gesicht ist horizontal zentriert)
    return (w - cw) // 2, 0, cw, h


# --- SP-46: manuelle Nachjustierung (Zoom/Position/Drehung) ------------------------------------------------
# Gespeichert als ``adjust.json`` im Job-Ordner (gehört zur Vorlage, wie meta.json) -> wirkt auf ALLE Wege
# (Galerie, Export, Anbindungen, öffentliche URL), ohne dass ein fertiges Bild abgelegt wird (ADR-010).
ADJUST_LIMITS = {"zoom": (1.0, 1.6), "dx": (-0.2, 0.2), "dy": (-0.2, 0.2), "rotate": (-15.0, 15.0)}
ADJUST_FILE = "adjust.json"


def normalize_adjust(adj: dict | None) -> dict | None:
    """Werte auf erlaubte Grenzen setzen; None, wenn nichts verändert wird. Ungültige Werte -> ValueError."""
    if not adj:
        return None
    out = {}
    for k, (lo, hi) in ADJUST_LIMITS.items():
        v = float(adj.get(k, 1.0 if k == "zoom" else 0.0))
        if not np.isfinite(v):
            raise ValueError(f"{k} ist keine Zahl")
        out[k] = round(float(np.clip(v, lo, hi)), 4)
    return None if out == {"zoom": 1.0, "dx": 0.0, "dy": 0.0, "rotate": 0.0} else out


def load_adjust(job_dir: Path) -> dict | None:
    f = job_dir / ADJUST_FILE
    if not f.exists():
        return None
    try:
        return normalize_adjust(json.loads(f.read_text()))
    except (ValueError, TypeError, AttributeError):
        return None  # kaputte Datei: lieber unverändert rendern als gar nicht


def apply_adjust(img: np.ndarray, adj: dict | None, eye_y: float) -> np.ndarray:
    """Master um die Augenmitte zoomen/drehen und verschieben (dx/dy = Anteil von Breite/Höhe, + = rechts/unten).

    Unten endet die Person am Bildrand (Brust abgeschnitten). Würde der Rand ins Bild rutschen, sähe man eine
    waagrechte Kante -> dy wird so begrenzt, dass die (auch gedrehte) Unterkante unter dem Bildrand bleibt.
    Freigestellte Vorlage (RGBA): außen transparent (dort kommt der Hintergrund hin); KI-Bild (RGB): Rand
    wiederholen (dessen Hintergrund ist Teil des Bildes)."""
    if not adj:
        return img
    h, w = img.shape[:2]
    z, rot = adj["zoom"], adj["rotate"]
    cx, cy = w / 2, eye_y * h
    need = ((1 - z) * (h - cy) + z * abs(np.sin(np.radians(rot))) * w / 2) / h  # kleinstes erlaubtes dy
    dy = max(adj["dy"], need)
    m = cv2.getRotationMatrix2D((cx, cy), rot, z)
    m[0, 2] += adj["dx"] * w
    m[1, 2] += dy * h
    if img.shape[2] == 4:
        return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_CONSTANT,
                              borderValue=(0, 0, 0, 0))
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)


def checkerboard(h: int, w: int, cell: int = 16) -> np.ndarray:
    """Schachbrett als Vorschau für 'transparent' (nur Anzeige, nicht für Exporte)."""
    yy, xx = np.mgrid[0:h, 0:w]
    on = ((yy // cell + xx // cell) % 2).astype(bool)
    img = np.full((h, w, 3), 235, np.uint8)
    img[on] = 200
    return img


def load_rgba(path: Path) -> np.ndarray:
    img = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
    if img is None or img.ndim != 3 or img.shape[2] != 4:
        raise ValueError(f"Vorlage fehlt oder ist kein RGBA-Bild: {path}")
    return cv2.cvtColor(img, cv2.COLOR_BGRA2RGBA)


def _resize(img: np.ndarray, width: int | None) -> np.ndarray:
    if not width or width >= img.shape[1]:
        return img
    h = round(img.shape[0] * width / img.shape[1])
    return cv2.resize(img, (width, h), interpolation=cv2.INTER_AREA)


def apply_retouch(rgba: np.ndarray, level: str, face_model: Path | None = None) -> np.ndarray:
    """Retusche auf eine RGBA-Vorlage anwenden (Gesicht neu erkennen). Ohne erkennbares Gesicht unverändert."""
    if level == "none":
        return rgba
    if level not in retouch_mod.LEVELS:
        raise ValueError(f"Retusche-Typ muss einer von {retouch_mod.LEVELS} sein")
    if face_model is None:
        from .config import Settings
        cfg = Settings()
        face_model = cfg.models_dir / cfg.yunet_model
    rgb = np.ascontiguousarray(rgba[..., :3])
    try:
        face = detect.detect_face(rgb, face_model)
    except detect.NoFaceError:
        return rgba
    return np.dstack([retouch_mod.apply(rgb, rgba[..., 3], face, level), rgba[..., 3]])


def render(job_dir: Path, bg_name: str, fmt: str, kind: str, backgrounds_dir: Path, eye_y: float,
           width: int | None = None, preview: bool = False, out_width: int | None = None,
           dpi: int | None = None, quality: int | None = None, retouch: str = "none",
           face_model: Path | None = None, ai: bool = True, adjust: dict | None = None,
           variant: str = "", prefer: list[str] | None = None) -> tuple[bytes, str]:
    """Portrait aus job_dir erzeugen.

    kind: jpg (mit Hintergrund) | png (mit Hintergrund; bei 'transparent' mit Alpha) | cutout (immer RGBA, ohne
    Hintergrund). width: optional kleiner rechnen (Vorschaubilder). preview: 'transparent' als Schachbrett zeigen.
    out_width/dpi/quality: Ausgabeprofil (SP-35) – exakte Zielbreite (auch Vergrößern), DPI-Metadaten, JPEG-Qualität.
    retouch: Retusche-Typ des Profils (SP-22), ``none`` | ``light``. ai: KI-Bild verwenden, falls vorhanden (SP-11).
    adjust: Nachjustierung (SP-46) für die Vorschau im Editor; ohne Angabe gilt die gespeicherte ``adjust.json``.
    variant/prefer: KI-Version bzw. Reihenfolge der Kleidungsstile für die Standard-Version (siehe ``ai_file``).
    """
    if fmt not in FORMATS or kind not in TYPES:
        raise ValueError("Unbekanntes Format oder unbekannter Dateityp")
    if retouch not in retouch_mod.LEVELS:
        raise ValueError(f"Retusche-Typ muss einer von {retouch_mod.LEVELS} sein")
    adj = normalize_adjust(adjust) if adjust is not None else load_adjust(job_dir)
    rgba = apply_adjust(load_rgba(job_dir / "cutout.png"), adj, eye_y)
    h, w = rgba.shape[:2]
    x0, y0, cw, ch = crop_box(w, h, fmt, eye_y)

    enhanced = ai_file(job_dir, variant, prefer) if ai and kind != "cutout" else None
    used_ai = enhanced is not None
    swap = None
    if used_ai:
        v = variant_of(enhanced)
        cut_file = job_dir / cutout_file(v)
        if bg_name != baked_background(job_dir, v) and cut_file.exists():
            swap = apply_adjust(load_rgba(cut_file), adj, eye_y)  # KI-Person auf anderen Hintergrund setzen
    if used_ai and swap is None:
        # KI-Bild mit seinem eingebackenen Hintergrund: nur zuschneiden
        img = apply_adjust(cv2.cvtColor(cv2.imread(str(enhanced)), cv2.COLOR_BGR2RGB), adj, eye_y)[y0:y0 + ch, x0:x0 + cw]
    else:
        # Master (mit Retusche auf dem ganzen Bild – Gesichtserkennung braucht den vollen Kopf) bzw. freigestellte
        # KI-Version (ohne zusätzliche Retusche), dann zuschneiden und auf den Hintergrund setzen
        cut = (swap if swap is not None else apply_retouch(rgba, retouch, face_model))[y0:y0 + ch, x0:x0 + cw]
        if kind == "cutout":
            img = cut
        else:
            # Hintergrund direkt in Zielgröße rendern (nicht 4:5 rendern und beschneiden: Verlauf bliebe vollständig)
            bg = compose.render_background(bg_name, cw, ch, backgrounds_dir)
            if bg is None and (kind == "jpg" or preview):
                bg = checkerboard(ch, cw) if preview else np.full((ch, cw, 3), 255, np.uint8)  # JPEG ohne Alpha
            img = compose.composite(cut[..., :3], cut[..., 3], bg)
    img = np.ascontiguousarray(img)
    if out_width and out_width != img.shape[1]:
        # Exakte Zielbreite; Vergrößern mit Lanczos (Master 1024 px), Verkleinern mit INTER_AREA (kein Aliasing)
        h = round(img.shape[0] * out_width / img.shape[1])
        interp = cv2.INTER_LANCZOS4 if out_width > img.shape[1] else cv2.INTER_AREA
        img = cv2.resize(img, (out_width, h), interpolation=interp)
    img = _resize(img, min(width, MAX_THUMB) if width else None)
    # KI-Bilder tragen die Kennzeichnung in den Metadaten (SP-44), auch Vorschaubilder
    if kind == "jpg":
        return (encode_image(img, "JPEG", quality=quality or (85 if width else 92), dpi=dpi, ai_edited=used_ai),
                TYPES["jpg"])
    return encode_image(img, "PNG", dpi=dpi, ai_edited=used_ai), TYPES[kind]


def background_preview(bg_name: str, backgrounds_dir: Path, width: int = 200) -> bytes:
    """Kleines 4:5-Vorschaubild eines Hintergrunds (Einstellungsseite)."""
    w, h = width, round(width * 5 / 4)
    bg = compose.render_background(bg_name, w, h, backgrounds_dir)
    return encode_image(checkerboard(h, w, 10) if bg is None else bg, "JPEG", quality=85)


def background_version(bg_name: str, backgrounds_dir: Path) -> str:
    """Kennung für den Vorschau-Cache: ändert sich, wenn ein Bild-Hintergrund ersetzt wird."""
    spec = compose.list_presets(backgrounds_dir).get(bg_name, {})
    if spec.get("type") == "image":
        p = backgrounds_dir / spec["file"]
        return f"{bg_name}-{int(p.stat().st_mtime) if p.exists() else 0}"
    return bg_name
