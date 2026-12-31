"""SP-107: Leerlaufgrenze für Sitzungen + Anzahl Sitzungen im Profil.

Geprüft: Sitzung endet nach IDLE_SECONDS ohne Anfrage (und wird gelöscht), Benutzung hält sie am Leben (last_seen
höchstens einmal je TOUCH_EVERY geschrieben), 0 = keine Leerlaufgrenze, /api/me zählt Sitzungen je Konto,
„überall abmelden“ beendet alle, bestehende DBs bekommen die Spalte last_seen nachgerüstet.
"""
from __future__ import annotations

import sqlite3
import time

from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth

from .test_api import anon, login  # noqa: F401 – Fixtures


def _age_sessions(seconds: float, username: str = "anna") -> None:
    con = auth.connect(api.AUTH_DB)
    with con:
        con.execute("UPDATE sessions SET last_seen = ?, created = ? WHERE user_id = (SELECT id FROM users WHERE "
                    "username = ?)", (time.time() - seconds, time.time() - seconds, username))


def test_counts_sessions_per_account(anon):  # noqa: F811
    a = login(TestClient(api.app))
    me = a.get("/api/me").json()
    assert me["sessions"] == 1 and me["session_idle_hours"] == api.settings.session_idle_hours
    b = login(TestClient(api.app))
    assert a.get("/api/me").json()["sessions"] == 2
    login(TestClient(api.app), "admin")                      # anderes Konto zählt nicht mit
    assert b.get("/api/me").json()["sessions"] == 2
    assert b.post("/api/me/logout-all").status_code == 200
    assert a.get("/api/me").status_code == 401 and b.get("/api/me").status_code == 401


def test_idle_session_expires_and_is_removed(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(auth, "IDLE_SECONDS", 3600.0)
    c = login(TestClient(api.app))
    assert c.get("/api/me").status_code == 200
    _age_sessions(3601)
    assert c.get("/api/me").status_code == 401
    con = auth.connect(api.AUTH_DB)
    assert con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0   # sofort entfernt
    assert c.get("/", follow_redirects=False).status_code == 303           # Seiten leiten zur Anmeldung


def test_activity_keeps_session_alive(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(auth, "IDLE_SECONDS", 3600.0)
    c = login(TestClient(api.app))
    _age_sessions(3000)                                       # 50 min ohne Anfrage: noch gültig
    assert c.get("/api/me").status_code == 200                # ... und frischt last_seen auf
    con = auth.connect(api.AUTH_DB)
    seen = con.execute("SELECT last_seen FROM sessions").fetchone()[0]
    assert time.time() - seen < 5
    c.get("/api/me")                                          # innerhalb TOUCH_EVERY: kein erneutes Schreiben
    assert con.execute("SELECT last_seen FROM sessions").fetchone()[0] == seen
    # Höchstdauer gilt weiterhin unabhängig von der Benutzung
    with con:
        con.execute("UPDATE sessions SET expires = ?", (time.time() - 1,))
    assert c.get("/api/me").status_code == 401


def test_zero_disables_idle_limit(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(auth, "IDLE_SECONDS", 0.0)
    c = login(TestClient(api.app))
    _age_sessions(10 * 3600)
    assert c.get("/api/me").status_code == 200


def test_old_db_gets_last_seen_column(tmp_path):
    db = tmp_path / "alt.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE sessions (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created REAL NOT NULL, "
                "expires REAL NOT NULL)")
    con.execute("INSERT INTO sessions VALUES ('x', 1, 1.0, 2.0)")
    con.commit()
    con.close()
    con = auth.connect(db)
    cols = {r[1] for r in con.execute("PRAGMA table_info(sessions)")}
    assert "last_seen" in cols and con.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1


def test_profile_page_shows_sessions():
    from portrait_studio.config import PROJECT_DIR
    html = (PROJECT_DIR / "portrait_studio/static/profile.html").read_text()
    assert 'id="sess-count"' in html and "me.sessions" in html and "session_idle_hours" in html
