"""SP-42c: Zwei-Faktor-Anmeldung (TOTP) – RFC-6238-Testvektor, Einrichtung, Login in zwei Schritten, Replay-Schutz,
Wiederherstellungscodes, Rate-Limit, Admin-Pflicht, Zurücksetzen durch Admin. Geheimnis nie im Klartext in der DB."""
from __future__ import annotations

import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, totp

from .test_api import PW, anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def env(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    api.TWO_FA_TICKETS.clear()
    return anon


def test_rfc6238_vector():
    # RFC 6238 Anhang B, SHA-1, Schlüssel "12345678901234567890", T=59 -> 94287082 (8 Stellen) -> letzte 6: 287082
    import base64
    secret = base64.b32encode(b"12345678901234567890").decode()
    assert totp.code_at(secret, 59 // 30) == "287082"
    assert totp.verify(secret, "287082", now=59) == 1 and totp.verify(secret, "287082", last_step=1, now=59) is None


def enable(c) -> tuple[str, list[str]]:
    r = c.post("/api/me/2fa/setup").json()
    assert r["uri"].startswith("otpauth://totp/Portrait%20Studio:") and r["qr_svg"].lstrip().startswith("<svg")
    assert c.post("/api/me/2fa/enable", json={"code": "000000"}).status_code == 400
    codes = c.post("/api/me/2fa/enable", json={"code": totp.code_at(r["secret"], totp.now_step())}).json()["recovery_codes"]
    return r["secret"], codes


def password_step(name="anna"):
    c = TestClient(api.app)
    r = c.post("/api/login", json={"username": name, "password": PW})
    assert r.status_code == 200 and "set-cookie" not in r.headers
    return c, r.json()


def test_setup_and_two_step_login(env):
    c = login(TestClient(api.app))
    secret, codes = enable(c)
    assert len(codes) == 8 and c.get("/api/me").json()["totp_enabled"] is True
    assert secret.encode() not in api.AUTH_DB.read_bytes()                       # verschlüsselt
    c2, j = password_step()
    assert j["2fa_required"] is True and c2.get("/api/me").status_code == 401     # noch keine Session
    assert c2.post("/api/login/2fa", json={"ticket": j["ticket"], "code": "123456"}).status_code == 401
    # Replay: der bei der Einrichtung benutzte Schritt wird nicht noch einmal akzeptiert -> nächsten Schritt nehmen
    code = totp.code_at(secret, totp.now_step() + 1)
    r = c2.post("/api/login/2fa", json={"ticket": j["ticket"], "code": code})
    assert r.status_code == 200 and c2.get("/api/me").status_code == 200
    assert c2.post("/api/login/2fa", json={"ticket": j["ticket"], "code": code}).status_code == 401  # Ticket verbraucht
    c3, j3 = password_step()
    assert c3.post("/api/login/2fa", json={"ticket": j3["ticket"], "code": code}).status_code == 401  # Replay


def test_recovery_code_once(env):
    c = login(TestClient(api.app))
    _, codes = enable(c)
    c2, j = password_step()
    assert c2.post("/api/login/2fa", json={"ticket": j["ticket"], "code": codes[0].upper()}).status_code == 200
    assert c2.get("/api/me").json()["recovery_left"] == 7
    c3, j3 = password_step()
    assert c3.post("/api/login/2fa", json={"ticket": j3["ticket"], "code": codes[0]}).status_code == 401


def test_rate_limit_and_expiry(env, monkeypatch):
    c = login(TestClient(api.app))
    enable(c)
    _, j = password_step()
    for _ in range(3):  # Test-Limiter: 3 Fehlversuche je Benutzer
        TestClient(api.app).post("/api/login/2fa", json={"ticket": j["ticket"], "code": "000000"})
    assert TestClient(api.app).post("/api/login/2fa", json={"ticket": j["ticket"], "code": "000000"}).status_code == 429
    api.TWO_FA_TICKETS["alt"] = (1, "x", time.time() - 1)
    assert TestClient(api.app).post("/api/login/2fa", json={"ticket": "alt", "code": "1"}).status_code == 401


def test_disable_and_admin_reset(env):
    c = login(TestClient(api.app))
    enable(c)
    assert c.post("/api/me/2fa/disable", json={"password": "falsch"}).status_code == 400
    assert c.post("/api/me/2fa/disable", json={"password": PW}).status_code == 200
    assert c.get("/api/me").json()["totp_enabled"] is False
    enable(c)
    admin = login(TestClient(api.app), "admin")
    uid = c.get("/api/me").json()["id"]
    assert admin.post(f"/api/admin/users/{uid}/2fa/reset").status_code == 200
    assert c.get("/api/me").status_code == 401                                    # Sessions beendet
    assert TestClient(api.app).post("/api/login", json={"username": "anna", "password": PW}).json()["username"] == "anna"


def test_require_2fa_for_admins(env):
    admin = login(TestClient(api.app), "admin")
    assert admin.put("/api/admin/settings", json={"require_2fa_admin": "1"}).status_code == 200
    r = admin.get("/api/admin/users")
    assert r.status_code == 403 and "Zwei-Faktor" in r.json()["detail"]
    assert admin.get("/api/me").json()["require_2fa"] is True
    secret, _ = enable(admin)                                                     # Profil bleibt erreichbar
    c2, j = password_step("admin")
    c2.post("/api/login/2fa", json={"ticket": j["ticket"], "code": totp.code_at(secret, totp.now_step() + 1)})
    assert c2.get("/api/admin/users").status_code == 200
    assert c2.post("/api/me/2fa/disable", json={"password": PW}).status_code == 400  # Pflicht -> nicht abschaltbar
    con = auth.connect(api.AUTH_DB)
    assert auth.get_user(con, c2.get("/api/me").json()["id"])["totp_enabled"]
