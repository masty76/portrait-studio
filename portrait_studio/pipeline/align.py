"""SP-03: Ausrichten und Zuschneiden auf den Standardrahmen.

Idee: Eine Ähnlichkeitstransformation (Drehung + Skalierung + Verschiebung) bringt
- die Augenlinie in die Waagrechte,
- den Augenabstand auf ``eye_distance * output_width`` und
- die Augenmitte an (eye_center_x, eye_center_y) des Rahmens.
Dadurch haben alle Portraits gleiche Kopfgröße und -position – der wichtigste
Beitrag zum "einheitlichen Look".
Die Matrix wird zurückgegeben, damit die Freistellungsmaske identisch transformiert
werden kann (ADR-004).
"""
from __future__ import annotations

import cv2
import numpy as np

from .detect import Face


def similarity_matrix(face: Face, out_w: int, out_h: int, eye_cx: float, eye_cy: float,
                      eye_dist: float) -> np.ndarray:
    """2x3-Matrix, die Bildkoordinaten in Rahmenkoordinaten abbildet."""
    angle = face.roll_deg                                   # Drehung, die die Augen waagrecht stellt
    scale = (eye_dist * out_w) / max(face.eye_distance, 1e-6)
    cx, cy = face.eye_center
    m = cv2.getRotationMatrix2D((float(cx), float(cy)), angle, scale)
    # Nach Drehung/Skalierung um die Augenmitte liegt diese noch bei (cx, cy) -> verschieben
    m[0, 2] += eye_cx * out_w - cx
    m[1, 2] += eye_cy * out_h - cy
    return m


def warp(img: np.ndarray, m: np.ndarray, out_w: int, out_h: int, border_value=0) -> np.ndarray:
    """Wendet die Matrix an. Bereiche außerhalb des Fotos erhalten ``border_value``."""
    interp = cv2.INTER_CUBIC if img.ndim == 3 else cv2.INTER_LINEAR
    return cv2.warpAffine(img, m, (out_w, out_h), flags=interp,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=border_value)


def coverage_mask(src_shape: tuple[int, int], m: np.ndarray, out_w: int, out_h: int) -> np.ndarray:
    """Maske (0/255): welche Rahmenpixel stammen aus dem Foto? Für die Qualitätsprüfung
    ("Kopf/Schultern angeschnitten")."""
    ones = np.full(src_shape[:2], 255, np.uint8)
    return cv2.warpAffine(ones, m, (out_w, out_h), flags=cv2.INTER_NEAREST, borderValue=0)
