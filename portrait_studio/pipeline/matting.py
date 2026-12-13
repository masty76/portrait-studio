"""SP-07: Kantenqualität der Freistellung (Haare) – Alpha verfeinern + Farbsaum entfernen.

Zwei unabhängige, deterministische Schritte (nur NumPy/OpenCV, keine Zusatzmodelle):

1. ``refine_alpha`` – Guided Filter (He et al. 2010) mit dem Foto als Führungsbild, nur im
   unsicheren Kantenband (Trimap). Die Alpha-Kante folgt dadurch echten Bildkanten (Strähnen,
   Locken) statt der weichen, hochskalierten Modellmaske. Sicher-Vorder/-Hintergrund bleibt fix.
2. ``estimate_foreground`` – Vordergrundfarben-Schätzung "Blur-Fusion" (Forte & Pitié 2021,
   "Approximate Fast Foreground Colour Estimation"). Kantenpixel im Foto sind Mischfarben
   I = a·F + (1-a)·B; ohne Korrektur trägt jede halbtransparente Haarsträhne die alte
   Hintergrundfarbe B mit -> heller Saum auf dunklem neuen Hintergrund. Wir schätzen F und
   verwenden es statt I. Innenbereich (alpha≈1) bleibt pixelgenau unverändert.

Ein-/Ausgabe: RGB uint8 (H,W,3), Alpha uint8 (H,W). Laufzeit ~0.1–0.3 s bei 1024x1280 (CPU).
Grenzen: Guided Filter kann bei sehr ähnlicher Haar-/Hintergrundfarbe nichts trennen; dann hilft
nur ein besseres Segmentierungsmodell (siehe scripts/seg_benchmark.py).
"""
from __future__ import annotations

import cv2
import numpy as np


def _box(x: np.ndarray, r: int) -> np.ndarray:
    """Mittelwertfilter (2r+1)², Rand gespiegelt – Baustein für Guided Filter/Blur-Fusion."""
    return cv2.blur(x, (2 * r + 1, 2 * r + 1), borderType=cv2.BORDER_REFLECT)


def guided_filter(guide: np.ndarray, src: np.ndarray, r: int, eps: float) -> np.ndarray:
    """Farb-Guided-Filter: ``guide`` float32 (H,W,3) in [0,1], ``src`` float32 (H,W).

    Pro Fenster lineares Modell q = a·I + b (a ist 3-Vektor). Farb- statt Grauwert-Führung,
    weil Haar und Hintergrund oft ähnlich hell, aber verschieden farbig sind.
    """
    mean_i = _box(guide, r)                                   # (H,W,3)
    mean_p = _box(src, r)
    cov_ip = _box(guide * src[..., None], r) - mean_i * mean_p[..., None]
    # Kovarianzmatrix des Führungsbilds pro Pixel (symmetrisch, 6 unabhängige Einträge)
    var = np.empty(guide.shape[:2] + (3, 3), np.float32)
    for i in range(3):
        for j in range(i, 3):
            v = _box(guide[..., i] * guide[..., j], r) - mean_i[..., i] * mean_i[..., j]
            var[..., i, j] = var[..., j, i] = v
    var += eps * np.eye(3, dtype=np.float32)
    a = np.linalg.solve(var, cov_ip[..., None])[..., 0]       # (H,W,3)
    b = mean_p - (a * mean_i).sum(axis=2)
    return (_box(a, r) * guide).sum(axis=2) + _box(b, r)


def refine_alpha(rgb: np.ndarray, alpha: np.ndarray, band_frac: float = 0.012,
                 radius_frac: float = 0.012, eps: float = 1e-3) -> np.ndarray:
    """Alpha nur im Kantenband per Guided Filter verfeinern.

    ``band_frac``/``radius_frac`` relativ zur langen Bildseite, damit das Verhalten von der
    Fotoauflösung unabhängig ist. Gerechnet wird nur im Begrenzungsrechteck des Bandes
    (Laufzeit/Speicher: das 3x3-Gleichungssystem pro Pixel ist der teure Teil).
    Messung SP-07: Der Filter schärft nur, wenn sein Radius >= Unschärfe der Maske ist; an idealer
    Kante ~20-25 % weniger Fehler, am echten Testbild eher schädlich -> in der Pipeline Default aus.
    """
    side = max(alpha.shape)
    band_r = max(2, int(round(side * band_frac)))
    r = max(2, int(round(side * radius_frac)))
    hard = (alpha > 127).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * band_r + 1, 2 * band_r + 1))
    unknown = cv2.dilate(hard, k) > cv2.erode(hard, k)
    if not unknown.any():
        return alpha
    ys, xs = np.nonzero(unknown)
    pad = 2 * r + 2                                           # Filterfenster braucht Kontext
    y0, y1 = max(0, ys.min() - pad), min(alpha.shape[0], ys.max() + pad + 1)
    x0, x1 = max(0, xs.min() - pad), min(alpha.shape[1], xs.max() + pad + 1)
    guide = rgb[y0:y1, x0:x1].astype(np.float32) / 255.0
    src = alpha[y0:y1, x0:x1].astype(np.float32) / 255.0
    q = np.clip(guided_filter(guide, src, r, eps), 0, 1)
    out = alpha.copy()
    sub = unknown[y0:y1, x0:x1]
    out[y0:y1, x0:x1][sub] = (q[sub] * 255 + 0.5).astype(np.uint8)
    return out


def _blur_fusion(img, f, b, a, r):
    """Ein Schritt Blur-Fusion: lokale Mittel von F (gewichtet a) und B (gewichtet 1-a),
    dann F so korrigieren, dass a·F + (1-a)·B wieder das Foto ergibt."""
    a3 = a[..., None]
    ba = _box(a, r)[..., None]
    bf = _box(f * a3, r) / (ba + 1e-5)
    bb = _box(b * (1 - a3), r) / ((1 - ba) + 1e-5)
    f_new = np.clip(bf + a3 * (img - a3 * bf - (1 - a3) * bb), 0, 1)
    return f_new, bb


def estimate_foreground(rgb: np.ndarray, alpha: np.ndarray, r_coarse_frac: float = 0.06,
                        r_fine: int = 3) -> np.ndarray:
    """Saubere Vordergrundfarben F (uint8 RGB). Pixel mit alpha >= 250 bleiben unverändert,
    Pixel mit alpha == 0 auch (unsichtbar, aber so bleibt das Bild bei transparent-Export gleich).
    """
    a = alpha.astype(np.float32) / 255.0
    if not ((alpha > 0) & (alpha < 250)).any():
        return rgb
    img = rgb.astype(np.float32) / 255.0
    r1 = max(4, int(round(max(alpha.shape) * r_coarse_frac)))
    f, b = _blur_fusion(img, img, img, a, r1)                 # grob: großer Radius
    f, _ = _blur_fusion(img, f, b, a, r_fine)                 # fein: kleiner Radius
    out = rgb.copy()
    edge = (alpha > 0) & (alpha < 250)
    out[edge] = (f[edge] * 255 + 0.5).astype(np.uint8)
    return out


def halo_index(final: np.ndarray, alpha: np.ndarray, bg: np.ndarray, ring_px: int = 3) -> float:
    """Kennzahl für sichtbaren Saum (QA/Benchmark, keine Ground Truth nötig): mittlere
    Helligkeitsdifferenz (Lab-L, 0..255) zwischen Ergebnis und neuem Hintergrund in einem Ring
    von ``ring_px`` Pixeln *außerhalb* der 50-%-Kante. Hoch = heller Saum (auf dunklem Hintergrund).
    Ein Rest > 0 ist normal, wenn das Haar selbst heller als der Hintergrund ist."""
    hard = (alpha > 127).astype(np.uint8)
    k = np.ones((2 * ring_px + 1, 2 * ring_px + 1), np.uint8)
    ring = (cv2.dilate(hard, k) > 0) & (hard == 0)
    if not ring.any():
        return 0.0
    lf = cv2.cvtColor(final[..., :3], cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32)
    lb = cv2.cvtColor(bg, cv2.COLOR_RGB2LAB)[..., 0].astype(np.float32)
    return round(float((lf[ring] - lb[ring]).mean()), 2)
