"""SP-105: KI-Anbieter offen – weiterer Cloud-Dienst (OpenAI-kompatibel), eigener ComfyUI-Workflow, Lizenzhinweis je Modell.

Geprüft (ohne Netz): jeder Anbieter hat Art + Lizenzhinweis (FLUX: nicht-kommerziell, Qwen: Apache-2.0); Cloud-Dienst
nur mit https, Key verschlüsselt und nie zurückgegeben, Aufruf mit Adresse/Key/Modell des Dienstes (nicht OpenAI) und
ohne Namen; eigener Workflow nur mit Workflow, ohne Vorlage; Zählung in ai_usage als cloud:/lokal:.
"""
from __future__ import annotations

import io
import json
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import appsettings, auth
from portrait_studio.config import settings
from portrait_studio.pipeline import ai_provider, enhance_local, enhance_openai

from .test_api import anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def _wf() -> str:
    return enhance_local.default_workflow("comfyui-qwen")  # gültiger Workflow mit allen Platzhaltern


def test_every_provider_has_kind_and_license():
    assert set(ai_provider.INFO) == set(appsettings.PROVIDERS)
    for p, info in ai_provider.INFO.items():
        assert info["kind"] in ("cloud", "local") and len(info["license"]) > 30, p
        assert not info["url"] or info["url"].startswith("https://")
    assert "Non-Commercial" in ai_provider.INFO["comfyui-flux"]["license"]
    assert "Apache-2.0" in ai_provider.INFO["comfyui-qwen"]["license"]
    assert ai_provider.INFO["openai-compat"]["kind"] == "cloud" and ai_provider.INFO["comfyui-custom"]["kind"] == "local"


def test_settings_show_license_and_never_return_compat_key(admin):
    j = admin.get("/api/admin/settings").json()
    assert j["ai_provider_info"]["comfyui-flux"]["license"].startswith("FLUX.1 Kontext")
    assert admin.put("/api/admin/settings", json={"ai_compat_url": "http://ki.example.org/v1"}).status_code == 400
    assert admin.put("/api/admin/settings", json={"ai_compat_key": "mit leerzeichen"}).status_code == 400
    assert admin.put("/api/admin/settings", json={"ai_provider": "openai-compat"}).status_code == 400  # ohne Adresse
    r = admin.put("/api/admin/settings", json={"ai_compat_url": "https://ki.example.org/v1", "ai_compat_model": "edit-1",
                                               "ai_compat_key": "geheim-123", "ai_provider": "openai-compat",
                                               "ai_enabled": "1"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["ai_compat_key_set"] is True and "geheim-123" not in json.dumps(j)
    assert j["openai_available"] and j["ai_effective"]["model"] == "cloud:edit-1"
    con = auth.connect(api.AUTH_DB)
    stored = con.execute("SELECT value FROM app_settings WHERE key = 'ai_compat_key'").fetchone()[0]
    assert "geheim-123" not in stored  # verschlüsselt (ADR-011)
    cfg = api._ai_cfg()
    assert (cfg.ai_compat_url, cfg.ai_compat_key, cfg.ai_compat_model) == ("https://ki.example.org/v1", "geheim-123",
                                                                           "edit-1")
    admin.put("/api/admin/settings", json={"ai_provider": "openai"})


def test_compat_regenerate_uses_service_not_openai(admin, astronaut_bytes, monkeypatch):
    admin.put("/api/admin/settings", json={"ai_compat_url": "https://ki.example.org/v1", "ai_compat_model": "edit-1",
                                           "ai_compat_key": "geheim-123", "ai_provider": "openai-compat",
                                           "ai_enabled": "1"})
    calls = []

    def fake(rgb, key, model, prompt=None, usage_out=None, refs=None, base_url=None):
        calls.append((key, model, base_url, prompt))
        if usage_out is not None:
            usage_out.update(input_tokens=1, output_tokens=2, total_tokens=3)
        return rgb
    monkeypatch.setattr(enhance_openai, "enhance", fake)
    try:
        pid = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}).json()["id"]
        job = admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "ai"}).json()["job"]
        for _ in range(200):
            st = admin.get(f"/api/versions/regenerate/{job}").json()
            if not st["running"]:
                break
            time.sleep(0.05)
        assert st["ok"] == 1 and len(calls) == 1
        key, model, base_url, _prompt = calls[0]
        assert (key, model, base_url) == ("geheim-123", "edit-1", "https://ki.example.org/v1")
        con = auth.connect(api.AUTH_DB)
        assert con.execute("SELECT model FROM ai_usage ORDER BY id DESC LIMIT 1").fetchone()[0] == "cloud:edit-1"
    finally:
        admin.put("/api/admin/settings", json={"ai_provider": "openai"})


def test_openai_client_gets_base_url(monkeypatch):
    """enhance_openai.enhance reicht die Adresse an den OpenAI-Client weiter (ohne Adresse: OpenAI selbst)."""
    import base64

    import numpy as np
    import openai
    seen = []
    buf = io.BytesIO()
    Image.new("RGB", (1024, 1536), (90, 90, 90)).save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()

    class FakeClient:
        def __init__(self, **kw):
            seen.append(kw)
            self.images = self

        def edit(self, **kw):
            return type("R", (), {"usage": None, "data": [type("D", (), {"b64_json": b64})()]})()
    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    rgb = np.zeros((300, 200, 3), np.uint8)
    out = enhance_openai.enhance(rgb, "k", "m", base_url="https://ki.example.org/v1")
    enhance_openai.enhance(rgb, "k", "m")
    assert out.shape == rgb.shape
    assert seen[0]["base_url"] == "https://ki.example.org/v1" and "base_url" not in seen[1]


def test_custom_workflow_required_and_used(admin, monkeypatch):
    admin.put("/api/admin/settings", json={"local_ai_url": "http://gpu:8188"})
    r = admin.put("/api/admin/settings", json={"ai_provider": "comfyui-custom"})
    assert r.status_code == 400 and "Workflow" in r.json()["detail"]
    assert admin.get("/api/admin/local-ai/template/comfyui-custom").status_code == 404  # keine Vorlage
    assert admin.post("/api/admin/local-ai/check", json={"provider": "comfyui-custom"}).status_code == 400
    wf = _wf().strip()  # eigener Export (hier: Inhalt der Qwen-Vorlage; gespeichert wird getrimmt)
    r = admin.put("/api/admin/settings", json={"local_ai_workflow_custom": wf, "ai_provider": "comfyui-custom",
                                               "ai_enabled": "1"})
    assert r.status_code == 200, r.text
    cfg = api._ai_cfg()
    assert ai_provider.is_local(cfg) and ai_provider.workflow(cfg) == wf and ai_provider.available(cfg)
    assert ai_provider.model_name(cfg) == "lokal:comfyui-custom"
    seen = {}

    def fake_check(url, w):
        seen["wf"] = w
        return {"ok": True, "version": "x", "devices": [], "missing": []}
    monkeypatch.setattr(enhance_local, "check", fake_check)
    assert admin.post("/api/admin/local-ai/check", json={"provider": "comfyui-custom"}).status_code == 200
    assert seen["wf"] == wf
    assert admin.put("/api/admin/settings", json={"local_ai_workflow_custom": '{"a": 1}'}).status_code == 400
    admin.put("/api/admin/settings", json={"ai_provider": "openai"})


def test_reasons_per_provider():
    base = settings.model_copy(update={"openai_enabled": True})
    c = base.model_copy(update={"ai_provider": "openai-compat", "ai_compat_url": "https://x.example/v1"})
    assert not ai_provider.available(c) and "API-Key" in ai_provider.unavailable_reason(c)
    c = c.model_copy(update={"ai_compat_key": "k"})
    assert "Modell" in ai_provider.unavailable_reason(c)
    assert ai_provider.available(c.model_copy(update={"ai_compat_model": "m"}))
    own = base.model_copy(update={"ai_provider": "comfyui-custom", "local_ai_url": "http://gpu:8188", "local_ai_workflow": ""})
    assert not ai_provider.available(own) and "Workflow" in ai_provider.unavailable_reason(own)
    off = c.model_copy(update={"openai_enabled": False, "ai_compat_model": "m"})
    assert not ai_provider.available(off) and "ausgeschaltet" in ai_provider.unavailable_reason(off)
    unknown = base.model_copy(update={"ai_provider": "gibts-nicht"})
    assert ai_provider.provider(unknown) == "openai"


def test_settings_page_has_license_box_and_fields():
    from portrait_studio.config import PROJECT_DIR
    html = (PROJECT_DIR / "portrait_studio/static/settings.html").read_text()
    for needle in ('id="ai-license"', 'data-key="ai_compat_url"', 'data-key="ai_compat_key" data-secret="1"',
                   'data-key="local_ai_workflow_custom"', 'data-check="comfyui-custom"'):
        assert needle in html, needle
