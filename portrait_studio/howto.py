"""SP-58b (Teil 3): Erklärfilm ``static/howto.svg`` in Französisch, Italienisch und Englisch.

Die Grafik gibt es nur einmal (deutsch, ``static/howto.svg``). Für die anderen Sprachen ersetzt ``render(lang)``
beim Abruf die Texte in ``<text>``, ``<title>`` und ``<desc>`` – Schlüssel ist jeweils der deutsche Text. So bleibt
die Animation an einer Stelle gepflegt; fehlt eine Übersetzung, bleibt der deutsche Text stehen (nie leer).

Eingabe: Sprachcode (de/fr/it/en). Ausgabe: SVG als Bytes. Grenzen: nur reine Textinhalte ohne Unterelemente werden
ersetzt; Längen sind auf die feste Breite (640 px) abgestimmt – neue Texte im Bild prüfen (Test misst grob die Länge).
Ein SVG in ``<img>`` kann kein Skript ausführen, darum geschieht das hier serverseitig.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

SVG = Path(__file__).resolve().parent / "static" / "howto.svg"
LANGS = ("de", "fr", "it", "en")

_DESC_DE = ("1. Gutes Licht: Gesicht zum Fenster. 2. Ruhiger, einfarbiger Hintergrund. 3. Foto von einer anderen "
            "Person auf Augenhöhe machen lassen, kein Selfie. 4. Kopf, Schultern und Brustbereich ganz im Bild.")

# Schlüssel = deutscher Text genau wie im SVG (Leerraum normalisiert). FR „vous“, IT „Lei“ wie die Einladungsseite.
TEXTS: dict[str, dict[str, str]] = {
    "en": {
        "So gelingt dein Portrait-Foto": "How to take a good portrait photo",
        _DESC_DE: "1. Good light: face the window. 2. Calm, plain background. 3. Have another person take the photo "
                  "at eye level, no selfie. 4. Head, shoulders and chest fully in the picture.",
        "Gutes Licht": "Good light",
        "Gesicht zum Fenster – kein Gegenlicht": "Face the window – no backlight",
        "Ruhiger Hintergrund": "Plain background",
        "Helle, einfarbige Wand – nichts dahinter": "Light, plain wall – nothing behind you",
        "Augenhöhe": "Eye level",
        "Fotografieren lassen": "Ask someone else",
        "Zweite Person, Handy auf Augenhöhe": "Second person, phone at eye level",
        "Kopf": "Head", "Brust": "Chest", "Schultern": "Shoulders", "ganz im Bild": "fully visible",
        "Kopf bis Brust": "Head to chest",
        "Kopf, Schultern und Brust ganz im Bild": "Head, shoulders and chest fully visible",
    },
    "fr": {
        "So gelingt dein Portrait-Foto": "Réussir votre photo de portrait",
        _DESC_DE: "1. Bonne lumière\u00a0: visage tourné vers la fenêtre. 2. Fond calme et uni. 3. Faites prendre la "
                  "photo par une autre personne, à hauteur des yeux, pas de selfie. 4. Tête, épaules et poitrine "
                  "entièrement visibles.",
        "Gutes Licht": "Bonne lumière",
        "Gesicht zum Fenster – kein Gegenlicht": "Visage vers la fenêtre – pas de contre-jour",
        "Ruhiger Hintergrund": "Fond calme",
        "Helle, einfarbige Wand – nichts dahinter": "Mur clair et uni – rien derrière vous",
        "Augenhöhe": "Hauteur des yeux",
        "Fotografieren lassen": "Se faire photographier",
        "Zweite Person, Handy auf Augenhöhe": "Une autre personne, téléphone à hauteur des yeux",
        "Kopf": "Tête", "Brust": "Poitrine", "Schultern": "Épaules", "ganz im Bild": "entièrement visibles",
        "Kopf bis Brust": "De la tête à la poitrine",
        "Kopf, Schultern und Brust ganz im Bild": "Tête, épaules et poitrine entièrement visibles",
    },
    "it": {
        "So gelingt dein Portrait-Foto": "Come riuscire la Sua foto ritratto",
        _DESC_DE: "1. Buona luce: viso rivolto verso la finestra. 2. Sfondo calmo e uniforme. 3. Si faccia scattare "
                  "la foto da un’altra persona all’altezza degli occhi, niente selfie. 4. Testa, spalle e petto "
                  "interamente visibili.",
        "Gutes Licht": "Buona luce",
        "Gesicht zum Fenster – kein Gegenlicht": "Viso verso la finestra – niente controluce",
        "Ruhiger Hintergrund": "Sfondo neutro",
        "Helle, einfarbige Wand – nichts dahinter": "Parete chiara e uniforme – niente dietro",
        "Augenhöhe": "Altezza occhi",
        "Fotografieren lassen": "Farsi fotografare",
        "Zweite Person, Handy auf Augenhöhe": "Un’altra persona, telefono all’altezza degli occhi",
        "Kopf": "Testa", "Brust": "Petto", "Schultern": "Spalle", "ganz im Bild": "interamente visibili",
        "Kopf bis Brust": "Dalla testa al petto",
        "Kopf, Schultern und Brust ganz im Bild": "Testa, spalle e petto interamente visibili",
    },
}

# Reiner Textinhalt eines Elements (keine Unterelemente). Inhalt im SVG ist ohne Entities (nur Umlaute/Gedankenstrich).
_ELEM = re.compile(r"(<(text|title|desc)\b[^>]*>)([^<]*)(</\2>)")


def german_texts(svg: str | None = None) -> list[str]:
    """Alle ersetzbaren deutschen Texte im SVG (Leerraum normalisiert, ohne reine Zahlen wie „1 / 4“, „1–2 m“)."""
    svg = svg if svg is not None else SVG.read_text(encoding="utf-8")
    out = []
    for m in _ELEM.finditer(svg):
        t = " ".join(m.group(3).split())
        if re.search(r"[A-Za-zÄÖÜäöü]{2}", t):
            out.append(t)
    return out


@lru_cache(maxsize=8)
def _render(lang: str, mtime: float) -> bytes:  # mtime nur als Cache-Schlüssel (Datei geändert -> neu rechnen)
    svg = SVG.read_text(encoding="utf-8")
    table = TEXTS.get(lang)
    if not table:
        return svg.encode("utf-8")

    def sub(m: re.Match) -> str:
        de = " ".join(m.group(3).split())
        tr = table.get(de)
        return m.group(1) + escape(tr) + m.group(4) if tr else m.group(0)

    svg = _ELEM.sub(sub, svg)
    root = '<svg xmlns="http://www.w3.org/2000/svg"'
    return svg.replace(root, f'{root} xml:lang="{lang}"', 1).encode("utf-8")   # Sprache für Screenreader


def render(lang: str) -> bytes:
    """Erklärfilm in ``lang``; unbekannte Sprache -> Deutsch."""
    return _render(lang if lang in LANGS else "de", SVG.stat().st_mtime)
