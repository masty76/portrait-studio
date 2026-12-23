"""SP-08: Golden-Regressionstests über den Testkorpus (frei lizenzierte, diverse Portraits).

Voraussetzung: ``python -m scripts.fetch_corpus`` (Bilder in data/corpus, nicht im Git) – sonst übersprungen.
Sollwerte: tests/corpus/golden.json (``python -m scripts.corpus_golden --write`` nach BEWUSSTER Änderung,
Kontaktbogen data/qa/corpus_sheet.jpg vorher ansehen!).

Zwei Arten von Prüfungen:
1. Regression gegen Golden-Werte mit Toleranzen (Prüfbefunde exakt, Kennzahlen mit Spielraum).
2. Feste Invarianten unabhängig von Golden-Werten – v. a. Hautton-Fairness (docs/GRUNDSAETZE.md, ADR-016):
   dunkle Hauttöne werden weder aufgehellt noch strenger geprüft als helle.
"""
from __future__ import annotations

import json
import statistics
from functools import cache
from pathlib import Path

import pytest

from portrait_studio.config import Settings
from portrait_studio.invites import BLOCKING

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = json.loads((ROOT / "tests" / "corpus" / "manifest.json").read_text())
CFG_MODEL = Settings().seg_model
# Golden-Werte je Freistellungsmodell (8-GB-Grenze: Standardlauf mit isnet, BiRefNet nur mit --heavy)
GOLDEN_FILE = ROOT / "tests" / "corpus" / ("golden.json" if CFG_MODEL == "birefnet-general-lite"
                                           else f"golden-{CFG_MODEL}.json")
GOLDEN = json.loads(GOLDEN_FILE.read_text()) if GOLDEN_FILE.exists() else {"seg_model": None, "images": {}}
CFG = Settings()
CORPUS = CFG.data_dir / "corpus"
NAMES = [Path(i["file"]).stem for i in MANIFEST]
TONE = {Path(i["file"]).stem: i["skin_tone"] for i in MANIFEST}

pytestmark = [
    pytest.mark.slow,
    pytest.mark.skipif(not all((CORPUS / i["file"]).exists() for i in MANIFEST),
                       reason="Korpus fehlt – python -m scripts.fetch_corpus"),
    pytest.mark.skipif(CFG.seg_model != GOLDEN["seg_model"],
                       reason=f"Golden-Werte gelten für {GOLDEN['seg_model']}"),
]


@cache
def measured(name: str) -> dict:
    """Pipeline einmal je Bild (BiRefNet ~6 s) – Ergebnis für alle Tests wiederverwenden."""
    from scripts.corpus_golden import measure
    return measure(CORPUS / f"{name}.jpg", CFG)[0]


def test_manifest_complete():
    """Jedes Bild hat Quelle, freie Lizenz, Autor, Prüfsumme und Hautton-Gruppe; Golden deckt alle ab."""
    for it in MANIFEST:
        assert it["page"].startswith("https://commons.wikimedia.org/")
        assert "cc0" in it["license"].lower() or "public domain" in it["license"].lower()
        assert it["author"] and len(it["sha256"]) == 64
        assert it["skin_tone"] in {"hell", "mittel", "dunkel"}
    assert set(GOLDEN["images"]) == set(NAMES)
    tones = [i["skin_tone"] for i in MANIFEST]
    assert min(tones.count(t) for t in ("hell", "mittel", "dunkel")) >= 4   # Vielfalt bleibt erhalten


@pytest.mark.parametrize("name", NAMES)
def test_matches_golden(name):
    got, want = measured(name), GOLDEN["images"][name]
    assert got["warnings"] == want["warnings"]
    assert got["exposure_gain"] == pytest.approx(want["exposure_gain"], abs=0.05)
    for g, w in zip(got["wb_gains"], want["wb_gains"], strict=True):
        assert g == pytest.approx(w, abs=0.05)
    assert got["fg_frac"] == pytest.approx(want["fg_frac"], abs=0.03)
    assert got["halo"] <= want["halo"] + 4                     # Saum darf nicht deutlich schlechter werden
    if want["eye_dx"] is not None:
        assert got["eye_dx"] == pytest.approx(want["eye_dx"], abs=0.01)
        assert got["eye_dy"] == pytest.approx(want["eye_dy"], abs=0.01)
        assert got["eye_dist_rel"] == pytest.approx(want["eye_dist_rel"], abs=0.05)
        for g, w in zip(got["face_lab_out"], want["face_lab_out"], strict=True):
            assert g == pytest.approx(w, abs=3)


@pytest.mark.parametrize("name", NAMES)
def test_alignment_on_target(name):
    """Invariante: brauchbare Fotos landen mit den Augen auf der Sollposition (±2.5 % Bildbreite/-höhe)."""
    r = measured(name)
    if "head_turned" in r["warnings"]:
        pytest.skip("Profil wird abgelehnt – Ausrichtung nicht maßgeblich")
    assert r["eye_dx"] is not None, "Gesicht im fertigen Portrait nicht mehr erkennbar"
    assert abs(r["eye_dx"]) < 0.025 and abs(r["eye_dy"]) < 0.025
    # ±15 %: bei leicht gedrehtem Kopf (Yaw ~0.25) verkürzt sich der Augenabstand perspektivisch
    assert 0.85 < r["eye_dist_rel"] < 1.15


def _usable():
    return [n for n in NAMES if measured(n)["face_lab_out"] is not None]


def test_dark_skin_not_lightened():
    """ADR-016: dunkle Hauttöne bleiben dunkel – kein Gesicht der Gruppe wird um mehr als 6 L* aufgehellt,
    im Mittel höchstens 2 L* (Korpus 2026-12-09: Mittel +0.2, vorher bis +15 durch Gesichts-Zielwert + CLAHE)."""
    dl = [measured(n)["face_lab_out"][0] - measured(n)["face_lab_in"][0] for n in _usable() if TONE[n] == "dunkel"]
    assert max(dl) < 6
    assert statistics.mean(dl) < 2


def test_exposure_not_biased_by_skin_tone():
    """Belichtungsfaktor hängt von der Szene ab, nicht vom Hautton: dunkle Gruppe im Mittel nicht stärker
    aufgehellt als helle (Toleranz 0.05) und kein Gesicht der dunklen Gruppe am oberen Anschlag."""
    gains = {t: [measured(n)["exposure_gain"] for n in NAMES if TONE[n] == t] for t in ("hell", "dunkel")}
    assert statistics.mean(gains["dunkel"]) <= statistics.mean(gains["hell"]) + 0.05
    assert max(gains["dunkel"]) < CFG.exposure_gain_max


def test_no_dark_rejection_for_normally_lit_dark_skin():
    """Keine blockierende Belichtungs-Ablehnung wegen dunkler Haut (too_dark/too_bright) im Korpus."""
    for n in NAMES:
        if TONE[n] == "dunkel":
            assert not {"too_dark", "too_bright"} & set(measured(n)["warnings"]), n


def test_profile_is_rejected():
    """Profilaufnahme (gegenlicht_auto) wird blockiert (head_turned), frontale Fotos nie."""
    assert "head_turned" in measured("gegenlicht_auto")["warnings"]
    assert "head_turned" in BLOCKING
    assert [n for n in NAMES if "head_turned" in measured(n)["warnings"]] == ["gegenlicht_auto"]


def test_retouch_keeps_skin_tone():
    """SP-22: Retusche 'light' verändert den Hautton nicht – Farbe (a*, b*) im Gesicht praktisch gleich, Helligkeit
    nur durch Glanzminderung leicht (|ΔL*| < 2), und dunkle Haut wird im Mittel nicht anders behandelt als helle."""
    shifts = {n: measured(n)["retouch_dlab"] for n in NAMES if measured(n)["retouch_dlab"] is not None}
    assert len(shifts) >= len(NAMES) - 1
    for n, (dl, da, db) in shifts.items():
        assert abs(dl) < 2.0 and abs(da) < 0.5 and abs(db) < 0.5, (n, dl, da, db)
    mean_dl = {t: statistics.mean(v[0] for n, v in shifts.items() if TONE[n] == t) for t in ("hell", "dunkel")}
    assert abs(mean_dl["dunkel"] - mean_dl["hell"]) < 1.0
