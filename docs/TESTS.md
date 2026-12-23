# Teststrategie und Testkatalog

Dieses Dokument beschreibt, wie Portrait-Studio geprüft wird: welche Grundsätze gelten, wie der Testlauf
aufgebaut ist, welche Testarten es gibt, woher die Testbilder stammen und welche Testdatei was prüft.
Alle Angaben beziehen sich auf den Stand **v1.23.0** (440 Tests in 51 Testdateien).

## Inhalt

1. [Grundsätze](#1-grundsätze)
2. [Der Testlauf: `scripts/run-tests.sh`](#2-der-testlauf-scriptsrun-testssh)
3. [Testarten](#3-testarten)
4. [Testkorpus](#4-testkorpus)
5. [Testkatalog](#5-testkatalog)
6. [Qualitätssicherung außerhalb von pytest](#6-qualitätssicherung-außerhalb-von-pytest)
7. [Neue Tests schreiben](#7-neue-tests-schreiben)

---

## 1. Grundsätze

| Grundsatz | Umsetzung |
|---|---|
| **Kein Commit bei rotem Testlauf** | `scripts/run-tests.sh` endet mit Exit-Code ≠ 0, sobald Lint, ein Test oder der Live-Smoke-Test fehlschlägt. Vor dem Abschluss jedes Sub-Projekts läuft `--all`. |
| **Speichergrenze einhalten** | Die Referenzumgebung hat 8 GB RAM. Tests stellen standardmäßig mit dem leichten Modell `isnet-general-use` (~1–1,4 GB) frei, nicht mit BiRefNet-lite (~6,7 GB). Ein Speicherwächter bricht pytest bei mehr als 5500 MB ab (Exit 3), bevor das Betriebssystem den Prozess beendet. Testläufe werden nie parallel gestartet. |
| **Keine echten KI-Aufrufe** | Eine automatisch aktive Fixture schaltet die OpenAI-Anbindung in jedem Test ab und ersetzt den OpenAI-Client durch eine Klasse, die sofort einen Fehler wirft. Tests, die KI-Abläufe prüfen, setzen eine Attrappe ein. |
| **Keine externen Dienste** | Mailversand (SMTP), WebDAV, Webhooks, SFTP/SMB und die lokale Bild-KI (ComfyUI) werden in den jeweiligen Tests durch Attrappen ersetzt (z. B. `httpx.MockTransport`, eigene SMTP-Klasse). Das ist eine Konvention, keine technische Netzsperre – nur OpenAI ist technisch gesperrt. |
| **Keine personenbezogenen Testbilder** | Es werden ausschließlich frei lizenzierte Bilder verwendet (Public Domain, CC0; für den Zusatzsatz „Augen geschlossen“ auch CC BY / CC BY-SA, nie NC). Fotos von echten Nutzerinnen und Nutzern der App kommen nie in Tests. |
| **Fairness ist testbar** | Die Regel „Hautton wird nicht normalisiert“ ist nicht nur Absicht, sondern wird mit festen Tests über alle Hautton-Gruppen abgesichert (siehe [3.5](#35-hautton-fairness-tests)). |
| **Kennzahlen statt Pixelvergleich** | Regressionstests vergleichen fachliche Kennzahlen (Augenposition, Belichtungsfaktor, Weißabgleich, Saum, Prüfbefunde, Hautton) mit Toleranzen. Pixelgenaue Vergleiche würden bei jeder Bibliotheks- oder Modellversion brechen. |

---

## 2. Der Testlauf: `scripts/run-tests.sh`

### 2.1 Aufrufe

| Aufruf | Inhalt | Wann |
|---|---|---|
| `scripts/run-tests.sh` | Lint + alle Tests **ohne** Marker `slow` (388 Tests) | nach jeder Änderung |
| `scripts/run-tests.sh --all` | Lint + **alle** Tests (440) + Live-Smoke-Test gegen den laufenden Dienst | vor jedem Commit eines Sub-Projekts / Release |
| `scripts/run-tests.sh --heavy` | nur die `slow`-Tests (52) mit dem schweren Freistellungsmodell BiRefNet-lite | optional, einzeln, nur mit ≥ 7500 MB freiem RAM |

Der Lauf startet nicht, wenn bereits ein pytest-Prozess desselben Benutzers läuft (Exit 2).

### 2.2 Stufen

1. **Lint** – `ruff check portrait_studio tests scripts`. Regeln aus `pyproject.toml`: `E`, `F`, `W` (pycodestyle/
   pyflakes), `I` (Import-Sortierung), `B` (bugbear), `UP` (pyupgrade); Zeilenlänge 130, Ziel Python 3.13.
   Bewusst ausgenommen: `E702` (kompakte Tests) und `B008` (FastAPI-Idiom `File()`/`Form()` als Standardwert).
2. **pytest** – ein einziger Lauf. Ohne `--all` mit `-m "not slow"`, mit `--all` ohne Filter. `slow` markiert
   Tests mit echten Modellen und echten Fotos (Testkorpus, echte Freistellung, ADNet).
3. **Live-Smoke-Test** (nur `--all`) – prüft den laufenden Dienst auf `localhost:8000` von außen per `curl`:
   - `GET /healthz` antwortet (Version, konfiguriertes und wirksames Freistellungsmodell);
   - `POST /api/process` **ohne** Anmeldung → `401`;
   - ein temporäres Admin-Konto `_smoke` mit Zufallspasswort wird angelegt und meldet sich an;
   - `POST /api/process` **mit** Anmeldung → `200` (übersprungen, falls weniger als 2000 MB frei sind);
   - Vorschau im Format 2:3 aus der gespeicherten Vorlage → `200`; Einzel-Export 1:1 auf Weiß → `image/jpeg`;
   - Einladungslink für eine temporäre Verzeichnis-Person erzeugen und **ohne** Anmeldung öffnen → `200`;
   - Testbild, Testperson und Testkonto werden danach wieder gelöscht.
4. **Report** – Ergebnis jeder Stufe steht in `docs/TEST_REPORT.md` (letzter Lauf, mit Commit-Kennung und
   gemessener Speicherspitze). `--heavy` schreibt nach `docs/TEST_REPORT_HEAVY.md`.

### 2.3 Dauer und Speicher (letzter vollständiger Lauf)

| Lauf | Ergebnis | Dauer | Speicherspitze pytest |
|---|---|---|---|
| `--all` (Freistellung isnet) | 439 bestanden, 1 übersprungen, Smoke grün | ~10 min (583 s) | ~2 GB (1962 MB) |

Der eine übersprungene Test ist gewollt: Für das Korpusbild mit Profilaufnahme wird die Augenposition nicht geprüft,
weil das Foto ohnehin abgelehnt wird (siehe `test_alignment_on_target`).

### 2.4 Voraussetzungen

| Was | Wofür | Fehlt es … |
|---|---|---|
| Python-venv `.venv` mit `requirements.txt` (enthält `pytest`, `ruff`) | alles | Lauf startet nicht |
| `scripts/fetch-models.sh` (YuNet-Gesichtsdetektor, Freistellungsmodell, ADNet-Landmarken, Testbild `astronaut.png`) | Pipeline-, API- und Qualitätstests | Tests mit `astronaut.png` werden übersprungen; ohne ADNet überspringt der Augen-Fairness-Test |
| `python -m scripts.fetch_corpus` (Testkorpus, ~60 MB, nicht im Git) | Golden-/Fairness-Tests, Teile der Augen- und Browser-Tests | betroffene Tests werden übersprungen |
| `node` (optional) | Tests der Browser-Logik | betroffene Tests werden übersprungen |
| laufender Dienst auf Port 8000 | Live-Smoke-Test (`--all`) | Lauf wird **rot** |

---

## 3. Testarten

### 3.1 Unit-Tests der Pipeline

Jede Pipeline-Stufe (`portrait_studio/pipeline/`) ist eine reine Funktion und hat mindestens einen Test für das
erwartete Verhalten und einen für einen Fehler- oder Grenzfall: Laden (EXIF-Drehung, HEIC, Verkleinern, Müll-Dateien),
Gesichtserkennung, Ausrichtung (Augen auf Sollposition, auch über verschiedene Bildgrößen), Belichtung (begrenzt,
linear, szenenabhängig), Weißabgleich (Farbstich, farbige Kleidung, Haare ausgenommen), Freistellung und Kanten
(`test_matting.py` arbeitet mit synthetischen Szenen bekannter Wahrheit: Foto = α·Vordergrund + (1−α)·Hintergrund),
Komposition, Retusche, Qualitätsprüfung und „Augen geschlossen“.

Damit die Tests ohne großes Modell laufen, ersetzt die Fixture `fake_seg` die Freistellung durch eine Ellipse im
unteren Bildteil (berührt den oberen Rand nicht). Nur wenige Tests nutzen die echte Freistellung (Marker `slow`).

### 3.2 API-Tests

Die HTTP-Schnittstelle wird mit dem FastAPI-`TestClient` geprüft – ohne laufenden Server, mit eigener Test-Datenbank
und eigenen Ordnern in einem temporären Verzeichnis je Test. Schwerpunkte:

- **Zugang**: Login, Sitzungen, Rate-Limits, Zwei-Faktor-Anmeldung (RFC-6238-Testvektor, Replay-Schutz,
  Wiederherstellungscodes), API-Tokens, öffentliche Bild-URLs (HMAC, widerrufbar).
- **Rollen und Rechte**: admin/editor/viewer, Sichtbarkeit je Bereich („deny by default“), Menü je Rolle.
- **Abläufe**: Einladungen ohne Login (Abgabe nur bei bestandener Prüfung, danach ungültig), Freigabe-Workflow,
  Verzicht auf ein Foto, Austritt mit Nachfrist, Erinnerungen, „Foto veraltet“, Self-Service, Personenverzeichnis und
  Importe, Ausgabeprofile, Druckbogen, Anbindungen, Datenauskunft und Einwilligungsnachweis.
- **Sicherheit** (`test_security.py`): Content-Security-Policy passend zu den Inline-Skripten, keine Inline-Event-
  Handler, HSTS nur über HTTPS, Ablehnung schreibender Anfragen von fremder Herkunft, Body-Grenze (auch bei
  Chunked-Übertragung), Pixelbombe vor dem Dekodieren, nur Fotoformate, Angriffserkennung mit Alarm und IP-Sperre
  (Proxys/Loopback nie gesperrt, abgelaufene Sitzungen führen nicht zur Sperre), Passwort-Sperrliste, Sicherheits-
  Check nur für Admins. Pfad-Traversal wird zusätzlich in `test_api.py` und beim ZIP-Import geprüft.
- **KI-Kennzeichnung** (EU AI Act Art. 50): KI-bearbeitete Bilder tragen in jedem Ausgabekanal die IPTC-Kennzeichnung
  im XMP bzw. den Header `X-AI-Edited`; unbearbeitete nicht.

### 3.3 Browser-Logik mit node

Teile der Oberfläche enthalten Logik, die vor dem Upload im Browser läuft. Diese wird mit `node` ausgeführt, ohne
Browser und ohne npm-Pakete: kleine Treiber in `tests/js/` laden die Original-Skripte aus `portrait_studio/static/`
und geben Ergebnisse als JSON zurück, die pytest auswertet.

| Treiber | Geprüfte Funktion |
|---|---|
| `precheck_check.js` | `analyze()` aus `precheck.js` – Vorprüfung (unscharf, dunkel, überstrahlt, zu klein) |
| `busy_check.js` | `busyStep()` aus `precheck.js` – Fortschrittsanzeige während der Verarbeitung |
| `livecam_check.js` | `framingHints()` aus `livecam.js` – Bildaufbau-Hinweise der Live-Kamera |
| `livecam_announce_check.js` | `announceStep()` aus `livecam.js` – Sprachansagen ohne Wiederholungsflut |
| `livecam_lens_check.js` | `backCameras()`/`pickLens()` aus `livecam.js` – Objektivwahl |
| `nav_check.js` | `nav()` aus `app.js` mit Mini-DOM – sichtbare Menüpunkte je Rolle |

Ist `node` nicht installiert, werden diese Tests übersprungen (nicht rot).

### 3.4 Qualitätsmetriken und Golden-Werte am Testkorpus

`test_corpus.py` lässt die komplette Pipeline über jedes Bild des Testkorpus laufen (einmal je Bild, Ergebnis wird
zwischengespeichert) und vergleicht mit Sollwerten:

| Kennzahl | Toleranz |
|---|---|
| Prüfbefunde (Warnungen) | exakt gleich |
| Belichtungsfaktor | ± 0,05 |
| Weißabgleich-Faktoren je Kanal | ± 0,05 |
| Vordergrundanteil | ± 0,03 |
| Saum (Halo-Index auf dunklem Hintergrund) | höchstens 4 schlechter |
| Augenposition (x/y) im Ergebnis | ± 0,01 |
| relativer Augenabstand | ± 0,05 |
| Hautton L\*a\*b\* im Gesichtsoval des Ergebnisses | ± 3 je Kanal |

Zusätzlich gelten feste Invarianten unabhängig von den Golden-Werten: Brauchbare Fotos landen mit den Augen
innerhalb ± 2,5 % der Bildbreite/-höhe auf der Sollposition, der Augenabstand liegt bei 85–115 % des Sollwerts; die
Profilaufnahme wird als einziges Bild mit `head_turned` blockiert.

Golden-Werte gibt es **je Freistellungsmodell**: `tests/corpus/golden-isnet-general-use.json` (Standardlauf) und
`tests/corpus/golden.json` (BiRefNet-lite, nur `--heavy`). Passt das konfigurierte Modell nicht zur Golden-Datei,
werden die Korpus-Tests übersprungen statt falsch rot.

### 3.5 Hautton-Fairness-Tests

Die Ethikregel des Projekts lautet: Belichtung, Weißabgleich, Ausschnitt und Hintergrund werden vereinheitlicht,
**der Hautton der Person nicht**. Anlass für die festen Tests war ein Befund am Testkorpus: eine frühere Belichtung
zielte auf eine feste Gesichtshelligkeit und hellte dunkle Gesichter um bis zu +15 L\* auf (ADR-016 in
[`DECISIONS.md`](DECISIONS.md)). Seitdem richtet sich die Belichtung nach den Lichtern der ganzen Szene.

Der Testkorpus ordnet jedes Bild einer von drei Hautton-Gruppen zu: **hell** (8), **mittel** (5), **dunkel** (8).
Ein Test stellt sicher, dass jede Gruppe mindestens 4 Bilder behält.

| Test | Kriterium |
|---|---|
| `test_dark_skin_not_lightened` (Korpus) | Kein Gesicht der Gruppe „dunkel“ wird um 6 L\* oder mehr aufgehellt; im Mittel unter 2 L\* (gemessen: +0,2). |
| `test_exposure_not_biased_by_skin_tone` (Korpus) | Mittlerer Belichtungsfaktor der Gruppe „dunkel“ höchstens 0,05 über dem der Gruppe „hell“; kein dunkles Gesicht am oberen Anschlag. |
| `test_no_dark_rejection_for_normally_lit_dark_skin` (Korpus) | Kein Bild der Gruppe „dunkel“ erhält `too_dark` oder `too_bright`. |
| `test_retouch_keeps_skin_tone` (Korpus) | Retusche „light“: \|ΔL\*\| < 2, \|Δa\*\| und \|Δb\*\| < 0,5 im Gesicht; mittleres ΔL\* der Gruppen „dunkel“ und „hell“ unterscheidet sich um weniger als 1. |
| `test_exposure_independent_of_skin_tone`, `test_local_contrast_keeps_skin_tone` (synthetisch) | Gleiche Szene mit dunklem bzw. hellem Gesicht ergibt denselben Belichtungsfaktor; Feinkontrast verschiebt die mittlere Helligkeit um weniger als 3. |
| `test_dark_skin_in_lit_scene_not_too_dark` (synthetisch) | Dunkle Haut in normal beleuchteter Szene löst keinen Dunkel-Befund aus. |
| `test_retouch.py` (synthetisch, Gruppen hell/mittel/dunkel) | Glättung lässt a\*/b\* und mittlere Helligkeit gleich; helle und dunkle Haut werden gleich behandelt; Augenweiß/Zähne werden nur aufgehellt, wenn sie deutlich heller als die **eigene** Haut sind; Haut um die Augen bei dunkler Haut wird nicht aufgehellt. |
| `test_no_backlit_for_frontally_lit_face_any_skin_tone` (synthetisch, 3 Stufen) | Gegenlicht-Hinweis entsteht nicht durch dunkle Haut bei Licht von vorne. |
| `test_normally_lit_any_skin_tone_no_hints` (node, 3 Stufen) | Die Browser-Vorprüfung bewertet das ganze Foto: normal beleuchtete dunkle Haut löst keinen Dunkel-Hinweis aus. |
| `test_open_and_closed_eyes_separated_fairly_across_skin_tones` (Korpus) | siehe 3.6 |

Helligkeitsschwellen der Fotoprüfung sind bewusst **nicht** einstellbar, damit die Fairness-Regel nicht per
Einstellung ausgehebelt werden kann (ADR-019).

### 3.6 Kalibrierung „Augen geschlossen“

Der Hinweis „Augen geschlossen“ nutzt 98 ADNet-Landmarken und die EyesOpen-Formel aus OFIQ (Referenzimplementierung
zu ISO/IEC 29794-5). Ein früherer Ansatz mit nur 5 Landmarken wurde verworfen, weil er schmale Augen nicht fair von
geschlossenen trennen konnte (ADR-020). Die Schwelle liegt bei **64** statt der OFIQ-Mitte 50; sie wurde an
18 geschlossenen und 35 offenen Augen aller Hautton-Gruppen kalibriert (Lücke zwischen 60 und 68, ADR-036).

`test_eyes.py` prüft:

- **immer**: die Formel an synthetischen Landmarken (Sigmoid-Mitte, weit offen, geschlossen, „das kleinere Auge
  zählt“), die Einbindung in die Fotoprüfung (Hinweis mit Tipp, standardmäßig **nicht** sperrend, still übersprungen
  ohne Modell), die Einstellbarkeit der Schwelle und die Lizenzangaben des Zusatzsatzes;
- **mit Modell und Korpus**: Offene Augen aus dem Testkorpus (21 Bilder) lösen in **keiner** Hautton-Gruppe einen
  Hinweis aus, geschlossene Augen aus `tests/corpus/eyes_manifest.json` (12 Bilder: hell 5, mittel 3, dunkel 4)
  werden in **jeder** Gruppe erkannt. Beide Sätze müssen alle drei Gruppen abdecken. Ausnahme mit Absicht: ein
  Korpusbild mit stark gesenktem Blick (Lider halb zu) soll den Hinweis auslösen.

### 3.7 Live-Smoke-Test

Siehe [2.2](#22-stufen), Stufe 3. Er prüft das, was Unit- und API-Tests nicht sehen: den tatsächlich laufenden
Dienst mit seiner Konfiguration, den echten Login-Ablauf über HTTP, die Verarbeitung mit dem Modell des Dienstes und
den anonymen Einladungszugang.

### 3.8 `--heavy`: BiRefNet-lite

BiRefNet-lite liefert die feinsten Haarkanten, braucht aber ~6,7 GB Speicher. `--heavy` startet nur, wenn mindestens
7500 MB frei sind, hebt den Speicherwächter auf 7300 MB an, lässt die Freistellung beim konfigurierten Modell und
führt nur die `slow`-Tests aus (Korpus gegen `golden.json`, echte Freistellung, Augenprüfung). Der Lauf ist optional
und darf nie parallel zu anderen Tests oder Inferenzen laufen. Auf Systemen mit 8 GB RAM wählt der Dienst über die
Speicherbremse ohnehin das leichte Modell (ADR-035).

---

## 4. Testkorpus

### 4.1 Herkunft und Lizenzen

| Satz | Manifest | Bilder | Lizenzen | Quelle |
|---|---|---|---|---|
| Hauptkorpus | `tests/corpus/manifest.json` | 21 | CC0 (19), Public Domain (2) | Wikimedia Commons |
| Zusatz „Augen geschlossen“ | `tests/corpus/eyes_manifest.json` | 12 | CC BY-SA 4.0 (9), CC BY 4.0 (2), CC BY 3.0 (1) | Wikimedia Commons |
| Einzelbild `astronaut.png` | `tests/fixtures/SOURCES.md` | 1 | Public Domain (NASA) | scikit-image |

Jeder Manifest-Eintrag enthält Dateiname, Titel, Commons-Seite, Download-URL, Lizenz, Autor, SHA-256-Prüfsumme,
Hautton-Gruppe und Tags. Tests prüfen die Vollständigkeit der Manifeste (Commons-Quelle, freie Lizenz, nie „NC“,
Autor, Prüfsumme, gültige Gruppe).

### 4.2 Aufbau

Der Hauptkorpus deckt typische Handy- und Alltagssituationen ab, nicht nur Studiofotos. Tags (Mehrfachnennung):
außen, Brille, heller/dunkler/farbiger/unruhiger Hintergrund, kleines Gesicht, Bokeh, warmes Licht, wenig Licht,
Gegenlicht, älter, Lachen, farbige Kleidung, Hut, Mütze, Kopfschmuck, Bart, Glatze, Halbtotale, enger Ausschnitt,
Studio-Referenz. Ein Bild ist bewusst eine Profilaufnahme und muss abgelehnt werden.

### 4.3 Laden

```bash
.venv/bin/python -m scripts.fetch_corpus            # lädt beide Sätze nach data/corpus/ (nicht im Git)
.venv/bin/python -m scripts.fetch_corpus --update-hashes   # nur nach bewusster Prüfung geänderter Commons-Dateien
```

Das Skript lädt nur, was fehlt oder dessen Prüfsumme nicht stimmt, und bricht bei abweichender Prüfsumme ab
(Commons-Dateien können überschrieben werden). Bei Drosselung durch Commons (HTTP 429) wartet es zunehmend länger.

### 4.4 Golden-Werte neu schreiben

Golden-Werte werden **nur nach einer bewussten Änderung** der Bildverarbeitung neu geschrieben – nie, um einen roten
Test „grün zu machen“:

```bash
.venv/bin/python -m scripts.corpus_golden            # Tabelle + Kontaktbogen data/qa/corpus_sheet.jpg
# Kontaktbogen ansehen (Original | Ergebnis je Bild): Kanten, Farbstich, Kopfposition, Hautton
.venv/bin/python -m scripts.corpus_golden --write    # schreibt die Golden-Datei des konfigurierten Modells
```

Die Fairness-Invarianten (3.5) hängen nicht von den Golden-Werten ab und lassen sich so nicht „wegschreiben“.

---

## 5. Testkatalog

Anzahl = gesammelte Tests laut `pytest --collect-only` (parametrisierte Fälle einzeln gezählt).
„slow“ = davon mit Marker `slow` (nur in `--all`/`--heavy`). „node“ = braucht `node`, sonst übersprungen.

| Datei | Bereich | Zweck | Tests |
|---|---|---|---:|
| `test_2fa.py` | Zugang | Zwei-Faktor-Anmeldung (TOTP): RFC-6238-Testvektor, Einrichtung, Login in zwei Schritten, Replay-Schutz, Wiederherstellungscodes, Admin-Pflicht, Zurücksetzen; Geheimnis nie im Klartext | 6 |
| `test_adjust.py` | Bearbeitung | Ausschnitt manuell nachjustieren (Zoom/Position/Drehung) mit Grenzen, Vorschau ohne Speichern, Zurücksetzen, Kommentar | 6 |
| `test_admin_gallery.py` | Verwaltung | Profil, Benutzerverwaltung und Galerie | 28 |
| `test_ai_disclosure.py` | KI | KI-Kennzeichnung in jedem Ausgabekanal (ZIP, Druckbogen, öffentliche URL, Anbindungen) je Kleidungsstil | 2 |
| `test_ai_label.py` | KI | IPTC-Kennzeichnung (XMP DigitalSourceType) nur bei KI-bearbeiteten Bildern | 3 |
| `test_ai_settings.py` | KI | Bild-KI-Einstellungen: Schalter, Modell, verschlüsselter Key, Token-Zähler, Kosten | 5 |
| `test_api.py` | API | Grundfunktionen der API (Gesundheit, Startseite, Verarbeitung, kein Gesicht, Pfad-Traversal); stellt die gemeinsamen Fixtures bereit | 7 |
| `test_api_access.py` | Zugang | API-Tokens (Bearer, nur lesen, gehasht) und öffentliche Bild-URLs (HMAC, widerrufbar) | 3 |
| `test_approval.py` | Abläufe | Freigabe-Workflow: „zu prüfen“, Export-/Drucksperre, Freigeben, Ablehnen mit neuem Link | 5 |
| `test_audit.py` | Sicherheit | Audit-Log: Einträge, keine Geheimnisse, nur Admins lesen, Bereinigung | 6 |
| `test_auth.py` | Zugang | Login, Sitzungen, Zugriffsschutz, Rate-Limits, Benutzer-CLI | 19 |
| `test_avatar.py` | Abläufe | Standard-Avatar bei Verzicht auf ein Foto (deterministisch, keine Hautfarbe, Zugriffsrechte) | 6 |
| `test_clothing_refs.py` | KI | Kleidung per Vorgabebild: Gesicht der Vorlage wird abgeschnitten, max. 4 Bilder, nur Admins | 5 |
| `test_clothing_styles.py` | KI | Mehrere Kleidungsstile, Vorauswahl je Bereich, Export-Filter, sichere Varianten-Schlüssel | 6 |
| `test_corpus.py` | Qualität/Fairness | Golden-Regression und Hautton-Fairness über den Testkorpus (alle slow) | 48 |
| `test_declined.py` | Abläufe | „Kein Foto“: Verzicht über Link oder Verwaltung, Folgen für Erinnerungen/Übersicht | 4 |
| `test_directory_lead.py` | Verzeichnis | Verzeichnis im Lead: Nummer als Pflichtschlüssel, Einladungen nur an Verzeichnis-Personen | 7 |
| `test_exit.py` | Abläufe | Austritt mit Nachfrist und Löschung, rückgängig, Ausschluss aus Versand/Export/Druck, HR-Abgleich | 6 |
| `test_eyes.py` | Qualität/Fairness | „Augen geschlossen“: OFIQ-Formel, Einbindung, Fairness über Hauttöne (1 slow) | 5 |
| `test_gallery_current.py` | Verwaltung | Galerie je Person, Sortierung, älteres Bild als „aktuell“ markieren | 2 |
| `test_generative.py` | KI | „Kleidung vereinheitlichen“ nur ausdrücklich pro Foto, gekennzeichnet, nie bei Einladungen | 3 |
| `test_hint_priority.py` | Fotoprüfung | Bei Ablehnung genau eine Hauptursache zuerst; Fortschrittsschritte (teils node) | 7 |
| `test_import_dates.py` | Verzeichnis | Excel-Import mit Titelzeilen sowie Eintritts-/Austrittsdatum | 3 |
| `test_invites.py` | Abläufe | Einladungslinks: Aufnahme ohne Login, Abgabe nur nach bestandener Prüfung, danach ungültig | 21 |
| `test_livecam_js.py` | Browser (node) | Live-Kamera: Bildaufbau-Hinweise, Ansagen, Objektivwahl, Einbindung in die Seiten | 11 |
| `test_local_ai.py` | KI | Lokale Bild-KI über ComfyUI gegen simulierten Server; OpenAI bleibt Standard | 8 |
| `test_matting.py` | Pipeline | Kantenverfeinerung und Farbsaum-Entfernung an synthetischen Szenen; Modell-Serialisierung (1 slow) | 10 |
| `test_nav_js.py` | Browser (node) | Menü je Rolle (Regressionstest für leeres Admin-Menü) | 3 |
| `test_openai_switch.py` | KI | OpenAI-Veredelung ein-/ausschaltbar (Hauptschalter, Key, Opt-in pro Foto), nie echt gesendet | 9 |
| `test_output_presets.py` | Ausgabe | Ausgabeprofile: Standardprofile, Validierung, exakte Größe, DPI, Dateinamen-Schema | 10 |
| `test_persons.py` | Verzeichnis | Personenverzeichnis: CRUD, Import CSV/XLSX, Verknüpfung, Austritt, Versand der Links | 12 |
| `test_photo_import.py` | Verzeichnis | Bestandsfotos aus ZIP: Zuordnung, Probelauf, ZIP-Sicherheit (`..`, Beifang, Grenzen) | 4 |
| `test_pipeline.py` | Pipeline | Alle Pipeline-Stufen mit Normal- und Grenzfall, End-to-End, Konsistenz über Bildgrößen (2 slow) | 26 |
| `test_precheck_js.py` | Browser (node) | Browser-Vorprüfung: unscharf, dunkel, überstrahlt, zu klein, Fairness über Hauttöne | 8 |
| `test_preset_maxkb.py` | Ausgabe | Höchste Dateigröße je Profil (z. B. ≤ 100 KB) in allen Ausgabewegen | 2 |
| `test_printsheet.py` | Ausgabe | Druckbogen-PDF: Layouts, Raster, Seitenzahl, Platzhalter, Rechte | 5 |
| `test_privacy.py` | Datenschutz | Einwilligungsnachweis (Text + Version) und Datenauskunft je Person als ZIP | 4 |
| `test_qacheck.py` | Qualität | Prüflauf über echte Portraits: Maskenkennzahlen, nur lesend, ohne Namen | 2 |
| `test_quality.py` | Fotoprüfung | Keine Fehlalarme bei gutem Bild; Erkennung von unscharf, dunkel, Kopf am Rand, zu klein, Drehung/Nicken | 8 |
| `test_reminders.py` | Abläufe | Erinnerungen und Scheduler mit injizierter Uhr, Höchstzahl, Fehlerfälle | 7 |
| `test_retouch.py` | Pipeline/Fairness | Leichte Retusche: Hautton bleibt, gleiche Behandlung heller/dunkler Haut, Profile und Export | 16 |
| `test_roles.py` | Zugang | Rollen admin/editor/viewer und Sichtbarkeit je Bereich | 4 |
| `test_security.py` | Sicherheit | Schutzschicht für den Internet-Betrieb (CSP, Kopfzeilen, Body-/Pixelgrenzen, Angriffserkennung, Passwortregeln) | 24 |
| `test_seg_setting.py` | Pipeline | Freistellungsmodell in den Einstellungen wählbar, wirkt ohne Neustart; BiRefNet wird dabei nie geladen | 6 |
| `test_selfservice.py` | Abläufe | Self-Service-Seite: gleiche Antwort für bekannte/unbekannte Angaben, Mail-Grenzen, IP-Limit | 6 |
| `test_settings.py` | Verwaltung | Admin-Einstellungen: externe Adresse, Proxys, KI-Prompts, SMTP (Passwort verschlüsselt), Vorlagen | 8 |
| `test_stale.py` | Abläufe | „Foto veraltet“ je Gruppe, Wochen-Mail, automatische Einladung | 3 |
| `test_stats.py` | Verwaltung | Übersicht: Abdeckung je Gruppe/Bereich; Zahlen passen zu den Listen | 2 |
| `test_targets.py` | Anbindungen | Ordner, WebDAV, Webhook, SFTP/SMB (Attrappen): Soll-Zustand, Filter, Backoff, Signatur, Geheimnisse | 10 |
| `test_upload_checks.py` | Fotoprüfung | Tipps je Befund, Gegenlicht hautton-unabhängig, einstellbare Schwellen und sperrende Befunde | 10 |
| `test_versions.py` | KI | Master + Versionen: KI-Versionen neu erzeugen, „veraltet“, entfernen | 9 |
| **Summe** | | 51 Dateien | **440** |

Davon `slow`: 52 (`test_corpus.py` 48, `test_pipeline.py` 2, `test_matting.py` 1, `test_eyes.py` 1).

---

## 6. Qualitätssicherung außerhalb von pytest

| Werkzeug | Zweck | Ergebnis |
|---|---|---|
| `python -m scripts.qa_render [--bg …]` | **Visuelle QA**: rendert alle Testbilder aus `tests/fixtures/` mit allen Hintergründen (Transparenz auf Schachbrett). Bei jeder Änderung an der Pipeline werden die Bilder angesehen: Kanten, Farbstich, Kopfposition, Artefakte. | `data/qa/<bild>__<hintergrund>.jpg`, Kontaktbogen `data/qa/_sheet.jpg` |
| `python -m scripts.corpus_golden` | Kennzahlen und **Kontaktbogen des Testkorpus** (Original \| Ergebnis), Grundlage für bewusste Golden-Updates | `data/qa/corpus_sheet.jpg` |
| `python -m scripts.seg_benchmark [--models …]` | **Modellvergleich Freistellung**: Modelle × Kantenbehandlung, mit Laufzeit, Anteil weicher Kantenpixel und Saum-Index. Die Kennzahlen sind nur Indizien – bewertet wird visuell. | `data/qa/seg_benchmark.jpg`, `.json` |
| `python -m scripts.qa_real` | **Prüflauf über die echten Portraits** einer Installation: Maskenkennzahlen (halbtransparent, Löcher, Flecken, Anschnitt) je Modell. Nur lesend, ohne Namen, Ergebnis bleibt lokal unter `data/` und geht nie an externe Dienste oder ins Git. Speicherbedarf < 500 MB, kann neben dem Dienst laufen. | `data/qa/real/report.md`, `report.json`, `sheet.jpg` |
| `scripts/audit-deps.sh` | **Abhängigkeits-Audit** mit `pip-audit` (PyPI/OSV) in einer Wegwerf-Umgebung; die App-venv bleibt unverändert. Monatlich und vor jedem Release; Netzzugang nötig. Exit ≠ 0 bei Funden; bewertete Funde stehen in [`SECURITY.md`](SECURITY.md). | Ausgabe im Terminal |
| Sicherheits-Check in der App | Einstellungen → Allgemein → „Sicherheit“: Ampel für HTTPS, Proxy, 2FA-Pflicht, Admins ohne 2FA, Alarm-Mails, Schlüssel; gesperrte IPs und Alarme der letzten 7 Tage. Checkliste vor dem Freischalten in [`SECURITY.md`](SECURITY.md). | Oberfläche (nur Admins) |

`data/` ist vom Git ausgeschlossen – keine dieser Ausgaben landet im Repository.

---

## 7. Neue Tests schreiben

**Ort und Benennung.** Eine Datei `tests/test_<thema>.py` mit Kopf-Docstring (welches Sub-Projekt, was geprüft wird).
Testnamen beschreiben das erwartete Verhalten, z. B. `test_dark_skin_not_lightened`. Jedes Akzeptanzkriterium
eines Sub-Projekts soll einem Test zugeordnet werden können.

**Gemeinsame Fixtures und Helfer.**

| Name | Herkunft | Wirkung |
|---|---|---|
| `anon` | `tests/test_api.py` | Nicht angemeldeter `TestClient` mit eigener Test-DB, eigenen Ordnern, frischen Rate-Limitern, Freistellungs-Attrappe und den Konten `anna` (Benutzer) und `admin` |
| `client` | `tests/test_api.py` | wie `anon`, als `anna` angemeldet |
| `login(c, name)` | `tests/test_api.py` | meldet einen Client als `name` an |
| `restrict(name, units)` | `tests/test_api.py` | schränkt ein Konto auf Bereiche ein |
| `admin` | in mehreren Dateien lokal definiert | als `admin` angemeldeter Client (`login(TestClient(api.app), "admin")`) |
| `fake_seg` | `tests/conftest.py` | Freistellungs-Attrappe (Ellipse) statt Modell |
| `astronaut_bytes` | `tests/conftest.py` | Testbild als Bytes; überspringt, wenn es fehlt |
| `encode(rgb)` | `tests/conftest.py` | NumPy-Bild → JPEG/PNG-Bytes für synthetische Testbilder |
| `nr()`, `dir_person(name)` | `tests/conftest.py` | eindeutige Personennummer; Person direkt im Test-Verzeichnis anlegen |

Fixtures aus `test_api.py` werden importiert:

```python
from .test_api import PW, anon, client, login, restrict  # noqa: F401 – Fixtures
```

**Regeln.**

- **Keine Netz- und KI-Aufrufe.** OpenAI ist technisch gesperrt; Tests, die KI-Abläufe prüfen, schalten die KI per
  `monkeypatch` ein und ersetzen die Veredelungsfunktion durch eine Attrappe. Für HTTP-Dienste `httpx.MockTransport`,
  für Mail eine eigene SMTP-Klasse verwenden.
- **Synthetische Bilder bevorzugen.** Wo möglich mit NumPy/OpenCV eine Szene mit bekannter Wahrheit erzeugen. Für
  Fairness-Aussagen immer mehrere Hautton-Stufen parametrisieren (z. B. dunkel/mittel/hell).
- **Echte Modelle nur mit `@pytest.mark.slow`.** Schwere Modelle nie im Standardlauf laden; BiRefNet-lite nur unter
  `--heavy`. Neue Testbilder nur mit freier Lizenz und Quellenangabe (`tests/fixtures/SOURCES.md` bzw. Manifest).
- **Speicher im Blick behalten.** Der Speicherwächter bricht bei 5500 MB ab. Kein `pytest-xdist`, keine parallelen
  Läufe. Zwischendateien in `tmp_path` anlegen und große Dateien sofort wieder löschen – liegt das temporäre
  Verzeichnis auf einem RAM-Laufwerk (tmpfs), zählt es zum Speicherverbrauch.
- **Externe Werkzeuge optional halten.** Tests, die `node`, das Korpus oder ein Modell brauchen, mit `skipif`
  überspringen, wenn es fehlt – nie rot werden lassen.
- **Golden-Werte** nur bewusst neu schreiben (siehe [4.4](#44-golden-werte-neu-schreiben)).
- Am Ende `scripts/run-tests.sh` (bzw. `--all` vor dem Abschluss) – erst bei **GRÜN** committen.
