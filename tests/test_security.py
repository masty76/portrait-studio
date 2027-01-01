"""SP-95: Schutzschicht für den Internet-Betrieb – Kopfzeilen/CSP, Body-Grenze, Pixelbombe, Angriffserkennung
mit Sperre, Passwortregeln, Sicherheits-Check. Ohne Netzwerk, ohne echte Modelle (fake_seg über ``anon``)."""
from __future__ import annotations

import io
import re

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import auth, security
from portrait_studio.pipeline.io import InputError, load_image

from .test_api import PW, anon, client, login, restrict  # noqa: F401 – Fixtures

ATTACKER = ("203.0.113.9", 4711)   # TEST-NET-3: nie eine echte Adresse


@pytest.fixture(autouse=True)
def fresh_monitor():
    api.MONITOR._events.clear(); api.MONITOR._banned.clear(); api.MONITOR._alerted.clear()
    yield
    api.MONITOR._events.clear(); api.MONITOR._banned.clear(); api.MONITOR._alerted.clear()


def from_ip(anon_client: TestClient, addr=ATTACKER) -> TestClient:  # noqa: F811
    return TestClient(api.app, client=addr)


# --- Kopfzeilen ----------------------------------------------------------------------------------------------
def test_html_pages_have_strict_csp_matching_inline_scripts(anon):  # noqa: F811
    r = anon.get("/login.html")
    csp = r.headers["content-security-policy"]
    assert "'unsafe-inline'" not in csp.split("script-src")[1].split(";")[0]   # kein Inline-JS außer per Hash
    assert "frame-ancestors 'none'" in csp and "object-src 'none'" in csp and "base-uri 'none'" in csp
    # Jede Seite: ihr Inline-Skript ist im Header erlaubt (sonst wäre die Seite tot)
    for page in api.STATIC.glob("*.html"):
        for h in security.inline_script_hashes(page.parent):
            assert h in csp
    assert r.headers["x-content-type-options"] == "nosniff" and r.headers["x-frame-options"] == "DENY"
    assert "camera=(self)" in r.headers["permissions-policy"]
    assert "strict-transport-security" not in r.headers          # nur über https
    j = anon.get("/healthz")
    assert j.headers["x-content-type-options"] == "nosniff" and "content-security-policy" not in j.headers


def test_hsts_only_via_https():
    assert "Strict-Transport-Security" in security.security_headers("https")
    assert "Strict-Transport-Security" not in security.security_headers("http")


def test_no_inline_event_handlers_in_pages():
    """CSP ohne 'unsafe-inline' verbietet onclick="…" – darf in den Seiten nie vorkommen."""
    for page in api.STATIC.glob("*.html"):
        assert not re.search(r"<[^>]+\son[a-z]+\s*=", page.read_text()), page.name


def test_trusted_types_enforced_and_no_dom_sinks():
    """SP-109: Trusted Types ist scharf (nicht nur Report-Only). Eine Seite, die trotzdem HTML-/Skript-Text einsetzt,
    wäre in Chrome, Firefox und Safari defekt – deshalb dürfen solche Stellen in static/ nicht vorkommen."""
    csp = security.csp_header(api.STATIC)
    assert "require-trusted-types-for 'script'" in csp and "trusted-types 'none'" in csp
    sinks = re.compile(r"\.(inner|outer)HTML\s*\+?=|insertAdjacentHTML\s*\(|document\.write(ln)?\s*\(|\.srcdoc\s*="
                       r"|parseFromString|createContextualFragment|\beval\s*\(|new Function\s*\("
                       r"|set(Timeout|Interval)\s*\(\s*['\"`]"
                       r"|createElement\s*\(\s*['\"`](script|iframe|embed|object)"
                       r"|serviceWorker\.register|new (Shared)?Worker\s*\(")
    files = [*api.STATIC.glob("*.html"), *api.STATIC.glob("*.js")]
    assert len(files) > 15
    for f in files:
        m = sinks.search(f.read_text())
        assert not m, f"{f.name}: {m.group(0)}"


# --- CSRF ----------------------------------------------------------------------------------------------------
def test_cross_site_write_rejected_even_without_origin(client):  # noqa: F811
    r = client.post("/api/logout", headers={"sec-fetch-site": "cross-site"})
    assert r.status_code == 403
    assert client.get("/api/me").status_code == 200              # Sitzung unverändert


# --- Größe ---------------------------------------------------------------------------------------------------
def test_body_limit_rejects_huge_json_before_parsing(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "max_json_kb", 4)
    big = '{"username": "x", "password": "' + "a" * 10000 + '"}'
    r = anon.post("/api/login", content=big, headers={"content-type": "application/json"})
    assert r.status_code == 413 and "zu groß" in r.json()["detail"]


def test_body_limit_counts_chunked_bodies():
    import asyncio
    seen = {}

    async def app(scope, receive, send):
        while (await receive()).get("more_body"):
            pass
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    mw = security.BodyLimit(app, lambda p, ct: 10)
    chunks = [{"type": "http.request", "body": b"x" * 8, "more_body": True},
              {"type": "http.request", "body": b"x" * 8, "more_body": False}]

    async def receive():
        return chunks.pop(0)

    async def send(m):
        if m["type"] == "http.response.start":
            seen["status"] = m["status"]
    asyncio.run(mw({"type": "http", "method": "POST", "path": "/x", "headers": []}, receive, send))
    assert seen["status"] == 413


def test_pixel_bomb_rejected_before_decoding():
    buf = io.BytesIO()
    Image.new("L", (9000, 8000)).save(buf, "PNG")                 # 72 MP, Datei nur wenige hundert KB
    with pytest.raises(InputError, match="zu groß"):
        load_image(buf.getvalue(), 2048)
    small = io.BytesIO()
    Image.fromarray(np.full((600, 400, 3), 128, np.uint8)).save(small, "JPEG")
    assert load_image(small.getvalue(), 2048).shape == (600, 400, 3)


def test_only_photo_formats_accepted():
    for fmt in ("TIFF", "BMP", "GIF"):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64)).save(buf, fmt)
        with pytest.raises(InputError):
            load_image(buf.getvalue(), 2048)
    for fmt in ("PNG", "WEBP"):
        buf = io.BytesIO()
        Image.new("RGB", (64, 64)).save(buf, fmt)
        assert load_image(buf.getvalue(), 2048).shape == (64, 64, 3)


def test_jpeg_draft_keeps_requested_size():
    buf = io.BytesIO()
    Image.fromarray(np.random.default_rng(0).integers(0, 255, (3000, 4400, 3), np.uint8)).save(buf, "JPEG")
    out = load_image(buf.getvalue(), 2048)
    assert max(out.shape[:2]) == 2048 and out.shape[2] == 3


# --- Angriffserkennung ---------------------------------------------------------------------------------------
def test_monitor_alerts_then_bans_and_expires():
    alerts = []
    m = security.Monitor(alert_at=20, ban_at=40, window_s=600, ban_minutes=30, on_alert=lambda a, i: alerts.append(a))
    ip = "198.51.100.7"
    assert m.record(ip, "probe", "/.env", now=0) is None
    assert m.record(ip, "probe", "/.git/config", now=1) == "alert"
    m.record(ip, "probe", "/wp-login.php", now=2)
    assert m.record(ip, "probe", "/phpmyadmin", now=3) == "ban" and m.banned(ip, now=4)
    assert alerts == ["alert", "ban"]
    assert not m.banned(ip, now=3 + 30 * 60 + 1)                  # Sperre läuft ab
    assert m.score(ip, now=10_000) == 0                           # Fenster vergessen


def test_monitor_never_bans_proxies_or_loopback():
    m = security.Monitor(alert_at=5, ban_at=10, never_ban=lambda: {"192.0.2.15"})
    for ip in ("192.0.2.15", "127.0.0.1", "testclient"):
        for _ in range(5):
            m.record(ip, "probe", "/.env")
        assert not m.banned(ip)


def test_probe_patterns():
    for p in ("/.env", "/.git/HEAD", "/wp-login.php", "/index.php", "/static/../../etc/passwd", "/cgi-bin/x",
              "/api/%2e%2e/x", "/phpmyadmin/"):
        assert security.is_probe(p), p
    for p in ("/", "/login.html", "/api/me", "/e", "/neu", "/api/portraits/abc/image", "/p/abc123"):
        assert not security.is_probe(p), p


def test_scanner_gets_banned_via_api(anon):  # noqa: F811
    bad = from_ip(anon)
    for p in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin/", "/x.php", "/cgi-bin/a"):
        bad.get(p)
    assert bad.get("/login.html").status_code == 403              # jetzt gesperrt
    assert anon.get("/login.html").status_code == 200             # andere Adressen nicht betroffen
    assert any(b["ip"] == ATTACKER[0] for b in api.MONITOR.banned_list())


def test_password_guessing_counts_and_bans(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.LOGIN_IP, "blocked", lambda k: False)   # nur den Monitor prüfen, nicht das Rate-Limit
    monkeypatch.setattr(api.LOGIN_USER, "blocked", lambda k: False)
    bad = from_ip(anon)
    codes = [bad.post("/api/login", json={"username": "admin", "password": f"falsch-{i}xyz"}).status_code
             for i in range(25)]
    assert 401 in codes and codes[-1] == 403


def test_expired_session_polling_never_bans(anon):  # noqa: F811
    """Offener Tab mit abgelaufener Sitzung fragt /api/me ständig ab -> 401, aber keine Sperre (Büro-NAT)."""
    tab = from_ip(anon)
    for _ in range(100):
        assert tab.get("/api/me").status_code == 401
    assert not api.MONITOR.banned(ATTACKER[0])


def test_alert_written_to_audit_and_unban(client, anon):  # noqa: F811
    bad = from_ip(anon)
    for p in ("/.env", "/.git/config", "/wp-login.php", "/phpmyadmin/", "/x.php", "/cgi-bin/a"):
        bad.get(p)
    login(client, "admin")
    j = client.get("/api/admin/security").json()
    assert any(b["ip"] == ATTACKER[0] for b in j["banned"])
    assert {a["action"] for a in j["alerts"]} >= {"security.ban"}
    assert {c["key"] for c in j["checks"]} >= {"https", "proxy", "require_2fa", "admins_2fa", "secret_key"}
    assert client.post("/api/admin/security/unban", json={"ip": ATTACKER[0]}).json()["ok"] is True
    assert bad.get("/login.html").status_code == 200


def test_security_endpoint_admin_only(client):  # noqa: F811
    assert client.get("/api/admin/security").status_code == 403   # anna ist kein Admin


# --- Passwörter ----------------------------------------------------------------------------------------------
@pytest.mark.parametrize("pw", ["Passwort2026!", "password123", "1234567890", "aaaaaaaaaaaa", "qwertzuiop"])
def test_common_passwords_rejected(anon, pw):  # noqa: F811
    with pytest.raises(ValueError):
        auth.add_user(api._auth_con(), "neu", pw)


def test_password_must_not_contain_username(anon):  # noqa: F811
    with pytest.raises(ValueError, match="Benutzernamen"):
        auth.add_user(api._auth_con(), "mueller", "mueller-ist-toll-42")
    auth.add_user(api._auth_con(), "mueller2", "Blaue-Wolke-über-Bern-7")   # gutes Passwort geht


def test_existing_weak_password_still_logs_in(anon):  # noqa: F811
    """Regeln gelten nur für NEUE Passwörter – bestehende Konten werden nicht ausgesperrt."""
    con = api._auth_con()
    with con:
        con.execute("UPDATE users SET pw_hash = ? WHERE username = 'anna'", (auth.hash_password("passwort123"),))
    assert anon.post("/api/login", json={"username": "anna", "password": "passwort123"}).status_code == 200


def test_csp_follows_page_changes_without_restart(tmp_path, monkeypatch):
    """Regression 2026-12-26: Seite geändert, Dienst nicht neu gestartet -> Inline-Skript wurde blockiert
    (Galerie ohne Menü). Die CSP muss den Hash der aktuellen Datei enthalten."""
    import base64
    import hashlib
    import os

    import portrait_studio.api as api

    def h(body: str) -> str:
        return "'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'"

    page = tmp_path / "x.html"
    page.write_text("<script>a()</script>")
    monkeypatch.setattr(api, "STATIC", tmp_path)
    monkeypatch.setattr(api, "_CSP_CACHE", ((), ""))
    assert h("a()") in api._csp()
    page.write_text("<script>b(1)</script>")
    os.utime(page, ns=(page.stat().st_mtime_ns + 10**9,) * 2)  # sicher neue Änderungszeit
    csp = api._csp()
    assert h("b(1)") in csp and h("a()") not in csp


def test_permissions_policy_has_no_obsolete_features():
    from portrait_studio.security import security_headers
    assert "interest-cohort" not in security_headers("https")["Permissions-Policy"]


def test_corp_protects_api_but_not_public_assets(client):  # noqa: F811
    """SP-103: API-Antworten (auch Bilder) nur same-origin einbettbar; Seiten/statische Dateien ohne Einschränkung."""
    assert client.get("/api/me").headers.get("cross-origin-resource-policy") == "same-origin"
    assert client.get("/api/portraits").headers.get("cross-origin-resource-policy") == "same-origin"
    assert "cross-origin-resource-policy" not in client.get("/brand/favicon.svg").headers  # Logo z. B. in Mails
    assert "cross-origin-resource-policy" not in client.get("/healthz").headers
