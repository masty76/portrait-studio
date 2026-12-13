# Vision – Portrait-Studio

## Problem
Teams/Organisationen brauchen einheitliche Portraitfotos (gleicher Hintergrund, gleicher Bildausschnitt,
ähnliche Belichtung). Ein Fotograf ist teuer; Handyfotos sind uneinheitlich.

## Vorbild: betterportrait.ch (vom Auftraggeber bestätigt, recherchiert 2026-11-10)
betterPortrait AG (Rheinfelden CH) nennt sich "Employee Portrait Management Platform". Funktionsumfang laut Website
(nur Funktionen nachbauen – keine Texte, Marke, Logos oder Designs übernehmen):
- **Erfassung**: Mitarbeitende bekommen Einladungslink per E-Mail/SMS (keine App, Browser), automatische
  Erinnerungen bis zum Upload, Einwilligungs-Checkbox + Nutzungsbedingungen der Firma; alternativ Upload durch
  Fotograf/Admin im Dashboard (Drag&Drop/Handykamera), Import bestehender Fotos.
- **Validierung beim Upload**: unscharfe/dunkle Fotos werden *vor* dem Absenden abgelehnt, mit Tipps; Anforderungen
  pro Firma konfigurierbar; Styling-Hinweise (Haare, Dresscode).
- **Bildbearbeitung (KI-gestützt, nicht generativ, Person bleibt unverändert)**: Weißabgleich + Lichtnormalisierung,
  leichte Retusche (Zähne/Augen aufhellen, Haut leicht), einheitlicher Zuschnitt + Hintergrund. "Jedes Foto durchläuft
  exakt die gleichen Schritte". Dauer 1–5 min. Manuelle Nachretusche auf Anfrage.
- **Presets**: Seitenverhältnis, Auflösung, DPI, Hintergrund, Retusche-Typ; erneutes Rendern in anderen Presets
  ohne neuen Upload.
- **Optional generativ**: "KI-Selfie" (Portrait aus Selfie) und Kleidungswechsel/Logo.
- **Dashboard**: Mitarbeitende, Teams, Rollen (z. B. Marketing nur Download, HR auch Upload), Statistiken,
  Downloads einzeln/ZIP, PDF mit Schnittmarken, Portal für "neues Portrait anfordern" mit Freigabe.
- **Integrationen**: CSV/Excel-Import (Spalten-Mapping), Webhooks, API, Exporte nach SharePoint/Drive/FTP/HR-Systemen.
- **Datenschutz**: Speicherung in CH, Aufbewahrungsfristen, Auto-Löschung nach Export, Löschung 30 Tage nach Austritt,
  kein KI-Training mit Kundenbildern, Audit-Log, 2FA, Mandantentrennung.

Unser Projekt baut das als **self-hosted** Variante nach (Proxmox, lokale Modelle, OpenAI nur optional).

## Kernablauf
1. Person öffnet Link auf dem Handy -> Kamera-Aufnahme oder Galerie (Frontkamera, Anleitung "auf Augenhöhe, Licht von vorne").
2. Upload -> Pipeline: Gesicht finden -> ausrichten/zuschneiden auf Standardrahmen -> freistellen ->
   Belichtung/Weißabgleich normalisieren -> auf Standard-Hintergrund setzen -> Qualitätsprüfung.
3. Ergebnis sofort sichtbar; bei Qualitätsproblemen (unscharf, zu dunkel, Kopf angeschnitten) Hinweis + neu aufnehmen.
4. Export: JPEG/PNG/WebP in definierten Größen + transparente PNG + JSON-Metadaten; später API/Webhook/Sammelmappen
   ("Kampagnen") für nachgelagerte Systeme (Nextcloud, Intranet, Ausweis-Druck).

## Nicht-Ziele (vorerst)
- Kein Konto-/Bezahlsystem. Keine Beauty-Filter/Hautglättung als Default.
