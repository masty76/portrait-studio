"""SP-62: Verzeichnis im Lead (ADR-026).

Personen werden im Verzeichnis mit Vorname, Nachname und Nummer (Schlüssel, Pflicht) erfasst. Ausnahme Aufnahme:
dort kann eine Person nur mit Vor-/Nachname angelegt werden; die Nummer wird nachgetragen (von Hand oder beim
Import über den Namen verknüpft). Einladungen gehen nur an Personen aus dem Verzeichnis.
"""
from __future__ import annotations

import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, persons

from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def test_create_needs_number_and_splits_names(admin):
    r = admin.post("/api/persons", json={"first_name": "Erika", "last_name": "Muster"})
    assert r.status_code == 400 and "Nummer" in r.json()["detail"]
    r = admin.post("/api/persons", json={"first_name": " Erika  Maria ", "last_name": "van  Berg", "external_id": " 4711 "})
    assert r.status_code == 200
    p = r.json()
    assert (p["name"], p["first_name"], p["last_name"], p["external_id"]) == ("Erika Maria van Berg", "Erika Maria",
                                                                               "van Berg", "4711")
    assert admin.post("/api/persons", json={"last_name": "X", "external_id": "4711"}).status_code == 409
    assert admin.post("/api/persons", json={"first_name": "Nur", "external_id": "1"}).status_code == 400  # Nachname
    # Nummer kann nicht entfernt, Name umbenannt werden
    assert admin.patch(f"/api/persons/{p['id']}", json={"external_id": ""}).status_code == 400
    r = admin.patch(f"/api/persons/{p['id']}", json={"last_name": "Muster"})
    assert r.json()["name"] == "Erika Maria Muster"
    # Sortierung nach Nachname
    admin.post("/api/persons", json={"first_name": "Zora", "last_name": "Abt", "external_id": "2"})
    assert [x["last_name"] for x in admin.get("/api/persons").json()["persons"]] == ["Abt", "Muster"]
    assert admin.get("/api/persons", params={"q": "muster erika"}).json()["persons"][0]["id"] == p["id"]


def test_capture_creates_person_without_number_then_import_links_it(admin, astronaut_bytes):
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)},
                   data={"first_name": "Hans", "last_name": "Neu", "group": "bewohnende"})
    assert r.status_code == 200, r.text
    pid = r.json()["person_id"]
    p = persons.get(auth.connect(api.AUTH_DB), pid)
    assert (p["name"], p["group"], p["external_id"]) == ("Hans Neu", "bewohnende", None)
    port = admin.get("/api/portraits").json()["portraits"][0]
    assert port["person_id"] == pid
    # Import mit Nummer verknüpft statt doppelt anzulegen
    csv = b"Nr;Vorname;Nachname\nB77;Hans;Neu\n"
    prev = admin.post("/api/persons/import/preview", files={"file": ("l.csv", csv)}).json()
    r = admin.post("/api/persons/import", files={"file": ("l.csv", csv)},
                   data={"mapping": json.dumps(prev["mapping"]), "group": "bewohnende"}).json()
    assert r["created"] == 0 and r["updated"] == 1
    assert persons.get(auth.connect(api.AUTH_DB), pid)["external_id"] == "B77"


def test_capture_without_any_name_still_works_and_bad_names_rejected(admin, astronaut_bytes):
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"first_name": "Nur"})
    assert r.status_code == 400
    assert admin.get("/api/persons").json()["persons"] == []      # nichts angelegt


def test_import_requires_number_column_and_rows(admin):
    csv = b"Vorname;Nachname\nA;B\n"
    prev = admin.post("/api/persons/import/preview", files={"file": ("l.csv", csv)}).json()
    r = admin.post("/api/persons/import", files={"file": ("l.csv", csv)},
                   data={"mapping": json.dumps(prev["mapping"]), "group": "mitarbeitende"})
    assert r.status_code == 400 and "Nummer" in r.json()["detail"]
    csv = b"Nr;Vorname;Nachname\n;A;B\n5;C;D\n"
    prev = admin.post("/api/persons/import/preview", files={"file": ("l.csv", csv)}).json()
    r = admin.post("/api/persons/import", files={"file": ("l.csv", csv)},
                   data={"mapping": json.dumps(prev["mapping"]), "group": "mitarbeitende"}).json()
    assert r["created"] == 1 and r["errors"][0]["error"] == "Nummer fehlt"


def test_invite_only_for_directory_persons(admin):
    assert admin.post("/api/invites", json={"person": "Unbekannt"}).status_code == 400
    pid = admin.post("/api/persons", json={"first_name": "Eva", "last_name": "Gast", "external_id": "9"}).json()["id"]
    r = admin.post("/api/invites", json={"person_id": pid})
    assert r.status_code == 200 and r.json()["person"] == "Eva Gast" and r.json()["person_id"] == pid
    persons.set_exit(auth.connect(api.AUTH_DB), pid, 0, 30)
    assert admin.post("/api/invites", json={"person_id": pid}).status_code == 400


def test_migration_splits_existing_names(tmp_path):
    con = sqlite3.connect(tmp_path / "old.db")
    con.execute("CREATE TABLE persons (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, grp TEXT NOT NULL, "
                "external_id TEXT, unit TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '', "
                "phone TEXT NOT NULL DEFAULT '', created REAL NOT NULL, updated REAL NOT NULL, last_invited REAL, "
                "last_invite_channel TEXT)")
    con.execute("INSERT INTO persons (name, grp, created, updated) VALUES ('Erika Maria Muster', 'mitarbeitende', 0, 0)")
    con.execute("INSERT INTO persons (name, grp, created, updated) VALUES ('Cher', 'mitarbeitende', 0, 0)")
    persons.init(con)
    rows = con.execute("SELECT first_name, last_name FROM persons ORDER BY id").fetchall()
    assert rows == [("Erika Maria", "Muster"), ("", "Cher")]


def test_version_visible_only_when_logged_in(admin, anon):  # noqa: F811
    from portrait_studio import __version__
    assert admin.get("/api/version").json() == {"version": __version__}
    assert admin.get("/api/me").json()["version"] == __version__
    assert TestClient(api.app).get("/api/version").status_code == 401
