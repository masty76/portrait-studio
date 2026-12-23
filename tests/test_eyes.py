"""SP-53: „Augen geschlossen?“ – OFIQ-EyesOpen-Formel, Einbindung in die Prüfung, Fairness über Hauttöne.

Teil 1 (immer): Formel an synthetischen Landmarken, Hinweis in quality.check (Modell gemockt), nicht sperrend.
Teil 2 (wenn models/ADNet.onnx + Korpus da sind): echte Fotos – offene Augen (Testkorpus, 21 Bilder, alle Hauttöne)
lösen keinen Hinweis aus, geschlossene Augen (tests/corpus/eyes_manifest.json, ebenfalls nach Hautton gemischt)
schon. Bilder: ``python -m scripts.fetch_corpus`` (data/corpus, nicht im Git).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from portrait_studio.config import Settings
from portrait_studio.invites import BLOCKING
from portrait_studio.pipeline import detect, eyes, io

ROOT = Path(__file__).resolve().parent.parent
CFG = Settings()
MODEL = CFG.models_dir / CFG.adnet_model
CORPUS = CFG.data_dir / "corpus"
OPEN = json.loads((ROOT / "tests" / "corpus" / "manifest.json").read_text())
CLOSED = json.loads((ROOT / "tests" / "corpus" / "eyes_manifest.json").read_text())
# Im Testkorpus schaut eine Person stark nach unten, Lider halb zu (OFIQ im Spike SP-51: 26) -> Hinweis erwartet
OPEN_BUT_HINT = {"gegenlicht_hut"}


def _pts(eye_open: float) -> np.ndarray:
    """98 Landmarken eines frontalen Gesichts: Augenmitte y=100, Kinn y=300 (T=200), Lidabstand ``eye_open``."""
    p = np.zeros((98, 2), np.float32)
    for (a, b), cx in ((eyes.PAIRS_LEFT[1], 80), (eyes.PAIRS_RIGHT[1], 160)):
        p[a] = (cx, 100 - eye_open / 2)
        p[b] = (cx, 100 + eye_open / 2)
    for (a, b), cx in ((eyes.PAIRS_LEFT[0], 75), (eyes.PAIRS_LEFT[2], 85), (eyes.PAIRS_RIGHT[0], 155),
                       (eyes.PAIRS_RIGHT[2], 165)):
        p[a] = (cx, 100 - eye_open / 3)
        p[b] = (cx, 100 + eye_open / 3)
    p[60], p[64], p[68], p[72] = (65, 100), (95, 100), (145, 100), (175, 100)
    p[eyes.CHIN] = (120, 300)
    return p


def test_formula_matches_ofiq_sigmoid():
    raw, score = eyes.eyes_open_score(_pts(4.0))           # 4/200 = 0.02 = Sigmoid-Mitte
    assert raw == pytest.approx(0.02) and score == pytest.approx(50.0)
    assert eyes.eyes_open_score(_pts(16.0))[1] > 99         # weit offen
    assert eyes.eyes_open_score(_pts(0.0))[1] < 15          # zu
    # Das KLEINERE Auge zählt (ein Auge zu = Hinweis)
    p = _pts(16.0)
    for a, b in eyes.PAIRS_RIGHT:
        p[b] = p[a]
    assert eyes.eyes_open_score(p)[1] < 15


def test_hint_in_quality_check_not_blocking(monkeypatch, astronaut_bytes):
    from portrait_studio.pipeline import process
    monkeypatch.setattr(eyes, "eyes_open", lambda rgb, face, path: 12.0)
    res = process(astronaut_bytes, CFG, background="white")
    w = {x["code"]: x for x in res.meta["warnings"]}
    assert "eyes_closed" in w and w["eyes_closed"]["tip"]
    assert res.meta["metrics"]["eyes_open"] == 12.0
    assert "eyes_closed" not in BLOCKING                     # Hinweis, sperrt per Standard nicht
    monkeypatch.setattr(eyes, "eyes_open", lambda rgb, face, path: None)   # Modell fehlt -> still übersprungen
    assert "eyes_closed" not in {x["code"] for x in process(astronaut_bytes, CFG, background="white").meta["warnings"]}


def test_eyes_threshold_is_configurable():
    from portrait_studio import appsettings
    assert appsettings.QUALITY["q_eyes_open_min"][0] == "eyes_open_min"


def _score(path: Path) -> float:
    rgb = io.load_image(path.read_bytes(), CFG.max_input_side)
    face = detect.detect_face(rgb, CFG.models_dir / CFG.yunet_model, CFG.face_score_threshold)
    return eyes.eyes_open(rgb, face, MODEL)


needs_data = pytest.mark.skipif(
    not MODEL.is_file() or not all((CORPUS / i["file"]).exists() for i in OPEN + CLOSED),
    reason="ADNet-Modell oder Korpus fehlt – scripts/fetch-models.sh, python -m scripts.fetch_corpus")


@needs_data
@pytest.mark.slow
def test_open_and_closed_eyes_separated_fairly_across_skin_tones():
    """Fairness (docs/GRUNDSAETZE.md, ADR-020/025): offene Augen lösen in KEINER Hautton-Gruppe einen Hinweis aus,
    geschlossene Augen werden in JEDER Gruppe erkannt."""
    thr = CFG.eyes_open_min
    false_hint = {i["file"]: _score(CORPUS / i["file"]) for i in OPEN if Path(i["file"]).stem not in OPEN_BUT_HINT}
    missed = {i["file"]: _score(CORPUS / i["file"]) for i in CLOSED}
    assert not {k: v for k, v in false_hint.items() if v < thr}, "offene Augen als geschlossen gemeldet"
    assert not {k: v for k, v in missed.items() if v >= thr}, "geschlossene Augen nicht erkannt"
    for name in OPEN_BUT_HINT:
        assert _score(CORPUS / f"{name}.jpg") < thr
    # Beide Sätze decken alle Hautton-Gruppen ab
    for s in (OPEN, CLOSED):
        assert {i["skin_tone"] for i in s} == {"hell", "mittel", "dunkel"}


def test_eyes_manifest_complete():
    """Testsatz „Augen zu“: Quelle Commons, freie Lizenz (CC0/PD/CC BY/CC BY-SA, nie NC), Autor, Prüfsumme, Hautton."""
    for it in CLOSED:
        assert it["page"].startswith("https://commons.wikimedia.org/") and it["file"].startswith("eyes/")
        lic = it["license"].lower()
        assert ("cc0" in lic or "public domain" in lic or lic.startswith("cc by")) and "nc" not in lic
        assert it["author"] and len(it["sha256"]) == 64 and it["skin_tone"] in {"hell", "mittel", "dunkel"}
