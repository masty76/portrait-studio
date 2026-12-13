"""SP-41: "Foto veraltet" – je Gruppe, nur freigegebene, Ausgetretene ausgenommen, Wochen-Mail, Auto-Einladung."""
from __future__ import annotations

import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, stale

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures

MONTH = stale.MONTH


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    return login(TestClient(api.app), "admin")


@pytest.fixture
def smtp(monkeypatch):
    import smtplib
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def starttls(self, context=None): pass
        def login(self, u, p): pass
        def send_message(self, msg): sent.append((msg["To"], msg["Subject"], msg.get_content()))
        def quit(self): pass
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    return sent


def age_portrait(pid_port: str, months: float):
    con = auth.connect(api.AUTH_DB)
    with con:
        con.execute("UPDATE portraits SET created = ? WHERE id = ?", (time.time() - months * MONTH, pid_port))


def mk(c, data, name, group, months_old, **extra):
    pid = c.post("/api/persons", json={"external_id": nr(), "name": name, "group": group, **extra}).json()["id"]
    port = c.post("/api/process", files={"file": ("a.png", data)}, data={"person_id": pid}).json()["id"]
    age_portrait(port, months_old)
    return pid


def flags(c):
    return {p["name"]: p["stale"] for p in c.get("/api/persons").json()["persons"]}


def test_stale_per_group(admin, astronaut_bytes):
    mk(admin, astronaut_bytes, "Bew Alt", "bewohnende", 13)
    mk(admin, astronaut_bytes, "Bew Neu", "bewohnende", 6)
    mk(admin, astronaut_bytes, "MA 2 Jahre", "mitarbeitende", 24)
    admin.post("/api/persons", json={"external_id": nr(), "name": "Ohne Foto"})
    assert flags(admin) == {"Bew Alt": True, "Bew Neu": False, "MA 2 Jahre": False, "Ohne Foto": False}
    admin.put("/api/admin/settings", json={"stale_months_mitarbeitende": "12"})
    assert flags(admin)["MA 2 Jahre"] is True
    admin.put("/api/admin/settings", json={"stale_months_bewohnende": "0"})        # 0 = nie
    assert flags(admin)["Bew Alt"] is False
    assert admin.put("/api/admin/settings", json={"stale_months_bewohnende": "x"}).status_code == 400


def test_exited_not_stale(admin, astronaut_bytes):
    pid = mk(admin, astronaut_bytes, "Bew Alt", "bewohnende", 13)
    admin.post("/api/persons/exit", json={"ids": [pid]})
    assert flags(admin)["Bew Alt"] is False


def test_weekly_admin_mail_and_auto_invite(admin, astronaut_bytes, smtp):
    admin.patch("/api/me", json={"email": "admin@example.org"})
    admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org",
                                           "external_url": "https://portrait.example.org"})
    mk(admin, astronaut_bytes, "Anna Alt", "bewohnende", 14, unit="Haus A", email="anna@example.org")
    con = auth.connect(api.AUTH_DB)
    now = time.time()
    r = stale.run(con, now, api.settings.secret_key, 14, "studio-grey")
    assert r["veraltet"] == 1 and r["hinweis_an_admins"] == 1 and "neu_eingeladen" not in r
    to, subject, body = smtp[-1]
    assert "admin@example.org" in to and "1 Foto(s) veraltet" in subject and "Anna Alt (Haus A)" in body
    assert "hinweis_an_admins" not in stale.run(con, now + 3600, api.settings.secret_key, 14, "studio-grey")  # 1×/Woche
    assert stale.run(con, now + 8 * 86400, api.settings.secret_key, 14, "studio-grey")["hinweis_an_admins"] == 1
    # Auto-Einladung
    admin.put("/api/admin/settings", json={"stale_auto_invite": "1"})
    r = stale.run(con, now + 9 * 86400, api.settings.secret_key, 14, "studio-grey")
    assert r["neu_eingeladen"] == 1 and any("anna@example.org" in s[0] for s in smtp)
    r = stale.run(con, now + 9 * 86400 + 60, api.settings.secret_key, 14, "studio-grey")
    assert "neu_eingeladen" not in r or r["neu_eingeladen"] == 0                       # offener Link -> nicht nochmal
