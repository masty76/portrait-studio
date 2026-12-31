"""SP-113: MODNet als drittes, sparsames Freistellungsmodell (Spike SP-104, ADR-043).

Geprüft: Vorverarbeitung (Vielfache von 32, Normierung), Maske in Originalgröße, Download mit SHA-256-Prüfung
(falsche Summe -> keine Datei bleibt liegen), kein Eingriff der Speicherbremse, Wahl in den Einstellungen.
Der echte Modelltest (slow) läuft nur, wenn ``models/modnet.onnx`` vorhanden ist; Hautton-Fairness mit MODNet prüft
``tests/test_corpus.py`` mit ``PS_TEST_SEG_MODEL=modnet`` (scripts/run-tests.sh --all).
"""
from __future__ import annotations

import hashlib
import io

import numpy as np
import pytest

from portrait_studio.pipeline import segment


class FakeSession:
    """Merkt sich die Eingabe und liefert eine Maske 'Mitte = Person' in Netzgröße."""

    def __init__(self):
        self.seen = None

    def get_inputs(self):
        return [type("I", (), {"name": "input"})()]

    def run(self, _out, feed):
        x = feed["input"]
        self.seen = x
        a = np.zeros((1, 1) + x.shape[2:], np.float32)
        h, w = x.shape[2:]
        a[..., h // 4: 3 * h // 4, w // 4: 3 * w // 4] = 1.0
        return [a]


def test_preprocessing_and_output_size():
    rgb = np.full((900, 700, 3), 255, np.uint8)
    sess = FakeSession()
    a = segment.modnet_alpha(rgb, sess)
    assert a.shape == (900, 700) and a.dtype == np.uint8
    _, c, h, w = sess.seen.shape
    assert c == 3 and h % 32 == 0 and w % 32 == 0 and min(h, w) == 512
    assert sess.seen.max() == pytest.approx(1.0) and sess.seen.dtype == np.float32  # weiß -> (1-0.5)/0.5
    assert a[450, 350] == 255 and a[10, 10] == 0


def test_tiny_image_still_valid():
    sess = FakeSession()
    a = segment.modnet_alpha(np.zeros((20, 9, 3), np.uint8), sess)
    assert a.shape == (20, 9) and min(sess.seen.shape[2:]) >= 32


def _fake_download(monkeypatch, payload: bytes):
    import urllib.request

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False
    monkeypatch.setattr(urllib.request, "urlopen", lambda url, timeout=0: Resp(payload))


def test_download_checks_sha256(tmp_path, monkeypatch):
    payload = b"onnx-bytes"
    monkeypatch.setitem(segment.LOCAL_MODELS, "modnet", {"file": "m.onnx", "url": "https://example.org/m.onnx",
                                                          "sha256": hashlib.sha256(payload).hexdigest()})
    _fake_download(monkeypatch, payload)
    p = segment.local_model_path("modnet", tmp_path)
    assert p.read_bytes() == payload and not list(tmp_path.glob("*.part"))


def test_download_wrong_sha_leaves_nothing(tmp_path, monkeypatch):
    monkeypatch.setitem(segment.LOCAL_MODELS, "modnet", {"file": "m.onnx", "url": "https://example.org/m.onnx",
                                                          "sha256": "0" * 64})
    _fake_download(monkeypatch, b"manipuliert")
    with pytest.raises(RuntimeError, match="Prüfsumme"):
        segment.local_model_path("modnet", tmp_path)
    assert list(tmp_path.iterdir()) == []  # weder Modell noch .part bleibt liegen


def test_pinned_revision_and_light():
    spec = segment.LOCAL_MODELS["modnet"]
    assert spec["url"].startswith("https://huggingface.co/") and "/resolve/main/" not in spec["url"]  # feste Revision
    assert len(spec["sha256"]) == 64
    assert not segment._is_heavy("modnet")
    assert segment.choose_model("modnet", 6500, free_mb=100) == "modnet"  # Speicherbremse greift nicht


def test_offered_in_settings_page():
    from portrait_studio import appsettings
    from portrait_studio.config import PROJECT_DIR
    assert "modnet" in appsettings.SEG_MODELS
    assert 'value="modnet"' in (PROJECT_DIR / "portrait_studio/static/settings.html").read_text()


@pytest.mark.slow
@pytest.mark.skipif(not segment.local_model_path("modnet", download=False).exists(), reason="models/modnet.onnx fehlt")
def test_real_mask_close_to_isnet(astronaut_bytes):
    """Echte MODNet-Maske auf dem Astronauten: Person erkannt und weitgehend deckungsgleich mit isnet."""
    from portrait_studio.pipeline import io as pio
    rgb = pio.load_image(astronaut_bytes, 1600)
    m = segment.person_mask(rgb, "modnet") > 127
    i = segment.person_mask(rgb, "isnet-general-use") > 127
    assert m.shape == rgb.shape[:2]
    assert 0.2 < m.mean() < 0.9
    iou = (m & i).sum() / (m | i).sum()
    assert iou > 0.85, iou
    segment.release_except({"isnet-general-use"})  # MODNet nicht im Testprozess behalten


def test_unavailable_model_falls_back_to_isnet(monkeypatch):
    """Scheitert das Laden (z. B. Download ohne Netz), rechnet die Freistellung mit isnet statt abzubrechen."""
    real = segment._session
    asked = []

    def session(name):
        asked.append(name)
        if name == "modnet":
            raise OSError("kein Netz")
        return real(name)
    monkeypatch.setattr(segment, "_session", session)
    rgb = np.full((64, 48, 3), 128, np.uint8)
    a = segment.person_mask(rgb, "modnet")
    assert asked == ["modnet", segment.FALLBACK_MODEL] and a.shape == (64, 48)
