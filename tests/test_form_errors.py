"""SP-111: Formularfehler barrierearm (Login, /neu, Kiosk).

Prüft die Verdrahtung: Fehlermeldungen beginnen mit „Fehler:“ (übersetzt), betroffene Felder bekommen aria-invalid und
aria-describedby nur im Fehlerfall (kein dauerhafter Verweis auf eine leere/versteckte Meldung), Fokus aufs erste Feld,
kein role=alert an den Meldungen (Fokus + Beschreibung sagen den Fehler schon an; alert würde doppelt vorlesen).
Das Verhalten im Browser wurde zusätzlich mit Playwright geprüft (STATUS 2026-12-31).
"""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "portrait_studio/static"
PAGES = ("login.html", "request.html", "kiosk.html")


def _html(name: str) -> str:
    return (STATIC / name).read_text(encoding="utf-8")


def test_pages_mark_invalid_fields():
    for name in PAGES:
        html = _html(name)
        assert "function markInvalid(fields, msgId)" in html, name
        assert "setAttribute('aria-invalid', 'true')" in html and "removeAttribute('aria-describedby')" in html, name
        assert "fields[0].focus()" in html, name
        assert not re.search(r'<input[^>]*aria-describedby=', html), name       # nur dynamisch im Fehlerfall
        assert not re.search(r'id="msg2?"[^>]*role="alert"', html), name


def test_error_prefix_translated():
    for name in ("request.html", "kiosk.html"):
        assert "T('err.prefix', 'Fehler: ')" in _html(name), name
    assert "'Fehler: ' + (j.detail" in _html("login.html")
    i18n = _html("i18n.js")
    assert i18n.count("'err.prefix':") == 3
    assert "'err.prefix': 'Erreur\u00a0: '" in i18n                         # FR: geschütztes Leerzeichen vor „:“


def test_specific_fields_marked():
    assert "markInvalid([$('#u'), $('#p')], 'msg')" in _html("login.html")
    assert "markInvalid([$('#c')], 'msg2')" in _html("login.html")
    assert "if (code === 'kiosk_unknown') markInvalid([$('#nr'), $('#ln')], 'msg')" in _html("kiosk.html")
