"""SP-47: Bestandsfotos importieren (ZIP), Zuordnung zu Personen über den Dateinamen.

Eingabe: ZIP-Datei mit Fotos (JPG/PNG/HEIC/WebP). Zuordnung je Datei (erste Regel, die eindeutig passt):
  1. Personal-/Bewohnernummer: ein Bestandteil des Dateinamens (getrennt durch _ - Leerzeichen .) ist genau die
     ``external_id`` einer Person, z. B. ``4711.jpg``, ``4711_Muster_Erika.jpg``, ``Muster-4711.png``.
  2. Name: Dateiname (ohne Endung, _/- als Leerzeichen) ist der Name einer Person – auch in umgekehrter
     Reihenfolge ("Muster Erika" = "Erika Muster"). Mehrdeutig -> keine Zuordnung.
Ausgetretene Personen werden nie zugeordnet.

Sicherheit (ZIP aus fremder Hand): nichts wird entpackt; nur Bilddateien auf oberster/beliebiger Ebene ohne
``..``; Grenzen für Anzahl, Einzel- und Gesamtgröße (unkomprimiert) gegen ZIP-Bomben; macOS-Beifang
(``__MACOSX``, ``._*``) und versteckte Dateien werden übersprungen.

Grenzen: keine Gesichtsprüfung hier – das macht die Pipeline beim eigentlichen Import (api.py, Hintergrundauftrag).
"""
from __future__ import annotations

import re
import sqlite3
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from . import persons

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp"}
MAX_FILES = 300
MAX_FILE_MB = 25
MAX_TOTAL_MB = 1500


class ImportError_(ValueError):
    """Ungültiges/zu großes ZIP – Meldung ist für die Oberfläche gedacht."""


@dataclass
class Entry:
    name: str                 # Pfad im ZIP
    size: int                 # unkomprimiert, Bytes
    person_id: int | None = None
    person: str = ""
    rule: str = ""            # "nummer" | "name" | ""
    problem: str = ""         # Grund, warum nicht zugeordnet
    extra: dict = field(default_factory=dict)

    def public(self) -> dict:
        return {"file": self.name, "person_id": self.person_id, "person": self.person, "rule": self.rule,
                "problem": self.problem, **self.extra}


def list_images(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    """Bilddateien im ZIP (ohne Beifang) – prüft Grenzen, entpackt nichts."""
    out, total = [], 0
    for info in zf.infolist():
        p = PurePosixPath(info.filename)
        if info.is_dir() or ".." in p.parts or any(part.startswith((".", "__MACOSX")) for part in p.parts):
            continue
        if p.suffix.lower() not in IMAGE_EXT:
            continue
        if info.file_size > MAX_FILE_MB * 1024 * 1024:
            raise ImportError_(f"{p.name}: größer als {MAX_FILE_MB} MB")
        total += info.file_size
        out.append(info)
    if not out:
        raise ImportError_("Im ZIP sind keine Fotos (JPG, PNG, HEIC, WebP).")
    if len(out) > MAX_FILES:
        raise ImportError_(f"Zu viele Fotos ({len(out)}) – höchstens {MAX_FILES} pro ZIP.")
    if total > MAX_TOTAL_MB * 1024 * 1024:
        raise ImportError_(f"ZIP entpackt größer als {MAX_TOTAL_MB} MB – bitte aufteilen.")
    return out


def _tokens(stem: str) -> list[str]:
    return [t for t in re.split(r"[\s_.\-]+", stem) if t]


def match_all(con: sqlite3.Connection, infos: list[zipfile.ZipInfo]) -> list[Entry]:
    """Jede Datei einer Person zuordnen. Eine Person bekommt höchstens EIN Foto pro Import (Doppelte -> Problem)."""
    people = [p for p in persons.search(con) if not p["exit_date"]]
    by_ext = {p["external_id"].strip().casefold(): p for p in people if (p["external_id"] or "").strip()}
    by_name: dict[str, list[dict]] = {}
    for p in people:
        parts = persons.norm(p["name"]).split()
        for key in {" ".join(parts), " ".join(reversed(parts))}:
            by_name.setdefault(key, []).append(p)
    entries, seen = [], {}
    for info in infos:
        stem = PurePosixPath(info.filename).stem
        e = Entry(info.filename, info.file_size)
        hits = {by_ext[t.casefold()]["id"]: by_ext[t.casefold()] for t in _tokens(stem) if t.casefold() in by_ext}
        if len(hits) == 1:
            p, e.rule = next(iter(hits.values())), "nummer"
        elif len(hits) > 1:
            p, e.problem = None, "mehrere Nummern im Dateinamen"
        else:
            cands = by_name.get(persons.norm(" ".join(_tokens(stem))), [])
            uniq = {c["id"]: c for c in cands}
            p = next(iter(uniq.values())) if len(uniq) == 1 else None
            e.rule = "name" if p else ""
            if not p:
                e.problem = "Name nicht eindeutig" if len(uniq) > 1 else "keine Person gefunden"
        if p:
            if p["id"] in seen:
                e.problem = f"zweites Foto für {p['name']} (schon: {seen[p['id']]})"
                e.rule = ""
            else:
                seen[p["id"]] = PurePosixPath(info.filename).name
                e.person_id, e.person = p["id"], p["name"]
                e.extra["has_photo"] = bool(p["latest_approved"])
        entries.append(e)
    return entries
