"""SP-16: Login, Sessions, Zugriffsschutz, Rate-Limits, CLI.
Nutzt die Fixtures ``anon``/``client`` aus test_api (eigene Test-DB, Attrappe statt rembg)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth

from .test_api import PW, anon, client, login  # noqa: F401 – Fixtures wiederverwenden


# --- Passwörter / DB ---------------------------------------------------------------------
def test_password_hash_roundtrip_and_salt():
    h1, h2 = auth.hash_password("korrekt-pferd"), auth.hash_password("korrekt-pferd")
    assert h1 != h2 and h1.startswith("scrypt$")                  # Salz -> verschiedene Hashes
    assert auth.verify_password("korrekt-pferd", h1)
    assert not auth.verify_password("falsch-pferd", h1)
    assert not auth.verify_password("x", "kaputt")


def test_add_user_validation(tmp_path):
    con = auth.connect(tmp_path / "a.db")
    with pytest.raises(ValueError):
        auth.add_user(con, "kurz", "123")                         # Passwort zu kurz
    with pytest.raises(ValueError):
        auth.add_user(con, "bad name!", "lang-genug-123")
    with pytest.raises(ValueError):
        auth.add_user(con, "x", "lang-genug-123", role="gott")
    auth.add_user(con, "Max", "lang-genug-123")
    assert auth.authenticate(con, "max", "lang-genug-123")         # Benutzername ohne Groß/klein


def test_sessions_stored_hashed(tmp_path):
    con = auth.connect(tmp_path / "a.db")
    auth.add_user(con, "eva", "lang-genug-123")
    token = auth.create_session(con, auth.authenticate(con, "eva", "lang-genug-123"), 1)
    stored = [r[0] for r in con.execute("SELECT token_hash FROM sessions")]
    assert token not in stored and len(stored) == 1               # DB-Leck verrät kein Cookie
    assert auth.session_user(con, token).username == "eva"


def test_expired_session_rejected(tmp_path):
    con = auth.connect(tmp_path / "a.db")
    auth.add_user(con, "eva", "lang-genug-123")
    token = auth.create_session(con, auth.authenticate(con, "eva", "lang-genug-123"), hours=-1)
    assert auth.session_user(con, token) is None


# --- HTTP: Schutz -------------------------------------------------------------------------
@pytest.mark.parametrize("method,url", [("get", "/api/presets"), ("get", "/api/me"),
                                        ("post", "/api/process"), ("get", "/api/jobs/abc/meta.json")])
def test_endpoints_require_login(anon, method, url):  # noqa: F811
    assert getattr(anon, method)(url).status_code == 401


def test_index_redirects_to_login(anon):  # noqa: F811
    r = anon.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login.html"
    assert anon.get("/index.html", follow_redirects=False).status_code == 303
    assert anon.get("/login.html").status_code == 200
    assert anon.get("/healthz").status_code == 200                # Monitoring bleibt offen
    assert anon.get("/docs").status_code == 404 and anon.get("/openapi.json").status_code == 404


def test_login_sets_httponly_cookie(anon):  # noqa: F811
    r = anon.post("/api/login", json={"username": "anna", "password": PW})
    assert r.status_code == 200 and r.json()["username"] == "anna"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert anon.get("/api/me").json()["role"] == "editor"  # SP-42: frühere Rolle "user"


def test_wrong_password_and_unknown_user_same_answer(anon):  # noqa: F811
    a = anon.post("/api/login", json={"username": "anna", "password": "falsch-falsch"})
    b = anon.post("/api/login", json={"username": "niemand", "password": "falsch-falsch"})
    assert a.status_code == b.status_code == 401 and a.json() == b.json()


def test_logout_revokes_session(client):  # noqa: F811
    assert client.post("/api/logout").status_code == 200
    assert client.get("/api/me").status_code == 401


def test_login_rate_limit(anon):  # noqa: F811
    for _ in range(3):
        assert anon.post("/api/login", json={"username": "anna", "password": "falsch-falsch"}).status_code == 401
    # gesperrt – auch das richtige Passwort hilft im Fenster nicht
    assert anon.post("/api/login", json={"username": "anna", "password": PW}).status_code == 429


def test_upload_rate_limit(client, monkeypatch, astronaut_bytes):  # noqa: F811
    monkeypatch.setattr(api, "UPLOADS", auth.RateLimiter(1, 3600))
    files = {"file": ("a.png", astronaut_bytes, "image/png")}
    assert client.post("/api/process", files=files).status_code == 200
    assert client.post("/api/process", files=files).status_code == 429


def test_disabled_user_loses_session(client):  # noqa: F811
    auth.set_active(auth.connect(api.AUTH_DB), "anna", False)
    assert client.get("/api/me").status_code == 401
    assert client.post("/api/login", json={"username": "anna", "password": PW}).status_code == 401


def test_foreign_origin_post_rejected(client):  # noqa: F811
    r = client.post("/api/logout", headers={"origin": "https://evil.example"})
    assert r.status_code == 403


def test_jobs_only_for_owner_or_admin(client, astronaut_bytes):  # noqa: F811
    url = client.post("/api/process", files={"file": ("a.png", astronaut_bytes, "image/png")}).json()["urls"]["meta"]
    assert client.get(url).status_code == 200
    # andere Person (zweiter Client, gleiche DB)
    con = auth.connect(api.AUTH_DB)
    auth.add_user(con, "bob", PW)
    bob = login(TestClient(api.app), "bob")
    assert bob.get(url).status_code == 404
    assert login(TestClient(api.app), "admin").get(url).status_code == 200


def test_proxy_headers_only_from_trusted(anon):  # noqa: F811
    """X-Forwarded-For eines nicht vertrauenswürdigen Clients darf das IP-Rate-Limit nicht umgehen."""
    for i in range(10):
        anon.post("/api/login", json={"username": f"u{i}", "password": "falsch-falsch"},
                  headers={"x-forwarded-for": f"10.0.0.{i}"})
    r = anon.post("/api/login", json={"username": "anna", "password": PW}, headers={"x-forwarded-for": "10.9.9.9"})
    assert r.status_code == 429


# --- CLI ------------------------------------------------------------------------------------
def test_cli_add_list_passwd_delete(tmp_path, monkeypatch, capsys):
    from scripts import users
    monkeypatch.setattr(users.settings, "auth_db", tmp_path / "cli.db")
    assert users.main(["add", "pat", "--admin"]) == 0
    out = capsys.readouterr().out
    pw = out.split("sichtbar): ")[1].strip()
    con = auth.connect(tmp_path / "cli.db")
    assert auth.authenticate(con, "pat", pw).is_admin
    assert users.main(["add", "pat"]) == 1                       # doppelt
    assert users.main(["passwd", "pat"]) == 0
    assert auth.authenticate(con, "pat", pw) is None             # altes Passwort ungültig
    assert users.main(["list"]) == 0 and "pat" in capsys.readouterr().out
    assert users.main(["delete", "pat"]) == 0
    assert users.main(["delete", "pat"]) == 1


def test_cli_reset_2fa_disables_totp_ends_sessions_and_audits(tmp_path, monkeypatch, capsys):
    """SP-97: Notfall-Reset, wenn der einzige Admin Handy und Wiederherstellungscodes verloren hat."""
    from portrait_studio import audit
    from scripts import users
    db = tmp_path / "cli.db"
    monkeypatch.setattr(users.settings, "auth_db", db)
    con = auth.connect(db)
    auth.add_user(con, "chef", "ein-langes-passwort-42", "admin")
    uid = con.execute("SELECT id FROM users WHERE username = 'chef'").fetchone()[0]
    con.execute("UPDATE users SET totp_secret = 'x', totp_enabled = 1, recovery_codes = '[\"a\"]' WHERE id = ?", (uid,))
    con.commit()
    auth.create_session(con, auth.authenticate(con, "chef", "ein-langes-passwort-42"), 1)
    assert users.main(["reset-2fa", "chef"]) == 0
    row = con.execute("SELECT totp_enabled, totp_secret, recovery_codes FROM users WHERE id = ?", (uid,)).fetchone()
    assert tuple(row) == (0, "", "[]")
    assert con.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (uid,)).fetchone()[0] == 0
    assert con.execute("SELECT target FROM audit_log WHERE action = 'user.2fa_reset_cli'").fetchone()[0] == "chef"
    assert "user.2fa_reset_cli" in audit.LABELS
    assert users.main(["reset-2fa", "niemand"]) == 1
