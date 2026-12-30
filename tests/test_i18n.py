"""SP-58b: Mehrsprachige Einladungsseite (DE/FR/IT/EN).

Prüft, dass jeder in der Seite bzw. in precheck.js/livecam.js verwendete Übersetzungsschlüssel in allen Sprachen
existiert, alle Prüfcodes übersetzt sind, Platzhalter übereinstimmen, die Spracherkennung stimmt und die
Einwilligung in der angezeigten Sprache (mit Sprachcode) gespeichert wird.
Teil b2: Selbstanmeldung /neu übersetzt; Fehler der öffentlichen Seiten tragen einen Code (Kopfzeile X-PS-Error),
für jeden Code gibt es eine Übersetzung.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

import portrait_studio.api as api
from portrait_studio.pipeline import quality

from .conftest import dir_person
from .test_api import anon, client, login  # noqa: F401 – Fixtures
from .test_invites import guest, inv_env, make_invite, no_blocking, upload  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "portrait_studio/static"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node fehlt")


def _dump(cases=()):
    out = subprocess.run(["node", str(ROOT / "tests/js/i18n_dump.js"), str(STATIC / "i18n.js")],
                         input=json.dumps(list(cases)), capture_output=True, text=True, timeout=20, check=True)
    return json.loads(out.stdout)


def _used_keys() -> set[str]:
    keys: set[str] = set()
    html = (STATIC / "invite.html").read_text()
    keys |= set(re.findall(r'data-i18n(?:-alt|-ph|-label)?="([\w.]+)"', html))
    keys |= set(re.findall(r"\bT\('([\w.]+\w)'", html))
    neu = (STATIC / "request.html").read_text()
    keys |= set(re.findall(r'data-i18n="([\w.]+)"', neu))
    keys |= set(re.findall(r"\bT\('([\w.]+\w)'", neu))
    keys |= set(re.findall(r"say\('\w+', '([\w.]+\w)'", neu))
    for js in ("precheck.js", "livecam.js"):
        keys |= set(re.findall(r"\btr\('([\w.]+)'", (STATIC / js).read_text()))
    keys |= set(re.findall(r"'(busy\.\w+)'", (STATIC / "precheck.js").read_text()))
    return keys


def test_all_used_keys_translated():
    d = _dump()
    keys = _used_keys()
    assert len(keys) > 60
    for lang in ("en", "fr", "it"):
        missing = sorted(k for k in keys if k not in d["dict"][lang])
        assert not missing, f"{lang}: {missing}"


def test_quality_codes_translated():
    d = _dump()
    for lang in ("en", "fr", "it"):
        for code in [*quality.TIPS, "no_face"]:
            assert f"q.{code}.text" in d["dict"][lang] and f"q.{code}.tip" in d["dict"][lang], (lang, code)


def test_same_keys_and_placeholders_in_all_languages():
    d = _dump()["dict"]
    assert set(d["en"]) == set(d["fr"]) == set(d["it"])
    for k in d["en"]:
        ph = {lang: set(re.findall(r"\{(\w+)\}", d[lang][k])) for lang in ("en", "fr", "it")}
        assert ph["en"] == ph["fr"] == ph["it"], (k, ph)
        assert d["en"][k].strip() and d["fr"][k].strip() and d["it"][k].strip(), k


def test_detect_and_fill():
    d = _dump([["", ["fr-CH", "de"]], ["it", ["en-US"]], ["xx", ["es-ES", "en"]], ["", ["es"]], ["", []]])
    assert d["detect"] == ["fr", "it", "en", "de", "de"]
    assert list(d["langs"].values()) == ["Deutsch", "Français", "Italiano", "English"]  # Eigennamen, keine Flaggen
    assert d["fill"] == "a <i> b {y}"   # Werte bleiben Text, unbekannte Platzhalter unverändert


def test_invite_page_wiring():
    html = (STATIC / "invite.html").read_text()
    assert '<script src="/i18n.js?v=4"></script>' in html
    assert "X-PS-Error" in html
    assert html.index("/i18n.js") < html.index("/precheck.js") < html.index("/livecam.js")
    assert 'id="langs"' in html and "psLangSwitch" in html and "lang: lang()" in html
    assert "onclick=" not in html   # CSP: keine Inline-Handler


def test_js_modules_keep_german_without_i18n():
    # node ohne window: Rückfall Deutsch (bestehende Tests verlassen sich darauf)
    js = "const m=require(process.argv[1]); console.log(JSON.stringify(m.framingHints(null,100,100,false)))"
    out = subprocess.run(["node", "-e", js, str(STATIC / "livecam.js")], capture_output=True, text=True, check=True)
    assert json.loads(out.stdout) == ["Kein Gesicht im Bild – Person in den Rahmen holen."]


def _invite_link(c):
    dir_person("Erika Muster")
    r = c.post("/api/invites", json={"person": "Erika Muster", "group": "mitarbeitende", "background": "white"})
    assert r.status_code == 200, r.text
    return r.json()["link"].split("#", 1)[1]


def test_consent_texts_offered_and_stored_in_language(inv_env, astronaut_bytes, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    g = guest(_invite_link(c))
    j = g.get("/api/invite").json()
    assert set(j["consent_texts"]) == {"de", "fr", "it", "en"}
    assert j["consent_texts"]["de"] == j["consent_text"] == api.CONSENT_TEXT
    assert upload(g, astronaut_bytes).json()["ok"]
    r = g.post("/api/invite/confirm", json={"consent": True, "consent_by": "self", "lang": "fr"})
    assert r.status_code == 200, r.text
    p = [p for p in c.get("/api/portraits").json()["portraits"] if p["source"] == "invite"][0]
    cons = c.get(f"/api/portraits/{p['id']}/consent").json()["consent"]
    assert cons["text"] == api.CONSENT_TEXTS["fr"] and cons["lang"] == "fr"
    assert cons["version"] == api.CONSENT_VERSION


def test_unknown_language_falls_back_to_german(inv_env, astronaut_bytes, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    g = guest(_invite_link(c))
    assert upload(g, astronaut_bytes).json()["ok"]
    assert g.post("/api/invite/confirm", json={"consent": True, "lang": "<script>"}).status_code == 200
    p = [p for p in c.get("/api/portraits").json()["portraits"] if p["source"] == "invite"][0]
    cons = c.get(f"/api/portraits/{p['id']}/consent").json()["consent"]
    assert cons["text"] == api.CONSENT_TEXT and cons["lang"] == "de"


def _error_codes() -> set[str]:
    src = (ROOT / "portrait_studio/api.py").read_text()
    codes = set(re.findall(r'_perr\(\d+, "(\w+)"', src))
    return codes | set(api._GONE)   # 410 mit dem Zustand der Einladung als Code


def test_all_public_error_codes_translated():
    d = _dump()["dict"]
    codes = _error_codes()
    assert {"rate", "link_unknown", "used", "revoked", "expired", "no_face", "bad_image", "too_large",
            "self_missing", "unavailable"} <= codes
    for lang in ("en", "fr", "it"):
        missing = sorted(c for c in codes if f"err.{c}" not in d[lang])
        assert not missing, f"{lang}: {missing}"


def test_request_page_wiring():
    html = (STATIC / "request.html").read_text()
    assert '<script src="/i18n.js?v=4"></script>' in html and 'id="langs"' in html and "psLangSwitch" in html
    assert "X-PS-Error" in html and "onclick=" not in html
    assert html.count("<script>") == 1   # CSP: genau ein Inline-Skript ohne Attribute


def test_error_code_header(inv_env, anon):  # noqa: F811
    r = guest("gibt-es-nicht").get("/api/invite")
    assert r.status_code == 404 and r.headers["X-PS-Error"] == "link_unknown"
    assert "Unbekannter Link" in r.json()["detail"]   # deutscher Text bleibt (Studio, alte Seiten)
    r = anon.post("/api/self-service/request", json={"number": "1"})
    assert r.status_code == 404 and r.headers["X-PS-Error"] == "unavailable"   # Selbstanmeldung aus (Standard)


def test_used_link_reports_state_code(inv_env, astronaut_bytes, no_blocking):  # noqa: F811
    c = login(inv_env, "admin")
    tok = _invite_link(c)
    g = guest(tok)
    assert upload(g, astronaut_bytes).json()["ok"]
    assert g.post("/api/invite/confirm", json={"consent": True}).status_code == 200
    r = guest(tok).get("/api/invite")
    assert r.status_code == 410 and r.headers["X-PS-Error"] == "used"


# --- Teil 3: Erklärfilm je Sprache (portrait_studio/howto.py) ---------------------------------------------------
_MAX_CHARS = {"title": 34, "sub": 52, "lbl": 22}   # grob für 640 px Breite (Schriftgrößen 30/20/15 px)


def test_howto_film_all_texts_translated_and_fit():
    import xml.etree.ElementTree as ET

    from portrait_studio import howto
    de = howto.german_texts()
    assert len(de) >= 15 and "Gutes Licht" in de
    for lang in ("en", "fr", "it"):
        missing = [t for t in de if t not in howto.TEXTS[lang]]
        assert not missing, (lang, missing)
        svg = howto.render(lang).decode()
        root = ET.fromstring(svg)                       # gültiges XML nach dem Ersetzen
        assert root.get("{http://www.w3.org/XML/1998/namespace}lang") == lang
        assert not [t for t in howto.german_texts(svg) if t in de and t not in ("1–2 m",)], lang
        for el in root.iter("{http://www.w3.org/2000/svg}text"):
            limit = _MAX_CHARS.get(el.get("class") or "")
            if limit:
                assert len(el.text or "") <= limit, (lang, el.text)
    assert howto.render("de") == howto.SVG.read_bytes()
    assert howto.render("<x>") == howto.SVG.read_bytes()   # unbekannt -> Deutsch


def test_howto_film_endpoint_and_page(anon):  # noqa: F811
    r = anon.get("/howto/fr.svg")                       # öffentlich wie /howto.svg (Einladung ohne Login)
    assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml")
    assert ">Bonne lumière<" in r.text and ">Gutes Licht<" not in r.text   # Kommentare im SVG bleiben deutsch
    assert ">Gutes Licht<" in anon.get("/howto/xx.svg").text
    html = (STATIC / "invite.html").read_text()
    assert "'/howto/' + lang() + '.svg'" in html
