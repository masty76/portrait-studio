"""SP-05a: Belichtung und Weißabgleich normalisieren (nur Person, nicht Hintergrund).

Grundsatz (ADR-003): Wir gleichen *Aufnahmebedingungen* an, nicht Menschen.
- Weißabgleich (SP-18): Gray-World nur über *neutrale* Vordergrundpixel (nach Lab-Chroma
  gewichtet, Gesicht ausgeschlossen), Stärke ``white_balance_strength``; Verschiebung der
  Gesichtsfarbe begrenzt. Farbige Kleidung erzeugt so keinen Gegenfarbstich mehr.
- Belichtung (SP-08, ADR-016): Referenz sind die *Lichter des ganzen Fotos* (Quantil
  ``exposure_white_quantile`` der Helligkeit), NICHT das Gesicht. Ein Gesichts-Zielwert hätte
  dunkle Haut systematisch aufgehellt und helle abgedunkelt (Korpus: L* 20 -> 34 bei normal
  belichteten Fotos). Linearer Faktor auf L*, begrenzt auf [gain_min, gain_max].
- Leichter Feinkontrast (Detailanteil von CLAHE) gegen flaue Handyfotos; großflächige Helligkeit
  und damit Hautton bleiben unverändert (ADR-016).
"""
from __future__ import annotations

import cv2
import numpy as np


def _lab_ab(rgb_pixels: np.ndarray) -> np.ndarray:
    """a/b-Kanäle (OpenCV-8-bit-Lab, zentriert auf 0) für eine Pixelliste (N,3) uint8."""
    lab = cv2.cvtColor(rgb_pixels.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)
    return lab[:, 1:] - 128.0


def white_balance(rgb: np.ndarray, alpha: np.ndarray, strength: float,
                  face_mask: np.ndarray | None = None, exclude_mask: np.ndarray | None = None,
                  chroma_sigma: float = 14.0,
                  min_neutral_frac: float = 0.02, max_face_shift: float = 4.0
                  ) -> tuple[np.ndarray, list[float], dict]:
    """SP-18: robuster Weißabgleich auf dem Vordergrund.

    Problem der alten Version (Gray-World über die ganze Person): farbige Kleidung
    (z. B. oranger Anzug) zieht den Mittelwert -> Gegenfarbe (Blaustich) im Gesicht.

    Vorgehen:
    1. Kandidaten: Vordergrund (alpha>200) ohne ``exclude_mask`` (Kopf mit Haaren + Hals,
       siehe ``head_exclusion_mask``; Default: ``face_mask``). Haut und Haare sind nicht neutral
       und dürfen nicht Referenz sein (ADR-003). Fast schwarze/ausgefressene Pixel fallen weg.
       Grenze: lange Haare auf den Schultern werden nicht ausgeschlossen (Gesichtsschutz fängt ab).
    2. Neutralzentrum in der a/b-Ebene per Mean-Shift suchen: Start bei Grau (0,0), erst
       breites, dann schmales Fenster. Ein *globaler* Farbstich verschiebt alle neutralen
       Flächen gemeinsam – das Zentrum folgt ihm. Gesättigte Kleidung liegt weit weg und
       bekommt Gewicht ~0: w = exp(-(Abstand/sigma)^2).
    3. Ist die effektive neutrale Fläche < ``min_neutral_frac`` der Kandidaten -> keine
       Korrektur (lieber nichts als raten).
    4. Gesichtsschutz: Verschiebt die Korrektur die mittlere Gesichtsfarbe (a/b) um mehr als
       ``max_face_shift`` Lab-Einheiten, wird die Stärke so weit reduziert, dass die Grenze hält.

    Rückgabe: (Bild, Gains [R,G,B], Info-Dict für Metadaten/Debugging).
    """
    neutral = [1.0, 1.0, 1.0]
    fg = alpha > 200
    if fg.sum() < 500 or strength <= 0:
        return rgb, neutral, {"method": "off"}
    cand = fg.copy()
    excl = exclude_mask if exclude_mask is not None else face_mask
    if excl is not None:
        cand &= excl == 0
    px = rgb[cand].reshape(-1, 3)
    if len(px) < 500:
        return rgb, neutral, {"method": "skipped", "reason": "zu wenig Vordergrund ausserhalb des Gesichts"}
    lum = px.astype(np.float32).mean(axis=1)
    keep = (lum > 25) & (lum < 245)                     # Clipping verfälscht die Farbverhältnisse
    px = px[keep]
    if len(px) < 500:
        return rgb, neutral, {"method": "skipped", "reason": "nur geclippte Pixel"}
    ab = _lab_ab(px)
    center = np.zeros(2, np.float32)
    # Mean-Shift mit *schmalem* Fenster: konvergiert zum nächstgelegenen Modus bei Grau.
    # Ein breites Startfenster driftete im Test zu großen, fast neutralen Haar-Clustern (blond/braun).
    for _ in range(6):
        d2 = ((ab - center) ** 2).sum(axis=1)
        w = np.exp(-d2 / chroma_sigma ** 2)
        if w.sum() < 1e-6:
            break
        center = (ab * w[:, None]).sum(axis=0) / w.sum()
    w = np.exp(-((ab - center) ** 2).sum(axis=1) / chroma_sigma ** 2)
    wsum = float(w.sum())
    if wsum < min_neutral_frac * len(px):
        return rgb, neutral, {"method": "skipped", "reason": "keine neutralen Flächen",
                              "neutral_frac": round(wsum / len(px), 3)}
    means = (px.astype(np.float64) * w[:, None]).sum(axis=0) / wsum
    full = means.mean() / np.maximum(means, 1)          # Gains für vollen Abgleich der neutralen Pixel

    def gains_for(s: float) -> np.ndarray:
        return np.clip(1 + (full - 1) * s, 0.8, 1.25)   # Sicherheitsgrenze gegen Farbstiche

    s = strength
    face_shift = 0.0
    if face_mask is not None:
        face_px = rgb[(face_mask > 0) & fg].reshape(-1, 3)
        if len(face_px) >= 100:
            face_px = face_px[:: max(1, len(face_px) // 20000)]   # Stichprobe reicht für Mittelwert
            ab0 = _lab_ab(face_px).mean(axis=0)

            def shift(sv: float) -> float:
                moved = np.clip(face_px.astype(np.float32) * gains_for(sv), 0, 255).astype(np.uint8)
                return float(np.linalg.norm(_lab_ab(moved).mean(axis=0) - ab0))

            face_shift = shift(s)
            if face_shift > max_face_shift:
                # Bisektion auf der Stärke: Verschiebung wächst monoton mit s
                lo, hi = 0.0, s
                for _ in range(12):
                    mid = (lo + hi) / 2
                    lo, hi = (mid, hi) if shift(mid) <= max_face_shift else (lo, mid)
                s = lo
                face_shift = shift(s)
    gains = gains_for(s)
    out = np.clip(rgb.astype(np.float32) * gains, 0, 255).astype(np.uint8)
    info = {"method": "neutral-weighted", "neutral_frac": round(wsum / len(px), 3),
            "cast_ab": [round(float(c), 1) for c in center], "strength": round(s, 3),
            "face_ab_shift": round(face_shift, 2)}
    return out, [round(float(g), 3) for g in gains], info


def highlight_level(rgb: np.ndarray, quantile: float) -> float:
    """Helligkeit der Lichter (0..1): Quantil von L im ganzen Foto – unabhängig vom Hautton."""
    L = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)[..., 0]
    return float(np.quantile(L, quantile)) / 255.0


def exposure(rgb: np.ndarray, reference: np.ndarray, white_target: float, quantile: float,
             gmin: float, gmax: float) -> tuple[np.ndarray, float]:
    """Belichtung angleichen: Lichter von ``reference`` (ganzes Originalfoto) auf ``white_target``.

    Linear auf L* (kein Gamma): ein Gamma, das an den Lichtern verankert ist, würde Schatten und
    Mitteltöne – und damit dunkle Haut – überproportional anheben.
    """
    level = max(highlight_level(reference, quantile), 0.05)
    gain = float(np.clip(white_target / level, gmin, gmax))
    if abs(gain - 1.0) < 0.01:
        return rgb, 1.0
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    lab[..., 0] = np.clip(lab[..., 0].astype(np.float32) * gain, 0, 255).astype(np.uint8)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB), round(gain, 3)


def local_contrast(rgb: np.ndarray, clip: float = 1.3, sigma_frac: float = 0.02) -> np.ndarray:
    """Feinkontrast gegen flaue Handyfotos – OHNE die großflächige Helligkeit zu ändern.

    Reines CLAHE gleicht Histogramme je Kachel an und hob so dunkle Gesichter um bis zu +15 L* an,
    helle senkte es ab (Korpus SP-08) – eine verdeckte Hautton-Angleichung (ADR-016). Daher:
    nur der Detailanteil (CLAHE minus dessen Weichzeichnung) wird übernommen, die tiefen
    Frequenzen (Hautton, Ausleuchtung) bleiben die des Eingangs. ``sigma_frac`` relativ zur Bildgröße.
    """
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    L = lab[..., 0]
    eq = cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8)).apply(L).astype(np.float32)
    sigma = max(1.0, sigma_frac * max(L.shape))
    Lf = L.astype(np.float32)
    out = Lf + (eq - cv2.GaussianBlur(eq, (0, 0), sigma)) - (Lf - cv2.GaussianBlur(Lf, (0, 0), sigma))
    lab[..., 0] = np.clip(out, 0, 255).astype(np.uint8)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


def face_ellipse_mask(shape: tuple[int, int], center: tuple[float, float], eye_dist_px: float) -> np.ndarray:
    """Ellipse um das Gesicht im Zielrahmen (aus Augenmitte + Augenabstand geschätzt)."""
    m = np.zeros(shape[:2], np.uint8)
    cx, cy = center
    axes = (int(eye_dist_px * 0.9), int(eye_dist_px * 1.2))
    cv2.ellipse(m, (int(cx), int(cy + eye_dist_px * 0.45)), axes, 0, 0, 360, 255, -1)
    return m


def head_exclusion_mask(shape: tuple[int, int], center: tuple[float, float], eye_dist_px: float) -> np.ndarray:
    """Kopf inkl. Haare + Hals im Zielrahmen – Bereiche, die für den Weißabgleich nicht als
    neutrale Referenz taugen (Haut, Haarfarbe). Geometrie relativ zum Augenabstand ``ed``:
    Ellipse 1.7ed x 2.0ed um (Augenmitte, +0.1ed) deckt Haaransatz bis Kinn, Rechteck ±0.65ed
    bis 2.7ed unter den Augen deckt den Hals."""
    m = np.zeros(shape[:2], np.uint8)
    cx, cy = center
    ed = eye_dist_px
    cv2.ellipse(m, (int(cx), int(cy + 0.1 * ed)), (int(1.7 * ed), int(2.0 * ed)), 0, 0, 360, 255, -1)
    cv2.rectangle(m, (int(cx - 0.65 * ed), int(cy)), (int(cx + 0.65 * ed), int(cy + 2.7 * ed)), 255, -1)
    return m
