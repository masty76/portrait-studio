#!/usr/bin/env bash
# SP-95: Abhängigkeiten auf bekannte Sicherheitslücken prüfen (pip-audit, PyPI/OSV-Datenbank).
# Läuft in einer Wegwerf-venv unter data/cache (nicht /tmp: RAM-Laufwerk), ändert die App-venv nicht.
# Aufruf: scripts/audit-deps.sh   (monatlich bzw. vor jedem Release; Netz nötig)
set -euo pipefail
cd "$(dirname "$0")/.."
D=data/cache/pipaudit
rm -rf "$D"; mkdir -p "$D"
trap 'rm -rf "$D"' EXIT
python3 -m venv "$D/venv"
"$D/venv/bin/pip" install -q pip-audit
.venv/bin/pip freeze > "$D/freeze.txt"
# Exit-Code ≠ 0 bei Funden. Bekannte, bewertete Funde stehen in docs/SECURITY.md („Bekannte Funde“).
"$D/venv/bin/pip-audit" -r "$D/freeze.txt" --no-deps --disable-pip --progress-spinner off --desc on
