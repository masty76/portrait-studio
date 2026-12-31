# Installation und Betrieb

Diese Anleitung installiert Portrait Studio auf einem eigenen Server (VM, Proxmox-LXC, Mini-PC) und bringt es
sicher ins Netz. Anforderungen an die Hardware: [`HARDWARE.md`](HARDWARE.md). Sicherheit im Detail:
[`SECURITY.md`](SECURITY.md).

## Inhalt
- [Empfohlene Umgebung](#empfohlene-umgebung)
- [Variante A: Installer (empfohlen)](#variante-a-installer-empfohlen)
- [Variante B: Schritt für Schritt aus dem Quellcode](#variante-b-schritt-für-schritt-aus-dem-quellcode)
- [Proxmox-LXC anlegen](#proxmox-lxc-anlegen)
- [HTTPS und Reverse-Proxy](#https-und-reverse-proxy)
- [Firewall](#firewall)
- [Erste Schritte nach der Installation](#erste-schritte-nach-der-installation)
- [Konfiguration](#konfiguration)
- [Aktualisieren](#aktualisieren)
- [Sicherung und Wiederherstellung](#sicherung-und-wiederherstellung)
- [Protokolle und Fehlersuche](#protokolle-und-fehlersuche)
- [Deinstallieren](#deinstallieren)

## Empfohlene Umgebung

- **Debian 13 „trixie“** (minimal, x86_64 oder ARM64) – bringt Python 3.13 mit, auf dem die App entwickelt und
  getestet wird. Ubuntu 26.04 LTS sollte ebenso gehen (Python ≥ 3.13 nötig; ältere Versionen lehnt der Installer ab).
- 4 CPU-Kerne, 8 GB RAM, 20 GB Speicherplatz.
- Ein Reverse-Proxy mit gültigem Zertifikat (Nginx Proxy Manager, nginx, Caddy, Traefik …) für HTTPS.

## Variante A: Installer (empfohlen)

Auf dem frischen System als root:

```bash
curl -fsSL https://raw.githubusercontent.com/masty76/portrait-studio/main/scripts/install.sh | bash
```

oder mit Optionen (Beispiel: feste Version, anderer Port):

```bash
curl -fsSL https://raw.githubusercontent.com/masty76/portrait-studio/main/scripts/install.sh \
  | bash -s -- --ref v1.23.0 --port 8000
```

> **Privates Repository?** Dann funktioniert der `curl`-Aufruf ohne Anmeldung nicht. Repository selbst klonen
> (mit Deploy-Key oder Token) und den Installer aus dem Checkout starten:
> `git clone <repo-url> /opt/portrait-studio && sudo /opt/portrait-studio/scripts/install.sh`

Der Installer
1. prüft System, Architektur, RAM (≥ 4 GB), Speicherplatz (≥ 6 GB) und Python (≥ 3.13),
2. installiert die Systempakete (`python3-venv`, `git`, `curl`, GLib für OpenCV),
3. legt das Dienstkonto `portrait` an (ohne Login-Shell),
4. holt den Quellcode nach `/opt/portrait-studio`,
5. richtet die Python-Umgebung ein (`.venv`, Pakete aus `requirements.txt`),
6. erzeugt `.env` mit einem neuen Schlüssel `PS_SECRET_KEY` (Rechte 600) und wählt das Freistellungsmodell nach RAM,
7. lädt die Modelle (YuNet, ADNet, isnet bzw. BiRefNet-lite; ~0.2–0.4 GB),
8. legt das erste Admin-Konto an und **zeigt das Passwort einmal an**,
9. richtet den systemd-Dienst `portrait-studio` ein (gehärtet; in Containern ohne Namensraum-Sandbox), startet
   ihn und wartet, bis er antwortet.

Optionen (`install.sh --help`):

| Option | Bedeutung | Standard |
|---|---|---|
| `--ref` | Git-Tag oder Branch | `main` |
| `--repo` | Git-Repository | GitHub-Repository des Projekts |
| `--dir` | Installationsverzeichnis | `/opt/portrait-studio` |
| `--user` | Dienstkonto | `portrait` |
| `--port` / `--host` | Port und Lauschadresse | `8000` / `0.0.0.0` (`127.0.0.1`, wenn der Proxy auf derselben Maschine läuft) |
| `--admin` | Name des ersten Admin-Kontos | `admin` |
| `--seg-model` | `auto`, `isnet-general-use`, `birefnet-general-lite`, `modnet` (ab 1.32, ~0.8 GB, für sehr kleine Server) | `auto` (ab ~11 GB RAM BiRefNet-lite) |
| `--update` | vorhandene Installation aktualisieren | – |
| `--skip-models` | Modelle nicht vorab laden | – |
| `--no-system` | ohne root: keine Systempakete, kein Dienstkonto, kein systemd (Test/Entwicklung) | – |
| `--dry-run` | nur anzeigen, was passieren würde | – |

Erneutes Ausführen ist gefahrlos: vorhandene Daten (`data/`), `.env` und Konten bleiben erhalten.

## Variante B: Schritt für Schritt aus dem Quellcode

```bash
# 1. Systempakete (Debian 13)
sudo apt update
sudo apt install -y python3 python3-venv python3-pip git curl ca-certificates libglib2.0-0t64

# 2. Dienstkonto und Quellcode
sudo useradd --system --home-dir /opt/portrait-studio --no-create-home --shell /usr/sbin/nologin portrait
sudo git clone https://github.com/masty76/portrait-studio.git /opt/portrait-studio
sudo git -C /opt/portrait-studio checkout v1.23.0        # oder main
sudo mkdir -p /opt/portrait-studio/data /opt/portrait-studio/models/rembg
sudo chown -R portrait:portrait /opt/portrait-studio

# 3. Ab hier als Dienstkonto
sudo -u portrait -H bash
cd /opt/portrait-studio
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# 4. Konfiguration
cp .env.example .env && chmod 600 .env
.venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
#    -> Ausgabe als PS_SECRET_KEY=... in .env eintragen; bei 8 GB RAM zusätzlich: PS_SEG_MODEL=isnet-general-use

# 5. Modelle (Download nach models/, ~0.2–0.4 GB)
REMBG_HOME=/opt/portrait-studio/models/rembg scripts/fetch-models.sh

# 6. Erstes Admin-Konto (Passwort wird einmal angezeigt)
.venv/bin/python -m scripts.users add admin --admin
exit

# 7. Dienst
sudo cp deploy/portrait-studio.service /etc/systemd/system/
#    Datei anpassen: User=portrait, Environment=REMBG_HOME=/opt/portrait-studio/models/rembg
sudo systemctl daemon-reload && sudo systemctl enable --now portrait-studio
curl -s http://127.0.0.1:8000/healthz
```

Für eine Entwicklungsinstallation ohne systemd reicht nach Schritt 6:
`REMBG_HOME=$PWD/models/rembg .venv/bin/uvicorn portrait_studio.api:app --reload --port 8000`.

## Proxmox-LXC anlegen

Beispiel auf dem Proxmox-Host (Vorlage und Speicher an die eigene Umgebung anpassen):

```bash
pveam update && pveam download local debian-13-standard_13.1-2_amd64.tar.zst
pct create 120 local:vztmpl/debian-13-standard_13.1-2_amd64.tar.zst \
  --hostname portrait-studio --cores 4 --memory 8192 --swap 0 \
  --rootfs local-zfs:32 --net0 name=eth0,bridge=vmbr0,ip=dhcp \
  --unprivileged 1 --features nesting=1 --onboot 1
pct start 120
pct exec 120 -- bash -c "apt update && apt install -y curl && \
  curl -fsSL https://raw.githubusercontent.com/masty76/portrait-studio/main/scripts/install.sh | bash"
```

Den genauen Namen der Debian-13-Vorlage zeigt `pveam available | grep debian-13`.

## HTTPS und Reverse-Proxy

Der Dienst spricht selbst nur HTTP. Für Internet-Zugriff und die Live-Kamera braucht es HTTPS über einen
Reverse-Proxy. Danach in der App unter **Einstellungen → Allgemein**:
- **Externe Adresse** = `https://portrait.example.org` (für Links in Mails/WhatsApp),
- **Vertrauenswürdige Reverse-Proxys** = IP des Proxys. Nur von dort übernimmt die App `X-Forwarded-For/-Proto`
  (echte Besucher-IP für Rate-Limits und Sperren, `Secure`-Cookies). Erkennt die App Proxy-Anfragen von einer
  nicht eingetragenen Adresse, schlägt sie diese zur Übernahme vor.

**Nginx Proxy Manager:** Proxy Host anlegen (Ziel `http://<server>:8000`), SSL-Zertifikat (Let's Encrypt),
„Force SSL“, „HTTP/2“, „HSTS“, „Block Common Exploits“ einschalten. Unter *Advanced*:

```nginx
client_max_body_size 30m;
proxy_read_timeout 120s;
location ~ /\.(?!well-known) { deny all; }
```

**nginx:**

```nginx
server {
    listen 443 ssl http2;
    server_name portrait.example.org;
    ssl_certificate     /etc/letsencrypt/live/portrait.example.org/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/portrait.example.org/privkey.pem;
    client_max_body_size 30m;
    location ~ /\.(?!well-known) { deny all; }
    location / {
        proxy_pass http://192.0.2.10:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}
```

**Caddy:**

```
portrait.example.org {
    request_body { max_size 30MB }
    reverse_proxy 192.0.2.10:8000
}
```

Weitere Härtung am Proxy (Login-Rate-Limit, Verwaltung nur intern, fail2ban/CrowdSec): [`SECURITY.md`](SECURITY.md).

## Firewall

Grundregel: Aus dem Internet ist **nur der Reverse-Proxy** erreichbar. Der Dienst selbst (Port 8000) nimmt
Verbindungen nur vom Proxy an – sonst ließe sich der Proxy mit seinen Schutzfunktionen (HTTPS, Rate-Limits,
Zugriffslisten) umgehen, und die App sähe falsche Besucher-IPs.

### Eingehend

| Wo | Port | Von | Wofür | Pflicht |
|---|---|---|---|---|
| Reverse-Proxy | 443/TCP | Internet bzw. Nutzer | HTTPS zur App | ja |
| Reverse-Proxy | 80/TCP | Internet | Let's-Encrypt-Prüfung (HTTP-01) und Umleitung auf HTTPS; entfällt bei DNS-01 oder eigenem Zertifikat | meist |
| Portrait-Studio-Server | 8000/TCP (bzw. `--port`) | **nur** IP des Reverse-Proxys (ggf. Admin-Netz) | App (HTTP) | ja |
| Portrait-Studio-Server | 22/TCP | nur Admin-Netz/VPN | SSH-Wartung | nach Bedarf |

Alles andere eingehend verwerfen. Läuft der Proxy auf demselben Server, den Dienst mit `--host 127.0.0.1`
installieren; dann ist Port 8000 von außen gar nicht erreichbar.

### Ausgehend (vom Portrait-Studio-Server)

Nur nötig, wenn ausgehender Verkehr gefiltert wird. Bei SMTP, Anbindungen und lokaler KI gilt der Port, der in
den Einstellungen eingetragen ist; die Tabelle nennt die üblichen Werte.

| Port | Ziel | Wofür | Wann |
|---|---|---|---|
| 53/UDP+TCP | DNS-Server | Namensauflösung | immer |
| 123/UDP | NTP-Server | genaue Uhrzeit – **wichtig für 2FA-Codes** (TOTP) und Ablaufzeiten | immer |
| 443/TCP | Debian-Spiegel, pypi.org, files.pythonhosted.org, github.com, raw.githubusercontent.com, objects.githubusercontent.com, release-assets.githubusercontent.com, resources.eulisa.europa.eu | Installation, Updates, Modell-Downloads | Installation/Update |
| 80/TCP | Debian-Spiegel (falls nicht per HTTPS) | Systempakete | Installation/Update |
| 443/TCP | api.openai.com | KI-Veredelung | nur wenn eingeschaltet |
| 587/TCP (STARTTLS) oder 465/TCP (SSL) | SMTP-Server | Einladungen, Erinnerungen, Sicherheitsalarme | wenn E-Mail eingerichtet (Standard 587) |
| 445/TCP | Dateiserver | Anbindung SMB | nur wenn eingerichtet |
| 22/TCP | SFTP-Server | Anbindung SFTP | nur wenn eingerichtet |
| 443/TCP (bzw. 80) | WebDAV-Server, Webhook-Ziel | Anbindungen WebDAV/Webhook | nur wenn eingerichtet |
| 8188/TCP | eigener GPU-Rechner mit ComfyUI | lokale KI-Veredelung | nur wenn eingerichtet |

Fremdsysteme, die Portraits **abholen** (Lese-API, öffentliche Bild-URLs), kommen wie Nutzer über den
Reverse-Proxy (443) und brauchen keine eigene Freigabe.

### Beispiel nftables (Server ohne eigenen Proxy)

```nft
table inet portrait {
  chain input {
    type filter hook input priority 0; policy drop;
    ct state established,related accept
    iif lo accept
    ip saddr 192.0.2.15 tcp dport 8000 accept      # Reverse-Proxy
    ip saddr 198.51.100.0/24 tcp dport 22 accept   # Admin-Netz (anpassen)
    icmp type echo-request accept
  }
}
```

Auf Proxmox dasselbe über die Firewall der VM bzw. des Containers (Regel „IN ACCEPT, Quelle Proxy-IP,
Port 8000“, Eingangsrichtlinie DROP).

## Erste Schritte nach der Installation

1. Mit dem angezeigten Admin-Passwort anmelden, unter **Profil** das Passwort ändern und die
   **Zwei-Faktor-Anmeldung** einrichten.
2. **Einstellungen → Allgemein:** externe Adresse, Reverse-Proxy, 2FA-Pflicht für Admins; der Abschnitt
   **Sicherheit** zeigt, was noch fehlt (alles grün?).
3. **E-Mail & Nachrichten:** SMTP für Einladungen, Erinnerungen und Sicherheitsalarme.
4. Optional **KI & Verbrauch:** OpenAI-Schlüssel bzw. lokales ComfyUI.
5. **Hintergründe**, **Ausgabe & Druck** (Ausgabeprofile), **Fotoprüfung** nach Bedarf anpassen.
6. **Benutzer** anlegen (Rollen admin/editor/viewer, Bereiche), **Verzeichnis** importieren (CSV/Excel).

Bedienung: [`BENUTZERHANDBUCH.md`](BENUTZERHANDBUCH.md).

## Konfiguration

Fast alles wird in der Oberfläche eingestellt (gespeichert in der Datenbank, Geheimnisse verschlüsselt).
Technische Grundeinstellungen stehen in `.env` bzw. als Umgebungsvariablen mit Präfix `PS_`
(vollständige Liste mit Kommentaren: `portrait_studio/config.py`). Die wichtigsten:

| Variable | Bedeutung | Standard |
|---|---|---|
| `PS_SECRET_KEY` | Fernet-Schlüssel für gespeicherte Geheimnisse (SMTP-Passwort, KI-Schlüssel, 2FA). **Sichern!** | – (Installer erzeugt ihn) |
| `PS_SEG_MODEL` | Freistellungsmodell | `birefnet-general-lite` (Installer: nach RAM) |
| `PS_HEAVY_MIN_FREE_MB` | Speicherbremse: darunter isnet statt BiRefNet | `8000` |
| `PS_TRUSTED_PROXIES` | Proxy-IPs (Rückfall, wenn in der Oberfläche leer) | `127.0.0.1` |
| `PS_SESSION_HOURS` | Sitzungsdauer (höchstens, ab Anmeldung) | `12` |
| `PS_SESSION_IDLE_HOURS` | Abmeldung nach so vielen Stunden ohne Benutzung (0 = aus; ab 1.32) | `8` |
| `PS_MAX_UPLOAD_MB` / `PS_MAX_INPUT_MEGAPIXELS` | Upload-Grenzen | `25` / `64` |
| `PS_RETENTION_HOURS` | Aufbewahrung von Einladungs-Entwürfen | `72` |
| `PS_PORTRAIT_RETENTION_DAYS` | automatische Löschung von Portraits (0 = bis zum Austritt) | `0` |
| `PS_INVITE_DAYS` | Gültigkeit eines Einladungslinks | `14` |
| `PS_SEC_ALERT_SCORE` / `PS_SEC_BAN_SCORE` / `PS_SEC_BAN_MINUTES` | Angriffserkennung | `30` / `60` / `30` |
| `PS_OPENAI_ENABLED`, `OPENAI_API_KEY` | Rückfall für die KI (besser in der Oberfläche) | aus |
| `PS_DATA_DIR`, `PS_MODELS_DIR` | Ablageorte | `data/`, `models/` |

Außerdem im systemd-Dienst: `OMP_NUM_THREADS` (Rechenkerne für ONNX, höchstens 4) und `REMBG_HOME`
(Ablage der Freistellungsmodelle). Nach Änderungen: `sudo systemctl restart portrait-studio`.

## Aktualisieren

```bash
sudo /opt/portrait-studio/scripts/install.sh --update              # auf den neuesten Stand von main
sudo /opt/portrait-studio/scripts/install.sh --update --ref v1.24.0  # auf eine bestimmte Version
```

Das holt den Code, aktualisiert Pakete und Modelle und startet den Dienst neu. Vorher eine Sicherung machen und
die Änderungen in [`CHANGELOG.md`](../CHANGELOG.md) lesen. Datenbankänderungen spielt die App beim Start selbst ein.

## Sicherung und Wiederherstellung

Zu sichern sind **`data/`** (Datenbank, Portraits, Hintergründe) und **`.env`** (wegen `PS_SECRET_KEY` – ohne
ihn sind gespeicherte Geheimnisse und 2FA-Einrichtungen unbrauchbar). `models/` und `.venv/` lassen sich neu laden.

```bash
# konsistente Sicherung der Datenbank im laufenden Betrieb + Fotos
sudo -u portrait sqlite3 /opt/portrait-studio/data/portrait.db ".backup '/opt/portrait-studio/data/backup.db'"
sudo tar -czf portrait-backup-$(date +%F).tar.gz -C /opt/portrait-studio data .env --exclude data/cache
```

(`sqlite3` ggf. mit `apt install sqlite3` nachinstallieren.) Die Sicherung enthält Personendaten – verschlüsselt
und getrennt vom Server aufbewahren. Wiederherstellen: Dienst stoppen, `data/` und `.env` zurückspielen
(`backup.db` als `portrait.db`), Rechte auf das Dienstkonto setzen, Dienst starten.

## Protokolle und Fehlersuche

| Problem | Lösung |
|---|---|
| Dienst startet nicht | `journalctl -u portrait-studio -n 100`; häufig: fehlende Modelle (`scripts/fetch-models.sh`), Rechte auf `data/` |
| Live-Kamera fehlt | nur über HTTPS (oder `localhost`) verfügbar |
| Upload „zu groß“ | Grenzen 25 MB / 64 MP; am Proxy `client_max_body_size 30m` |
| Alle Nutzer haben dieselbe IP im Audit-Log | Reverse-Proxy unter Einstellungen → Allgemein eintragen |
| „Zugriff vorübergehend gesperrt“ | Angriffserkennung; Admin entsperrt unter Einstellungen → Allgemein → Sicherheit |
| BiRefNet eingestellt, isnet rechnet | Speicherbremse: zu wenig freier RAM (Anzeige in Einstellungen → Fotoprüfung) |
| Passwort/2FA verloren | anderer Admin setzt zurück (Benutzer), sonst als Dienstkonto: Passwort `.venv/bin/python -m scripts.users passwd <name>`, Zwei-Faktor `.venv/bin/python -m scripts.users reset-2fa <name>` (danach im Profil neu einrichten) |

Gesundheitscheck für Monitoring: `GET /healthz` (Version, eingestelltes und tatsächlich genutztes Modell).
Sicherheitsereignisse im Journal haben die Form `SECURITY action=… ip=…`.

## Deinstallieren

```bash
sudo systemctl disable --now portrait-studio
sudo rm /etc/systemd/system/portrait-studio.service && sudo systemctl daemon-reload
sudo rm -rf /opt/portrait-studio        # löscht auch alle Portraits und die Datenbank!
sudo userdel portrait
```
