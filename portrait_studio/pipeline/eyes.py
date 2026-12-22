"""SP-53: „Augen geschlossen?“ – 98 Gesichtslandmarken (ADNet) + EyesOpen-Formel aus OFIQ (ISO/IEC 29794-5).

Warum so: Die 5 YuNet-Punkte reichen nicht, um schmale von geschlossenen Augen zu unterscheiden (ADR-020).
OFIQ (BSI, Referenz-Implementierung der Norm) misst die Lidöffnung an ADNet-Landmarken; im Spike SP-51 trennte
das sauber und ohne Benachteiligung dunkler Haut (ADR-025). Statt ganz OFIQ (+1 GB) nur dieses eine Merkmal:
ADNet-ONNX (MIT, 52 MB, ~0.13 s, ~170 MB RAM) + die OFIQ-Formel.

Formel (OFIQ ``EyesOpen.cpp``, ``adnet_FaceMap.h``, ``utils.cpp::tmetric``):
  Öffnung je Auge = größter Abstand der Lidpaare (61,67) (62,66) (63,65) bzw. (69,75) (70,74) (71,73)
  roh = Öffnung des KLEINEREN Auges / T,  T = Abstand Augenmitte (Mitte der Augenwinkel 60/64, 68/72) -> Kinn (16)
  Wert = 100 / (1 + exp(-(roh - 0.02) / 0.01))   (0..100, 50 bei roh = 0.02)
Reine Geometrie der Landmarken: unabhängig von Hautfarbe und Licht (Fairness-Test tests/test_eyes.py + Korpus).

Vorverarbeitung wie OFIQ ``adnet_landmarks.cpp``: quadratischer Gesichtsausschnitt (hier aus der YuNet-Box, mit
Schwarzrand außerhalb des Fotos), Größe 256×256, RGB, Werte 2/255·x − 1, Kanäle getrennt; Ausgabe [-1,1] -> Pixel.

Grenzen: Hinweis, nicht sperrend (Standard). Blick stark nach unten wirkt wie halb geschlossen. Fehlt das Modell
(``scripts/fetch-models.sh`` lädt es), wird die Prüfung still übersprungen.
"""
from __future__ import annotations

import math
import threading
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from .detect import Face

INPUT = 256
PAIRS_LEFT = ((61, 67), (62, 66), (63, 65))    # Auge im Bild links (rechtes Auge der Person)
PAIRS_RIGHT = ((69, 75), (70, 74), (71, 73))
CORNERS_LEFT, CORNERS_RIGHT, CHIN = (60, 64), (68, 72), 16
SIGMOID_X0, SIGMOID_W = 0.02, 0.01             # OFIQ-Standard für EyesOpen

_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def _session(model_path: str):
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.enable_cpu_mem_arena = False   # wie segment.py: Speicher nach der Inferenz wieder freigeben
    so.enable_mem_pattern = False
    so.intra_op_num_threads = 2
    return ort.InferenceSession(model_path, so, providers=["CPUExecutionProvider"])


def available(model_path: Path) -> bool:
    return model_path.is_file()


def landmarks98(rgb: np.ndarray, box, model_path: Path) -> np.ndarray:
    """98 Landmarken (x, y) in Pixeln des Eingabebildes (WFLW-Reihenfolge)."""
    x, y, w, h = box
    side = max(w, h)
    x0, y0, s = int(round(x + w / 2 - side / 2)), int(round(y + h / 2 - side / 2)), max(int(round(side)), 8)
    # Ausschnitt darf über den Bildrand gehen -> mit Schwarz auffüllen (wie OFIQ makeSquareBoundingBoxWithPadding)
    H, W = rgb.shape[:2]
    crop = np.zeros((s, s, 3), np.uint8)
    sx0, sy0, sx1, sy1 = max(x0, 0), max(y0, 0), min(x0 + s, W), min(y0 + s, H)
    if sx1 > sx0 and sy1 > sy0:
        crop[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = rgb[sy0:sy1, sx0:sx1]
    inp = cv2.resize(crop, (INPUT, INPUT), interpolation=cv2.INTER_LINEAR).astype(np.float32) * (2 / 255) - 1
    sess = _session(str(model_path))
    with _LOCK:  # eine Sitzung, nacheinander (klein und schnell, spart Speicher)
        out = sess.run(None, {sess.get_inputs()[0].name: inp.transpose(2, 0, 1)[None]})[-1][0]  # letzte Ausgabe wie OFIQ
    return (out + 1) / 2 * (INPUT - 1) * (s / INPUT) + np.array([x0, y0], np.float32)


def eyes_open_score(pts: np.ndarray) -> tuple[float, float]:
    """(roh, Wert 0..100) nach OFIQ EyesOpen; kleineres Auge zählt."""
    def opening(pairs):
        return max(float(np.linalg.norm(pts[a] - pts[b])) for a, b in pairs)
    mid = ((pts[CORNERS_LEFT[0]] + pts[CORNERS_LEFT[1]]) / 2 + (pts[CORNERS_RIGHT[0]] + pts[CORNERS_RIGHT[1]]) / 2) / 2
    t = max(float(np.linalg.norm(pts[CHIN] - mid)), 1e-6)
    raw = min(opening(PAIRS_LEFT), opening(PAIRS_RIGHT)) / t
    z = max(min((raw - SIGMOID_X0) / SIGMOID_W, 50.0), -50.0)
    return raw, 100.0 / (1.0 + math.exp(-z))


def eyes_open(rgb: np.ndarray, face: Face, model_path: Path) -> float | None:
    """EyesOpen-Wert 0..100 (gerundet) oder None, wenn das Modell fehlt."""
    if not available(model_path):
        return None
    return round(eyes_open_score(landmarks98(rgb, face.box, model_path))[1], 1)
