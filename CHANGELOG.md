# Changelog

Alle nennenswerten Änderungen. Format angelehnt an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/). Anforderungen: [docs/SPEC.md](docs/SPEC.md).

## [Unveröffentlicht]
### Geplant
- SP-65 Master + Versionen: KI-Versionen aus dem Master neu erzeugen (einzeln/alle), Galerie zeigt Master + Versionen.
- SP-54 Freistellungsmodell wählbar, SP-55 Freigabe je Gruppe, SP-56 Sichtbarkeit ohne Bereich, SP-57 Standard-Avatar.

## [1.0.0] – 2026-12-13
Erste versionierte Ausgabe (Grundlage für das GitHub-Repository). Enthält alle bis dahin umgesetzten Sub-Projekte.

### Neu in dieser Ausgabe
- **Verzeichnis im Lead** (SP-62, ADR-026): Vorname, Nachname, Nummer als Pflicht-Schlüssel; Aufnahme wählt eine
  Person oder legt sie ohne Nummer an (Verknüpfung später per Import); Einladungen nur an Verzeichnis-Personen.
- **Neue Navigation und Look** (SP-63): Seitenleiste in Ablauf-Reihenfolge, helles Design, mobil per Menü.
- **Verzeichnis-Tabelle** (SP-64): sortier- und filterbare Spalten, Abteilungen als Mehrfachauswahl, Zeilenaktionen
  „Aufnahme löschen“ und „Link senden“ mit einem Klick.
- Versionsanzeige in der Navigation, `GET /api/version`; Anforderungsspezifikation `docs/SPEC.md`.

### Bestand (vor 1.0.0, Auszug nach Sub-Projekten)
- Pipeline: Gesicht/Landmarks (YuNet), Ausrichtung, Freistellung (BiRefNet-lite, Saumkorrektur), Weißabgleich über
  neutrale Flächen, Belichtung nach Szene, Qualitätsprüfung mit Tipps, HEIC (SP-01..08, SP-18, SP-19, SP-21).
- Oberfläche: Login, Rollen/Bereiche, 2FA, Audit-Log (SP-16, SP-23, SP-42); Übersicht (SP-39); Galerie mit
  Freigabe (SP-38), Ausschnitt nachjustieren (SP-46).
- Einladungslinks, Erinnerungen, „Foto veraltet“, Self-Service, „Kein Foto“ (SP-30, SP-37, SP-41, SP-28, SP-45).
- Verzeichnis mit CSV/Excel-Import, Versand per E-Mail/WhatsApp, Austritt mit Nachfrist, Datenauskunft,
  Bestandsfotos per ZIP (SP-32, SP-40, SP-47).
- Ausgabeprofile, Export/ZIP, Druckbogen-PDF, Anbindungen SMB/SFTP/WebDAV/Webhook, API-Tokens, öffentliche URLs
  (SP-31, SP-35, SP-36, SP-43).
- KI (optional, OpenAI): Veredelung, Kleidungswechsel als Option, Token-Zähler, Kennzeichnung IPTC/XMP
  (SP-11, SP-29, SP-33, SP-44).
- Betrieb: 8-GB-Grenze mit Speicherwächter in den Tests (SP-49); Spikes iGPU/NPU, leichte Modelle, OFIQ
  (SP-48, SP-50, SP-51).

[Unveröffentlicht]: https://github.com/masty76/portrait-studio/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/masty76/portrait-studio/releases/tag/v1.0.0
