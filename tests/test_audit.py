"""SP-42b: Audit-Log – Einträge für relevante Aktionen, keine Geheimnisse, nur Admins lesen, Bereinigung."""
from __future__ import annotations

import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import audit, auth

from .conftest import dir_person, nr
from .test_api import PW, anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    return login(TestClient(api.app), "admin")


def actions(c, **params):
    return [(e["action"], e["username"], e["target"]) for e in c.get("/api/admin/audit", params=params).json()["entries"]]


def test_login_logout_and_failures(admin):
    TestClient(api.app).post("/api/login", json={"username": "anna", "password": "falsch-falsch"})
    c = login(TestClient(api.app))
    c.post("/api/logout")
    acts = actions(admin)
    assert ("login.failed", "", "anna") in acts and ("login.ok", "anna", "") in acts and ("logout", "anna", "") in acts
    e = admin.get("/api/admin/audit", params={"action": "login.failed"}).json()["entries"][0]
    assert e["ip"] == "testclient" and e["label"] == "Anmeldung fehlgeschlagen"


def test_actions_logged_with_details(admin, astronaut_bytes):
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Erika Muster"}).json()["id"]
    port = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": pid}).json()["id"]
    admin.post("/api/export", data={"scope": "selected", "ids": port})
    admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"})
    admin.post("/api/persons/exit", json={"ids": [pid], "immediate": True})
    acts = [a for a, _, _ in actions(admin)]
    for a in ("person.create", "portrait.upload", "export", "invite.send", "person.exit"):
        assert a in acts, a
    exp = admin.get("/api/admin/audit", params={"action": "export"}).json()["entries"][0]
    assert exp["detail"]["anzahl"] == 1 and exp["target"] == "selected" and exp["username"] == "admin"


def test_failed_or_forbidden_not_logged(admin, anon):  # noqa: F811
    user = login(TestClient(api.app))
    assert user.post("/api/admin/output-presets", json={"name": "X"}).status_code == 403
    assert admin.post("/api/admin/output-presets", json={"name": "X", "width": 1}).status_code == 400
    assert "preset.save" not in [a for a, _, _ in actions(admin)]


def test_settings_logged_without_values(admin):
    admin.put("/api/admin/settings", json={"smtp_password": "streng-geheim-99", "smtp_host": "mail.example.org"})
    e = admin.get("/api/admin/audit", params={"action": "settings"}).json()["entries"][0]
    assert e["detail"] == {"schluessel": ["smtp_host", "smtp_password"]}
    assert b"streng-geheim-99" not in api.AUTH_DB.read_bytes()


def test_invite_submission_logged_without_login(admin, astronaut_bytes, tmp_path, monkeypatch):
    from portrait_studio import invites
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "inv")
    monkeypatch.setattr(invites, "BLOCKING", set())
    dir_person("Eva Gast")
    link = admin.post("/api/invites", json={"person": "Eva Gast"}).json()["link"]
    g = TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]})
    g.post("/api/invite/photo", files={"file": ("a.png", astronaut_bytes, "image/png")})
    g.post("/api/invite/confirm", json={"consent": True})
    assert ("invite.submitted", "(Einladungslink)", "Eva Gast") in actions(admin)


def test_admin_only_and_prune(admin, anon):  # noqa: F811
    assert login(TestClient(api.app)).get("/api/admin/audit").status_code == 403
    con = auth.connect(api.AUTH_DB)
    audit.log(con, "export", 1, "admin", "alt")
    with con:
        con.execute("UPDATE audit_log SET ts = ? WHERE target = 'alt'", (time.time() - 400 * 86400,))
    assert audit.prune(con, time.time()) == 1
    assert "alt" not in [t for _, _, t in actions(admin)]
