# Grundsätze: Ethik, Datenschutz und Qualität

Diese Regeln gelten für jede Weiterentwicklung von Portrait Studio und sind nicht verhandelbar.
Begründungen und Abwägungen stehen als ADR in [DECISIONS.md](DECISIONS.md).

## Ethik
- **Der Hautton wird nicht „normalisiert“.** Die Hautfarbe wird nicht aufgehellt oder abgedunkelt, um Portraits
  anzugleichen. Normalisiert werden nur Belichtung (begrenzt), Weißabgleich, Ausschnitt und Hintergrund.
  Automatische Fairness-Tests über alle Hauttöne prüfen das (`tests/test_corpus.py`, `tests/test_retouch.py`).
- **Keine Identitätsveränderung durch generative KI** ohne ausdrückliche Option. Optionale KI-Veredelung darf Gesicht,
  Hautton und Merkmale der Person nicht verändern.

## Datenschutz
- Hochgeladene Fotos sind personenbezogene Daten. Portraits bleiben bis zum Austritt der Person gespeichert
  (Austritt im Verzeichnis löscht sie nach einer Nachfrist, Admins können sofort löschen; einzelne oder alle Bilder
  einer Person lassen sich in der Galerie jederzeit löschen); Entwürfe werden nach einer einstellbaren Frist gelöscht (`PS_RETENTION_HOURS`).
- Gespeichert wird nur die freigestellte Vorlage; fertige Bilder entstehen beim Abruf oder Export und werden nicht
  dauerhaft abgelegt (Ausnahme: KI-veredelte Bilder).
- An externe KI-Dienste werden nie Namen übermittelt; jeder Aufruf wird gezählt.
- Die App muss **vollständig lokal** betreibbar bleiben (keine Pflicht-Cloud, keine Telemetrie, keine fremden
  Skripte/Schriften); Cloud-Dienste nur als ausdrücklich einzuschaltende Option.
- Die Person entscheidet selbst: Vorschau vor der Abgabe, Information über Zwecke und KI, Verzicht als echte Wahl.
  Rechtlicher Rahmen und Checkliste: [DATENSCHUTZ.md](DATENSCHUTZ.md).

## Qualität
- Jede Änderung braucht grüne Tests (`scripts/run-tests.sh`, siehe [TESTS.md](TESTS.md)).
- Sicherheitslücken bitte privat melden, siehe [SECURITY.md](SECURITY.md).
