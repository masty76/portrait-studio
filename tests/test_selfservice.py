"""SP-28: Self-Service – Personen fordern selbst einen Aufnahme-Link an (öffentliche Seite /neu).

Prüft: aus per Standard; gleiche Antwort für bekannte/unbekannte Angaben (kein Verraten); manuell -> Anfrageliste,
Link senden schließt die Anfrage; automatisch -> Mail nur an die hinterlegte Adresse, höchstens einmal pro Tag;
Ausgetretene werden nicht gefunden; IP-Limit; Sichtbarkeit der Anfragen nach Bereich.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, mailer, selfservice

from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def env(anon, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "SELF_IP", auth.RateLimiter(1000, 3600))
    sent = []
    monkeypatch.setattr(mailer, "configured", lambda con: True)
    def fake_send(con, key, msgs):
        sent.extend(msgs)
        return {m[1]: "ok" for m in msgs}
    monkeypatch.setattr(mailer, "send", fake_send)
    adm = login(TestClient(api.app), "admin")
    pid = adm.post("/api/persons", json={"name": "Erika Muster", "external_id": "4711", "group": "mitarbeitende",
                                         "unit": "Haus A", "email": "erika@example.org"}).json()["id"]
    return adm, pid, sent


def ask(**body):
    return TestClient(api.app).post("/api/self-service/request", json=body)


def test_off_by_default(env):
    assert TestClient(api.app).get("/api/self-service").json() == {"enabled": False}
    assert ask(number="4711", last_name="Muster").status_code == 404
    assert TestClient(api.app).get("/neu").status_code == 200


def test_manual_queue_same_answer_and_close_on_send(env):
    adm, pid, sent = env
    assert adm.put("/api/admin/settings", json={"self_service": "manual"}).status_code == 200
    ok = ask(number="4711", last_name="muster")
    unknown = ask(number="9999", last_name="Niemand")
    assert ok.status_code == unknown.status_code == 200 and ok.json() == unknown.json()   # nichts verraten
    ask(email="ERIKA@example.org")                                  # zweite Anfrage -> keine Doppelung
    reqs = adm.get("/api/requests").json()["requests"]
    assert [r["person_id"] for r in reqs] == [pid] and not sent
    r = adm.post("/api/persons/invite", json={"ids": [pid], "channel": "link"})
    assert r.status_code == 200
    assert adm.get("/api/requests").json()["requests"] == []


def test_dismiss_and_visibility_by_unit(env):
    adm, pid, _ = env
    adm.put("/api/admin/settings", json={"self_service": "manual"})
    ask(number="4711", last_name="Muster")
    rid = adm.get("/api/requests").json()["requests"][0]["id"]
    assert TestClient(api.app).get("/api/requests").status_code == 401
    assert adm.post(f"/api/requests/{rid}/dismiss").status_code == 200
    assert adm.get("/api/requests").json()["requests"] == []
    assert adm.post(f"/api/requests/{rid}/dismiss").status_code == 404


def test_auto_mails_only_stored_address_once_per_day(env):
    adm, pid, sent = env
    adm.put("/api/admin/settings", json={"self_service": "auto"})
    assert ask(email="erika@example.org").status_code == 200
    assert len(sent) == 1 and sent[0][1] == "erika@example.org" and "/e#" in sent[0][3]
    ask(number="4711", last_name="Muster")
    assert len(sent) == 1                                           # Abkühlzeit: kein zweiter Versand
    assert adm.get("/api/requests").json()["requests"] == []        # automatisch erledigt


def test_exited_person_not_found(env):
    adm, pid, sent = env
    con = api._auth_con()
    with con:
        con.execute("UPDATE persons SET exit_date = 1 WHERE id = ?", (pid,))
    adm.put("/api/admin/settings", json={"self_service": "auto"})
    assert ask(email="erika@example.org").status_code == 200 and not sent
    assert selfservice.find_person(con, email="erika@example.org") is None


def test_validation_and_rate_limit(env, monkeypatch):
    adm, _, _ = env
    adm.put("/api/admin/settings", json={"self_service": "manual"})
    assert adm.put("/api/admin/settings", json={"self_service": "immer"}).status_code == 400
    assert ask(number="4711").status_code == 400                    # Nachname fehlt
    monkeypatch.setattr(api, "SELF_IP", auth.RateLimiter(2, 3600))
    codes = [ask(email="x@example.org").status_code for _ in range(4)]
    assert codes[:2] == [200, 200] and codes[-1] == 429
