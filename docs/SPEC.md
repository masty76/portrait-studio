# Portrait Studio – Anforderungsspezifikation

Version der Spezifikation: **1.33** (gehört zu App-Version 1.33.x, Stand 2027-01-02).
Änderungen an Anforderungen werden hier gepflegt und im [CHANGELOG](../CHANGELOG.md) je App-Version vermerkt.
Begründungen stehen als ADR in [DECISIONS.md](DECISIONS.md); die Grundsätze in [GRUNDSAETZE.md](GRUNDSAETZE.md).

Status je Anforderung: **✔** umgesetzt · **◐** teilweise · **○** geplant (Backlog) · **✕** bewusst nicht.

---

## 1. Zweck und Abgrenzung

Personen fotografieren sich mit dem Handy (oder werden im Studio fotografiert); die App erzeugt daraus
**einheitliche Portraits** – gleicher Bildausschnitt und gleiche Blickrichtung, normalisierte Belichtung und Farbe,
identischer Hintergrund – für nachgelagerte Anwendungen (Team-Seiten, Ausweise, CRM, Intranet, Dokumentations- und
Medikamentensysteme). Betrieb **self-hosted** (Proxmox-LXC), Bildverarbeitung lokal; OpenAI nur optional.

Nicht-Ziele: Konto-/Bezahlsystem, Beauty-Filter als Standard, generative Veränderung der Identität.

## 2. Begriffe

| Begriff | Bedeutung |
|---|---|
| Person | Eintrag im Verzeichnis (Mitarbeitende oder Bewohnende) mit Nummer als Schlüssel |
| Aufnahme | Ein hochgeladenes/fotografiertes Bild einer Person |
| **Master** | Bereinigte Fassung einer Aufnahme: freigestellt, ausgerichtet (gleiche Blickrichtung/Ausschnitt), Belichtung und Weißabgleich normalisiert, ggf. manuell nachjustiert. Wird dauerhaft gespeichert (`cutout.png` + `adjust.json`) und mit dem aktuellen Standard-Hintergrund angezeigt. |
| **Version** | Aus dem Master abgeleitete Ausgabe: anderes Format/Auflösung/Seitenverhältnis/Hintergrund (Ausgabeprofil, immer aktuell berechnet) oder KI-Version (Veredelung, Kleidungswechsel – gespeichert, neu erzeugbar) |
| Ausgabeprofil | Benannte Vorgabe: Seitenverhältnis, Breite, DPI, Format, Hintergrund, Retusche-Typ, Dateinamen-Schema |
| Einladung | Einmal-Link, mit dem eine Person ohne Konto ihr Foto selbst aufnimmt und abgibt |
| Anbindung | Automatische Ablage/Übermittlung an Zielsysteme (SMB, SFTP, WebDAV, Webhook, API) |

## 3. Rollen

| Rolle | Darf |
|---|---|
| Admin | alles: Benutzer, Einstellungen, Protokoll, Verzeichnis pflegen/importieren, Anbindungen |
| Bearbeitung (editor) | aufnehmen, einladen, freigeben, Portraits bearbeiten/löschen – nur in eigenen Bereichen |
| Nur lesen (viewer) | Übersicht, Verzeichnis, Galerie ansehen und exportieren |
| Gast (Einladungslink) | eigenes Foto aufnehmen, prüfen lassen, abgeben oder verzichten |

## 4. Funktionale Anforderungen

### 4.1 Verzeichnis (Personen) – führend
| ID | Anforderung | Status |
|---|---|---|
| VZ-01 | Personen werden **zuerst im Verzeichnis** erfasst: Vorname, Nachname, **Nummer (Pflicht, eindeutig, Schlüssel)**, Gruppe, Abteilung/Bereich, E-Mail, Mobilnummer | ✔ 1.0 (SP-62) |
| VZ-02 | Nummer kann korrigiert, aber nicht entfernt werden | ✔ 1.0 |
| VZ-03 | Import aus CSV/Excel mit automatischer Spaltenerkennung, Umzuordnung, Probelauf; Nummer-Spalte Pflicht; Abgleich über Nummer; leere Zellen überschreiben nichts | ✔ 1.0 (SP-32, SP-62) |
| VZ-04 | Import als vollständige Liste: fehlende Personen werden als Austritt **vorgeschlagen**, nie automatisch | ✔ 1.0 (SP-40) |
| VZ-05 | Tabelle mit **sortierbaren Spalten** und **Filter je Spalte**: Nummer, Nachname, Vorname (Textsuche), Gruppe, Abteilung (Mehrfachauswahl), Kontakt, Status | ✔ 1.0 (SP-64) |
| VZ-06 | Aktionen je Zeile: **aktuelle Aufnahme löschen**, **neuen Einladungslink mit einem Klick senden** (E-Mail, sonst WhatsApp, sonst Link kopieren), aufnehmen, bearbeiten | ✔ 1.0 (SP-64) |
| VZ-07 | Mehrfachauswahl im Verzeichnis (Links gesammelt, Druckbogen) – auf Wunsch entfernt; Links je Zeile, Druckbögen über die Galerie | ✕ 1.1 |
| VZ-08 | Status je Person: Portraits, Link offen, Erinnerung fällig, Foto veraltet, verzichtet, ausgetreten, Nummer fehlt | ✔ 1.0 |
| VZ-09 | Austritt mit Nachfrist (Standard 30 Tage), danach automatische Löschung von Person und Bildern; sofortiges Löschen möglich | ✔ 1.0 (SP-40) |
| VZ-10 | Datenauskunft je Person als ZIP (DSGVO Art. 15) | ✔ 1.0 |
| VZ-11 | „Kein Foto“: Person verzichtet → keine Erinnerungen, offene Links ungültig | ✔ 1.0 (SP-45) |
| VZ-12 | Verzicht mit professionellem **Standard-Avatar** (männlich/weiblich/neutral, Person wählt) | ✔ 1.10.0 (SP-57), alle Ausgabewege 1.15.0 (SP-74) |
| VZ-13 | Bestandsfotos per ZIP importieren, Zuordnung über Nummer/Name im Dateinamen, Probelauf (seit 1.3 Verwaltung → Bestandsfotos) | ✔ 1.0 (SP-47) |

### 4.2 Aufnahme (Studio)
| ID | Anforderung | Status |
|---|---|---|
| AU-01 | Person aus dem Verzeichnis wählen (Suche Name/Nummer, Tastatur) oder per Link `/?person=<id>` vorwählen | ✔ 1.0 (SP-62) |
| AU-02 | **Ausnahme:** neue Person nur mit Vor-/Nachname erfassen → wird nach erfolgreicher Verarbeitung im Verzeichnis angelegt; Nummer wird später nachgetragen oder beim Import über den Namen verknüpft | ✔ 1.0 (SP-62) |
| AU-03 | Kamera (Rückkamera), Datei/Galerie, Live-Kamera mit Führung (HTTPS); Live-Kamera startet auf der Hauptkamera (kein Ultraweitwinkel), Objektiv wählbar | ✔ 1.0 (SP-09), Objektiv 1.9.0 |
| AU-03b | Live-Kamera: Freigabe vorab ankündigen, bei Fehlern Ursache und Weg zur Freigabe je Gerät, erneut versuchen; Hinweis bei schräg gehaltenem Handy | ✔ 1.33 (SP-92, SP-94) |
| AU-04 | Vorprüfung im Browser (Schärfe, Helligkeit, Gesicht) vor dem Upload | ✔ 1.0 (SP-21) |
| AU-05 | HEIC-Fotos (iPhone) | ✔ 1.0 |
| AU-06 | Kiosk-/Fotobox-Modus (Tablet am Empfang): Gerät per `/kiosk` einrichten (eigene Anmeldung endet), Personalnummer + Nachname -> kurzlebige Einladung -> Aufnahme, automatische Rückkehr nach Abgabe/Untätigkeit, Widerruf in den Einstellungen (ADR-042) | ✔ 1.31 |

### 4.3 Einladungen (Selbstaufnahme)
| ID | Anforderung | Status |
|---|---|---|
| EI-01a | Einwilligungstext nennt die konkreten Verwendungszwecke der aktiven Anbindungen der Gruppe (Feld „Verwendungszweck“ je Anbindung); gespeichert wird genau der gezeigte Text | ✔ 1.18 (SP-86) |
| EI-01 | Nur an Personen aus dem Verzeichnis; Einmal-Link (Token im URL-Fragment), Gültigkeit 14 Tage | ✔ 1.0 (SP-30, SP-62) |
| EI-02 | Versand per E-Mail, WhatsApp (Click-to-Chat) oder Link; je Person gilt nur der neueste Link | ✔ 1.0 |
| EI-03 | Prüfung vor Abgabe mit Tipps; Abgabe nur, wenn die Prüfung ok ist; Einwilligung (Mitarbeitende) | ✔ 1.0 |
| EI-03b | Bei Ablehnung genau eine Hauptursache mit Handlungsanweisung zuerst; Fortschritt während der Verarbeitung | ✔ 1.22 (SP-85) |
| EI-04 | Automatische Erinnerungen; „Foto veraltet“ lädt neu ein | ✔ 1.0 (SP-37, SP-41) |
| EI-05 | Self-Service „Neues Foto anfordern“ (/neu) | ✔ 1.0 (SP-28) |
| EI-06 | Versand über Teams/Slack | ○ SP-52 (Vorschlag) |

### 4.4 Bildverarbeitung: Master
| ID | Anforderung | Status |
|---|---|---|
| BV-01 | Pipeline: Laden/EXIF-Drehung → Gesicht + Landmarks (YuNet) → Ausrichten auf Standardrahmen (gleiche Augenhöhe/Blickrichtung) → Freistellen (BiRefNet-lite, Saumkorrektur) → Weißabgleich (neutrale Nicht-Haut-Flächen) → Belichtung (begrenzt) → Qualitätsprüfung | ✔ 1.0 |
| BV-02 | Ergebnis wird als **Master** gespeichert (freigestellt, normalisiert); Anzeige mit aktuellem Standard-Hintergrund | ✔ 1.0 (ADR-010, ADR-027) |
| BV-03 | Hautton wird **nie** angeglichen; nur Belichtung (begrenzt), Weißabgleich, Ausschnitt, Hintergrund | ✔ 1.0 (ADR-003) |
| BV-04 | Master manuell nachjustieren (Zoom, Verschieben, Drehen) + Kommentar | ✔ 1.0 (SP-46) |
| BV-07 | Hinweis „Augen geschlossen“ (ADNet-Landmarken + OFIQ-EyesOpen), nicht sperrend, Schwelle einstellbar, hautton-fair geprüft | ✔ 1.21 (SP-53) |
| BV-06 | Prüflauf über die gespeicherten Portraits (nur lesend, lokal): Ausschnitt-Einheitlichkeit + Freistellungsfehler, Vergleich je Modell | ✔ 1.20 (SP-61) |
| BV-05 | Freistellungsmodell in den Einstellungen wählbar (Qualität / Tempo) | ✔ 1.5 (SP-54) |
| BV-05b | Drittes, sehr sparsames Freistellungsmodell (MODNet, ~0.8 GB) wählbar; Download mit fester Revision + SHA-256, Golden- und Hautton-Fairness-Tests je Modell | ✔ 1.32 (SP-113) |

### 4.5 Versionen und Neu-Erzeugung
| ID | Anforderung | Status |
|---|---|---|
| BV-01b | Speicherbremse: schweres Freistellungsmodell nur bei genug freiem RAM (Standard 8000 MB), sonst isnet; wirksames Modell in /healthz und Einstellungen sichtbar | ✔ 1.19.1 (SP-90) |
| VE-01a | Ausgabeprofil mit höchster Dateigröße (KB): Qualität, dann Breite werden automatisch gesenkt (Anbindung, öffentliche URL, Export) | ✔ 1.19 (SP-60) |
| VE-01 | Versionen mit anderer Auflösung, Seitenverhältnis, DPI, Format, Hintergrund und Retusche-Typ werden aus dem Master über **Ausgabeprofile** erzeugt – ohne neue Aufnahme, immer mit aktuellem Stand (neuer Hintergrund wirkt sofort) | ✔ 1.0 (SP-31, SP-35) |
| VE-02 | KI-Versionen (Veredelung, **Kleidungswechsel**) entstehen aus dem Master mit Standard-Hintergrund und werden gespeichert, gekennzeichnet (IPTC/XMP) und als „KI“ markiert | ✔ 1.1 (SP-65) |
| VE-03 | Galerie zeigt je Aufnahme **Master und Versionen**; KI-Versionen, deren Grundlage (Hintergrund, Prompt, Kleidung) sich geändert hat, gelten als „veraltet“ | ✔ 1.1 (SP-65) |
| VE-04 | **Neu-Erzeugung** einer KI-Version für ein Bild oder für alle (nur veraltete / alle) als Hintergrundauftrag mit Fortschritt und Kostenhinweis vorab | ✔ 1.1 (SP-65) |
| VE-05 | Kleidungswechsel nur mit ausdrücklicher Option; Sammel-Neuerzeugung mit Kleidung nur für Bilder, bei denen er schon gewählt war | ✔ 1.1 (SP-65) |
| VE-06 | KI-Version entfernen → Master gilt wieder | ✔ 1.1 (SP-65) |
| VE-07 | Galerie zeigt alle Bilder einer Person mit Label aktuell / pendent / alt | ✔ 1.2 |
| VE-08 | Kleidungs-Version mit eigenem, einstellbarem Label (z. B. „Sakko & Hemd“) | ✔ 1.2 |
| VE-09 | Je Bild KI-Veredelung und Kleidungs-Version nebeneinander, einzeln erzeugen/entfernen; Standard-Ausgabe Kleidung > Veredelung > Master, Version beim Export wählbar | ✔ 1.3 (SP-67) |
| VE-11 | Veredelung immer zuerst; Kleidungs-Version nur, wenn eine Veredelung existiert, und auf deren Basis erzeugt (neue Veredelung -> Kleidung veraltet) | ✔ 1.6 (ADR-030) |
| VE-12 | Kleidungsvorgabe wahlweise als Beschreibung oder per 1–4 Vorgabebild(ern) (Gesicht der Vorlage wird beim Hochladen entfernt) | ✔ 1.11.0 (SP-76, ADR-032) |
| VE-14 | Mehrere Kleidungsstile (Unterversionen), Vorauswahl je Bereich (mehrere/keiner), pro Foto einzeln erzeugen/entfernen, Export nach Versionen filterbar; Avatare werden beim Export immer mitgeliefert | ✔ 1.13.0 (SP-79, ADR-034) |
| VE-13 | Bild-KI-Anbieter wählbar: OpenAI (aktiv) oder lokale KI über ComfyUI (Qwen-Image-Edit, FLUX.1 Kontext) mit Verbindungstest | ✔ 1.12.0 vorbereitet (SP-77, ADR-033) |
| VE-10 | Hintergrund im Galerie-Detail wechseln wirkt sofort auf Master, KI-Veredelung und Kleidung (lokale Freistellung der KI-Versionen); Standard-Hintergrund-Wechsel ohne KI-Neuerzeugung | ✔ 1.4 |
| UI-10 | Menü: Export eigener Punkt; Verwaltung (Benutzer, Bestandsfotos, KI-Versionen, Protokoll); Einstellungen in Bereiche geteilt; Verzeichnis-Aktionen als Symbole mit Farbcode | ✔ 1.3 (SP-67) |

### 4.6 Galerie, Freigabe, Export
| ID | Anforderung | Status |
|---|---|---|
| GA-01 | Galerie mit Filtern (Person, Gruppe, Status, neu), Detailansicht, Vorschau je Hintergrund/Profil | ✔ 1.0 |
| GA-02 | Freigabe-Workflow für Einladungsfotos (zu prüfen → freigegeben/abgelehnt mit Nachricht) | ✔ 1.0 (SP-38) |
| GA-03 | Freigabe je Gruppe ein-/ausschaltbar (Standard: an) | ✔ 1.0 (SP-38) |
| GA-04 | Export einzeln / ZIP (nur neue, alle), Dateinamen-Schema, Druckbogen-PDF mit Schnittmarken | ✔ 1.0 (SP-31, SP-35, SP-36) |
| GA-06 | Galerie zeigt je Bild Master + KI-Versionen; Klick auf das Foto im Verzeichnis öffnet die Galerie mit allen Bildern der Person | ✔ 1.7 (SP-71) |
| GA-07 | Älteres Bild manuell auf „aktuell“ setzen (wirkt in Galerie, Verzeichnis, Anbindungen, Druck), bis ein neueres dazukommt | ✔ 1.7 (SP-71) |
| GA-08 | Galerie sortierbar (Nachname = Standard, Vorname, Nummer, Datum, Status), Personalnummer sichtbar und suchbar | ✔ 1.7 (SP-71) |
| GA-05 | Zielsysteme (Größe, Format, DPI, Dateiname, Ablage) je Ziel konfigurierbar | ◐ Ausgabeprofile/Anbindungen; Lücken SP-60 |

### 4.7 Anbindungen und API
| ID | Anforderung | Status |
|---|---|---|
| AN-01 | Automatische Ablage bei Änderungen nach SMB, SFTP, WebDAV; Webhook | ✔ 1.0 (SP-43) |
| AN-02 | REST-API mit API-Tokens; feste öffentliche Bild-URLs je Person (widerrufbar, HMAC) | ✔ 1.0 |

### 4.8 Übersicht, Administration, Oberfläche
| ID | Anforderung | Status |
|---|---|---|
| AD-01 | Übersicht: Abdeckung je Gruppe/Bereich, offene Arbeit (zu prüfen, ohne Portrait, Links, Erinnerungen, veraltet, Nummer fehlt) | ✔ 1.0 (SP-39) |
| AD-02 | Benutzer mit Rollen und Bereichen; 2FA (TOTP), für Admins Pflicht-Hinweis | ✔ 1.0 (SP-42) |
| AD-02b | **Passkeys (WebAuthn):** Anmeldung ohne Passwort oder als zweiter Faktor, erfüllt 2FA-Pflicht; Verwaltung im Profil, Admin-Reset entfernt sie (ADR-040) | ✔ 1.29 |
| AD-02c | **Passkey-Reserve:** Hinweis im Profil bei nur einem Passkey ohne Authenticator-App; Mail an Konto und Admins, wenn Passkeys hinzugefügt oder entfernt werden | ✔ 1.32 (SP-108) |
| AD-03 | Konto ohne Bereich sieht nur eigene Uploads; „alles“ nur Admins | ✔ 1.8 (SP-56, ADR-031) |
| VZ-14 | Import erkennt Titelzeilen vor den Spaltenüberschriften (CSV/Excel) | ✔ 1.8 (SP-73) |
| VZ-16 | Mehrfachaktionen: gefilterte Personen auswählen, dann E-Mail-Einladung / Links / Austritt / sofort löschen für alle | ✔ 1.14.0 (SP-80) |
| VZ-15 | Import übernimmt Eintritts-/Austrittsdatum: Austritt bis heute sofort vermerkt, künftiger Austritt wirkt am Stichtag | ✔ 1.8 (SP-73, ADR-031) |
| AD-04 | Protokoll (Audit-Log) aller ändernden Aktionen | ✔ 1.0 |
| AD-05 | Einstellungen: externe Adresse, Proxys, Hintergründe, Prüf-Schwellen, KI (Schalter, Modell, Key verschlüsselt, Prompts je Gruppe), E-Mail, Vorlagen, Erinnerungen, Aufbewahrung | ✔ 1.0 |
| AD-06 | Navigation als Seitenleiste in der Reihenfolge des Ablaufs (Übersicht, Verzeichnis, Aufnehmen, Einladungen, Galerie; Verwaltung), professioneller heller Look, mobil per Menü | ✔ 1.0 (SP-63) |
| AD-07 | Branding (Logo, Name, Farbe) und Sprachen DE/FR/IT/EN | ○ SP-58 |
| AD-08 | Versionsnummer der App sichtbar (Navigation, `/api/version`) | ✔ 1.0 |

### 4.9 KI (optional, OpenAI)
| ID | Anforderung | Status |
|---|---|---|
| KI-01 | Hauptschalter, Modell, Key (verschlüsselt) in den Einstellungen; jeder Aufruf wird gezählt (Tokens/Kosten) | ✔ 1.0 (SP-33) |
| KI-02 | An OpenAI werden nie Namen übermittelt; Einladungsfotos immer veredelt, im Studio abwählbar | ✔ 1.0 (ADR-014) |
| KI-03 | KI-Bilder sind in den Metadaten gekennzeichnet (IPTC DigitalSourceType, AI Act) | ✔ 1.0 (SP-44) |
| KI-03a | KI-Kennzeichnung in jedem Ausgabeweg: Export/ZIP (auch Hintergrundtausch, jeder Kleidungsstil), Anbindungen, öffentliche URL/API (Header `X-AI-Edited`), Druckbogen (sichtbarer Hinweis + PDF-Metadaten) | ✔ 1.16 (SP-69/81) |
| KI-04 | KI-Anbieter offen: OpenAI, weiterer OpenAI-kompatibler Cloud-Dienst (https, eigener Key), lokal Qwen-Image-Edit / FLUX.1 Kontext / eigener ComfyUI-Workflow; Lizenz-/Datenschutzhinweis je Modell in den Einstellungen | ✔ 1.32 (SP-105) |

## 5. Nicht-funktionale Anforderungen

| ID | Anforderung |
|---|---|
| NF-01 | **Speicher:** LXC mit 8 GB RAM; Tests/Messungen ≤ 5–6 GB Spitze, Speicherwächter; keine parallelen Inferenzen; ONNX-Arena aus |
| NF-02 | **Datenschutz:** Fotos sind Personendaten. Portraits bleiben bis zum Austritt (+ Nachfrist); Entwürfe begrenzt (`PS_RETENTION_HOURS`); Zugriff auf Bilder nur über die Tabelle `portraits`; keine Kundenbilder an Dritte außer der optionalen KI ohne Namen |
| NF-03 | **Speicherung:** dauerhaft nur der Master (`cutout.png`, `adjust.json`) und KI-Versionen; alle übrigen Versionen werden beim Abruf/Export berechnet (ADR-010) |
| NF-04 | **Fairness:** Prüfungen und Normalisierung dürfen keine Hauttöne benachteiligen; Fairness-Tests am Testkorpus |
| NF-05 | **Sicherheit:** Login mit Rate-Limit, 2FA, Rollen/Bereiche serverseitig geprüft, Geheimnisse verschlüsselt bzw. nur in `.env`, Einladungs-Token nur gehasht gespeichert |
| NF-05b | **Internet-Betrieb (v1.23, SP-95):** CSP ohne Inline-Skripte, Sicherheits-Kopfzeilen, Body-/Pixelgrenzen, nur Fotoformate, Angriffserkennung mit IP-Sperre und Alarm, Passwort-Sperrliste, Sicherheits-Check; Anleitung `docs/SECURITY.md` |
| NF-05c | **Sitzungen:** Höchstdauer (`PS_SESSION_HOURS`, 12 h) und Leerlaufgrenze (`PS_SESSION_IDLE_HOURS`, 8 h, 0 = aus); Anzahl aktiver Sitzungen im Profil, „überall abmelden“ (v1.32, SP-107) |
| NF-05d | **DOM-XSS:** Trusted Types per CSP erzwungen, Oberfläche ohne HTML-/Skript-Senken (Test) (v1.32, SP-109) |
| NF-06 | **Qualitätssicherung:** `scripts/run-tests.sh` (Lint, Unit, API, Qualitätsmetriken) grün vor jedem Commit |
| NF-07b | **Installation/Doku (v1.24, SP-96):** Installer für Debian/Ubuntu (curl oder Checkout, Update, Probelauf), öffentliche Doku (Handbuch, Installation, Hardware, Architektur, Tests, Lizenzen) |
| NF-07c | **Lizenz/Datenschutz-Doku (v1.25, SP-99):** AGPL-3.0, `docs/DATENSCHUTZ.md`, `docs/GRUNDSAETZE.md`; Entwicklungsunterlagen nicht im öffentlichen Repo – ✔ 1.25 |
| NF-07d | **Quellcode-Angebot (v1.26, SP-100, AGPL §13):** Link „Quellcode (AGPL-3.0)“ auf allen Seiten (auch ohne Anmeldung) über `/source`; Ziel in den Einstellungen änderbar (nur Admins, http/https), Vorgabe Projekt-Repository – ✔ 1.26 |
| NF-07 | **Betrieb:** systemd-Dienst, Port 8000, hinter Nginx Proxy Manager; Hintergrund-Scheduler für Erinnerungen, Löschungen, Anbindungen |
| NF-08 | **Bedienbarkeit:** Handy-tauglich, Tastaturbedienung und Fokus-Ringe, Texte auf Deutsch |
| NF-08c | **Organisationsname (v1.27, SP-58a):** auf Einladungs-/Anfrageseite und als `{organisation}` in Nachrichten; eine Zeile, ≤ 80 Zeichen, sicher als Text ausgegeben – ✔ 1.27 |
| NF-08d | **Sprachen der Einladungsseite (v1.28, SP-58b Teil 1):** DE/FR/IT/EN, Wahl nach Browser oder per Sprachwahl (Eigennamen, `lang` am `<html>`), Einwilligung in der angezeigten Sprache mit Sprachcode gespeichert; Deutsch ist Quelle und Rückfall – ✔ 1.28 |
| NF-08e | **Selbstanmeldung und Server-Fehler mehrsprachig (v1.29, SP-58b Teil 2):** `/neu` mit derselben Sprachwahl; Fehler der öffentlichen Seiten tragen einen stabilen Code (`X-PS-Error`), die Seite zeigt die Übersetzung, sonst den deutschen Text; Erklärfilm je Sprache (`/howto/<lang>.svg`) – ✔ 1.29 |
| NF-08f | **Nachrichten in der Sprache der Person (v1.30, SP-58b Teil 4):** Sprache je Person im Verzeichnis/Import; Einladung, Erinnerung, Ablehnung (E-Mail/WhatsApp) und Startsprache der Einladungsseite folgen ihr; Vorlagen je Sprache, Auswahlregel ADR-041 – ✔ 1.30 |
| NF-08b | **Erscheinungsbild (v1.25, SP-101):** Logo (Koralle/Tinte/Creme) in Navigation, Anmeldung, Einladung, README; Favicon, Touch-Icon, Web-App-Manifest; Akzentfarben erfüllen WCAG AA (Test `tests/test_branding.py`); Arbeitsfläche bleibt neutral grau (Farbbeurteilung der Portraits) – ✔ 1.25 |
| NF-08g | **Barrierefreie Formularfehler (v1.31.1, SP-111):** Anmeldung, /neu, Kiosk: „Fehler:“ vorn, `aria-invalid` + `aria-describedby` nur im Fehlerfall, Fokus aufs erste Feld (WCAG 3.3.1/3.3.3) – ✔ 1.31.1 |
| NF-08a | **Barrierefreie Aufnahme:** Kamera-/Prüfhinweise als Statusmeldungen (WCAG 4.1.3), Live-Kamera-Ansagen gedrosselt, Fehler als Alarm, Schaltflächen ≥ 24 px (2.5.8) – ✔ 1.17 (SP-72) |

## 6. Ablauf (Soll)

1. Person im **Verzeichnis** erfassen (oder importieren) – Nummer ist der Schlüssel.
2. **Aufnahme** im Studio oder per **Einladungslink** (Selbstaufnahme mit Prüfung).
3. Pipeline erzeugt den **Master** (bereinigt: Standardrahmen/Blickrichtung, Belichtung, Weißabgleich, freigestellt).
4. Optional **Freigabe**, optional **KI-Version** (Veredelung/Kleidung).
5. **Versionen** für Zielsysteme über Ausgabeprofile; Anbindungen legen sie automatisch ab.
6. Neuer Hintergrund / neues Profil → Versionen sind sofort aktuell; neue Kleidung / neuer KI-Prompt →
   **Neu-Erzeugung** der KI-Versionen für ein Bild oder alle.
7. Austritt → Nachfrist → automatische Löschung.

## 7. Versionierung

Semantic Versioning `MAJOR.MINOR.PATCH`; Quelle der Wahrheit: `portrait_studio/__init__.py` (`__version__`).
- MINOR: neue Funktionen (ein oder mehrere SP), PATCH: Fehlerbehebungen, MAJOR: inkompatible Änderungen an API/Daten.
- Jede Version: Eintrag im `CHANGELOG.md`, Git-Tag `vX.Y.Z`, Spezifikation aktualisiert (Status-Spalte).
