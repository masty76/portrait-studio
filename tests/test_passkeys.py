"""Passkeys (WebAuthn): Registrieren im Profil, Anmelden ohne Passwort, Passkey als zweiter Faktor nach dem Passwort,
2FA-Pflicht für Admins, Schutz gegen fremde Origin/RP, Replay der Challenge, Löschen/Zurücksetzen.

Ein kleiner Software-Authenticator (P-256, Format "none") erzeugt echte Signaturen – geprüft wird also wirklich mit
der WebAuthn-Bibliothek, nichts ist gemockt.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct

import cbor2
import pytest
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url

import portrait_studio.api as api
from portrait_studio import auth, passkeys

from .test_api import PW, anon, login  # noqa: F401 – Fixtures

ORIGIN, RP_ID = "http://testserver", "testserver"   # TestClient-Adresse


class SoftAuthenticator:
    """Ein Gerät mit einem Passkey. flags: UP (0x01) + UV (0x04); bei Registrierung zusätzlich AT (0x40)."""

    def __init__(self, origin: str = ORIGIN, rp_id: str = RP_ID, uv: bool = True):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cred_id = os.urandom(32)
        self.counter = 0
        self.origin, self.rp_id, self.uv = origin, rp_id, uv
        self.user_handle = b""

    def _flags(self, extra: int = 0) -> bytes:
        return bytes([0x01 | (0x04 if self.uv else 0) | extra])

    def _client_data(self, kind: str, challenge: str) -> bytes:
        return json.dumps({"type": kind, "challenge": challenge, "origin": self.origin, "crossOrigin": False}).encode()

    def create(self, options: dict) -> dict:
        self.user_handle = base64url_to_bytes(options["user"]["id"])
        nums = self.key.public_key().public_numbers()
        cose = cbor2.dumps({1: 2, 3: -7, -1: 1, -2: nums.x.to_bytes(32, "big"), -3: nums.y.to_bytes(32, "big")})
        auth_data = (hashlib.sha256(self.rp_id.encode()).digest() + self._flags(0x40) + struct.pack(">I", 0)
                     + bytes(16) + struct.pack(">H", len(self.cred_id)) + self.cred_id + cose)
        att = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data})
        cid = bytes_to_base64url(self.cred_id)
        return {"id": cid, "rawId": cid, "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": bytes_to_base64url(self._client_data("webauthn.create", options["challenge"])),
                             "attestationObject": bytes_to_base64url(att), "transports": ["internal"]}}

    def get(self, options: dict) -> dict:
        self.counter += 1
        auth_data = hashlib.sha256(self.rp_id.encode()).digest() + self._flags() + struct.pack(">I", self.counter)
        cdj = self._client_data("webauthn.get", options["challenge"])
        sig = self.key.sign(auth_data + hashlib.sha256(cdj).digest(), ec.ECDSA(hashes.SHA256()))
        cid = bytes_to_base64url(self.cred_id)
        return {"id": cid, "rawId": cid, "type": "public-key", "clientExtensionResults": {},
                "response": {"clientDataJSON": bytes_to_base64url(cdj), "authenticatorData": bytes_to_base64url(auth_data),
                             "signature": bytes_to_base64url(sig), "userHandle": bytes_to_base64url(self.user_handle)}}


@pytest.fixture
def env(anon):  # noqa: F811
    api.TWO_FA_TICKETS.clear()
    passkeys._CHALLENGES.clear()
    return anon


def register(c: TestClient, dev: SoftAuthenticator, name: str = "Handy") -> int:
    r = c.post("/api/me/passkeys/options", json={"password": PW})
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["options"]["rp"]["id"] == RP_ID
    assert o["options"]["authenticatorSelection"]["residentKey"] == "required"
    assert o["options"]["authenticatorSelection"]["userVerification"] == "required"
    r = c.post("/api/me/passkeys", json={"challenge_id": o["challenge_id"], "credential": dev.create(o["options"]),
                                         "name": name})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def passkey_login(dev: SoftAuthenticator, ticket: str = "", c: TestClient | None = None):
    c = c or TestClient(api.app)
    o = c.post("/api/login/passkey/options", json={"ticket": ticket}).json()
    r = c.post("/api/login/passkey", json={"challenge_id": o["challenge_id"], "credential": dev.get(o["options"]),
                                           "ticket": ticket})
    return c, r


def test_register_and_login_without_password(env):
    c = login(TestClient(api.app))
    dev = SoftAuthenticator()
    register(c, dev, "  Mein\nHandy  ")
    lst = c.get("/api/me/passkeys").json()["passkeys"]
    assert [p["name"] for p in lst] == ["Mein Handy"] and lst[0]["last_used"] is None
    assert c.get("/api/me").json()["passkeys"] == 1
    c2, r = passkey_login(dev)
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "anna" and c2.get("/api/me").status_code == 200
    assert c.get("/api/me/passkeys").json()["passkeys"][0]["last_used"] is not None
    # Server speichert nur den öffentlichen Schlüssel
    row = auth.connect(api.AUTH_DB).execute("SELECT public_key, sign_count FROM passkeys").fetchone()
    assert len(row[0]) < 200 and row[1] == 1


def test_registration_needs_password(env):
    c = login(TestClient(api.app))
    assert c.post("/api/me/passkeys/options", json={"password": "falsch-falsch"}).status_code == 400
    assert TestClient(api.app).post("/api/me/passkeys/options", json={"password": PW}).status_code == 401


def test_password_login_then_requires_passkey(env):
    c = login(TestClient(api.app))
    dev = SoftAuthenticator()
    register(c, dev)
    c2 = TestClient(api.app)
    r = c2.post("/api/login", json={"username": "anna", "password": PW})
    j = r.json()
    assert j["2fa_required"] and j["methods"] == ["passkey"] and "set-cookie" not in r.headers
    assert c2.get("/api/me").status_code == 401
    # Passkey eines ANDEREN Kontos passt nicht zum Ticket
    other = login(TestClient(api.app), "admin")
    dev2 = SoftAuthenticator()
    register(other, dev2)
    o = c2.post("/api/login/passkey/options", json={"ticket": j["ticket"]}).json()
    assert [a["id"] for a in o["options"]["allowCredentials"]] == [bytes_to_base64url(dev.cred_id)]
    r = c2.post("/api/login/passkey", json={"challenge_id": o["challenge_id"], "credential": dev2.get(o["options"]),
                                            "ticket": j["ticket"]})
    assert r.status_code == 401
    _, r = passkey_login(dev, j["ticket"], c2)
    assert r.status_code == 200 and c2.get("/api/me").json()["username"] == "anna"


def test_wrong_origin_rp_and_missing_uv_rejected(env):
    c = login(TestClient(api.app))
    dev = SoftAuthenticator()
    register(c, dev)
    for evil in (SoftAuthenticator(origin="https://evil.example"), SoftAuthenticator(rp_id="evil.example")):
        evil.key, evil.cred_id = dev.key, dev.cred_id
        _, r = passkey_login(evil)
        assert r.status_code == 401
    dev.uv = False
    _, r = passkey_login(dev)
    assert r.status_code == 401
    # Registrierung über fremde Origin scheitert ebenfalls
    o = c.post("/api/me/passkeys/options", json={"password": PW}).json()
    bad = SoftAuthenticator(origin="https://evil.example")
    assert c.post("/api/me/passkeys", json={"challenge_id": o["challenge_id"],
                                            "credential": bad.create(o["options"])}).status_code == 400


def test_challenge_single_use_and_counter(env):
    c = login(TestClient(api.app))
    dev = SoftAuthenticator()
    register(c, dev)
    c2 = TestClient(api.app)
    o = c2.post("/api/login/passkey/options", json={}).json()
    cred = dev.get(o["options"])
    assert c2.post("/api/login/passkey", json={"challenge_id": o["challenge_id"], "credential": cred}).status_code == 200
    # gleiche Antwort noch einmal -> Challenge verbraucht
    assert c2.post("/api/login/passkey", json={"challenge_id": o["challenge_id"], "credential": cred}).status_code == 401
    # geklontes Gerät mit altem Zähler -> abgelehnt
    o = c2.post("/api/login/passkey/options", json={}).json()
    dev.counter = 0
    assert c2.post("/api/login/passkey", json={"challenge_id": o["challenge_id"],
                                               "credential": dev.get(o["options"])}).status_code == 401


def test_inactive_user_cannot_login(env):
    c = login(TestClient(api.app))
    dev = SoftAuthenticator()
    register(c, dev)
    con = auth.connect(api.AUTH_DB)
    with con:
        con.execute("UPDATE users SET active = 0 WHERE username = 'anna'")
    _, r = passkey_login(dev)
    assert r.status_code == 401


def test_passkey_satisfies_admin_2fa_requirement(env):
    a = login(TestClient(api.app), "admin")
    assert a.put("/api/admin/settings", json={"require_2fa_admin": "1"}).status_code == 200
    assert a.get("/api/admin/users").status_code == 403
    dev = SoftAuthenticator()
    pk = register(a, dev)
    assert a.get("/api/admin/users").status_code == 200
    # letzter Passkey eines Admins ohne TOTP darf bei Pflicht nicht gelöscht werden
    assert a.delete(f"/api/me/passkeys/{pk}").status_code == 400
    dev2 = SoftAuthenticator()
    register(a, dev2, "Schlüssel")
    assert a.delete(f"/api/me/passkeys/{pk}").status_code == 200
    users = {u["username"]: u for u in a.get("/api/admin/users").json()["users"]}
    assert users["admin"]["passkeys"] == 1


def test_rename_delete_only_own_and_admin_reset(env):
    c = login(TestClient(api.app))
    dev = SoftAuthenticator()
    pk = register(c, dev)
    a = login(TestClient(api.app), "admin")
    assert a.post(f"/api/me/passkeys/{pk}/rename", json={"name": "x"}).status_code == 404
    assert a.delete(f"/api/me/passkeys/{pk}").status_code == 404
    assert c.post(f"/api/me/passkeys/{pk}/rename", json={"name": "Laptop"}).status_code == 200
    assert c.get("/api/me/passkeys").json()["passkeys"][0]["name"] == "Laptop"
    anna = [u for u in a.get("/api/admin/users").json()["users"] if u["username"] == "anna"][0]
    assert a.post(f"/api/admin/users/{anna['id']}/2fa/reset").status_code == 200
    assert c.get("/api/me").status_code == 401           # Sitzungen beendet
    _, r = passkey_login(dev)
    assert r.status_code == 401                          # Passkey entfernt


def test_cli_reset_removes_passkeys(env):
    c = login(TestClient(api.app))
    register(c, SoftAuthenticator())
    con = auth.connect(api.AUTH_DB)
    auth.reset_2fa(con, "anna")
    assert con.execute("SELECT COUNT(*) FROM passkeys").fetchone()[0] == 0


def test_rp_for_external_url():
    rp = passkeys.rp_for("http://portrait.example.org/", "https://portrait.example.org")
    assert rp == passkeys.RP("portrait.example.org", "https://portrait.example.org")
    rp = passkeys.rp_for("http://10.0.0.5:8000/", "https://portrait.example.org")
    assert rp == passkeys.RP("10.0.0.5", "http://10.0.0.5:8000")
    assert passkeys.clean_name("") == "Passkey" and len(passkeys.clean_name("x" * 200)) == 60


# --- SP-108: Reserve + Benachrichtigung ------------------------------------------------------------
class _SyncThread:
    """Führt den Mail-Hintergrundthread sofort aus, damit der Test nicht warten muss."""

    def __init__(self, target, daemon=None):
        self.target = target

    def start(self):
        self.target()


@pytest.fixture
def mails(env, monkeypatch):
    sent: list = []
    con = auth.connect(api.AUTH_DB)
    con.execute("UPDATE users SET email = username || '@example.org'")
    con.commit()
    monkeypatch.setattr(api.threading, "Thread", _SyncThread)
    monkeypatch.setattr(api.mailer, "configured", lambda con: True)
    monkeypatch.setattr(api.mailer, "send", lambda con, key, msgs: sent.append(msgs) or {})
    return sent


def test_change_notifies_owner_and_admins_only(mails):
    c = login(TestClient(api.app))
    pk = register(c, SoftAuthenticator(), "Geheimname")
    users = auth.list_users(auth.connect(api.AUTH_DB))
    want = {u["email"] for u in users if u["active"] and (u["role"] == "admin" or u["username"] == "anna")}
    assert len(mails) == 1 and {m[1] for m in mails[0]} == want and len(mails[0]) == len(want)
    assert "Konto: anna" in mails[0][0][3] and "Passkey hinzugefügt" in mails[0][0][3]
    # Fehlgeschlagenes Löschen meldet nichts, erfolgreiches schon
    assert c.delete("/api/me/passkeys/99999").status_code == 404 and len(mails) == 1
    assert c.delete(f"/api/me/passkeys/{pk}").status_code == 200
    assert len(mails) == 2 and "Passkey entfernt" in mails[1][0][3]


def test_admin_reset_notifies_only_if_passkeys_existed(mails):
    c = login(TestClient(api.app))
    uid = c.get("/api/me").json()["id"]
    admin = login(TestClient(api.app), "admin")
    assert admin.post(f"/api/admin/users/{uid}/2fa/reset").status_code == 200 and mails == []
    register(login(TestClient(api.app)), SoftAuthenticator())
    assert admin.post(f"/api/admin/users/{uid}/2fa/reset").status_code == 200
    assert len(mails) == 2 and "zurückgesetzt" in mails[1][0][3]


def test_mail_failure_does_not_block_change(mails, monkeypatch):
    def boom(*_a):
        raise api.mailer.MailError("Server weg")
    monkeypatch.setattr(api.mailer, "send", boom)
    c = login(TestClient(api.app))
    register(c, SoftAuthenticator())
    assert c.get("/api/me").json()["passkeys"] == 1


def test_profile_warns_about_single_passkey():
    html = (api.STATIC / "profile.html").read_text()
    assert 'id="pk-single" class="warn" hidden' in html
    assert "me.passkeys === 1 && !me.totp_enabled" in html
