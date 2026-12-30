"""SP-59: Kiosk-/Fotobox-Modus.

Prüft: Einrichten nur angemeldet als Bearbeiter:in, dabei endet die eigene Anmeldung (Tablet sieht danach nichts außer
dem Kiosk); Suche per Personalnummer + Nachname nur in den Bereichen der einrichtenden Person, ausgetretene Personen
nicht; erzeugte Einladung ist kurzlebig und funktioniert auf der Aufnahmeseite; Fehleingaben werden begrenzt;
Widerruf / gesperrtes Konto beendet den Kiosk; Geräteliste zeigt kein Token; Seiten und Übersetzungen sind verdrahtet.
"""
from __future__ import annotations

import re
import sqlite3
import time
from pathlib import Path

from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, invites, kiosk, persons

from .test_api import anon, client, login, restrict  # noqa: F401 – Fixtures

STATIC = Path(api.__file__).parent / "static"


def _setup(c: TestClient, name: str = "Tablet Empfang") -> TestClient:
    r = c.post("/api/kiosk/setup", json={"name": name})
    assert r.status_code == 200, r.text
    return c


def _person(number: str, name: str, unit: str = "Testbereich", **extra) -> int:
    con = api._auth_con()   # legt die Tabellen an
    return persons.create(con, name, "mitarbeitende", external_id=number, unit=unit, **extra)


def test_setup_requires_editor_and_ends_session(anon):  # noqa: F811
    assert anon.post("/api/kiosk/setup", json={}).status_code == 401
    info = anon.get("/api/kiosk").json()
    assert (info["kiosk"], info["name"], info["can_setup"]) == (False, "", False)
    c = login(anon)
    assert c.get("/api/kiosk").json()["can_setup"] is True
    _setup(c)
    assert c.cookies.get(kiosk.COOKIE, "").startswith("psk_")
    # eigene Anmeldung ist beendet: Galerie/Verzeichnis vom Tablet aus nicht mehr erreichbar
    assert c.get("/api/me").status_code == 401
    assert c.get("/api/persons").status_code == 401
    info = c.get("/api/kiosk").json()
    assert info["kiosk"] is True and info["name"] == "Tablet Empfang" and info["can_setup"] is False
    # Gerätetoken öffnet keine anderen Endpunkte
    assert c.get("/api/kiosk/devices").status_code == 401


def test_lookup_creates_short_invite_in_own_units(anon):  # noqa: F811
    restrict("anna", ("Testbereich",))
    pid = _person("K100", "Lea Muster")
    _person("K200", "Tom Fremd", unit="Anderswo")
    gone = _person("K300", "Max Weg")
    con = auth.connect(api.AUTH_DB)
    with con:
        con.execute("UPDATE persons SET exit_date = '2020-01-01' WHERE id = ?", (gone,))
    c = _setup(login(anon))
    r = c.post("/api/kiosk/lookup", json={"number": "K100", "last_name": "muster"})
    assert r.status_code == 200, r.text
    token = r.json()["token"]
    con = auth.connect(api.AUTH_DB)
    inv = invites.by_token(con, token)
    assert inv is not None and inv.person_id == pid
    assert inv.expires - inv.created <= kiosk.LINK_MINUTES * 60 + 1          # kurzlebig
    owner = next(u["id"] for u in auth.list_users(con) if u["username"] == "anna")
    assert inv.created_by == owner                                            # Ergebnis landet bei der Einrichterin
    # Aufnahmeseite kennt die Einladung
    j = c.get("/api/invite", headers={"X-Invite-Token": token})
    assert j.status_code == 200 and j.json()["person"] == "Lea Muster"
    # anderer Bereich, ausgetreten, falscher Name -> gleich „nicht gefunden“
    for body in ({"number": "K200", "last_name": "Fremd"}, {"number": "K300", "last_name": "Weg"},
                 {"number": "K100", "last_name": "Falsch"}):
        r = c.post("/api/kiosk/lookup", json=body)
        assert r.status_code == 404 and r.headers["X-PS-Error"] == "kiosk_unknown", body
    r = c.post("/api/kiosk/lookup", json={"number": "K100"})
    assert r.status_code == 400 and r.headers["X-PS-Error"] == "kiosk_missing"
    # Protokoll
    acts = [r[0] for r in con.execute("SELECT action FROM audit_log")]
    assert "kiosk.setup" in acts and "kiosk.invite" in acts


def test_lookup_without_device_and_rate_limit(anon, monkeypatch):  # noqa: F811
    r = anon.post("/api/kiosk/lookup", json={"number": "1", "last_name": "x"})
    assert r.status_code == 401 and r.headers["X-PS-Error"] == "kiosk_off"
    anon.cookies.set(kiosk.COOKIE, "psk_erfunden")
    assert anon.post("/api/kiosk/lookup", json={"number": "1", "last_name": "x"}).status_code == 401
    anon.cookies.clear()
    monkeypatch.setattr(api, "KIOSK_FAIL", auth.RateLimiter(3, 600))
    c = _setup(login(anon))
    for _ in range(3):
        assert c.post("/api/kiosk/lookup", json={"number": "N0", "last_name": "x"}).status_code == 404
    r = c.post("/api/kiosk/lookup", json={"number": "N0", "last_name": "x"})
    assert r.status_code == 429 and r.headers["X-PS-Error"] == "rate"


def test_revoke_and_inactive_owner_end_kiosk(anon):  # noqa: F811
    admin = login(TestClient(api.app), "admin")
    restrict("anna", ("Testbereich",))
    _person("K400", "Eva Probe")
    tablet = _setup(login(anon))
    ok = {"number": "K400", "last_name": "Probe"}
    assert tablet.post("/api/kiosk/lookup", json=ok).status_code == 200
    devs = admin.get("/api/kiosk/devices").json()["devices"]
    assert len(devs) == 1 and devs[0]["active"] and devs[0]["uses"] == 1 and devs[0]["created_by"] == "anna"
    assert "token" not in devs[0] and "token_hash" not in devs[0]
    # Konto der Einrichterin gesperrt -> Kiosk funktioniert nicht mehr
    con = auth.connect(api.AUTH_DB)
    auth.set_active(con, "anna", False)
    assert tablet.post("/api/kiosk/lookup", json=ok).status_code == 401
    auth.set_active(con, "anna", True)
    assert tablet.post("/api/kiosk/lookup", json=ok).status_code == 200
    # Widerruf durch Admin wirkt sofort
    assert admin.post(f"/api/kiosk/devices/{devs[0]['id']}/revoke").status_code == 200
    assert tablet.post("/api/kiosk/lookup", json=ok).status_code == 401
    assert admin.get("/api/kiosk/devices").json()["devices"][0]["active"] is False
    assert admin.post("/api/kiosk/devices/999/revoke").status_code == 404


def test_editor_sees_only_own_devices_and_can_leave(anon):  # noqa: F811
    tablet = _setup(login(TestClient(api.app), "admin"), "Admin-Tablet")
    anna = login(anon)
    assert anna.get("/api/kiosk/devices").json()["devices"] == []
    did = auth.connect(api.AUTH_DB).execute("SELECT id FROM kiosk_devices").fetchone()[0]
    assert anna.post(f"/api/kiosk/devices/{did}/revoke").status_code == 404     # fremdes Gerät
    # Admin meldet sich am Tablet wieder an und beendet den Kiosk dort
    login(tablet, "admin")
    assert tablet.get("/api/kiosk").json()["can_setup"] is True
    assert tablet.post("/api/kiosk/leave").status_code == 200
    assert not tablet.cookies.get(kiosk.COOKIE)
    assert auth.connect(api.AUTH_DB).execute("SELECT revoked FROM kiosk_devices").fetchone()[0] == 1


def test_device_expires():
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, role TEXT, units TEXT, active INTEGER)")
    db.execute("INSERT INTO users VALUES (1, 'ed', 'editor', '[]', 1), (2, 'vi', 'viewer', '[]', 1)")
    kiosk.init(db)
    tok, _ = kiosk.create(db, "  A  ", 1, days=1, now=1000.0)
    assert kiosk.device(db, tok, now=1000.0 + 3600)[0]["name"] == "A"
    assert kiosk.device(db, tok, now=1000.0 + 2 * 86400) is None               # abgelaufen
    tok2, _ = kiosk.create(db, "", 2, now=time.time())
    assert kiosk.device(db, tok2) is None                                       # Betrachter:in darf keinen Kiosk
    assert kiosk.device(db, "falsch") is None and kiosk.device(db, None) is None


def test_pages_and_translations_wired(anon):  # noqa: F811
    r = anon.get("/kiosk")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store" and "/api/kiosk/lookup" in r.text
    html = (STATIC / "kiosk.html").read_text(encoding="utf-8")
    assert html.count("<script>") == 1 and not re.search(r"\son[a-z]+=", html)       # CSP: keine Inline-Handler
    assert "location.replace('/e?kiosk=1#'" in html
    inv = (STATIC / "invite.html").read_text(encoding="utf-8")
    assert '<script src="/kiosk-return.js' in inv
    js = (STATIC / "kiosk-return.js").read_text(encoding="utf-8")
    assert "get('kiosk') !== '1'" in js and ".innerHTML" not in js and "location.replace('/kiosk')" in js
    i18n = (STATIC / "i18n.js").read_text(encoding="utf-8")
    keys = set(re.findall(r"T\('(kio\.\w+)'", js + html)) | set(re.findall(r'data-i18n="(kio\.\w+)"', html))
    assert keys >= {"kio.title", "kio.intro", "kio.go", "kio.cancel", "kio.warn", "kio.done"}
    for k in keys:
        assert i18n.count(f"'{k}':") == 3, k                                        # EN, FR, IT
    assert '<section class="card" id="kiosk-card"' in (STATIC / "settings.html").read_text(encoding="utf-8")


def test_request_page_button_reenabled():
    """/neu: der Knopf wurde nach dem Absenden nie wieder freigegeben (finally stand im Kommentar)."""
    html = (STATIC / "request.html").read_text(encoding="utf-8")
    assert re.search(r"^\s*\} finally \{\s*$", html, re.M)
    assert not re.search(r"//[^\n]*finally", html)
