<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/wordmark-dark.webp">
    <img alt="Portrait Studio" src="docs/assets/wordmark-light.webp" width="440">
  </picture>
</p>

# Portrait Studio

**Aus Handyfotos werden einheitliche Portraits** – gleicher Bildausschnitt, gerade ausgerichtet, ausgeglichene
Belichtung und Farbe, identischer Hintergrund. Für Teamseiten, Ausweise, Intranet, CRM und andere Systeme.
Selbst gehostet, Bildverarbeitung lokal auf der CPU, KI-Veredelung nur optional.

*English summary:* Portrait Studio is a self-hosted web app that turns smartphone photos into consistent
staff portraits (same framing, levelled eyes, normalised exposure and white balance, identical background).
People take their own photo via a one-time invitation link; the app checks quality (sharpness, light, pose,
closed eyes) with concrete tips, cuts out the person with local ONNX models and renders any output format on
demand. Skin tone is never "normalised". Generative AI is optional and always labelled. UI and docs are in German.

| | |
|---|---|
| **Version** | siehe [`CHANGELOG.md`](CHANGELOG.md) (Semantic Versioning, Tags `vX.Y.Z`) |
| **Stack** | Python 3.13, FastAPI, SQLite, OpenCV (YuNet), ONNX Runtime/rembg, Vanilla JS |
| **Betrieb** | Debian 13, 4 Kerne, 8 GB RAM, hinter einem HTTPS-Reverse-Proxy |
| **Installation** | `curl -fsSL https://raw.githubusercontent.com/masty76/portrait-studio/main/scripts/install.sh \| sudo bash` |

## Inhalt
- [Was die App kann](#was-die-app-kann)
- [Grundsätze](#grundsätze)
- [Schnellstart](#schnellstart)
- [Systemanforderungen](#systemanforderungen)
- [Dokumentation](#dokumentation)
- [Qualitätssicherung](#qualitätssicherung)
- [Entwicklung](#entwicklung)
- [Lizenz](#lizenz)

## Was die App kann

**Aufnehmen**
- Im Studio per Kamera, Live-Kamera mit Führung (Rahmen, Abstand, Licht) oder Datei – oder durch die Person selbst
  über einen **Einladungslink** (ohne Konto, per E-Mail, WhatsApp oder Link) mit Erinnerungen und Einwilligung.
- **Self-Service:** Personen fordern mit Nummer und Namen selbst einen neuen Link an.
- **Fotoprüfung mit konkreten Tipps:** Abstand, Ausschnitt, Gegenlicht, zu dunkel/hell, Kopfhaltung, Unschärfe,
  geschlossene Augen. Bei Ablehnung steht die Hauptursache mit Handlungsanweisung zuerst. Schon im Browser läuft
  eine Vorprüfung.

**Vereinheitlichen**
- Gesicht finden, Person freistellen (isnet oder BiRefNet-lite), Augenlinie waagrecht, fester Rahmen,
  Weißabgleich und Belichtung **ohne den Hautton anzugleichen**, Hintergrund nach Wahl.
- Gespeichert wird nur der **Master**. Formate (4:5, 1:1, 2:3 …), Größen, DPI, Hintergrund, Retusche und
  Dateigröße entstehen beim Abruf über **Ausgabeprofile**. Ein neuer Firmenhintergrund gilt sofort für alle.
- Optional **KI-Veredelung** (OpenAI oder lokales ComfyUI) und Kleidungsstile – nur auf ausdrücklichen Wunsch,
  ohne Namen übermittelt, in Galerie und Datei (IPTC/XMP) gekennzeichnet.

**Verwalten und verteilen**
- **Verzeichnis** der Personen (Import CSV/Excel, Bestandsfotos per ZIP), Gruppen und Bereiche, Freigabe,
  „Foto veraltet“, Austritt mit Nachfrist und automatischer Löschung, Verzicht mit neutralem Avatar.
- **Export** einzeln, „nur neue“ oder alle; **Druckbögen** als PDF; **Anbindungen** an SMB, SFTP, WebDAV,
  Webhooks, lokale Ordner; Lese-API mit Tokens und signierte öffentliche Bild-URLs.
- Rollen (Admin, Bearbeitung, Ansicht) mit Bereichen, Zwei-Faktor-Anmeldung, Audit-Log, Datenauskunft.

## Grundsätze

- **Hautton wird nie normalisiert.** Vereinheitlicht werden Ausschnitt, Belichtung (begrenzt), Weißabgleich und
  Hintergrund. Jede Prüfung und Normalisierung ist mit Fairness-Tests über Hautton-Gruppen abgesichert.
- **Keine Identitätsveränderung** durch generative KI ohne ausdrückliche Option; KI-Bilder sind gekennzeichnet
  (EU AI Act Art. 50).
- **Datenschutz durch lokalen Betrieb:** Portraits sind besonders sensible Personendaten (DSG Schweiz, DSGVO,
  Recht am eigenen Bild). Portrait Studio läuft **komplett auf eigener Hardware** – Gesichtserkennung, Freistellung
  und Prüfung lokal auf der CPU, ohne Cloud-Zwang, Hersteller-Konto oder Telemetrie. Fotos verlassen das eigene
  Netz nicht, solange die optionale Cloud-KI aus ist (Werkseinstellung). Nur der Master wird gespeichert; Fristen und
  Löschung sind eingebaut; an KI-Dienste gehen nie Namen.
- **Die Person entscheidet selbst:** Sie sieht ihr fertiges Portrait vor der Abgabe, wird über Zwecke und
  KI-Bearbeitung informiert, willigt nachweisbar ein – oder verzichtet („Ich möchte kein Foto“, Avatar).
  Details und Checkliste für Betreiber: [`docs/DATENSCHUTZ.md`](docs/DATENSCHUTZ.md).
- **Sicher im Internet:** Content-Security-Policy, Rate-Limits, 2FA, Angriffserkennung mit IP-Sperre,
  Body-/Pixelgrenzen, Sicherheits-Check in der Oberfläche ([`docs/SECURITY.md`](docs/SECURITY.md)).

## Schnellstart

Auf einem frischen **Debian 13** (VM, Proxmox-LXC oder Server) als root:

```bash
curl -fsSL https://raw.githubusercontent.com/masty76/portrait-studio/main/scripts/install.sh | bash
```

Der Installer richtet Pakete, Dienstkonto, Python-Umgebung, Modelle, Schlüssel, das erste Admin-Konto und den
systemd-Dienst ein und zeigt am Ende Adresse und Admin-Passwort. Danach einen HTTPS-Reverse-Proxy davor setzen
und unter *Einstellungen → Allgemein → Sicherheit* prüfen, dass alles grün ist.
Alle Optionen, Installation von Hand, Proxmox, Reverse-Proxy, **Firewall-Ports**, Updates und Backups:
[`docs/INSTALLATION.md`](docs/INSTALLATION.md).

## Systemanforderungen

| | Minimum | Empfohlen |
|---|---|---|
| CPU | 2 Kerne (x86_64/ARM64) | 4 Kerne |
| RAM | 4 GB | 8 GB (12 GB+ für BiRefNet-lite) |
| Speicher | 6 GB | 20 GB + ~4–5 MB je Portrait |
| System | Debian 13 / Ubuntu 26.04 (Python ≥ 3.13) | Debian 13 |
| Zeit je Foto | – | ~1.7 s (isnet), ~6–7 s (BiRefNet-lite) |

Keine GPU nötig. Details und Messwerte: [`docs/HARDWARE.md`](docs/HARDWARE.md).

## Dokumentation

| Dokument | Inhalt |
|---|---|
| [Benutzerhandbuch](docs/BENUTZERHANDBUCH.md) | Bedienung aller Seiten, Abläufe, Einstellungen, Hinweise für Fotografierte, FAQ |
| [Installation und Betrieb](docs/INSTALLATION.md) | Installer, manuelle Installation, Proxmox, HTTPS, Firewall, Konfiguration, Update, Backup |
| [Hardware](docs/HARDWARE.md) | CPU, RAM, Speicherplatz, Netzwerk, Virtualisierung, Browser |
| [Architektur](docs/ARCHITEKTUR.md) | Komponenten, Pipeline, Master/Versionen, Datenmodell, Abläufe, Code-Struktur |
| [Anforderungen](docs/SPEC.md) | alle Anforderungen mit Umsetzungsstand je Version |
| [Entscheidungen](docs/DECISIONS.md) | Architektur-Entscheidungen (ADR) mit Kontext und Begründung |
| [Sicherheit](docs/SECURITY.md) | Schutzmaßnahmen, Checkliste vor dem Freischalten, fail2ban, bekannte Funde |
| [Tests](docs/TESTS.md) | Teststrategie, Fairness-Tests, Testkorpus, Katalog aller Tests |
| [Vision](docs/VISION.md) | Problem, Vorbild, Kernablauf, Nicht-Ziele |
| [Lokale KI](docs/LOKALE-KI.md) | Veredelung über ein eigenes ComfyUI statt OpenAI |
| [Lizenzen Dritter](THIRD_PARTY.md) | Bibliotheken, Modelle, Testbilder |
| [Änderungen](CHANGELOG.md) | was sich je Version geändert hat |
| [Datenschutz](docs/DATENSCHUTZ.md) | Rechtlicher Rahmen (DSG, DSGVO, Recht am eigenen Bild, AI Act), Vorteil des lokalen Betriebs, Checkliste für Betreiber |
| [Grundsätze](docs/GRUNDSAETZE.md) | Ethik-, Datenschutz- und Qualitätsregeln (z. B. Hautton wird nie angeglichen) |

## Qualitätssicherung

`scripts/run-tests.sh` prüft vor jedem Commit Lint, Unit-, API- und Browser-Logik-Tests sowie Qualitätsmetriken
am frei lizenzierten Testkorpus, inklusive **Hautton-Fairness-Tests**; `--all` zusätzlich gegen den laufenden
Dienst. Zuletzt 440 Tests, Speicherspitze ~2 GB. Details: [`docs/TESTS.md`](docs/TESTS.md).

## Entwicklung

```bash
git clone https://github.com/masty76/portrait-studio.git && cd portrait-studio
scripts/install.sh --no-system --dir "$PWD"     # Umgebung + Modelle ohne root und ohne Dienst
REMBG_HOME=$PWD/models/rembg .venv/bin/uvicorn portrait_studio.api:app --reload
scripts/run-tests.sh                             # vor jedem Commit grün
```

- Jede Pipeline-Stufe ist ein eigenes Modul mit Kopf-Docstring und Tests (`portrait_studio/pipeline/`).
- Neue Anforderungen in `docs/SPEC.md`, Entscheidungen als ADR in `docs/DECISIONS.md`, Version in
  `portrait_studio/__init__.py` + `CHANGELOG.md`.
- Daten (`data/`), Modelle und `.env` sind bewusst **nicht** im Repository.
- Fehler und Wünsche bitte als GitHub-Issue melden, Sicherheitslücken privat (siehe [SECURITY.md](docs/SECURITY.md)).

## Lizenz

Portrait Studio ist freie Software unter der **GNU Affero General Public License, Version 3** (AGPL-3.0-only),
siehe [`LICENSE`](LICENSE). Kurz: Nutzung, Änderung und Weitergabe sind erlaubt. Wer eine **geänderte** Fassung
weitergibt oder Dritten über das Netz zur Nutzung anbietet, muss deren Quellcode unter derselben Lizenz zugänglich
machen (AGPL §13). Es gibt keine Gewährleistung.
Die Oberfläche zeigt dafür überall den Link „Quellcode (AGPL-3.0)“; wer den Code anpasst, trägt unter
Einstellungen → Allgemein → „Quellcode-Link“ das eigene Repository ein.

Name und Logo „Portrait Studio“ sind davon ausgenommen (AGPL §7 e): Geänderte Fassungen bitte mit eigenem Namen
und Logo verbreiten – Details in [`TRADEMARKS.md`](TRADEMARKS.md).

Lizenzen der verwendeten Bibliotheken, Modelle und Testbilder: [`THIRD_PARTY.md`](THIRD_PARTY.md) – sie gelten
unabhängig davon und sind mit der AGPL-3.0 vereinbar.
