# Datenschutz – Hinweise für Betreiber

Portrait-Studio verarbeitet **Fotos von Gesichtern**, also Daten, die sehr nah an der Person liegen. Diese Seite
erklärt, welche Gesetze dabei typischerweise gelten, warum der **lokale Betrieb** ein Vorteil ist und wie die App
die **Selbstbestimmung** der fotografierten Personen unterstützt.

> **Keine Rechtsberatung.** Die Hinweise ersetzen keine Prüfung durch eure Datenschutzberatung. Verantwortlich im
> Sinne des Datenschutzrechts ist die Organisation, die Portrait-Studio betreibt – nicht die Entwickler der Software.

## Inhalt
- [Welche Gesetze gelten](#welche-gesetze-gelten)
- [Vorteil: komplett lokal betreibbar](#vorteil-komplett-lokal-betreibbar)
- [Selbstbestimmung und Aufklärung der Personen](#selbstbestimmung-und-aufklärung-der-personen)
- [Optionale Cloud-KI: was sich dann ändert](#optionale-cloud-ki-was-sich-dann-ändert)
- [Checkliste für Betreiber](#checkliste-für-betreiber)

## Welche Gesetze gelten

| Rahmen | Kernpunkte für Portraits |
|---|---|
| **Schweiz – Datenschutzgesetz (DSG, seit 1.9.2023)** | Fotos sind Personendaten. Biometrische Daten, die eine Person *eindeutig identifizieren*, sind **besonders schützenswert** (Art. 5 lit. c DSG). Informationspflicht bei der Beschaffung (Art. 19), Auskunftsrecht (Art. 25), Datensicherheit (Art. 8), Bekanntgabe ins Ausland nur mit angemessenem Schutz (Art. 16). Im Arbeitsverhältnis zusätzlich Art. 328b OR. |
| **EU/EWR – Datenschutz-Grundverordnung (DSGVO)** | Fotos sind personenbezogene Daten (Art. 4 Nr. 1). Als **biometrische Daten** der besonderen Kategorie (Art. 9) gelten sie erst, wenn sie mit speziellen technischen Mitteln zur eindeutigen Identifizierung verarbeitet werden (Art. 4 Nr. 14, Erwägungsgrund 51). Rechtsgrundlage (Art. 6), Transparenz (Art. 13), Betroffenenrechte (Art. 15–21), Datenschutz durch Technikgestaltung (Art. 25), Sicherheit (Art. 32), ggf. Datenschutz-Folgenabschätzung (Art. 35). |
| **Recht am eigenen Bild** | Schweiz: Persönlichkeitsschutz (Art. 28 ZGB). Deutschland: §§ 22 f. KUG. Österreich: § 78 UrhG. Veröffentlichung (z. B. Team-Seite) braucht in der Regel die Zustimmung der Person. |
| **EU – KI-Verordnung (AI Act)** | Portrait-Studio nutzt **keine** biometrische Identifizierung: Gesichtserkennung dient nur dem Bildausschnitt und der Qualitätsprüfung, nicht dem Wiedererkennen von Personen. Mit KI veränderte Bilder müssen erkennbar sein (Transparenzpflichten, Art. 50) – die App kennzeichnet sie (siehe unten). |

**Wichtig:** Werden Portraits später für Ausweise, Zutrittssysteme oder Gesichtserkennung verwendet, kann der Zweck
die Einstufung ändern (z. B. „besonders schützenswert“ bzw. Art. 9 DSGVO). Das hängt vom nachgelagerten System ab und
muss dort beurteilt werden.

**Arbeitsverhältnis:** Eine Einwilligung von Mitarbeitenden ist nur gültig, wenn sie wirklich **freiwillig** ist.
Deshalb bietet die App den Verzicht als gleichwertige Wahl an (siehe unten), und Portraits sollten nur für die
angegebenen Zwecke genutzt werden.

## Vorteil: komplett lokal betreibbar

Portrait-Studio läuft **vollständig auf eigener Hardware** – ein Rechner, eine VM oder ein Container im eigenen Netz
genügt ([HARDWARE.md](HARDWARE.md), [INSTALLATION.md](INSTALLATION.md)). Aus Datenschutzsicht ist das ein klarer
Vorteil:

- **Fotos verlassen das eigene Netz nicht.** Gesichtserkennung (OpenCV YuNet), Freistellung (rembg/ONNX) und
  Qualitätsprüfung laufen lokal auf der CPU. Es gibt **keinen Cloud-Zwang, kein Konto beim Hersteller, keine
  Telemetrie**. Die Oberfläche lädt keine fremden Schriften, Skripte oder Tracker; die Sicherheitsrichtlinie (CSP)
  verhindert das auch technisch.
- **Kein Auftragsverarbeiter, keine Übermittlung ins Ausland** – solange die optionale Cloud-KI ausgeschaltet bleibt
  (Werkseinstellung). Das spart Verträge (Auftragsverarbeitung, Standardvertragsklauseln) und Risiken.
- **Volle Kontrolle über Speicherung und Löschung:** Datenbank und Bilder liegen in einem Verzeichnis unter eurer
  Verwaltung; Löschfristen setzt die App selbst durch.
- **Datensparsam gebaut:** Dauerhaft gespeichert wird nur die freigestellte Vorlage. Fertige Bilder entstehen beim
  Abruf und werden nicht abgelegt. Auch generative KI kann **lokal** betrieben werden (eigene ComfyUI-Instanz,
  [LOKALE-KI.md](LOKALE-KI.md)).
- **Quelloffen (AGPL-3.0):** Was die Software mit den Bildern macht, ist im Quellcode nachprüfbar.

## Selbstbestimmung und Aufklärung der Personen

Die fotografierten Personen entscheiden selbst und wissen, was mit ihrem Bild geschieht:

- **Vorschau vor der Abgabe:** Über den Einladungslink sieht die Person ihr fertiges Portrait mit dem Prüfergebnis und
  entscheidet: abgeben oder verwerfen und neu aufnehmen. Ohne ihre Bestätigung wird nichts übernommen.
- **Information vor der Aufnahme:** Die Einladung nennt die Verwendungszwecke (aus den aktiven Anbindungen) und
  weist vorab darauf hin, wenn das Bild mit KI bearbeitet wird.
- **Einwilligung mit Nachweis:** Der gezeigte Einwilligungstext wird je Bild mit Zeitpunkt gespeichert und ist
  nachweisbar (CSV-Export aller Nachweise).
- **Verzicht ist eine echte Wahl:** „Ich möchte kein Foto“ beendet Erinnerungen; auf Wunsch erscheint ein neutraler
  Avatar statt eines Fotos.
- **Keine Identitätsveränderung ohne ausdrückliche Option, Hautton bleibt unverändert** – siehe
  [GRUNDSAETZE.md](GRUNDSAETZE.md).
- **KI-Kennzeichnung:** KI-Versionen sind in der Oberfläche markiert und in Metadaten (IPTC/XMP
  *DigitalSourceType*), API-Antworten und Druckbögen gekennzeichnet.
- **Betroffenenrechte:** Datenauskunft je Person als ZIP; „Person ausgetreten“ löscht die Portraits nach einer
  Nachfrist; nicht abgegebene Entwürfe werden automatisch gelöscht.

Details zur Bedienung: [Benutzerhandbuch, Kapitel 15](BENUTZERHANDBUCH.md#15-datenschutz-und-ethik-in-der-bedienung).

## Optionale Cloud-KI: was sich dann ändert

Die KI-Veredelung über OpenAI ist **ab Werk ausgeschaltet**. Wer sie einschaltet, übermittelt Bildpunkte an einen
Dienst außerhalb des eigenen Netzes (in der Regel USA). Die App sendet dabei **nie Namen**, nur das neu kodierte Bild
ohne Metadaten und den Prompt der Gruppe; jeder Aufruf wird gezählt. Trotzdem braucht es dann:

- einen Vertrag zur Auftragsverarbeitung mit dem Anbieter und eine Grundlage für die Übermittlung ins Ausland,
- eine Erwähnung in der Datenschutzerklärung bzw. im Einwilligungstext,
- je nach Umfang eine Datenschutz-Folgenabschätzung.

Wer das vermeiden will, nutzt die **lokale KI** oder verzichtet auf generative KI.

## Checkliste für Betreiber

- [ ] Zwecke festlegen (Team-Seite, Ausweis, CRM …) und in den Anbindungen hinterlegen – sie erscheinen im
      Einwilligungstext.
- [ ] Datenschutzerklärung/Information für die fotografierten Personen ergänzen.
- [ ] Bearbeitungsverzeichnis nachführen (Schweiz: Art. 12 DSG, EU: Art. 30 DSGVO).
- [ ] Prüfen, ob eine Datenschutz-Folgenabschätzung nötig ist (v. a. bei Ausweis-/Zutrittszwecken oder Cloud-KI).
- [ ] Nur über HTTPS erreichbar machen, 2FA für Admins, Rollen und Bereiche knapp vergeben
      ([SECURITY.md](SECURITY.md)).
- [ ] Löschfristen in den Einstellungen bewusst setzen; Sicherungen verschlüsselt und mit Ablaufdatum.
- [ ] Cloud-KI nur mit Vertrag und Information der Personen einschalten – sonst lokal bleiben.
