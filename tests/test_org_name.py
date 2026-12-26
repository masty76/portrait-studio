"""SP-58a Branding: Organisationsname aus den Einstellungen erscheint auf Einladungs-/Anfrageseite und als
{organisation} in Nachrichten; Eingabe wird begrenzt (eine Zeile, ≤ 80 Zeichen, kein < >); unbekannte Platzhalter
bleiben unverändert stehen."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import appsettings, reminders

from .conftest import nr
from .test_api import anon, login  # noqa: F401 – Fixtures

STATIC = Path(__file__).resolve().parents[1] / "portrait_studio/static"


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def _token(admin):
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Ina Beispiel", "phone": "0791234567",
                                           "group": "mitarbeitende"}).json()["id"]
    r = admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"}).json()
    return r["results"][0]["link"].split("#", 1)[1]


def test_org_name_validation(admin):
    for bad in ("x" * 81, "Zeile1\nZeile2", "<script>"):
        assert admin.put("/api/admin/settings", json={"org_name": bad}).status_code == 400, bad
    assert admin.put("/api/admin/settings", json={"org_name": "Pflegezentrum Beispiel"}).status_code == 200


def test_invite_and_self_service_show_org(admin):
    tok = _token(admin)
    g = TestClient(api.app, headers={"X-Invite-Token": tok})
    assert g.get("/api/invite").json()["org"] == ""          # Standard: kein Name
    admin.put("/api/admin/settings", json={"org_name": "Pflegezentrum Beispiel"})
    assert g.get("/api/invite").json()["org"] == "Pflegezentrum Beispiel"
    assert TestClient(api.app).get("/api/self-service").json()["org"] == "Pflegezentrum Beispiel"


def test_placeholder_filled_in_messages(admin):
    admin.put("/api/admin/settings", json={"org_name": "Team Beispiel"})
    assert api._fill("{name} – {organisation} {unbekannt}", {"name": "Ina"}) == "Ina – Team Beispiel {unbekannt}"
    assert reminders._fill("{organisation}/{name}", {"name": "Ina", "organisation": "X"}) == "X/Ina"
    assert appsettings.fill("{a}{b}", {"a": "1"}, ("a",)) == "1{b}"


def test_pages_render_org_safely():
    for f in ("invite.html", "request.html"):
        s = (STATIC / f).read_text()
        assert 'id="org"' in s and "$('#org').textContent" in s, f   # nie innerHTML (Text aus Einstellungen)
    assert 'data-key="org_name"' in (STATIC / "settings.html").read_text()
