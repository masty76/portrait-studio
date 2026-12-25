"""SP-100 AGPL §13: „Quellcode (AGPL-3.0)“ ist für alle Netzwerk-Nutzer erreichbar (auch ohne Anmeldung),
das Ziel ist in den Einstellungen änderbar (nur Admins, nur http(s)) und fällt sonst auf das Projekt-Repository zurück."""
from __future__ import annotations

from pathlib import Path

from portrait_studio import appsettings

from .test_api import anon, login  # noqa: F401 – Fixture (Client ohne Anmeldung)

STATIC = Path(__file__).resolve().parents[1] / "portrait_studio/static"


def test_source_redirects_without_login_to_default(anon):  # noqa: F811
    r = anon.get("/source", follow_redirects=False)
    assert r.status_code == 302
    assert r.headers["location"] == appsettings.SOURCE_URL_DEFAULT


def test_admin_can_change_source_url_and_bad_values_are_rejected(anon):  # noqa: F811
    c = login(anon, "admin")
    assert c.put("/api/admin/settings", json={"source_url": "javascript:alert(1)"}).status_code == 400
    assert c.put("/api/admin/settings", json={"source_url": "https://x.example/a b"}).status_code == 400
    url = "https://git.example.org/team/portrait-studio-fork"
    assert c.put("/api/admin/settings", json={"source_url": url}).status_code == 200
    assert anon.get("/source", follow_redirects=False).headers["location"] == url
    # leer = zurück auf Vorgabe
    assert c.put("/api/admin/settings", json={"source_url": ""}).status_code == 200
    assert anon.get("/source", follow_redirects=False).headers["location"] == appsettings.SOURCE_URL_DEFAULT


def test_non_admin_cannot_change_source_url(anon):  # noqa: F811
    c = login(anon, "anna")
    assert c.put("/api/admin/settings", json={"source_url": "https://evil.example"}).status_code == 403


def test_link_visible_on_public_pages_and_in_app_menu():
    for f in ("login.html", "invite.html", "request.html"):
        assert 'href="/source"' in (STATIC / f).read_text(), f
    assert "href: '/source'" in (STATIC / "app.js").read_text()
    assert 'data-key="source_url"' in (STATIC / "settings.html").read_text()
