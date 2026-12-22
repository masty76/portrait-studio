"""SP-04a: Freistellung (Person vom Hintergrund trennen) mit rembg / ONNX Runtime.

Ausgabe ist eine Alpha-Maske (uint8, 0..255) in Größe des Eingabebildes.
Modelle lädt rembg beim ersten Aufruf nach ``~/.rembg/models`` (einmalig, ~40-170 MB).
Kantenverfeinerung/Farbsaum: matting.py; Modellvergleich: scripts/seg_benchmark.py (SP-07).
"""
from __future__ import annotations

import os
import threading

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


# Geladene ONNX-Sitzungen je Modellname. Eigenes Dict statt lru_cache, damit beim Modellwechsel in den
# Einstellungen (SP-54) gezielt das nicht mehr gebrauchte Modell freigegeben werden kann ("nur eins im Speicher").
_SESSIONS: dict[str, object] = {}
_SESSIONS_LOCK = threading.Lock()


def _session(model_name: str):
    with _SESSIONS_LOCK:
        sess = _SESSIONS.get(model_name)
        if sess is None:
            from rembg import new_session  # Import hier: lädt ONNX Runtime erst bei Bedarf
            sess = _SESSIONS[model_name] = new_session(model_name, sess_opts=_session_options())
        return sess


def release_except(keep: set[str]) -> list[str]:
    """Alle geladenen Modelle außer ``keep`` freigeben (SP-54). Gibt die freigegebenen Namen zurück.

    Eine laufende Inferenz hält ihre eigene Referenz und läuft zu Ende; der Speicher wird danach frei.
    """
    with _SESSIONS_LOCK:
        gone = [m for m in _SESSIONS if m not in keep]
        for m in gone:
            del _SESSIONS[m]
    if gone:
        import gc
        gc.collect()  # ORT-Sitzung sofort zerstören statt auf die nächste GC-Runde zu warten
    return gone


def loaded_models() -> list[str]:
    with _SESSIONS_LOCK:
        return sorted(_SESSIONS)


# Große Modelle (BiRefNet: ~7 GB Zwischenspeicher je Inferenz, SP-07b) nur einzeln rechnen, sonst
# treiben zwei gleichzeitige Uploads den 16-GB-Container in den OOM-Killer. Kleine Modelle laufen parallel.
_HEAVY_LOCK = threading.Lock()


def _is_heavy(model_name: str) -> bool:
    return model_name.startswith("birefnet")


FALLBACK_MODEL = "isnet-general-use"


def mem_available_mb() -> int:
    """Freier Arbeitsspeicher laut /proc/meminfo (im LXC via lxcfs = Container-Grenze). -1 wenn unbekannt."""
    try:
        for line in open("/proc/meminfo", encoding="ascii"):
            if line.startswith("MemAvailable:"):
                return int(line.split()[1]) // 1024
    except OSError:
        pass
    return -1


def effective_model(model_name: str, min_free_mb: int, free_mb: int | None = None) -> str:
    """Welches Modell die Speicherbremse JETZT nehmen würde – ohne Log (für Anzeige in /healthz, Einstellungen; SP-90)."""
    if not _is_heavy(model_name):
        return model_name
    free = mem_available_mb() if free_mb is None else free_mb
    return FALLBACK_MODEL if 0 <= free < min_free_mb else model_name


def choose_model(model_name: str, min_free_mb: int, free_mb: int | None = None) -> str:
    """Speicherbremse (v1.5.1): Ein schweres Modell nur rechnen, wenn genug RAM frei ist, sonst das leichte isnet.

    Warum: BiRefNet-lite braucht ~6.7 GB zusätzlich (SP-90). Ist der Speicher knapp (anderer Upload, RAM-tmpfs voll,
    Testlauf, oder schlicht 8-GB-Container), beendet der OOM-Killer sonst den ganzen Dienst – der Upload endet im
    Browser mit "Failed to fetch". Ein etwas weniger feiner Haarsaum ist besser als ein Absturz.
    """
    free = mem_available_mb() if free_mb is None else free_mb
    chosen = effective_model(model_name, min_free_mb, free)
    if chosen != model_name:
        import logging
        logging.getLogger(__name__).warning("Nur %d MB frei (< %d) – Freistellung mit %s statt %s",
                                            free, min_free_mb, chosen, model_name)
    return chosen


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
