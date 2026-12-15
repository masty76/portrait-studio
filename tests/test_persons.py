"""SP-32: Personenverzeichnis – CRUD, Import (CSV/XLSX), Verknüpfung mit Portraits, Austritt, Versand der Links."""
from __future__ import annotations

import io
import json
from urllib.parse import unquote

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import invites, persons

from .conftest import nr
from .test_api import anon, client, login  # noqa: F401 – Fixtures

CSV = ("Personalnummer;Vorname;Nachname;E-Mail;Natel;Abteilung\n"
       "1001;Erika;Muster;erika@example.org;079 123 45 67;Pflege\n"
       "1002;Hans;Beispiel;;+41 78 765 43 21;Küche\n"
       "1003;Kaputt;Mail;keine-mail;;\n").encode()


@pytest.fixture
def admin(anon, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api.settings, "secret_key", Fernet.generate_key().decode())
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "invites")
    return login(TestClient(api.app), "admin")


def do_import(c, data=CSV, name="liste.csv", group="mitarbeitende", **extra):
    prev = c.post("/api/persons/import/preview", files={"file": (name, data)})
    assert prev.status_code == 200, prev.text
    m = prev.json()["mapping"]
    r = c.post("/api/persons/import", files={"file": (name, data)},
               data={"mapping": json.dumps(m), "group": group, **extra})
    assert r.status_code == 200, r.text
    return prev.json(), r.json()


def test_preview_guesses_columns(admin):
    prev, _ = do_import(admin, dry_run="true")
    m = prev["mapping"]
    assert (m["external_id"], m["first_name"], m["last_name"], m["email"], m["phone"], m["unit"]) == (0, 1, 2, 3, 4, 5)
    assert prev["total"] == 3 and admin.get("/api/persons").json()["persons"] == []  # dry_run schreibt nichts


def test_import_create_update_errors(admin):
    _, r = do_import(admin)
    assert r["created"] == 2 and len(r["errors"]) == 1 and r["errors"][0]["row"] == 4
    ps = {p["name"]: p for p in admin.get("/api/persons").json()["persons"]}
    assert ps["Erika Muster"]["unit"] == "Pflege" and ps["Erika Muster"]["phone"] == "0791234567"
    # zweiter Import: geänderte Mail per Personalnummer erkannt, leere Zelle überschreibt nichts
    csv2 = b"Personalnummer;Vorname;Nachname;E-Mail;Natel\n1001;Erika;Muster;neu@example.org;\n"
    _, r = do_import(admin, csv2)
    assert (r["created"], r["updated"]) == (0, 1)
    e = next(p for p in admin.get("/api/persons").json()["persons"] if p["external_id"] == "1001")
    assert e["email"] == "neu@example.org" and e["phone"] == "0791234567"
    _, r = do_import(admin, csv2)
    assert r["unchanged"] == 1


def test_import_xlsx_and_group_column(admin):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.append(["Nr", "Name", "Gruppe", "Wohnbereich"])
    ws.append(["B1", "Anna Alt", "Bewohnerin", "Haus A"])
    ws.append(["M1", "Max Neu", "Mitarbeiter", ""])
    buf = io.BytesIO()
    wb.save(buf)
    _, r = do_import(admin, buf.getvalue(), "liste.xlsx")
    assert r["created"] == 2
    groups = {p["name"]: p["group"] for p in admin.get("/api/persons").json()["persons"]}
    assert groups == {"Anna Alt": "bewohnende", "Max Neu": "mitarbeitende"}


def test_import_bad_file(admin):
    r = admin.post("/api/persons/import/preview", files={"file": ("x.xlsx", b"kein excel")})
    assert r.status_code == 422
    r = admin.post("/api/persons/import", files={"file": ("l.csv", CSV)}, data={"mapping": "{}", "group": "x"})
    assert r.status_code == 400


def test_crud_rights(admin, client):  # noqa: F811
    assert client.post("/api/persons", json={"external_id": nr(), "name": "X"}).status_code == 403
    r = admin.post("/api/persons", json={"external_id": nr(), "name": "Eva  Test", "group": "bewohnende",
                                         "phone": "079 000 00 00"})
    assert r.status_code == 200 and r.json()["name"] == "Eva Test"
    pid = r.json()["id"]
    assert client.get("/api/persons").json()["persons"] == []  # SP-56: Konto ohne Bereich sieht keine Personen
    assert [p["name"] for p in admin.get("/api/persons").json()["persons"]] == ["Eva Test"]
    assert admin.patch(f"/api/persons/{pid}", json={"email": "falsch"}).status_code == 400
    assert admin.patch(f"/api/persons/{pid}", json={"email": "eva@example.org"}).json()["email"] == "eva@example.org"
    assert client.delete(f"/api/persons/{pid}").status_code == 403
    assert admin.post("/api/persons", json={"name": "A", "external_id": "7"}).status_code == 200
    assert admin.post("/api/persons", json={"name": "B", "external_id": "7"}).status_code == 409


def test_studio_upload_with_person_and_exit(admin, astronaut_bytes):
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Erika Muster", "group": "bewohnende"}).json()["id"]
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": pid})
    assert r.status_code == 200 and r.json()["group"] == "bewohnende"
    # gleichnamiges Portrait ohne Verknüpfung wird beim Anlegen/Import zugeordnet
    admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Hans Ohne"})
    admin.post("/api/persons", json={"external_id": nr(), "name": "Hans Ohne"})
    ps = {p["name"]: p for p in admin.get("/api/persons").json()["persons"]}
    assert ps["Erika Muster"]["portraits"] == 1 and ps["Hans Ohne"]["portraits"] == 1 and ps["Erika Muster"]["thumb"]
    # Umbenennen zieht die Galerie mit
    admin.patch(f"/api/persons/{pid}", json={"name": "Erika Neu"})
    assert "Erika Neu" in [p["person"] for p in admin.get("/api/portraits").json()["portraits"]]
    # Austritt
    r = admin.delete(f"/api/persons/{pid}")
    assert r.json()["deleted_portraits"] == 1
    assert [p["person"] for p in admin.get("/api/portraits").json()["portraits"]] == ["Hans Ohne"]


def test_send_link_and_whatsapp(admin, client):  # noqa: F811
    do_import(admin)
    ps = {p["name"]: p["id"] for p in admin.get("/api/persons").json()["persons"]}
    client = admin  # SP-56: Konto ohne Bereich darf fremde Personen nicht anschreiben -> Admin sendet
    r = client.post("/api/persons/invite", json={"ids": [ps["Erika Muster"]], "channel": "link"}).json()
    first = r["results"][0]["link"]
    assert r["ok"] == 1 and "/e#" in first
    # erneut senden -> alter Link zurückgezogen, neuer gültig
    r = client.post("/api/persons/invite", json={"ids": [ps["Erika Muster"], ps["Hans Beispiel"]],
                                                 "channel": "whatsapp"}).json()
    assert r["ok"] == 2
    urls = {x["name"]: x["whatsapp_url"] for x in r["results"]}
    assert urls["Erika Muster"].startswith("https://wa.me/41791234567?text=")
    assert urls["Hans Beispiel"].startswith("https://wa.me/41787654321?text=")
    assert "Hallo Erika Muster" in unquote(urls["Erika Muster"]) and "/e#" in unquote(urls["Erika Muster"])
    g_old = TestClient(api.app, headers={"X-Invite-Token": first.split("#")[1]})
    assert g_old.get("/api/invite").status_code == 410
    new = r["results"][0]["link"].split("#")[1]
    assert TestClient(api.app, headers={"X-Invite-Token": new}).get("/api/invite").json()["person"] == "Erika Muster"
    p = next(x for x in admin.get("/api/persons").json()["persons"] if x["name"] == "Erika Muster")
    assert p["open_invites"] == 1 and p["last_invite_channel"] == "whatsapp"
    assert client.post("/api/persons/invite", json={"ids": [], "channel": "link"}).status_code == 400
    assert client.post("/api/persons/invite", json={"ids": [1], "channel": "sms"}).status_code == 400


def test_send_mail(admin, monkeypatch):
    import smtplib
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k): pass
        def starttls(self, context=None): pass
        def login(self, u, p): pass
        def send_message(self, msg): sent.append((msg["To"], msg["Subject"], msg.get_content()))
        def quit(self): pass
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    do_import(admin)
    ids = [p["id"] for p in admin.get("/api/persons").json()["persons"]]
    assert admin.post("/api/persons/invite", json={"ids": ids, "channel": "mail"}).status_code == 400  # nicht eingerichtet
    admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org",
                                           "mail_subject": "Foto für {name}",
                                           "external_url": "https://portrait.example.org"})
    r = admin.post("/api/persons/invite", json={"ids": ids, "channel": "mail"}).json()
    assert (r["ok"], r["errors"]) == (1, 1)  # Hans hat keine Mail
    assert "keine E-Mail" in next(x for x in r["results"] if x["status"] == "error")["error"]
    to, subject, body = sent[0]
    assert "erika@example.org" in to and subject == "Foto für Erika Muster"
    assert "https://portrait.example.org/e#" in body and "Hallo Erika Muster" in body


def test_invite_from_person_links_portrait(admin, astronaut_bytes, monkeypatch):
    monkeypatch.setattr(invites, "BLOCKING", set())
    pid = admin.post("/api/persons", json={"external_id": nr(), "name": "Eva Einladung"}).json()["id"]
    link = admin.post("/api/persons/invite", json={"ids": [pid], "channel": "link"}).json()["results"][0]["link"]
    g = TestClient(api.app, headers={"X-Invite-Token": link.split("#")[1]})
    g.post("/api/invite/photo", files={"file": ("a.png", astronaut_bytes, "image/png")})
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 200
    p = next(x for x in admin.get("/api/persons").json()["persons"] if x["id"] == pid)
    assert p["portraits"] == 1 and p["open_invites"] == 0


@pytest.mark.parametrize("raw,expected", [("079 123 45 67", "41791234567"), ("+49 151 1234567", "491511234567"),
                                          ("0041 79 123 45 67", "41791234567")])
def test_whatsapp_number(raw, expected):
    assert persons.whatsapp_number(persons.clean_phone(raw)) == expected
