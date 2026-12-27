"""GitHub-Issue-Vorlagen (.github/ISSUE_TEMPLATE) müssen gültiges YAML sein – sonst blendet GitHub sie still aus.

Anlass: `wunsch.yml` war wegen eines unquotierten „?“ in einer Flow-Mapping-Zeile ungültig (gefunden 2026-12-27).
Q29: Übersetzungsfehler werden über die Vorlage `uebersetzung.yml` gemeldet.
"""
from __future__ import annotations

from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")   # nur Testwerkzeug, nicht in requirements.txt: fehlt es, überspringen

TPL = Path(__file__).resolve().parents[1] / ".github/ISSUE_TEMPLATE"


def test_all_templates_parse_and_have_required_fields():
    files = sorted(TPL.glob("*.yml"))
    assert {f.name for f in files} >= {"config.yml", "fehler.yml", "wunsch.yml", "uebersetzung.yml"}
    for f in files:
        d = yaml.safe_load(f.read_text())
        if f.name == "config.yml":
            assert d["blank_issues_enabled"] is False
            continue
        assert d["name"] and d["description"] and d["body"], f.name
        ids = [b["id"] for b in d["body"] if b["type"] != "markdown"]
        assert len(ids) == len(set(ids)), f.name   # GitHub verlangt eindeutige ids


def test_translation_template_offers_all_languages():
    d = yaml.safe_load((TPL / "uebersetzung.yml").read_text())
    langs = next(b for b in d["body"] if b.get("id") == "sprache")["attributes"]["options"]
    assert set(langs) == {"Français", "Italiano", "English", "Deutsch"}
