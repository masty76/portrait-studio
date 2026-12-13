"""SP-39: Übersicht – Abdeckung je Gruppe/Bereich, offene Arbeit, Austritte; Zahlen passen zu den Listen."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import invites

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "invites")
    monkeypatch.setattr(invites, "BLOCKING", set())
    return login(TestClient(api.app), "admin")


def test_stats_coverage_and_todo(admin, astronaut_bytes):
    ids = {}
    for name, group, unit in (("A", "mitarbeitende", "Pflege"), ("B", "mitarbeitende", "Pflege"),
                              ("C", "mitarbeitende", "Küche"), ("D", "bewohnende", "Haus A"), ("E", "bewohnende", "Haus A")):
        ids[name] = admin.post("/api/persons", json={"external_id": nr(), "name": name, "group": group,
                                                                "unit": unit}).json()["id"]
    admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": ids["A"]})
    admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": ids["D"]})
    # B: über Einladung abgegeben -> zu prüfen (zählt noch nicht als "mit Foto")
    link = admin.post("/api/persons/invite", json={"ids": [ids["B"]], "channel": "link"}).json()["results"][0]["link"]
    g = TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]})
    g.post("/api/invite/photo", files={"file": ("a.png", astronaut_bytes, "image/png")})
    g.post("/api/invite/confirm", json={"consent": True})
    admin.post("/api/persons/invite", json={"ids": [ids["C"]], "channel": "link"})
    admin.post("/api/persons/exit", json={"ids": [ids["E"]]})

    s = admin.get("/api/stats").json()
    assert s["groups"]["mitarbeitende"] == {"total": 3, "with_photo": 1, "open_invites": 1, "stale": 0, "reminder_due": 0,
                                              "declined": 0}  # SP-45
    assert s["groups"]["bewohnende"]["total"] == 1 and s["groups"]["bewohnende"]["with_photo"] == 1  # E ausgetreten
    assert s["pending"] == 1 and s["exited"] == 1 and s["exits"][0]["name"] == "E"
    units = {(u["group"], u["unit"]): u for u in s["by_unit"]}
    assert units[("mitarbeitende", "Pflege")]["total"] == 2 and units[("mitarbeitende", "Pflege")]["with_photo"] == 1
    assert s["new_unexported"] == 2 and "ai_month" in s
    # Konsistenz mit dem Verzeichnis: "ohne freigegebenes Portrait" = aktive ohne latest_approved
    ps = admin.get("/api/persons").json()["persons"]
    without = [p for p in ps if not p["latest_approved"] and not p["exit_date"]]
    total_without = sum(x["total"] - x["with_photo"] for x in s["groups"].values())
    assert len(without) == total_without == 2


def test_stats_user_view(anon, astronaut_bytes):  # noqa: F811
    user = login(TestClient(api.app))
    s = user.get("/api/stats").json()
    assert "ai_month" not in s and s["pending"] == 0
    assert TestClient(api.app).get("/api/stats").status_code == 401
