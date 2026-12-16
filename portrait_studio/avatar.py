"""SP-57: Standard-Avatar für Personen, die kein Foto abgeben (Q16, Antwort 2026-12-13).

Wer auf ein Foto verzichtet, kann einen neutralen, professionellen Platzhalter wählen: ``f`` (weiblich),
``m`` (männlich) oder ``n`` (neutral). Der Avatar ist eine schlichte, graue Silhouette (Kopf, Hals, Schultern) in
derselben Geometrie wie ein echtes Portrait (Augenhöhe/Augenabstand aus der Konfiguration) und wird – wie ein
Portrait (ADR-010) – erst beim Abruf auf den gewählten Hintergrund gesetzt. So sieht ein Team-Raster einheitlich aus.

Bewusst gewählt:
- **Grau, keine Hautfarbe, keine Gesichtszüge**: der Avatar stellt niemanden dar und kann mit keinem Foto verwechselt
  werden (Ethikregel: keine erfundene Identität). Er ist in der Oberfläche als „Avatar“ markiert und trägt in den
  Metadaten keine KI-Kennzeichnung (er ist nicht generiert, sondern gezeichnet).
- **Reine Zeichnung** (Pillow, 3-fach überabgetastet, dann verkleinert = glatte Kanten), kein Modell, ~20 ms,
  deterministisch. Es wird nichts gespeichert; nur die Wahl (``persons.avatar``).

Ein-/Ausgabe: ``cutout(kind, w, h, eye_y, eye_dist)`` -> RGBA-Array; ``render(...)`` -> (Bytes, MIME-Typ).
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .pipeline import compose
from .pipeline.io import encode_image
from .render import FORMATS, _resize, crop_box

KINDS = {"f": "weiblich", "m": "männlich", "n": "neutral"}
BODY = (139, 149, 161)   # ruhiges Grau-Blau, auf hellen wie dunklen Hintergründen erkennbar
HAIR = (110, 119, 130)   # etwas dunkler – nur Umriss, keine Details
SS = 3                   # Überabtastung für glatte Kanten


@lru_cache(maxsize=12)
def _cutout_cached(kind: str, w: int, h: int, eye_y: float, eye_dist: float) -> bytes:
    W, H = w * SS, h * SS
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx, ey = W / 2, H * eye_y
    e = W * eye_dist                      # Augenabstand in Pixeln -> alle Maße relativ dazu
    hw, hh = 1.12 * e, 1.45 * e           # halbe Kopfbreite/-höhe
    hcy = ey + 0.12 * e                   # Kopfmitte knapp unter den Augen
    chin = hcy + hh
    if kind == "f":
        # langes Haar hinter Kopf und Hals bis auf die Schultern (weich gerundet)
        d.rounded_rectangle((cx - 1.38 * e, hcy - 1.12 * hh, cx + 1.38 * e, chin + 1.0 * e), radius=1.35 * e, fill=HAIR)
    # Schultern: oben elliptisch abfallend (natürliche Schulterlinie), darunter bis zum Rand gefüllt
    sh_top = chin + 0.45 * e
    sw = 2.75 * e
    d.ellipse((cx - sw, sh_top, cx + sw, sh_top + 3.4 * e), fill=BODY)
    d.rectangle((cx - sw, sh_top + 1.7 * e, cx + sw, H), fill=BODY)
    # Hals
    d.rounded_rectangle((cx - 0.42 * e, chin - 0.6 * e, cx + 0.42 * e, sh_top + 0.5 * e), radius=0.3 * e, fill=BODY)
    if kind == "m":
        # kurzes Haar: etwas größere, nach oben versetzte Ellipse hinter dem Gesicht -> sichtbare Haarlinie oben
        d.ellipse((cx - 1.05 * hw, hcy - 1.1 * hh, cx + 1.05 * hw, hcy + 0.55 * hh), fill=HAIR)
    elif kind == "f":
        d.ellipse((cx - 1.07 * hw, hcy - 1.12 * hh, cx + 1.07 * hw, hcy + 0.6 * hh), fill=HAIR)
    # Gesicht (etwas tiefer angesetzt als das Haar -> Stirn-Haarlinie)
    top = hcy - (0.8 * hh if kind in ("m", "f") else hh)
    d.ellipse((cx - hw, top, cx + hw, chin), fill=BODY)
    small = im.resize((w, h), Image.LANCZOS)
    return np.asarray(small, dtype=np.uint8).tobytes()


def cutout(kind: str, w: int, h: int, eye_y: float, eye_dist: float) -> np.ndarray:
    """Avatar als RGBA (h, w, 4) im Master-Rahmen. ValueError bei unbekannter Art."""
    if kind not in KINDS:
        raise ValueError(f"Avatar muss einer von {sorted(KINDS)} sein")
    raw = _cutout_cached(kind, w, h, round(eye_y, 4), round(eye_dist, 4))
    return np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 4).copy()


def render(kind: str, bg_name: str, fmt: str, img_type: str, backgrounds_dir: Path, w: int, h: int,
           eye_y: float, eye_dist: float, width: int | None = None, out_width: int | None = None,
           dpi: int | None = None, quality: int | None = None) -> tuple[bytes, str]:
    """Avatar wie ein Portrait ausgeben: Format (4:5/1:1/2:3) zuschneiden, Hintergrund setzen, kodieren.
    img_type: jpg | png (mit Hintergrund) | cutout (transparent)."""
    if fmt not in FORMATS or img_type not in ("jpg", "png", "cutout"):
        raise ValueError("Unbekanntes Format oder unbekannter Dateityp")
    rgba = cutout(kind, w, h, eye_y, eye_dist)
    x0, y0, cw, ch = crop_box(w, h, fmt, eye_y)
    cut = rgba[y0:y0 + ch, x0:x0 + cw]
    if img_type == "cutout":
        img = cut
    else:
        bg = compose.render_background(bg_name, cw, ch, backgrounds_dir)
        if bg is None and img_type == "jpg":
            bg = np.full((ch, cw, 3), 255, np.uint8)
        img = compose.composite(cut[..., :3], cut[..., 3], bg)
    img = np.ascontiguousarray(img)
    if out_width and out_width != img.shape[1]:
        pil = Image.fromarray(img)
        img = np.asarray(pil.resize((out_width, round(img.shape[0] * out_width / img.shape[1])), Image.LANCZOS))
    img = _resize(img, width)
    if img_type == "jpg":
        return encode_image(img, "JPEG", quality=quality or (85 if width else 92), dpi=dpi), "image/jpeg"
    return encode_image(img, "PNG", dpi=dpi), "image/png"
