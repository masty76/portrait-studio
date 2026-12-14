"""v1.7 (2026-12-14): Galerie je Person (Filter aus dem Verzeichnis), Nummer/Vor-/Nachname für Anzeige und
Sortierung, älteres Bild manuell auf „aktuell“ setzen (wirkt auch im Verzeichnis), neueres Bild gewinnt danach wieder."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, portraits

from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def _person(c, number="4711"):
    r = c.post("/api/persons", json={"first_name": "Erika", "last_name": "Muster", "external_id": number,
                                     "group": "mitarbeitende"})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _up(c, data, person_id):
    r = c.post("/api/process", files={"file": ("a.png", data)}, data={"person_id": str(person_id)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _labels(c, person_id):
    ps = c.get(f"/api/portraits?person_id={person_id}").json()["portraits"]
    return {p["id"]: p["version"] for p in ps}, ps


def test_person_filter_number_and_set_current(admin, astronaut_bytes):
    pid = _person(admin)
    other = _person(admin, "4712")
    old, new = _up(admin, astronaut_bytes, pid), _up(admin, astronaut_bytes, pid)
    foreign = _up(admin, astronaut_bytes, other)
    labels, ps = _labels(admin, pid)
    assert labels == {new: "aktuell", old: "alt"} and foreign not in labels       # nur Bilder dieser Person
    assert {(p["number"], p["first_name"], p["last_name"]) for p in ps} == {("4711", "Erika", "Muster")}
    thumb = lambda: next(p for p in admin.get("/api/persons").json()["persons"] if p["id"] == pid)["latest_portrait"]  # noqa: E731
    assert thumb() == new

    # älteres Bild manuell auf aktuell -> Galerie-Label und Verzeichnis folgen
    assert admin.post(f"/api/portraits/{old}/current").status_code == 200
    labels, _ = _labels(admin, pid)
    assert labels == {old: "aktuell", new: "alt"} and thumb() == old

    # ein danach aufgenommenes Bild ist wieder aktuell
    newest = _up(admin, astronaut_bytes, pid)
    labels, _ = _labels(admin, pid)
    assert labels[newest] == "aktuell" and labels[old] == "alt" and thumb() == newest


def test_set_current_only_approved_and_editor(admin, client, astronaut_bytes):  # noqa: F811
    pid = _person(admin)
    a = _up(admin, astronaut_bytes, pid)
    portraits.set_status(auth.connect(api.AUTH_DB), a, "pending", None)
    assert admin.post(f"/api/portraits/{a}/current").status_code == 409
    assert TestClient(api.app).post(f"/api/portraits/{a}/current").status_code == 401
