"""SP-85: Aufnahme-Hinweise konkret – bei Ablehnung genau eine Hauptursache (mit Handlungsanweisung) voranstellen,
während der Verarbeitung den Fortschritt zeigen.

Geprüft: Reihenfolge quality.PRIORITY (deckt alle Befund-Codes ab), Sortierung in invites.blocking_warnings,
Feld ``primary`` der Einladungs-API, Fortschrittsschritte (precheck.js busyStep, mit node) und die Seite.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from portrait_studio import invites
from portrait_studio.pipeline import quality

from .test_api import PW, anon, client, login, restrict  # noqa: F401 – Fixtures
from .test_invites import guest, inv_env, make_invite, upload  # noqa: F401 – Fixtures

ROOT = Path(__file__).resolve().parents[1]


def w(code: str) -> dict:
    return {"code": code, "text": code, "tip": quality.TIPS.get(code, "")}


def test_priority_covers_every_quality_code():
    """Jeder Befund mit Tipp hat genau einen Platz in der Reihenfolge (neue Codes nicht vergessen)."""
    assert set(quality.PRIORITY) == set(quality.TIPS)
    assert len(quality.PRIORITY) == len(set(quality.PRIORITY))


def test_rank_puts_main_cause_first_and_is_stable():
    ws = [w("eyes_closed"), w("enhance_failed"), w("blurry"), w("too_dark"), w("low_resolution"), w("unknown")]
    got = [x["code"] for x in quality.rank(ws)]
    # Abstand vor Licht vor Schärfe vor Augen; unbekannte Codes in alter Reihenfolge am Ende
    assert got == ["low_resolution", "too_dark", "blurry", "eyes_closed", "enhance_failed", "unknown"]
    # Licht kommt vor Kopfhaltung (schlechtes Licht verfälscht die anderen Messungen)
    assert quality.PRIORITY.index("backlit") < quality.PRIORITY.index("head_tilted")


def test_blocking_warnings_ranked():
    ws = [w("blurry"), w("eyes_closed"), w("head_cropped"), w("too_bright")]
    got = [x["code"] for x in invites.blocking_warnings(ws)]
    assert got == ["head_cropped", "too_bright", "blurry"]   # eyes_closed blockiert standardmäßig nicht (Q23)


def test_invite_reports_primary_cause(inv_env, astronaut_bytes):  # noqa: F811
    """Abgelehntes Foto (512-px-Testbild: low_resolution) -> primary = erster sperrender Befund, mit Tipp."""
    token, _ = make_invite(login(inv_env))
    j = upload(guest(token), astronaut_bytes).json()
    assert j["ok"] is False
    assert j["primary"] == j["blocking"][0] and j["primary"]["tip"]
    order = [quality.PRIORITY.index(x["code"]) for x in j["warnings"] if x["code"] in quality.PRIORITY]
    assert order == sorted(order)


def test_invite_primary_none_when_ok(inv_env, astronaut_bytes, monkeypatch):  # noqa: F811
    monkeypatch.setattr(invites, "BLOCKING", set())
    monkeypatch.setattr("portrait_studio.api._blocking", lambda: set())
    token, _ = make_invite(login(inv_env))
    j = upload(guest(token), astronaut_bytes).json()
    assert j["ok"] is True and j["primary"] is None


def busy(steps):
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/busy_check.js"), str(ROOT / "portrait_studio/static/precheck.js")],
                         input=json.dumps(steps), capture_output=True, text=True, timeout=30, check=True)
    return json.loads(out.stdout)


def test_busy_steps_progress_honestly():
    plain = busy([[0, False], [1000, False], [3000, False], [6000, False], [10000, False], [30000, False]])
    ns = [s["n"] for s in plain]
    assert ns == sorted(ns) and ns[0] == 0 and plain[0]["text"].startswith("Foto wird hochgeladen")
    assert "freigestellt" in plain[3]["text"] and "länger als üblich" in plain[-1]["text"]
    assert not any("%" in s["text"] for s in plain)            # keine erfundenen Prozentangaben
    ai = busy([[15000, True], [30000, True], [80000, True]])
    assert "KI" in ai[0]["text"] and "KI" in ai[1]["text"]      # mit KI: längerer Schritt, keine falsche Warnung
    assert "länger als üblich" in ai[2]["text"]


def test_invite_page_shows_one_cause_first():
    page = (ROOT / "portrait_studio/static/invite.html").read_text()
    assert "Das Wichtigste zuerst" in page and "j.primary" in page and "<details" not in page.split("<script>")[0]
    assert "window.busyStep" in page and "/precheck.js?v=3" in page
