"""SP-79: mehrere Kleidungsstile (Unterversionen) und Vorauswahl je Bereich (Q19, Antwort 2026-12-17).

Bisher gab es EINE Kleidungsvorgabe (Beschreibung oder Vorgabebilder, SP-29/SP-76). Jetzt verwaltet die
Administration beliebig viele Stile (z. B. „Sakko & Hemd“, „Firmen-Shirt“), jeder mit eigener Beschreibung bzw.
eigenen Vorgabebildern. Pro Bereich (persons.unit) wird vorgewählt, welche Stile für neue Fotos erzeugt werden –
mehrere oder keiner. Pro Foto lässt sich jeder Stil bei Bedarf einzeln erzeugen/entfernen (Versionen-Seite).

Speicherung (ADR-034):
- Einstellung ``clothing_styles`` (JSON-Liste ``{id, label, mode, prompt, ref_prompt}``). Fehlt sie, wird der
  bisherige Einzel-Stil aus ``ai_clothing_*`` als Stil ``standard`` übernommen (keine Datenmigration nötig).
- Einstellung ``clothing_units`` (JSON ``{bereich: [stil-ids]}``, Schlüssel ``*`` = Bereiche ohne eigene Wahl).
  Standard ``{}`` = keine Vorauswahl (wie bisher: Kleidung nur ausdrücklich).
- Vorgabebilder: Stil ``standard`` im bisherigen Ordner ``data/clothing_refs``, andere in ``…/clothing_refs/<id>``.
- KI-Version je Stil: Variante ``clothing`` (Stil ``standard`` – bestehende ``clothing.jpg`` bleiben gültig) bzw.
  ``clothing-<id>`` -> Datei ``<variante>.jpg`` (siehe ``render.variant_file``).

Ethik: generative Kleidungsänderung nur, wenn Admin (Bereich) oder Bearbeitende (Foto) sie ausdrücklich wählen;
der Prompt verbietet Änderungen an Gesicht, Identität und Hautton (CLAUDE.md).
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path

from . import appsettings, clothing_refs

STANDARD = "standard"
MODES = ("text", "image")
MAX_STYLES = 8
ID_RE = re.compile(r"^[a-z0-9]{1,20}$")
VARIANT_RE = re.compile(r"^clothing(?:-([a-z0-9]{1,20}))?$")
ALL_UNITS = "*"                     # Schlüssel in clothing_units: gilt für Bereiche ohne eigene Wahl


def variant(style_id: str) -> str:
    """Stil-ID -> Varianten-Schlüssel (meta.json / Dateiname)."""
    return "clothing" if style_id == STANDARD else f"clothing-{style_id}"


def style_of(variant_key: str) -> str | None:
    """Varianten-Schlüssel -> Stil-ID; None, wenn es keine Kleidungs-Variante ist."""
    m = VARIANT_RE.match(variant_key or "")
    if not m:
        return None
    return m.group(1) or STANDARD


def is_clothing(variant_key: str) -> bool:
    return style_of(variant_key) is not None


def _legacy(con: sqlite3.Connection) -> dict:
    """Der bisherige Einzel-Stil (Einstellungen ai_clothing_*)."""
    return {"id": STANDARD, "label": appsettings.get(con, "ai_clothing_label") or "Kleidung",
            "mode": appsettings.get(con, "ai_clothing_mode") or "text",
            "prompt": appsettings.get(con, "ai_clothing_prompt") or "",
            "ref_prompt": appsettings.get(con, "ai_clothing_ref_prompt") or ""}


def load(con: sqlite3.Connection) -> list[dict]:
    """Alle Stile in der festgelegten Reihenfolge (die erste vorhandene Kleidungs-Version ist die Standard-Version)."""
    raw = appsettings.get(con, "clothing_styles", "")
    if raw:
        try:
            return clean(json.loads(raw))
        except (ValueError, TypeError):
            pass                     # kaputte Einstellung -> lieber den bisherigen Stil als gar keinen
    return [_legacy(con)]


def clean(styles) -> list[dict]:
    """Prüfen und vereinheitlichen; ValueError mit Text für die Oberfläche."""
    if not isinstance(styles, list) or not styles:
        raise ValueError("Mindestens ein Kleidungsstil ist nötig.")
    if len(styles) > MAX_STYLES:
        raise ValueError(f"Höchstens {MAX_STYLES} Kleidungsstile.")
    out, seen = [], set()
    for s in styles:
        if not isinstance(s, dict):
            raise ValueError("Ungültiger Kleidungsstil.")
        sid = str(s.get("id") or "").strip().lower()
        if not ID_RE.match(sid):
            raise ValueError("Kürzel eines Stils: 1–20 Kleinbuchstaben/Ziffern (z. B. „shirt“).")
        if sid in seen:
            raise ValueError(f"Kürzel „{sid}“ ist doppelt.")
        seen.add(sid)
        label = " ".join(str(s.get("label") or "").split())[:40]
        if not label:
            raise ValueError(f"Stil „{sid}“ braucht eine Bezeichnung.")
        mode = s.get("mode") or "text"
        if mode not in MODES:
            raise ValueError("Art der Vorgabe: text oder image.")
        out.append({"id": sid, "label": label, "mode": mode, "prompt": str(s.get("prompt") or "")[:4000],
                    "ref_prompt": str(s.get("ref_prompt") or "")[:4000]})
    return out


def save(con: sqlite3.Connection, styles) -> list[dict]:
    """Stile speichern; die Vorauswahl je Bereich verliert gelöschte Stile."""
    styles = clean(styles)
    appsettings.put(con, "clothing_styles", json.dumps(styles, ensure_ascii=False))
    ids = {s["id"] for s in styles}
    units = {u: [i for i in v if i in ids] for u, v in unit_map(con).items()}
    appsettings.put(con, "clothing_units", json.dumps(units, ensure_ascii=False))
    return styles


def get(con: sqlite3.Connection, style_id: str) -> dict | None:
    return next((s for s in load(con) if s["id"] == style_id), None)


def labels(con: sqlite3.Connection) -> dict[str, str]:
    """Varianten-Schlüssel -> Bezeichnung (Galerie, Export, Versionen-Seite)."""
    return {variant(s["id"]): s["label"] for s in load(con)}


def variants(con: sqlite3.Connection) -> list[str]:
    """Varianten-Schlüssel aller Stile in Reihenfolge."""
    return [variant(s["id"]) for s in load(con)]


def refs_dir(root: Path, style_id: str) -> Path:
    """Ordner der Vorgabebilder eines Stils (standard = bisheriger Ordner, siehe Modulkopf)."""
    if style_id == STANDARD:
        return root
    if not ID_RE.match(style_id):
        raise KeyError(style_id)
    return root / style_id


def request(style: dict, root: Path) -> tuple[str, str, list[bytes] | None]:
    """(Stand für „veraltet“, Text an die KI, Vorgabebilder|None) – wie SP-76, jetzt je Stil. Modus „Vorgabebild“
    gilt nur, wenn Bilder hinterlegt sind (sonst die Beschreibung, damit eine Erzeugung nie ins Leere läuft)."""
    if style["mode"] == "image":
        d = refs_dir(root, style["id"])
        refs = clothing_refs.load_all(d)
        if refs:
            text = style["ref_prompt"]
            return f"{text} [Vorgabebilder {clothing_refs.fingerprint(d)}]", text, refs
    return style["prompt"], style["prompt"], None


# --- Vorauswahl je Bereich ------------------------------------------------------------------------------
def unit_map(con: sqlite3.Connection) -> dict[str, list[str]]:
    try:
        raw = json.loads(appsettings.get(con, "clothing_units", "") or "{}")
    except ValueError:
        return {}
    if not isinstance(raw, dict):
        return {}
    return {str(k): [str(i) for i in v] for k, v in raw.items() if isinstance(v, list)}


def save_units(con: sqlite3.Connection, mapping) -> dict[str, list[str]]:
    """{bereich: [stil-ids]} speichern; unbekannte Stile -> ValueError. Leere Liste = bewusst keine Kleidung."""
    if not isinstance(mapping, dict):
        raise ValueError("Vorauswahl: {Bereich: [Stile]} erwartet.")
    ids = {s["id"] for s in load(con)}
    out: dict[str, list[str]] = {}
    for unit, sel in mapping.items():
        unit = " ".join(str(unit).split())[:100]
        if not isinstance(sel, list):
            raise ValueError("Vorauswahl: Liste von Stilen erwartet.")
        bad = [i for i in sel if i not in ids]
        if bad:
            raise ValueError(f"Unbekannter Kleidungsstil: {bad[0]}")
        out[unit] = list(dict.fromkeys(sel))
    appsettings.put(con, "clothing_units", json.dumps(out, ensure_ascii=False))
    return out


def for_unit(con: sqlite3.Connection, unit: str | None) -> list[str]:
    """Vorgewählte Stil-IDs für einen Bereich (eigene Wahl, sonst „alle übrigen Bereiche“, sonst keine)."""
    m = unit_map(con)
    ids = {s["id"] for s in load(con)}
    sel = m.get(unit or "", m.get(ALL_UNITS, []))     # Personen ohne Bereich: Schlüssel ""
    return [i for i in sel if i in ids]
