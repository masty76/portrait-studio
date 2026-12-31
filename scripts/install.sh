#!/usr/bin/env bash
# Portrait Studio – Installer (SP-96)
#
# Installiert oder aktualisiert Portrait Studio auf einem Debian-/Ubuntu-System (VM, Proxmox-LXC, Server):
# Systempakete, Dienstkonto, Quellcode, Python-Umgebung, Modelle, .env mit erzeugtem Schlüssel, erstes Admin-Konto,
# systemd-Dienst. Idempotent: erneut ausführen = reparieren/aktualisieren, Daten (data/) und .env bleiben erhalten.
#
# Schnellstart (als root bzw. mit sudo):
#   curl -fsSL https://raw.githubusercontent.com/masty76/portrait-studio/main/scripts/install.sh | sudo bash
#   curl -fsSL …/install.sh | sudo bash -s -- --port 8000 --ref v1.23.0
# Aus einem vorhandenen Checkout (z. B. privates Repository):
#   sudo ./scripts/install.sh
# Aktualisieren:
#   sudo /opt/portrait-studio/scripts/install.sh --update [--ref vX.Y.Z]
#
# Optionen: siehe --help. Getestet auf Debian 13 (trixie, Python 3.13). Braucht Internet (PyPI, GitHub, Modell-Downloads).
set -euo pipefail

# --- Standardwerte (über Optionen oder Umgebungsvariablen PS_INSTALL_* änderbar) ------------------------------
REPO_URL="${PS_INSTALL_REPO:-https://github.com/masty76/portrait-studio.git}"
REF="${PS_INSTALL_REF:-main}"
DIR="${PS_INSTALL_DIR:-/opt/portrait-studio}"
SVC_USER="${PS_INSTALL_USER:-portrait}"
PORT="${PS_INSTALL_PORT:-8000}"
HOST="${PS_INSTALL_HOST:-0.0.0.0}"
ADMIN="${PS_INSTALL_ADMIN:-admin}"
SEG_MODEL="${PS_INSTALL_SEG_MODEL:-auto}"
SERVICE="portrait-studio"
MODE="install"        # install | update
SYSTEM=1              # 0 = --no-system: kein apt/useradd/systemd (Test/Entwicklung, ohne root)
DRY_RUN=0
SKIP_MODELS=0

usage() {
    cat <<EOF
Portrait Studio Installer

Aufruf: install.sh [Optionen]
  --update              vorhandene Installation aktualisieren (Code, Pakete, Modelle, Dienst-Neustart)
  --ref REF             Git-Tag oder Branch (Standard: $REF), z. B. v1.23.0
  --repo URL            Git-Repository (Standard: $REPO_URL)
  --dir PFAD            Installationsverzeichnis (Standard: $DIR)
  --user NAME           Dienstkonto (Standard: $SVC_USER)
  --port PORT           Port des Dienstes (Standard: $PORT)
  --host ADRESSE        Lauschadresse (Standard: $HOST; 127.0.0.1 wenn der Reverse-Proxy auf derselben Maschine läuft)
  --admin NAME          Name des ersten Admin-Kontos (Standard: $ADMIN)
  --seg-model MODELL    auto | isnet-general-use | birefnet-general-lite | modnet (Standard: auto = nach Arbeitsspeicher)
  --skip-models         Modelle nicht laden (werden sonst beim ersten Foto geladen – nicht empfohlen)
  --no-system           ohne root: keine Systempakete, kein Dienstkonto, kein systemd (Test/Entwicklung)
  --dry-run             nur anzeigen, was getan würde
  -h, --help            diese Hilfe
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        --update) MODE="update" ;;
        --ref) REF="$2"; shift ;;
        --repo) REPO_URL="$2"; shift ;;
        --dir) DIR="$2"; shift ;;
        --user) SVC_USER="$2"; shift ;;
        --port) PORT="$2"; shift ;;
        --host) HOST="$2"; shift ;;
        --admin) ADMIN="$2"; shift ;;
        --seg-model) SEG_MODEL="$2"; shift ;;
        --skip-models) SKIP_MODELS=1 ;;
        --no-system) SYSTEM=0 ;;
        --dry-run) DRY_RUN=1 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unbekannte Option: $1 (siehe --help)" >&2; exit 2 ;;
    esac
    shift
done

# --- Hilfsfunktionen ------------------------------------------------------------------------------------------
say()  { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarnung:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mFehler:\033[0m %s\n' "$*" >&2; exit 1; }
run()  { if [ "$DRY_RUN" = 1 ]; then echo "  [dry-run] $*"; else "$@"; fi; }
# Befehl als Dienstkonto ausführen (im Modus --no-system: als aktueller Benutzer)
as_svc() {
    if [ "$SYSTEM" = 1 ] && [ "$(id -un)" != "$SVC_USER" ]; then
        run runuser -u "$SVC_USER" -- env HOME="$DIR" REMBG_HOME="$DIR/models/rembg" "$@"
    else
        run env REMBG_HOME="$DIR/models/rembg" "$@"
    fi
}

case "$PORT" in ''|*[!0-9]*) die "--port muss eine Zahl sein" ;; esac
case "$SEG_MODEL" in auto|isnet-general-use|birefnet-general-lite|modnet) ;; *) die "--seg-model: auto, isnet-general-use, birefnet-general-lite oder modnet" ;; esac
case "$SVC_USER" in *[!a-z0-9_-]*|'') die "--user: nur Kleinbuchstaben, Ziffern, - und _" ;; esac

# --- 1. Vorabprüfung ------------------------------------------------------------------------------------------
say "Vorabprüfung"
if [ "$SYSTEM" = 1 ] && [ "$(id -u)" != 0 ]; then
    die "Bitte als root bzw. mit sudo ausführen (oder --no-system für eine Test-Installation ohne Dienst)."
fi
OS_ID="unbekannt"; OS_VER=""
if [ -r /etc/os-release ]; then . /etc/os-release; OS_ID="${ID:-unbekannt}"; OS_VER="${VERSION_ID:-}"; fi
case "$OS_ID" in
    debian|ubuntu) ;;
    *) [ "$SYSTEM" = 1 ] && die "Nur Debian/Ubuntu werden unterstützt (gefunden: $OS_ID). Empfohlen: Debian 13." ;;
esac
ARCH="$(uname -m)"
case "$ARCH" in x86_64|aarch64) ;; *) die "Architektur $ARCH wird nicht unterstützt (x86_64 oder aarch64 nötig)." ;; esac
MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
CPUS=$(nproc)
[ "$MEM_MB" -lt 3500 ] && die "Zu wenig Arbeitsspeicher: ${MEM_MB} MB (mindestens 4 GB, empfohlen 8 GB)."
[ "$MEM_MB" -lt 7000 ] && warn "${MEM_MB} MB RAM: läuft mit dem leichten Freistellungsmodell, empfohlen sind 8 GB."
PARENT="$(dirname "$DIR")"; while [ ! -d "$PARENT" ]; do PARENT="$(dirname "$PARENT")"; done   # erstes vorhandenes
FREE_GB=$(df -Pk "$PARENT" | awk 'NR==2 {print int($4/1024/1024)}')
[ "$FREE_GB" -lt 6 ] && die "Zu wenig freier Speicherplatz unter $PARENT: ${FREE_GB} GB (mindestens 6 GB, empfohlen 20 GB)."
echo "  System: $OS_ID $OS_VER ($ARCH), ${CPUS} Kerne, ${MEM_MB} MB RAM, ${FREE_GB} GB frei"

if [ "$SEG_MODEL" = auto ]; then
    # BiRefNet-lite braucht bei einer Aufnahme ~6.7 GB; darunter würde die Speicherbremse ohnehin isnet nehmen (ADR-035)
    if [ "$MEM_MB" -ge 11000 ]; then SEG_MODEL="birefnet-general-lite"; else SEG_MODEL="isnet-general-use"; fi
fi
echo "  Freistellungsmodell: $SEG_MODEL"

# --- 2. Systempakete ------------------------------------------------------------------------------------------
if [ "$SYSTEM" = 1 ]; then
    say "Systempakete installieren"
    export DEBIAN_FRONTEND=noninteractive
    run apt-get update -qq
    run apt-get install -y -qq python3 python3-venv python3-pip git curl ca-certificates
    # OpenCV (headless) braucht GLib; Paketname seit Debian 13/Ubuntu 24.04 mit t64-Endung
    run apt-get install -y -qq libglib2.0-0t64 2>/dev/null || run apt-get install -y -qq libglib2.0-0
fi
PY="$(command -v python3 || true)"
[ -n "$PY" ] || die "python3 fehlt."
PYV=$("$PY" -c 'import sys; print(f"{sys.version_info[0]}.{sys.version_info[1]}")')
"$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 13) else 1)' \
    || die "Python $PYV ist zu alt – Portrait Studio braucht Python ≥ 3.13 (Debian 13 oder Ubuntu 26.04)."
echo "  Python $PYV"

# --- 3. Dienstkonto -------------------------------------------------------------------------------------------
if [ "$SYSTEM" = 1 ] && ! id "$SVC_USER" >/dev/null 2>&1; then
    say "Dienstkonto $SVC_USER anlegen"
    run useradd --system --home-dir "$DIR" --no-create-home --shell /usr/sbin/nologin "$SVC_USER"
fi

# --- 4. Quellcode ---------------------------------------------------------------------------------------------
# Wird das Skript aus einem Checkout gestartet (nicht über curl), ist dieser Checkout die Quelle.
SELF_DIR=""
if [ -n "${BASH_SOURCE[0]:-}" ] && [ -f "${BASH_SOURCE[0]}" ]; then
    SELF_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
    [ -f "$SELF_DIR/portrait_studio/api.py" ] || SELF_DIR=""
fi
if [ -d "$DIR/.git" ]; then
    if [ "$MODE" = update ]; then
        say "Quellcode aktualisieren ($REF)"
        # git als Dienstkonto (Eigentümer des Verzeichnisses) – als root meldet git sonst „dubious ownership“
        as_svc git -C "$DIR" fetch --tags --quiet origin
        as_svc git -C "$DIR" checkout --quiet "$REF"
        # Branch: auf den Stand des Remotes; Tag: bleibt fest
        if git -C "$DIR" show-ref --verify --quiet "refs/remotes/origin/$REF" 2>/dev/null; then
            as_svc git -C "$DIR" merge --ff-only --quiet "origin/$REF"
        fi
    else
        echo "  Quellcode vorhanden: $DIR (Aktualisieren mit --update)"
    fi
else
    [ "$MODE" = update ] && die "Keine Installation unter $DIR gefunden (ohne --update installieren)."
    if [ -n "$SELF_DIR" ] && [ "$SELF_DIR" = "$(cd "$DIR" 2>/dev/null && pwd || true)" ]; then
        echo "  Installation direkt im Checkout $DIR"
    else
        SRC="$REPO_URL"; [ -n "$SELF_DIR" ] && [ -d "$SELF_DIR/.git" ] && SRC="$SELF_DIR"
        say "Quellcode holen: $SRC ($REF) -> $DIR"
        run git clone --quiet "$SRC" "$DIR"
        run git -C "$DIR" checkout --quiet "$REF"
        # Aus lokalem Checkout geklont: für spätere Updates auf das öffentliche Repository zeigen
        [ "$SRC" != "$REPO_URL" ] && run git -C "$DIR" remote set-url origin "$REPO_URL"
    fi
fi
[ "$DRY_RUN" = 1 ] || [ -f "$DIR/portrait_studio/api.py" ] || die "Quellcode unvollständig unter $DIR."
run mkdir -p "$DIR/data" "$DIR/models/rembg"
[ "$SYSTEM" = 1 ] && run chown -R "$SVC_USER:$SVC_USER" "$DIR"

# --- 5. Python-Umgebung ---------------------------------------------------------------------------------------
say "Python-Umgebung und Pakete (dauert einige Minuten)"
[ -x "$DIR/.venv/bin/python" ] || as_svc "$PY" -m venv "$DIR/.venv"
as_svc "$DIR/.venv/bin/pip" install --quiet --upgrade pip
as_svc "$DIR/.venv/bin/pip" install --quiet -r "$DIR/requirements.txt"

# --- 6. Konfiguration (.env) ----------------------------------------------------------------------------------
if [ ! -f "$DIR/.env" ]; then
    say "Konfiguration $DIR/.env anlegen"
    if [ "$DRY_RUN" = 0 ]; then
        KEY=$("$DIR/.venv/bin/python" -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
        umask 077
        cat > "$DIR/.env" <<EOF
# Portrait Studio – erzeugt vom Installer am $(date -I). Weitere Einstellungen: portrait_studio/config.py (Präfix PS_)
# Schlüssel für die Verschlüsselung gespeicherter Geheimnisse (SMTP, KI-Key). Sichern! Ohne ihn sind sie unlesbar.
PS_SECRET_KEY=$KEY
# Freistellungsmodell (auto nach RAM gewählt): isnet-general-use (~1.4 GB) oder birefnet-general-lite (~6.7 GB)
PS_SEG_MODEL=$SEG_MODEL
# Optional: OpenAI-Veredelung (besser in den Admin-Einstellungen eintragen)
PS_OPENAI_ENABLED=0
EOF
        umask 022
        [ "$SYSTEM" = 1 ] && chown "$SVC_USER:$SVC_USER" "$DIR/.env"
        chmod 600 "$DIR/.env"
    fi
else
    echo "  $DIR/.env vorhanden – bleibt unverändert"
fi

# --- 7. Modelle -----------------------------------------------------------------------------------------------
if [ "$SKIP_MODELS" = 0 ]; then
    say "Modelle laden (Gesichtserkennung, Landmarken, Freistellung; ~0.5–1 GB)"
    if [ "$DRY_RUN" = 1 ]; then echo "  [dry-run] cd $DIR && bash scripts/fetch-models.sh"
    else (cd "$DIR" && as_svc bash scripts/fetch-models.sh); fi
fi

# --- 8. Erstes Admin-Konto ------------------------------------------------------------------------------------
ADMIN_PW=""
if [ "$DRY_RUN" = 0 ]; then
    N_USERS=$(cd "$DIR" && as_svc "$DIR/.venv/bin/python" -c \
        'from portrait_studio import auth; from portrait_studio.config import settings; c = auth.connect(settings.auth_db); print(len(auth.list_users(c)))')
    if [ "$N_USERS" = 0 ]; then
        say "Admin-Konto $ADMIN anlegen"
        OUT=$(cd "$DIR" && as_svc "$DIR/.venv/bin/python" -m scripts.users add "$ADMIN" --admin)
        ADMIN_PW=$(printf '%s\n' "$OUT" | sed -n 's/.*[Pp]asswort[^:]*: *//p' | tail -1)
        [ -n "$ADMIN_PW" ] || ADMIN_PW="(siehe Ausgabe oben)"; printf '%s\n' "$OUT" | grep -vi passwort || true
    fi
fi

# --- 9. systemd-Dienst ----------------------------------------------------------------------------------------
if [ "$SYSTEM" = 1 ]; then
    say "systemd-Dienst $SERVICE einrichten"
    THREADS=$(( CPUS < 4 ? CPUS : 4 ))
    # Sandbox-Optionen mit eigenen Namensräumen schlagen in unprivilegierten LXC-Containern oft fehl (226/NAMESPACE)
    SANDBOX="PrivateTmp=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes"
    if command -v systemd-detect-virt >/dev/null && systemd-detect-virt --container --quiet; then SANDBOX="# (Container erkannt: Namensraum-Sandbox aus)"; fi
    UNIT="[Unit]
Description=Portrait Studio (FastAPI)
After=network-online.target
Wants=network-online.target

[Service]
User=$SVC_USER
Group=$SVC_USER
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/uvicorn portrait_studio.api:app --host $HOST --port $PORT --workers 1 --no-server-header
Restart=on-failure
RestartSec=5
# ONNX Runtime nutzt sonst alle Kerne des Hosts
Environment=OMP_NUM_THREADS=$THREADS
Environment=REMBG_HOME=$DIR/models/rembg
# Härtung
NoNewPrivileges=yes
ProtectSystem=full
$SANDBOX

[Install]
WantedBy=multi-user.target"
    if [ "$DRY_RUN" = 1 ]; then echo "  [dry-run] /etc/systemd/system/$SERVICE.service:"; echo "$UNIT" | sed 's/^/    /'
    else printf '%s\n' "$UNIT" > "/etc/systemd/system/$SERVICE.service"; fi
    run systemctl daemon-reload
    run systemctl enable --quiet "$SERVICE"
    run systemctl restart "$SERVICE"

    # --- 10. Funktionsprüfung -------------------------------------------------------------------------------
    if [ "$DRY_RUN" = 0 ]; then
        say "Warte auf den Dienst …"
        ok=0
        for _ in $(seq 1 60); do
            if curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then ok=1; break; fi
            sleep 2
        done
        [ "$ok" = 1 ] || die "Dienst antwortet nicht. Log: journalctl -u $SERVICE -n 50"
        APP_VERSION=$(curl -fs "http://127.0.0.1:$PORT/healthz" | "$PY" -c 'import json,sys; print(json.load(sys.stdin).get("version","?"))')
    fi
fi

# --- Zusammenfassung ------------------------------------------------------------------------------------------
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo
say "Fertig${APP_VERSION:+ – Portrait Studio $APP_VERSION}"
if [ "$SYSTEM" = 1 ]; then
    echo "  Adresse:      http://${IP:-<server>}:$PORT  (für Live-Kamera und Internet: HTTPS über Reverse-Proxy)"
else
    echo "  Starten:      cd $DIR && REMBG_HOME=$DIR/models/rembg .venv/bin/uvicorn portrait_studio.api:app --port $PORT"
fi
if [ -n "$ADMIN_PW" ]; then
    echo "  Admin-Konto:  $ADMIN"
    echo "  Passwort:     $ADMIN_PW   <- jetzt notieren, wird nicht gespeichert; nach dem Login ändern und 2FA einrichten"
fi
echo "  Nächste Schritte: docs/INSTALLATION.md (Reverse-Proxy/HTTPS, Firewall) und in der App"
echo "                    Einstellungen -> Allgemein -> Sicherheit (alles grün?)"
