"""SP-77: Lokale Bild-KI über ComfyUI (vorbereitet) – OpenAI bleibt der aktive Standard.

Prüft mit einem simulierten ComfyUI-Server (httpx.MockTransport, kein Netz): Workflow-Vorlagen gültig und mit
Platzhaltern; Ablauf Upload -> /prompt -> /history -> /view, Ergebnis in Eingabegröße, Vorgabebilder als Referenzen,
neutrale Dateinamen; Verbindungstest meldet fehlende Modelldateien; Standard-Anbieter ist OpenAI; Umschalten auf
lokal nur mit Server-Adresse; Neu-Erzeugung nutzt dann die lokale KI und zählt sie ohne Tokens.
"""
from __future__ import annotations

import io
import json
import time

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import appsettings, auth
from portrait_studio.config import settings
from portrait_studio.pipeline import ai_provider, enhance_local, enhance_openai

from .test_api import anon, login  # noqa: F401 – Fixtures


def _png(w, h, color=(10, 200, 30)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, format="PNG")
    return buf.getvalue()


class FakeComfy:
    """Minimaler ComfyUI-Server: merkt Uploads und den eingereichten Workflow."""

    def __init__(self, models=None):
        self.uploads: list[str] = []
        self.prompt: dict | None = None
        self.polls = 0
        self.models = models or {}

    def __call__(self, req: httpx.Request) -> httpx.Response:
        p = req.url.path
        if p == "/upload/image":
            name = req.content.split(b'filename="', 1)[1].split(b'"', 1)[0].decode()
            self.uploads.append(name)
            return httpx.Response(200, json={"name": name, "subfolder": "", "type": "input"})
        if p == "/prompt":
            self.prompt = json.loads(req.content)["prompt"]
            return httpx.Response(200, json={"prompt_id": "abc"})
        if p == "/history/abc":
            self.polls += 1
            if self.polls < 2:
                return httpx.Response(200, json={})
            return httpx.Response(200, json={"abc": {"status": {"status_str": "success", "completed": True},
                                                     "outputs": {"14": {"images": [{"filename": "out.png", "subfolder": "",
                                                                                     "type": "output"}]}}}})
        if p == "/view":
            return httpx.Response(200, content=_png(832, 1040))   # andere Größe als die Eingabe
        if p == "/system_stats":
            return httpx.Response(200, json={"system": {"comfyui_version": "0.3.60"},
                                             "devices": [{"name": "cuda:0 RTX 4090", "vram_total": 24 * 2**30}]})
        if p.startswith("/models/"):
            return httpx.Response(200, json=self.models.get(p.split("/")[-1], []))
        return httpx.Response(404)


@pytest.mark.parametrize("provider", sorted(enhance_local.TEMPLATES))
def test_templates_valid(provider):
    text = enhance_local.default_workflow(provider)
    wf = enhance_local.parse_workflow(text)
    assert "{{REF_IMAGE_1}}" in text and "{{SEED}}" in text
    filled = enhance_local.fill(wf, {"{{INPUT_IMAGE}}": "a.png", "{{REF_IMAGE_1}}": "b.png", "{{PROMPT}}": "x",
                                     "{{SEED}}": 7})
    assert "{{" not in json.dumps(filled) and "{{" in json.dumps(wf)          # Original unverändert
    assert any(n["class_type"] == "SaveImage" for n in wf.values())


def test_parse_rejects_ui_format_and_missing_placeholders():
    with pytest.raises(enhance_local.LocalAIError):
        enhance_local.parse_workflow('{"nodes": [], "links": []}')
    with pytest.raises(enhance_local.LocalAIError):
        enhance_local.parse_workflow('{"1": {"class_type": "LoadImage", "inputs": {"image": "x.png"}}}')
    with pytest.raises(enhance_local.LocalAIError):
        enhance_local.parse_workflow("kein json")


def test_enhance_roundtrip_with_refs():
    srv = FakeComfy()
    rgb = np.full((1280, 1024, 3), 120, np.uint8)
    usage: dict = {}
    out = enhance_local.enhance(rgb, "http://gpu:8188", enhance_local.default_workflow("comfyui-qwen"), "Bitte",
                                refs=[_png(50, 60)], usage_out=usage, poll=0, transport=httpx.MockTransport(srv))
    assert out.shape == rgb.shape and tuple(out[0, 0]) == (10, 200, 30)
    assert len(srv.uploads) == 2 and srv.uploads[0].endswith("-portrait.png") and srv.uploads[1].endswith("-kleidung-1.png")
    assert srv.prompt["4"]["inputs"]["image"] == srv.uploads[0] and srv.prompt["5"]["inputs"]["image"] == srv.uploads[1]
    assert srv.prompt["7"]["inputs"]["prompt"] == "Bitte" and isinstance(srv.prompt["12"]["inputs"]["seed"], int)
    assert usage["total_tokens"] == 0 and "seconds" in usage
    # ohne Vorgabebild: Referenz-Platzhalter bekommt das Portrait
    srv2 = FakeComfy()
    enhance_local.enhance(rgb, "http://gpu:8188", enhance_local.default_workflow("comfyui-qwen"), "x", poll=0,
                          transport=httpx.MockTransport(srv2))
    assert srv2.prompt["5"]["inputs"]["image"] == srv2.uploads[0] and len(srv2.uploads) == 1


def test_check_reports_missing_models():
    wf = enhance_local.default_workflow("comfyui-flux")
    srv = FakeComfy(models={"diffusion_models": ["flux1-dev-kontext_fp8_scaled.safetensors"], "vae": ["ae.safetensors"],
                            "text_encoders": ["clip_l.safetensors"]})
    r = enhance_local.check("http://gpu:8188", wf, transport=httpx.MockTransport(srv))
    assert r["ok"] is False and r["missing"] == ["text_encoders/t5xxl_fp8_e4m3fn_scaled.safetensors"]
    assert r["devices"] == [{"name": "cuda:0 RTX 4090", "vram_gb": 24.0}] and r["version"] == "0.3.60"


def test_provider_default_is_openai(anon):  # noqa: F811
    cfg = api._ai_cfg()
    assert cfg.ai_provider == "openai" and not ai_provider.is_local(cfg)
    assert appsettings.DEFAULTS["ai_provider"] == "openai"
    local = settings.model_copy(update={"ai_provider": "comfyui-flux", "openai_enabled": True, "local_ai_url": ""})
    assert not ai_provider.available(local) and "Server-Adresse" in ai_provider.unavailable_reason(local)
    assert ai_provider.available(local.model_copy(update={"local_ai_url": "http://gpu:8188"}))
    assert ai_provider.model_name(local) == "lokal:comfyui-flux"


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    return login(TestClient(api.app), "admin")


def test_switch_to_local_and_regenerate(admin, astronaut_bytes, monkeypatch):
    assert admin.put("/api/admin/settings", json={"ai_provider": "comfyui-qwen"}).status_code == 400   # ohne Adresse
    assert admin.put("/api/admin/settings", json={"local_ai_url": "ftp://x"}).status_code == 400
    assert admin.put("/api/admin/settings", json={"local_ai_workflow_qwen": '{"a": 1}'}).status_code == 400
    r = admin.put("/api/admin/settings", json={"local_ai_url": "http://gpu:8188", "ai_provider": "comfyui-qwen",
                                               "ai_enabled": "1"})
    assert r.status_code == 200, r.text
    calls = []

    def fake_local(rgb, url, workflow, prompt, refs=None, usage_out=None, timeout=600):
        calls.append({"url": url, "qwen": "TextEncodeQwenImageEditPlus" in workflow, "refs": len(refs or [])})
        usage_out.update(input_tokens=0, output_tokens=0, total_tokens=0)
        return rgb

    monkeypatch.setattr(enhance_local, "enhance", fake_local)
    monkeypatch.setattr(enhance_openai, "enhance", lambda *a, **k: pytest.fail("OpenAI darf nicht gerufen werden"))
    pid = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}).json()["id"]
    job = admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "ai"}).json()["job"]
    for _ in range(200):
        st = admin.get(f"/api/versions/regenerate/{job}").json()
        if not st["running"]:
            break
        time.sleep(0.05)
    assert st["ok"] == 1 and calls == [{"url": "http://gpu:8188", "qwen": True, "refs": 0}]
    con = auth.connect(api.AUTH_DB)
    assert con.execute("SELECT model FROM ai_usage ORDER BY id DESC LIMIT 1").fetchone()[0] == "lokal:comfyui-qwen"
    # zurück auf OpenAI
    assert admin.put("/api/admin/settings", json={"ai_provider": "openai"}).status_code == 200
    assert api._ai_cfg().ai_provider == "openai"


def test_check_endpoint(admin, monkeypatch):
    assert admin.post("/api/admin/local-ai/check", json={"provider": "comfyui-qwen"}).status_code == 400   # keine Adresse
    seen = {}

    def fake_check(url, wf):
        seen.update(url=url, qwen="qwen_image" in wf)
        return {"ok": True, "version": "x", "devices": [], "missing": []}

    monkeypatch.setattr(enhance_local, "check", fake_check)
    r = admin.post("/api/admin/local-ai/check", json={"provider": "comfyui-qwen", "url": "http://gpu:8188"})
    assert r.status_code == 200 and seen == {"url": "http://gpu:8188", "qwen": True}
    assert admin.get("/api/admin/local-ai/template/comfyui-flux").json()["1"]["class_type"] == "UNETLoader"
    assert TestClient(api.app).post("/api/admin/local-ai/check", json={}).status_code in (401, 403)
