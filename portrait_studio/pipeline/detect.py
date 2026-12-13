"""SP-02: Gesichtserkennung mit OpenCV YuNet (lokales ONNX-Modell, CPU).

Liefert das größte erkannte Gesicht mit Bounding-Box und 5 Landmarks:
rechtes Auge, linkes Auge, Nasenspitze, rechter / linker Mundwinkel
("rechts" = aus Sicht der Person, im Bild also links).
Modell: models/face_detection_yunet_2023mar.onnx (scripts/fetch-models.sh lädt es).
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np


class NoFaceError(ValueError):
    """Kein Gesicht gefunden – Nutzer soll neu fotografieren."""


@dataclass
class Face:
    box: tuple[float, float, float, float]  # x, y, w, h in Pixeln des Eingabebildes
    eye_r: np.ndarray                       # (x, y) – im Bild links
    eye_l: np.ndarray                       # (x, y) – im Bild rechts
    nose: np.ndarray
    mouth_r: np.ndarray
    mouth_l: np.ndarray
    score: float
    n_faces: int                            # wie viele Gesichter insgesamt erkannt wurden

    @property
    def eye_center(self) -> np.ndarray:
        return (self.eye_r + self.eye_l) / 2

    @property
    def eye_distance(self) -> float:
        return float(np.linalg.norm(self.eye_l - self.eye_r))

    @property
    def roll_deg(self) -> float:
        """Neigung der Augenlinie (0 = waagrecht)."""
        d = self.eye_l - self.eye_r
        return float(np.degrees(np.arctan2(d[1], d[0])))

    @property
    def yaw_ratio(self) -> float:
        """Kopfdrehung (SP-08): seitlicher Versatz der Nase zur Augenmitte, in Augenabständen.
        Frontal ~0, leicht gedreht bis ~0.3, Profil > 0.5 (Korpus 2026-12-09)."""
        u = (self.eye_l - self.eye_r) / max(self.eye_distance, 1e-6)
        return float(np.dot(self.nose - self.eye_center, u) / max(self.eye_distance, 1e-6))

    @property
    def pitch_ratio(self) -> float:
        """Kopfnicken (SP-15): Lage der Nasenspitze zwischen Augenmitte (0) und Mundmitte (1).
        Frontal 0.52–0.63 (Korpus 2026-12-10); Kopf im Nacken -> kleiner, Kinn auf der Brust -> größer.
        Reine Geometrie der Landmarks -> unabhängig von Hautfarbe/Licht."""
        v = (self.mouth_r + self.mouth_l) / 2 - self.eye_center
        n = float(np.linalg.norm(v))
        return float(np.dot(self.nose - self.eye_center, v) / max(n * n, 1e-6))

    def to_dict(self) -> dict:
        return {"box": [round(v, 1) for v in self.box], "score": round(self.score, 3),
                "eye_distance_px": round(self.eye_distance, 1), "roll_deg": round(self.roll_deg, 1),
                "yaw_ratio": round(self.yaw_ratio, 2), "pitch_ratio": round(self.pitch_ratio, 2),
                "n_faces": self.n_faces}


@lru_cache(maxsize=2)
def _detector(model_path: str, score_threshold: float):
    # Eingabegröße wird pro Bild per setInputSize gesetzt; hier nur Platzhalter.
    return cv2.FaceDetectorYN.create(model_path, "", (320, 320), score_threshold, 0.3, 5000)


def detect_face(rgb: np.ndarray, model_path: Path, score_threshold: float = 0.8) -> Face:
    h, w = rgb.shape[:2]
    # YuNet ist auf ~640 px schneller und robust; wir rechnen Koordinaten zurück.
    scale = min(1.0, 960 / max(h, w))
    small = cv2.resize(rgb, (round(w * scale), round(h * scale))) if scale < 1 else rgb
    det = _detector(str(model_path), score_threshold)
    det.setInputSize((small.shape[1], small.shape[0]))
    _, faces = det.detect(cv2.cvtColor(small, cv2.COLOR_RGB2BGR))  # YuNet erwartet BGR
    if faces is None or len(faces) == 0:
        raise NoFaceError("Kein Gesicht erkannt. Bitte frontal, gut beleuchtet und nicht zu weit weg fotografieren.")
    # Größtes Gesicht = Hauptperson (Fläche w*h)
    f = max(faces, key=lambda r: r[2] * r[3]) / scale
    f[14] *= scale  # Score (letzte Spalte) nicht skalieren
    pts = f[4:14].reshape(5, 2)
    return Face(box=tuple(map(float, f[0:4])), eye_r=pts[0], eye_l=pts[1], nose=pts[2],
                mouth_r=pts[3], mouth_l=pts[4], score=float(f[14]), n_faces=len(faces))
