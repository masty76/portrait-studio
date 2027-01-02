# Portrait Studio – Benutzerhandbuch

Dieses Handbuch beschreibt die Bedienung von Portrait Studio für **Studio-Mitarbeitende** und **Administration**.
Ein eigener Teil richtet sich an die **fotografierten Personen** (Einladungslink, Self-Service).
Installation und Betrieb stehen in [INSTALLATION.md](INSTALLATION.md), Sicherheitsthemen in [SECURITY.md](SECURITY.md),
die Anforderungen in [SPEC.md](SPEC.md).

Beispieladresse in diesem Handbuch: `https://portrait.example.org` – im eigenen Betrieb durch die eigene Adresse ersetzen.

## Inhalt

1. [Überblick](#1-überblick)
2. [Anmelden, Rollen und Bereiche](#2-anmelden-rollen-und-bereiche)
3. [Übersicht](#3-übersicht)
4. [Verzeichnis](#4-verzeichnis)
5. [Aufnehmen im Studio](#5-aufnehmen-im-studio)
6. [Fotoprüfung: Befunde und Tipps](#6-fotoprüfung-befunde-und-tipps)
7. [Einladungslinks](#7-einladungslinks)
8. [Neues Foto anfordern (Self-Service)](#8-neues-foto-anfordern-self-service)
9. [Galerie, Freigabe und Versionen](#9-galerie-freigabe-und-versionen)
10. [Export und Druckbögen](#10-export-und-druckbögen)
11. [KI-Veredelung und Kleidungsstile](#11-ki-veredelung-und-kleidungsstile)
12. [Ausgabeprofile, Anbindungen und API](#12-ausgabeprofile-anbindungen-und-api)
13. [Einstellungen](#13-einstellungen)
14. [Benutzerverwaltung und Protokoll](#14-benutzerverwaltung-und-protokoll)
15. [Datenschutz und Ethik in der Bedienung](#15-datenschutz-und-ethik-in-der-bedienung)
16. [Für Fotografierte: So entsteht ein gutes Foto](#16-für-fotografierte-so-entsteht-ein-gutes-foto)
17. [Häufige Fragen und Problemlösung](#17-häufige-fragen-und-problemlösung)
18. [Anhang: Platzhalter und Standardwerte](#anhang-platzhalter-und-standardwerte)

---

## 1. Überblick

Portrait Studio macht aus Handyfotos **einheitliche Portraits**: gleicher Bildausschnitt und gleiche Augenhöhe,
ausgeglichene Belichtung und Weißabgleich, identischer Hintergrund. Die Bilder dienen nachgelagerten Anwendungen wie
Team-Seiten, Ausweisen, Intranet, Dokumentations- oder Medikamentensystemen.

Der typische Ablauf:

1. Person im **Verzeichnis** erfassen oder importieren (die Nummer ist der Schlüssel).
2. Foto **im Studio aufnehmen** oder der Person einen **Einladungslink** schicken, mit dem sie das Foto selbst aufnimmt.
3. Die App prüft das Foto, stellt die Person frei, richtet aus und normalisiert – daraus entsteht der **Master**.
4. Optional: **Freigabe** von Einladungsfotos, optional **KI-Veredelung** und **Kleidungsstile**.
5. **Export**, **Druckbogen** oder automatische Ablage über **Anbindungen**.
6. Bei **Austritt** werden Person und Bilder nach einer Nachfrist automatisch gelöscht.

### Begriffe

| Begriff | Bedeutung |
|---|---|
| **Person** | Eintrag im Verzeichnis mit Vorname, Nachname, **Nummer** (Personal- oder Bewohnernummer, eindeutig), Gruppe, Abteilung/Wohnbereich, E-Mail, Mobilnummer. |
| **Gruppe** | Fest vorgegeben: *Mitarbeitende* oder *Bewohnende*. Einige Einstellungen (KI-Prompt, Freigabe, „Foto veraltet“, Einwilligung) gelten je Gruppe. |
| **Bereich** | Abteilung bzw. Wohnbereich einer Person. Bereiche steuern, welche Personen ein Konto sieht. |
| **Aufnahme** | Ein hochgeladenes oder fotografiertes Bild einer Person. |
| **Master** | Die bereinigte Fassung einer Aufnahme: freigestellt, ausgerichtet, Belichtung und Weißabgleich angeglichen. Gespeichert wird nur die freigestellte Vorlage; angezeigt wird sie mit dem aktuellen Standard-Hintergrund. |
| **Version** | Aus dem Master abgeleitete Ausgabe. Formate, Größen und Hintergründe werden bei jedem Abruf neu berechnet (immer aktuell). **KI-Versionen** (Veredelung, Kleidungsstil) werden gespeichert. |
| **Ausgabeprofil** | Benannte Vorgabe für Exporte und Anbindungen: Seitenverhältnis, Breite, DPI, Dateityp, Hintergrund, Retusche, Dateiname, höchste Dateigröße. |
| **Einladung** | Einmal-Link, mit dem eine Person ohne Konto ihr Foto selbst aufnimmt und abgibt. |
| **Freigabe** | Prüfschritt für Einladungsfotos („zu prüfen“ → freigegeben oder abgelehnt). Nur freigegebene Bilder verlassen das System. |
| **KI-Veredelung** | Optionale Nachbearbeitung durch einen Bild-KI-Dienst (Licht, Schatten, Rauschen); das Ergebnis ist als „KI“ gekennzeichnet. |
| **Kleidungsstil** | Optionale KI-Version mit vereinheitlichter Kleidung (z. B. „Sakko & Hemd“), aufbauend auf der KI-Veredelung. |
| **Verzicht / Avatar** | Eine Person kann auf ein Foto verzichten; auf Wunsch wird stattdessen ein neutraler Standard-Avatar (weiblich, männlich, neutral) verwendet. |
| **Anbindung** | Automatische Ablage oder Benachrichtigung an Zielsysteme (Ordner, SMB, SFTP, WebDAV, Webhook). |

### Bedienung allgemein

- Die Navigation ist eine Seitenleiste links; auf dem Handy öffnet sie sich über den Menü-Knopf oben.
- Reihenfolge im *Arbeitsbereich*: **Übersicht, Verzeichnis, Aufnehmen, Einladungen, Galerie, Export**.
- Admins sehen zusätzlich *Verwaltung* (**Benutzer, Bestandsfotos, KI-Versionen, Protokoll**) und *Einstellungen*
  (**Allgemein, KI & Verbrauch, E-Mail & Nachrichten, Erinnerungen & Abläufe, Fotoprüfung, Ausgabe & Druck,
  Hintergründe, Anbindungen & API**).
- Unten in der Seitenleiste: Name, Rolle, App-Version, Link zum **Profil** und **Abmelden**.
- Die Zahl an *Galerie* zeigt, wie viele Fotos auf Freigabe warten.

---

## 2. Anmelden, Rollen und Bereiche

### Anmelden

1. `https://portrait.example.org/login.html` öffnen (nicht angemeldete Aufrufe landen automatisch dort).
2. Benutzername und Passwort eingeben, *Anmelden* wählen.
3. Ist die Zwei-Faktor-Anmeldung eingerichtet, folgt ein zweiter Schritt: den 6-stelligen Code aus der
   Authenticator-App **oder** einen Wiederherstellungscode eingeben – bzw. bei einem Passkey *Mit Passkey
   bestätigen* wählen.

**Mit Passkey (ohne Passwort):** *Mit Passkey anmelden* wählen und auf dem Gerät per Fingerabdruck, Gesicht oder
PIN bestätigen. Der Benutzername muss nicht eingegeben werden. Der Knopf erscheint nur über die HTTPS-Adresse der
App (Browser-Regel), nicht über `http://<IP>:8000`.

Schutzmechanismen, die bei der Anmeldung auffallen können:

- Nach **5 Fehlversuchen je Benutzername** oder **20 je IP-Adresse** innerhalb von 15 Minuten ist die Anmeldung
  vorübergehend gesperrt. Abwarten, dann erneut versuchen.
- Eine Sitzung endet nach **12 Stunden** oder nach **8 Stunden ohne Benutzung** (ab 1.32); danach ist eine neue Anmeldung nötig.
- Wiederholte verdächtige Zugriffe von einer Adresse führen zu einer **vorübergehenden IP-Sperre von 30 Minuten**
  (Meldung „Zugriff vorübergehend gesperrt.“), siehe [Häufige Fragen](#17-häufige-fragen-und-problemlösung).

### Rollen

| Rolle (Anzeige) | Darf |
|---|---|
| **Admin** (Administration) | Alles: Verzeichnis pflegen und importieren, Bestandsfotos, Benutzer, Einstellungen, Protokoll, Anbindungen, API-Tokens, öffentliche Bild-URLs, Datenauskunft. Sieht immer alle Personen. |
| **Bearbeiter:in** (editor) | Aufnehmen, einladen, Links senden, Fotos freigeben/ablehnen, Portraits bearbeiten und löschen, KI-Versionen je Bild erzeugen, Verzicht vermerken, exportieren, drucken – nur in den eigenen Bereichen. |
| **Betrachter:in** (viewer) | Übersicht, Verzeichnis und Galerie ansehen, exportieren, Druckbögen erstellen. Die Seiten *Aufnehmen* und *Einladungen* sind ausgeblendet, Bearbeiten-Knöpfe ebenso. |
| **Gast** (ohne Konto) | Nur über einen Einladungslink: eigenes Foto aufnehmen, prüfen lassen, abgeben oder verzichten. |

Personen, die nur ihr eigenes Foto machen, brauchen **kein Konto** – dafür gibt es Einladungslinks.

### Bereiche (Sichtbarkeit)

Jedem Konto (außer Admins) können in der Benutzerverwaltung **Bereiche** zugeordnet werden – das sind die Werte der
Spalte *Abteilung / Wohnbereich* im Verzeichnis.

- **Mit Bereichen** sieht das Konto nur Personen dieser Bereiche, deren Portraits und die eigenen Uploads.
- **Ohne Bereich** sieht das Konto nur seine eigenen Uploads.
- **Admins** sehen immer alles.

Die Prüfung erfolgt auf dem Server – ausgeblendete Personen sind auch über direkte Links nicht erreichbar.

### Profil

Unter **Profil** (Symbol unten in der Seitenleiste):

- **Angaben:** Anzeigename und E-Mail-Adresse. Die E-Mail-Adresse wird für Benachrichtigungen gebraucht
  (z. B. Sicherheitsalarme und die Wochenliste „Foto veraltet“ an Admins).
- **Passwort ändern:** bisheriges Passwort, neues Passwort zweimal. Regeln: **mindestens 10 Zeichen**, kein häufig
  verwendetes Passwort (Sperrliste), der Benutzername darf nicht im Passwort vorkommen. Andere angemeldete Geräte
  werden dabei abgemeldet.
- **Sitzungen:** zeigt, auf wie vielen Geräten bzw. Browsern das Konto angemeldet ist (ab 1.32). *Überall abmelden* beendet alle Sitzungen dieses Kontos (z. B. nach Verlust eines Geräts).

### Zwei-Faktor-Anmeldung (2FA)

Empfohlen für alle Konten, besonders für Admins. Einrichtung im **Profil**:

1. *Einrichten* wählen.
2. Den QR-Code mit einer Authenticator-App scannen (z. B. Microsoft oder Google Authenticator, 1Password) oder den
   angezeigten Schlüssel manuell eingeben.
3. Den 6-stelligen Code aus der App eingeben und *Bestätigen*.
4. Es erscheinen **8 Wiederherstellungscodes – nur dieses eine Mal**. Ausdrucken oder sicher aufbewahren
   (Knopf *kopieren*). Jeder Code ersetzt **einmal** den App-Code, falls das Handy fehlt. Die Anzahl verbleibender
   Codes steht im Profil.

Ausschalten: im Profil mit dem Passwort bestätigen. Ist 2FA für Admins **vorgeschrieben** (Einstellung unter
*Allgemein*), können Admins sie nicht ausschalten; Admins ohne 2FA sehen dann einen Hinweis und können
Admin-Funktionen erst nach der Einrichtung nutzen.

Handy verloren und keine Wiederherstellungscodes mehr: Ein Admin wählt in der Benutzerverwaltung
*2FA zurücksetzen*; die Person richtet 2FA danach neu ein. Das Zurücksetzen entfernt auch alle Passkeys des Kontos.

### Passkeys (ab 1.29)

Ein Passkey ersetzt Passwort und Code: Das Handy oder der Laptop (oder ein Sicherheitsschlüssel) bestätigt die
Anmeldung per Fingerabdruck, Gesicht oder PIN. Passkeys sind fälschungssicher gegen Phishing, weil sie nur auf der
echten Adresse der App funktionieren.

Einrichten im **Profil → Passkeys**: Namen für das Gerät eingeben (z. B. „Handy“), Passwort bestätigen,
*Passkey hinzufügen* und den Dialog des Geräts bestätigen. Bis zu 10 Passkeys pro Konto, z. B. Handy und Laptop.

- Ein Passkey **zählt als Zwei-Faktor-Anmeldung** und erfüllt die 2FA-Pflicht für Admins.
- Wer einen Passkey hat und sich trotzdem mit Passwort anmeldet, muss danach den Passkey (oder, falls eingerichtet,
  den Authenticator-Code) bestätigen – das Passwort allein genügt dann nicht mehr.
- *Umbenennen* und *Entfernen* in der Liste. Bei 2FA-Pflicht kann ein Admin ohne Authenticator-App den letzten
  Passkey nicht entfernen (sonst wäre die Pflicht verletzt).
- Gerät verloren: den Passkey dort im Profil entfernen (von einem anderen Gerät aus) oder ein Admin setzt die 2FA
  zurück. *Überall abmelden* beendet zusätzlich alle offenen Sitzungen.
- **Reserve einrichten:** Hat ein Konto nur einen Passkey und keine Authenticator-App, warnt das Profil (ab 1.32).
  Am besten einen zweiten Passkey auf einem anderen Gerät hinzufügen.
- Wird ein Passkey hinzugefügt oder entfernt (auch durch *2FA zurücksetzen*), geht eine Mail an das betroffene Konto
  und an alle Admins mit E-Mail-Adresse, sofern der E-Mail-Versand eingerichtet ist (ab 1.32).
- Der Server speichert nur den öffentlichen Schlüssel; Fingerabdruck oder Gesicht verlassen das Gerät nie.

---

## 3. Übersicht

Die Seite **Übersicht** zeigt den Stand über alle sichtbaren Personen:

- **Abdeckung je Gruppe:** Anteil aktiver Personen mit freigegebenem Portrait (Prozent und Balken).
- **Zu erledigen** – jede Kachel führt in die passend gefilterte Liste:

| Kachel | Bedeutung |
|---|---|
| zu prüfen (Freigabe) | Einladungsfotos, die auf Freigabe warten (Galerie) |
| ohne freigegebenes Portrait | aktive Personen ohne freigegebenes Bild, ohne Verzicht |
| Links offen | Personen mit gültigem, noch nicht benutztem Einladungslink |
| Erinnerung fällig (WhatsApp) | Personen ohne E-Mail, bei denen eine Erinnerung fällig wäre – bitte per WhatsApp nachfassen |
| Foto veraltet | neuestes freigegebenes Foto älter als die eingestellte Frist |
| verzichten auf Foto | Personen, die bewusst kein Foto abgeben |
| neu, noch nicht exportiert | freigegebene Bilder, die noch nie exportiert wurden |
| ausgetreten (Nachfrist) | Personen mit Austritt, deren Löschung noch aussteht |
| Nummer fehlt (nachtragen) | im Studio ohne Nummer angelegte Personen |

- **Nach Abteilung / Wohnbereich:** Tabelle mit Personen, Abdeckung, offenen Links, fälligen Erinnerungen und
  veralteten Fotos je Bereich; als **CSV** herunterladbar (öffnet korrekt in Excel).
- **Austritte – anstehende Löschungen:** wer wann gelöscht wird.
- Für Admins: KI-Aufrufe und Tokens des laufenden Monats.

---

## 4. Verzeichnis

Das Verzeichnis ist der **Ausgangspunkt für alles**. Jede Person wird mit Vorname, Nachname und **Nummer**
erfasst; die Nummer ist der Schlüssel für Import, Bestandsfotos, Dateinamen und die API.

### Tabelle, Filter und Sortierung

- Spalten: Foto, Nummer, Nachname, Vorname, Gruppe, Abteilung/Bereich, Kontakt, Status, Aktionen.
- Klick auf eine Spaltenüberschrift sortiert (nochmals klicken kehrt die Reihenfolge um).
- Die Filterzeile unter den Überschriften filtert je Spalte: Textsuche für Nummer, Nachname, Vorname, Kontakt;
  Auswahl für Gruppe; **Mehrfachauswahl** für Abteilung; Status-Filter mit *ohne freigegebenes Portrait,
  mit freigegebenem Portrait, Link offen, Erinnerung fällig, Foto veraltet, nur aktive, ausgetreten,
  verzichtet auf Foto, Nummer fehlt*. Das Kreuz rechts setzt alle Filter zurück.
- Klick auf das Foto öffnet die **Galerie mit allen Bildern dieser Person**.

**Status-Anzeigen** je Person: Anzahl Portraits bzw. „kein Portrait“, „Link offen“, „Foto veraltet“,
„Erinnerung fällig“, „verzichtet auf Foto“ (mit Avatar-Wahl), „ausgetreten … · Löschung …“, „Eintritt …“ (künftig),
„Austritt geplant …“, Datum und Kanal der letzten Einladung, „fehlt“ bei fehlender Nummer.

### Aktionen je Zeile

Die Symbole haben einen Farbcode und stehen immer in derselben Reihenfolge:

| Symbol | Farbe | Aktion | Wer |
|---|---|---|---|
| Kamera | blau | **Jetzt im Studio aufnehmen** (öffnet *Aufnehmen* mit vorgewählter Person) | Admin, Bearbeitung |
| Brief / Sprechblase / Link | grün | **Neuen Aufnahme-Link senden**: per E-Mail, wenn eine Adresse hinterlegt ist; sonst per WhatsApp, wenn eine Mobilnummer da ist; sonst wird der Link erzeugt und kopiert | Admin, Bearbeitung |
| Papierkorb | rot | **Aktuelle Aufnahme löschen** | Admin, Bearbeitung |
| Stift | grau | **Person bearbeiten** | nur Admin |

Wichtig: Pro Person gilt immer **nur der neueste Link** – ältere offene Links werden beim Senden ungültig. Ist der
E-Mail-Versand nicht eingerichtet, weicht der grüne Knopf automatisch auf „Link kopieren“ aus.

Unter dem Status gibt es zusätzlich den Knopf **kein Foto** (Verzicht vermerken) bzw. **aufheben**.

**Sprache der Nachrichten (ab 1.30):** Beim Bearbeiten einer Person lässt sich *Deutsch, Français, Italiano* oder
*English* wählen (Standard: Deutsch). Einladung, Erinnerung und Ablehnung gehen dann in dieser Sprache hinaus – per
E-Mail wie per WhatsApp – und die Einladungsseite öffnet in dieser Sprache (eine eigene Wahl auf dem Handy geht vor).
Beim Import wird eine Spalte *Sprache* erkannt (Werte wie „fr“, „Französisch“, „français“). Die Texte stehen unter
*Einstellungen → Vorlagen → Vorlagen in weiteren Sprachen*. Vorbelegt ist eine Übersetzung der Standardtexte. Wurde
der deutsche Text angepasst, die Übersetzung aber nicht, geht der deutsche Text hinaus – damit keine Angaben (z. B.
ein Termin) verloren gehen. Der Ablehnungsgrund `{grund}` erscheint so, wie er eingegeben wurde.

### Mehrfachaktionen

1. Filter setzen, dann das Kästchen im Tabellenkopf wählen (*alle gefilterten Personen auswählen*) oder einzelne
   Zeilen anhaken. Die Auswahl bleibt beim Filterwechsel erhalten.
2. In der Leiste über der Tabelle eine Aktion wählen:
   - **E-Mail-Einladung senden** – je Person ein neuer Link per E-Mail; Personen ohne E-Mail werden übersprungen.
   - **Links erzeugen & kopieren** – je Person ein neuer Link; alle Links werden als Liste (Name, Link) kopiert.
   - **Austritt vermerken** (nur Admin) – Austritt mit heutigem Datum, Löschung nach der Nachfrist.
   - **Sofort endgültig löschen** (nur Admin) – Person, Portraits und offene Links werden sofort gelöscht. Bei mehr
     als 10 Personen muss die Anzahl zur Bestätigung eingetippt werden.

### Person erfassen und bearbeiten (Admin)

*＋ Person erfassen* oben rechts bzw. das Stift-Symbol öffnet den Dialog:

- **Vorname**, **Nachname** (Pflicht), **Nummer** (Pflicht, eindeutig; kann korrigiert, aber nicht entfernt werden),
  **Gruppe**, **Abteilung / Wohnbereich**, **E-Mail**, **Mobilnummer** (für WhatsApp; Schweizer Schreibweise wie
  `079 123 45 67` wird in das internationale Format umgewandelt).

Beim Bearbeiten einer bestehenden Person zusätzlich:

- **Öffentliche Bild-URL** – siehe [Abschnitt 12](#12-ausgabeprofile-anbindungen-und-api).
- **Datenauskunft** – *Datenauskunft herunterladen* liefert alle gespeicherten Daten der Person als ZIP
  (Stammdaten, Portraits, Einwilligungen, Einladungen), z. B. für eine Anfrage nach DSGVO Art. 15. Der Abruf wird im
  Protokoll vermerkt.
- **Austritt** – siehe unten.

### Austritt mit Nachfrist (Admin)

- Im Bearbeiten-Dialog ein **Austrittsdatum** eingeben (Format `JJJJ-MM-TT`, vorbelegt mit heute) und
  *Austritt vermerken* wählen.
- Danach bleiben Person und Portraits noch die **Nachfrist** (Standard **30 Tage**, Einstellung unter *Allgemein*)
  erhalten, werden aber **nicht mehr eingeladen, exportiert oder gedruckt**. Offene Links werden zurückgezogen.
- Nach Ablauf löscht ein Hintergrundlauf Person und alle Bilder automatisch.
- *Austritt rückgängig* hebt den Vermerk während der Nachfrist auf.
- *Sofort endgültig löschen* entfernt Person, alle Portraits und offene Links ohne Nachfrist.

### Verzicht und Standard-Avatar

- Möchte jemand **kein Foto**, entweder selbst über den Einladungslink (*Ich möchte kein Foto*) oder durch
  Bearbeitung/Admin über den Knopf *kein Foto* im Verzeichnis.
- Folgen: keine Erinnerungen mehr, offene Links werden ungültig, die Übersicht zählt die Person nicht als offene Arbeit.
- Bei einem Verzicht kann ein **Avatar** gewählt werden (*weiblich, männlich, neutral* oder *kein Avatar*). Die
  Person wählt ihn auf der Einladungsseite; im Verzeichnis lässt er sich nachtragen oder ändern. Avatare werden wie
  Portraits in Exporten („nur neue“/„alle“, Dateiname mit `_avatar`), Anbindungen, öffentlichen URLs und Druckbögen
  verwendet und sind klar als Avatar erkennbar.
- Gibt die Person später doch ein Foto ab, ist der Verzicht automatisch erledigt. Sonst *aufheben* wählen.

### Foto veraltet

Ein Foto gilt als **veraltet**, wenn das neueste freigegebene Portrait älter ist als die Frist der Gruppe
(Standard: Mitarbeitende **60 Monate**, Bewohnende **12 Monate**; Einstellung unter *Erinnerungen & Abläufe*).
Admins mit E-Mail-Adresse erhalten wöchentlich eine Liste; optional verschickt die App automatisch einen neuen Link
(nur an Personen mit E-Mail).

### Import aus CSV oder Excel (Admin)

Unten auf der Seite *Verzeichnis*:

1. **Datei wählen** (`.csv`, `.txt`, `.xlsx`, `.xlsm`). Erste Zeile mit Spaltenüberschriften; Titelzeilen darüber
   werden erkannt und übersprungen.
2. **Spalten zuordnen.** Automatisch erkannt werden u. a. Vorname/Nachname oder ein ganzer Name, **Nummer (Pflicht)**,
   Abteilung/Wohnbereich, E-Mail, Mobil/Natel/Telefon, Gruppe, Eintrittsdatum, Austrittsdatum. Jede Zuordnung lässt
   sich ändern; eine Vorschau zeigt die ersten Zeilen.
3. **Gruppe** wählen, falls die Datei keine Gruppen-Spalte hat.
4. Optional **„Datei ist die vollständige Liste“** anhaken: Personen, die in der Datei fehlen, werden als Austritt
   **vorgeschlagen** (nie automatisch). Die Vorschläge lassen sich einzeln abwählen und mit Datum bestätigen.
5. **Probelauf** – zeigt, wie viele Personen neu, aktualisiert, unverändert oder fehlerhaft wären.
6. **Importieren.**

Regeln beim Import:

- Bestehende Personen werden über die **Nummer** erkannt und aktualisiert; **leere Zellen überschreiben nichts**.
- Im Studio ohne Nummer angelegte Personen erhalten ihre Nummer über Vorname + Nachname + Gruppe; vorhandene
  Portraits werden dabei zugeordnet.
- **Austrittsdatum** bis heute wird sofort vermerkt; ein **künftiges** Datum wirkt am Stichtag. Liegt ein Austritt
  länger als die Nachfrist zurück, warnt der Import: diese Personen werden beim nächsten Hintergrundlauf gelöscht.
- Eintrittsdaten in der Zukunft erscheinen als Status „Eintritt …“.

### Bestandsfotos per ZIP (Admin)

Unter *Verwaltung → Bestandsfotos*:

1. ZIP mit vorhandenen Fotos wählen (höchstens **300 Fotos** pro ZIP).
2. Die Zuordnung erfolgt über den Dateinamen: **Nummer** (`4711.jpg`, `4711_Muster.jpg`) oder **Name**
   (`Erika Muster.jpg`). Die Vorschau zeigt je Datei die gefundene Person, die Regel (über Nummer/über Name) oder das
   Problem.
3. Optional *auch Personen, die schon ein Portrait haben* anhaken – das neue Foto kommt dann dazu.
4. *Importieren* – jedes Foto durchläuft dieselbe Verarbeitung wie eine Aufnahme (ohne KI); der Fortschritt wird
   angezeigt. Danach erscheinen die Bilder in der Galerie.

---

## 5. Aufnehmen im Studio

Seite **Aufnehmen** (Rollen Admin und Bearbeitung). Im Studio fotografiert in der Regel eine zweite Person mit der
**Rückkamera** – das gibt bessere Qualität als die Frontkamera.

### Schritt 1: Person wählen

- Im Suchfeld Name, Nummer oder Bereich eingeben; mit Pfeiltasten und Enter oder per Klick wählen.
  Aus dem Verzeichnis kommend ist die Person bereits vorgewählt.
- **Ausnahme – neue Person:** *Neu erfassen* wählen, Vorname, Nachname (Pflicht) und Gruppe eingeben. Die Person wird
  nach erfolgreicher Verarbeitung im Verzeichnis angelegt; die **Nummer** wird dort später nachgetragen oder beim
  nächsten Import über den Namen verknüpft (Status „Nummer fehlt“).

### Schritt 2: Foto

Möglichkeiten:

| Knopf | Funktion |
|---|---|
| **Live-Kamera mit Hilfe** | Kamerabild direkt im Browser mit Oval für Kopf und Schultern und gesprochenen bzw. angezeigten Hinweisen („Näher herangehen“, „Kamera etwas höher halten“, „Nur eine Person ins Bild“ …). *Auslösen* macht ein Foto in voller Kameraauflösung. *Objektiv wechseln* schaltet bei Handys mit mehreren Rückkameras durch (Start immer auf der Hauptkamera, nicht Ultraweitwinkel); *Kamera wechseln* schaltet zwischen Front- und Rückkamera. **Nur über HTTPS verfügbar.** |
| **Foto aufnehmen** | Öffnet die Kamera-App des Geräts (funktioniert auch ohne HTTPS). |
| **Aus Galerie/Datei wählen** | Vorhandenes Foto hochladen. Erlaubt sind Fotoformate (JPEG, PNG, WebP, HEIC vom iPhone, AVIF), bis **25 MB** und **64 Megapixel**. |

Unter *Anleitung (kurzer Film)* zeigt eine Animation die wichtigsten Punkte.

**Vorprüfung im Browser:** Vor dem Hochladen prüft der Browser grob Auflösung, Schärfe, Helligkeit und ob genau ein
Gesicht im Bild ist. Bei Auffälligkeiten erscheint *Bitte kurz prüfen* mit Tipps; *Trotzdem verarbeiten* lädt das
Foto dennoch hoch. Das spart Zeit bei offensichtlichen Fehlversuchen.

**Verarbeitung:** dauert meist 5–20 Sekunden, mit KI-Veredelung länger. Danach erscheint das fertige Portrait mit
allen Prüfbefunden (⚠️ Befund und 💡 Tipp) und ein Link zur Galerie. Im Studio sind Befunde standardmäßig
**nur Hinweise**; die Einstellung *Studio-Uploads: ebenfalls ablehnen* (unter *Fotoprüfung*) macht sie sperrend.
Wird kein Gesicht erkannt, erscheint eine Fehlermeldung – frontal, gut beleuchtet und nicht zu weit weg neu
fotografieren.

Studio-Aufnahmen sind sofort freigegeben (die Freigabe gilt nur für Einladungsfotos).

### KI-Veredelung und Kleidung im Studio

Nur sichtbar, wenn die Bild-KI eingeschaltet und verfügbar ist:

- **KI-Veredelung** ist vorangekreuzt und kann je Foto abgewählt werden. Das Foto wird dafür **ohne Namen** an den
  KI-Dienst gesendet; das Ergebnis ist als „KI-bearbeitet“ gekennzeichnet.
- Darunter je **Kleidungsstil** ein Haken, vorangekreuzt nach dem Bereich der Person (Einstellung
  *Vorauswahl je Bereich*). Jeder Stil ist ein weiterer KI-Aufruf auf Basis der Veredelung. **Die KI verändert dabei
  die Kleidung – nur mit Zustimmung der Person anhaken.**

Ein Upload-Limit von 60 Aufnahmen je Konto und Stunde schützt vor Missbrauch und unerwarteten KI-Kosten.

---

## 6. Fotoprüfung: Befunde und Tipps

Jedes Foto wird nach der Verarbeitung geprüft. Die Prüfungen beziehen sich auf das **Originalfoto** (nicht auf den
fertigen Rahmen). Bei Einladungslinks **verhindern** sperrende Befunde die Abgabe – die Person muss neu fotografieren.
Nicht sperrende Befunde erscheinen nur als Hinweis. Welche Befunde sperren und welche Schwellen gelten, stellen
Admins unter *Einstellungen → Fotoprüfung* ein.

| Befund (Anzeige) | Bedeutung | Tipp an die Person | Sperrt standardmäßig |
|---|---|---|---|
| Mehrere Gesichter | Mehr als ein Gesicht erkannt; das größte wird verwendet | Allein ins Bild stellen; andere Personen/Fotos im Hintergrund vermeiden. | nein |
| Zu geringe Auflösung | Gesicht im Foto sehr klein bzw. müsste zu stark vergrößert werden | Näher herangehen (Kopf bis Brust füllt das Bild) und die Hauptkamera statt Zoom verwenden. | **ja** |
| Kopf angeschnitten | Kopf berührt den oberen Bildrand | Etwas mehr Abstand oder Handy etwas höher halten, damit über dem Kopf Platz bleibt. | **ja** |
| Schultern fehlen | Körper endet sichtbar über dem unteren Rahmenrand | Etwas weiter weg gehen, damit Schultern und Brust ganz im Bild sind. | **ja** |
| Gegenlicht | Gesicht im Schatten, Hintergrund sehr hell | Nicht mit dem Rücken zum Fenster/zur Sonne stehen – das Licht soll von vorne kommen. | nein |
| Zu dunkel | Gesicht sehr dunkel und das Foto insgesamt unterbelichtet | Mehr Licht: Gesicht zum Fenster drehen oder Raumlicht einschalten. | **ja** |
| Überbelichtet | Gesicht überbelichtet | Direkte Sonne und Blitz vermeiden – Schatten oder Fensterlicht ist besser. | **ja** |
| Kopf zur Seite gedreht | Kopf deutlich seitlich gedreht | Schultern und Gesicht zur Kamera drehen und direkt in die Linse schauen. | **ja** |
| Kopf nach oben/unten geneigt | Kinn gehoben oder gesenkt | Kinn gerade halten (weder heben noch senken), Handy auf Augenhöhe statt von oben/unten. | nein |
| Kopf geneigt | Kopf stark zur Seite gekippt | Kopf gerade halten, Handy senkrecht und auf Augenhöhe. | **ja** |
| Unscharf | Gesicht wirkt unscharf | Handy ruhig halten, kurz auf das Gesicht tippen (scharf stellen), Linse abwischen. | **ja** |
| Augen geschlossen | Augen wirken geschlossen | Augen offen lassen und beim Auslösen in die Linse schauen; blendet das Licht, zur Seite drehen. | nein |

**Sprachen (ab 1.28):** Die Einladungsseite gibt es auf Deutsch, Französisch, Italienisch und Englisch. Sie
erscheint in der Sprache des Handys (sonst Deutsch); oben auf der Seite lässt sie sich jederzeit wechseln, ohne dass
eine Aufnahme verloren geht. Die Einwilligung wird in der angezeigten Sprache gespeichert und im Nachweis mit
Sprachcode vermerkt. Ab 1.29 sind auch die Selbstanmeldung (`/neu`) und die Fehlermeldungen beider Seiten
übersetzt, ebenso der kurze Erklärfilm. Eingetragene Styling-Hinweise und Verwendungszwecke erscheinen
so, wie sie in den Einstellungen stehen. Die Übersetzungen ins Französische, Italienische und Englische
sind maschinell erstellt; falsche oder unglückliche Texte bitte auf GitHub mit der Vorlage *Übersetzungsfehler
melden* einreichen (aktuellen Text + Vorschlag).

**Hauptursache zuerst:** Lehnt die Prüfung ein Einladungsfoto ab, zeigt die Einladungsseite **genau eine Ursache**
mit Handlungsanweisung oben („Das Wichtigste zuerst“), weitere Befunde eingeklappt darunter. Die Reihenfolge:
erst Bildausschnitt (eine Person, Abstand, Kopf/Schultern), dann Licht, dann Kopfhaltung, zuletzt Schärfe und Augen –
wer die erste Ursache behebt, behebt oft die folgenden mit.

**Fairness:** Die Helligkeitsprüfung bewertet das ganze Foto, nicht die Hautfarbe – dunkle Haut gilt nicht als
„zu dunkel“. Sie ist deshalb bewusst nicht einstellbar. Auch „Augen geschlossen“ und „Gegenlicht“ messen Geometrie
bzw. Glanzlichter und sind über Hauttöne hinweg geprüft.

---

## 7. Einladungslinks

Mit einem Einladungslink nimmt eine Person ihr Foto **selbst** auf – ohne Konto, direkt im Handy-Browser.

### Link erstellen und versenden

Drei Wege:

1. **Verzeichnis, grünes Symbol** (empfohlen): sendet mit einem Klick per E-Mail, sonst WhatsApp, sonst Link kopieren.
2. **Verzeichnis, Mehrfachaktion:** E-Mail-Einladung an alle gewählten Personen oder alle Links als Liste kopieren.
3. **Seite *Einladungen*:** Person aus dem Verzeichnis suchen, *Link erstellen*. Der Link wird **nur jetzt**
   angezeigt (kopieren oder *Teilen …* auf dem Handy). Geht er verloren, einfach einen neuen erstellen.

Regeln:

- Einladungen gibt es nur für Personen aus dem Verzeichnis.
- Ein Link ist **14 Tage gültig** und **einmal verwendbar**. Je Person gilt nur der neueste Link.
- Der Link hat die Form `https://portrait.example.org/e#…`. Der Teil nach `#` wird vom Browser nie an Server
  oder Protokolle übertragen.
- Für Links in Mails und WhatsApp muss unter *Einstellungen → Allgemein* die **externe Adresse** eingetragen sein.
- E-Mail-Texte und WhatsApp-Text sind unter *E-Mail & Nachrichten* anpassbar.

### Liste der Einladungen

Die Seite *Einladungen* zeigt alle Links mit Zustand **offen** (mit Ablaufdatum), **abgegeben**, **zurückgezogen**
oder **abgelaufen**, filterbar. Offene Links lassen sich *zurückziehen*; bei abgegebenen gibt es *Foto ansehen*.

### Erinnerungen

Solange kein Foto abgegeben ist, erinnert die App automatisch **per E-Mail** – jeweils mit einem **neuen Link**
(der alte wird erst nach erfolgreichem Versand ungültig). Standard: erste Erinnerung nach **3 Tagen**, danach alle
**4 Tage**, höchstens **3** Erinnerungen. Personen **ohne E-Mail** werden nicht automatisch erinnert; sie erscheinen
als **„Erinnerung fällig“** in Verzeichnis und Übersicht, damit per WhatsApp nachgefasst werden kann.

### Was die eingeladene Person sieht

1. Titel „Portrait-Foto für *Name*“, kurze Anleitung mit Erklärfilm und Tipps, Styling-Hinweise (Kleidung,
   Brille, Kopfbedeckung). Ist die KI eingeschaltet, steht dort, dass das Foto ohne Namen von einem KI-Dienst
   nachbearbeitet wird.
2. Foto machen (*Live-Kamera mit Hilfe* bei HTTPS, *Foto aufnehmen*, *Aus Galerie wählen*).
3. Vorprüfung im Browser, dann Verarbeitung mit Fortschrittsanzeige (meist 5–20 Sekunden, mit KI 20–60 Sekunden).
4. Vorschau des fertigen Portraits mit Prüfergebnis:
   - **Prüfung nicht bestanden:** Hauptursache mit Tipp, *Neue Aufnahme machen*.
   - **Prüfung bestanden:** Frage *Bist du mit diesem Bild einverstanden?* – bei Mitarbeitenden mit
     **Einwilligung** (Checkbox). *Ja* übernimmt das Foto, *Nein* verwirft den Entwurf und öffnet die Kamera erneut;
     der Link bleibt bis zum *Ja* gültig.
5. Nach *Ja*: Bestätigung, der Link ist verbraucht. Bei Freigabe-Pflicht steht dort, dass das Foto noch geprüft wird.

Alternativ: *Ich möchte kein Foto* – mit optionaler Avatar-Wahl. Danach ist der Link ungültig, es kommen keine
Erinnerungen mehr.

Pro Link sind bis zu 20 Aufnahmen je Stunde möglich; jede neue Aufnahme ersetzt den vorherigen Entwurf.

### Einwilligung

- **Mitarbeitende** müssen vor der Abgabe einwilligen. Der Text nennt die Verwendungszwecke der aktiven
  Anbindungen dieser Gruppe (Feld *Verwendungszweck* je Anbindung). **Genau der angezeigte Text** wird mit dem
  Portrait gespeichert.
- **Bewohnende:** keine Einwilligungsabfrage, weil die Nutzung zur Identifikation vertraglich geregelt ist.
- Nachweis je Bild: Galerie-Detail („Einwilligung: …“). Alle Nachweise als CSV: *Einstellungen → Allgemein*.

### Freigabe

Ist die Freigabe für die Gruppe eingeschaltet (Standard: beide Gruppen), landen abgegebene Fotos als
**„zu prüfen“** in der Galerie – siehe [Abschnitt 9](#9-galerie-freigabe-und-versionen). Erst nach der Freigabe
sind sie exportierbar und werden an Anbindungen übertragen.

---

## 8. Neues Foto anfordern (Self-Service)

Personen aus dem Verzeichnis können unter `https://portrait.example.org/neu` selbst einen Aufnahme-Link anfordern.
Die Funktion ist standardmäßig **aus** und wird unter *Einstellungen → E-Mail & Nachrichten* eingeschaltet:

| Einstellung | Verhalten |
|---|---|
| aus | Die Seite meldet „Diese Funktion ist zurzeit nicht verfügbar“. |
| an – manuell | Die Anfrage erscheint oben im **Verzeichnis** unter *Anfragen über „Neues Foto anfordern“*. *Link senden* verschickt den Link wie gewohnt und erledigt die Anfrage; *verwerfen* entfernt sie. |
| an – automatisch | Der Link geht sofort per E-Mail an die **im Verzeichnis hinterlegte** Adresse (nie an eine eingegebene), höchstens einmal pro 24 Stunden. |

Die Person gibt **Personalnummer und Nachname** oder ihre **E-Mail-Adresse** ein. Die Antwort ist immer gleich,
unabhängig davon, ob die Angaben passen – so verrät die Seite nicht, wer im Verzeichnis steht.

---

## 9. Galerie, Freigabe und Versionen

### Galerie

Die **Galerie** zeigt alle sichtbaren Portraits; je Bild eine Kachel für den **Master** und je eine für jede
KI-Version (✨ KI-Veredelung, 👔 Kleidungsstil).

- **Suche** nach Name oder Nummer; **Sortierung** nach Nachname (Standard), Vorname, Nummer, neueste/älteste zuerst
  oder aktuell/pendent/alt (die Wahl wird gemerkt).
- **Filter:** Gruppe, Quelle (Studio, Einladung), Status (zu prüfen, freigegeben), *nur neue*
  (noch nie exportiert), für Admins *nur meine*.
- **Labels je Bild:** **aktuell** (neuestes freigegebenes Bild der Person), **pendent** (noch nicht freigegeben),
  **alt** (es gibt ein neueres freigegebenes), dazu **neu** (noch nie exportiert).
- **Auswahl:** Kästchen je Bild oder *alle sichtbaren auswählen*. Die Leiste bietet *Exportieren / Druckbogen …*
  (öffnet die Seite *Export* mit der Auswahl) und *Löschen*.

### Detailansicht

Klick auf ein Bild öffnet die Detailansicht:

- **Master & Versionen** nebeneinander, mit Status *aktuell* oder *veraltet* (mit Grund). Über das Feld
  **Hintergrund** lassen sich alle Bilder sofort auf einem anderen Hintergrund ansehen – auch KI-Versionen, die dafür
  lokal freigestellt werden.
- Je KI-Version: **erzeugen**, **neu erzeugen** oder **entfernen** (siehe [Abschnitt 11](#11-ki-veredelung-und-kleidungsstile)).
- **Ausgabeprofil** für Vorschau und Export oder *Benutzerdefiniert* (Hintergrund, Format 4:5/1:1/2:3, Typ
  JPG/PNG/freigestellt, Retusche keine/leicht). Bei KI-Bildern: Wahl der **Version** (Standard, KI-Veredelung,
  einzelner Kleidungsstil, Master ohne KI).
- Unter *Versionen aus Ausgabeprofilen* stehen alle Profile mit Vorschau und Download.
- **Ausschnitt anpassen** (Bearbeitung): Zoom, links/rechts, hoch/runter, drehen; *zurücksetzen*. Die Anpassung gilt
  für alle Exporte und Anbindungen. Der untere Bildrand bleibt immer unter dem Ausschnitt.
- **Kommentar (intern)**, **Name** und **Gruppe** – mit *Speichern* übernehmen.
- Angaben zu Quelle, Datum, Ersteller (Admin), letztem Export, KI-Bearbeitung und **Einwilligung**.
- *Dieses Bild exportieren* (nicht bei „zu prüfen“).
- **★ als aktuell setzen** (nur bei Bildern mit Label *alt*): Dieses ältere Bild gilt wieder als aktuelles Bild
  der Person (Verzeichnis, Anbindungen, Druck), bis ein neueres dazukommt.
- **Portrait löschen** – nur dieses Bild.
- **Alle Bilder dieser Person löschen** – löscht **sofort** alle Portraits dieser Person, unabhängig von ihrem Status.
  Die Person im Verzeichnis und offene Einladungslinks bleiben bestehen (z. B. für ein neues Foto). Einen **Austritt**
  vermerkt man im Verzeichnis (Löschung nach Nachfrist; Admins können dort auch sofort löschen).

### Freigabe von Einladungsfotos

Bei Bildern mit Status **zu prüfen** zeigt die Detailansicht einen Freigabe-Block (Bearbeitung und Admin):

- **Freigeben** – das Bild ist ab sofort exportierbar und wird an Anbindungen übertragen.
- **Ablehnen und neuen Link senden** – Grund aus der Liste wählen (unscharf, zu dunkel/Gegenlicht, Hintergrund
  unruhig, Kopf/Schultern abgeschnitten, Spiegelung in der Brille, falsche Person) oder eigenen Text eingeben.
  Das Foto wird gelöscht, die Person erhält einen neuen Link per E-Mail mit dem Grund. Ohne E-Mail zeigt die App den
  Link zum Kopieren und einen WhatsApp-Knopf an.

### Hintergründe

Gespeichert wird nur die freigestellte Person. Der **Standard-Hintergrund** gilt für Galerie, Vorschau und Export –
ein Wechsel wirkt **sofort auf alle bestehenden Bilder**, ohne neue Aufnahme. Beim Export kann jeder Hintergrund
gewählt werden. Mitgeliefert: *Studio grau* (Standard), *Weiß*, *Hellblau*, *Dunkelblau*, *Transparent (PNG)*;
eigene Bilder lädt die Administration hoch ([Abschnitt 13](#hintergründe-1)).

---

## 10. Export und Druckbögen

### Export

Seite **Export** (alle Rollen). Bilder werden **beim Export** aus dem Master im gewählten Profil erzeugt.
**Nur freigegebene Bilder verlassen das System.**

1. **Ausgabeprofil** wählen (Anzeige mit Pixeln, DPI und Millimetern) oder *Benutzerdefiniert …* mit Hintergrund,
   Format (4:5 = 1024×1280, 1:1 = 1024×1024, 2:3 = 853×1280), Dateityp (JPG, PNG, freigestellt als PNG ohne
   Hintergrund) und Retusche (keine/leicht).
2. **Versionen** wählen: *Standard* (Kleidung, sonst KI-Veredelung, sonst Master), *KI-Veredelung*, einzelne
   Kleidungsstile, *Master (ohne KI)*. Bilder ohne die gewählte KI-Version werden ausgelassen; bei mehreren Versionen
   bekommt der Dateiname einen Zusatz (z. B. `_firmen-shirt`).
3. **Welche Bilder?** *in der Galerie ausgewählte*, *nur neue* (noch nie exportiert) oder *alle*, optional auf eine
   Gruppe eingeschränkt. Bei „nur neue“ und „alle“ erhalten Personen mit Avatar statt Foto immer ihren Avatar.
4. *Exportieren* – ein einzelnes Bild kommt als Datei, mehrere als ZIP. Die Bilder gelten danach als exportiert.

KI-bearbeitete Bilder tragen in jedem Ausgabeweg eine Kennzeichnung in den Metadaten (IPTC/XMP *DigitalSourceType*).

**Retusche „leicht“:** glättet feine Hautstruktur, mindert Glanzstellen und hellt Augenweiß und Zähne dezent auf.
Der **Hautton bleibt unverändert**; keine Formveränderung, keine generative KI.

### Druckbögen

1. In der Galerie die Bilder auswählen und *Exportieren / Druckbogen …* wählen.
2. Auf der Seite *Export* unter *Druckbogen* ein Layout wählen und *PDF erstellen*.
3. Das PDF (A4) mit **100 % / „Tatsächliche Größe“** drucken, nicht „an Seite anpassen“.

Mitgelieferte Layouts: *Medikamenten-Etikett 30×40 mm*, *Ausweis 54×86 mm*, *Türschild 90×120 mm*. Eigene Layouts
legt die Administration unter *Ausgabe & Druck* an. Einträge ohne Foto werden übersprungen. Enthält ein Druckbogen
KI-bearbeitete Fotos, steht ein sichtbarer Hinweis auf dem Bogen und in den PDF-Metadaten.

---

## 11. KI-Veredelung und Kleidungsstile

Die KI ist **optional** und standardmäßig nur aktiv, wenn die Administration sie einschaltet und ein Zugang
hinterlegt ist. Die lokale Verarbeitung (Gesicht, Ausrichtung, Freistellung, Belichtung) funktioniert immer ohne KI.

- **Studio:** KI-Veredelung vorangekreuzt, je Foto abwählbar ([Abschnitt 5](#5-aufnehmen-im-studio)).
- **Einladungen:** Fotos werden immer veredelt, wenn die KI eingeschaltet ist – aber erst **nach bestandener
  Prüfung** (keine Kosten für Fotos, die neu aufgenommen werden müssen). Im Bereich vorgewählte Kleidungsstile werden
  nach der Abgabe automatisch erzeugt.
- **Datenschutz:** An den KI-Dienst gehen nur Bildpunkte und der Prompt der Gruppe – **nie Namen**.
- **Kennzeichnung:** Jede KI-Version ist in der Oberfläche als „KI“ markiert und in den Metadaten gekennzeichnet.

### Reihenfolge der Versionen

1. **KI-Veredelung** entsteht immer zuerst, aus dem Master.
2. **Kleidungsstile** entstehen nur, wenn eine Veredelung existiert, und auf deren Basis. Eine neue Veredelung macht
   vorhandene Kleidungs-Versionen „veraltet“.
3. Standard-Ausgabe eines Bildes: Kleidung (erster Stil der Liste) > Veredelung > Master. Beim Export wählbar.

### Veraltete KI-Versionen

KI-Versionen merken sich ihre Grundlage. Sie gelten als **veraltet**, wenn sich der Standard-Hintergrund, der Prompt
oder die Kleidungsvorgabe geändert hat. Neu erzeugt wird **nur auf Knopfdruck**, weil jeder Aufruf kostet:

- **Einzeln:** Galerie → Detail → *neu erzeugen*.
- **Gesammelt (Admin):** *Verwaltung → KI-Versionen* zeigt den Bestand (Anzahl Veredelungen, Kleidungs-Versionen,
  davon veraltet) und bietet *Veraltete neu erzeugen* sowie *Alle KI-Versionen neu erzeugen*. Vorher erscheint die
  Anzahl der kostenpflichtigen Aufrufe mit den bisher durchschnittlich verbrauchten Tokens; der Fortschritt wird
  angezeigt.

*Entfernen* einer KI-Version macht den Master wieder zur geltenden Version.

---

## 12. Ausgabeprofile, Anbindungen und API

Diese Funktionen pflegt die Administration unter *Einstellungen → Ausgabe & Druck* bzw. *Anbindungen & API*.

### Ausgabeprofile

Ein Ausgabeprofil beschreibt ein Zielformat, z. B. für Etiketten, Dokumentationssystem, Ausweis oder Website.
Felder: **Name**, **Format** (4:5, 1:1, 2:3), **Breite** (px), **DPI** (die mm-Größe wird angezeigt),
**Hintergrund**, **Dateityp** (JPG, PNG, freigestellt), **JPEG-Qualität**, **höchste Dateigröße** in KB
(0 = ohne; z. B. für Verzeichnisdienste mit Größenlimit – Qualität, dann Breite werden automatisch gesenkt),
**Retusche** (keine/leicht), **Dateiname** ohne Endung mit Platzhaltern (siehe [Anhang](#anhang-platzhalter-und-standardwerte)).

Mitgelieferte Profile: *Standard 4:5* (1024 px, 300 dpi), *Ausweis* (413 px, 300 dpi), *Medikamenten-Etikett*
(1:1, 300 px, 300 dpi), *Dok-System* (600 px, 150 dpi), *Website* (1:1, 800 px, 72 dpi).

### Drucklayouts

Felder: Name, Zellenbreite und -höhe (mm), Bildformat, Schriftgröße (pt), Abstand, Seitenrand, **Textzeilen unter
dem Foto** (Name, Abteilung/Wohnbereich, Personal-/Bewohnernr., Gruppe), Schnittmarken, Rahmen, A4 quer.

### Anbindungen

Anbindungen legen **freigegebene** Portraits automatisch dort ab, wo andere Systeme sie brauchen – je Person eine Datei
im gewählten Ausgabeprofil –, oder benachrichtigen andere Systeme per Webhook.

| Typ | Angaben |
|---|---|
| Ordner auf dem Server | absoluter Pfad |
| Windows-Freigabe (SMB) | Server, Freigabe, Unterordner, Benutzer, Passwort, Port (optional) |
| SFTP | Server, Port, Ordner, Benutzer, Passwort |
| WebDAV | URL des Ordners, Benutzer, Passwort/App-Passwort |
| Webhook | URL, Signatur-Geheimnis (HMAC) |

Weitere Felder: **Verwendungszweck** (erscheint im Einwilligungstext der Einladung, z. B. „Dokumentationssystem“),
**Ausgabeprofil**, *bei Änderungen automatisch übertragen*, *bei Austritt/Löschung Datei entfernen*,
**Ereignisse** (bei Webhooks: `portrait.approved`, `portrait.removed`, `person.exited`, `person.deleted`),
**Gruppen** (keine = alle), *aktiv*. Zugangsdaten werden verschlüsselt gespeichert. Die Liste zeigt je Anbindung den
letzten Erfolg oder Fehler, die Anzahl abgelegter Dateien und die Warteschlange.

### API-Zugriff für Fremdsysteme (nur lesen)

Unter *Anbindungen & API* ein Token mit Namen erstellen (z. B. „Dok-System“). Das Token wird **nur einmal angezeigt**.

```
GET /api/v1/persons
GET /api/v1/persons/nr:<Personalnummer>/portrait?preset=<Profilname oder -ID>
Authorization: Bearer ps_…
```

Geliefert werden aktive Personen bzw. das neueste **freigegebene** Portrait (oder der Avatar) im gewählten
Ausgabeprofil. KI-bearbeitete Bilder sind zusätzlich am Header `X-AI-Edited` erkennbar.

### Öffentliche Bild-URLs

Für Systeme ohne Anmeldung (z. B. Intranet-Profilbild): Verzeichnis → Person bearbeiten → *Öffentliche Bild-URL* →
Ausgabeprofil wählen → *URL erstellen*. Die Adresse (`/p/…`) liefert immer das **aktuelle freigegebene** Portrait,
zeigt die Anzahl Abrufe und lässt sich jederzeit **widerrufen**. Ausgetretene Personen liefern nichts mehr.

---

## 13. Einstellungen

Alle Einstellungen sind **nur für Admins** und je Bereich auf einer eigenen Seite. Leere Felder bedeuten
„Standardwert“. Geheimnisse (Passwörter, API-Keys) werden verschlüsselt gespeichert und **nie wieder angezeigt**;
ein leeres Geheimnis-Feld bedeutet „unverändert“.

### Allgemein

| Einstellung | Bedeutung | Standard |
|---|---|---|
| Externe Adresse | Basisadresse für Links in Mails und WhatsApp, z. B. `https://portrait.example.org` | leer |
| Name der Organisation | Erscheint auf Einladungs- und Anfrageseite („Einladung von …“) und als `{organisation}` in Nachrichtenvorlagen | leer |
| Quellcode-Link | Ziel des Links „Quellcode (AGPL-3.0)“. Nur ändern, wenn ihr den Code angepasst habt – dann euer eigenes Repository (AGPL §13) | Projekt-Repository |
| Vertrauenswürdige Reverse-Proxys | IP-Adressen des vorgeschalteten Proxys (Komma-getrennt). Nötig, damit Sperren und Rate-Limits die echte Besucher-IP sehen. Unbekannte Proxys werden darunter als Warnung angezeigt. | aus der Server-Konfiguration |
| Zwei-Faktor-Anmeldung für Admins | *freiwillig* oder *vorgeschrieben* | freiwillig |
| Nachfrist nach Austritt (Tage) | danach werden Person und Portraits gelöscht | 30 |

Darunter: Link zu den **Einwilligungsnachweisen aller Portraits (CSV)**.

**Sicherheit** (Ampel für den Betrieb aus dem Internet). Geprüft wird:

- externe Adresse über **HTTPS**,
- **Reverse-Proxy** eingetragen (keine unbekannten Proxys gesehen),
- Schlüssel für gespeicherte Geheimnisse gesetzt,
- **2FA für Admins vorgeschrieben** und **alle Admins mit 2FA**,
- **Alarm-Mails** möglich (SMTP eingerichtet, mindestens ein Admin mit E-Mail-Adresse),
- Sitzungsdauer höchstens 12 Stunden.

Jeder rote Punkt nennt die Abhilfe. Darunter stehen die **gesperrten Adressen** (mit *entsperren*) und die
**Sicherheitsereignisse der letzten 7 Tage** (auffällig, gesperrt, entsperrt). Die App vergibt je IP Punkte für
verdächtige Zugriffe (Scanner-Pfade, falsche Logins und 2FA-Codes, ungültige Einladungslinks, fremde Websites);
ab 30 Punkten in 10 Minuten gibt es einen Alarm (Protokoll und Mail an Admins mit E-Mail-Adresse, höchstens alle
30 Minuten), ab 60 Punkten wird die Adresse **30 Minuten gesperrt**. Details: [SECURITY.md](SECURITY.md).

### KI & Verbrauch

| Einstellung | Bedeutung | Standard |
|---|---|---|
| KI-Veredelung | *wie Server-Konfiguration*, *eingeschaltet* oder *ausgeschaltet* | wie Server-Konfiguration |
| Anbieter | OpenAI, ein **anderer Cloud-Dienst** mit OpenAI-kompatibler Bild-Schnittstelle oder lokale KI über ComfyUI (Qwen-Image-Edit, FLUX.1 Kontext [dev] oder ein **eigener Workflow** mit beliebigem Modell, ab 1.32). Unter der Auswahl steht ein **Lizenz- und Datenschutzhinweis** zum gewählten Modell (z. B. FLUX.1 Kontext [dev]: nur nicht-kommerziell) – ob die eigene Nutzung passt, entscheidet der Betreiber | OpenAI |
| Modell | Bildmodell des Anbieters; *Key prüfen + Modelle laden* füllt die Auswahl | `gpt-image-2` |
| API-Key | Zugang zum KI-Dienst (verschlüsselt) | – |
| Admin-Key (optional) | nur, um die tatsächlich berechneten Kosten des Monats anzuzeigen | – |
| Anderer Cloud-Dienst | Basis-Adresse (nur `https://`), Modellname laut Anbieter und eigener API-Key (verschlüsselt); Verbrauch erscheint als „cloud:<Modell>“. Vorher Auftragsverarbeitung/Serverstandort beim Anbieter klären und einige Testfotos prüfen | leer |
| Lokale KI | Adresse des ComfyUI-Servers (eigener Rechner mit Grafikkarte im lokalen Netz), Zeitlimit je Bild (600 s), eigene Workflows; *testen* prüft Verbindung, Grafikkarte und Modelldateien ohne Bild | leer |
| Prompt für Mitarbeitende | Anweisung an die KI (Englisch empfohlen); *Standard einsetzen* stellt den mitgelieferten Text wieder her | Studio-Retusche, Identität unverändert |
| Prompt für Bewohnende | Wiedererkennbarkeit vor Schönheit (Identifikation) | Identifikationsfoto, keine Hautglättung |

**Kleidungsstile:** beliebig viele Stile mit **Bezeichnung** (Galerie, Export), **Kürzel** und Vorgabe **per
Beschreibung** (Englisch empfohlen) oder **per Vorgabebild(ern)** (1–4 Bilder; das Gesicht auf Vorgabebildern wird beim
Hochladen automatisch abgeschnitten). Der erste Stil der Liste ist die Standard-Version eines Bildes. Mit
*Kleidungsstile speichern* übernehmen. Ein gelöschter Stil lässt vorhandene Versionen an den Bildern bestehen.

**Vorauswahl je Bereich:** Tabelle Bereich × Stil – welche Stile für neue Fotos automatisch erzeugt werden
(Einladungen sofort nach der Abgabe, im Studio vorangekreuzt). Mehrere oder keiner möglich. Neue Vorgaben markieren
bestehende Kleidungs-Versionen als „veraltet“; neu erzeugt wird nur auf Knopfdruck.

**KI-Verbrauch:** Aufrufe, erfolgreiche Aufrufe und Tokens für heute, diesen Monat und gesamt; verwendete Modelle;
mit Admin-Key die berechneten Kosten; *Letzte Aufrufe* mit Zeit, Modell, Gruppe, Tokens, Benutzer, Ergebnis.

### E-Mail & Nachrichten

| Einstellung | Standard |
|---|---|
| SMTP-Server, Port, Verschlüsselung (STARTTLS/587, SSL/TLS/465, keine – nur intern), Benutzer, Passwort, Absenderadresse | Port 587, STARTTLS |
| *Testmail senden* an eine beliebige Adresse | – |
| E-Mail-Betreff der Einladung | „Dein Portrait-Foto“ |
| E-Mail-Text und WhatsApp-Text der Einladung (Platzhalter `{name}`, `{link}` Pflicht, `{gueltig_bis}`, `{organisation}`) | mitgelieferter Text |
| Neues Foto anfordern (Self-Service, Seite `/neu`) | aus |
| Styling-Hinweise auf der Aufnahmeseite (eine Zeile = ein Hinweis; nur „-“ = keine; leer = Standard) | vier Hinweise zu Kleidung, Brille/Kopfbedeckung, Haaren |
| Freigabe von Einladungsfotos je Gruppe: *erst nach Freigabe exportierbar* oder *sofort freigegeben* | erst nach Freigabe (beide Gruppen) |
| Ablehnung: E-Mail-Betreff, E-Mail-Text, WhatsApp-Text (zusätzlicher Platzhalter `{grund}`) | mitgelieferter Text |

### Erinnerungen & Abläufe

| Einstellung | Standard |
|---|---|
| Automatisch erinnern | ja |
| Erste Erinnerung nach (Tagen) | 3 |
| Danach alle (Tage) | 4 |
| Höchstens | 3 |
| Betreff und Text der Erinnerung (Platzhalter `{name}`, `{link}`, `{gueltig_bis}`, `{organisation}`) | mitgelieferter Text |
| Foto veraltet nach (Monaten, 0 = nie) – Bewohnende | 12 |
| Foto veraltet nach (Monaten, 0 = nie) – Mitarbeitende | 60 |
| Wöchentliche Liste „Foto veraltet“ an Admins (mit E-Mail im Profil) | ja |
| Automatisch neuen Link senden, wenn ein Foto veraltet ist (nur Personen mit E-Mail) | nein |

**Hintergrund-Aufgaben:** Tabelle mit letztem Lauf und Ergebnis der automatischen Aufgaben *erinnerungen*,
*austritte* (geplante Austritte vermerken, Löschungen nach Nachfrist), *protokoll* (alte Einträge entfernen),
*anbindungen* (Warteschlange übertragen) und *veraltet*. Die Aufgaben laufen etwa alle 10 Minuten;
*Jetzt ausführen* startet sie sofort.

### Fotoprüfung

| Einstellung | Standard | Erlaubter Bereich |
|---|---|---|
| Mindest-Schärfe | 60 | 5–500 |
| Max. Kopfneigung (Grad) | 25 | 5–45 |
| Max. Kopfdrehung | 0.40 | 0.15–0.8 |
| Max. Vergrößerung | 3.0 | 1–8 |
| Augen offen (min. 0–100) | 64 | 10–90 |

Strengere Werte lehnen mehr Fotos ab. Die Helligkeitsprüfung ist bewusst nicht einstellbar (Fairness).

**Freistellung** (Person vom Hintergrund trennen): *Standard des Servers*, *Qualität* (BiRefNet-lite, feinste
Haarkanten, ca. 6 s je Foto, braucht viel Arbeitsspeicher) oder *Tempo* (isnet, ca. 1 s je Foto, sparsam) oder *Sehr sparsam* (MODNet, unter 1 s, etwa halber
Arbeitsspeicher von isnet, Haarkanten etwas gröber – für kleine Server; ab 1.32). Gilt für
neue Fotos sofort; bestehende Portraits ändern sich nicht. Die Seite zeigt, welches Modell gerade wirkt – reicht der
freie Arbeitsspeicher für das große Modell nicht, rechnet der Server vorübergehend mit dem leichten (Speicherbremse).

**Diese Befunde verhindern die Abgabe:** ein Haken je Befund (Tabelle in [Abschnitt 6](#6-fotoprüfung-befunde-und-tipps));
nicht angehakte Befunde sind nur Hinweise. **Studio-Uploads:** *nur Hinweise anzeigen* (Standard) oder *ebenfalls
ablehnen*.

### Ausgabe & Druck

Ausgabeprofile und Drucklayouts anlegen, bearbeiten, löschen – siehe [Abschnitt 12](#12-ausgabeprofile-anbindungen-und-api).

### Hintergründe

- Übersicht aller Hintergründe mit Vorschau; *als Standard* setzt den Standard-Hintergrund (wirkt sofort auf alle
  Bilder), eigene Bilder lassen sich *löschen*.
- **Hintergrund hochladen:** Name, Bild (JPG, PNG oder WebP, mindestens 400 px, am besten mindestens 1024 × 1280
  im Hochformat 4:5). Das Bild wird so skaliert, dass es den Rahmen füllt. Optional einen gleichnamigen Hintergrund
  ersetzen.

### Anbindungen & API

Anbindungen und API-Tokens – siehe [Abschnitt 12](#12-ausgabeprofile-anbindungen-und-api).

---

## 14. Benutzerverwaltung und Protokoll

### Benutzer (Admin)

Unter *Verwaltung → Benutzer*:

- **Neues Konto:** Benutzername, Rolle (Bearbeiter:in, Betrachter:in, Admin), Anzeigename, E-Mail. Das Passwort
  wird erzeugt und **nur einmal angezeigt** – sicher übermitteln; die Person kann es im Profil ändern.
- **Liste:** Benutzer, Name/E-Mail, Rolle mit sichtbaren Bereichen, Status (aktiv/gesperrt, 2FA), letzte Anmeldung.
- **Aktionen je Konto:**
  - *Rolle & Bereiche* – Rolle ändern und sichtbare Bereiche anhaken (keiner = nur eigene Uploads).
  - *2FA zurücksetzen* – z. B. bei verlorenem Handy; alle Sitzungen enden.
  - *sperren* / *entsperren*.
  - *Passwort zurücksetzen* – neues Zufallspasswort (einmal sichtbar); alle Sitzungen enden.
  - *löschen* – Portraits des Kontos bleiben erhalten (nur für Admins sichtbar), offene Einladungen verfallen.
- Das eigene Konto kann man nicht sperren, löschen oder herabstufen; der letzte aktive Admin bleibt immer erhalten.

### Protokoll (Admin)

Unter *Verwaltung → Protokoll* stehen sicherheits- und datenschutzrelevante Aktionen: Anmeldungen und Fehlversuche,
Uploads, Abgaben über Einladungslinks, Freigaben, Exporte, Löschungen, Datenauskünfte, Änderungen an Einstellungen
und Benutzern, Sicherheitsalarme und Sperren.

- Filter nach Aktion, Benutzer (inkl. „(Einladungslink)“ und „system“), Zeitraum (24 h, 7 Tage, 30 Tage, 1 Jahr) und
  Freitext (Ziel/Details); fehlgeschlagene Aktionen sind hervorgehoben.
- Export als **CSV**.
- Geheimnisse werden nie protokolliert. Einträge werden nach **365 Tagen** automatisch gelöscht.

---

## 15. Datenschutz und Ethik in der Bedienung

Fotos sind **personenbezogene Daten**. Die App ist so gebaut, dass die übliche Bedienung datensparsam bleibt.
Rechtlicher Rahmen (DSG, DSGVO, Recht am eigenen Bild) und Checkliste für Betreiber: [DATENSCHUTZ.md](DATENSCHUTZ.md).

| Grundsatz | Was das in der Bedienung heißt |
|---|---|
| **Hautton wird nie angeglichen** | Normalisiert werden nur Belichtung (begrenzt), Weißabgleich, Ausschnitt und Hintergrund. Auch die Retusche „leicht“ lässt den Hautton unverändert. Prüfungen sind über Hauttöne hinweg getestet. |
| **Keine Identitätsveränderung ohne ausdrückliche Option** | Generative KI nur, wenn eingeschaltet; Kleidungsstile nur mit Zustimmung der Person anhaken. Die Prompts verlangen unveränderte Identität. |
| **KI-Kennzeichnung** | KI-Versionen sind in der Oberfläche markiert und in Metadaten, API-Header und Druckbogen gekennzeichnet. Eingeladene Personen werden vorab informiert. |
| **Keine Namen an die KI** | An den KI-Dienst gehen nur Bildpunkte und der Gruppen-Prompt. Mit lokaler KI verlassen Fotos das eigene Netz nicht. |
| **Einwilligung** | Mitarbeitende willigen bei der Abgabe ein; der gezeigte Text wird gespeichert und ist je Bild nachweisbar (CSV-Export aller Nachweise). |
| **Speicherung** | Dauerhaft gespeichert wird nur der Master (freigestellte Vorlage) und gegebenenfalls KI-Versionen. Fertige Bilder entstehen beim Abruf oder Export. |
| **Löschfristen** | Portraits bleiben bis zum Austritt der Person plus Nachfrist (Standard 30 Tage), danach automatische Löschung. Nicht abgegebene Entwürfe aus Einladungen werden nach 72 Stunden gelöscht. Protokolleinträge nach 365 Tagen. |
| **Auskunft** | Datenauskunft je Person als ZIP (Verzeichnis → Person bearbeiten). |
| **Verzicht ist eine echte Wahl** | „Ich möchte kein Foto“ beendet Erinnerungen; optional Avatar statt Foto. |
| **Minimaler Zugriff** | Rollen und Bereiche so knapp wie möglich vergeben; Betrachter:innen für reine Nutzung der Bilder. |

Empfehlungen für den Alltag:

- Links nur an die betroffene Person senden; ein verlorener Link wird durch einen neuen ungültig.
- Abgelehnte Fotos mit einem verständlichen Grund versehen – er geht an die Person.
- Austritte zeitnah vermerken (oder per Import mit Austrittsdatum), damit Bilder fristgerecht gelöscht werden.
- Exporte nur dort ablegen, wo sie gebraucht werden; für dauerhafte Ziele Anbindungen nutzen (sie entfernen die Datei
  bei Austritt automatisch, wenn so eingestellt).

---

## 16. Für Fotografierte: So entsteht ein gutes Foto

*Dieser Teil richtet sich an dich, wenn du einen Einladungslink bekommen hast.*

### Ablauf Schritt für Schritt

1. **Link öffnen** – am besten auf dem Handy. Du brauchst kein Konto und keine App. Öffne den ganzen Link; fehlt ein
   Teil, meldet die Seite „Der Link ist unvollständig“.
2. **Anleitung ansehen** – der kurze Film und die Tipps zeigen, worauf es ankommt.
3. **Foto machen** – am besten lässt du dich von einer zweiten Person fotografieren (kein Selfie). Mit
   *Live-Kamera mit Hilfe* führt dich die Seite (beim ersten Mal fragt der Browser nach der Kamera – *Erlauben* antippen): Kopf ins Oval, Schultern ins Bild, dann *Auslösen*. Alternativ
   *Foto aufnehmen* oder *Aus Galerie wählen*.
4. **Kurz warten** – dein Foto wird bearbeitet (meist 5–20 Sekunden, mit KI-Nachbearbeitung 20–60 Sekunden).
5. **Ergebnis prüfen** – du siehst dein fertiges Portrait.
   - Passt etwas nicht, steht oben **das Wichtigste zuerst** mit einem konkreten Tipp. Mach dann eine neue Aufnahme.
   - Passt alles, entscheidest du: **Ja, ich bin einverstanden** (bei Mitarbeitenden mit Einwilligung) oder
     **Nein, neue Aufnahme**. Du kannst beliebig oft neu fotografieren, bis du zufrieden bist.
6. **Fertig** – nach *Ja* ist dein Foto übermittelt und der Link nicht mehr gültig. Muss das Foto noch geprüft werden
   und reicht es nicht, bekommst du einen neuen Link mit Begründung.

Du möchtest kein Foto abgeben? Wähle *Ich möchte kein Foto*. Du kannst dann einen neutralen Avatar (weiblich,
männlich, neutral) wählen oder keinen. Du bekommst danach keine Erinnerungen mehr. Wenn du es dir anders überlegst,
melde dich bei der Verwaltung.

Ist die KI-Nachbearbeitung eingeschaltet, steht das auf der Seite: dein Foto wird dann **ohne deinen Namen** von
einem KI-Dienst nachbearbeitet (Licht, Schatten), und das Ergebnis ist als KI-bearbeitet gekennzeichnet.

### Tipps für ein gutes Foto

**Licht**

- Gesicht zum Fenster drehen, kein Gegenlicht – das Licht soll von vorne kommen.
- Direkte Sonne und Blitz vermeiden; Schatten oder Fensterlicht ist besser.
- Ist es zu dunkel: Raumlicht einschalten.

**Kamera und Abstand**

- Handy senkrecht und auf **Augenhöhe**, etwa 1–2 m Abstand.
- Kopf, Schultern und Brust ganz im Bild, über dem Kopf etwas Platz lassen.
- Hauptkamera statt Zoom verwenden; Handy ruhig halten, kurz auf das Gesicht tippen (scharf stellen), Linse abwischen.
- Ruhiger, heller und einfarbiger Hintergrund; allein im Bild, keine anderen Personen oder Fotos dahinter.

**Haltung und Ausdruck**

- Schultern und Gesicht zur Kamera, direkt in die Linse schauen.
- Kopf gerade halten, Kinn weder heben noch senken.
- Augen offen lassen; blendet das Licht, leicht zur Seite drehen.
- Natürlicher Gesichtsausdruck – ein Lächeln ist willkommen.

**Kleidung und Aussehen** (Standard-Hinweise, deine Einrichtung kann sie anpassen)

- Einfarbige Kleidung in gedeckten Farben, keine feinen Muster oder großen Logos.
- Kleidung farblich nicht wie der Hintergrund (bei hellem Hintergrund kein weißes Oberteil).
- Brille wie im Alltag tragen; Sonnenbrille, Mütze und Kopfhörer abnehmen (religiöse Kopfbedeckung ist
  selbstverständlich in Ordnung).
- Haare aus dem Gesicht.

### Neues Foto selbst anfordern

Bietet deine Einrichtung es an, kannst du unter `https://portrait.example.org/neu` selbst einen neuen Link anfordern:
Personalnummer und Nachname **oder** deine E-Mail-Adresse eingeben. Passen die Angaben zum Verzeichnis, bekommst du
einen Link per E-Mail oder die Verwaltung meldet sich bei dir.

### Kiosk / Fotobox am Empfang (ab 1.31)

Steht am Empfang ein Tablet als Fotobox, tippst du dort Personalnummer und Nachname ein und machst dein Foto direkt
am Gerät – am besten mit einer zweiten Person, die das Tablet hält. Danach geht es wie mit einem Einladungslink weiter
(Prüfung, Einwilligung, „Ja, ich bin einverstanden“). Mit *✕ Abbrechen* oben links kommst du jederzeit zum Start
zurück; nach der Abgabe oder nach 2 Minuten ohne Bedienung kehrt das Tablet von selbst dorthin zurück.

**Einrichten (Bearbeiter:in oder Admin):** Am Tablet anmelden, `https://portrait.example.org/kiosk` öffnen, einen
Namen für das Gerät eingeben und *Als Kiosk einrichten* tippen. Deine Anmeldung auf dem Tablet endet dabei – Galerie
und Verzeichnis sind vom Tablet aus nicht mehr erreichbar. Gefunden werden nur Personen in **deinen** Bereichen, und
die Fotos landen in **deiner** Galerie (bei Freigabe-Pflicht wie gewohnt zur Freigabe). Ein Gerät bleibt 90 Tage
eingerichtet. Beenden: am Tablet wieder anmelden, `/kiosk` öffnen und *Kiosk auf diesem Gerät beenden* tippen – oder
unter *Einstellungen → Allgemein → Kiosk-Geräte* widerrufen (wirkt sofort). Wird dein Konto gesperrt, hören auch
deine Kiosks auf zu funktionieren.

Tipp: Das Tablet zusätzlich auf diese eine Seite festsetzen (iPad: *Geführter Zugriff*; Android: *App fixieren*),
damit niemand den Browser verlässt. Die Kamera-Erlaubnis für die Seite einmal beim Einrichten erteilen.

---

## 17. Häufige Fragen und Problemlösung

**Der Knopf „Live-Kamera mit Hilfe“ fehlt.**
Die Live-Kamera braucht eine sichere Verbindung (**HTTPS**) und einen Browser mit Kamera-Zugriff. Über `http://`
(z. B. direkt auf Port 8000) erscheint sie nicht. *Foto aufnehmen* funktioniert trotzdem. Abhilfe: die App über die
HTTPS-Adresse aufrufen. Lässt sich die Kamera nicht starten, nennt die Seite die Ursache und den Weg
zur Freigabe für das jeweilige Gerät; danach *Erneut versuchen* (ab 1.33).

**Das Foto wird mit „Augen geschlossen“ markiert, obwohl die Augen offen sind.**
Der Hinweis sperrt standardmäßig nicht. Häufige Ursachen: Blendung (Person kneift die Augen zusammen), Spiegelung in
der Brille, Kopf leicht nach unten geneigt. Neu fotografieren mit Licht von vorne, aber nicht direkt ins Gesicht.
Bei häufigen Fehlalarmen kann die Administration die Schwelle *Augen offen* unter *Fotoprüfung* senken.

**Meldung „Datei größer als 25 MB“ oder „Bild ist zu groß (… Bildpunkte, höchstens 64 MP)“.**
Das Foto in normaler Kamera-Auflösung aufnehmen (keine Panorama- oder 200-MP-Modi) oder vor dem Hochladen verkleinern.

**„Kein Gesicht erkannt“.**
Frontal, gut beleuchtet und nicht zu weit weg fotografieren; Gesicht nicht verdecken (Haare, Hand, Maske).

**„HEIC-Fotos werden hier nicht unterstützt“.**
Auf diesem Server fehlt die HEIC-Unterstützung. Auf dem iPhone unter *Einstellungen → Kamera → Formate*
„Maximale Kompatibilität“ wählen oder das Foto als JPEG senden.

**„Upload-Limit erreicht (60/Stunde)“ bzw. „Zu viele Aufnahmen (20/Stunde)“.**
Schutz vor Missbrauch und KI-Kosten. Etwas warten und erneut versuchen.

**„Zugriff vorübergehend gesperrt.“**
Die Angriffserkennung hat die IP-Adresse für 30 Minuten gesperrt (z. B. nach vielen falschen Anmeldungen). Abwarten
oder einen Admin bitten, die Adresse unter *Einstellungen → Allgemein → Sicherheit* zu entsperren. Tritt das bei
vielen Personen gleichzeitig auf, ist meist der Reverse-Proxy nicht eingetragen (alle Zugriffe erscheinen dann mit
derselben Adresse) – *Vertrauenswürdige Reverse-Proxys* prüfen.

**Meldung „Zu viele Fehlversuche – bitte 15 Minuten warten.“**
Nach 5 Fehlversuchen je Benutzer (20 je Adresse) in 15 Minuten ist die Anmeldung vorübergehend gesperrt. 15 Minuten warten; bei vergessenem Passwort siehe nächste Frage.

**Passwort vergessen.**
Ein Admin wählt in der Benutzerverwaltung *Passwort zurücksetzen* und übermittelt das neue Passwort; danach im Profil
ein eigenes setzen. Haben alle Admins ihren Zugang verloren, kann der Betreiber auf dem Server ein neues Passwort
setzen (`python -m scripts.users passwd <name>`, siehe [INSTALLATION.md](INSTALLATION.md)).

**Handy mit der Authenticator-App verloren.**
Mit einem Wiederherstellungscode anmelden und 2FA im Profil neu einrichten. Ohne Codes setzt ein Admin die 2FA in der
Benutzerverwaltung zurück (*2FA zurücksetzen*).

**Der Einladungslink sagt „Dieser Link ist nicht gültig“.**
Der Link wurde bereits benutzt, ist abgelaufen (14 Tage), wurde zurückgezogen oder durch einen neueren ersetzt
(z. B. durch eine Erinnerung). Einen neuen Link senden – im Verzeichnis mit dem grünen Symbol.

**Die E-Mail-Einladung kommt nicht an.**
Unter *E-Mail & Nachrichten* eine Testmail senden. Fehlt die SMTP-Einrichtung, weicht der grüne Knopf im Verzeichnis
auf „Link kopieren“ aus. Auch den Spam-Ordner prüfen lassen und die externe Adresse unter *Allgemein* kontrollieren.

**Ein Einladungsfoto erscheint nicht im Export.**
Es wartet vermutlich auf **Freigabe** (Galerie, Filter *zu prüfen*). Nur freigegebene Bilder werden exportiert und an
Anbindungen übertragen. Ausgetretene Personen werden ebenfalls nicht mehr exportiert.

**Nach einem Wechsel des Standard-Hintergrunds sehen KI-Versionen „veraltet“ aus.**
Das ist beabsichtigt: KI-Versionen sind gespeichert. Die Anzeige mit dem neuen Hintergrund funktioniert trotzdem
(lokale Freistellung); wer die KI-Version neu rechnen lassen will, nutzt *Verwaltung → KI-Versionen*
(kostenpflichtig).

**Die KI-Veredelung erscheint im Studio nicht.**
Die KI ist ausgeschaltet oder nicht verfügbar (kein gültiger Key). *Einstellungen → KI & Verbrauch* prüfen,
*Key prüfen + Modelle laden*.

**Die Verarbeitung dauert lange oder bricht ab.**
Mit dem Qualitätsmodell braucht ein Foto etwa 6 Sekunden, mit KI deutlich länger. Ist der Server knapp an
Arbeitsspeicher, rechnet er automatisch mit dem leichteren Modell. Bei wiederholten Abbrüchen unter *Fotoprüfung*
*Tempo* wählen und den Betreiber informieren.

**Gedruckte Etiketten haben die falsche Größe.**
Das PDF mit 100 % / „Tatsächliche Größe“ drucken, nicht „an Seite anpassen“.

---

## Anhang: Platzhalter und Standardwerte

### Platzhalter in Nachrichten

| Platzhalter | Inhalt | Verwendet in |
|---|---|---|
| `{name}` | Name der Person | Einladung, Erinnerung, Ablehnung |
| `{link}` | persönlicher Aufnahme-Link (Pflicht) | Einladung, Erinnerung, Ablehnung |
| `{gueltig_bis}` | Ablaufdatum des Links | Einladung, Erinnerung, Ablehnung |
| `{organisation}` | Name der Organisation aus Einstellungen → Allgemein (leer, wenn nicht eingetragen) | Einladung, Erinnerung, Ablehnung |
| `{grund}` | Ablehnungsgrund | nur Ablehnung |

### Platzhalter im Dateinamen (Ausgabeprofile)

`{name}`, `{vorname}`, `{nachname}`, `{personalnummer}`, `{gruppe}`, `{bereich}`, `{datum}`, `{profil}`, `{id}`

Beispiel: `{personalnummer}_{name}_ausweis` → `4711_Erika_Muster_ausweis.jpg` (Leer- und Sonderzeichen werden durch `_` ersetzt)

### Feste Grenzen und Fristen (Standard der Server-Konfiguration)

| Wert | Standard |
|---|---|
| Gültigkeit eines Einladungslinks | 14 Tage |
| Aufnahmen je Einladungslink und Stunde | 20 |
| Studio-Uploads je Konto und Stunde | 60 |
| Größte Upload-Datei | 25 MB |
| Größte Bildgröße | 64 Megapixel |
| Bestandsfotos je ZIP | 300 |
| Sitzungsdauer | 12 Stunden, Abmeldung nach 8 Stunden ohne Benutzung |
| Login-Sperre | 5 Fehlversuche je Benutzer bzw. 20 je IP in 15 Minuten |
| IP-Sperre durch Angriffserkennung | ab 60 Punkten in 10 Minuten, 30 Minuten lang |
| Aufbewahrung nicht abgegebener Entwürfe | 72 Stunden |
| Nachfrist nach Austritt | 30 Tage (Einstellung) |
| Aufbewahrung Protokoll | 365 Tage |
| Wiederherstellungscodes 2FA | 8, je einmal verwendbar |
| Standard-Ausgabegröße | 1024 × 1280 px (4:5) |
| Standard-Hintergrund | Studio grau |

Die Server-Werte lassen sich über Umgebungsvariablen mit Präfix `PS_` ändern (siehe [INSTALLATION.md](INSTALLATION.md)).
