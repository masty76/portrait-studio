"""SP-09: Live-Kamera – Bildaufbau-Hinweise (static/livecam.js framingHints) mit node; Einbindung in die Seiten."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "portrait_studio/static/livecam.js"


def hints(*cases):
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/livecam_check.js"), str(LIB)], input=json.dumps(list(cases)),
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def box(cx, cy, fh, w=320, h=240):
    """Gesicht mit Mittelpunkt (cx, cy) als Bildanteil und Höhe fh (Anteil der Bildhöhe), quadratisch."""
    s = fh * h
    return {"box": {"x": cx * w - s / 2, "y": cy * h - s / 2, "width": s, "height": s}, "w": w, "h": h}


def test_well_framed_no_hints():
    assert hints(box(0.5, 0.38, 0.32)) == [[]]


def test_size_and_position_hints():
    small, big, left, low, none = hints(box(0.5, 0.38, 0.12), box(0.5, 0.4, 0.6), box(0.2, 0.38, 0.32),
                                        box(0.5, 0.7, 0.32), {"box": None, "w": 320, "h": 240})
    assert any("Näher" in t for t in small)
    assert any("weiter weg" in t for t in big)
    assert any("links" in t for t in left)
    assert any("höher" in t for t in low)
    assert any("Kein Gesicht" in t for t in none)


def test_mirrored_selfie_swaps_direction():
    normal, mirrored = hints(box(0.2, 0.38, 0.32), {**box(0.2, 0.38, 0.32), "mirrored": True})
    assert any("links" in t for t in normal) and any("rechts" in t for t in mirrored)


def test_pages_include_livecam():
    src = (ROOT / "portrait_studio/static/invite.html").read_text()
    assert "/livecam.js" in src and "livecam.supported()" in src
