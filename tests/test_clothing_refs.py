"""SP-76: Corporate Clothing per Vorgabebild (Alternative zur Beschreibung).

Prüft: Gesicht der Vorlage wird beim Hochladen abgeschnitten (gespeichertes Bild enthält kein Gesicht); Bild ohne
Gesicht bleibt ganz; höchstens 4 Bilder; nur Admins; Kleidungs-Version im Modus „Vorgabebild“ schickt die Bilder als
Referenzen mit der Vorgabebild-Anweisung; neues Vorgabebild -> Kleidungs-Version veraltet; ohne Bilder gilt die
Beschreibung.
"""
from __future__ import annotations

import io
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import appsettings, auth, clothing_refs
from portrait_studio.config import settings
from portrait_studio.pipeline import detect, enhance_openai

from .test_api import anon, login  # noqa: F401 – Fixtures

FACE_MODEL = settings.models_dir / settings.yunet_model
CALLS: list[dict] = []


def _png(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="PNG")
    return buf.getvalue()


def _shirt() -> bytes:
    """Kleidungsstück ohne Gesicht (einfarbige Fläche mit „Logo“)."""
    a = np.full((400, 300, 3), (20, 60, 140), np.uint8)
    a[150:200, 120:180] = 250
    return _png(a)


def test_face_is_cut_off(tmp_path, astronaut_bytes):
    r = clothing_refs.add(tmp_path, astronaut_bytes, FACE_MODEL)
    assert r["face_removed"] is True
    stored = np.asarray(Image.open(clothing_refs.path(tmp_path, r["name"])).convert("RGB"))
    with pytest.raises(detect.NoFaceError):
        detect.detect_face(stored, FACE_MODEL, 0.5)              # kein Gesicht mehr im gespeicherten Bild
    orig = np.asarray(Image.open(io.BytesIO(astronaut_bytes)).convert("RGB"))
    assert stored.shape[0] < orig.shape[0] * (1024 / max(orig.shape[:2]) if max(orig.shape[:2]) > 1024 else 1)


def test_refs_without_face_limit_and_delete(tmp_path):
    names = [clothing_refs.add(tmp_path, _shirt(), FACE_MODEL) for _ in range(clothing_refs.MAX_REFS)]
    assert all(not n["face_removed"] for n in names)
    assert Image.open(clothing_refs.path(tmp_path, names[0]["name"])).size == (300, 400)   # ganz übernommen
    with pytest.raises(clothing_refs.RefError):
        clothing_refs.add(tmp_path, _shirt(), FACE_MODEL)
    fp = clothing_refs.fingerprint(tmp_path)
    clothing_refs.delete(tmp_path, names[0]["name"])
    assert clothing_refs.fingerprint(tmp_path) != fp and len(clothing_refs.names(tmp_path)) == 3
    for bad in ("../x.png", "a" * 32 + ".jpg", names[0]["name"]):
        with pytest.raises(KeyError):
            clothing_refs.path(tmp_path, bad)
    assert clothing_refs.fingerprint(tmp_path / "leer") == ""


@pytest.fixture
def admin(anon, monkeypatch, tmp_path):  # noqa: F811
    CALLS.clear()

    def fake_enhance(rgb, key, model, prompt=None, usage_out=None, refs=None):
        CALLS.append({"prompt": prompt, "refs": len(refs or [])})
        return np.clip(rgb.astype(int) + 5 * len(CALLS), 0, 255).astype(np.uint8)

    monkeypatch.setattr(enhance_openai, "enhance", fake_enhance)
    monkeypatch.setattr(enhance_openai, "available", lambda cfg: True)
    monkeypatch.setattr(api, "CLOTHING_REFS", tmp_path / "refs")
    return login(TestClient(api.app), "admin")


def _wait(c, job):
    for _ in range(200):
        st = c.get(f"/api/versions/regenerate/{job}").json()
        if not st["running"]:
            return st
        time.sleep(0.05)
    raise AssertionError("Neu-Erzeugung hängt")


def test_api_admin_only(admin):
    assert TestClient(api.app).get("/api/admin/clothing-refs").status_code in (401, 403)
    r = admin.post("/api/admin/clothing-refs", files={"file": ("shirt.png", _shirt())})
    assert r.status_code == 200, r.text
    name = r.json()["name"]
    assert admin.get("/api/admin/clothing-refs").json()["refs"] == [name]
    assert admin.get(f"/api/admin/clothing-refs/{name}").headers["content-type"] == "image/png"
    assert admin.post("/api/admin/clothing-refs", files={"file": ("x.png", b"kein bild")}).status_code == 422
    assert admin.put("/api/admin/settings", json={"ai_clothing_mode": "foo"}).status_code == 400
    assert admin.delete(f"/api/admin/clothing-refs/{name}").status_code == 200
    assert admin.get(f"/api/admin/clothing-refs/{name}").status_code == 404


def test_clothing_from_reference_images(admin, astronaut_bytes):
    con = auth.connect(api.AUTH_DB)
    pid = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}).json()["id"]
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "ai"}).json()["job"])

    # Modus Vorgabebild, aber noch keine Bilder -> Beschreibung gilt
    assert admin.put("/api/admin/settings", json={"ai_clothing_mode": "image"}).status_code == 200
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "clothing"}).json()["job"])
    assert CALLS[-1] == {"prompt": appsettings.get(con, "ai_clothing_prompt"), "refs": 0}

    # Mit Vorgabebild: Bild geht als Referenz mit, Anweisung ist die Vorgabebild-Anweisung (ohne Fingerabdruck)
    admin.post("/api/admin/clothing-refs", files={"file": ("shirt.png", _shirt())})
    v = admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing"]
    assert v["outdated"] and any("Kleidungsvorgabe" in r for r in v["reasons"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "clothing"}).json()["job"])
    assert CALLS[-1] == {"prompt": appsettings.get(con, "ai_clothing_ref_prompt"), "refs": 1}
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing"]["outdated"] is False

    # weiteres Vorgabebild -> veraltet; zurück auf Beschreibung -> ebenfalls veraltet
    admin.post("/api/admin/clothing-refs", files={"file": ("shirt2.png", _shirt())})
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing"]["outdated"] is True
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "clothing"}).json()["job"])
    assert CALLS[-1]["refs"] == 2
    admin.put("/api/admin/settings", json={"ai_clothing_mode": "text"})
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing"]["outdated"] is True


def test_enhance_sends_refs_after_portrait(monkeypatch):
    """Reihenfolge an die API: zuerst das Portrait (wird bearbeitet), dann die Vorgabebilder mit neutralen Namen."""
    seen = {}

    class FakeImages:
        def edit(self, **kw):
            seen.update(kw)
            import base64
            out = io.BytesIO()
            Image.new("RGB", (1024, 1536), (90, 90, 90)).save(out, format="PNG")
            return type("R", (), {"usage": None, "data": [type("D", (), {"b64_json": base64.b64encode(out.getvalue())})]})

    class FakeClient:
        def __init__(self, **kw):
            self.images = FakeImages()

    import openai
    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    rgb = np.full((1280, 1024, 3), 128, np.uint8)
    out = enhance_openai.enhance(rgb, "sk-test", "gpt-image-1", "x", refs=[_shirt(), _shirt()])
    assert out.shape == rgb.shape
    assert [f.name for f in seen["image"]] == ["portrait.png", "kleidung-1.png", "kleidung-2.png"]
