"""SP-43c: API-Tokens (Bearer, nur lesen, gehasht) und öffentliche Bild-URLs (HMAC, widerrufbar)."""
from __future__ import annotations

import io

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(api, "_kick_targets", lambda: None)
    return login(TestClient(api.app), "admin")


def setup_person(c, data):
    pid = c.post("/api/persons", json={"name": "Erika Muster", "external_id": "4711", "unit": "Haus A"}).json()["id"]
    c.post("/api/process", files={"file": ("a.png", data)}, data={"person_id": pid})
    c.post("/api/persons", json={"external_id": nr(), "name": "Ohne Foto"})
    return pid


def test_api_token_read_only(admin, astronaut_bytes):
    setup_person(admin, astronaut_bytes)
    r = admin.post("/api/admin/api-tokens", json={"name": "Dok-System"}).json()
    token = r["token"]
    assert token.startswith("ps_") and token.encode() not in api.AUTH_DB.read_bytes()
    ext = TestClient(api.app, headers={"Authorization": f"Bearer {token}"})
    ps = {p["name"]: p for p in ext.get("/api/v1/persons").json()["persons"]}
    assert ps["Erika Muster"]["has_portrait"] and not ps["Ohne Foto"]["has_portrait"]
    img = ext.get("/api/v1/persons/nr:4711/portrait", params={"preset": "Medikamenten-Etikett"})
    assert img.status_code == 200 and Image.open(io.BytesIO(img.content)).size == (300, 300)
    assert ext.get("/api/v1/persons/nr:9999/portrait").status_code == 404
    assert ext.get(f"/api/v1/persons/{ps['Ohne Foto']['id']}/portrait").status_code == 404
    # nur lesen: normale API bleibt verschlossen
    assert ext.get("/api/portraits").status_code == 401 and ext.post("/api/persons", json={"name": "x"}).status_code == 401
    assert TestClient(api.app, headers={"Authorization": "Bearer ps_falsch"}).get("/api/v1/persons").status_code == 401
    assert admin.get("/api/admin/api-tokens").json()["tokens"][0]["last_used"]
    admin.delete(f"/api/admin/api-tokens/{r['id']}")
    assert ext.get("/api/v1/persons").status_code == 401


def test_public_link(admin, astronaut_bytes):
    pid = setup_person(admin, astronaut_bytes)
    web = next(p for p in admin.get("/api/output-presets").json()["presets"] if p["name"] == "Website")
    r = admin.post("/api/admin/public-links", json={"person_id": pid, "preset_id": web["id"]}).json()
    path = "/" + r["url"].split("/", 3)[3]
    anon_c = TestClient(api.app)
    img = anon_c.get(path)
    assert img.status_code == 200 and img.headers["cache-control"].startswith("public")
    assert img.headers["cross-origin-resource-policy"] == "cross-origin"  # SP-103: Einbetten in Intranet/CRM erlaubt
    assert Image.open(io.BytesIO(img.content)).size == (800, 800)
    assert admin.get("/api/admin/public-links", params={"person_id": pid}).json()["links"][0]["url"] == r["url"]
    assert anon_c.get(path[:-3] + "xyz").status_code == 404                        # manipuliert
    admin.post("/api/persons/exit", json={"ids": [pid]})
    assert anon_c.get(path).status_code == 404                                      # ausgetreten
    admin.post(f"/api/persons/{pid}/exit/undo")
    admin.delete(f"/api/admin/public-links/{r['id']}")
    assert anon_c.get(path).status_code == 404                                      # widerrufen


def test_rights(admin):
    user = login(TestClient(api.app))
    assert user.get("/api/admin/api-tokens").status_code == 403
    assert user.post("/api/admin/public-links", json={"person_id": 1, "preset_id": 1}).status_code == 403
