"""SP-04a: Freistellung (Person vom Hintergrund trennen) mit rembg / ONNX Runtime.

Ausgabe ist eine Alpha-Maske (uint8, 0..255) in Größe des Eingabebildes.
Modelle lädt rembg beim ersten Aufruf nach ``~/.rembg/models`` (einmalig, ~40-170 MB).
Kantenverfeinerung/Farbsaum: matting.py; Modellvergleich: scripts/seg_benchmark.py (SP-07).
"""
from __future__ import annotations

import os
import threading
from functools import lru_cache

import cv2
import numpy as np
from PIL import Image

# rembg liest OMP_NUM_THREADS und setzt dann feste Thread-Zahlen. Ohne das versucht ONNX Runtime,
# Threads an Host-Kerne zu binden, was im LXC (cgroup-cpuset) Fehlermeldungen erzeugt.
os.environ.setdefault("OMP_NUM_THREADS", "4")


def _session_options():
    """ONNX-Runtime-Optionen für alle Freistellungsmodelle (SP-07b).

    Warum Arena aus: Die CPU-Speicher-Arena von ORT gibt Speicher nie an das System zurück und
    wächst bei jeder Inferenz weiter (Größen werden aufgerundet). Gemessen 2026-12-09 (astronaut.png):
    BiRefNet-lite 7.5 GB nach Lauf 1, Lauf 2 -> OOM bei 14 GB; ohne Arena stabil 6.7 GB Spitze und
    danach wieder ~0.6 GB. isnet: Spitze 1.7 -> 0.87 GB. Laufzeit unverändert (isnet 1.0 s, u2net 0.3 s).
    """
    import onnxruntime as ort
    so = ort.SessionOptions()
    so.enable_cpu_mem_arena = False
    so.enable_mem_pattern = False
    so.intra_op_num_threads = int(os.environ["OMP_NUM_THREADS"])
    so.inter_op_num_threads = 1
    return so


@lru_cache(maxsize=2)
def _session(model_name: str):
    from rembg import new_session  # Import hier: lädt ONNX Runtime erst bei Bedarf
    return new_session(model_name, sess_opts=_session_options())


# Große Modelle (BiRefNet: ~7 GB Zwischenspeicher je Inferenz, SP-07b) nur einzeln rechnen, sonst
# treiben zwei gleichzeitige Uploads den 16-GB-Container in den OOM-Killer. Kleine Modelle laufen parallel.
_HEAVY_LOCK = threading.Lock()


def _is_heavy(model_name: str) -> bool:
    return model_name.startswith("birefnet")


def person_mask(rgb: np.ndarray, model_name: str) -> np.ndarray:
    from rembg import remove
    session = _session(model_name)
    if _is_heavy(model_name):
        with _HEAVY_LOCK:
            mask = remove(Image.fromarray(rgb), session=session, only_mask=True, post_process_mask=False)
    else:
        mask = remove(Image.fromarray(rgb), session=session, only_mask=True, post_process_mask=False)
    alpha = np.asarray(mask.convert("L"))
    return refine_mask(alpha)


def refine_mask(alpha: np.ndarray) -> np.ndarray:
    """Kleine Störflecken entfernen und Kante minimal weichzeichnen.

    - Nur die größte zusammenhängende Vordergrundfläche behalten (Person); Inseln im
      Hintergrund (z. B. Möbel, die das Modell fälschlich erkennt) fallen weg.
    - Leichter Weichzeichner gegen "ausgefranste" Treppenkanten.
    """
    hard = (alpha > 127).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(hard, connectivity=8)
    if n > 2:
        biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
        alpha = np.where(labels == biggest, alpha, 0).astype(np.uint8)
    return cv2.GaussianBlur(alpha, (3, 3), 0)
