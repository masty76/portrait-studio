"""SP-27: Einwilligungsnachweis (Text + Version beim Portrait, CSV) und Datenauskunft je Person (ZIP)."""
from __future__ import annotations

import io
import json
import zipfile

from fastapi.testclient import TestClient

import portrait_studio.api as api

from .conftest import dir_person
from .test_api import anon, client, login  # noqa: F401 – Fixtures
from .test_invites import guest, inv_env, make_invite, no_blocking, upload  # noqa: F401


def _submit(c, astronaut_bytes, person_id=None):
    if person_id:  # Einladung aus dem Verzeichnis (Portrait wird mit der Person verknüpft)
        r = c.post("/api/persons/invite", json={"ids": [person_id], "channel": "link"})
        link = r.json()["results"][0]["link"]
    else:
        dir_person("Erika Muster")
        r = c.post("/api/invites", json={"person": "Erika Muster", "group": "mitarbeitende", "background": "white"})
        link = r.json()["link"]
    assert r.status_code == 200, r.text
    g = guest(link.split("#", 1)[1])
    assert g.get("/api/invite").json()["consent_text"] == api.CONSENT_TEXT
    assert upload(g, astronaut_bytes).json()["ok"]
    assert g.post("/api/invite/confirm", json={"consent": True, "consent_by": "representative",
                                               "representative": "Max Muster"}).status_code == 200
    return [p for p in c.get("/api/portraits").json()["portraits"] if p["source"] == "invite"][0]


def test_consent_stored_with_text_and_version(inv_env, astronaut_bytes, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    p = _submit(c, astronaut_bytes)
    j = c.get(f"/api/portraits/{p['id']}/consent").json()
    assert j["consent"]["version"] == api.CONSENT_VERSION and j["consent"]["text"] == api.CONSENT_TEXT
    assert "Vertretung (Max Muster)" in j["label"]
    studio = c.post("/api/process", files={"file": ("a.png", astronaut_bytes)}).json()["id"]
    assert "nicht digital erfasst" in c.get(f"/api/portraits/{studio}/consent").json()["label"]


def test_consents_csv_admin_only(inv_env, astronaut_bytes, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    p = _submit(c, astronaut_bytes)
    r = c.get("/api/admin/consents.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    text = r.content.decode("utf-8-sig")
    assert text.splitlines()[0].startswith("portrait_id;person")
    assert p["id"] in text and api.CONSENT_VERSION in text
    assert login(TestClient(api.app)).get("/api/admin/consents.csv").status_code == 403


def test_person_export_zip(inv_env, astronaut_bytes, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    pid = c.post("/api/persons", json={"name": "Erika Muster", "external_id": "77", "group": "mitarbeitende"}).json()["id"]
    port = _submit(c, astronaut_bytes, person_id=pid)
    c.post(f"/api/portraits/{port['id']}/approve")
    r = c.get(f"/api/admin/persons/{pid}/export")
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    z = zipfile.ZipFile(io.BytesIO(r.content))
    names = set(z.namelist())
    assert {"person.json", "portraits.json", "einladungen.json", "LIESMICH.txt", f"portraits/{port['id']}.jpg"} <= names
    assert json.loads(z.read("person.json"))["external_id"] == "77"
    pj = json.loads(z.read("portraits.json"))
    assert pj[0]["id"] == port["id"] and "Vertretung" in pj[0]["einwilligung"]
    assert "token" not in z.read("einladungen.json").decode()
    assert c.get("/api/admin/persons/99999/export").status_code == 404
    assert login(TestClient(api.app)).get(f"/api/admin/persons/{pid}/export").status_code == 403
    audit = c.get("/api/admin/audit").json()
    assert any(e["action"] == "person.dsar" for e in audit.get("entries", audit if isinstance(audit, list) else []))


def test_consent_names_concrete_uses_per_group(inv_env, astronaut_bytes, no_blocking, tmp_path):  # noqa: F811
    """SP-86: Verwendungszwecke der Anbindungen erscheinen in der Einwilligung – nur aktive Ziele der eigenen Gruppe,
    ohne Webhooks, ohne Doppel; genau dieser Text wird beim Portrait gespeichert."""
    c = login(inv_env, "admin")
    preset = c.get("/api/output-presets").json()["presets"][0]["id"]

    def target(name, purpose, groups, **extra):
        body = {"name": name, "type": "local", "config": {"path": str(tmp_path / name)}, "preset_id": preset,
                "groups": groups, "purpose": purpose, "auto": False, **extra}
        r = c.post("/api/admin/targets", json=body)
        assert r.status_code == 200, r.text
        return r.json()

    target("intranet", "  Intranet   (Teamseite) ", ["mitarbeitende"])
    target("intranet2", "intranet (teamseite)", [])                       # Doppel -> nur einmal
    target("doku", "Dokumentationssystem", ["bewohnende"])                # andere Gruppe
    target("alt", "Altes System", [], active=False)                       # inaktiv
    c.post("/api/admin/targets", json={"name": "hook", "type": "webhook", "config": {"url": "https://x.invalid"},
                                       "purpose": "Benachrichtigung"})
    assert next(t for t in c.get("/api/admin/targets").json()["targets"] if t["name"] == "intranet")["purpose"] \
        == "Intranet (Teamseite)"

    dir_person("Erika Muster")
    link = c.post("/api/invites", json={"person": "Erika Muster", "group": "mitarbeitende",
                                        "background": "white"}).json()["link"]
    g = guest(link.split("#", 1)[1])
    text = g.get("/api/invite").json()["consent_text"]
    assert text.endswith("verwendet wird, und zwar für: Intranet (Teamseite).")
    assert upload(g, astronaut_bytes).json()["ok"]
    assert g.post("/api/invite/confirm", json={"consent": True, "consent_by": "self"}).status_code == 200
    p = [p for p in c.get("/api/portraits").json()["portraits"] if p["source"] == "invite"][0]
    stored = c.get(f"/api/portraits/{p['id']}/consent").json()["consent"]
    assert stored["text"] == text and stored["version"] == api.CONSENT_VERSION_USES
