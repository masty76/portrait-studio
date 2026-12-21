"""SP-35/SP-20: Ausgabeprofile ("Presets") – benannte Kombination aus Format, Pixelbreite, DPI, Hintergrund, Dateityp,
JPEG-Qualität, Retusche-Typ (SP-22: none/light) und Dateinamen-Schema. Tabelle ``output_presets`` in data/portrait.db.

Bilder werden immer aus der Vorlage erzeugt (ADR-010); ein Profil beschreibt nur das Ziel. Fehlt die Tabelle oder ist
sie leer, werden Standardprofile angelegt (Default-Annahmen bis Q11 beantwortet ist).

Höchste Dateigröße (SP-60, ``max_kb``, 0 = ohne): manche Zielsysteme nehmen nur kleine Bilder an (z. B. Active
Directory ``thumbnailPhoto`` ≤ 100 KB, Microsoft 365 empfiehlt < 500 KB). ``fit_size`` senkt dann zuerst die
JPEG-Qualität (bis 40) und verkleinert danach die Breite in 15-%-Schritten, bis die Datei passt. Nur Kompression und
Größe ändern sich – Farben/Hautton bleiben unberührt.

Dateinamen-Schema: Platzhalter ``{name} {vorname} {nachname} {personalnummer} {gruppe} {bereich} {datum} {profil} {id}``.
Ergebnis wird bereinigt (Buchstaben inkl. Umlaute, Ziffern, . - _), leere Platzhalter hinterlassen keine
doppelten Trenner. Die Endung kommt aus dem Dateityp.
"""
from __future__ import annotations

import re
import sqlite3
import time
from datetime import datetime

FORMATS = ("4:5", "1:1", "2:3")
TYPES = ("jpg", "png", "cutout")
RETOUCH = ("none", "light")  # SP-22, siehe pipeline/retouch.py
PLACEHOLDERS = ("name", "vorname", "nachname", "personalnummer", "gruppe", "bereich", "datum", "profil", "id")
GROUP_LABEL = {"mitarbeitende": "Mitarbeitende", "bewohnende": "Bewohnende"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS output_presets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    fmt TEXT NOT NULL DEFAULT '4:5',
    width INTEGER NOT NULL DEFAULT 1024,
    dpi INTEGER NOT NULL DEFAULT 300,
    background TEXT NOT NULL DEFAULT '',       -- '' = aktueller Standard-Hintergrund
    type TEXT NOT NULL DEFAULT 'jpg',
    quality INTEGER NOT NULL DEFAULT 92,
    filename TEXT NOT NULL DEFAULT '{name}',
    retouch TEXT NOT NULL DEFAULT 'none',      -- SP-20/22: none | light
    max_kb INTEGER NOT NULL DEFAULT 0,         -- SP-60: höchste Dateigröße in KB (0 = ohne Grenze)
    sort INTEGER NOT NULL DEFAULT 100,
    created REAL NOT NULL
);
"""
_COLS = ("id", "name", "fmt", "width", "dpi", "background", "type", "quality", "filename", "retouch", "sort",
         "created", "max_kb")

# Default-Annahmen (Q11): Ausweis 35×45 mm @300 dpi ≈ 413 px breit; Etikett quadratisch.
DEFAULT_PRESETS = [
    {"name": "Standard 4:5", "fmt": "4:5", "width": 1024, "dpi": 300, "type": "jpg", "filename": "{name}", "sort": 10},
    {"name": "Ausweis", "fmt": "4:5", "width": 413, "dpi": 300, "type": "jpg",
     "filename": "{personalnummer}_{name}_ausweis", "sort": 20},
    {"name": "Medikamenten-Etikett", "fmt": "1:1", "width": 300, "dpi": 300, "type": "jpg",
     "filename": "{personalnummer}_{name}", "sort": 30},
    {"name": "Dok-System", "fmt": "4:5", "width": 600, "dpi": 150, "type": "jpg",
     "filename": "{personalnummer}_{name}", "sort": 40},
    {"name": "Website", "fmt": "1:1", "width": 800, "dpi": 72, "type": "jpg", "quality": 85,
     "filename": "{name}", "sort": 50},
]


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(output_presets)")}
    if "retouch" not in cols:  # Migration SP-20: bestehende Profile ohne Retusche
        with con:
            con.execute("ALTER TABLE output_presets ADD COLUMN retouch TEXT NOT NULL DEFAULT 'none'")
    if "max_kb" not in cols:  # Migration SP-60
        with con:
            con.execute("ALTER TABLE output_presets ADD COLUMN max_kb INTEGER NOT NULL DEFAULT 0")
    if con.execute("SELECT COUNT(*) FROM output_presets").fetchone()[0] == 0:
        for p in DEFAULT_PRESETS:
            create(con, p)


def _row(r) -> dict:
    return dict(zip(_COLS, r, strict=True))


def list_all(con: sqlite3.Connection) -> list[dict]:
    return [_row(r) for r in con.execute(f"SELECT {', '.join(_COLS)} FROM output_presets ORDER BY sort, name")]


def get(con: sqlite3.Connection, pid: int) -> dict | None:
    r = con.execute(f"SELECT {', '.join(_COLS)} FROM output_presets WHERE id = ?", (pid,)).fetchone()
    return _row(r) if r else None


def validate(p: dict, backgrounds: set[str]) -> dict:
    """Normalisiert + prüft ein Profil. Wirft ValueError mit verständlicher Meldung."""
    out = {
        "name": " ".join(str(p.get("name", "")).split())[:60],
        "fmt": p.get("fmt", "4:5"), "type": p.get("type", "jpg"),
        "width": int(p.get("width", 1024)), "dpi": int(p.get("dpi", 300)), "quality": int(p.get("quality", 92)),
        "background": (p.get("background") or "").strip(),
        "filename": (p.get("filename") or "{name}").strip()[:120], "sort": int(p.get("sort", 100)),
        "retouch": p.get("retouch") or "none", "max_kb": int(p.get("max_kb") or 0),
    }
    if not out["name"]:
        raise ValueError("Name fehlt")
    if out["fmt"] not in FORMATS:
        raise ValueError(f"Format muss eines von {FORMATS} sein")
    if out["type"] not in TYPES:
        raise ValueError(f"Dateityp muss einer von {TYPES} sein")
    if out["retouch"] not in RETOUCH:
        raise ValueError(f"Retusche-Typ muss einer von {RETOUCH} sein")
    if not 64 <= out["width"] <= 4000:
        raise ValueError("Breite muss zwischen 64 und 4000 Pixel liegen")
    if not 72 <= out["dpi"] <= 1200:
        raise ValueError("DPI muss zwischen 72 und 1200 liegen")
    if not 50 <= out["quality"] <= 100:
        raise ValueError("JPEG-Qualität muss zwischen 50 und 100 liegen")
    if out["max_kb"] and not 10 <= out["max_kb"] <= 20000:
        raise ValueError("Höchste Dateigröße muss 0 (ohne) oder zwischen 10 und 20000 KB liegen")
    if out["background"] and out["background"] not in backgrounds:
        raise ValueError(f"Unbekannter Hintergrund: {out['background']}")
    unknown = set(re.findall(r"\{(\w+)\}", out["filename"])) - set(PLACEHOLDERS)
    if unknown:
        raise ValueError(f"Unbekannte Platzhalter im Dateinamen: {', '.join(sorted(unknown))}")
    if not re.sub(r"\{\w+\}", "x", out["filename"]).strip():
        raise ValueError("Dateinamen-Schema ist leer")
    return out


def create(con: sqlite3.Connection, p: dict, backgrounds: set[str] | None = None) -> int:
    v = validate(p, backgrounds or {p.get("background") or ""})
    with con:
        cur = con.execute("INSERT INTO output_presets (name, fmt, width, dpi, background, type, quality, filename, "
                          "retouch, sort, created, max_kb) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (v["name"], v["fmt"], v["width"], v["dpi"], v["background"], v["type"], v["quality"],
                           v["filename"], v["retouch"], v["sort"], time.time(), v["max_kb"]))
    return int(cur.lastrowid)


def update(con: sqlite3.Connection, pid: int, p: dict, backgrounds: set[str]) -> None:
    cur = get(con, pid)
    if cur is None:
        raise KeyError(pid)
    v = validate({**cur, **{k: val for k, val in p.items() if val is not None}}, backgrounds)
    with con:
        con.execute("UPDATE output_presets SET name=?, fmt=?, width=?, dpi=?, background=?, type=?, quality=?, "
                    "filename=?, retouch=?, sort=?, max_kb=? WHERE id=?",
                    (v["name"], v["fmt"], v["width"], v["dpi"], v["background"], v["type"], v["quality"],
                     v["filename"], v["retouch"], v["sort"], v["max_kb"], pid))


def delete(con: sqlite3.Connection, pid: int) -> None:
    with con:
        con.execute("DELETE FROM output_presets WHERE id = ?", (pid,))


# --- Dateinamen -------------------------------------------------------------------------------
def _clean(s: str) -> str:
    s = re.sub(r"[^\w.-]+", "_", s, flags=re.UNICODE)
    s = re.sub(r"_{2,}", "_", s)
    return s.strip("._-")


def filename(schema: str, portrait: dict, person: dict | None, preset_name: str, kind: str) -> str:
    """Dateiname (mit Endung) aus Schema + Portrait-/Personendaten."""
    name = (person or {}).get("name") or portrait.get("person") or ""
    parts = name.split()
    values = {
        "name": name, "vorname": " ".join(parts[:-1]) if len(parts) > 1 else name,
        "nachname": parts[-1] if parts else "",
        "personalnummer": (person or {}).get("external_id") or "",
        "gruppe": GROUP_LABEL.get((person or {}).get("group") or portrait.get("group") or "", ""),
        "bereich": (person or {}).get("unit") or "",
        "datum": datetime.fromtimestamp(portrait.get("created") or time.time()).strftime("%Y-%m-%d"),
        "profil": preset_name, "id": portrait["id"][:8],
    }
    base = _clean(re.sub(r"\{(\w+)\}", lambda m: values.get(m.group(1), ""), schema)) or values["id"]
    return f"{base}.{'jpg' if kind == 'jpg' else 'png'}"


def fit_size(render_fn, quality: int, width: int, max_kb: int, lossy: bool = True) -> bytes:
    """SP-60: ``render_fn(quality, width) -> bytes`` so oft aufrufen, bis die Datei ≤ ``max_kb`` KB ist.
    Erst JPEG-Qualität in 10er-Schritten bis 40 senken (nur ``lossy``), dann Breite um je 15 % verkleinern (min. 96 px).
    Passt es auch dann nicht, wird das kleinste Ergebnis geliefert (Zielsystem meldet den Fehler)."""
    data = render_fn(quality, width)
    q, w = quality, width
    while max_kb and len(data) > max_kb * 1024:
        if lossy and q > 40:
            q = max(40, q - 10)
        elif w > 96:
            w = max(96, int(w * 0.85))
        else:
            break
        data = render_fn(q, w)
    return data
