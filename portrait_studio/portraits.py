"""SP-23: Galerie – Verzeichnis aller fertigen Portraits (Tabelle ``portraits`` in data/portrait.db).

Pro Portrait liegt in ``data/jobs/<id>/`` nur die freigestellte Vorlage ``cutout.png`` + ``meta.json`` (+ ``enhanced.jpg``
bei KI-Veredelung); fertige Bilder erzeugt ``render.py`` beim Abruf (ADR-010). ``exported`` merkt sich den letzten
Export (für "nur neue exportieren"). Die Tabelle macht die Portraits auffindbar (Name, Gruppe,
Quelle, Besitzer:in) und filterbar. Ein Eintrag entsteht beim Studio-Upload und bei der Abgabe über einen
Einladungslink (SP-30). Löschen entfernt Eintrag UND Dateien. Abgelaufene Portraits
(``portrait_retention_days``) räumt ``api._cleanup_old_jobs`` weg; ``prune_missing`` gleicht danach ab.

Wird ein Benutzerkonto gelöscht, bleiben seine Portraits erhalten (owner = NULL, nur noch für Admins sichtbar).
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

SOURCES = ("studio", "invite")

SCHEMA = """
CREATE TABLE IF NOT EXISTS portraits (
    id TEXT PRIMARY KEY,              -- = Job-ID (Ordnername in data/jobs)
    owner INTEGER REFERENCES users(id) ON DELETE SET NULL,
    person TEXT NOT NULL DEFAULT '',
    grp TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    background TEXT NOT NULL DEFAULT '',
    ai_enhanced INTEGER NOT NULL DEFAULT 0,
    preview_file TEXT NOT NULL DEFAULT 'portrait.jpg',  -- veraltet seit ADR-010, bleibt für alte DBs
    created REAL NOT NULL,
    exported REAL             -- letzter Export (NULL = noch nie -> "neu")
);
CREATE INDEX IF NOT EXISTS portraits_owner ON portraits(owner, created);
"""
_COLS = ("id", "owner", "person", "grp", "source", "background", "ai_enhanced", "preview_file", "created", "exported",
         "person_id",  # person_id: Spalte kommt per Migration aus persons.init (SP-32)
         "status", "reviewed_by", "reviewed_at",  # SP-38 Freigabe: approved | pending
         "comment", "adjusted")  # SP-46: Kommentar je Bild, Zeitpunkt der letzten Nachjustierung
STATUSES = ("approved", "pending")


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(portraits)")}
    for col, ddl in (("exported", "REAL"),                                   # DB von SP-23 Teil 1
                     ("status", "TEXT NOT NULL DEFAULT 'approved'"),        # SP-38: Bestand gilt als freigegeben
                     ("reviewed_by", "INTEGER"), ("reviewed_at", "REAL"),
                     ("comment", "TEXT NOT NULL DEFAULT ''"), ("adjusted", "REAL"),  # SP-46
                     ("pinned", "REAL")):  # v1.7: manuell „aktuell“ gesetzt (Zeitpunkt)
        if col not in have:
            con.execute(f"ALTER TABLE portraits ADD COLUMN {col} {ddl}")
    con.commit()


def migrate_files(jobs_dir: Path) -> int:
    """ADR-010: fertige Bilder alter Jobs entfernen (werden jetzt erzeugt). KI-Bilder bleiben als enhanced.jpg.
    Idempotent; fasst nur Ordner mit vorhandener Vorlage cutout.png an. Gibt Anzahl geänderter Ordner zurück."""
    if not jobs_dir.is_dir():
        return 0
    n = 0
    for d in jobs_dir.iterdir():
        if not (d / "cutout.png").exists() or not (d / "meta.json").exists():
            continue
        old = [d / "portrait.jpg", d / "portrait.png"]
        if not any(p.exists() for p in old):
            continue
        if json.loads((d / "meta.json").read_text()).get("ai_enhanced") and (d / "portrait.jpg").exists():
            (d / "portrait.jpg").replace(d / "enhanced.jpg")
        for p in old:
            p.unlink(missing_ok=True)
        n += 1
    return n


def set_edit(con: sqlite3.Connection, pid: str, comment: str, adjusted: bool) -> None:
    """SP-46: Kommentar speichern; bei geänderter Nachjustierung Zeitstempel setzen und als "neu" markieren
    (exported = NULL), damit Exporte "nur neue" das geänderte Bild wieder mitnehmen."""
    with con:
        if adjusted:
            con.execute("UPDATE portraits SET comment = ?, adjusted = ?, exported = NULL WHERE id = ?",
                        (comment, time.time(), pid))
        else:
            con.execute("UPDATE portraits SET comment = ? WHERE id = ?", (comment, pid))


def add(con: sqlite3.Connection, job_id: str, owner: int | None, meta: dict, source: str,
        person: str = "", group: str = "", person_id: int | None = None, status: str = "approved") -> None:
    cols = tuple(c for c in _COLS if c not in ("exported", "reviewed_by", "reviewed_at", "comment", "adjusted"))
    with con:
        con.execute(f"INSERT OR REPLACE INTO portraits ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    (job_id, owner, " ".join(person.split())[:100], group, source, meta.get("background", ""),
                     int(bool(meta.get("ai_enhanced"))), meta.get("preview_file", "portrait.jpg"), time.time(),
                     person_id, status))


def set_status(con: sqlite3.Connection, pid: str, status: str, reviewer: int | None) -> None:
    if status not in STATUSES:
        raise ValueError(status)
    with con:
        con.execute("UPDATE portraits SET status = ?, reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                    (status, reviewer, time.time(), pid))


def count_pending(con: sqlite3.Connection, owner: int | None, visible: tuple[int, list[str]] | None = None) -> int:
    return len(search(con, owner, status="pending", limit=100_000, visible=visible))


def get(con: sqlite3.Connection, pid: str) -> dict | None:
    r = con.execute(f"SELECT {', '.join(_COLS)} FROM portraits WHERE id = ?", (pid,)).fetchone()
    return dict(zip(_COLS, r, strict=True)) if r else None


def search(con: sqlite3.Connection, owner: int | None, group: str | None = None, q: str | None = None,
           source: str | None = None, limit: int = 500, only_new: bool = False,
           status: str | None = None, visible: tuple[int, list[str]] | None = None,
           person_id: int | None = None) -> list[dict]:
    """owner=None -> alle (Admin). q sucht im Personennamen (Teilstring, ohne Groß/Klein).
    only_new: nur noch nie exportierte. status: approved | pending (None = alle).
    visible=(user_id, bereiche) (SP-42): eigene Uploads ODER Person in einem der Bereiche."""
    where, args = [], []
    if visible is not None:
        uid, units = visible
        marks = ", ".join("?" * len(units)) or "NULL"
        where.append(f"(p.owner = ? OR p.person_id IN (SELECT id FROM persons WHERE unit IN ({marks})))")
        args += [uid, *units]
    if status:
        where.append("p.status = ?"); args.append(status)
    if person_id is not None:  # v1.7: Galerie aus dem Verzeichnis – alle Bilder einer Person
        where.append("p.person_id = ?"); args.append(person_id)
    if only_new:
        where.append("p.exported IS NULL")
    if owner is not None:
        where.append("p.owner = ?"); args.append(owner)
    if group:
        where.append("p.grp = ?"); args.append(group)
    if source:
        where.append("p.source = ?"); args.append(source)
    if q:
        where.append("p.person LIKE ? ESCAPE '\\'")
        args.append("%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
    sql = (f"SELECT {', '.join('p.' + c for c in _COLS)}, u.username FROM portraits p "
           f"LEFT JOIN users u ON u.id = p.owner {'WHERE ' + ' AND '.join(where) if where else ''} "
           "ORDER BY p.created DESC LIMIT ?")
    rows = con.execute(sql, (*args, limit)).fetchall()
    return [dict(zip((*_COLS, "owner_name"), r, strict=True)) for r in rows]


def rank_sql(alias: str = "") -> str:
    """SQL-Ausdruck für „welches Bild ist aktuell“ (v1.7, 2026-12-14): das neueste – wobei „manuell auf aktuell
    setzen“ (``pinned`` = Zeitpunkt) ein älteres Bild nach vorne holt, bis danach ein neueres Bild dazukommt."""
    a = f"{alias}." if alias else ""
    return f"MAX({a}created, COALESCE({a}pinned, 0))"


def set_current(con: sqlite3.Connection, pid: str) -> None:
    """Ein (freigegebenes) Bild manuell zum aktuellen Bild seiner Person machen."""
    with con:
        con.execute("UPDATE portraits SET pinned = ? WHERE id = ?", (time.time(), pid))


def version_states(con: sqlite3.Connection) -> dict[str, str]:
    """Gallery labels for all photos of a person (2026-12-13): "aktuell" = newest approved photo of the person,
    "pendent" = not yet approved, "alt" = older approved photo. A person is identified by person_id, or by name for
    unlinked photos; photos without either count as their own person. Always computed over ALL photos, so filters
    in the gallery do not change the labels."""
    rows = con.execute(f"SELECT id, person, person_id, status FROM portraits ORDER BY {rank_sql()} DESC").fetchall()
    seen: set = set()
    out: dict[str, str] = {}
    for pid, name, person_id, status in rows:
        if status == "pending":
            out[pid] = "pendent"
            continue
        key = ("id", person_id) if person_id is not None else (("name", norm_person(name)) if name.strip() else ("p", pid))
        out[pid] = "alt" if key in seen else "aktuell"
        seen.add(key)
    return out


def update(con: sqlite3.Connection, pid: str, person: str | None = None, group: str | None = None) -> None:
    with con:
        if person is not None:
            con.execute("UPDATE portraits SET person = ? WHERE id = ?", (" ".join(person.split())[:100], pid))
        if group is not None:
            con.execute("UPDATE portraits SET grp = ? WHERE id = ?", (group, pid))


def norm_person(name: str) -> str:
    """Name vergleichbar machen (Leerzeichen zusammenfassen, Groß/Klein egal)."""
    return " ".join(name.split()).casefold()


def ids_of_person(con: sqlite3.Connection, owner: int | None, person: str, person_id: int | None = None) -> list[str]:
    """Alle Portrait-IDs dieser Person: per person_id (zuverlässig) und – für nicht verknüpfte – per Name.
    owner=None -> alle, sonst nur eigene."""
    target = norm_person(person)
    rows = con.execute("SELECT id, person, owner, person_id FROM portraits").fetchall()
    return [i for i, p, o, pid in rows
            if (owner is None or o == owner)
            and ((person_id is not None and pid == person_id) or (pid is None and target and norm_person(p) == target))]


def mark_exported(con: sqlite3.Connection, ids: list[str]) -> None:
    now = time.time()
    with con:
        con.executemany("UPDATE portraits SET exported = ? WHERE id = ?", [(now, i) for i in ids])


def set_ai(con: sqlite3.Connection, pid: str, ai: bool) -> None:
    """SP-65: KI-Version neu erzeugt/entfernt -> Kennzeichen setzen; Bild gilt wieder als "neu" für den Export."""
    with con:
        con.execute("UPDATE portraits SET ai_enhanced = ?, exported = NULL WHERE id = ?", (int(ai), pid))


def delete(con: sqlite3.Connection, pid: str) -> None:
    with con:
        con.execute("DELETE FROM portraits WHERE id = ?", (pid,))


def prune_missing(con: sqlite3.Connection, jobs_dir: Path) -> None:
    """Einträge entfernen, deren Ordner (z. B. durch die Aufbewahrungsfrist) gelöscht wurde."""
    ids = [r[0] for r in con.execute("SELECT id FROM portraits")]
    gone = [(i,) for i in ids if not (jobs_dir / i).is_dir()]
    if gone:
        with con:
            con.executemany("DELETE FROM portraits WHERE id = ?", gone)


def backfill(con: sqlite3.Connection, jobs_dir: Path) -> int:
    """Jobs von vor SP-23 (nur meta.json, kein Eintrag) einmalig übernehmen. Gibt Anzahl zurück."""
    if not jobs_dir.is_dir():
        return 0
    known = {r[0] for r in con.execute("SELECT id FROM portraits")}
    n = 0
    for d in jobs_dir.iterdir():
        mp = d / "meta.json"
        if d.name in known or not mp.exists():
            continue
        meta = json.loads(mp.read_text())
        inv = meta.get("invite") or {}
        owner = meta.get("owner")
        # Nur übernehmen, wenn das Konto schon VOR dem Job existierte – sonst ist es eine neu vergebene ID
        # eines gelöschten Kontos (SQLite vergibt IDs neu) und das Bild gehört jemand anderem.
        if owner is not None and not con.execute("SELECT 1 FROM users WHERE id = ? AND created <= ?",
                                                 (owner, mp.stat().st_mtime)).fetchone():
            owner = None
        add(con, d.name, owner, meta, "invite" if inv else "studio", inv.get("person", meta.get("person", "")),
            inv.get("group", meta.get("group", "")))
        con.execute("UPDATE portraits SET created = ? WHERE id = ?", (mp.stat().st_mtime, d.name))
        con.commit()
        n += 1
    return n
