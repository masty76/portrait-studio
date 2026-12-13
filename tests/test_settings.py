"""SP-23 Teil 2: Admin-Einstellungen – externe Adresse, Proxys, KI-Prompts, SMTP (Passwort verschlüsselt), Vorlagen."""
from __future__ import annotations

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import appsettings, auth

from .conftest import dir_person
from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(api, "_proxy_cache", (0.0, set()))
    api.PROXY_SEEN.clear()
    return login(TestClient(api.app), "admin")


def test_settings_admin_only(client):  # noqa: F811
    assert client.get("/api/admin/settings").status_code == 403
    assert client.put("/api/admin/settings", json={"external_url": "https://x.y"}).status_code == 403


def test_defaults_and_reset(admin):
    j = admin.get("/api/admin/settings").json()
    assert j["prompt_bewohnende"] == appsettings.PROMPT_RESIDENTS and j["smtp_password_set"] is False
    j = admin.put("/api/admin/settings", json={"prompt_mitarbeitende": "Neu"}).json()
    assert j["prompt_mitarbeitende"] == "Neu"
    j = admin.put("/api/admin/settings", json={"prompt_mitarbeitende": ""}).json()  # leer = Standard
    assert j["prompt_mitarbeitende"] == appsettings.PROMPT_STAFF


def test_validation(admin):
    for body in ({"external_url": "portrait.example.org"}, {"trusted_proxies": "npm.local"},
                 {"smtp_port": "abc"}, {"smtp_security": "tls13"}, {"mail_body": "ohne Platzhalter"},
                 {"unbekannt": "x"}):
        assert admin.put("/api/admin/settings", json=body).status_code == 400, body


def test_external_url_used_in_invite_links(admin):
    admin.put("/api/admin/settings", json={"external_url": "https://portrait.example.org/"})
    dir_person("Erika")
    link = admin.post("/api/invites", json={"person": "Erika"}).json()["link"]
    assert link.startswith("https://portrait.example.org/e#")


def test_smtp_password_encrypted_and_write_only(admin):
    j = admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_user": "u@example.org",
                                               "smtp_password": "streng-geheim-42"}).json()
    assert j["smtp_password_set"] is True and "smtp_password" not in j
    assert b"streng-geheim-42" not in api.AUTH_DB.read_bytes()
    con = auth.connect(api.AUTH_DB)
    assert appsettings.get_secret(con, "smtp_password", api.settings.secret_key) == "streng-geheim-42"
    j = admin.put("/api/admin/settings", json={"smtp_password": ""}).json()
    assert j["smtp_password_set"] is False


def test_trusted_proxy_from_settings(admin):
    """Proxy-Header werden erst übernommen, wenn die Proxy-IP eingetragen ist; vorher wird sie gemeldet."""
    npm = ("192.0.2.10", 40000)  # Test-IP des "NPM"
    h = {"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"}
    body = {"username": "anna", "password": "geheim-genug-123"}
    r = TestClient(api.app, client=npm).post("/api/login", json=body, headers=h)
    assert "secure" not in r.headers["set-cookie"].lower()          # nicht vertrauenswürdig
    assert "192.0.2.10" in admin.get("/api/admin/settings").json()["proxies_seen"]
    assert admin.put("/api/admin/settings", json={"trusted_proxies": "192.0.2.10"}).status_code == 200
    r = TestClient(api.app, client=npm).post("/api/login", json=body, headers=h)
    assert "secure" in r.headers["set-cookie"].lower()              # https vom Proxy übernommen
    assert "192.0.2.10" not in admin.get("/api/admin/settings").json()["proxies_seen"]


def test_test_mail_errors_without_config(admin):
    r = admin.post("/api/admin/settings/test-mail", json={"to": "a@example.org"})
    assert r.status_code == 400 and "Absender" in r.json()["detail"]


def test_mailer_sends_via_smtp(admin, monkeypatch):
    sent = []

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent.append(("connect", host, port))

        def starttls(self, context=None):
            sent.append("starttls")

        def login(self, user, pw):
            sent.append(("login", user, pw))

        def send_message(self, msg):
            sent.append(("send", msg["To"], msg["Subject"]))

        def quit(self):
            pass
    import smtplib
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_user": "u@example.org",
                                           "smtp_password": "pw-123", "smtp_from": "u@example.org"})
    assert admin.post("/api/admin/settings/test-mail", json={"to": "admin@example.org"}).status_code == 200
    assert sent[0] == ("connect", "mail.example.org", 587) and "starttls" in sent
    assert ("login", "u@example.org", "pw-123") in sent and sent[-1][0] == "send"
