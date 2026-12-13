"""SP-22: Leichte Retusche – lokal, deterministisch, als Retusche-Typ eines Ausgabeprofils (SP-20).

Stufen (``level``): ``none`` (unverändert) | ``light``.

``light`` macht drei dezente Dinge, alle nur auf der L*-Helligkeit bzw. auf a*/b* von Augenweiß und Zähnen:
  1. Haut glätten: feine Struktur (Poren, kleine Unreinheiten) wird in der Haut abgeschwächt. Es wird nur der
     Hochfrequenz-Anteil von L* reduziert (L - kantenerhaltend geglättetes L). Farbton/Sättigung (a*, b*) und die
     mittlere Helligkeit der Haut bleiben gleich -> **Hautton unverändert** (CLAUDE.md-Ethikregel, ADR-003/016).
  2. Glanz reduzieren: Glanzstellen (L* deutlich über der lokalen Hauthelligkeit) werden zur Hälfte zurückgenommen.
     Das betrifft nur Spitzlichter, nicht die Hautfarbe.
  3. Augenweiß und Zähne: helle, farbarme Pixel in kleinen Bereichen um Augen/Mund werden um wenige L* aufgehellt
     und der Gelbstich (b*) leicht reduziert. Die Schwellen beziehen sich auf die Hauthelligkeit der Person selbst
     (Augenweiß/Zähne müssen deutlich heller als die Haut sein), damit Haut um Augen/Mund nie mit aufgehellt wird –
     das gilt für helle wie für dunkle Haut gleichermaßen.

Eingabe: RGB uint8 (ausgerichtete Vorlage), Alpha uint8, ``detect.Face`` mit Landmarks im selben Bild.
Ausgabe: RGB uint8 gleicher Größe. Ohne Gesicht -> unverändert.
Grenzen: keine Formveränderung, keine generative KI, keine Make-up-/Augenfarben-Änderung. Starke Akne/Narben
bleiben sichtbar (bewusst "dezent").
"""
from __future__ import annotations

import cv2
import numpy as np

from .detect import Face

LEVELS = ("none", "light")

# Stärke der Stufe "light" (bewusst dezent, Abnahme über QA-Bild + tests/test_retouch.py)
SMOOTH = 0.55          # Anteil der Hautstruktur, der entfernt wird
SHINE_T = 9.0          # L*-Abstand über lokaler Hauthelligkeit, ab dem es als Glanz gilt
SHINE_K = 0.5          # Anteil des Glanz-Überschusses, der zurückgenommen wird
EYE_L_GAIN = 5.0       # max. L*-Aufhellung Augenweiß
TEETH_L_GAIN = 6.0     # max. L*-Aufhellung Zähne
YELLOW_K = 0.35        # Anteil des b*-Gelbstichs, der bei Augenweiß/Zähnen entfernt wird


def _ellipse(shape, center, axes, angle=0.0, blur=0.0) -> np.ndarray:
    m = np.zeros(shape[:2], np.float32)
    cv2.ellipse(m, (int(round(center[0])), int(round(center[1]))),
                (max(1, int(round(axes[0]))), max(1, int(round(axes[1])))), angle, 0, 360, 1.0, -1)
    if blur > 0:
        m = cv2.GaussianBlur(m, (0, 0), blur)
    return m


def _angle(face: Face) -> float:
    d = face.eye_l - face.eye_r
    return float(np.degrees(np.arctan2(d[1], d[0])))


def masks(shape, face: Face) -> dict[str, np.ndarray]:
    """Weiche Masken (0..1) für Gesicht, Augen- und Mundbereich aus den 5 Landmarks."""
    d = face.eye_distance
    ang = _angle(face)
    mouth_c = (face.mouth_r + face.mouth_l) / 2
    # Gesicht: Ellipse zwischen Augenlinie und etwas unter dem Mund; Stirn mit eingeschlossen
    center = (face.eye_center + mouth_c) / 2 - np.array([0, 0.10 * d])
    face_m = _ellipse(shape, center, (0.95 * d, 1.30 * d), ang, blur=0.08 * d)
    eyes = np.maximum(_ellipse(shape, face.eye_r, (0.30 * d, 0.16 * d), ang, blur=0.03 * d),
                      _ellipse(shape, face.eye_l, (0.30 * d, 0.16 * d), ang, blur=0.03 * d))
    mw = float(np.linalg.norm(face.mouth_l - face.mouth_r))
    mouth = _ellipse(shape, mouth_c, (0.50 * mw, 0.28 * mw), ang, blur=0.03 * d)
    # Haut = Gesicht ohne Augen/Mund/Brauen (Brauen ~0.25 d über den Augen bleiben unscharf-geschützt)
    brows = np.maximum(_ellipse(shape, face.eye_r - [0, 0.28 * d], (0.36 * d, 0.13 * d), ang, blur=0.04 * d),
                       _ellipse(shape, face.eye_l - [0, 0.28 * d], (0.36 * d, 0.13 * d), ang, blur=0.04 * d))
    protect = np.clip(np.maximum.reduce([eyes * 1.6, mouth * 1.4, brows * 1.4]), 0, 1)
    return {"face": face_m, "eyes": eyes, "mouth": mouth, "skin_region": face_m * (1 - protect)}


def _skin_mask(lab: np.ndarray, region: np.ndarray, alpha: np.ndarray) -> tuple[np.ndarray, float]:
    """Hautpixel im Gesichtsbereich: Farbe nahe am Median des Gesichts (schließt Haarsträhnen, Bart, Brillen-
    gestell grob aus). Gibt Maske und mittlere Haut-L* (Median) zurück. Arbeitet relativ zur Person -> fair."""
    sel = (region > 0.5) & (alpha > 200)
    if sel.sum() < 50:
        return np.zeros(region.shape, np.float32), 50.0
    med = np.median(lab[sel], axis=0)
    dist = np.sqrt(((lab[..., 1:] - med[1:]) ** 2).sum(-1) + (0.35 * (lab[..., 0] - med[0])) ** 2)
    m = np.clip(1.0 - (dist - 10.0) / 10.0, 0, 1).astype(np.float32)  # ≤10 voll, ≥20 nicht
    return m * region * (alpha / 255.0), float(med[0])


def apply(rgb: np.ndarray, alpha: np.ndarray, face: Face | None, level: str = "light") -> np.ndarray:
    """Retusche anwenden (siehe Modul-Docstring). Gibt eine neue Kopie zurück."""
    if level not in LEVELS:
        raise ValueError(f"Retusche-Typ muss einer von {LEVELS} sein")
    if level == "none" or face is None:
        return rgb
    lab = cv2.cvtColor(rgb.astype(np.float32) / 255.0, cv2.COLOR_RGB2Lab)  # L 0..100, a/b ca. -127..127
    L = lab[..., 0]
    d = face.eye_distance
    mk = masks(rgb.shape, face)
    skin, skin_L = _skin_mask(lab, mk["skin_region"], alpha.astype(np.float32))

    # 1) Haut glätten: nur Feinstruktur aus L* entfernen (kantenerhaltend, Augen/Mund bleiben scharf)
    sigma_s = max(2.0, 0.035 * d)
    base = cv2.bilateralFilter(L, d=-1, sigmaColor=6.0, sigmaSpace=sigma_s)
    detail = L - base
    detail -= cv2.GaussianBlur(detail, (0, 0), 4 * sigma_s)  # Restmittelwert entfernen -> Helligkeit bleibt
    Lout = L - SMOOTH * skin * detail

    # 2) Glanz: Überschuss über der grob geglätteten Hauthelligkeit halbieren
    local = cv2.GaussianBlur(Lout, (0, 0), max(3.0, 0.15 * d))
    excess = np.clip(Lout - local - SHINE_T, 0, None)
    Lout = Lout - SHINE_K * skin * excess

    # 3) Augenweiß/Zähne: deutlich heller als die Haut und farbarm
    a, b = lab[..., 1], lab[..., 2]
    chroma = np.hypot(a, b)
    out_a, out_b = a.copy(), b.copy()
    # Abstand zur Haut, ab dem ein Pixel als Augenweiß/Zahn gilt: bei heller Haut ist der mögliche Abstand nach
    # oben kleiner (L* endet bei 100), daher etwas geringer -> beide Gruppen bekommen vergleichbare Wirkung.
    headroom = 0.10 * (100.0 - skin_L)
    for region, gain, need, max_chroma, max_a in (
            (mk["eyes"], EYE_L_GAIN, 5.0 + headroom, 22.0, 12.0),
            (mk["mouth"], TEETH_L_GAIN, 8.0 + headroom, 30.0, 10.0)):
        sel = region * np.clip((L - (skin_L + need)) / 6.0, 0, 1) \
            * np.clip((max_chroma - chroma) / 6.0, 0, 1) * np.clip((max_a - a) / 4.0, 0, 1)
        sel = cv2.GaussianBlur(sel.astype(np.float32), (0, 0), max(1.0, 0.01 * d))
        Lout = Lout + gain * sel * np.clip((100 - Lout) / 20.0, 0, 1)  # nicht ausfressen
        out_b = out_b - YELLOW_K * sel * np.clip(out_b, 0, None)

    lab_out = np.dstack([np.clip(Lout, 0, 100), out_a, out_b]).astype(np.float32)
    res = cv2.cvtColor(lab_out, cv2.COLOR_Lab2RGB)
    res = np.clip(res * 255.0 + 0.5, 0, 255).astype(np.uint8)
    # Außerhalb des Gesichts exakt unverändert (Kleidung, Haare, Kanten)
    keep = mk["face"] < 1e-3
    res[keep] = rgb[keep]
    return res
