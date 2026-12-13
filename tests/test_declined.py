"""SP-45: "Kein Foto" – Person verzichtet (über den Link oder durch die Verwaltung vermerkt).

Prüft: Verzicht über den Einladungslink macht den Link ungültig und vermerkt die Person; Erinnerungen und
"veraltet" entfallen; Verwaltung kann setzen/aufheben (offene Links werden dabei ungültig); Self-Service-Anfrage
hebt den Verzicht auf; Übersicht zählt Verzichtende getrennt.
"""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, persons, reminders, stale

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures

DAY = 86400


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def _person(admin, name="Vera Zicht"):
    return admin.post("/api/persons", json={"external_id": nr(), "name": name, "phone": "0791234567",
                                                "group": "mitarbeitende"}).json()["id"]


def _link_token(admin, pid):
    r = admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"}).json()
    return r["results"][0]["link"].split("#", 1)[1]


def _get(admin, pid):
    return next(p for p in admin.get("/api/persons").json()["persons"] if p["id"] == pid)


def test_decline_via_invite_link(admin):
    pid = _person(admin)
    token = _link_token(admin, pid)
    guest = TestClient(api.app)
    h = {"X-Invite-Token": token}
    assert guest.get("/api/invite", headers=h).status_code == 200
    assert guest.post("/api/invite/decline", headers=h).status_code == 200
    assert guest.get("/api/invite", headers=h).status_code == 410        # Link ungültig
    p = _get(admin, pid)
    assert p["declined"] and not p["open_invites"]
    con = auth.connect(api.AUTH_DB)
    assert reminders.due_person_ids(con, time.time() + 30 * DAY) == set()
    log = admin.get("/api/admin/audit").json()
    assert any(e["action"] == "invite.declined" for e in log.get("entries", log.get("items", [])))


def test_declined_skips_reminders_and_stale(admin):
    pid = _person(admin)
    _link_token(admin, pid)
    con = auth.connect(api.AUTH_DB)
    assert reminders.due_person_ids(con, time.time() + 5 * DAY) == {pid}
    persons.set_declined(con, pid, True)
    assert reminders.due_person_ids(con, time.time() + 5 * DAY) == set()
    old = {"exit_date": None, "declined": None, "latest_approved": time.time() - 400 * DAY}
    assert stale.is_stale(old, time.time(), 12)
    assert not stale.is_stale({**old, "declined": time.time()}, time.time(), 12)


def test_staff_sets_and_clears_decline(admin):
    pid = _person(admin)
    _link_token(admin, pid)
    r = admin.post(f"/api/persons/{pid}/declined", json={"declined": True})
    assert r.status_code == 200 and r.json()["declined"]
    p = _get(admin, pid)
    assert p["declined"] and not p["open_invites"]                      # offene Links zurückgezogen
    s = admin.get("/api/stats").json()["groups"]["mitarbeitende"]
    assert s["declined"] == 1 and s["total"] == 1 and s["with_photo"] == 0
    assert admin.post(f"/api/persons/{pid}/declined", json={"declined": False}).json()["declined"] is None
    assert admin.post("/api/persons/99999/declined", json={"declined": True}).status_code == 404


def test_self_service_request_clears_decline(admin, monkeypatch):
    monkeypatch.setattr(api, "SELF_IP", auth.RateLimiter(1000, 3600))
    pid = admin.post("/api/persons", json={"name": "Erika Muster", "external_id": "4711",
                                           "group": "mitarbeitende"}).json()["id"]
    admin.post(f"/api/persons/{pid}/declined", json={"declined": True})
    admin.put("/api/admin/settings", json={"self_service": "manual"})
    TestClient(api.app).post("/api/self-service/request", json={"number": "4711", "last_name": "Muster"})
    assert _get(admin, pid)["declined"] is None
