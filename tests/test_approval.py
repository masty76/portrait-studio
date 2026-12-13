"""SP-38: Freigabe-Workflow – Einladungsfotos 'zu prüfen', Export/Druck-Sperre, Freigeben, Ablehnen mit neuem Link."""
from __future__ import annotations

import io
import zipfile
from urllib.parse import unquote

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import invites

from .conftest import nr
from .test_api import anon, client, login, restrict  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "invites")
    monkeypatch.setattr(invites, "BLOCKING", set())
    return login(TestClient(api.app), "admin")


def submit_via_invite(c, data, person_id):
    link = c.post("/api/persons/invite", json={"ids": [person_id], "channel": "link"}).json()["results"][0]["link"]
    g = TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]})
    g.post("/api/invite/photo", files={"file": ("a.png", data, "image/png")})
    r = g.post("/api/invite/confirm", json={"consent": True})
    assert r.status_code == 200, r.text
    return r.json(), link


def only_portrait(c):
    ps = c.get("/api/portraits").json()["portraits"]
    assert len(ps) == 1
    return ps[0]


def test_invite_photo_pending_until_approved(admin, astronaut_bytes):
    pid = admin.post("/api/persons", json={"name": "Erika Muster", "external_id": "1"}).json()["id"]
    res, _ = submit_via_invite(admin, astronaut_bytes, pid)
    assert res["pending"] is True
    p = only_portrait(admin)
    assert p["status"] == "pending"
    assert admin.get("/api/portraits/pending-count").json()["pending"] == 1
    assert [x["id"] for x in admin.get("/api/portraits?status=pending").json()["portraits"]] == [p["id"]]
    assert admin.get(p["urls"]["thumb"]).status_code == 200                     # ansehen zum Prüfen: ja
    assert admin.post("/api/export", data={"scope": "selected", "ids": p["id"]}).status_code == 409
    assert admin.post("/api/export", data={"scope": "all"}).status_code == 404   # nichts Freigegebenes
    lay = admin.get("/api/print-layouts").json()["layouts"][0]["id"]
    assert admin.post("/api/print", json={"layout_id": lay, "person_ids": [pid]}).status_code == 404
    # freigeben
    r = admin.post(f"/api/portraits/{p['id']}/approve")
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert admin.post(f"/api/portraits/{p['id']}/approve").status_code == 409
    assert admin.post("/api/export", data={"scope": "selected", "ids": p["id"]}).status_code == 200
    assert admin.post("/api/print", json={"layout_id": lay, "person_ids": [pid]}).status_code == 200
    assert admin.get("/api/portraits/pending-count").json()["pending"] == 0


def test_studio_upload_and_disabled_approval_are_approved(admin, astronaut_bytes):
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Studio"})
    assert only_portrait(admin)["status"] == "approved"
    admin.delete(f"/api/portraits/{r.json()['id']}")
    admin.put("/api/admin/settings", json={"approval_bewohnende": "0"})
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Anna Alt", "group": "bewohnende"}).json()["id"]
    res, _ = submit_via_invite(admin, astronaut_bytes, pid)
    assert res["pending"] is False and only_portrait(admin)["status"] == "approved"


def test_reject_creates_new_link_and_mail(admin, astronaut_bytes, monkeypatch):
    import smtplib
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def starttls(self, context=None): pass
        def login(self, u, p): pass
        def send_message(self, msg): sent.append((msg["To"], msg["Subject"], msg.get_content()))
        def quit(self): pass
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org"})
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Erika Muster", "email": "erika@example.org",
                                           "phone": "079 111 22 33"}).json()["id"]
    _, old_link = submit_via_invite(admin, astronaut_bytes, pid)
    p = only_portrait(admin)
    assert admin.post(f"/api/portraits/{p['id']}/reject", json={"reason": " "}).status_code == 400
    r = admin.post(f"/api/portraits/{p['id']}/reject", json={"reason": "Bild unscharf"}).json()
    assert r["mail"] == "ok" and "/e#" in r["link"] and r["whatsapp_url"].startswith("https://wa.me/41791112233")
    assert "Bild unscharf" in unquote(r["whatsapp_url"])
    to, subject, body = sent[-1]
    assert "erika@example.org" in to and "nochmals" in subject and "Bild unscharf" in body and r["link"] in body
    assert admin.get("/api/portraits").json()["portraits"] == []                  # Bild gelöscht
    new = TestClient(api.app, headers={"X-Invite-Token": r["link"].split("#")[1]})
    assert new.get("/api/invite").json()["person"] == "Erika Muster"             # neuer Link gültig
    assert admin.post(f"/api/portraits/{p['id']}/reject", json={"reason": "x"}).status_code == 404


def test_reviewer_rights(admin, client, astronaut_bytes):  # noqa: F811
    restrict()  # SP-42: eingeschränktes Konto -> nur eigene Uploads
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Fremd"}).json()["id"]
    submit_via_invite(admin, astronaut_bytes, pid)
    p = only_portrait(admin)
    assert client.post(f"/api/portraits/{p['id']}/approve").status_code == 404   # nicht ihre Einladung
    assert client.get("/api/portraits/pending-count").json()["pending"] == 0


def test_export_all_skips_pending(admin, astronaut_bytes):
    admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Freigegeben"})
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Wartet"}).json()["id"]
    submit_via_invite(admin, astronaut_bytes, pid)
    r = admin.post("/api/export", data={"scope": "all", "type": "jpg"})
    assert r.headers["content-type"] == "image/jpeg"                             # nur 1 Bild -> Einzeldatei
    assert "Freigegeben" in r.headers["content-disposition"]
    with pytest.raises(zipfile.BadZipFile):
        zipfile.ZipFile(io.BytesIO(r.content))
