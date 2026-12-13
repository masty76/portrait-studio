"""SP-21: Browser-Vorprüfung (static/precheck.js) mit node – gleiche Bilder wie die Server-Kalibrierung.

Prüft: scharf vs. unscharf (Korpus, falls vorhanden), sehr dunkel, überstrahlt, zu klein – und Fairness:
ein normal beleuchtetes Foto mit dunkler Haut löst KEINEN Dunkel-Hinweis aus (Bewertung über das ganze Foto).
Ohne node wird übersprungen.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "portrait_studio/static/precheck.js"
CORPUS = ROOT / "data/corpus"

pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="node nicht installiert")


def run(rgb: np.ndarray, tmp_path: Path, orig: tuple[int, int] | None = None) -> dict:
    """Wie im Browser: auf ≤ 512 px verkleinern, RGBA an analyze() geben."""
    H, W = rgb.shape[:2]
    s = min(1.0, 512 / max(H, W))
    small = cv2.resize(rgb, (max(1, round(W * s)), max(1, round(H * s))), interpolation=cv2.INTER_AREA)
    raw = tmp_path / "img.raw"
    raw.write_bytes(np.dstack([small, np.full(small.shape[:2], 255, np.uint8)]).tobytes())
    W0, H0 = orig or (W, H)
    out = subprocess.run(["node", str(ROOT / "tests/js/precheck_check.js"), str(LIB), str(raw),
                          str(small.shape[1]), str(small.shape[0]), str(W0), str(H0)],
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def codes(r: dict) -> set[str]:
    return {h["code"] for h in r["hints"]}


def _portrait(skin: int, bg: int = 200, light: int = 235) -> np.ndarray:
    """Synthetisches Foto: Hintergrund, Kopf mit Hautfarbe skin, scharfe Details (Augen/Haare), helles Hemd."""
    rng = np.random.default_rng(0)
    img = np.full((1600, 1200, 3), bg, np.uint8)
    cv2.ellipse(img, (600, 650), (260, 340), 0, 0, 360, (skin, int(skin * 0.8), int(skin * 0.65)), -1)
    cv2.rectangle(img, (200, 1150), (1000, 1600), (light,) * 3, -1)
    for x in (500, 700):
        cv2.ellipse(img, (x, 600), (45, 20), 0, 0, 360, (250, 250, 250), -1)
        cv2.circle(img, (x, 600), 15, (20, 20, 20), -1)
    img = np.clip(img.astype(int) + rng.integers(-6, 7, img.shape), 0, 255).astype(np.uint8)
    return img


@pytest.mark.parametrize("skin", [60, 120, 200])
def test_normally_lit_any_skin_tone_no_hints(skin, tmp_path):
    assert codes(run(_portrait(skin), tmp_path)) == set()


def test_dark_photo(tmp_path):
    assert "too_dark" in codes(run((_portrait(120) * 0.18).astype(np.uint8), tmp_path))


def test_overexposed_photo(tmp_path):
    img = np.full((1600, 1200, 3), 255, np.uint8)
    cv2.circle(img, (600, 650), 200, (230, 200, 180), -1)
    assert "too_bright" in codes(run(img, tmp_path))


def test_small_photo(tmp_path):
    r = run(cv2.resize(_portrait(120), (300, 400)), tmp_path)
    assert "low_resolution" in codes(r) and r["hints"][0]["tip"]


def test_blurred_photo(tmp_path):
    img = cv2.GaussianBlur(_portrait(120), (0, 0), 6)
    assert "blurry" in codes(run(img, tmp_path))


@pytest.mark.skipif(not CORPUS.exists(), reason="Korpus fehlt")
def test_corpus_sharp_vs_blurred(tmp_path):
    """Kalibrierung: alle Korpusbilder scharf (kein Hinweis), mit Weichzeichner σ=1.5 px (bei 512 px) unscharf."""
    for p in sorted(CORPUS.glob("*.jpg")):
        rgb = cv2.cvtColor(cv2.imread(str(p)), cv2.COLOR_BGR2RGB)
        assert "blurry" not in codes(run(rgb, tmp_path)), p.name
        k = max(rgb.shape[:2]) / 512
        assert "blurry" in codes(run(cv2.GaussianBlur(rgb, (0, 0), 1.5 * k), tmp_path)), p.name
        assert not {"too_dark", "too_bright"} & codes(run(rgb, tmp_path)), p.name
