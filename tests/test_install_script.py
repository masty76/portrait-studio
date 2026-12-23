"""SP-96: Installer scripts/install.sh – Syntax, Hilfe, Probelauf (--dry-run --no-system) ohne Downloads.

Die echte Installation (Pakete, Modelle, Admin-Konto, Upload) wurde am 2026-12-23 mit --no-system in ein
Testverzeichnis geprüft (docs/INSTALLATION.md); hier nur, was ohne Netz und root geht.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/install.sh"


def run(*args, **kw):
    return subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, timeout=60, **kw)


def test_syntax_and_help():
    assert subprocess.run(["bash", "-n", str(SCRIPT)]).returncode == 0
    r = run("--help")
    assert r.returncode == 0 and "--update" in r.stdout and "--no-system" in r.stdout


def test_rejects_bad_options():
    assert run("--port", "abc").returncode != 0
    assert run("--seg-model", "riesig").returncode != 0
    assert run("--gibtsnicht").returncode == 2


def test_dry_run_plans_everything_without_changes(tmp_path):
    target = tmp_path / "app"
    r = run("--no-system", "--dry-run", "--dir", str(target), "--port", "8123")
    assert r.returncode == 0, r.stderr
    out = r.stdout
    for step in ("Vorabprüfung", "Quellcode holen", "pip install", "fetch-models.sh", "--port 8123"):
        assert step in out, step
    assert not target.exists()                       # Probelauf ändert nichts
    assert "PS_SECRET_KEY=" not in out               # nie Geheimnisse ausgeben


def test_script_has_no_secrets_and_safe_defaults():
    s = SCRIPT.read_text()
    assert "set -euo pipefail" in s and "chmod 600" in s and "--no-server-header" in s
    assert "NoNewPrivileges=yes" in s and "--workers 1" in s   # 8-GB-Grenze: nie mehrere Worker
    for bad in ("sk-", "OPENAI_API_KEY=sk", "password="):
        assert bad not in s
