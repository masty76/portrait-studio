"""SP-30: Einladungslinks – Aufnahme ohne Login, Abgabe nur bei bestandener Prüfung, danach Link ungültig.

Nutzt die Fixtures aus test_api.py (eigene DB/Jobs-Ordner, Freistellungs-Attrappe).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, invites

from .conftest import dir_person
from .test_api import PW, anon, client, login, restrict  # noqa: F401 – Fixtures


@pytest.fixture
def inv_env(anon, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "invites")
    monkeypatch.setattr(api, "INVITE_TRIES", auth.RateLimiter(100, 3600))
    monkeypatch.setattr(api, "INVITE_IP", auth.RateLimiter(1000, 3600))
    restrict("anna", ("Testbereich",))  # SP-56: ohne Bereich dürfte anna niemanden einladen
    return anon


def make_invite(c: TestClient, person="Erika Muster", group="mitarbeitende") -> tuple[str, dict]:
    dir_person(person, group, unit="Testbereich")
    r = c.post("/api/invites", json={"person": person, "group": group, "background": "white"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert "/e#" in j["link"]
    return j["link"].split("#", 1)[1], j


def guest(token: str) -> TestClient:
    """Frischer Client OHNE Session-Cookie, nur mit Link-Token."""
    return TestClient(api.app, headers={"X-Invite-Token": token})


def upload(g: TestClient, data: bytes):
    return g.post("/api/invite/photo", files={"file": ("a.png", data, "image/png")})


@pytest.fixture
def no_blocking(monkeypatch):
    """Prüfung immer ok (Attrappen-Maske löst sonst ggf. Rahmen-Warnungen aus)."""
    monkeypatch.setattr(invites, "BLOCKING", set())


def test_create_requires_login(inv_env):
    assert inv_env.post("/api/invites", json={"person": "X"}).status_code == 401
    assert inv_env.get("/api/invites").status_code == 401


def test_token_stored_only_hashed(inv_env, tmp_path):
    c = login(inv_env)
    token, _ = make_invite(c)
    assert token.encode() not in (tmp_path / "auth.db").read_bytes()


def test_full_flow_link_single_use(inv_env, astronaut_bytes, no_blocking):
    c = login(inv_env)
    token, inv = make_invite(c)
    g = guest(token)
    assert g.get("/api/invite").json()["person"] == "Erika Muster"
    # mehrere Versuche erlaubt, Entwurf wird ersetzt
    for _ in range(2):
        r = upload(g, astronaut_bytes)
        assert r.status_code == 200 and r.json()["ok"], r.text
    assert g.get("/api/invite/preview").status_code == 200
    r = g.post("/api/invite/confirm", json={"consent": True})
    assert r.status_code == 200, r.text
    # Link jetzt ungültig – für alles
    assert g.get("/api/invite").status_code == 410
    assert upload(g, astronaut_bytes).status_code == 410
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 410
    # Ergebnis gehört der einladenden Person, mit Einwilligung in den Metadaten
    item = next(i for i in c.get("/api/invites").json()["invites"] if i["id"] == inv["id"])
    assert item["state"] == "used" and item["urls"]
    assert c.get(item["urls"]["preview"]).status_code == 200
    meta = c.get(item["urls"]["meta"]).json()
    assert meta["invite"]["person"] == "Erika Muster" and meta["invite"]["consent"]["by"] == "self"
    assert meta["ai_enhanced"] is False  # KI in Tests standardmäßig aus (conftest)
    # Entwurf ist weg (verschoben)
    assert not (api.INVITE_DRAFTS / str(inv["id"])).exists()


def test_confirm_blocked_when_check_fails(inv_env, astronaut_bytes, monkeypatch):
    c = login(inv_env)
    token, _ = make_invite(c)
    g = guest(token)
    # Prüfung künstlich scheitern lassen
    monkeypatch.setattr(invites, "blocking_warnings", lambda w, b=None: [{"code": "blurry", "text": "unscharf"}])
    r = upload(g, astronaut_bytes)
    assert r.status_code == 200 and r.json()["ok"] is False
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 409
    assert g.get("/api/invite").status_code == 200  # Link bleibt gültig


def test_confirm_needs_photo_and_consent(inv_env, astronaut_bytes, no_blocking):
    c = login(inv_env)
    token, _ = make_invite(c, group="mitarbeitende")
    g = guest(token)
    assert g.get("/api/invite").json()["consent_required"] is True
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 409  # noch kein Foto
    upload(g, astronaut_bytes)
    assert g.post("/api/invite/confirm", json={"consent": False}).status_code == 400
    # Vertretung ohne Namen -> abgelehnt; mit Namen -> ok
    assert g.post("/api/invite/confirm", json={"consent": True, "consent_by": "representative"}).status_code == 400
    r = g.post("/api/invite/confirm", json={"consent": True, "consent_by": "representative",
                                            "representative": "Hans Muster"})
    assert r.status_code == 200, r.text


def test_residents_need_no_consent(inv_env, astronaut_bytes, no_blocking):
    """Q9 (Auftraggeber): Bewohnende – Nutzung zur Identifikation ist vertraglich geregelt."""
    c = login(inv_env)
    token, inv = make_invite(c, group="bewohnende")
    g = guest(token)
    assert g.get("/api/invite").json()["consent_required"] is False
    upload(g, astronaut_bytes)
    assert g.post("/api/invite/confirm", json={"consent": False}).status_code == 200
    item = next(i for i in c.get("/api/invites").json()["invites"] if i["id"] == inv["id"])
    assert c.get(item["urls"]["meta"]).json()["invite"]["consent"]["by"] == "contract"


@pytest.fixture
def ai_on(monkeypatch):
    """KI eingeschaltet (Fallback .env-Werte), OpenAI durch Attrappe ersetzt; liefert die Liste der Aufrufe."""
    from portrait_studio.pipeline import enhance_openai
    monkeypatch.setattr(api.settings, "openai_enabled", True)
    monkeypatch.setattr(api.settings, "openai_api_key", "sk-test")
    calls = []

    def fake(rgb, key, model, prompt=None, usage_out=None):
        calls.append({"prompt": enhance_openai.safe_prompt(prompt), "shape": rgb.shape})
        if usage_out is not None:
            usage_out.update(input_tokens=10, output_tokens=20, total_tokens=30)
        return rgb
    monkeypatch.setattr(enhance_openai, "enhance", fake)
    return calls


def test_ai_off_never_openai(inv_env, astronaut_bytes, no_blocking, monkeypatch):
    calls, real = [], api.process

    def spy(data, cfg, bg, enhance, enhance_prompt=None, enhance_if=None):
        calls.append(enhance)
        return real(data, cfg, bg, enhance)
    monkeypatch.setattr(api.settings, "openai_enabled", False)
    monkeypatch.setattr(api, "process", spy)
    token, _ = make_invite(login(inv_env))
    assert guest(token).get("/api/invite").json()["ai"] is False
    upload(guest(token), astronaut_bytes)
    assert calls == [False]


def test_ai_always_on_for_invites_without_name(inv_env, astronaut_bytes, no_blocking, ai_on):
    """ADR-014 (2026-11-11): Einladungsfotos immer veredeln; an OpenAI kein Name."""
    c = login(inv_env)
    token, inv = make_invite(c, person="Erika Muster", group="bewohnende")
    g = guest(token)
    assert g.get("/api/invite").json()["ai"] is True
    assert upload(g, astronaut_bytes).json()["ok"] is True
    assert len(ai_on) == 1
    assert "Erika" not in ai_on[0]["prompt"] and "Muster" not in ai_on[0]["prompt"]
    assert g.post("/api/invite/confirm", json={"consent": False}).status_code == 200
    item = next(i for i in c.get("/api/invites").json()["invites"] if i["id"] == inv["id"])
    assert c.get(item["urls"]["meta"]).json()["ai_enhanced"] is True
    usage = c.get("/api/admin/ai/usage").json() if False else None  # Zähler: siehe test_ai_settings
    con = api._auth_con()
    assert con.execute("SELECT COUNT(*) FROM ai_usage WHERE grp = 'bewohnende'").fetchone()[0] == 1
    del usage


def test_ai_skipped_when_photo_fails_check(inv_env, astronaut_bytes, ai_on):
    """Kein kostenpflichtiger Aufruf für Fotos, die die Prüfung nicht bestehen (512-px-Testbild: low_resolution)."""
    token, _ = make_invite(login(inv_env))
    j = upload(guest(token), astronaut_bytes).json()
    assert j["ok"] is False and j["blocking"]
    assert ai_on == []


def test_ai_failure_hidden_from_guest(inv_env, astronaut_bytes, no_blocking, ai_on, monkeypatch):
    from portrait_studio.pipeline import enhance_openai

    def boom(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(enhance_openai, "enhance", boom)
    token, _ = make_invite(login(inv_env))
    j = upload(guest(token), astronaut_bytes).json()
    assert j["ok"] is True
    assert not any(w["code"].startswith("enhance_") for w in j["warnings"])


def test_bad_and_missing_token(inv_env):
    assert TestClient(api.app).get("/api/invite").status_code == 404
    assert guest("falsch").get("/api/invite").status_code == 404
    assert guest("falsch").get("/api/invite/preview").status_code == 404


def test_revoke_and_expiry(inv_env, monkeypatch):
    c = login(inv_env)
    token, inv = make_invite(c)
    assert c.delete(f"/api/invites/{inv['id']}").status_code == 200
    assert guest(token).get("/api/invite").status_code == 410
    assert c.delete(f"/api/invites/{inv['id']}").status_code == 409
    # abgelaufen
    monkeypatch.setattr(api.settings, "invite_days", -1)
    token2, _ = make_invite(c)
    assert guest(token2).get("/api/invite").status_code == 410


def test_invites_visible_only_to_creator_or_admin(inv_env):
    c = login(inv_env)
    _, inv = make_invite(c)
    other = TestClient(api.app)
    con = auth.connect(api.AUTH_DB)
    auth.add_user(con, "bert", PW)
    login(other, "bert")
    assert other.get("/api/invites").json()["invites"] == []
    assert other.delete(f"/api/invites/{inv['id']}").status_code == 404
    admin = login(TestClient(api.app), "admin")
    assert [i["id"] for i in admin.get("/api/invites").json()["invites"]] == [inv["id"]]


def test_validation(inv_env):
    c = login(inv_env)
    assert c.post("/api/invites", json={"person": "  "}).status_code == 400
    assert c.post("/api/invites", json={"person": "A", "group": "gäste"}).status_code == 400
    assert c.post("/api/invites", json={"person": "A", "background": "nope"}).status_code == 400


def test_invite_page_served_without_login(inv_env):
    r = inv_env.get("/e")
    assert r.status_code == 200 and "X-Invite-Token" in r.text
    assert r.headers["referrer-policy"] == "no-referrer"


def test_tries_rate_limited(inv_env, astronaut_bytes, no_blocking, monkeypatch):
    monkeypatch.setattr(api, "INVITE_TRIES", auth.RateLimiter(1, 3600))
    token, _ = make_invite(login(inv_env))
    g = guest(token)
    assert upload(g, astronaut_bytes).status_code == 200
    assert upload(g, astronaut_bytes).status_code == 429


def test_no_discards_draft_link_stays_valid(inv_env, astronaut_bytes, no_blocking):
    """'Nein, neue Aufnahme': Entwurf gelöscht, Link bleibt gültig; erst 'Ja' (confirm) verbraucht ihn."""
    token, inv = make_invite(login(inv_env, "admin"))  # SP-56
    g = guest(token)
    upload(g, astronaut_bytes)
    assert (api.INVITE_DRAFTS / str(inv["id"]) / "cutout.png").exists()
    assert g.delete("/api/invite/photo").status_code == 200
    assert not (api.INVITE_DRAFTS / str(inv["id"])).exists()
    assert g.get("/api/invite/preview").status_code == 404
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 409  # nichts zum Übernehmen
    assert g.get("/api/invite").status_code == 200                                  # Link weiter gültig
    upload(g, astronaut_bytes)
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 200
    assert g.get("/api/invite").status_code == 410


def test_howto_film_public_and_valid(inv_env):
    """Erklärfilm: ohne Login abrufbar, gültiges SVG mit 4 Szenen, auf der Einladungsseite eingebunden."""
    import xml.etree.ElementTree as ET
    r = inv_env.get("/howto.svg")
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    root = ET.fromstring(r.content)
    scenes = [g for g in root.iter("{http://www.w3.org/2000/svg}g") if "sc " in (g.get("class") or "") + " "]
    assert len(scenes) == 4
    assert b"prefers-reduced-motion" in r.content
    assert 'src="/howto.svg"' in inv_env.get("/e").text


def test_api_responses_not_cacheable(inv_env):
    """Fehler 2026-11-13: Chromium speicherte die 410-Antwort von /api/invite unbegrenzt (nur nach URL) -> jeder neue
    Link meldete "bereits verwendet". Alle API-Antworten müssen no-store tragen, auch Fehlerantworten."""
    for r in (guest("falsch").get("/api/invite"), TestClient(api.app).get("/api/me")):
        assert r.headers.get("cache-control") == "no-store", r.headers
    c = login(inv_env, "admin")  # SP-56: Konto ohne Bereich darf nicht einladen
    token, inv = make_invite(c)
    c.delete(f"/api/invites/{inv['id']}")
    r = guest(token).get("/api/invite")
    assert r.status_code == 410 and r.headers["cache-control"] == "no-store"


def test_invite_page_bypasses_browser_cache():
    """Die Einladungsseite umgeht den Browser-Cache bei allen Abfragen (räumt alte, gespeicherte 410 aus dem Weg)."""
    src = (api.STATIC / "invite.html").read_text()
    assert src.count("cache: 'no-store'") >= 2


def test_styling_hints_on_invite_page(inv_env):
    """SP-24: Styling-Hinweise aus den Einstellungen erscheinen auf der Einladungsseite; '-' = keine."""
    c = login(inv_env, "admin")
    token, _ = make_invite(c)
    st = guest(token).get("/api/invite").json()["styling"]
    assert st and any("Kleidung" in t for t in st)
    assert c.put("/api/admin/settings", json={"styling_hints": "Blaues Hemd\n\n  Ohne Hut  "}).status_code == 200
    assert guest(token).get("/api/invite").json()["styling"] == ["Blaues Hemd", "Ohne Hut"]
    c.put("/api/admin/settings", json={"styling_hints": "-"})
    assert guest(token).get("/api/invite").json()["styling"] == []
    assert 'id="styling-list"' in (api.STATIC / "invite.html").read_text()
