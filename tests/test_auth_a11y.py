"""SP-102: Barrierefreie Anmeldung (WCAG 2.2 SC 3.3.8, Technik H100) und keine Offline-Kopien personenbezogener Bilder.
- Jedes Passwort-/Code-Feld hat ein passendes autocomplete (Passwortmanager dürfen ausfüllen). autocomplete="off"
  bleibt erlaubt, wo Namen ANDERER Personen eingegeben werden (Suche, Verzeichnis).
- Kein Einfüge-Verbot (onpaste/preventDefault auf paste).
- Kein Service Worker: Portraits sollen nicht im Browser-Speicher landen (Datenschutz, docs/DATENSCHUTZ.md)."""
from __future__ import annotations

import re
from pathlib import Path

STATIC = Path(__file__).resolve().parents[1] / "portrait_studio/static"
OK = {"current-password", "new-password", "one-time-code", "username"}


def _sources():
    return {f.name: f.read_text() for f in [*STATIC.glob("*.html"), *STATIC.glob("*.js")]}


def test_password_and_code_fields_allow_password_managers():
    for name, s in _sources().items():
        for tag in re.findall(r"<input\b[^>]*>", s):
            is_pw = 'type="password"' in tag
            is_code = re.search(r'id="(c|tfa-code)"', tag) is not None
            if is_pw or is_code:
                m = re.search(r'autocomplete="([^"]+)"', tag)
                assert m and m.group(1) in OK, f"{name}: {tag}"


def test_no_paste_blocking():
    for name, s in _sources().items():
        assert not re.search(r"onpaste|['\"]paste['\"]\s*,", s), name


def test_no_service_worker():
    for name, s in _sources().items():
        assert "serviceWorker" not in s, name
