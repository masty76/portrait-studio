#!/usr/bin/env bash
# =============================================================================
# Test-Manager (automatisiert). Läuft nach jeder Änderung.
#   1. Lint (ruff)          – Stil/Fehler im Code
#   2. Unit-Tests (pytest)  – schnelle Tests ohne schwere Modelle (-m "not slow")
#   3. Integrations-Tests   – echte Modelle, echte Testbilder (-m slow), mit --all
#   4. Live-Smoke-Test      – gegen laufenden Dienst (Port 8000), mit --all
# Schreibt docs/TEST_REPORT.md (letzter Lauf) – das liest auch der test-manager-Agent.
# Exit-Code != 0 -> NICHT committen.
#   scripts/run-tests.sh          (schnell)
#   scripts/run-tests.sh --all    (vollständig, vor jedem Commit eines SP; Korpus zusätzlich mit MODNet, SP-113)
#   scripts/run-tests.sh --heavy  (nur Korpus/Integration mit BiRefNet-lite, ~6.7 GB – nur einzeln, optional)
#
# SPEICHER (LXC hat seit 2026-12-10 nur 8 GB RAM; 2026-12-13 OOM-Kill eines pytest mit ~7 GB):
#   - Standard/--all: Freistellung mit isnet-general-use (~1.4 GB Spitze), Speicherwächter 5500 MB
#     (tests/conftest.py) -> Abbruch statt OOM. Gemessene Spitze steht im Report.
#   - --heavy: BiRefNet-lite, nur wenn >= 7500 MB frei; Wächter 7300 MB. Nie parallel zu anderen Tests.
#   - Kein pytest-xdist / keine parallelen Läufe.
# =============================================================================
set -uo pipefail
cd "$(dirname "$0")/.."
. .venv/bin/activate
REPORT=docs/TEST_REPORT.md
ALL=${1:-}
status=0
avail_mb() { awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo; }
if pgrep -u "$(id -u)" -f "bin/pytest|-m pytest" >/dev/null; then
  echo "Es läuft schon ein pytest – Tests nie parallel starten (8-GB-Grenze)." >&2; exit 2
fi
if [ "$ALL" = "--heavy" ]; then
  free_mb=$(avail_mb)
  if [ "$free_mb" -lt 7500 ]; then
    echo "--heavy braucht >= 7500 MB freien Speicher, verfügbar: $free_mb MB – abgebrochen." >&2; exit 2
  fi
  export PS_TEST_HEAVY=1
  echo "# Test-Report (HEAVY, BiRefNet-lite) – $(date '+%Y-%m-%d %H:%M')" > docs/TEST_REPORT_HEAVY.md
  pytest -q -m slow 2>&1 | tail -30 | tee -a docs/TEST_REPORT_HEAVY.md
  exit "${PIPESTATUS[0]}"
fi
{
  echo "# Test-Report – $(date '+%Y-%m-%d %H:%M')  (Commit $(git rev-parse --short HEAD 2>/dev/null || echo '-'))"
  echo
  echo "## Lint (ruff)"; echo '```'
  ruff check portrait_studio tests scripts 2>&1 | tail -20 || true
  echo '```'
} > "$REPORT"
ruff check -q portrait_studio tests scripts || status=1

MARK='not slow'; [ "$ALL" = "--all" ] && MARK=''
echo "## pytest ${MARK:+(-m \"$MARK\")}" >> "$REPORT"; echo '```' >> "$REPORT"
pytest -q ${MARK:+-m "$MARK"} 2>&1 | tail -32 | tee -a "$REPORT"
[ "${PIPESTATUS[0]}" -eq 0 ] || status=1
echo '```' >> "$REPORT"

# SP-113: Hautton-Fairness/Golden je wählbarem Modell – Korpus zusätzlich mit MODNet (~30 s, ~0.6 GB), falls geladen
if [ "$ALL" = "--all" ] && [ -s models/modnet.onnx ]; then
  echo "## Korpus mit MODNet (PS_TEST_SEG_MODEL=modnet)" >> "$REPORT"; echo '```' >> "$REPORT"
  PS_TEST_SEG_MODEL=modnet pytest -q tests/test_corpus.py tests/test_modnet.py 2>&1 | tail -6 | tee -a "$REPORT"
  [ "${PIPESTATUS[0]}" -eq 0 ] || status=1
  echo '```' >> "$REPORT"
fi

if [ "$ALL" = "--all" ]; then
  echo "## Live-Smoke-Test (http://localhost:8000)" >> "$REPORT"
  if curl -fs localhost:8000/healthz >> "$REPORT"; then
    # SP-16: ohne Login muss die Verarbeitung gesperrt sein
    code=$(curl -s -o /dev/null -w '%{http_code}' -F file=@tests/fixtures/astronaut.png localhost:8000/api/process)
    echo -e "\nPOST /api/process ohne Login -> $code (erwartet 401)" >> "$REPORT"
    [ "$code" = "401" ] || status=1
    # Temporärer Benutzer mit Zufallspasswort, nach dem Test wieder gelöscht
    jar=$(mktemp); pw=$(python -c 'import secrets; print(secrets.token_urlsafe(16))')
    python -m scripts.users delete _smoke >/dev/null 2>&1
    # Admin, weil der Smoke-Test eine Person im Verzeichnis anlegt (SP-62: Einladungen nur an Verzeichnis-Personen)
    echo "$pw" | python -m scripts.users add _smoke --admin --password-stdin >/dev/null
    # Mit 2FA-Pflicht für Admins (require_2fa_admin) braucht auch das Smoke-Konto 2FA: einrichten und mit einem
    # Wiederherstellungscode anmelden (kein Warten auf den nächsten TOTP-Schritt wegen Replay-Schutz).
    rc=$(python - <<'PY'
import sqlite3
from portrait_studio import auth, totp
from portrait_studio.config import settings
con = sqlite3.connect(settings.auth_db)
uid = con.execute("SELECT id FROM users WHERE username = '_smoke'").fetchone()[0]
secret = auth.totp_begin(con, uid, settings.secret_key)
print(auth.totp_enable(con, uid, totp.code_at(secret, totp.now_step()), settings.secret_key)[0])
PY
)
    ticket=$(curl -s -H 'Content-Type: application/json' \
         -d "{\"username\":\"_smoke\",\"password\":\"$pw\"}" localhost:8000/api/login \
         | python -c 'import json,sys; print(json.load(sys.stdin).get("ticket",""))')
    curl -s -o /dev/null -c "$jar" -H 'Content-Type: application/json' \
         -d "{\"ticket\":\"$ticket\",\"code\":\"$rc\"}" localhost:8000/api/login/2fa
    out=$(mktemp)
    # Der Dienst rechnet mit seinem Modell (Standard BiRefNet-lite, ~6.7 GB Spitze im Dienst-Prozess).
    # Nur hochladen, wenn genug frei ist (pytest ist hier schon beendet). Seit SP-90 nimmt die Speicherbremse des
    # Dienstes unter 8000 MB frei das leichte isnet (~1.4 GB) – 2000 MB reichen also; sonst überspringen statt OOM.
    if [ "$(avail_mb)" -lt 2000 ]; then
      echo "POST /api/process mit Login -> übersprungen (nur $(avail_mb) MB frei, 8-GB-Grenze)" >> "$REPORT"
      code=skip
    else
    code=$(curl -s -o "$out" -w '%{http_code}' -b "$jar" -F file=@tests/fixtures/astronaut.png -F background=studio-grey localhost:8000/api/process)
    echo "POST /api/process mit Login -> $code (erwartet 200)" >> "$REPORT"
    [ "$code" = "200" ] || status=1
    # Testbild wieder aus der Galerie löschen (sonst sammeln sich Smoke-Bilder bei den Admins)
    pid=$(python -c 'import json,sys; print(json.load(open(sys.argv[1])).get("id",""))' "$out" 2>/dev/null)
    # SP-31: Bild wird aus der Vorlage erzeugt; Export (einzeln, 1:1, weiß) liefert ein JPEG
    code=$(curl -s -o /dev/null -w '%{http_code}' -b "$jar" "localhost:8000/api/portraits/$pid/image?fmt=2:3&w=200")
    echo "GET Vorschau 2:3 aus Vorlage -> $code (erwartet 200)" >> "$REPORT"; [ "$code" = "200" ] || status=1
    ctype=$(curl -s -o /dev/null -w '%{content_type}' -b "$jar" -H "Origin: http://localhost:8000" \
            -F scope=selected -F ids="$pid" -F fmt=1:1 -F bg=white localhost:8000/api/export)
    echo "POST /api/export einzeln -> $ctype (erwartet image/jpeg)" >> "$REPORT"; [ "$ctype" = "image/jpeg" ] || status=1
    [ -n "$pid" ] && curl -s -o /dev/null -b "$jar" -X DELETE "localhost:8000/api/portraits/$pid"
    fi
    rm -f "$out"
    # SP-30: Einladungslink erstellen und ohne Login öffnen (Token aus dem Fragment als Header)
    spid=$(curl -s -b "$jar" -H 'Content-Type: application/json' -H "Origin: http://localhost:8000" \
           -d "{\"first_name\":\"Smoke\",\"last_name\":\"Test\",\"external_id\":\"_smoke_$$\"}" localhost:8000/api/persons \
           | python -c 'import json,sys; print(json.load(sys.stdin).get("id",""))')
    link=$(curl -s -b "$jar" -H 'Content-Type: application/json' -H "Origin: http://localhost:8000" \
           -d "{\"person_id\":${spid:-0}}" localhost:8000/api/invites \
           | python -c 'import json,sys; print(json.load(sys.stdin).get("link",""))')
    code=$(curl -s -o /dev/null -w '%{http_code}' -H "X-Invite-Token: ${link#*#}" localhost:8000/api/invite)
    echo "GET /api/invite mit Einladungs-Token (ohne Login) -> $code (erwartet 200)" >> "$REPORT"
    [ "$code" = "200" ] || status=1
    # Smoke-Person samt Link wieder entfernen
    [ -n "$spid" ] && curl -s -o /dev/null -b "$jar" -H "Origin: http://localhost:8000" -X DELETE "localhost:8000/api/persons/$spid"
    python -m scripts.users delete _smoke >/dev/null; rm -f "$jar"
  else
    echo "Dienst läuft nicht (systemctl status portrait-studio)" >> "$REPORT"; status=1
  fi
fi
echo -e "\n**Ergebnis: $([ $status -eq 0 ] && echo GRÜN || echo ROT)**" >> "$REPORT"
echo "Test-Report: $REPORT  -> $([ $status -eq 0 ] && echo GRÜN || echo ROT)"
exit $status
