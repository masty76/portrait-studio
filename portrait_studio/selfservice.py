"""SP-28: Self-Service – Personen aus dem Verzeichnis fordern selbst einen Aufnahme-Link an.

Ablauf: öffentliche Seite ``/neu`` -> Personalnummer + Nachname ODER E-Mail-Adresse. Passt das zu einer aktiven Person
im Verzeichnis, entsteht eine Anfrage. Je nach Einstellung ``self_service``:
  - ``0``      aus (Seite meldet "nicht verfügbar"),
  - ``manual`` Anfrage landet in der Liste "Anfragen" im Verzeichnis; Bearbeiter:innen senden den Link wie gewohnt,
  - ``auto``   der Link geht sofort per E-Mail an die IM VERZEICHNIS hinterlegte Adresse (nie an eine eingegebene).

Datenschutz/Sicherheit: Die Antwort ist immer gleich (kein Verraten, ob jemand im Verzeichnis steht); pro Person
höchstens eine offene Anfrage; automatischer Versand höchstens einmal pro ``AUTO_COOLDOWN``. Rate-Limit pro IP in api.py.
Ein-/Ausgabe: reine DB-Funktionen (sqlite3-Verbindung wie persons/invites).
"""
from __future__ import annotations

import sqlite3
import time

MODES = ("0", "manual", "auto")
AUTO_COOLDOWN = 24 * 3600

SCHEMA = """
CREATE TABLE IF NOT EXISTS self_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    created REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',      -- open | sent | dismissed
    handled_by INTEGER,                        -- Benutzer-ID; NULL bei automatischem Versand
    handled_at REAL,
    note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS self_requests_open ON self_requests(status, created);
"""


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def _norm(s: str) -> str:
    return " ".join((s or "").split()).casefold()


def find_person(con: sqlite3.Connection, number: str = "", last_name: str = "", email: str = "") -> int | None:
    """Aktive Person zu (Personalnummer + Nachname) oder E-Mail. Nachname = letztes Wort des Namens oder
    irgendein Namensteil (Doppelnamen). Ausgetretene Personen werden nicht gefunden."""
    number, last, mail = (number or "").strip(), _norm(last_name), _norm(email)
    if number and last:
        for pid, name in con.execute("SELECT id, name FROM persons WHERE external_id = ? AND exit_date IS NULL",
                                     (number,)):
            parts = _norm(name).split()
            if last in parts or (parts and last == parts[-1]) or last == _norm(name):
                return int(pid)
        return None
    if mail and "@" in mail:
        r = con.execute("SELECT id FROM persons WHERE lower(email) = ? AND exit_date IS NULL", (mail,)).fetchone()
        return int(r[0]) if r else None
    return None


def open_request(con: sqlite3.Connection, person_id: int) -> dict | None:
    r = con.execute("SELECT id, created FROM self_requests WHERE person_id = ? AND status = 'open'",
                    (person_id,)).fetchone()
    return {"id": r[0], "created": r[1]} if r else None


def last_auto_sent(con: sqlite3.Connection, person_id: int) -> float | None:
    r = con.execute("SELECT MAX(handled_at) FROM self_requests WHERE person_id = ? AND status = 'sent' "
                    "AND handled_by IS NULL", (person_id,)).fetchone()
    return r[0] if r and r[0] else None


def create(con: sqlite3.Connection, person_id: int, now: float | None = None) -> int:
    """Neue offene Anfrage (oder die bestehende offene zurückgeben)."""
    cur = open_request(con, person_id)
    if cur:
        return cur["id"]
    with con:
        c = con.execute("INSERT INTO self_requests (person_id, created) VALUES (?, ?)", (person_id, now or time.time()))
    return int(c.lastrowid)


def close(con: sqlite3.Connection, req_id: int, status: str, user_id: int | None, note: str = "") -> None:
    if status not in ("sent", "dismissed"):
        raise ValueError(status)
    with con:
        con.execute("UPDATE self_requests SET status = ?, handled_by = ?, handled_at = ?, note = ? WHERE id = ?",
                    (status, user_id, time.time(), note[:200], req_id))


def close_for_person(con: sqlite3.Connection, person_id: int, user_id: int | None) -> int:
    """Wird ein Link an die Person geschickt (egal wie), sind ihre offenen Anfragen erledigt."""
    with con:
        c = con.execute("UPDATE self_requests SET status = 'sent', handled_by = ?, handled_at = ? "
                        "WHERE person_id = ? AND status = 'open'", (user_id, time.time(), person_id))
    return c.rowcount


def list_open(con: sqlite3.Connection, units: list[str] | None = None) -> list[dict]:
    """Offene Anfragen mit Personendaten; units (SP-42): nur diese Bereiche (None = alle, leere Liste = keine)."""
    sql = ("SELECT r.id, r.created, p.id, p.name, p.unit, p.grp, p.email, p.phone FROM self_requests r "
           "JOIN persons p ON p.id = r.person_id WHERE r.status = 'open' AND p.exit_date IS NULL")
    args: list = []
    if units is not None:
        sql += f" AND p.unit IN ({', '.join('?' * len(units)) or 'NULL'})"
        args += list(units)
    rows = con.execute(sql + " ORDER BY r.created", args).fetchall()
    return [{"id": r[0], "created": r[1], "person_id": r[2], "name": r[3], "unit": r[4], "group": r[5],
             "has_email": bool(r[6]), "has_phone": bool(r[7])} for r in rows]
