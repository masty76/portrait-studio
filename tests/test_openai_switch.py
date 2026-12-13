"""Q4/SP-11: OpenAI-Veredelung ist ein-/ausschaltbar (Hauptschalter + Key + Opt-in pro Foto).
Es wird NIE wirklich an OpenAI gesendet – ``enhance`` ist in allen Tests ersetzt."""
from __future__ import annotations

import numpy as np

from portrait_studio.config import Settings
from portrait_studio.pipeline import enhance_openai, process


def test_available_needs_switch_and_key():
    assert not enhance_openai.available(Settings(openai_enabled=False, openai_api_key="k"))
    assert not enhance_openai.available(Settings(openai_enabled=True, openai_api_key=None))
    assert enhance_openai.available(Settings(openai_enabled=True, openai_api_key="k"))


def test_key_read_from_standard_env_name(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    assert Settings().openai_api_key == "sk-test"


def _fake_enhance(calls):
    def fake(rgb, key, model, prompt=None, usage_out=None):
        calls.append(key)
        return np.full_like(rgb, 128)
    return fake


def test_disabled_switch_never_calls_openai(monkeypatch, astronaut_bytes, fake_seg):
    calls = []
    monkeypatch.setattr(enhance_openai, "enhance", _fake_enhance(calls))
    cfg = Settings(openai_enabled=False, openai_api_key="sk-test")
    res = process(astronaut_bytes, cfg, enhance=True, seg_fn=fake_seg)
    assert calls == [] and res.meta["ai_enhanced"] is False
    assert any("ausgeschaltet" in w["text"] for w in res.meta["warnings"])


def test_enabled_but_not_requested_never_calls_openai(monkeypatch, astronaut_bytes, fake_seg):
    calls = []
    monkeypatch.setattr(enhance_openai, "enhance", _fake_enhance(calls))
    res = process(astronaut_bytes, Settings(openai_enabled=True, openai_api_key="sk-test"),
                  enhance=False, seg_fn=fake_seg)
    assert calls == [] and res.meta["ai_enhanced"] is False


def test_enabled_and_requested_is_flagged(monkeypatch, astronaut_bytes, fake_seg):
    calls = []
    monkeypatch.setattr(enhance_openai, "enhance", _fake_enhance(calls))
    res = process(astronaut_bytes, Settings(openai_enabled=True, openai_api_key="sk-test"),
                  enhance=True, seg_fn=fake_seg)
    assert calls == ["sk-test"] and res.meta["ai_enhanced"] is True


def test_openai_error_does_not_crash(monkeypatch, astronaut_bytes, fake_seg):
    """Regression 2026-11-10: 400 'model does not exist' führte zu HTTP 500."""
    def boom(rgb, key, model):
        raise RuntimeError("Error code: 400 - The model does not exist.")
    monkeypatch.setattr(enhance_openai, "enhance", boom)
    res = process(astronaut_bytes, Settings(openai_enabled=True, openai_api_key="sk-test"),
                  enhance=True, seg_fn=fake_seg)
    assert res.meta["ai_enhanced"] is False
    assert any(w["code"] == "enhance_failed" for w in res.meta["warnings"])
    assert res.image.shape[:2] == (res.meta["size"][1], res.meta["size"][0])


def test_pad_and_crop_roundtrip_keeps_frame():
    """4:5-Bild wird auf 2:3 aufgefüllt (nicht gestaucht) und exakt zurückgeschnitten."""
    rgb = np.random.default_rng(0).integers(0, 255, (1280, 1024, 3), dtype=np.uint8)
    padded, box = enhance_openai._pad_to_api(rgb)
    assert abs(padded.shape[0] / padded.shape[1] - 1536 / 1024) < 0.01
    assert np.array_equal(padded[box[1]:box[1] + 1280, box[0]:box[0] + 1024], rgb)
    api = np.asarray(__import__("PIL.Image", fromlist=["Image"]).fromarray(padded).resize((1024, 1536)))
    back = enhance_openai._crop_back(api, box, padded.shape[:2])
    assert back.shape == rgb.shape


def test_transparent_background_skips_openai(monkeypatch, astronaut_bytes, fake_seg):
    calls = []
    monkeypatch.setattr(enhance_openai, "enhance", _fake_enhance(calls))
    res = process(astronaut_bytes, Settings(openai_enabled=True, openai_api_key="sk-test"),
                  background="transparent", enhance=True, seg_fn=fake_seg)
    assert calls == [] and res.meta["ai_enhanced"] is False


def test_request_to_openai_contains_no_name_or_metadata(monkeypatch):
    """2026-11-11: Übermittlung in die USA ohne Personennamen. Geprüft wird die echte Anfrage an das SDK:
    nur Bild (PNG ohne EXIF/Textblöcke, fester Dateiname) + Prompt ohne ausgefüllte Platzhalter, kein user-Feld."""
    import base64
    import io
    import sys
    import types

    import numpy as np
    from PIL import Image

    sent = {}

    class FakeImages:
        def edit(self, **kw):
            sent.update(kw)
            out = io.BytesIO()
            Image.new("RGB", (enhance_openai.API_W, enhance_openai.API_H)).save(out, "PNG")
            return types.SimpleNamespace(usage=None, data=[types.SimpleNamespace(b64_json=base64.b64encode(out.getvalue()))])

    class FakeClient:
        def __init__(self, **kw):
            self.images = FakeImages()
    monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=FakeClient))
    rgb = np.full((500, 400, 3), 128, np.uint8)
    enhance_openai.enhance(rgb, "sk-x", "gpt-image-1", prompt="Retusche für {name}")
    assert set(sent) <= {"model", "image", "prompt", "size", "input_fidelity"}  # kein "user" o. ä.
    assert sent["prompt"] == "Retusche für {name}"            # Platzhalter wird nie ausgefüllt
    assert sent["image"].name == "portrait.png"
    sent["image"].seek(0)
    img = Image.open(sent["image"])
    assert not img.info.get("exif") and not any(k for k in img.info if k not in ("dpi",))  # keine Metadaten
