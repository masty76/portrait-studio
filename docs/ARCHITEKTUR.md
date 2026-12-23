# Architektur

Wie Portrait-Studio aufgebaut ist, wie ein Foto durch die Verarbeitung läuft und warum es so gebaut ist.
Die Begründungen stehen ausführlich in den Entscheidungen [`DECISIONS.md`](DECISIONS.md) (ADR-xxx), die
Anforderungen in [`SPEC.md`](SPEC.md).

## Inhalt
- [Überblick](#überblick)
- [Komponenten](#komponenten)
- [Bildverarbeitung (Pipeline)](#bildverarbeitung-pipeline)
- [Master und Versionen](#master-und-versionen)
- [Datenhaltung](#datenhaltung)
- [Abläufe](#abläufe)
- [KI: lokal und optional generativ](#ki-lokal-und-optional-generativ)
- [Sicherheit und Datenschutz](#sicherheit-und-datenschutz)
- [Speicher und Leistung](#speicher-und-leistung)
- [Code-Struktur](#code-struktur)
- [Leitentscheidungen](#leitentscheidungen)

## Überblick

```
 Handy / Browser                      Server (ein Prozess)                          Dateien / DB
┌──────────────────┐  HTTPS   ┌───────────────┐   ┌──────────────────────────────┐  ┌──────────────────┐
│ Studio-Oberfläche│─────────▶│ Reverse-Proxy │──▶│ FastAPI (uvicorn, 1 Worker)  │─▶│ data/portrait.db │
│ Einladungsseite  │          │ (z. B. NPM,   │   │  • Login, Rollen, Audit      │  │  (SQLite)        │
│ Self-Service     │          │  nginx, Caddy)│   │  • Pipeline (lokale Modelle) │  │ data/jobs/<id>/  │
│ (Vanilla JS)     │          └───────────────┘   │  • Scheduler (Hintergrund)   │  │  cutout.png …    │
└──────────────────┘                               │  • Schutzschicht (security)  │  │ data/backgrounds │
                                                   └──────────┬───────────────────┘  └──────────────────┘
                                                              │ optional, ohne Namen
                                         ┌────────────────────┴───────────┐
                                         │ OpenAI Images / lokales ComfyUI │   SMTP · SMB/SFTP/WebDAV/Webhook
                                         └────────────────────────────────┘
```

- **Ein Prozess, ein Worker.** Die Bildmodelle liegen einmal im Speicher; mehrere Worker würden den Speicher
  vervielfachen (8-GB-Ziel, ADR-015).
- **Selbst gehostet.** Fotos verlassen den Server nur, wenn die optionale KI-Veredelung eingeschaltet ist
  (dann nur Bildpunkte + Prompt, nie Namen; ADR-014) oder eine Anbindung sie bewusst verteilt.
- **Keine Build-Kette im Frontend.** Statische HTML-Seiten mit gemeinsamem `app.css`/`app.js`, Texte nur per
  `textContent` (kein `innerHTML`), Content-Security-Policy ohne Inline-Skripte außer per Hash.

## Komponenten

| Schicht | Technik | Aufgabe |
|---|---|---|
| Oberfläche | HTML + Vanilla JS (`portrait_studio/static/`) | Studio, Verzeichnis, Galerie, Export, Einstellungen, Einladungs- und Self-Service-Seite, Live-Kamera (`livecam.js`), Browser-Vorprüfung (`precheck.js`) |
| API | FastAPI (`api.py`), Pydantic | REST-Endpunkte, Rollenprüfung (`require_editor`/`require_admin`), Audit-Dekorator `@audited` |
| Verarbeitung | OpenCV, ONNX Runtime, rembg, NumPy, Pillow | Pipeline in `pipeline/` (reine Funktionen je Stufe) |
| Speicherung | SQLite (eine Datei), Dateisystem | Benutzer, Personen, Portraits, Einladungen, Einstellungen, Audit; Bilder als Dateien |
| Hintergrund | Thread-Scheduler (`scheduler.py`) im Lifespan | Erinnerungen, Löschfristen, Anbindungen (Warteschlange), Veraltet-Prüfung |
| Schutz | `security.py`, `auth.py`, `proxy.py` | CSP/Kopfzeilen, Body-Grenze, Angriffserkennung, Sessions, 2FA, Proxy-Header nur von eingetragenen Proxys |

## Bildverarbeitung (Pipeline)

Jede Stufe ist ein eigenes Modul mit Kopf-Docstring (Zweck, Ein-/Ausgabe, Grenzen) und eigenen Tests.
Orchestrierung: `pipeline/__init__.py` → `process()`.

```
Bytes ─▶ io.load_image ─▶ detect ─▶ segment ─▶ matting.refine ─▶ align ─▶ matting.foreground
         (Format, EXIF,    (YuNet:   (rembg:     (Kanten)          (Augen-   (Farbsaum
          64-MP-Grenze)     Gesicht,  Person-                       linie,    entfernen)
                            5 Punkte) maske)                        Rahmen)
      ─▶ normalize ─▶ quality.check ─▶ compose ─▶ [KI-Veredelung, optional]
         (Weißabgleich,  (Befunde +      (Hintergrund)
          Belichtung,     Tipps, Augen
          Kontrast)       über ADNet)
```

| Stufe | Modul | Was passiert | Wichtige Regel |
|---|---|---|---|
| Laden | `pipeline/io.py` | Nur JPEG/PNG/WebP/HEIC/AVIF, Pixelgrenze vor dem Dekodieren, EXIF-Drehung, Verkleinern auf 2048 px | Schutz gegen Pixelbomben (SP-95) |
| Gesicht | `pipeline/detect.py` | OpenCV YuNet: Gesichtsbox, 5 Landmarken, mehrere Gesichter → größtes | |
| Freistellung | `pipeline/segment.py` | rembg/ONNX: isnet-general-use (~1 s) oder BiRefNet-lite (~6 s, beste Haarkanten) | Freistellung auf dem **Original**, dann gemeinsame Transformation (ADR-004); Speicherbremse (ADR-035) |
| Kanten | `pipeline/matting.py` | Alpha verfeinern, Vordergrundfarbe schätzen (heller Saum weg) | ADR-006 |
| Ausrichten | `pipeline/align.py` | Augenlinie waagrecht, Augen auf feste Position, Rahmen 4:5 | |
| Normalisieren | `pipeline/normalize.py` | Weißabgleich nur über neutrale Nicht-Haut-Flächen; Belichtung nach der Szene, begrenzt | **Hautton wird nie angeglichen** (ADR-003, -005, -016, -021) |
| Prüfung | `pipeline/quality.py`, `pipeline/eyes.py` | Schärfe, Licht, Gegenlicht, Kopfhaltung, Ausschnitt, Augen geschlossen (ADNet + OFIQ-Formel); Befunde mit Tipp, Hauptursache zuerst | Fairness-Tests je Hautton (ADR-016, -020, -036) |
| Hintergrund | `pipeline/compose.py` | Farbe/Verlauf/Bild als Hintergrund | |
| Retusche | `pipeline/retouch.py` | leicht, nur Feinstruktur, je Ausgabeprofil | ADR-018 |
| KI | `pipeline/enhance_openai.py`, `enhance_local.py`, `ai_provider.py` | optionale Veredelung, Kennzeichnung im XMP (IPTC DigitalSourceType) | ADR-014, -022, -023 |

Ergebnis: `PortraitResult` mit Bild, freigestellter Vorlage (RGBA) und Metadaten (Befunde, Gesichtsdaten,
Weißabgleich, Zeiten).

## Master und Versionen

Gespeichert wird **nur der Master**: die freigestellte, ausgerichtete, normalisierte Vorlage `cutout.png`
(+ Anpassungen) je Aufnahme. Alles, was Nutzer herunterladen oder Anbindungen erhalten – Hintergrund, Format
(4:5, 1:1, 2:3 …), Größe, DPI, Retusche, Dateigröße – wird aus dem Master **beim Abruf berechnet**
(`render.py`, Ausgabeprofile `output_presets.py`; ADR-010, ADR-027). Vorteile: ein neuer Firmenhintergrund wirkt
sofort auf alle Portraits, keine veralteten Kopien, weniger Personendaten auf der Platte. Ausnahme sind
KI-Versionen (`enhanced.jpg`), weil sie nicht reproduzierbar sind (ADR-028/-029).

## Datenhaltung

**SQLite** (`data/portrait.db`, eine Verbindung je Thread):

| Tabelle | Inhalt |
|---|---|
| `users`, `sessions` | Konten (scrypt-Hash, Rolle, Bereiche, 2FA verschlüsselt), Sitzungen (nur Token-Hash) |
| `persons` | Verzeichnis: Name, Nummer (Schlüssel), Gruppe, Bereich, Kontakt, Austritt, Verzicht/Avatar |
| `portraits` | Aufnahmen: Besitz, Person, Quelle, Status/Freigabe, KI-Kennzeichen, Einwilligung |
| `invites`, `self_requests` | Einladungslinks (Token nur gehasht), Anfragen „neues Foto“ |
| `output_presets`, `print_layouts` | Ausgabeprofile, Druckbögen |
| `export_targets`, `export_queue`, `export_files` | Anbindungen, Warteschlange, Soll-Zustand je Person (ADR-013) |
| `api_tokens`, `public_links` | Lesezugriff für Fremdsysteme, signierte öffentliche Bild-URLs |
| `app_settings` | Einstellungen aus der Oberfläche; Geheimnisse Fernet-verschlüsselt (ADR-011) |
| `audit_log`, `ai_usage`, `scheduler_runs` | Protokoll, KI-Verbrauch, Hintergrundläufe |

**Dateien** unter `data/`: `jobs/<id>/` (Master, Metadaten, KI-Versionen), `invites/` (Entwürfe, befristet),
`backgrounds/`, `cache/` (abgeleitete Vorschaubilder, jederzeit löschbar). Modelle unter `models/`.
Zugriff auf Bilder **nur** über die Tabelle `portraits` (ADR-009). Konfiguration: `.env` + Umgebungsvariablen
mit Präfix `PS_` (`config.py`), alles Weitere in der Oberfläche.

## Abläufe

**Studio-Aufnahme:** Foto (Kamera, Live-Kamera mit Führung oder Datei) → Browser-Vorprüfung → Upload →
Pipeline → Befunde + Vorschau → Portrait in der Galerie, der Person im Verzeichnis zugeordnet.

**Einladungslink:** Studio erstellt Link je Person (`/e#<token>`, Token im URL-Fragment, nie in Logs) → Versand
per Mail/WhatsApp/Link, Erinnerungen → Person nimmt ohne Konto auf → Prüfung; sperrende Befunde verhindern die
Abgabe, die Hauptursache steht zuerst → Einwilligung → Abgabe → optional Freigabe im Studio. Link danach ungültig
(ADR-008).

**Self-Service (`/neu`):** Person fordert mit Nummer + Name einen neuen Link an; je nach Einstellung automatisch
oder nach Freigabe.

**Austritt:** „Person ausgetreten“ startet eine Nachfrist; danach löscht der Scheduler Person und Portraits.

**Anbindungen:** Soll-Zustand je Person und Ziel; der Scheduler gleicht über eine Warteschlange mit Wiederholung ab
(SMB, SFTP, WebDAV, Webhook mit HMAC, lokaler Ordner); Lesen per API-Token oder signierter URL.

## KI: lokal und optional generativ

- **Lokal und nicht generativ** (immer): Gesicht, Landmarken, Freistellung, Prüfung. Die Person wird nicht
  verändert, nur Ausschnitt, Licht, Farbe und Hintergrund werden vereinheitlicht (ADR-001).
- **Optional generativ:** Veredelung über OpenAI oder ein lokales ComfyUI (ADR-033), Kleidungsstile nur als
  ausdrückliche Option (ADR-022, -034). Übermittelt werden nur Bild und Prompt, keine Namen. Jede KI-Version wird
  in der Galerie und in der Datei (XMP) gekennzeichnet (EU AI Act Art. 50, ADR-023). Verbrauch wird gezählt.

## Sicherheit und Datenschutz

Kurzfassung (Details: [`SECURITY.md`](SECURITY.md)): scrypt-Passwörter mit Sperrliste, Rate-Limits, 2FA,
Rollen (admin/editor/viewer) und Bereiche „deny by default“ (ADR-031), Sessions mit HttpOnly/SameSite/Secure,
CSRF-Prüfung, CSP, Body- und Pixelgrenzen, Angriffserkennung mit IP-Sperre, Audit-Log, Geheimnisse verschlüsselt.
Datenschutz: Einwilligung mit gespeichertem Wortlaut, Löschfristen, Datenauskunft je Person, KI ohne Namen,
Speicherung nur des Masters.

## Speicher und Leistung

Gemessen auf 4 CPU-Kernen (x86_64), ohne GPU:

| | isnet-general-use | BiRefNet-lite |
|---|---|---|
| Zeit je Foto (warm) | ~1.7 s | ~6–7 s |
| Speicherspitze Verarbeitung | ~1.1–1.7 GB | ~6.7 GB |
| Kantenqualität (Haare) | gut | am besten |

Dienst direkt nach dem Start ~0.1 GB; nach der ersten Aufnahme bleiben die Modelle geladen (mit isnet ~1–1.5 GB). Es läuft immer höchstens **eine**
Freistellung gleichzeitig (Lock), die ONNX-Speicher-Arena ist aus (gibt sonst nie Speicher zurück, ADR-015).
Die **Speicherbremse** nimmt isnet, wenn weniger als 8 GB frei sind (ADR-035). Mehr dazu in
[`HARDWARE.md`](HARDWARE.md).

## Code-Struktur

```
portrait_studio/
  api.py            FastAPI-App: alle Endpunkte, Middleware, Lifespan
  config.py         Einstellungen aus Umgebung/.env (Präfix PS_)
  security.py       CSP/Kopfzeilen, Body-Grenze, Angriffserkennung, Passwortregeln
  auth.py totp.py   Konten, Sessions, Rate-Limits, 2FA
  proxy.py          X-Forwarded-* nur von vertrauenswürdigen Proxys
  persons.py portraits.py invites.py selfservice.py   Verzeichnis, Galerie, Einladungen, Self-Service
  render.py versions.py output_presets.py printsheet.py avatar.py   Ausgabe aus dem Master
  connectors.py targets.py apitokens.py   Anbindungen, API, öffentliche URLs
  appsettings.py mailer.py reminders.py stale.py scheduler.py audit.py ai_usage.py
  photo_import.py clothing_styles.py clothing_refs.py qacheck.py
  pipeline/         io, detect, segment, matting, align, normalize, quality, eyes, compose, retouch, enhance_*
  static/           HTML-Seiten, app.css, app.js, livecam.js, precheck.js
scripts/            install.sh, run-tests.sh, fetch-models.sh, fetch_corpus.py, users.py, audit-deps.sh, QA-Skripte
tests/              pytest (Unit, API, Korpus/Fairness), tests/js (node), tests/corpus (Manifeste, Golden-Werte)
docs/               diese Doku, Anforderungen, Entscheidungen, Aufgaben (tasks/)
```

## Leitentscheidungen

| Thema | Entscheidung | ADR |
|---|---|---|
| Normalisieren statt generieren | Person bleibt unverändert, generative KI nur als Option | 001, 022 |
| Hautton | wird nie angeglichen; Weißabgleich ohne Haut, Belichtung nach der Szene | 003, 005, 016, 021 |
| Lokale Modelle | YuNet + rembg/ONNX auf der CPU, kein GPU-Zwang | 002, 024 |
| Speicher | ein Worker, keine ONNX-Arena, Speicherbremse | 015, 035 |
| Speicherung | nur Master, Versionen beim Abruf | 010, 027 |
| Login | eigenes Login statt externem IdP, 2FA, Rollen/Bereiche | 007, 031 |
| Einladungen | Einmal-Token im Fragment, Abgabe nur nach Prüfung | 008 |
| KI-Kennzeichnung | IPTC DigitalSourceType im XMP | 023 |
| Prüfung „Augen zu“ | ADNet + OFIQ-Formel, kalibriert und fair | 036 |
| Internet-Betrieb | Schutzschicht in der App, nicht nur am Proxy | 037 |
