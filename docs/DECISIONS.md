# Architektur-Entscheidungen (ADR-Kurzform)

## ADR-001 Normalisieren statt generieren (2026-11-10)
Kontext: Generative Headshots (BetterPic-Stil) verändern Gesichter subtil. Für Ausweise/Teamseiten zählt Echtheit.
Entscheidung: Standard-Pipeline arbeitet deterministisch auf den Originalpixeln (Ausrichtung, Freistellung,
Belichtung, Hintergrund). Generative OpenAI-Veredelung nur als optionale, gekennzeichnete Stufe.
Bestätigt durch Vorbild betterportrait.ch: "KI-gestützt, aber nicht generativ", Person bleibt unverändert; Generatives nur als Zusatzoption.

## ADR-002 Lokale Modelle: OpenCV YuNet + rembg (2026-11-10)
YuNet (~230 KB ONNX) liefert Gesicht + 5 Landmarks auf CPU in Millisekunden, keine schwere Abhängigkeit (mediapipe
hat auf Python 3.13 unsichere Wheels). rembg (ONNX Runtime CPU) für Freistellung; Modell konfigurierbar
(`PS_SEG_MODEL`, Default `isnet-general-use`; Kandidat für Haare: `birefnet-portrait`, siehe SP-07).
GPU (Radeon 880M) wird vorerst nicht genutzt – ROCm in LXC aufwändig; CPU reicht für Einzelbilder.

## ADR-003 Hautton bleibt erhalten (2026-11-10)
Belichtungskorrektur ist auf Faktor 0.75–1.35 begrenzt und zielt auf die *Gesamthelligkeit des Gesichts*,
Weißabgleich mit begrenzter Stärke. Keine Angleichung der Hautfarbe zwischen Personen.

## ADR-004 Freistellung auf dem Original, dann gemeinsame Transformation (2026-11-10)
Maske wird auf dem (verkleinerten) Originalbild berechnet und mit derselben affinen Transformation wie das Foto
in den Zielrahmen gebracht. So bekommen außerhalb des Fotos liegende Bereiche Alpha 0 (statt verschmierter Ränder).

## ADR-005 Weißabgleich nur über neutrale Nicht-Haut-Flächen (2026-11-10, SP-18)
Kontext: Gray-World über die ganze Person erzeugte bei farbiger Kleidung einen Gegenfarbstich im Gesicht.
Entscheidung: Referenz sind nur Vordergrundpixel außerhalb Kopf/Haare/Hals, gewichtet nach Nähe zum
Neutralzentrum (Lab-Mean-Shift ab Grau). Ohne genügend neutrale Fläche wird nicht korrigiert. Die mittlere
Gesichtsfarbe darf sich durch den WB um höchstens 4 Lab-a/b-Einheiten verschieben (stützt ADR-003).
Haut wird bewusst *nie* als Weißreferenz verwendet.

## ADR-006 Farbsaum per Vordergrund-Schätzung, kein Guided Filter, Modell bleibt isnet (2026-11-10, SP-07)
Kontext: Heller Saum um Haare auf dunklem Hintergrund; Kandidaten: Modellwechsel, Guided Filter, Dekontamination.
Entscheidung: Blur-Fusion-Vordergrundschätzung standardmäßig an (deterministisch, ~0.1 s, behebt Saum).
Guided-Filter-Kantenverfeinerung nur als Option (am Testbild schädlich). Segmentierungsmodell bleibt
`isnet-general-use`; `u2net_human_seg` (2.5x schneller) als Kandidat nach SP-08. BiRefNet braucht mehr RAM (Q8).
Keine Modelle mit Nicht-kommerziell-Lizenz (RMBG-1.4).

## ADR-007 App-interner Login statt Authentik (2026-11-10, SP-16)
Kontext: App soll über NPM öffentlich erreichbar werden (Q5) und in andere Umgebungen deploybar sein (Q7).
Entscheidung: Login in der App selbst (SQLite, scrypt, serverseitige Sessions, HttpOnly/SameSite-Cookie,
Rate-Limits). Keine Abhängigkeit von Authentik/externem IdP; später optional per OIDC ergänzbar.
NPM nur als TLS-Terminierung/Reverse-Proxy; dessen IP muss in `PS_TRUSTED_PROXIES` stehen.

## ADR-008 Einladungslinks: Einmal-Token im URL-Fragment, Abgabe nur nach Prüfung (2026-11-10, SP-30)
Kontext: Mitarbeitende/Bewohnende sollen ohne eigenes Konto ihr Foto aufnehmen (Auftraggeber).
Entscheidung: Pro Person ein Zufallstoken (192 bit), in der DB nur als SHA-256. Link `/e#<token>`: das Fragment
erreicht nie den Server (keine Tokens in Access-Logs, Proxy-Logs oder Referer); die Seite schickt es als Header.
Die Person kann beliebig oft neu aufnehmen; abgegeben werden kann nur ein Entwurf ohne blockierende Warnung und
mit Einwilligung. Abgabe verbraucht den Link atomar; das Ergebnis gehört der einladenden Person.
Einladungs-Uploads gehen nie an OpenAI (kein Konto, Bewohnende/Q9, Kosten). **Abgelöst durch ADR-014.**

## ADR-009 Galerie: Besitz und Verzeichnis in SQLite, Bilder bleiben Dateien (2026-11-10, SP-23)
Kontext: Galerie über alle Bilder; bisher nur Job-Ordner mit meta.json. Beim Bereinigen zeigte sich: SQLite vergibt
IDs gelöschter Konten neu – ein neues Konto hätte über meta.json fremde Bilder "besessen".
Entscheidung: Tabelle `portraits` ist das Verzeichnis und die einzige Quelle für Besitz/Zugriff (owner mit
ON DELETE SET NULL; verwaiste Portraits sehen nur Admins). Bilddateien bleiben in data/jobs/<id>/.
Fertige Portraits bleiben bis zum Austritt der Person (Q10: `PS_PORTRAIT_RETENTION_DAYS=0`, Löschen über
"Person ausgetreten"), Entwürfe `PS_RETENTION_HOURS`.

## ADR-010 Nur die freigestellte Vorlage speichern, fertige Bilder beim Abruf erzeugen (2026-11-10, SP-31)
Kontext: Der Auftraggeber will Standard-Hintergründe zentral wechseln und später mit anderen Hintergründen/Formaten exportieren.
Entscheidung: Pro Portrait wird nur `cutout.png` (RGBA, ausgerichtet, normalisiert) gespeichert; Hintergrund, Format
(4:5/1:1/2:3) und Dateityp entstehen beim Anzeigen/Export (`render.py`, ~0.07 s). Vorschaubilder werden
zwischengespeichert (Cache-Schlüssel mit Hintergrund-Version). Der Standard-Hintergrund steht in `app_settings`.
Export setzt `portraits.exported` (für "nur neue"). Ausnahme KI-Veredelung: das Ergebnis lässt sich nicht von seinem
Hintergrund trennen -> `enhanced.jpg` wird zusätzlich gespeichert und behält seinen Hintergrund.
Hochgeladene Hintergründe sind Nutzdaten -> `data/backgrounds/` (gitignored), werden beim Upload neu kodiert.

## ADR-011 Einstellungen in der DB, Geheimnisse verschlüsselt, Proxys zur Laufzeit (2026-11-10, SP-23 Teil 2)
Kontext: Der Auftraggeber will Domain, SMTP (Q7) und KI-Prompts im Browser konfigurieren.
Entscheidung: `app_settings` (Schlüssel/Wert) mit Defaults im Code; leerer Wert = Standard. Das SMTP-Passwort wird
mit Fernet verschlüsselt, Schlüssel `PS_SECRET_KEY` nur in `.env` (600); die API gibt es nie zurück (write-only).
DB-Datei 600. Vertrauenswürdige Proxys kommen aus den Einstellungen (eigene Middleware `proxy.py`, 10 s Cache);
Proxy-Header von unbekannten IPs werden ignoriert, aber zur Übernahme angezeigt.
Q9: Für Bewohnende keine Einwilligungsabfrage (Vertrag) und KI erlaubt; Einladungslinks bleiben ohne KI (ADR-008).

## ADR-012 Personenverzeichnis mit eigener ID; WhatsApp per Click-to-Chat (2026-11-10, SP-32)
Kontext: Verzeichnis importierbar, Links an mehrere Personen per Mail oder WhatsApp (Auftraggeber).
Entscheidung: Tabelle `persons` (AUTOINCREMENT, Personalnummer eindeutig); Portraits/Einladungen verweisen per
`person_id` (Austritt löscht zuverlässig). Pro Versand ein neuer Link, ältere offene Links der Person werden
zurückgezogen (nur der zuletzt verschickte gilt). WhatsApp über `wa.me`-Links (kein Business-API-Konto, keine Kosten,
Versand bestätigt die einladende Person in ihrem WhatsApp). Mail synchron über SMTP aus den Einstellungen.
Ergänzung SP-33: auch OpenAI-API-Key und -Admin-Key liegen verschlüsselt in `app_settings` (Vorrang vor .env).

## ADR-013 Anbindungen: Soll-Zustand je Person, Warteschlange, TOFU, HMAC-URLs (2026-11-11, SP-43)
Kontext: Fotos sollen automatisch ins Dok-/Medikamentensystem (Freigabe, SFTP, WebDAV) bzw. Systeme benachrichtigen.
Entscheidung: Pro Ziel und Person genau eine Datei (neuestes freigegebenes Portrait im Ausgabeprofil des Ziels);
jede Änderung erzeugt einen "sync"-Auftrag, der den Soll-Zustand herstellt (schreiben/ersetzen/löschen) – idempotent,
robust gegen verpasste Ereignisse ("alle übertragen" heilt alles). Abarbeitung sofort im Hintergrund-Thread +
Scheduler-Wiederholungen mit Backoff. SFTP-Server-Schlüssel per Trust-on-first-use beim manuellen Test, danach
erzwungen. Webhooks HMAC-signiert. API-Tokens nur gehasht; öffentliche Bild-URLs als HMAC(PS_SECRET_KEY) –
wieder anzeigbar, ohne .env-Schlüssel nicht aus der DB ableitbar, widerrufbar.

## ADR-014 KI-Veredelung standardmäßig an, Übermittlung ohne Namen (2026-11-11)
Kontext: Der Auftraggeber: „eigentlich soll das immer aktiv sein, ausser im studio, wo man es aktiv ausschalten kann. die
übermittlung der daten in die usa soll ohne den personennamen geschehen.“
Entscheidung: Einladungsfotos (beide Gruppen) werden automatisch veredelt, sofern die KI in den Einstellungen an ist
(Hauptschalter bleibt). Veredelt wird erst NACH bestandener lokaler Prüfung (`process(enhance_if=…)`), damit
abgelehnte Fotos nichts kosten; jede Neuaufnahme ist ein neuer Aufruf (begrenzt durch `invite_tries_per_hour`).
Im Studio ist der Haken vorbelegt und abwählbar. KI-Fehler: Portrait ohne Veredelung, Hinweis nur für die
Verwaltung (Meta/Token-Zähler), nicht für die fotografierte Person. Die Einladungsseite weist auf die Bearbeitung hin.
An OpenAI gehen nur Bildpunkte (neu kodiertes PNG ohne EXIF/GPS/Textblöcke, Dateiname `portrait.png`) und der
Gruppen-Prompt; Platzhalter im Prompt werden nie ausgefüllt, kein `user`-Feld. Test: `test_request_to_openai_contains_no_name_or_metadata`.
Tests: echte OpenAI-Aufrufe sind zentral gesperrt (conftest `_no_real_openai`), KI dort standardmäßig aus.

## ADR-015 ONNX-Runtime ohne Speicher-Arena; BiRefNet nur optional (2026-12-09, SP-07b)
Kontext: BiRefNet lief im Benchmark-Prozess in den OOM (auch mit 16 GB). Ursache: die CPU-Arena von ORT gibt
Speicher nie frei und wächst je Inferenz (BiRefNet-lite: 7.5 GB nach Lauf 1, Lauf 2 OOM).
Entscheidung: Alle Freistellungs-Sessions ohne Arena/Memory-Pattern (`segment._session_options`) – gleich schnell,
Spitze isnet 1.7 -> 0.87 GB, Speicher geht nach jeder Inferenz zurück. BiRefNet-Modelle laufen im Dienst nur
einzeln (Lock, ~7 GB Spitze). Standardmodell bleibt `isnet-general-use`: BiRefNet-lite hat den kleinsten Saum
(12.2 vs. 18.4 auf navy) bei 6x Laufzeit (5.8 s), auf dem 512-px-Testbild nur leicht sichtbar besser.
Wechsel/„Qualitätsmodus“ erst nach SP-08 (hochauflösende, diverse Fotos). Wählbar per `PS_SEG_MODEL`.

## ADR-016 Belichtung nach der Szene, nicht nach dem Gesicht (2026-12-10, SP-08)
Kontext: Der Testkorpus zeigte, dass die Normalisierung Hauttöne angleicht – Verstoß gegen die Ethikregel in
GRUNDSAETZE.md: (1) Belichtung zielte auf eine feste Gesichtshelligkeit (dunkle Gesichter bis Faktor 1.35, L* 20 -> 34),
(2) CLAHE hob dunkle Gesichter lokal um bis zu +15 L*, (3) `too_dark` (Gesichtshelligkeit < 0.22) lag knapp über
normal belichteter dunkler Haut.
Entscheidung: Belichtungsfaktor aus den Lichtern des ganzen Fotos (98-%-Quantil -> 0.95), linear auf L*, begrenzt
0.75–1.35. Feinkontrast übernimmt nur den Detailanteil von CLAHE. `too_dark` nur bei Gesicht < 0.10 oder Gesicht
< 0.22 UND Szene ohne Lichter (< 0.60). Lieber ein Gegenlichtfoto durchlassen als dunkle Haut abweisen.
Folge: Dunkle Gruppe im Korpus ΔL* im Mittel +0.2 (vorher bis +15). Feste Tests in tests/test_corpus.py.
Konfiguration: `PS_EXPOSURE_WHITE_TARGET`, `PS_EXPOSURE_WHITE_QUANTILE` (ersetzt `PS_TARGET_FACE_LUMA`).

## ADR-017 BiRefNet-lite als Standard-Freistellung (2026-12-10, SP-08; ersetzt Modellteil von ADR-015)
Kontext: Im Korpus verlor isnet bei dunkler Kleidung vor dunklem Grund den Körper (`bart_anzug_dunkel`) und
hatte bei 15 von 20 Bildern den stärkeren Saum (z. B. 18.4 vs. 4.3).
Entscheidung: `seg_model = birefnet-general-lite`. Kosten: ~6 s statt ~1 s je Foto, ~7 GB Speicherspitze, im Dienst
nur eine Freistellung gleichzeitig (Lock, ADR-015). Rückweg ohne Codeänderung: `PS_SEG_MODEL=isnet-general-use`
in .env (dann überspringen die Golden-Tests). Frage an den Auftraggeber: Q14.

## ADR-018 Leichte Retusche nur auf Feinstruktur, als Retusche-Typ im Ausgabeprofil (2026-12-10, SP-20/SP-22)
Kontext: Vorbild betterportrait bietet Retusche; GRUNDSAETZE.md verbietet, den Hautton anzugleichen.
Entscheidung: `pipeline/retouch.py`, Stufen `none`/`light`, angewendet beim Rendern (Vorlage bleibt unverändert,
ADR-010), pro Ausgabeprofil (`output_presets.retouch`) oder ad hoc im Export wählbar. `light` = (1) nur der
Hochfrequenz-Anteil von L* in der Haut wird um 55 % gemindert (a*/b* und mittlere Helligkeit bleiben), (2) Glanz
über der lokalen Hauthelligkeit halbiert, (3) Augenweiß/Zähne +5/+6 L* max. und weniger gelb – nur Pixel, die
deutlich heller als die Haut der Person und farbarm sind (Schwelle relativ zur eigenen Haut -> fair).
Gesicht wird beim Rendern in der Vorlage neu erkannt (~0.3 s). Nicht auf KI-veredelte Bilder.
Folge: Korpus: |Δa*|,|Δb*| ≤ 0.08, ΔL* −0.0…−1.5 (nur Glanz), Mittel hell −0.76 / dunkel −0.29. Feste Tests in
tests/test_retouch.py + tests/test_corpus.py. Standard bleibt `none` (Profile ohne Retusche).

## ADR-019 Fotoprüfung: Tipps, Browser-Vorprüfung, einstellbare Schwellen (2026-12-10, SP-21)
Kontext: Fehlversuche kosten ~6 s Serverzeit und frustrieren; betterportrait prüft vor dem Upload.
Entscheidung: Vorprüfung im Browser (nie blockierend), jeder Befund mit Tipp, Schwellen für Schärfe/Neigung/
Drehung/Vergrößerung und die Liste blockierender Befunde in den Admin-Einstellungen; Studio-Ablehnung optional
(Standard aus – angemeldete Mitarbeitende entscheiden selbst). Gegenlicht nur als Hinweis über Glanzlichter im
Gesicht. Helligkeits-Schwellen bleiben fest, damit niemand die Fairness-Regel aus ADR-016 per Einstellung aushebelt.

## ADR-020 Kopfnicken ja, Augen-zu/Brillenreflex nein – nur faire Merkmale aus 5 Landmarks (2026-12-10, SP-15)
Kontext: SP-15 wünscht Yaw/Pitch, Augen-zu- und Brillenreflex-Erkennung. YuNet liefert nur 5 Punkte.
Messung am Korpus: Nicken (`pitch_ratio` = Lage der Nase zwischen Augen- und Mundlinie) frontal 0.52–0.63, klar
trennbar; reine Geometrie -> hautton- und lichtunabhängig. Augen-zu (Anteil dunkler/heller Pixel im Augenbereich)
und Brillenreflex (überstrahlte, farblose Pixel um die Augen) trennen NICHT: helle Haut ohne Brille erreicht dieselben
Werte wie Gläser mit Reflex, schmale Lidspalten würden als "geschlossen" gelten (Bias-Risiko).
Entscheidung: `head_pitched` als Hinweis (Schwellen 0.40/0.75, blockiert per Standard nicht, in den Einstellungen
blockierbar). Augen-zu/Brillenreflex werden NICHT heuristisch umgesetzt; erst mit einem Landmark-Modell mit
Lidpunkten (z. B. 68/478 Punkte, Eye-Aspect-Ratio) und Fairness-Prüfung am Korpus.

## ADR-021 Kein Farbabgleich über eine Gruppe (2026-12-10, SP-13)
Kontext: SP-13 wollte alle Bilder einer Gruppe auf einen gemeinsamen Weißpunkt/eine gemeinsame Helligkeit bringen.
Einheitlich ist bereits: Hintergrund (identisch komponiert), Weißabgleich auf neutral über Nicht-Haut-Flächen
(ADR-005), Belichtung nach der Szene (ADR-016), Ausschnitt/Augenposition. Was nach diesen Schritten zwischen den
Bildern noch verschieden ist, ist im Wesentlichen die Person selbst (Hautton, Haare, Kleidung).
Entscheidung: Kein zusätzlicher Gruppenabgleich – er würde genau diese Unterschiede angleichen und damit die
Hautton-Regel aus GRUNDSAETZE.md verletzen. SP-13 wird geschlossen; Ausreißer zeigt die Fotoprüfung (SP-21).

## ADR-022 Generative Kleidungsänderung nur als ausdrückliche Studio-Option (2026-12-10, SP-29)
Kontext: betterportrait bietet KI-Kleidungswechsel. GRUNDSAETZE.md: keine Identitätsveränderung durch generative KI
ohne ausdrückliche Option.
Entscheidung: Häkchen „Kleidung vereinheitlichen“ pro Foto, nur im Studio (angemeldet), nur zusammen mit der
KI-Veredelung; Zusatz-Prompt in den Einstellungen (Standard: dunkles Sakko, Gesicht/Hautton/Haare unverändert).
Kennzeichnung `ai_options: ["clothing"]` in meta/Datenauskunft, Hinweis im Ergebnis. Einladungen nie (die Person
kann dort nicht informiert zustimmen). Logo-Einblendung nicht umgesetzt (kein Bedarf bekannt).
Die unveränderte Vorlage bleibt gespeichert (SP-11: „Original ohne KI“).

## ADR-023 KI-Kennzeichnung über IPTC DigitalSourceType im XMP (2026-12-13, SP-44)
- Kontext: EU AI Act Art. 50 verlangt, KI-bearbeitete Bilder maschinenlesbar zu kennzeichnen; nachgelagerte
  Systeme (Intranet, CRM) sollen es erkennen können.
- Entscheidung: Jedes ausgelieferte Bild, das aus `enhanced.jpg` stammt (JPEG und PNG, Vorschau, Export,
  Anbindungen, öffentliche URL), bekommt XMP `Iptc4xmpExt:DigitalSourceType =
  compositeWithTrainedAlgorithmicMedia` + `dc:description`. Lokal bearbeitete Bilder (Freistellung,
  Belichtung, Retusche) bleiben unmarkiert – keine generative Veränderung. Kein C2PA: bräuchte Signatur-
  Zertifikat; später möglich.
- Folgen: Kennzeichnung geht verloren, wenn Zielsysteme Metadaten entfernen – sichtbarer Hinweis bleibt die
  Galerie-Markierung "KI". Druckbogen-PDF bleibt unmarkiert (gedrucktes Etikett).

## ADR-024 Freistellung bleibt auf der CPU – kein iGPU/NPU-Pfad (2026-12-13, SP-48)
- Kontext: iGPU Radeon 890M und NPU XDNA2 sind in LXC durchgereicht; Frage, ob sie die Freistellung beschleunigen.
- Messung (SP-48): WebGPU-EP läuft ohne Root (pip); isnet 0.36 s statt 0.95 s, Masken identisch. BiRefNet-lite
  läuft erst nach Graph-Umbau (Split→Slice) und braucht dann > 5 GB GPU-Speicher – abgebrochen.
  **GPU-Speicher (GTT) wird dem LXC-cgroup nicht angerechnet** und umgeht damit die 8-GB-Grenze.
  ROCm/MIGraphX und NPU (Ryzen AI/Vitis AI EP) brauchen Systempakete (root), AMD-Konto bzw. memlock unlimited.
- Entscheidung: CPU bleibt Standard und einziger Pfad im Dienst. Kein GPU-Code im Produkt.
- Folgen: Tempo-Frage bleibt bei Modellwahl (Q14/Q17). Neu bewerten, falls (a) ein GTT-Deckel für den Container
  möglich ist, (b) der Auftraggeber Tempo priorisiert (dann BiRefNet 768² auf iGPU oder NPU-Weg als eigenes SP).

## ADR-025 OFIQ nicht im Dienst; „Augen offen“ später schlank über ADNet-Landmarken (2026-12-13, SP-51)
- Kontext: OFIQ (BSI, Referenz ISO/IEC 29794-5) prüft normkonform u. a. Augen offen, Kopfhaltung, Ausleuchtung.
  ADR-020 hatte „Augen zu“ verworfen, weil 5 YuNet-Punkte schmale Augen nicht fair von geschlossenen trennen.
- Messung (SP-51): 0.75 s/Foto, 1.2 GB Spitze, ~1 GB dauerhaft; Lizenzen frei (MIT/Apache). Auf dem Korpus keine
  systematische Benachteiligung dunkler Haut; EyesOpen trennt sauber (auch schmale Augen = offen).
- Entscheidung: OFIQ nicht als Ganzes in den Dienst (Speicher neben BiRefNet, zweites ONNX Runtime, viele für Portraits
  unpassende Ausweis-Kriterien). Stattdessen SP-53: nur ADNet-Landmarken + OFIQ-EyesOpen-Formel als Hinweis.
- Folgen: Fotoprüfung bleibt vorerst wie gehabt; ADR-020 wird mit SP-53 neu bewertet.

## ADR-026 Verzeichnis im Lead, Nummer als Schlüssel (2026-12-13, SP-62)
- Kontext: Der Auftraggeber: Personen werden normalerweise zuerst im Verzeichnis erfasst (Name, Vorname, Nummer als Key);
  Ausnahme ist die Aufnahme im Studio (bestehende Person wählen oder Vor-/Nachname erfassen, Nummer folgt).
- Entscheidung: Vor-/Nachname als eigene Felder, `name` bleibt abgeleiteter Anzeigename (keine Änderung an Galerie,
  Exporten, Anbindungen). Nummer ist bei Erfassung im Verzeichnis und beim Import Pflicht und eindeutig; Personen aus
  der Aufnahme dürfen bis zur Verknüpfung ohne Nummer sein (Filter/Kachel „Nummer fehlt“). Verknüpfung beim Import
  über Vor-/Nachname + Gruppe nur gegen Personen ohne Nummer und nur bei eindeutigem Treffer.
  Einladungen nur an Verzeichnis-Personen.
- Folgen: API `POST /api/persons` ohne Nummer -> 400; `POST /api/invites` braucht eine Verzeichnis-Person.

## ADR-027 Master und Versionen (2026-12-13, SP-65)
- Kontext: Der Auftraggeber: Eine Aufnahme wird nach der Bereinigung (Standardhintergrund, Belichtung, gleiche Blickrichtung)
  als „Master“ gespeichert; Versionen (Auflösung/Seitenverhältnis, Hintergrund, Kleidung) werden davon abgeleitet und
  können später für ein Bild oder alle neu erzeugt werden.
- Entscheidung: Master = bereinigte, freigestellte Vorlage (`cutout.png` + `adjust.json`), angezeigt mit dem jeweils
  aktuellen Standard-Hintergrund. Versionen ohne KI (Format, Größe, Hintergrund, Retusche) werden weiterhin beim Abruf
  aus dem Master berechnet (ADR-010) – ein neuer Hintergrund wirkt damit sofort auf alle, ohne Neu-Erzeugung.
  KI-Versionen (Veredelung, Kleidungswechsel) werden aus dem Master gerendert, an die KI gegeben und gespeichert; ihre
  Grundlage (Hintergrund, Prompt, Kleidung) wird vermerkt, damit Änderungen sie als „veraltet“ markieren und eine
  Neu-Erzeugung (einzeln oder für alle) möglich ist.
- Folgen: kein zusätzliches gespeichertes Master-JPEG (spart Speicher, bleibt aktuell); Kosten der KI-Neuerzeugung
  werden vorab angezeigt; Kleidungswechsel bleibt ausdrückliche Option (ADR-022).

## ADR-028 Zwei KI-Versionen je Bild, Standard-Ausgabe (2026-12-13, SP-67)
- Kontext: Der Auftraggeber möchte zu einem Bild die KI-Veredelung UND zusätzlich eine Version mit vereinheitlichter Kleidung
  behalten (bisher ersetzte die Kleidungs-Version die Veredelung).
- Entscheidung: je Bild bis zu zwei gespeicherte KI-Versionen – `enhanced.jpg` (Veredelung) und `clothing.jpg`
  (Kleidung) –, je mit eigener Grundlage (`ai_versions` in meta.json) und eigenem „veraltet“. Ohne ausdrückliche Wahl
  nutzen Export, Anbindungen und Ausgabeprofile **Kleidung > Veredelung > Master** (die Kleidungs-Version wurde bewusst
  bestellt). Export und Detailansicht können die Version wählen (`variant`/`v` = ai | clothing | master).
  Neue Kleidungs-Versionen nur einzeln (ADR-022); Sammelaufträge erneuern vorhandene Versionen.
- Folgen: alte Ordner werden beim Start umgestellt (enhanced.jpg mit Kleidung -> clothing.jpg); bis zu zwei
  KI-Aufrufe je Bild bei „alle neu erzeugen“ (Vorschau zeigt Anzahl je Version).

## ADR-029 Hintergrund von KI-Versionen lokal tauschen (2026-12-13)
- Kontext: Der Auftraggeber möchte den Hintergrund in der Galerie „on the fly“ ändern – auch bei KI-Versionen, deren Hintergrund
  im KI-Bild eingebacken ist.
- Entscheidung: jede KI-Version wird einmalig lokal freigestellt (gleiche Freistellung + Farbsaum-Entfernung wie die
  Pipeline) und als `enhanced_cutout.png` / `clothing_cutout.png` abgelegt. Abrufe mit einem anderen als dem
  eingebackenen Hintergrund setzen die KI-Person auf den neuen Hintergrund; mit dem eingebackenen bleibt das
  Original-KI-Bild. Freistellung läuft in EINEM Hintergrund-Thread (8-GB-Grenze), nach KI-Neuerzeugung sofort.
- Folgen: ein neuer Standard-Hintergrund macht KI-Versionen nicht mehr veraltet; zusätzlicher Speicher ~1–2 MB je
  KI-Version (abgeleitet, jederzeit neu berechenbar); Kanten an KI-Bildern hängen von der lokalen Freistellung ab.


## ADR-030 Kleidungs-Version baut auf der KI-Veredelung auf (2026-12-14)
- Kontext: Der Auftraggeber: „Die normale KI-Veredelung soll immer zuerst geschehen; nur wenn es diese gibt, soll basierend auf
  dieser die zweite Version mit der geänderten Kleidung erstellt werden.“ Bisher entstand die Kleidungs-Version direkt
  aus dem Master (ein Aufruf mit Gruppen-Prompt + Kleidungsvorgabe).
- Entscheidung: Veredelung = Master + Gruppen-Prompt; Kleidung = Veredelung (auf dem aktuellen Hintergrund, ggf. lokal
  umgesetzt nach ADR-029) + NUR die Kleidungsvorgabe. Ohne Veredelung keine Kleidungs-Version (API 409, Knopf
  deaktiviert). Upload mit Kleidungswechsel = zwei KI-Aufrufe (erst Veredelung, dann Kleidung). `basis.source` merkt
  den Zeitstempel der Veredelung: neue/entfernte Veredelung -> Kleidung „veraltet“; „veraltete erneuern“ nimmt die
  Kleidung nach einer erneuerten Veredelung automatisch mit (Reihenfolge Veredelung vor Kleidung).
- Folgen: Kleidungswechsel kostet einen KI-Aufruf mehr; vor 1.6 erzeugte Kleidungs-Versionen gelten als veraltet
  („noch aus dem Master erzeugt“) und können gezielt neu erzeugt werden – nichts wird automatisch neu berechnet.

## ADR-031 Sichtbarkeit „deny by default“ und Datumsangaben aus dem Import (2026-12-15)
- Kontext: Q13 (Auftraggeber): Konto ohne Bereich sieht nichts außer eigenen Uploads, „alles“ nur Admins. OWASP Authorization
  Cheat Sheet: deny by default. Außerdem soll der HR-Import Eintritts-/Austrittsdaten übernehmen und „wirken“.
- Entscheidung: `User.sees_all()` = nur Admin; leere Bereichsliste filtert auf eigene Uploads (Personen-/Anfragelisten
  leer). Import: leere Datumszellen ändern nichts; Austritt ≤ heute -> sofort vermerkt wie im Verzeichnis (Löschung
  nach Nachfrist ab Austrittsdatum – liegt sie schon zurück, löscht der nächste Lauf; Probelauf warnt davor);
  Austritt in der Zukunft -> `planned_exit`, der Scheduler („austritte“) vermerkt ihn am Stichtag. So bleibt die
  Bedeutung von `exit_date` („ist ausgetreten“) überall gleich. Eintritt wird gespeichert und angezeigt (Zukunft:
  Hinweis „Eintritt am …“), ändert aber keine Abläufe – Fotos vor dem ersten Arbeitstag bleiben möglich.
- Folgen: bestehende Nicht-Admin-Konten ohne Bereich sehen nach dem Update weniger (live: keine solchen Konten).

## ADR-032 Corporate Clothing per Vorgabebild (2026-12-16)
- Kontext: Der Auftraggeber: Firmenkleidung (z. B. Corporate-T-Shirt) per Vorgabebild(ern) vorgeben und den anderen „anziehen“ –
  als Alternative zur Beschreibung („Sakko & Hemd“). Vorgabebilder zeigen meist einen echten Menschen.
- Entscheidung: Einstellung `ai_clothing_mode` = `text` (Standard, bisher) | `image`. Bis zu 4 Vorgabebilder in
  `data/clothing_refs` (nicht im Git). **Beim Hochladen wird das Gesicht abgeschnitten** (YuNet, ab knapp unter dem
  Kinn; mehrere Personen -> abgelehnt), neu kodiert ohne Metadaten. Die Kleidungs-Version (weiterhin aus der
  Veredelung, ADR-030) geht mit dem Portrait als erstem Bild und den Vorgabebildern als Referenzen an `images.edit`
  (erstes Bild = zu bearbeitendes, höchste Treue) mit eigener Anweisung `ai_clothing_ref_prompt`. Ohne hinterlegte
  Bilder gilt die Beschreibung (Upload bricht nie ab). Der Stand für „veraltet“ enthält einen Fingerabdruck der Bilder.
- Gründe: Gesicht der Vorlage-Person gelangt nie an die KI und kann nicht übertragen werden (Identität, Datenschutz);
  Datensparsamkeit (nur Kleidung gespeichert). Globaler Modus statt Wahl pro Foto: einheitliches Erscheinungsbild,
  einfachere Oberfläche (Q19).
- Folgen: mehr Eingabe-Tokens je Kleidungs-Aufruf (zusätzliche Bilder); Wechsel des Modus oder neue Vorgabebilder
  markieren bestehende Kleidungs-Versionen als veraltet (Neuerzeugung nur auf Knopfdruck).

## ADR-033 Lokale Bild-KI über ComfyUI vorbereitet, OpenAI bleibt aktiv (2026-12-16)
- Kontext: Der Auftraggeber: Anbindung lokaler KI zur Bildbearbeitung vorbereiten („Stable Diffusion mit Qwen und Flux“), aktiv
  soll vorerst weiter ChatGPT/OpenAI arbeiten.
- Entscheidung: Anbieter-Schicht `pipeline/ai_provider.py` (eine Signatur für alle Aufrufer); lokaler Client
  `pipeline/enhance_local.py` für die **ComfyUI-HTTP-API** (Upload, /prompt, /history, /view) mit Workflow-Vorlagen
  für **Qwen-Image-Edit 2509** und **FLUX.1 Kontext [dev]** (`portrait_studio/workflows/`, Platzhalter
  INPUT_IMAGE/PROMPT/SEED/REF_IMAGE_1–3). Anbieter in den Einstellungen wählbar, Standard `openai`; lokal nur mit
  Server-Adresse. „Testen“ prüft Verbindung, GPU und Modelldateien ohne Bildberechnung.
- Gründe: ComfyUI ist der gängige Server für beide Edit-Modelle inkl. Mehrfach-Referenzbildern (A1111/Forge können
  sie nicht zuverlässig); Workflows als austauschbare JSON-Dateien statt fest verdrahteter Parameter. Die Modelle
  brauchen ≥ 16–24 GB VRAM -> eigener GPU-Rechner, nicht LXC (8 GB RAM).
- Folgen: Daten bleiben bei lokaler KI im Netz, aber ComfyUI legt Ein-/Ausgabebilder ab -> dort regelmäßig löschen
  (docs/LOKALE-KI.md). FLUX.1 Kontext [dev] ist nicht kommerziell lizenziert (Q20). Ergebnisqualität/Identitätstreue
  der lokalen Modelle ist ungeprüft -> vor Umschalten mit dem Testkorpus vergleichen.

## ADR-034 Mehrere Kleidungsstile mit Vorauswahl je Bereich (2026-12-17)
- Kontext: Q19 – Auftraggeber: pro Bereich vorwählen, welche Unterversionen (Sakko, T-Shirt …) erstellt werden, auch mehrere
  oder keine; pro Foto bei Bedarf einzeln auslösen; beim Export danach filtern; bei Avataren immer den Avatar abgeben.
- Entscheidung: Stile als JSON-Einstellung `clothing_styles` (id, Bezeichnung, Beschreibung/Vorgabebilder), Vorauswahl
  `clothing_units` ({Bereich: [Stile]}, `*` = übrige Bereiche, Standard leer). Varianten-Schlüssel `clothing` (Stil
  „standard“, bisherige Dateien) bzw. `clothing-<id>` -> `<schlüssel>.jpg`; Schlüssel per Regex geprüft (kein
  Pfad-Trick). Standard-Version eines Bildes = erster vorhandener Stil in der eingestellten Reihenfolge.
  Einladungen: vorgewählte Stile nach der Abgabe im Hintergrund (Abgabe wartet nicht auf die KI); Studio: vorangekreuzt,
  synchron wie bisher. Export: `variants` als strikter Filter, `variant` (alt) bleibt mit Rückfall auf den Master.
- Ethik: Die Vorauswahl je Bereich durch die Administration ist die „ausdrückliche Option“ für generative Kleidung
  (GRUNDSAETZE.md); ADR-022 („nur pro Foto“) wird dadurch erweitert. Prompts verbieten weiterhin Änderungen an Gesicht,
  Identität und Hautton; jede Kleidungs-Version ist als KI gekennzeichnet.
- Folgen: Je vorgewähltem Stil ein zusätzlicher KI-Aufruf pro Foto (Kosten); gelöschte Stile hinterlassen Versionen, die
  nur noch entfernt werden können. Avatare in Anbindungen/öffentlichen URLs/Druckbogen bleiben SP-74.

## ADR-035 Speicherbremse im Code-Standard: bei 8 GB RAM immer isnet (2026-12-22)
- Kontext: BiRefNet-lite (ADR-017) braucht > 5.8 GB allein, im Dienst bis 6.8 GB Spitze; bei 8 GB Container-RAM
  beendete der OOM-Killer am 2026-12-21 den Dienst bei jedem Upload. ORT-Optionen ändern nichts, Eingang fest 1024².
- Entscheidung: `heavy_min_free_mb` Standard 6500 -> 8000. Bei 8 GB ist nie so viel frei -> immer isnet
  (einheitliche Kanten statt „erster Upload BiRefNet, danach isnet“). Wirksames Modell in /healthz + Einstellungen.
- Folgen: Haarsaum etwas gröber als mit BiRefNet; mit ≥ 10 GB RAM (Q22 a) rechnet automatisch wieder BiRefNet.
  ADR-017 bleibt als Einstellung bestehen.

## ADR-036 „Augen geschlossen“ als Hinweis über ADNet + OFIQ-EyesOpen, Schwelle 64 (2026-12-22, SP-53)
- Kontext: ADR-020 verwarf „Augen zu“ (5 YuNet-Punkte unfair bei schmalen Augen); ADR-025 empfahl ADNet + OFIQ-Formel.
- Entscheidung: Nur ADNet-ONNX (MIT, 52 MB, ~170 MB RAM) + EyesOpen-Formel aus OFIQ im Dienst, Hinweis `eyes_closed`,
  per Standard nicht sperrend. Schwelle 64 statt OFIQ-Mitte 50, kalibriert an 18 geschlossenen / 35 offenen Augen
  aller Hautton-Gruppen (Lücke 60–68); Fairness-Test in tests/test_eyes.py. ADR-020 ist damit für „Augen zu“ ersetzt.
- Folgen: Blick stark nach unten wird mitgemeldet (gewollt). Schwelle in den Einstellungen änderbar; bei mehr echten
  Fotos (SP-61-Prüflauf) nachkalibrieren.

## ADR-037 Schutzschicht in der App statt nur am Proxy (2026-12-23, SP-95)
- Kontext: Die App wird aus dem Internet erreichbar (NPM + Firewall davor). Hinter NPM sieht der Container nur die
  Proxy-IP; eine Sperre per fail2ban/iptables im Container träfe alle Nutzer.
- Entscheidung: Schutz in der App ohne neue Pakete (`security.py`): CSP mit Skript-Hashes, Sicherheits-Kopfzeilen,
  Body-Grenze als ASGI-Middleware, Pixel-/Formatgrenze beim Laden, Angriffserkennung mit Punkten je echter
  Besucher-IP (aus `X-Forwarded-For` des eingetragenen Proxys) und befristeter Sperre. 401 bei GET zählt nicht
  (offene Tabs mit abgelaufener Sitzung hinter Büro-NAT). Proxys/Loopback werden nie gesperrt.
  Passwortregeln (Sperrliste, NIST 800-63B) nur für neue Passwörter. 2FA-Pflicht für Admins bleibt eine Einstellung
  (Q24), der Sicherheits-Check zeigt sie rot, solange sie aus ist.
- Folgen: Sperren liegen im Speicher (Neustart leert sie). Netzweite Sperren und verteilte Angriffe: NPM-Host
  (fail2ban/CrowdSec), siehe docs/SECURITY.md. Neue Seiten dürfen keine Inline-Event-Handler (`onclick="…"`)
  verwenden – Test in tests/test_security.py.


## ADR-040 Passkeys (WebAuthn) als Anmeldemethode (2026-12-27)
- Kontext: Auftrag Maintainer „Passkeys als Anmeldemethode“. Passwörter + TOTP sind phishing-anfällig.
- Entscheidung: Bibliothek `webauthn` (py_webauthn, BSD-3) statt Eigenbau der Kryptografie. Auffindbare
  Passkeys (residentKey required), Benutzerverifikation Pflicht, keine Attestierung. Ein Passkey gilt als zweiter
  Faktor: (1) allein anmelden ohne Passwort, (2) nach dem Passwort als zweiter Schritt (wie TOTP) – hat ein Konto
  einen Passkey, genügt das Passwort allein nicht mehr; (3) erfüllt die 2FA-Pflicht für Admins (`User.mfa`).
  Hinzufügen nur mit Passwort-Bestätigung (eine gestohlene Sitzung allein darf keinen dauerhaften Zugang anlegen).
  RP-ID = Hostname der aufgerufenen Seite; passt sie zur externen Adresse, gilt deren HTTPS-Origin.
  Zurücksetzen der 2FA (Admin, Kommandozeile) entfernt auch Passkeys.
- Folgen: Passkeys nur über HTTPS (Browser-Regel); über die interne `http://IP` bleibt Passwort + TOTP. Challenges im
  Speicher (ein Worker). Neue Abhängigkeit webauthn + cbor2, pyOpenSSL, pyasn1.


## ADR-039 Schreibweise und Galerie-Löschung (2026-12-26, Q27/Q28)
- Name: überall **„Portrait Studio“** ohne Bindestrich (wie im Logo); technische Bezeichner (Repo, Paket, Dienst,
  URLs, HTTP-User-Agent) bleiben `portrait-studio`/`Portrait-Studio`; in deutschen Zusammensetzungen durchgekoppelt
  („Portrait-Studio-Server“). Name und Logo: Markenhinweis `TRADEMARKS.md` (AGPL §7 e) – Forks verbreiten mit eigenem Namen/Logo, Code bleibt AGPL.
- KI-Hinweiszeile im Druckbogen: abschaltbar, Standard aus (Q21: interne Verwendung). Unverändert immer an:
  maschinenlesbare Kennzeichnung (IPTC/XMP, PDF-Metadaten) und das Etikett in Galerie/Einladung (AI Act Art. 50).
- Austritt ist eine Eigenschaft der **Person** und wird nur im Verzeichnis gesetzt (Nachfrist, Admin kann sofort
  löschen). Die Galerie löscht **Bilder** – einzeln oder alle einer Person – ohne den Personenstatus oder offene
  Links zu ändern. Folgen: Ein Fehlklick in der Galerie lässt den Link bestehen; eine neue Aufnahme bleibt möglich.

## ADR-038 Öffentliches Repository unter AGPL-3.0, Entwicklung privat getrennt (2026-12-23, SP-99)
- Kontext: Das Repository ist öffentlich. Endbenutzer und Admins brauchen Code und Doku, aber nicht die
  Arbeitsunterlagen der KI-gestützten Entwicklung (Aufgabenlisten, Sitzungsprotokolle, Agent-Konfiguration).
- Entscheidung: Lizenz **AGPL-3.0-only** (Entscheid Maintainer). Sie hält auch über das Netz angebotene, geänderte
  Fassungen offen (§13) – passend zu einer Web-App, die personenbezogene Bilder verarbeitet. Alle Abhängigkeiten
  (MIT/BSD/Apache-2.0/LGPL-2.1) sind verträglich. Entwicklungsunterlagen liegen in einem getrennten, privaten
  Repository; die öffentlichen Regeln stehen in `docs/GRUNDSAETZE.md`.
- Folgen: Beiträge Dritter stehen ebenfalls unter AGPL-3.0. Betreiber geänderter Fassungen müssen ihren Quellcode
  anbieten – dafür seit v1.26 Link „Quellcode (AGPL-3.0)“ in der Oberfläche, Ziel einstellbar (SP-100).


## ADR-042 Kiosk-/Fotobox-Modus (2026-12-30)
- Kontext: SP-59 (Q16). Ein Tablet am Empfang soll Portraits für Personen aus dem Verzeichnis aufnehmen, ohne dass dort
  jemand angemeldet bleibt (sonst wären Galerie und Verzeichnis für alle am Empfang offen).
- Entscheidung: Eigenes **Geräte-Token** (Cookie `ps_kiosk`, HttpOnly, SameSite=Strict, 90 Tage, nur SHA-256 in der DB),
  eingerichtet von einer angemeldeten Bearbeiterin / einem Admin; die eigene Sitzung endet dabei. Das Token kann nur
  eines: Person per Personalnummer + Nachname finden (wie `/neu`) und eine **30-Minuten-Einladung** erzeugen; danach
  läuft die normale Aufnahmeseite (`/e?kiosk=1#…`, Prüfung/Einwilligung unverändert). Rechte und Bereiche der
  einrichtenden Person werden bei jedem Aufruf neu geprüft (gesperrt/Betrachter:in -> Kiosk aus). Fehleingaben je
  Gerät begrenzt (20 in 10 min). Rückkehr zum Start per `kiosk-return.js` (Abgabe, Abbrechen, 2 min Untätigkeit mit
  20 s Vorwarnung), `location.replace` hält die Aufnahmeseite aus dem Verlauf; gemerkte Sprache wird am Start gelöscht.
- Nicht gewählt: QR-Code/Ausweis scannen (später möglich, gleiche Suche), Personenliste zum Antippen (würde das
  Verzeichnis am Empfang zeigen), Kiosk ohne Bereiche (zu weit).
- Folgen: Wer Nummer + Nachname einer Person kennt, kann am Tablet ein Foto für sie abgeben – wie bei `/neu` bleibt
  die Prüfung (Gesicht, Einwilligung) und optional die Freigabe-Pflicht. Abgebrochene Kiosk-Links verfallen nach 30 min.

## ADR-041 Nachrichtenvorlagen je Sprache (2026-12-29)
- Kontext: SP-58b (b4). Einladungen/Erinnerungen sollen in der Sprache der Person hinausgehen. Die Verwaltung passt
  den deutschen Text oft an (Termin, Ansprechperson); mitgelieferte Übersetzungen kennen diese Angaben nicht.
- Entscheidung: Sprache je Person im Verzeichnis (`persons.lang`, leer = Deutsch). Vorlagen je Sprache als eigene
  Einstellungen `<schlüssel>_<sprache>`, Standardwert = Übersetzung des deutschen Standardtextes (`msg_texts.py`).
  Auswahl (`appsettings.message`): eigene Vorlage dieser Sprache > Standard-Übersetzung, **nur solange der deutsche
  Text unverändert ist** > sonst angepasster deutscher Text. Lieber Deutsch mit allen Angaben als eine Übersetzung,
  der der Termin fehlt.
- Folgen: Wer Deutsch anpasst, sollte auch die Sprachen pflegen (Hinweis in den Einstellungen). Ablehnungsgrund
  `{grund}` bleibt in der eingegebenen Sprache. Studio-Oberfläche bleibt deutsch.

## ADR-043 MODNet als sparsames drittes Freistellungsmodell (2026-12-31)
- Kontext: Auf kleinen Servern (8 GB) ist isnet (~1.4 GB) der Rückfall; gewünscht war ein leichteres Modell statt mehr
  RAM. Verglichen auf dem Testkorpus (21 Bilder): u2netp, Longpipe (large/xl), MODNet.
- Ergebnis: u2netp (Saum 16.7) und Longpipe (13.8–20.1, ein Gesicht verloren) verworfen. MODNet: ~0.8 statt 1.4 GB,
  0.25 statt 1.06 s je Bild, gleiche Prüfbefunde, Saum im Mittel 12.1 statt 10.5, Hautton-Fairness gleich.
- Entscheidung: MODNet (Apache-2.0) **wählbar**, isnet bleibt Rückfall der Speicherbremse und Standard für kleine
  Installationen. Eigene ONNX-Sitzung ohne rembg; Download beim ersten Gebrauch von fester Revision mit SHA-256-Prüfung
  (Teildatei wird bei falscher Summe verworfen). Golden-Werte `tests/corpus/golden-modnet.json`, Korpus-/Fairness-Tests
  laufen in `run-tests.sh --all` auch mit MODNet.
- Folge: Erneute Abwägung, ob MODNet isnet als Rückfall ersetzt, nach einem Prüflauf mit echten Portraits.

## ADR-044 KI-Anbieter offen: OpenAI-kompatible Cloud-Dienste und eigener ComfyUI-Workflow (2026-12-31)
- Kontext: Q20 – möglichst große Freiheit für interne und Cloud-Modelle; Qwen-Image-Edit und FLUX beide wählbar, FLUX
  auch nicht-kommerziell (NPO). Vorhanden waren OpenAI und ComfyUI mit zwei festen Vorlagen (ADR-033).
- Entscheidung: (1) Anbieter `openai-compat`: dieselbe Images-Edit-Schnittstelle mit eigener Basis-Adresse (nur https),
  eigenem verschlüsseltem Key und Modell – deckt viele Anbieter/Gateways ab, ohne je Anbieter eigenen Code.
  (2) Anbieter `comfyui-custom`: beliebiger ComfyUI-Workflow (Pflichtfeld, keine Vorlage) für weitere Modelle.
  (3) `ai_provider.INFO` je Anbieter mit Art (cloud/lokal) und Lizenz-/Datenschutzhinweis, in den Einstellungen unter
  der Auswahl angezeigt. Die App informiert, der Betreiber entscheidet (z. B. „nicht-kommerziell“).
- Nicht gewählt: eigene Clients je Cloud-Anbieter (Aufwand, Pflege) – erst bei konkretem Bedarf.
- Folgen: Für alle Anbieter gelten weiter ADR-014 (keine Namen, `safe_prompt`), SP-44 (Kennzeichnung) und die Zählung in
  `ai_usage` („cloud:<Modell>“, „lokal:<Anbieter>“). Hautton-Fairness/Identitätstreue eines neuen Modells ist ohne
  Zugang nicht automatisch prüfbar -> Hinweis in den Einstellungen und in docs/LOKALE-KI.md: vor dem Umschalten mit
  Testfotos vergleichen.

## ADR-045 Trusted Types sofort erzwungen, ohne Report-Only-Phase (2027-01-01)
- Kontext: Trusted Types (`require-trusted-types-for 'script'`) schützen vor DOM-XSS. Üblich ist zuerst Report-Only mit
  einer Meldestelle, um Fundstellen im Code zu entdecken.
- Entscheidung: direkt erzwingen, `trusted-types 'none'`. Die Oberfläche ist klein, ohne fremde Bibliotheken und enthält
  keine betroffene Stelle; ein Test sucht danach, und alle Seiten wurden im Browser geprüft. Eine öffentliche
  Meldestelle wäre zusätzliche Angriffsfläche und brächte vor allem Meldungen von Browser-Erweiterungen.
- Folgen: Neue Seiten müssen `textContent`/`createElement`/`replaceChildren` verwenden. Einzelne Browser-Erweiterungen,
  die selbst HTML in Seiten einsetzen, können auf diesen Seiten eingeschränkt sein.
