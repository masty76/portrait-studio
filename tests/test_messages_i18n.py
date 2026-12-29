"""SP-58b (b4): Sprache je Person im Verzeichnis -> Nachrichten (E-Mail/WhatsApp/Erinnerung) und Einladungsseite.

Prüft: Übersetzungen der Standardvorlagen haben dieselben Platzhalter wie Deutsch; Auswahlregel
``appsettings.message`` (eigene Vorlage > Standard-Übersetzung nur bei unverändertem Deutsch > angepasstes Deutsch);
Sprache im Verzeichnis (anlegen/ändern/ungültig/Import „Sprache“); Versand per E-Mail, WhatsApp und Erinnerung in der
Sprache der Person; /api/invite liefert die Sprache; Speichern einer Sprachvorlage ohne {link} wird abgelehnt.
"""
from __future__ import annotations

import re
from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import appsettings, auth, msg_texts, persons

from .conftest import nr
from .test_api import anon, client, login  # noqa: F401 – Fixtures
from .test_persons import admin, do_import  # noqa: F401
from .test_reminders import DAY, open_invite, run, smtp  # noqa: F401


def _ph(text: str) -> set[str]:
    return set(re.findall(r"\{(\w+)\}", text))


def test_translations_complete_with_same_placeholders():
    for lang in msg_texts.LANGS:
        assert set(msg_texts.TEXTS[lang]) == set(msg_texts.KEYS), lang
        for key in msg_texts.KEYS:
            de, tr = appsettings.DEFAULTS[key], msg_texts.TEXTS[lang][key]
            assert _ph(de) == _ph(tr), (lang, key)
            assert appsettings.DEFAULTS[f"{key}_{lang}"] == tr
    for key in msg_texts.NEED_LINK:
        assert "{link}" in appsettings.DEFAULTS[key]


def test_message_selection_rule(anon):  # noqa: F811
    con = api._auth_con()   # legt die Einstellungstabelle an
    assert appsettings.message(con, "mail_body", "fr") == msg_texts.TEXTS["fr"]["mail_body"]
    assert appsettings.message(con, "mail_body", "") == appsettings.DEFAULTS["mail_body"]
    assert appsettings.message(con, "mail_body", "de") == appsettings.DEFAULTS["mail_body"]
    assert appsettings.message(con, "mail_body", "xx") == appsettings.DEFAULTS["mail_body"]
    # Deutsch angepasst, Französisch nicht -> angepasstes Deutsch (keine Angaben verlieren)
    appsettings.put(con, "mail_body", "Hallo {name}, Termin am Montag: {link}")
    assert appsettings.message(con, "mail_body", "fr") == "Hallo {name}, Termin am Montag: {link}"
    # eigene französische Vorlage hat Vorrang
    appsettings.put(con, "mail_body_fr", "Bonjour {name}, rendez-vous lundi : {link}")
    assert appsettings.message(con, "mail_body", "fr") == "Bonjour {name}, rendez-vous lundi : {link}"
    assert appsettings.message(con, "mail_body", "it") == "Hallo {name}, Termin am Montag: {link}"


def test_clean_lang():
    assert [persons.clean_lang(x) for x in ("Français", "Französisch", "fr-CH", "IT", "English", "", None, "de_CH")] \
        == ["fr", "fr", "fr", "it", "en", "", "", "de"]
    with pytest.raises(ValueError):
        persons.clean_lang("Klingonisch")


def test_person_lang_crud_and_import(admin):  # noqa: F811
    r = admin.post("/api/persons", json={"external_id": nr(), "first_name": "Claire", "last_name": "Dupont",
                                         "lang": "fr"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    p = next(x for x in admin.get("/api/persons").json()["persons"] if x["id"] == pid)
    assert p["lang"] == "fr"
    assert admin.patch(f"/api/persons/{pid}", json={"lang": "it"}).status_code == 200
    assert persons.get(auth.connect(api.AUTH_DB), pid)["lang"] == "it"
    assert admin.patch(f"/api/persons/{pid}", json={"lang": "xx"}).status_code == 400
    csv = ("Personalnummer;Vorname;Nachname;Sprache\n"
           "2001;Marie;Rochat;Français\n2002;Luca;Bernasconi;italiano\n2003;Anna;Keller;\n").encode()
    prev, res = do_import(admin, csv)
    assert prev["mapping"]["lang"] == 3 and res["created"] == 3 and not res["errors"]
    by = {x["last_name"]: x["lang"] for x in admin.get("/api/persons").json()["persons"]}
    assert (by["Rochat"], by["Bernasconi"], by["Keller"]) == ("fr", "it", "")
    _, res = do_import(admin, b"Personalnummer;Nachname;Sprache\n2001;Rochat;Suaheli\n")
    assert res["errors"] and "Sprache" in res["errors"][0]["error"]


def test_mail_whatsapp_and_invite_page_in_person_language(admin, smtp):  # noqa: F811
    sent, _ = smtp
    admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org",
                                           "external_url": "https://portrait.example.org"})
    fr = admin.post("/api/persons", json={"external_id": nr(), "first_name": "Claire", "last_name": "Dupont",
                                          "email": "claire@example.org", "phone": "0791234567", "lang": "fr"}).json()["id"]
    de = admin.post("/api/persons", json={"external_id": nr(), "first_name": "Erika", "last_name": "Muster",
                                          "email": "erika@example.org"}).json()["id"]
    r = admin.post("/api/persons/invite", json={"ids": [fr, de], "channel": "mail"}).json()
    assert r["ok"] == 2
    mails = {to: (subj, body) for to, subj, body in sent}
    subj, body = next(v for k, v in mails.items() if "claire@" in k)
    assert subj == "Votre photo de portrait" and body.startswith("Bonjour Claire Dupont")
    assert "https://portrait.example.org/e#" in body
    subj, body = next(v for k, v in mails.items() if "erika@" in k)
    assert subj == "Dein Portrait-Foto" and body.startswith("Hallo Erika Muster")
    wa = admin.post("/api/persons/invite", json={"ids": [fr], "channel": "whatsapp"}).json()["results"][0]
    assert unquote(wa["whatsapp_url"]).split("text=", 1)[1].startswith("Bonjour Claire Dupont")
    token = wa["link"].split("#", 1)[1]
    assert TestClient(api.app, headers={"X-Invite-Token": token}).get("/api/invite").json()["lang"] == "fr"


def test_reminder_in_person_language(admin, smtp):  # noqa: F811
    sent, _ = smtp
    admin.put("/api/admin/settings", json={"smtp_host": "mail.example.org", "smtp_from": "noreply@example.org",
                                           "external_url": "https://portrait.example.org"})
    pid = admin.post("/api/persons", json={"external_id": nr(), "first_name": "Luca", "last_name": "Bernasconi",
                                           "email": "luca@example.org", "lang": "it"}).json()["id"]
    admin.post("/api/persons/invite", json={"ids": [pid], "channel": "mail"})
    assert run(open_invite(auth.connect(api.AUTH_DB), pid).created + 3 * DAY + 1)["sent"] == 1
    _, subject, body = sent[-1]
    assert subject == "Promemoria: la Sua foto ritratto" and body.startswith("Buongiorno Luca Bernasconi")


def test_language_template_requires_link(admin):  # noqa: F811
    r = admin.put("/api/admin/settings", json={"mail_body_fr": "Bonjour {name}"})
    assert r.status_code == 400 and "{link}" in r.json()["detail"]
    assert admin.put("/api/admin/settings", json={"reminder_body_en": "Hi {name}: {link}"}).status_code == 200
    assert admin.get("/api/admin/settings").json()["reminder_body_en"] == "Hi {name}: {link}"


def test_settings_page_has_fields_for_all_languages():
    html = (api.STATIC / "settings.html").read_text()
    for lang in msg_texts.LANGS:
        for key in msg_texts.KEYS:
            assert f'data-key="{key}_{lang}"' in html, (lang, key)
    assert 'id="p-lang"' in (api.STATIC / "persons.html").read_text()
