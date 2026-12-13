# Portrait-Studio

Handyfoto rein → einheitliches Portrait raus: gleicher Ausschnitt und gleiche Blickrichtung, normalisierte
Belichtung und Farbe, identischer Hintergrund. Self-hosted, Bildverarbeitung lokal (OpenCV YuNet, ONNX/rembg),
KI-Veredelung über OpenAI optional.

**Version:** siehe [`CHANGELOG.md`](CHANGELOG.md) · **Anforderungen:** [`docs/SPEC.md`](docs/SPEC.md) ·
**Entscheidungen:** [`docs/DECISIONS.md`](docs/DECISIONS.md) · **Stand/Backlog:** [`docs/STATUS.md`](docs/STATUS.md),
[`docs/tasks/BACKLOG.md`](docs/tasks/BACKLOG.md)

## Funktionen (Kurzüberblick)
- **Verzeichnis** als Ausgangspunkt (Vorname, Nachname, Nummer als Schlüssel), Import CSV/Excel, Bestandsfotos per ZIP
- **Aufnahme** im Studio (Kamera, Live-Führung, Vorprüfung) oder per **Einladungslink** (Selbstaufnahme ohne Konto,
  E-Mail/WhatsApp, Erinnerungen, Freigabe)
- **Master** je Aufnahme (freigestellt, ausgerichtet, normalisiert) und daraus **Versionen** über Ausgabeprofile
  (Format, Größe, DPI, Hintergrund, Retusche), Druckbögen, Anbindungen (SMB/SFTP/WebDAV/Webhook/API)
- Rollen und Bereiche, 2FA, Audit-Log, Austritt mit Nachfrist und automatischer Löschung, Datenauskunft
- Ethik: Hautton wird nie angeglichen; generative Veränderungen nur als ausdrückliche Option, gekennzeichnet (IPTC/XMP)

## Installation (Kurzform)
```bash
python3.13 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
scripts/fetch-models.sh                # Modelle (YuNet, Freistellung) laden
cp .env.example .env                   # ausfüllen; weitere Einstellungen mit Präfix PS_ (portrait_studio/config.py)
python -m scripts.users add admin --admin
uvicorn portrait_studio.api:app --host 0.0.0.0 --port 8000
```
Betrieb als systemd-Dienst, hinter einem Reverse-Proxy (HTTPS nötig für die Live-Kamera). Speicherbedarf: siehe
`CLAUDE.md` (Abschnitt Technik, 8-GB-Grenze).

## Entwicklung
- Arbeitsanweisung: [`CLAUDE.md`](CLAUDE.md) (Wiederaufnahme-Protokoll, Arbeitsweise, Ethik-Regeln)
- Tests: `scripts/run-tests.sh` (Lint + Unit + API + Qualitätsmetriken), `--all` inkl. Live-Dienst, `--heavy` großes Modell
- Versionierung: Semantic Versioning, `portrait_studio/__init__.py`, Tags `vX.Y.Z`
- Daten (`data/`), Modelle und `.env` sind bewusst **nicht** im Repository.
