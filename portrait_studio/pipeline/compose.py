"""SP-04b: Hintergründe und Komposition.

Ein Hintergrund ist ein Preset (Name -> Spezifikation):
- ``{"type": "solid", "color": "#rrggbb"}``
- ``{"type": "gradient", "top": "#..", "bottom": "#.."}`` (vertikal)
- ``{"type": "image", "file": "name.jpg"}`` (aus backgrounds_dir, wird "cover" skaliert)
Neue Presets einfach in ``PRESETS`` ergänzen oder Bild nach backgrounds/ legen
(Dateiname ohne Endung wird automatisch zum Preset "img:<name>").
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

PRESETS: dict[str, dict] = {
    "studio-grey": {"type": "gradient", "top": "#e9ecef", "bottom": "#ced4da", "label": "Studio grau"},
    "white": {"type": "solid", "color": "#ffffff", "label": "Weiß"},
    "light-blue": {"type": "gradient", "top": "#e7f0fa", "bottom": "#b9cde3", "label": "Hellblau"},
    "navy": {"type": "gradient", "top": "#1b2a4a", "bottom": "#070f24", "label": "Dunkelblau"},
    "transparent": {"type": "transparent", "label": "Transparent (PNG)"},
}


def _hex(c: str) -> np.ndarray:
    c = c.lstrip("#")
    return np.array([int(c[i:i + 2], 16) for i in (0, 2, 4)], np.float32)


def list_presets(backgrounds_dir: Path) -> dict[str, dict]:
    presets = dict(PRESETS)
    if backgrounds_dir.is_dir():
        for p in sorted(backgrounds_dir.glob("*")):
            if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}:
                presets[f"img:{p.stem}"] = {"type": "image", "file": p.name, "label": p.stem}
    return presets


def render_background(name: str, w: int, h: int, backgrounds_dir: Path) -> np.ndarray | None:
    """RGB-Hintergrund oder None für 'transparent'."""
    spec = list_presets(backgrounds_dir).get(name)
    if spec is None:
        raise KeyError(f"Unbekannter Hintergrund: {name}")
    t = spec["type"]
    if t == "transparent":
        return None
    if t == "solid":
        return np.broadcast_to(_hex(spec["color"]), (h, w, 3)).astype(np.uint8).copy()
    if t == "gradient":
        y = np.linspace(0, 1, h, dtype=np.float32)[:, None, None]
        grad = _hex(spec["top"]) * (1 - y) + _hex(spec["bottom"]) * y
        return np.broadcast_to(grad, (h, w, 3)).astype(np.uint8).copy()
    if t == "image":
        img = cv2.cvtColor(cv2.imread(str(backgrounds_dir / spec["file"])), cv2.COLOR_BGR2RGB)
        s = max(w / img.shape[1], h / img.shape[0])           # "cover": Rahmen vollständig füllen
        img = cv2.resize(img, (round(img.shape[1] * s), round(img.shape[0] * s)), interpolation=cv2.INTER_AREA)
        y0, x0 = (img.shape[0] - h) // 2, (img.shape[1] - w) // 2
        return img[y0:y0 + h, x0:x0 + w].copy()
    raise ValueError(f"Unbekannter Hintergrund-Typ: {t}")


def composite(fg: np.ndarray, alpha: np.ndarray, bg: np.ndarray | None) -> np.ndarray:
    """Alpha-Blending. Ohne Hintergrund -> RGBA-Ergebnis."""
    if bg is None:
        return np.dstack([fg, alpha])
    a = (alpha.astype(np.float32) / 255.0)[..., None]
    return np.clip(fg.astype(np.float32) * a + bg.astype(np.float32) * (1 - a), 0, 255).astype(np.uint8)
