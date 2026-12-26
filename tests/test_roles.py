"""SP-42a: Rollen (admin/editor/viewer) und Sichtbarkeit je Bereich (Abteilung/Wohnbereich)."""
from __future__ import annotations

import io
import sqlite3
import zipfile

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth

from .conftest import nr
from .test_api import PW, anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def new_user(admin, name, role="editor", units=()):
    pw = admin.post("/api/admin/users", json={"username": name, "role": role, "units": list(units)}).json()["password"]
    c = TestClient(api.app)
    assert c.post("/api/login", json={"username": name, "password": pw}).status_code == 200
    return c


def test_role_matrix_viewer(admin, astronaut_bytes):
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Erika", "unit": "Haus A"}).json()["id"]
    port = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": pid}).json()["id"]
    v = new_user(admin, "vera", "viewer", ["Haus A"])  # SP-56: ohne Bereich sähe sie nichts
    assert v.get("/api/me").json()["role"] == "viewer"
    # erlaubt: ansehen, exportieren, drucken, Übersicht
    assert v.get("/api/portraits").json()["portraits"][0]["id"] == port
    assert v.get("/api/persons").status_code == 200 and v.get("/api/stats").status_code == 200
    assert v.post("/api/export", data={"scope": "selected", "ids": port}).status_code == 200
    lay = v.get("/api/print-layouts").json()["layouts"][0]["id"]
    assert v.post("/api/print", json={"layout_id": lay, "portrait_ids": [port]}).status_code == 200
    # verboten: alles, was ändert oder Personen anschreibt
    forbidden = [
        v.post("/api/process", files={"file": ("a.png", astronaut_bytes)}),
        v.post("/api/invites", json={"person": "X"}),
        v.post("/api/persons/invite", json={"ids": [pid], "channel": "link"}),
        v.patch(f"/api/portraits/{port}", json={"person": "Y"}),
        v.delete(f"/api/portraits/{port}"),
        v.post(f"/api/portraits/{port}/approve"),
        v.post(f"/api/portraits/{port}/reject", json={"reason": "x"}),
        v.post("/api/portraits/person-delete", json={"person": "Erika"}),
        v.post("/api/persons", json={"external_id": nr(), "name": "Z"}),
        v.get("/api/admin/users"),
    ]
    assert [r.status_code for r in forbidden] == [403] * len(forbidden)


def test_units_visibility(admin, astronaut_bytes):
    a = admin.post("/api/persons", json={"external_id": nr(), "name": "In Haus A", "unit": "Haus A"}).json()["id"]
    b = admin.post("/api/persons", json={"external_id": nr(), "name": "In Haus B", "unit": "Haus B"}).json()["id"]
    pa = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": a}).json()["id"]
    pb = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": b}).json()["id"]
    u = new_user(admin, "ute", "editor", ["Haus A"])
    own = u.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Ohne Bereich"}).json()["id"]
    assert [p["name"] for p in u.get("/api/persons").json()["persons"]] == ["In Haus A"]
    assert {p["id"] for p in u.get("/api/portraits").json()["portraits"]} == {pa, own}
    assert u.get(f"/api/portraits/{pb}/image?w=100").status_code == 404
    names = zipfile.ZipFile(io.BytesIO(u.post("/api/export", data={"scope": "all"}).content)).namelist()
    assert len(names) == 2
    res = u.post("/api/persons/invite", json={"ids": [a, b], "channel": "link"}).json()["results"]
    assert [r["status"] for r in res] == ["ok", "error"]
    s = u.get("/api/stats").json()
    assert s["groups"]["mitarbeitende"]["total"] == 1 and s["portraits_total"] == 2
    # SP-56 (Q13): Konto ohne Bereiche sieht NUR die eigenen Uploads – keine Personen, keine fremden Bilder
    leer = new_user(admin, "leer", "editor")
    assert leer.get("/api/portraits").json()["portraits"] == []
    assert leer.get("/api/persons").json()["persons"] == []
    assert leer.get(f"/api/portraits/{pa}/image?w=100").status_code == 404
    assert leer.post("/api/persons/invite", json={"ids": [a], "channel": "link"}).json()["results"][0]["status"] == "error"
    mine = leer.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Eigen"}).json()["id"]
    assert {p["id"] for p in leer.get("/api/portraits").json()["portraits"]} == {mine}
    assert leer.get("/api/requests").json()["requests"] == []
    # Admin sieht immer alles
    assert len(admin.get("/api/portraits").json()["portraits"]) == 4


def test_admin_sets_role_and_units(admin):
    u = new_user(admin, "x1", "editor")
    uid = u.get("/api/me").json()["id"]
    r = admin.patch(f"/api/admin/users/{uid}", json={"role": "viewer", "units": [" Haus  A ", "Haus A", ""]})
    assert r.json()["role"] == "viewer" and r.json()["units"] == ["Haus A"]
    assert u.get("/api/me").json()["units"] == ["Haus A"]
    assert admin.patch(f"/api/admin/users/{uid}", json={"role": "user"}).status_code == 400
    admin.post("/api/persons", json={"external_id": nr(), "name": "P", "unit": "Haus Z"})
    assert "Haus Z" in admin.get("/api/units").json()["units"]


def test_old_user_role_migrated(tmp_path):
    db = tmp_path / "old.db"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE, "
                      "pw_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT 'user', active INTEGER NOT NULL DEFAULT 1, "
                      "created REAL NOT NULL); INSERT INTO users VALUES (1, 'alt', 'x', 'user', 1, 0);")
    con.close()
    u = auth.list_users(auth.connect(db))[0]
    assert u["role"] == "editor" and u["units"] == []
