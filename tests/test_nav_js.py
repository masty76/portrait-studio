"""Regression: Das Menü (app.js nav()) muss je Rolle die richtigen Punkte zeigen.

Bug nach SP-42: bei Admins/Bearbeiter:innen war das Menü leer (Liste wurde versehentlich geleert).
Führt app.js mit node und einem Mini-DOM aus (tests/js/nav_check.js); ohne node wird übersprungen.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def menus():
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/nav_check.js"), str(ROOT / "portrait_studio/static/app.js")],
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def test_admin_sieht_alles(menus):
    # SP-63: Reihenfolge = Ablauf (Verzeichnis zuerst), Profil unten im Kontobereich
    # 1.3: Export eigener Punkt; Verwaltung (Benutzer, Bestandsfotos, KI-Versionen, Protokoll) + Einstellungs-Bereiche
    assert menus["admin"] == ["nav-dashboard", "nav-persons", "nav-index", "nav-invites", "nav-gallery", "nav-export",
                              "nav-admin", "nav-import", "nav-aiversions", "nav-audit",
                              "nav-settings-allgemein", "nav-settings-ki", "nav-settings-mail", "nav-settings-ablauf",
                              "nav-settings-pruefung", "nav-settings-ausgabe", "nav-settings-hintergruende",
                              "nav-settings-anbindungen", "nav-profile"]


def test_editor_ohne_adminpunkte(menus):
    assert menus["editor"] == ["nav-dashboard", "nav-persons", "nav-index", "nav-invites", "nav-gallery", "nav-export",
                               "nav-profile"]


def test_viewer_ohne_aufnahme_und_einladungen(menus):
    assert menus["viewer"] == ["nav-dashboard", "nav-persons", "nav-gallery", "nav-export", "nav-profile"]
