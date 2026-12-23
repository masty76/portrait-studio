"""SP-30: Einladungslinks pro Person – Foto aufnehmen ohne Login, Link danach ungültig (ADR-008).

Ablauf:
1. Angemeldete:r Benutzer:in erstellt einen Link für eine Person (Name, Gruppe, Hintergrund).
   Der Link enthält ein Zufallstoken (~192 bit); in der DB steht nur dessen SHA-256 (wie Sessions, auth.py).
   Das Token wird daher nur EINMAL angezeigt – verloren -> Link widerrufen und neu erstellen.
2. Die eingeladene Person öffnet ``/e/<token>``, nimmt beliebig oft ein Foto auf (Entwurf, ersetzt den
   vorherigen) und sieht Vorschau + Prüfergebnis.
3. Erst wenn die Prüfung ok ist (keine blockierenden Warnungen, ``BLOCKING``) UND die Person bestätigt
   (inkl. Einwilligung), wird der Entwurf zum normalen Job der einladenden Person und der Link ist verbraucht.

Ein-/Ausgabe: reine DB-Funktionen auf einer sqlite3-Verbindung (dieselbe Datei wie auth.py).
Grenzen: kein Mailversand (SP-24). KI-Veredelung: immer, wenn eingeschaltet, nach bestandener Prüfung, ohne Namen (ADR-014).
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
import time
from dataclasses import dataclass

from .pipeline import quality

GROUPS = ("mitarbeitende", "bewohnende")  # Q6

# Prüfergebnisse, die eine Abgabe verhindern ("Prüfung okay", 2026-11-10).
# multiple_faces blockiert nicht: das größte Gesicht wird verwendet, die Person sieht das Ergebnis.
BLOCKING = {"low_resolution", "head_tilted", "head_turned", "blurry", "too_dark", "too_bright",
            "head_cropped", "shoulders_cropped"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS invites (
    id INTEGER PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    person TEXT NOT NULL,
    grp TEXT NOT NULL,
    background TEXT NOT NULL,
    created_by INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL NOT NULL,
    expires REAL NOT NULL,
    used REAL,              -- Zeitpunkt der Abgabe (NULL = offen)
    revoked REAL,           -- Zeitpunkt des Widerrufs
    job_id TEXT             -- Ergebnis-Job nach der Abgabe
);
"""


@dataclass(frozen=True)
class Invite:
    id: int
    person: str
    group: str
    background: str
    created_by: int
    created: float
    expires: float
    used: float | None
    revoked: float | None
    job_id: str | None
    person_id: int | None = None   # SP-32: Verknüpfung zum Personenverzeichnis (Spalte per Migration)
    reminders_sent: int = 0        # SP-37: Anzahl automatischer Erinnerungen in dieser Einladungs-Kette
    last_reminder: float | None = None

    @property
    def state(self) -> str:
        if self.used:
            return "used"
        if self.revoked:
            return "revoked"
        if self.expires <= time.time():
            return "expired"
        return "open"

    def public(self) -> dict:
        return {"id": self.id, "person": self.person, "group": self.group, "background": self.background,
                "created": self.created, "expires": self.expires, "used": self.used, "state": self.state,
                "job_id": self.job_id, "person_id": self.person_id}


_COLS = ("id, person, grp, background, created_by, created, expires, used, revoked, job_id, person_id, "
         "reminders_sent, last_reminder")


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(invites)")}
    for col, ddl in (("reminders_sent", "INTEGER NOT NULL DEFAULT 0"), ("last_reminder", "REAL")):  # SP-37
        if col not in have:
            con.execute(f"ALTER TABLE invites ADD COLUMN {col} {ddl}")
    con.commit()


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(con: sqlite3.Connection, created_by: int, person: str, group: str, background: str,
           days: float, person_id: int | None = None, reminders_sent: int = 0,
           now: float | None = None) -> tuple[str, Invite]:
    """Neue Einladung. Gibt (Klartext-Token, Invite) zurück – das Token wird nirgends gespeichert.
    reminders_sent/now: für Erinnerungen (SP-37) – die Kette zählt weiter, Zeit ist in Tests injizierbar."""
    person = " ".join(person.split())
    if not person or len(person) > 100:
        raise ValueError("Name fehlt oder ist zu lang (max. 100 Zeichen)")
    if group not in GROUPS:
        raise ValueError(f"Gruppe muss eine von {GROUPS} sein")
    token = secrets.token_urlsafe(24)
    now = time.time() if now is None else now
    with con:
        cur = con.execute("INSERT INTO invites (token_hash, person, grp, background, created_by, created, expires, "
                          "person_id, reminders_sent, last_reminder) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (_hash(token), person, group, background, created_by, now, now + days * 86400, person_id,
                           reminders_sent, now if reminders_sent else None))
    inv = get(con, int(cur.lastrowid))
    assert inv is not None
    return token, inv


def get(con: sqlite3.Connection, invite_id: int) -> Invite | None:
    row = con.execute(f"SELECT {_COLS} FROM invites WHERE id = ?", (invite_id,)).fetchone()
    return Invite(*row) if row else None


def by_token(con: sqlite3.Connection, token: str | None) -> Invite | None:
    """Einladung zum Token – egal in welchem Zustand (Aufrufer prüft ``state``)."""
    if not token or len(token) > 100:
        return None
    row = con.execute(f"SELECT {_COLS} FROM invites WHERE token_hash = ?", (_hash(token),)).fetchone()
    return Invite(*row) if row else None


def list_for(con: sqlite3.Connection, user_id: int | None) -> list[Invite]:
    """Einladungen einer Person (user_id) oder alle (None = Admin), neueste zuerst."""
    if user_id is None:
        rows = con.execute(f"SELECT {_COLS} FROM invites ORDER BY created DESC").fetchall()
    else:
        rows = con.execute(f"SELECT {_COLS} FROM invites WHERE created_by = ? ORDER BY created DESC",
                           (user_id,)).fetchall()
    return [Invite(*r) for r in rows]


def revoke(con: sqlite3.Connection, invite_id: int) -> bool:
    with con:
        return con.execute("UPDATE invites SET revoked = ? WHERE id = ? AND used IS NULL AND revoked IS NULL",
                           (time.time(), invite_id)).rowcount == 1


def revoke_open_for_person(con: sqlite3.Connection, owner: int | None, person: str) -> int:
    """Offene Links einer Person zurückziehen (bei Austritt). owner=None -> alle."""
    target = " ".join(person.split()).casefold()
    n = 0
    for inv in list_for(con, owner):
        if inv.state == "open" and " ".join(inv.person.split()).casefold() == target:
            n += revoke(con, inv.id)
    return n


def revoke_open_for_person_id(con: sqlite3.Connection, person_id: int) -> int:
    """Offene Links einer Person (per ID) zurückziehen – z. B. vor dem Versand eines neuen Links."""
    with con:
        return con.execute("UPDATE invites SET revoked = ? WHERE person_id = ? AND used IS NULL AND revoked IS NULL",
                           (time.time(), person_id)).rowcount


def consume(con: sqlite3.Connection, invite_id: int, job_id: str) -> bool:
    """Link verbrauchen. Atomar: nur EIN gleichzeitiger Bestätigungsaufruf gewinnt (rowcount)."""
    with con:
        return con.execute("UPDATE invites SET used = ?, job_id = ? WHERE id = ? AND used IS NULL "
                           "AND revoked IS NULL AND expires > ?",
                           (time.time(), job_id, invite_id, time.time())).rowcount == 1


def blocking_warnings(warnings: list[dict], blocking: set[str] | None = None) -> list[dict]:
    """Befunde, die eine Abgabe verhindern. ``blocking``: aus den Admin-Einstellungen (SP-21), sonst BLOCKING."""
    codes = BLOCKING if blocking is None else blocking
    # SP-85: Hauptursache zuerst (quality.PRIORITY), damit die Oberfläche genau eine Handlung voranstellen kann
    return quality.rank([w for w in warnings if w.get("code") in codes])
