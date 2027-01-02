# Changelog

Alle nennenswerten Änderungen. Format angelehnt an [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/). Anforderungen: [docs/SPEC.md](docs/SPEC.md).

## [Unveröffentlicht]

## [1.33.0] – 2027-01-02
### Neu
- **Live-Kamera kündigt die Kamera-Freigabe an** (SP-92): Bevor der Browser fragt, erklärt ein Satz, was gleich kommt
  (entfällt, wenn die Kamera schon erlaubt ist). Klappt es nicht, nennt die Seite die Ursache (abgelehnt, weggetippt,
  vom Gerät gesperrt, von anderer App belegt, keine Kamera) und den Weg zur Freigabe für iPhone/iPad, Android oder
  Computer, mit *Erneut versuchen*. Auf der Einladungsseite in allen vier Sprachen.
- **Hinweis bei schräg gehaltenem Handy** (SP-94): Wechseln „Näher herangehen“ und „Etwas weiter weg“ schnell hin und
  her, zeigt die Live-Kamera „Handy senkrecht und ruhig halten“ (in Browsern mit Gesichtserkennung).
### Behoben
- Live-Kamera: Wurde während des Starts abgebrochen oder die Kamera gewechselt, konnte die Kamera im Hintergrund
  eingeschaltet bleiben.
- Ausgeblendete Knöpfe waren trotzdem sichtbar, z. B. *Live-Kamera mit Hilfe* ohne HTTPS oder während die Kamera läuft,
  *Austritt rückgängig* ohne Austritt und im Verzeichnis Admin-Aktionen für Bearbeiter (der Server lehnte sie ab).

## [1.32.0] – 2027-01-01
### Neu
- **Freistellung „Sehr sparsam“ (MODNet)** als drittes wählbares Modell (Einstellungen → Fotoprüfung, Installer
  `--seg-model modnet`): etwa halber Arbeitsspeicher von isnet (~0.8 statt 1.4 GB) und unter 1 s je Foto; im Testkorpus
  gleiche Prüfbefunde und gleiche Hautton-Fairness, Haarkanten etwas gröber. Das Modell (Apache-2.0, 26 MB) wird beim
  ersten Gebrauch geladen und per SHA-256 geprüft. Rückfall der Speicherbremse bleibt isnet (SP-113, ADR-043).
- Testlauf `--all` prüft den Korpus (Golden-Werte, Hautton-Fairness) zusätzlich mit MODNet.
- **KI-Anbieter offen** (SP-105): weiterer **Cloud-Dienst mit OpenAI-kompatibler Bild-Schnittstelle** (eigene Adresse,
  nur https, eigener verschlüsselter Key, eigenes Modell) und lokal **„eigener ComfyUI-Workflow“** für beliebige
  Modelle. Unter der Anbieterwahl steht je Modell ein **Lizenz- und Datenschutzhinweis** (Qwen-Image-Edit Apache-2.0,
  FLUX.1 Kontext [dev] nicht-kommerziell, Cloud: Daten verlassen das Netz). Regeln bleiben für alle Anbieter: keine
  Namen an die KI, Kennzeichnung als KI-Bild, Zählung im Verbrauch (ADR-044).
- **Passkeys widerstandsfähig** (SP-108): Das Profil warnt, wenn ein Konto nur einen Passkey und keine
  Authenticator-App hat (verlorenes Gerät = ausgesperrt). Wird ein Passkey hinzugefügt oder entfernt, geht eine Mail
  an das betroffene Konto und an die Admins (sofern E-Mail eingerichtet ist).
### Sicherheit
- `Cross-Origin-Resource-Policy: same-origin` für alle API-Antworten (geschützte Bilder und Daten lassen sich nicht von
  fremden Seiten einbinden); öffentliche Bild-URLs bleiben ausdrücklich einbettbar (SP-103).
- **Leerlaufgrenze für Sitzungen:** nach 8 Stunden ohne Benutzung ist eine neue Anmeldung nötig (zusätzlich zur
  Höchstdauer von 12 Stunden; `PS_SESSION_IDLE_HOURS`, 0 = aus). Das Profil zeigt, auf wie vielen Geräten das Konto
  angemeldet ist (SP-107).
- **Trusted Types** sind für alle Seiten eingeschaltet: Der Browser verweigert das Einsetzen von Text als HTML oder
  Skript (Schutz vor DOM-XSS, zusätzlich zur strengen Content-Security-Policy). Wirkt in aktuellen Versionen von
  Chrome, Edge, Firefox und Safari; ältere Browser ignorieren die Angabe (SP-109, ADR-045).

## [1.31.1] – 2026-12-31
### Verbessert
- **Formularfehler barrierearm (SP-111)** auf Anmeldung, `/neu` und Kiosk: Die Meldung beginnt mit „Fehler:“
  (übersetzt), die betroffenen Felder werden als ungültig markiert und mit der Meldung verbunden – nur solange der
  Fehler besteht –, und der Fokus springt aufs erste betroffene Feld. Screenreader lesen so Feld und Fehler zusammen
  vor; die Meldungen werden nicht mehr zusätzlich als Alarm doppelt angesagt.

## [1.31.0] – 2026-12-30
### Neu
- **Kiosk-/Fotobox-Modus (SP-59)**: Ein Tablet am Empfang wird zur Fotobox. Eine Bearbeiterin oder ein Admin öffnet
  dort angemeldet `/kiosk` und tippt *Als Kiosk einrichten*; die eigene Anmeldung auf dem Gerät endet dabei. Danach
  geben Personen Personalnummer und Nachname ein und nehmen ihr Portrait direkt am Tablet auf (normale Aufnahmeseite
  mit Prüfung, Einwilligung und Sprachwahl). Nach der Abgabe – oder nach 2 Minuten ohne Bedienung, mit Vorwarnung –
  kehrt das Tablet von selbst zum Start zurück; jede Person beginnt in der Grundsprache. Gefunden werden nur aktive
  Personen in den Bereichen der einrichtenden Person; die Fotos landen in deren Galerie. Am Kiosk erzeugte Links
  gelten 30 Minuten. Geräte gelten 90 Tage, Liste und Widerruf unter *Einstellungen → Allgemein → Kiosk-Geräte*;
  gesperrte Konten beenden ihre Kiosks sofort. Fehleingaben sind je Gerät begrenzt (ADR-042).
### Behoben
- `/neu`: Nach dem Absenden blieb der Knopf *Link anfordern* gesperrt, bis die Seite neu geladen wurde.

## [1.30.0] – 2026-12-29
### Neu
- **Nachrichten in der Sprache der Person (SP-58b, Teil 4)**: Im Verzeichnis gibt es je Person die *Sprache der
  Nachrichten* (Deutsch, Français, Italiano, English; beim Import Spalte *Sprache*). Einladung, Erinnerung und
  Ablehnung gehen per E-Mail und WhatsApp in dieser Sprache hinaus; die Einladungsseite startet in dieser Sprache.
  Vorlagen je Sprache unter *Einstellungen → Vorlagen*; vorbelegt mit Übersetzungen der Standardtexte. Wurde der
  deutsche Text angepasst und die Übersetzung nicht, gilt der angepasste deutsche Text (ADR-041).

## [1.29.0] – 2026-12-28
### Neu
- **Passkeys als Anmeldemethode** (ADR-040): im Profil Passkeys hinzufügen (Fingerabdruck, Gesicht, PIN oder
  Sicherheitsschlüssel; Passwort-Bestätigung nötig), umbenennen, entfernen. Anmeldung mit *Mit Passkey anmelden*
  ohne Passwort. Ein Passkey gilt als Zwei-Faktor-Anmeldung: Bei Anmeldung mit Passwort wird er danach verlangt,
  und er erfüllt die 2FA-Pflicht für Admins. *2FA zurücksetzen* entfernt auch Passkeys. Nur über HTTPS verfügbar.
  Neue Abhängigkeit `webauthn` (BSD-3).
- **Selbstanmeldung `/neu` und Fehlermeldungen in vier Sprachen (SP-58b, Teil 2)**: Die Seite *Neues
  Portrait-Foto anfordern* hat dieselbe Sprachwahl wie die Einladungsseite (gemerkte Wahl gilt für beide).
  Fehlermeldungen des Servers auf beiden Seiten (Link abgelaufen/verwendet, kein Gesicht erkannt, Datei zu groß,
  zu viele Anfragen …) erscheinen jetzt in der gewählten Sprache: Der Server liefert zusätzlich einen Code in der
  Kopfzeile `X-PS-Error`, der deutsche Text bleibt für Studio und Protokolle.
- **Erklärfilm in vier Sprachen (SP-58b, Teil 3)**: Die Einladungsseite zeigt den Film „So gelingt dein
  Portrait-Foto“ in der gewählten Sprache (`/howto/<sprache>.svg`; der Server setzt die Texte in die eine Grafik ein).
- **Issue-Vorlage „Übersetzungsfehler melden“**: Korrekturen an FR/IT/EN-Texten werden über GitHub-Issues
  gesammelt (Sprache, aktueller Text, Vorschlag).
### Behoben
- Issue-Vorlage *Verbesserung vorschlagen* war ungültiges YAML und wurde von GitHub nicht angeboten.

## [1.28.0] – 2026-12-27
### Neu
- **Einladungsseite in vier Sprachen (SP-58b, Teil 1)**: Deutsch, Français, Italiano, English. Die Sprache folgt dem
  Browser und lässt sich oben auf der Seite wechseln (Sprachnamen statt Flaggen, ohne Neuladen; die Wahl wird im
  Browser gemerkt). Übersetzt sind Anleitung, Schaltflächen, Prüfhinweise, Fortschritt, Live-Kamera und Einwilligung.
  Die Einwilligung wird in der angezeigten Sprache gespeichert, mit Sprachcode. Der Erklärfilm und die
  Selbstanmeldung (`/neu`) sind noch deutsch.
- **KI-Hinweiszeile im Druckbogen abschaltbar** (Q21): Einstellungen → KI, Standard **aus** (Druckbögen werden
  intern verwendet). Die maschinenlesbare KI-Kennzeichnung in PDF und Bildern sowie das Etikett in der Galerie
  bleiben immer.
- **Markenhinweis** `TRADEMARKS.md` (Q27b): Code bleibt AGPL-3.0; Name und Logo für geänderte Fassungen nur mit
  Zustimmung (AGPL §7 e).
### Behoben
- **Seiten ohne Menü nach einem Update ohne Neustart** (z. B. Galerie in der Mobilansicht): Die erlaubten Skript-
  Prüfsummen (CSP) werden jetzt neu berechnet, sobald sich eine Seite ändert, statt nur beim Start.
- Veraltetes `interest-cohort` aus der Permissions-Policy entfernt (Browser-Warnung, SP-103).
### Geändert
- **Schreibweise „Portrait Studio“** (ohne Bindestrich, wie im Logo) in Oberfläche, Mails, Doku und Metadaten;
  technische Namen (Repository, Paket, Dienst, URLs, Webhook-User-Agent) bleiben `portrait-studio`. Neue
  2FA-Einrichtungen zeigen in der Authenticator-App „Portrait Studio“; bestehende bleiben gültig.
- **Galerie: „Alle Bilder dieser Person löschen“** statt „Person ausgetreten“ (Entscheid Maintainer, Q28): löscht nur die
  Bilder, unabhängig vom Status der Person; Person und offene Einladungslinks bleiben. Der Austritt wird im
  Verzeichnis vermerkt (Nachfrist, Admins können dort sofort löschen). Neuer Endpunkt
  `POST /api/portraits/person-delete`; der alte Pfad `/api/portraits/exit` wirkt gleich und zieht keine Links mehr zurück.
### Geplant
- SP-91 Freistellung im eigenen Prozess, SP-92 Kamera-Berechtigung ankündigen, SP-94 Hinweis „Handy senkrecht halten“, SP-84 EU-KI-Symbol (Q21), SP-87 Brillen-Spiegelung, SP-89 Microsoft-365-Profilfoto.

## [1.27.0] – 2026-12-26
### Neu
- **Name der Organisation (SP-58a)**: unter Einstellungen → Allgemein eintragbar. Er erscheint auf der Einladungsseite
  („Einladung von …“) und der Anfrageseite und steht in Einladungs-, Erinnerungs- und Ablehnungstexten als
  Platzhalter `{organisation}` zur Verfügung (eine Zeile, höchstens 80 Zeichen). Bestehende Vorlagen bleiben unverändert.

## [1.26.0] – 2026-12-25
### Neu
- **Quellcode-Link (SP-100, AGPL §13)**: „Quellcode (AGPL-3.0)“ in der Seitenleiste sowie auf Anmelde-, Einladungs-
  und Anfrageseite. Der Link führt über `/source` (ohne Anmeldung) zum Projekt-Repository; wer den Code anpasst,
  trägt unter Einstellungen → Allgemein → „Quellcode-Link“ das eigene Repository ein (nur http/https).

## [1.25.0] – 2026-12-24
### Neu
- **Erscheinungsbild (SP-101)**: neues Logo in Seitenleiste, mobiler Kopfzeile, Anmeldung, Einladungs- und
  Anforderungsseite; Markenfarben Koralle/Tinte/Creme (Akzent für Text und Schaltflächen abgedunkelt auf #C93A18,
  damit der Kontrast WCAG AA erfüllt). Favicon (SVG + ICO), Homescreen-Icons (iOS/Android, maskable) und
  Web-App-Manifest für angemeldete Seiten. Logo im README (hell/dunkel). Die Arbeitsfläche bleibt neutral grau,
  damit Farben und Weißabgleich der Portraits unverfälscht beurteilt werden.
- `scripts.users reset-2fa <name>`: Notfall-Reset der Zwei-Faktor-Anmeldung auf der Kommandozeile (z. B. einziger
  Admin ohne Handy und Wiederherstellungscodes); beendet alle Sessions, wird im Protokoll vermerkt.
### Sicherheit
- Fortschritt einer KI-Neuerzeugung (enthält Personennamen) sehen nur noch das Konto, das sie gestartet hat, und
  Admins (vorher jedes Bearbeitungskonto mit der Auftrags-ID).
### Behoben
- Profil zeigt die tatsächliche Rolle (Administration/Bearbeitung/Nur lesen) statt nur „Admin/Benutzer“.
### Qualität
- Neue Regressionstests: barrierefreie Anmeldung (WCAG 2.2 SC 3.3.8 – Passwortmanager, kein Einfüge-Verbot) und
  kein Service Worker (keine Portraits im Browser-Speicher).
### Lizenz
- Portrait-Studio steht ab jetzt unter der **GNU AGPL-3.0** (`LICENSE`, README „Lizenz“).
- Neu öffentlich: `docs/GRUNDSAETZE.md` (Ethik-, Datenschutz- und Qualitätsregeln).
- Neu: `docs/DATENSCHUTZ.md` – Datenschutzgesetze (DSG, DSGVO, Recht am eigenen Bild, AI Act), Vorteil des rein
  lokalen Betriebs, Selbstbestimmung der Personen, Hinweise zur optionalen Cloud-KI, Checkliste für Betreiber.
### Neu
- **Issue-Sichtung (SP-98)**: `scripts/gh_issues.py` (Issues lesen, kommentieren, labeln, schließen; Texte als fremde
  Daten eingerahmt), Regeln im täglichen Lauf (Fehler beheben, Grundsatzfragen nachfragen, Spam/Bösartiges ablehnen),
  Issue-Vorlagen unter `.github/ISSUE_TEMPLATE/`, private Meldung von Sicherheitslücken (`docs/SECURITY.md`).
- **Release-Takt**: pre-push-Hook (`scripts/git-hooks/pre-push`) erlaubt höchstens einen Code-Push pro Tag;
  Ausnahme Sicherheitsfix bzw. ausdrücklicher Wunsch (`PS_PUSH_REASON`).
### Dokumentation
- Firewall: vollständige Tabelle der ein- und ausgehenden Ports mit nftables-Beispiel (`docs/INSTALLATION.md#firewall`), verlinkt aus Hardware, Sicherheit und README.

## [1.24.0] – 2026-12-23
### Neu
- **Installer (SP-96)** `scripts/install.sh`: Installation per `curl … | bash` oder aus einem Checkout auf
  Debian 13/Ubuntu (VM, Proxmox-LXC, Server) – Systempakete, Dienstkonto, Python-Umgebung, Modelle, `.env` mit
  erzeugtem `PS_SECRET_KEY`, erstes Admin-Konto, gehärteter systemd-Dienst, Funktionsprüfung; `--update`,
  `--dry-run`, `--no-system` (ohne root). Freistellungsmodell wird nach Arbeitsspeicher gewählt.
### Dokumentation
- Öffentliche Dokumentation neu: README, Benutzerhandbuch, Installation und Betrieb, Hardware, Architektur,
  Teststrategie und -katalog, Lizenzen Dritter (`THIRD_PARTY.md`).
### Geändert
- `scripts/fetch-models.sh` lädt die Freistellungsmodelle nur noch herunter (nicht mehr in den Speicher; BiRefNet
  bräuchte sonst ~6.7 GB) und holt auch das Modell der KI-Freistellung; Ablage über `REMBG_HOME`.
- Beispieladressen in der Oberfläche und Doku neutral (`portrait.example.org`, `192.0.2.x`).

## [1.23.0] – 2026-12-23
### Sicherheit
- **Schutzschicht für den Internet-Betrieb (SP-95)**, Details und Checkliste in `docs/SECURITY.md`:
  - Content-Security-Policy ohne `unsafe-inline` für Skripte (Inline-Skripte per Hash), Clickjacking-Schutz,
    `nosniff`, Referrer-/Permissions-Policy, HSTS über HTTPS.
  - CSRF: zusätzlich `Sec-Fetch-Site: cross-site` abgelehnt (auch ohne Origin-Kopfzeile).
  - Anfragen-Body wird vor dem Lesen begrenzt (Dateien 27 MB, sonst 2 MB); Bilder über 64 MP werden vor dem
    Dekodieren abgelehnt (Pixelbombe), JPEG wird verkleinert dekodiert; nur noch JPEG/PNG/WebP/HEIC/AVIF.
  - Angriffserkennung je IP (Scanner-Pfade, falsche Logins/2FA-Codes, ungültige Token, fremde Herkunft):
    Alarm in Log/Audit/Mail an Admins, ab Schwelle IP 30 min gesperrt; Proxys/Loopback nie.
  - Neue Passwörter: Sperrliste verbreiteter Passwörter, Benutzername nicht enthalten, höchstens 256 Zeichen.
  - Einstellungen → Allgemein → „Sicherheit“: Ampel (HTTPS, Proxy, 2FA-Pflicht, Admins ohne 2FA, Alarm-Mails),
    gesperrte IPs entsperren, Alarme der letzten 7 Tage. `scripts/audit-deps.sh` prüft Pakete (pip-audit).

## [1.22.0] – 2026-12-23
### Neu
- **Aufnahme-Hinweise konkret (SP-85)**: Lehnt die Prüfung ein Einladungsfoto ab, steht oben genau eine Ursache
  als Handlungsanweisung („Das Wichtigste zuerst“), weitere Hinweise sind eingeklappt. Reihenfolge: eine Person,
  Abstand, Bildausschnitt, Licht, Kopfhaltung, Schärfe, Augen (`quality.PRIORITY`). Die Einladungs-API liefert
  dazu `primary`. Auch die Studio-Ablehnung nennt die Hauptursache zuerst.
- **Fortschritt während der Verarbeitung (SP-85)**: Statt nur „wird bearbeitet“ zeigt die Einladungsseite den
  laufenden Schritt (hochladen, Gesicht, Freistellung, Belichtung, ggf. KI) – ohne erfundene Prozentangaben – und
  nach ungewöhnlich langer Zeit „bitte Seite offen lassen“.

## [1.21.0] – 2026-12-22
### Neu
- **Hinweis „Augen geschlossen“ (SP-53)**: Die Fotoprüfung misst die Lidöffnung mit 98 Gesichtslandmarken (ADNet,
  MIT) und der EyesOpen-Formel der Norm-Referenz OFIQ (ISO/IEC 29794-5). Unter dem Schwellwert erscheint der
  Hinweis „Augen wirken geschlossen“ mit Tipp. Er sperrt per Standard nicht (in den Einstellungen als sperrend
  wählbar), Schwelle „Augen offen (min.)“ einstellbar. Kalibriert und auf Fairness geprüft mit offenen und
  geschlossenen Augen aller Hautton-Gruppen; ~0.13 s und ~170 MB je Foto. Modell über `scripts/fetch-models.sh`.

## [1.20.0] – 2026-12-22
### Neu
- **Qualitätsprüflauf über die echten Portraits (SP-61, Q15)**: `python -m scripts.qa_real` prüft alle gespeicherten
  Vorlagen nur lesend auf Einheitlichkeit – Augen an der Sollposition, Kopfgröße, Neigung, Kopf angeschnitten,
  Löcher/Flecken/verwaschene Kante in der Freistellung – und vergleicht die Freistellungsmodelle. Bericht und
  Kontaktbogen nur lokal in `data/qa/real/` (ohne Namen, nie ins Git, nie an externe Dienste). Bewusst keine
  Kennzahl zu Hautfarbe/Gesichtshelligkeit.

## [1.19.1] – 2026-12-22
### Behoben
- **Absturz beim Upload mit BiRefNet-lite bei 8 GB RAM (SP-90, Q22)**: Die Speicherbremse greift jetzt schon im
  Code-Standard (`heavy_min_free_mb` 6500 -> 8000 MB). Gemessen: BiRefNet-lite braucht allein > 5.8 GB (Eingang fest
  1024², ORT-Optimierungsstufe ändert nichts), mit dem Dienst ~7.8 GB. Bei 8 GB RAM rechnet der Dienst daher immer
  einheitlich mit isnet; BiRefNet erst ab ~10 GB Container-RAM. Die Notlösung in `.env` ist entfernt.
### Neu
- `/healthz` meldet zusätzlich `seg_model_effective` (was die Speicherbremse gerade wirklich rechnet); die
  Einstellungen zeigen unter „Freistellung“, wenn statt BiRefNet isnet läuft und warum.

## [1.19.0] – 2026-12-21
### Neu
- **Höchste Dateigröße je Ausgabeprofil (SP-60)**: Neues Feld „Höchste Dateigröße (KB)“ in den Ausgabeprofilen,
  z. B. für Active Directory (≤ 100 KB) oder Microsoft 365 (< 500 KB). Anbindungen, öffentliche Bild-URLs und
  Export mit Profil senken dann automatisch erst die JPEG-Qualität (bis 40), danach die Bildbreite, bis die Datei
  passt. Farben und Hautton bleiben unverändert. Damit ist SP-60 abgeschlossen: Größe, Format, dpi, Dateiname
  (Ausgabeprofil) und Ablage (Anbindung) waren schon einstellbar.

## [1.18.0] – 2026-12-20
### Neu
- **Einwilligung nennt die Verwendungsorte (SP-86)**: Jede Anbindung hat ein optionales Feld „Verwendungszweck“
  (z. B. „Intranet“, „Dokumentationssystem“). Die Einladungsseite nennt im Einwilligungstext genau die Zwecke der
  aktiven Anbindungen für die Gruppe der Person („…, und zwar für: Intranet, Dokumentationssystem.“) statt nur
  allgemeiner Beispiele. Gespeichert wird genau dieser Text mit eigener Version (Nachweis). Ohne Zwecke bleibt der
  bisherige Text.

## [1.17.0] – 2026-12-19
### Neu
- **Barrierefreie Aufnahme (SP-72, WCAG 4.1.3)**: Die Live-Kamera sagt ihre Hinweise („Näher herangehen“,
  „Gesicht erkannt – passt, jetzt auslösen“) über eine unsichtbare Statuszeile für Screenreader an – gedrosselt
  (erst wenn ein Hinweis ~1 s gleich bleibt, höchstens alle 2,5 s, keine Wiederholung), Kamerafehler sofort als Alarm.
  Kamerabild beschriftet, Rahmen als Dekoration ausgeblendet. Auf der Einladungsseite sind Vorprüfung,
  Verarbeitung, Prüfergebnis, Ablehnung und Fehler als Statusmeldungen ausgezeichnet.

## [1.16.0] – 2026-12-18
### Neu
- **KI-Offenlegung in allen Ausgabewegen (SP-69/SP-81, EU AI Act Art. 50)**: Druckbögen mit KI-bearbeiteten Fotos
  (z. B. Kleidungs-Versionen) tragen unten auf der Seite einen kleinen sichtbaren Hinweis und nennen es in den
  PDF-Metadaten. Öffentliche Bild-URLs und die Lese-API setzen den Header `X-AI-Edited`, damit Fremdsysteme die
  Kennzeichnung auch dann kennen, wenn sie XMP-Metadaten verwerfen.
### Geprüft
- Jede Kleidungs-Version trägt die XMP-Kennzeichnung (IPTC DigitalSourceType) im ZIP-Export, auch auf getauschtem
  Hintergrund, in JPG und PNG und in Dateien der Anbindungen; das Original bleibt ungekennzeichnet (neuer Test
  `tests/test_ai_disclosure.py`).

## [1.15.0] – 2026-12-17
### Neu
- **Avatar in allen Ausgabewegen (SP-74)**: Personen, die auf ein Foto verzichten und einen Avatar gewählt haben,
  erscheinen jetzt auch in **Anbindungen/Zielsystemen** (Datei mit „_avatar“ im Namen), über **öffentliche Bild-URLs**
  und die **Lese-API** (Header `X-Avatar`, Feld `avatar` in `/api/v1/persons`) sowie im **Druckbogen**. Sobald ein
  Foto freigegeben ist, ersetzt es den Avatar überall (alte Avatar-Datei wird im Ziel gelöscht).

## [1.14.0] – 2026-12-17
### Neu
- **Mehrfachaktionen im Verzeichnis (SP-80)**: Auswahlkästchen je Zeile und „alle gefilterten auswählen“ im
  Tabellenkopf. Für die Auswahl: **E-Mail-Einladung senden** (ohne Adresse übersprungen), **Links erzeugen &amp;
  kopieren**, **Austritt vermerken** und **sofort endgültig löschen** (beides nur Admins; ab 11 Personen Anzahl zur
  Bestätigung eintippen). Die Auswahl bleibt beim Filterwechsel erhalten; ausgeblendete Gewählte werden angezeigt.

## [1.13.0] – 2026-12-17
### Neu
- **Mehrere Kleidungsstile (SP-79, Q19, ADR-034)**: Einstellungen → KI → „Kleidungsstile“ – beliebig viele
  Unterversionen (z. B. „Sakko & Hemd“, „Firmen-Shirt“, max. 8), jede mit eigener Beschreibung oder eigenen
  Vorgabebildern. Der bisherige Stil wird als „standard“ übernommen; vorhandene Kleidungs-Versionen bleiben gültig.
- **Vorauswahl je Bereich**: Tabelle Bereich × Stil (mehrere oder keiner; Zeile „alle übrigen Bereiche“). Einladungen
  erzeugen die vorgewählten Stile nach der Abgabe automatisch im Hintergrund; im Studio sind sie vorangekreuzt.
  Standard: keine Vorauswahl (wie bisher).
- **Pro Foto bei Bedarf**: Galerie → Bild → „Master & Versionen“ zeigt jeden Stil mit erzeugen / neu erzeugen /
  entfernen. Versionen gelöschter Stile bleiben am Bild, bis sie entfernt werden.
- **Export-Filter nach Version**: Haken für Standard, KI-Veredelung, jeden Kleidungsstil, Master. Bilder ohne die
  gewählte Version werden ausgelassen; mehrere Versionen -> je Bild eine Datei mit Namenszusatz.
- **Avatare im Export (Teil von SP-74)**: Bei „nur neue“/„alle“ wird für Personen mit Avatar statt Foto immer der
  Avatar mitgeliefert (Ausgabeprofil wie bei Portraits, Dateiname mit „_avatar“, „neu“ bis zum ersten Export bzw.
  bis zur Wahl eines anderen Avatars).

## [1.12.0] – 2026-12-16
### Neu (vorbereitet)
- **Lokale Bild-KI über ComfyUI (SP-77, ADR-033)**: Anbindung für **Qwen-Image-Edit** und **FLUX.1 Kontext** auf einem
  eigenen GPU-Rechner im lokalen Netz (Fotos verlassen das Netz nicht). Einstellungen → KI → „Lokale KI“: Adresse,
  Zeitlimit, eigener Workflow je Modell (oder mitgelieferte Vorlage) und **„testen“** (Verbindung, Grafikkarte,
  fehlende Modelldateien). **Aktiv bleibt OpenAI**; der Anbieter wird erst umgestellt, wenn man ihn oben wählt.
  Prompts, Kleidungsvorgabe und Vorgabebilder gelten für beide. Anleitung: docs/LOKALE-KI.md.

## [1.11.0] – 2026-12-16
### Neu
- **Corporate Clothing per Vorgabebild (SP-76, ADR-032)**: In den Einstellungen (KI) kann die Kleidungsvorgabe statt
  als Beschreibung auch per 1–4 Vorgabebild(ern) erfolgen, z. B. ein Foto einer Person im Firmen-T-Shirt. Die
  Kleidungs-Version (aus der KI-Veredelung) zieht der Person dann genau diese Kleidung an. Das Gesicht auf dem
  Vorgabebild wird beim Hochladen automatisch abgeschnitten – gespeichert und an die KI gesendet wird nur die Kleidung.
  Neue Vorgabebilder oder ein Wechsel der Vorgabe markieren bestehende Kleidungs-Versionen als „veraltet“.
### Behoben
- Einstellungen: „Standard einsetzen“ für den Bewohnenden-Prompt stand unter dem Kleidungs-Label.

## [1.10.0] – 2026-12-16
### Neu
- **Standard-Avatar statt Foto (SP-57)**: Wer über den Einladungslink „Ich möchte kein Foto“ wählt, kann einen neutralen
  Avatar aussuchen (weiblich/männlich/neutral) oder keinen. Der Avatar ist eine schlichte graue Silhouette ohne
  Gesichtszüge und ohne Hautfarbe, im gleichen Bildaufbau wie ein Portrait, auf dem Standard-Hintergrund. Im
  Verzeichnis erscheint er gestrichelt umrandet als „Avatar“; die Verwaltung kann ihn dort wählen oder ändern.
  Abruf je Person unter `/api/persons/{id}/avatar` (Format/Hintergrund wählbar). Ausgabewege folgen mit SP-74.
- Erneutes Vermerken des Verzichts lässt das ursprüngliche Datum stehen.

## [1.9.0] – 2026-12-15
### Neu
- **Live-Kamera wählt die Hauptkamera**: Auf Handys mit mehreren Rückkameras startet sie nicht mehr im
  Ultraweitwinkel (verzerrte Gesichter), sondern auf der normalen Kamera; ein auf 0,5× stehender Zoom wird auf 1×
  gestellt. Neuer Knopf „🔭 Objektiv wechseln“ schaltet durch alle Rückkameras; die Wahl merkt sich der Browser.

## [1.8.0] – 2026-12-15
### Behoben
- **Excel-Import „Failed to fetch“**: Die Datei wird beim Auswählen einmal eingelesen; Vorschau und Import nutzen diese
  Kopie. Vorher brach der Browser ab, wenn die Datei zwischendurch (z. B. in Excel) gespeichert wurde. Gleiches für den
  Bestandsfoto-Import (ZIP).
### Neu
- **Titelzeilen** über den Spaltenüberschriften werden erkannt und übersprungen (Excel und CSV); die Meldung nennt die
  Zeile der Überschriften, Fehler nennen die echte Zeilennummer der Datei. Excel-Zahlen ohne „.0“.
- **Eintritts- und Austrittsdatum** im Import (Spalten wie „Eintritt“, „Austrittsdatum“ werden erkannt). Austritt bis
  heute wird sofort vermerkt (Löschung nach der Nachfrist); ein Austritt in der Zukunft ist „geplant“ und wird am
  Stichtag automatisch wirksam. Der Probelauf zählt alles vorab und warnt, wenn die Nachfrist schon vorbei ist.
### Geändert
- **Sichtbarkeit (SP-56, Q13)**: Konten ohne Bereich sehen nur noch ihre eigenen Uploads; „alles“ sehen nur Admins.


## [1.7.0] – 2026-12-14
### Neu
- **Galerie zeigt auch den Master** als eigene Kachel neben KI-Veredelung und Kleidungs-Version.
- **Verzeichnis → Galerie**: Klick auf das Foto öffnet die Galerie mit allen Bildern dieser Person (Filter „Person: …“,
  mit ✕ aufheben).
- **Älteres Bild „als aktuell setzen“** (Galerie-Detail, bei Bildern mit Label „alt“): gilt für Galerie-Label,
  Verzeichnis-Foto, Anbindungen/öffentliche URL und Druck – bis ein neueres Bild dazukommt. Protokolliert.
- **Sortierung in der Galerie**: Nachname (Standard), Vorname, Nummer, neueste/älteste zuerst, aktuell/pendent/alt;
  die Wahl wird gemerkt. **Personalnummer** auf jeder Kachel, die Suche findet auch Nummern.

## [1.6.0] – 2026-12-14
### Geändert
- **Kleidungs-Version baut auf der KI-Veredelung auf** (ADR-030): Zuerst entsteht immer die normale Veredelung; die
  Kleidungs-Version wird nur erzeugt, wenn es sie gibt, und zwar aus ihr (KI-Anweisung = nur die Kleidungsvorgabe).
  Upload mit „Kleidung vereinheitlichen“ macht deshalb zwei KI-Aufrufe. Ohne Veredelung ist „Kleidung erzeugen“
  gesperrt. Wird die Veredelung neu erzeugt oder entfernt, gilt die Kleidungs-Version als veraltet; „veraltete
  erneuern“ erneuert sie automatisch nach der Veredelung mit.
- Bisherige Kleidungs-Versionen (direkt aus dem Master erzeugt) werden als „veraltet“ angezeigt und können in der
  Galerie bzw. unter Verwaltung → KI-Versionen neu erzeugt werden (kostenpflichtig, nichts geschieht automatisch).

## [1.5.1] – 2026-12-14
### Behoben
- Foto-Upload endete mit „Failed to fetch“: Während der Freistellung mit BiRefNet (~6 GB zusätzlich) war nicht genug
  RAM frei (u. a. belegten Testdateien im RAM-Laufwerk /tmp ~2 GB), der OOM-Killer beendete den Dienst.
  Neu: **Speicherbremse** – ist weniger als `PS_HEAVY_MIN_FREE_MB` (Standard 6500 MB) frei, rechnet die Freistellung
  mit isnet statt abzustürzen (`meta.seg_fallback`, Log-Warnung).

## [1.5.0] – 2026-12-14
### Neu
- **Freistellungsmodell wählbar** (Einstellungen → Fotoprüfung): „Qualität“ (BiRefNet-lite, feinste Haarkanten,
  ca. 6 s) oder „Tempo“ (isnet, ca. 1 s, wenig Speicher); leer = Server-Standard (`PS_SEG_MODEL`). Wirkt ab dem
  nächsten Foto ohne Neustart; beim Wechsel wird das nicht mehr gebrauchte Modell aus dem Speicher entfernt.
  `/healthz` zeigt das wirksame Modell.
### Geändert
- SPEC GA-03 (Freigabe je Gruppe) als erfüllt markiert – war bereits mit SP-38 vorhanden.

## [1.4.1] – 2026-12-14
### Behoben
- Dienst hing nach dem Update auf 1.4.0: die Freistellung der vorhandenen KI-Versionen lief mit BiRefNet (~6.7 GB) im
  Hintergrund und trieb den Dienst in den Speichermangel (OOM, Neustart-Schleife). Jetzt mit dem leichten Modell
  isnet (`PS_CUTOUT_SEG_MODEL`, Spitze ~1.1 GB gemessen).

## [1.4.0] – 2026-12-13
### Neu
- **Hintergrund „on the fly“ auch für KI-Versionen**: jede KI-Version wird einmalig lokal freigestellt
  (`*_cutout.png`, gleiches Modell wie bei der Aufnahme, keine KI-Kosten). Im Galerie-Detail wählt man den Hintergrund
  einmal – Master, KI-Veredelung und Kleidung wechseln sofort mit; Vorschau und Export folgen. Ein neuer
  Standard-Hintergrund gilt sofort und macht KI-Versionen nicht mehr „veraltet“. Bestehende KI-Versionen werden nach
  dem Start im Hintergrund nacheinander freigestellt.
### Behoben
- Galerie-Detail: Master, KI und Kleidung werden gleich groß dargestellt (lange Beschriftung verbreiterte eine Spalte).

## [1.3.1] – 2026-12-13
### Geändert
- Galerie: je KI-Version eine eigene Kachel (✨ KI-Veredelung, 👔 Kleidung) statt nur der Standard-Version; ohne KI
  zeigt die Kachel den Master. Klick öffnet das Detail mit genau dieser Version.

## [1.3.0] – 2026-12-13
### Neu
- **Zwei KI-Versionen je Bild** (SP-67, ADR-028): KI-Veredelung und Kleidungs-Version bleiben nebeneinander. Galerie-
  Detail zeigt Master | KI-Veredelung | Kleidung, je einzeln erzeugen/erneuern/entfernen. Export und Detailansicht
  wählen die Version (Standard: Kleidung, sonst Veredelung, sonst Master).
- **Eigene Menüpunkte**: *Export* (Export + Druckbogen, Auswahl aus der Galerie), unter *Verwaltung*
  *Bestandsfotos* und *KI-Versionen*; die Einstellungen sind in acht Bereiche geteilt (Allgemein, KI & Verbrauch,
  E-Mail & Nachrichten, Erinnerungen & Abläufe, Fotoprüfung, Ausgabe & Druck, Hintergründe, Anbindungen & API).
### Geändert
- Galerie: Auswahlleiste (Exportieren/Löschen) statt Export-Karte; Bestandsfoto-Import und KI-Sammelaufträge entfernt.
- Verzeichnis: Aktionen als einheitliche Symbole mit Farbcode (blau aufnehmen, grün Link senden, rot Aufnahme löschen,
  grau bearbeiten); Bearbeiten in die Aktionsspalte verschoben.
- API: `variant` (Export) bzw. `v` (Bild), `RegenIn.variant` statt `clothing`, `ai/remove?variant=`.

## [1.2.0] – 2026-12-13
### Neu
- Galerie zeigt **alle Bilder einer Person** mit Label: **aktuell** (neuestes freigegebenes), **pendent** (noch nicht
  freigegeben), **alt** (älter, abgeblendet). KI-Versionen mit Kleidungswechsel tragen ein eigenes Label
  (Einstellung „Label der Kleidungs-Version“, Standard „Sakko & Hemd“; das Label bleibt an der erzeugten Version).
### Geändert
- Bestandsfoto-Import (ZIP) von der Seite Verzeichnis in die **Galerie** verschoben.

## [1.1.0] – 2026-12-13
### Neu
- **Master + Versionen** (SP-65, ADR-027): Galerie-Detail zeigt Master (bereinigt, Standard-Hintergrund) und
  KI-Version mit Status „aktuell/veraltet“ (Grund: Hintergrund bzw. KI-Anweisung/Kleidung geändert) sowie die
  Versionen aus den Ausgabeprofilen. KI-Version für ein Bild erzeugen/neu erzeugen (optional mit Kleidungswechsel)
  oder entfernen; Admins erzeugen veraltete oder alle KI-Versionen gesammelt neu (Hintergrundauftrag, Kostenhinweis).
- API: `GET /api/portraits/{id}/versions`, `POST /api/portraits/{id}/ai/remove`, `POST /api/versions/regenerate`,
  `GET /api/versions/regenerate/preview`, `GET /api/versions/regenerate/{job}`.
### Geändert
- Verzeichnis: Auswahl-Häkchen und Sammel-Leiste (Mail/WhatsApp/Links/Druckbogen) entfernt – Links per Zeilenknopf,
  Druckbögen über die Galerie; Self-Service-Anfragen mit direktem „Link senden“.
- KI-Versionen merken sich ihre Grundlage (`ai_basis` in meta.json); Neu-Erzeugung setzt das Bild auf „neu“ für den
  Export und stößt die Anbindungen an.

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

[Unveröffentlicht]: https://github.com/masty76/portrait-studio/compare/v1.25.0...HEAD
[1.4.1]: https://github.com/masty76/portrait-studio/compare/v1.4.0...v1.4.1
[1.4.0]: https://github.com/masty76/portrait-studio/compare/v1.3.1...v1.4.0
[1.3.1]: https://github.com/masty76/portrait-studio/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/masty76/portrait-studio/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/masty76/portrait-studio/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/masty76/portrait-studio/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/masty76/portrait-studio/releases/tag/v1.0.0
