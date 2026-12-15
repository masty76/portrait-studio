"""API-Tests mit FastAPI-TestClient (ohne laufenden Server). Freistellung wird
per Monkeypatch durch die Attrappe ersetzt, damit die Tests schnell bleiben."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth
from portrait_studio.pipeline import segment

PW = "geheim-genug-123"


@pytest.fixture
def anon(tmp_path, monkeypatch, fake_seg):
    """Nicht angemeldeter Client mit eigener Test-DB, frischen Rate-Limitern und Benutzern
    'anna' (user) und 'admin' (admin)."""
    monkeypatch.setattr(api, "JOBS", tmp_path / "jobs")
    monkeypatch.setattr(api, "AUTH_DB", tmp_path / "auth.db")
    monkeypatch.setattr(api, "BACKGROUNDS", tmp_path / "backgrounds")
    monkeypatch.setattr(api, "CACHE", tmp_path / "cache")
    monkeypatch.setattr(api, "LOGIN_USER", auth.RateLimiter(3, 900))
    monkeypatch.setattr(api, "LOGIN_IP", auth.RateLimiter(10, 900))
    monkeypatch.setattr(api, "UPLOADS", auth.RateLimiter(100, 3600))
    monkeypatch.setattr(segment, "person_mask", fake_seg)
    con = auth.connect(tmp_path / "auth.db")
    auth.add_user(con, "anna", PW)
    auth.add_user(con, "admin", PW, "admin")
    return TestClient(api.app)


def restrict(name: str = "anna", units: tuple[str, ...] = ("Testbereich",)) -> None:
    """SP-42: Konto auf Bereiche einschränken -> sieht nur eigene Uploads + Personen dieser Bereiche.
    (Ohne Bereiche sieht ein Nicht-Admin-Konto nur eigene Uploads – SP-56/Q13.)"""
    con = auth.connect(api.AUTH_DB)
    uid = next(u["id"] for u in auth.list_users(con) if u["username"] == name)
    auth.admin_update(con, uid, units=list(units))


def login(c: TestClient, name: str = "anna") -> TestClient:
    r = c.post("/api/login", json={"username": name, "password": PW})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture
def client(anon):
    return login(anon)


def test_health(client):
    r = client.get("/healthz")
    assert r.status_code == 200 and r.json()["ok"]


def test_index_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Portrait-Studio" in r.text and "/app.js" in r.text


def test_presets(client):
    j = client.get("/api/presets").json()
    assert j["default"] in j["presets"]


def test_process_and_download(client, astronaut_bytes):
    r = client.post("/api/process", files={"file": ("a.png", astronaut_bytes, "image/png")},
                    data={"background": "white"})
    assert r.status_code == 200, r.text
    j = r.json()
    for key in ("preview", "png", "cutout", "meta"):
        assert client.get(j["urls"][key]).status_code == 200


def test_process_no_face(client):
    import numpy as np

    from .conftest import encode
    r = client.post("/api/process", files={"file": ("x.jpg", encode(np.full((300, 300, 3), 128, np.uint8)), "image/jpeg")})
    assert r.status_code == 422


def test_bad_background(client, astronaut_bytes):
    r = client.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"background": "nope"})
    assert r.status_code == 400


def test_path_traversal_blocked(client):
    assert client.get("/api/jobs/..%2F..%2Fetc/passwd").status_code == 404
    assert client.get("/api/jobs/abc/secret.txt").status_code == 404
