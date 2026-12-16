"""SP-76: Corporate Clothing per Vorgabebild – Alternative zur Text-Beschreibung (Auftrag 2026-12-16).

Die Administration lädt 1–4 Vorgabebilder hoch, auf denen ein Mensch die Firmenkleidung trägt (oder nur das
Kleidungsstück zu sehen ist). Bei der Kleidungs-Version (ADR-030: aus der KI-Veredelung) gehen diese Bilder als
zusätzliche Referenzen an die KI: „ziehe der Person aus Bild 1 genau diese Kleidung an“.

Datenschutz/Ethik (ADR-032):
- **Gesicht wird beim Hochladen abgeschnitten.** Gespeichert wird nur der Bereich unterhalb des Kinns. So gelangt
  das Gesicht der Vorlage-Person nie an die KI und kann nicht auf andere „übertragen“ werden; es werden auch keine
  Gesichtsdaten der Vorlage-Person dauerhaft gespeichert. Ohne erkanntes Gesicht (nur Kleidungsstück) bleibt das
  Bild ganz. Mehrere Gesichter -> abgelehnt (eindeutige Vorlage).
- Neu kodiert als PNG ohne EXIF/GPS, max. 1024 px; Dateiname zufällig. Ablage ``data/clothing_refs`` (nicht im Git).

Ein-/Ausgabe: ``add(dir, bytes, face_model)`` -> Name; ``names``, ``load_all`` (PNG-Bytes für die KI),
``fingerprint`` (ändert sich mit jedem Bild -> Kleidungs-Versionen werden als „veraltet“ erkannt), ``delete``.
"""
from __future__ import annotations

import hashlib
import io
import re
import uuid
from pathlib import Path

import numpy as np
from PIL import Image

from .pipeline import detect
from .pipeline.io import load_image

MAX_REFS = 4
MAX_SIDE = 1024
_NAME = re.compile(r"^[0-9a-f]{32}\.png$")


class RefError(ValueError):
    """Vorgabebild ungeeignet (Text für die Oberfläche)."""


def crop_below_face(rgb: np.ndarray, face_model: Path, score: float = 0.6) -> tuple[np.ndarray, bool]:
    """Gesicht entfernen: alles ab knapp unter dem Kinn behalten. Rückgabe (Bild, Gesicht_gefunden)."""
    try:
        face = detect.detect_face(rgb, face_model, score)
    except detect.NoFaceError:
        return rgb, False
    if face.n_faces > 1:
        raise RefError("Auf dem Vorgabebild sind mehrere Personen – bitte ein Bild mit genau einer Person.")
    x, y, w, h = face.box
    top = int(round(y + 1.08 * h))        # YuNet-Box endet etwa am Kinn; kleiner Rand, damit kein Kinn bleibt
    if rgb.shape[0] - top < 0.25 * rgb.shape[0]:
        raise RefError("Auf dem Vorgabebild ist zu wenig Kleidung zu sehen – bitte Oberkörper mit aufnehmen.")
    return rgb[max(top, 0):].copy(), True


def add(ref_dir: Path, data: bytes, face_model: Path) -> dict:
    """Vorgabebild prüfen, Gesicht abschneiden, als PNG speichern. Wirft RefError/InputError."""
    ref_dir.mkdir(parents=True, exist_ok=True)
    if len(names(ref_dir)) >= MAX_REFS:
        raise RefError(f"Höchstens {MAX_REFS} Vorgabebilder – bitte zuerst eines löschen.")
    rgb = load_image(data, MAX_SIDE)
    cut, had_face = crop_below_face(rgb, face_model)
    name = uuid.uuid4().hex + ".png"
    buf = io.BytesIO()
    Image.fromarray(cut).save(buf, format="PNG")
    tmp = ref_dir / (name + ".tmp")
    tmp.write_bytes(buf.getvalue())
    tmp.replace(ref_dir / name)
    return {"name": name, "face_removed": had_face}


def names(ref_dir: Path) -> list[str]:
    """Gespeicherte Vorgabebilder, älteste zuerst (Reihenfolge = Reihenfolge an die KI)."""
    if not ref_dir.is_dir():
        return []
    files = [p for p in ref_dir.iterdir() if _NAME.match(p.name)]
    return [p.name for p in sorted(files, key=lambda p: (p.stat().st_mtime, p.name))]


def path(ref_dir: Path, name: str) -> Path:
    """Pfad zu einem Vorgabebild; KeyError bei ungültigem/fehlendem Namen (kein Pfad-Trick möglich)."""
    if not _NAME.match(name) or not (ref_dir / name).is_file():
        raise KeyError(name)
    return ref_dir / name


def delete(ref_dir: Path, name: str) -> None:
    path(ref_dir, name).unlink()


def load_all(ref_dir: Path) -> list[bytes]:
    return [(ref_dir / n).read_bytes() for n in names(ref_dir)]


def fingerprint(ref_dir: Path) -> str:
    """Kurzer Hash über alle Vorgabebilder (Inhalt + Reihenfolge); '' ohne Bilder."""
    h = hashlib.sha256()
    ns = names(ref_dir)
    for n in ns:
        h.update(hashlib.sha256((ref_dir / n).read_bytes()).digest())
    return h.hexdigest()[:12] if ns else ""
