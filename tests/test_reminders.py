"""SP-37: Erinnerungen + Scheduler – Zeitlogik (injizierte Uhr), neuer Link, max. Anzahl, Fehlerfälle, WhatsApp-Liste."""
from __future__ import annotations

import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, invites, reminders, scheduler

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures

DAY = 86400


@pytest.fixture
def env(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    admin = login(TestClient(api.app), "admin")
    admin.put("/api/admin/settings", json={"external_url": "https://portrait.example.org"})
    return admin


@pytest.fixture
def smtp(monkeypatch):
    import smtplib
    sent, fail = [], set()

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def starttls(self, context=None): pass
        def login(self, u, p): pass
        def quit(self): pass

        def send_message(self, msg):
            if any(f in msg["To"] for f in fail):
                raise smtplib.SMTPRecipientsRefused({msg["To"]: (550, b"unbekannt")})
            sent.append((msg["To"], msg["Subject"], msg.get_content()))
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    return sent, fail


def con():
    return auth.connect(api.AUTH_DB)


def open_invite(c, pid):
    return next(i for i in invites.list_for(c, None) if i.person_id == pid and i.state == "open")


def run(now):
    return reminders.run(con(), now, api.settings.secret_key, 14, "studio-grey")


def test_is_due_logic():
    inv = invites.Invite(1, "X", "mitarbeitende", "bg", 1, created=0.0, expires=99 * DAY, used=None, revoked=None,
                         job_id=None, person_id=1)
    assert not reminders.is_due(inv, 2.9 * DAY, 3, 4, 3) and reminders.is_due(inv, 3 * DAY, 3, 4, 3)
    later = invites.Invite(**{**inv.__dict__, "reminders_sent": 1, "last_reminder": 3 * DAY})
    assert not reminders.is_due(later, 6.9 * DAY, 3, 4, 3) and reminders.is_due(later, 7 * DAY, 3, 4, 3)
    assert not reminders.is_due(invites.Invite(**{**inv.__dict__, "reminders_sent": 3}), 99 * DAY, 3, 4, 3)


def test_reminder_flow_new_link_and_max(env, smtp):
    sent, _ = smtp
    env.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org"})
    pid = env.post("/api/persons", json={"external_id": nr(), "name": "Erika Muster", "email": "erika@example.org"}).json()["id"]
    first_link = env.post("/api/persons/invite", json={"ids": [pid], "channel": "mail"}).json()["results"][0]["link"]
    t0 = open_invite(con(), pid).created
    assert run(t0 + 2 * DAY) == {"sent": 0, "due_without_email": 0}
    r = run(t0 + 3 * DAY + 1)
    assert r["sent"] == 1 and not r["errors"]
    to, subject, body = sent[-1]
    assert "Erinnerung" in subject and "https://portrait.example.org/e#" in body
    new_token = body.split("/e#")[1].split()[0]
    assert TestClient(api.app, headers={"X-Invite-Token": new_token}).get("/api/invite").status_code == 200
    old = TestClient(api.app, headers={"X-Invite-Token": first_link.split("#")[1]}).get("/api/invite")
    assert old.status_code == 410 and "neuesten" in old.json()["detail"]
    assert open_invite(con(), pid).reminders_sent == 1
    assert run(t0 + 3 * DAY + 2)["sent"] == 0                       # keine Doppelmail
    assert run(t0 + 7 * DAY + 2)["sent"] == 1 and run(t0 + 11 * DAY + 3)["sent"] == 1
    assert run(t0 + 30 * DAY)["sent"] == 0                          # max. 3 erreicht
    assert len([s for s in sent if "Erinnerung" in s[1]]) == 3


def test_failed_mail_keeps_old_link(env, smtp):
    sent, fail = smtp
    env.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org"})
    pid = env.post("/api/persons", json={"external_id": nr(), "name": "Bounce", "email": "bounce@example.org"}).json()["id"]
    link = env.post("/api/persons/invite", json={"ids": [pid], "channel": "mail"}).json()["results"][0]["link"]
    fail.add("bounce@")
    r = run(open_invite(con(), pid).created + 4 * DAY)
    assert r["sent"] == 0 and "Bounce" in r["errors"][0]
    assert TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]}).get("/api/invite").status_code == 200


def test_disabled_and_missing_config(env):
    pid = env.post("/api/persons", json={"external_id": nr(), "name": "A", "email": "a@example.org"}).json()["id"]
    env.post("/api/persons/invite", json={"ids": [pid], "channel": "link"})
    t = open_invite(con(), pid).created + 5 * DAY
    with pytest.raises(RuntimeError, match="E-Mail"):
        run(t)
    env.put("/api/admin/settings", json={"reminders_enabled": "0"})
    assert run(t) == {"enabled": False}


def test_whatsapp_only_listed_as_due(env):
    pid = env.post("/api/persons", json={"external_id": nr(), "name": "Nur WhatsApp", "phone": "079 123 45 67"}).json()["id"]
    env.post("/api/persons/invite", json={"ids": [pid], "channel": "whatsapp"})
    t = open_invite(con(), pid).created
    assert reminders.due_person_ids(con(), t + DAY) == set()
    assert reminders.due_person_ids(con(), t + 3 * DAY) == {pid}


def test_scheduler_records_status_and_errors(env):
    c = con()
    scheduler.init(c)
    out = scheduler.run_all(c, {"gut": lambda con, now: {"n": 1}, "kaputt": lambda con, now: 1 / 0}, now=time.time())
    assert out["gut"] == {"n": 1} and "division" in out["kaputt"]["error"]
    st = {r["task"]: r for r in scheduler.status(c)}
    assert st["gut"]["last_ok"] and st["kaputt"]["last_error"]
    r = env.post("/api/admin/scheduler/run")
    assert r.status_code == 200 and "erinnerungen" in r.json()
    assert any(x["task"] == "erinnerungen" for x in env.get("/api/admin/scheduler").json()["runs"])


def test_settings_validation(env):
    for bad in ({"reminder_max": "0"}, {"reminder_first_days": "drei"}, {"reminder_body": "ohne link"},
                {"reminders_enabled": "ja"}):
        assert env.put("/api/admin/settings", json=bad).status_code == 400, bad
