"""SP-33: Bild-KI in den Einstellungen – Schalter/Modell/Key (verschlüsselt), Token-Zähler, Modell-Liste, Kosten."""
from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio.pipeline import enhance_openai

from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(api.settings, "openai_enabled", False)
    monkeypatch.setattr(api.settings, "openai_api_key", None)
    return login(TestClient(api.app), "admin")


def fake_enhance(calls, tokens=(100, 4000)):
    def fake(rgb, key, model, prompt=None, usage_out=None):
        calls.append((key, model))
        if usage_out is not None:
            usage_out.update(input_tokens=tokens[0], output_tokens=tokens[1], total_tokens=sum(tokens))
        return rgb
    return fake


def test_gui_switch_key_and_model(admin, client, astronaut_bytes, monkeypatch):  # noqa: F811
    calls = []
    monkeypatch.setattr(enhance_openai, "enhance", fake_enhance(calls))
    assert client.get("/api/presets").json()["enhance_available"] is False
    j = admin.put("/api/admin/settings", json={"ai_enabled": "1", "openai_api_key": "sk-test-123",
                                               "ai_model": "gpt-image-1.5"}).json()
    assert j["openai_api_key_set"] and "openai_api_key" not in j
    assert j["ai_effective"] == {"enabled": True, "model": "gpt-image-1.5", "key_source": "einstellungen",
                                 "env_enabled": False}
    assert b"sk-test-123" not in api.AUTH_DB.read_bytes()
    assert client.get("/api/presets").json()["enhance_available"] is True
    r = client.post("/api/process", files={"file": ("a.png", astronaut_bytes)},
                    data={"enhance": "true", "group": "bewohnende", "background": "white"})
    assert r.status_code == 200 and r.json()["ai_enhanced"] and calls == [("sk-test-123", "gpt-image-1.5")]
    admin.put("/api/admin/settings", json={"ai_enabled": "0"})
    assert client.get("/api/presets").json()["enhance_available"] is False


def test_validation(admin):
    for body in ({"ai_enabled": "ja"}, {"ai_provider": "gemini"}, {"ai_model": "a b"},
                 {"openai_api_key": "falsch"}, {"openai_admin_key": "sk- mit leer"}):
        assert admin.put("/api/admin/settings", json=body).status_code == 400, body


def test_token_counter(admin, client, astronaut_bytes, monkeypatch):  # noqa: F811
    from datetime import datetime

    from portrait_studio import ai_usage
    fixed = datetime(2026, 6, 15, 12, 0).timestamp()  # Mitte des Tages/Monats: Lauf über Mitternacht unkritisch
    monkeypatch.setattr(ai_usage, "_now", lambda: fixed)
    monkeypatch.setattr(enhance_openai, "enhance", fake_enhance([], (150, 4500)))
    admin.put("/api/admin/settings", json={"ai_enabled": "1", "openai_api_key": "sk-x"})
    for _ in range(2):
        client.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"enhance": "true"})
    client.post("/api/process", files={"file": ("a.png", astronaut_bytes)})  # ohne KI -> kein Eintrag

    def boom(*a, **k):
        raise RuntimeError("quota exceeded")
    monkeypatch.setattr(enhance_openai, "enhance", boom)
    r = client.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"enhance": "true"})
    assert r.status_code == 200 and not r.json()["ai_enhanced"]
    u = admin.get("/api/admin/ai/usage").json()
    assert u["month"] == {"calls": 3, "ok": 2, "input_tokens": 300, "output_tokens": 9000, "total_tokens": 9300}
    assert u["today"]["calls"] == 3 and u["total"]["total_tokens"] == 9300
    assert u["month_by_model"][0]["calls"] == 3
    assert u["recent"][0]["ok"] == 0 and "quota" in u["recent"][0]["error"] and u["recent"][0]["username"] == "anna"
    assert client.get("/api/admin/ai/usage").status_code == 403


def test_models_and_costs(admin, monkeypatch):
    assert admin.get("/api/admin/ai/models").status_code == 400  # kein Key
    admin.put("/api/admin/settings", json={"openai_api_key": "sk-x"})
    monkeypatch.setattr(enhance_openai, "list_image_models", lambda key: ["gpt-image-2", "gpt-image-1.5"])
    j = admin.get("/api/admin/ai/models").json()
    assert j["models"] == ["gpt-image-2", "gpt-image-1.5"]
    assert admin.get("/api/admin/ai/costs").status_code == 400  # kein Admin-Key
    admin.put("/api/admin/settings", json={"openai_admin_key": "sk-admin-x"})
    seen = []
    monkeypatch.setattr(enhance_openai, "month_costs", lambda key, start: seen.append(key) or {"amount": 1.23, "currency": "usd"})
    j = admin.get("/api/admin/ai/costs").json()
    assert j["amount"] == 1.23 and seen == ["sk-admin-x"]


def test_month_costs_parses_api(monkeypatch):
    import httpx
    pages = [{"data": [{"results": [{"amount": {"value": 0.5, "currency": "usd"}}]}], "has_more": True, "next_page": "p2"},
             {"data": [{"results": [{"amount": {"value": 1.25, "currency": "usd"}}, {"amount": None}]}], "has_more": False}]

    def handler(request):
        assert request.headers["authorization"] == "Bearer sk-admin"
        return httpx.Response(200, json=pages.pop(0))
    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    assert enhance_openai.month_costs("sk-admin", 0) == {"amount": 1.75, "currency": "usd"}
