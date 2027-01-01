# Sicherheit – Betrieb aus dem Internet

Stand: v1.23.0 (SP-95, 2026-12-23). Beispieladressen: Dienst 192.0.2.10:8000, Proxy 192.0.2.15. Ziel: Die App selbst folgt gängigen Regeln für sichere Web-Apps
(OWASP ASVS / Top 10). Firewall und Reverse-Proxy (NPM) sind eine **zusätzliche** Schicht und kein Ersatz.

## Was die App selbst tut

| Bereich | Schutz | Wo |
|---|---|---|
| Passwörter | scrypt (speicherhart), Mindestlänge 10, Sperrliste verbreiteter Passwörter, Benutzername nicht im Passwort (nur für neue Passwörter) | `auth.py`, `security.password_problem` |
| Login | Rate-Limit je Benutzer (5) und IP (20) in 15 min, gleiche Antwortzeit bei unbekanntem Benutzer, 2FA (TOTP + Wiederherstellungscodes oder Passkey), 2FA-Pflicht für Admins einstellbar; Passkeys (WebAuthn, Benutzerverifikation Pflicht, Challenge einmalig, Origin/RP-ID geprüft, nur öffentlicher Schlüssel gespeichert; Hinzufügen nur mit Passwort; Mail an Konto und Admins bei jeder Änderung, ab 1.32) | `api.py /api/login`, `totp.py`, `passkeys.py` |
| Sitzung | Zufalls-Token (nur gehasht gespeichert), Cookie `HttpOnly`, `SameSite=Lax`, `Secure` über HTTPS, Ablauf 12 h und nach 8 h ohne Benutzung (`PS_SESSION_IDLE_HOURS`, ab 1.32), Passwortwechsel beendet andere Sitzungen | `auth.py` |
| CSRF | SameSite-Cookie + Ablehnung schreibender Anfragen mit fremdem `Origin` oder `Sec-Fetch-Site: cross-site` | `api.py` Middleware |
| XSS | Oberfläche setzt Texte nur per `textContent` (kein `innerHTML`); **Content-Security-Policy** ohne `unsafe-inline` für Skripte (Inline-Skript je Seite per SHA-256-Hash erlaubt); **Trusted Types** erzwungen, keine Policy erlaubt (ab 1.32) | `security.csp_header` |
| Clickjacking | `frame-ancestors 'none'` + `X-Frame-Options: DENY` | `security.security_headers` |
| Weitere Kopfzeilen | `nosniff`, `Referrer-Policy: same-origin`, `Permissions-Policy` (nur Kamera, eigene Seite), `COOP`, HSTS über HTTPS, `Cross-Origin-Resource-Policy: same-origin` für alle `/api/`-Antworten (öffentliche Bild-URLs `/p/…`: `cross-origin`, zum Einbetten; ab 1.32) | dto. |
| SQL-Injection | ausschließlich Parameter (`?`); dynamische Teile nur aus festen Spaltenlisten | alle Module |
| Pfade | Dateinamen nur über DB-IDs (alphanumerisch) bzw. feste Listen, Downloads mit sicherem `Content-Disposition` | `api.py` |
| Uploads | Größe (Body-Grenze vor dem Lesen: Dateien 27 MB, sonst 2 MB), nur Fotoformate (JPEG/PNG/WebP/HEIC/AVIF), Pixelgrenze 64 MP vor dem Dekodieren (Pixelbombe), JPEG verkleinert dekodiert | `security.BodyLimit`, `pipeline/io.py` |
| Angriffserkennung | Punkte je IP in 10 min: Scanner-Pfade (`/.env`, `/wp-login.php`, `../` …), falsche Logins/2FA-Codes, ungültige Einladungs-Token, fremde Herkunft, 429/413. Ab 30 Punkten Alarm (Log, Audit, Mail an Admins höchstens alle 30 min), ab 60 Punkten **IP 30 min gesperrt** (403). Proxys/Loopback werden nie gesperrt | `security.Monitor` |
| Geheimnisse | nur in `.env` bzw. verschlüsselt in der DB (Fernet, `PS_SECRET_KEY`), nie in Logs/Doku/Git | ADR-011 |
| Einladungslinks | Token im URL-Fragment (nie in Logs/Referer), nur gehasht gespeichert, einmalig, Ablauf, Rate-Limits je Link und IP | `invites.py` |
| API-Doku | `/docs` und `/openapi.json` abgeschaltet | `api.py` |
| Audit | Anmeldungen, Fehlversuche, Admin-Aktionen, Sicherheitsalarme | `audit.py`, Seite Audit |

**Sicherheits-Check:** Einstellungen → Allgemein → „Sicherheit“ zeigt als Ampel, was noch fehlt (HTTPS, Proxy,
2FA-Pflicht, Admins ohne 2FA, Alarm-Mails, Schlüssel), dazu gesperrte IPs (entsperrbar) und Alarme der letzten 7 Tage.

## Checkliste vor dem Freischalten
1. **Einstellungen → Sicherheit: alles grün.** Insbesondere 2FA-Pflicht für Admins einschalten und nicht benötigte
   Admin-Konten zu Editor/inaktiv machen.
2. **Port 8000 nur vom Proxy erreichbar.** Firewall des Servers (z. B. Proxmox-Firewall der VM/des Containers): eingehend TCP 8000 nur von der NPM-IP
   (z. B. 192.0.2.15) und ggf. dem Admin-Netz; alles andere verwerfen. Sonst umgeht jemand im LAN den Proxy.
   Alle ein- und ausgehenden Ports: [`INSTALLATION.md` → Firewall](INSTALLATION.md#firewall).
3. **NPM (Proxy Host portrait.example.org):** „Force SSL“, „HTTP/2“, „HSTS“ an; „Block Common Exploits“ an.
   Unter *Advanced* (Custom Nginx Configuration):
   ```nginx
   client_max_body_size 30m;                 # passend zur App (25 MB + Formular)
   proxy_read_timeout 120s;                  # KI-Veredelung kann bis ~60 s dauern
   location ~ /\.(?!well-known) { deny all; }   # .env, .git … gar nicht erst durchlassen
   ```
   Optional Rate-Limit für den Login (in NPM unter `/data/nginx/custom/http_top.conf`):
   ```nginx
   limit_req_zone $binary_remote_addr zone=ps_login:10m rate=10r/m;
   ```
   und im Proxy Host: `location = /api/login { limit_req zone=ps_login burst=5 nodelay; proxy_pass http://192.0.2.10:8000; include conf.d/include/proxy.conf; }`
4. **Optional: Verwaltung nur intern.** Wird die Verwaltung nur im Büro/VPN gebraucht, im NPM für die Pfade
   `/api/admin`, `/settings.html`, `/admin.html`, `/audit.html` eine Access List (nur LAN/VPN) setzen.
   Einladungen (`/e`, `/api/invite`), Self-Service (`/neu`) und öffentliche Bild-URLs (`/p/`) müssen offen bleiben.
5. **Updates:** Debian `unattended-upgrades`; Python-Pakete monatlich mit `scripts/audit-deps.sh` prüfen.
6. **Backups** von `data/portrait.db` und `data/jobs/` verschlüsselt außerhalb des Containers.

## fail2ban / CrowdSec
Hinter NPM sieht der Container nur die Proxy-IP – eine Firewall-Sperre **im Container** würde alle treffen.
Deshalb sperrt die App selbst (anhand der echten Besucher-IP aus `X-Forwarded-For` des eingetragenen Proxys).
Wer zusätzlich auf Netzebene sperren will, macht das **auf dem NPM-Host** (fail2ban oder CrowdSec auf den
NPM-Access-Logs). Die App-Zeilen im Journal (`journalctl -u portrait-studio`) haben einen festen Aufbau:
```
SECURITY action=ban ip=203.0.113.9 score=60 event=probe path=/.env
```
fail2ban-Filter (z. B. bei Log-Weiterleitung zum Proxy-Host): `failregex = SECURITY action=ban ip=<HOST>`

## Sicherheitslücken melden
Bitte **nicht** als öffentliches Issue, sondern privat über GitHub: *Security → Report a vulnerability*
(Security Advisory) des Repositorys. Gemeldete Lücken werden bevorzugt behandelt; Sicherheitsfixes werden – anders
als normale Änderungen (höchstens ein Release-Push pro Tag) – sofort veröffentlicht und im CHANGELOG unter
„Sicherheit“ genannt.

## Bekannte Funde (pip-audit)
| Datum | Paket | ID | Bewertung |
|---|---|---|---|
| 2026-12-23 | pillow 13.0.0 | CVE-2026-137940 (GHSA-rr9w-vmjp-9cg9) | Absturz über ImageMath-Division mit präparierter TIFF. App nutzt kein ImageMath und nimmt seit v1.23.0 kein TIFF mehr an -> nicht ausnutzbar. Noch kein Fix-Release; bei Erscheinen aktualisieren. |

## Grenzen
- Sperren liegen im Speicher (Neustart leert sie); verteilte Angriffe von vielen IPs erkennt erst der Proxy.
- `Server: uvicorn`-Kopfzeile kommt vom Server selbst (NPM ersetzt sie nach außen). Im LAN optional
  `--no-server-header` in der systemd-Unit (root).
- SSRF über Anbindungen/Webhooks ist nur für Admins möglich (Ziel-URLs werden von Admins eingetragen).
