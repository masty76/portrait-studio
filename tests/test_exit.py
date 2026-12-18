"""SP-40: Austritt mit Nachfrist (Scheduler löscht), rückgängig, Ausschluss aus Versand/Export/Druck, HR-Abgleich."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, persons

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures

DAY = 86400


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def person_with_portrait(c, data, name="Erika Muster", **extra):
    pid = c.post("/api/persons", json={"external_id": nr(), "name": name, **extra}).json()["id"]
    port = c.post("/api/process", files={"file": ("a.png", data)}, data={"person_id": pid}).json()["id"]
    return pid, port


def get_person(c, pid):
    return next(p for p in c.get("/api/persons").json()["persons"] if p["id"] == pid)


def test_exit_with_grace_then_scheduler_deletes(admin, astronaut_bytes):
    pid, port = person_with_portrait(admin, astronaut_bytes)
    link = admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"}).json()["results"][0]["link"]
    r = admin.post("/api/persons/exit", json={"ids": [pid], "date": "2026-01-10"})
    assert r.status_code == 200 and r.json()["done"] == 1
    p = get_person(admin, pid)
    assert p["exit_date"] and round((p["delete_after"] - p["exit_date"]) / DAY) == 30
    assert TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]}).get("/api/invite").status_code == 410
    # bis zur Löschung: kein Versand, kein Export, kein Druck
    res = admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"}).json()["results"][0]
    assert res["status"] == "error" and res["error"] == "ausgetreten"
    assert admin.post("/api/export", data={"scope": "selected", "ids": port}).status_code == 409
    assert admin.post("/api/export", data={"scope": "all"}).status_code == 404
    lay = admin.get("/api/print-layouts").json()["layouts"][0]["id"]
    assert admin.post("/api/print", json={"layout_id": lay, "person_ids": [pid]}).status_code == 404
    # Scheduler: vor Ablauf nichts, danach gelöscht
    con = auth.connect(api.AUTH_DB)
    assert api._task_exits(con, p["delete_after"] - 1) == {"geloescht_personen": 0, "geloescht_portraits": 0,
                                                         "austritte_wirksam": 0}
    assert api._task_exits(con, p["delete_after"] + 1) == {"geloescht_personen": 1, "geloescht_portraits": 1,
                                                         "austritte_wirksam": 0}
    assert admin.get("/api/persons").json()["persons"] == [] and not (api.JOBS / port).exists()


def test_undo_and_immediate(admin, astronaut_bytes):
    pid, _ = person_with_portrait(admin, astronaut_bytes)
    admin.post("/api/persons/exit", json={"ids": [pid]})
    assert admin.post(f"/api/persons/{pid}/exit/undo").json()["exit_date"] is None
    assert admin.post("/api/export", data={"scope": "all"}).status_code == 200
    r = admin.post("/api/persons/exit", json={"ids": [pid], "immediate": True})
    assert r.json() == {"done": 1, "delete_after": None}
    assert admin.get("/api/portraits").json()["portraits"] == []
    assert admin.post("/api/persons/exit", json={"ids": [1], "date": "10.1.2026"}).status_code == 400


def test_grace_setting_and_rights(admin, anon):  # noqa: F811
    admin.put("/api/admin/settings", json={"exit_grace_days": "7"})
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "X"}).json()["id"]
    admin.post("/api/persons/exit", json={"ids": [pid]})
    p = get_person(admin, pid)
    assert round((p["delete_after"] - p["exit_date"]) / DAY) == 7
    user = login(TestClient(api.app))
    assert user.post("/api/persons/exit", json={"ids": [pid]}).status_code == 403
    assert admin.put("/api/admin/settings", json={"exit_grace_days": "-1"}).status_code == 400


def test_import_full_sync_suggests_missing(admin):
    for n, ext in (("Bleibt Da", "1"), ("Ist Weg", "2"), ("Anderer Bereich", "9")):
        admin.post("/api/persons", json={"name": n, "external_id": ext,
                                         "group": "bewohnende" if ext == "9" else "mitarbeitende"})
    csv = b"Personalnummer;Name\n1;Bleibt Da\n3;Neu Hier\n"
    m = admin.post("/api/persons/import/preview", files={"file": ("l.csv", csv)}).json()["mapping"]
    r = admin.post("/api/persons/import", files={"file": ("l.csv", csv)},
                   data={"mapping": json.dumps(m), "group": "mitarbeitende", "full_sync": "true", "dry_run": "true"}).json()
    assert [x["name"] for x in r["missing"]] == ["Ist Weg"]            # Bewohnende unberührt, nur Vorschlag
    assert all(p["exit_date"] is None for p in admin.get("/api/persons").json()["persons"])
    r = admin.post("/api/persons/import", files={"file": ("l.csv", csv)},
                   data={"mapping": json.dumps(m), "group": "mitarbeitende"}).json()
    assert "missing" not in r


def test_reminders_skip_exited(admin):
    from portrait_studio import reminders
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "W", "phone": "0791234567"}).json()["id"]
    admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"})
    con = auth.connect(api.AUTH_DB)
    assert reminders.due_person_ids(con, time.time() + 5 * DAY) == {pid}
    persons.set_exit(con, pid, time.time(), 30)
    assert reminders.due_person_ids(con, time.time() + 5 * DAY) == set()


def test_bulk_actions_for_filtered_selection(admin):
    """SP-80: Mehrfachaktionen im Verzeichnis – mehrere Links auf einmal, mehrere Personen sofort löschen;
    Bearbeitende (keine Admins) dürfen nicht löschen. Die Seite bietet Auswahl „alle gefilterten“ + Aktionsleiste."""
    con = auth.connect(api.AUTH_DB)
    ids = [persons.create(con, f"Bulk Person{i}", "mitarbeitende", external_id=nr()) for i in range(3)]
    r = admin.post("/api/persons/invite", json={"ids": ids, "channel": "link"})
    assert r.status_code == 200 and [x["status"] for x in r.json()["results"]] == ["ok"] * 3
    r = admin.post("/api/persons/invite", json={"ids": ids, "channel": "mail"})
    assert r.status_code == 400 and "E-Mail" in r.json()["detail"]          # ohne SMTP klare Meldung
    anna = login(TestClient(api.app))
    assert anna.post("/api/persons/exit", json={"ids": ids, "immediate": True}).status_code == 403
    r = admin.post("/api/persons/exit", json={"ids": ids[:2], "immediate": True})
    assert r.json()["done"] == 2
    assert persons.get(con, ids[0]) is None and persons.get(con, ids[2]) is not None
    page = (api.STATIC / "persons.html").read_text()
    for marker in ('id="sel-all"', 'id="bulk-mail"', 'id="bulk-delete"', "updateBulk("):
        assert marker in page
