"""SP-59: Kiosk-/Fotobox-Modus – ein Tablet am Empfang nimmt Portraits für Personen aus dem Verzeichnis auf.

Ablauf: Eine Bearbeiterin / ein Admin meldet sich auf dem Tablet an und richtet es unter ``/kiosk`` als Kiosk ein.
Dabei entsteht ein **Geräte-Token** (Cookie ``ps_kiosk``, HttpOnly), und die eigene Anmeldung auf dem Tablet wird
beendet – Galerie, Verzeichnis und Einstellungen sind vom Tablet aus danach nicht mehr erreichbar. Die Person gibt
Personalnummer + Nachname ein (wie auf ``/neu``); passt das zu einer aktiven Person in den Bereichen der einrichtenden
Person, entsteht eine kurzlebige Einladung (``LINK_MINUTES``) und das Tablet öffnet die normale Aufnahmeseite. Danach
(oder bei Untätigkeit) kehrt es selbst zum Startbildschirm zurück (``static/kiosk-return.js``).

Das Token kann nur das: Personen per Nummer + Nachname finden und eine Einladung für sie erzeugen. Es sieht keine
Listen und keine Bilder. Gespeichert wird nur der SHA-256 des Tokens. Widerruf in der Geräteliste (Einstellungen).
Ein-/Ausgabe: reine DB-Funktionen (sqlite3-Verbindung wie persons/invites); Rate-Limit und Cookies in api.py.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time

from .auth import User

COOKIE = "ps_kiosk"
DEFAULT_DAYS = 90          # Gerät bleibt so lange eingerichtet (danach neu einrichten)
LINK_MINUTES = 30          # Gültigkeit der am Kiosk erzeugten Einladung – nur für die laufende Aufnahme

SCHEMA = """
CREATE TABLE IF NOT EXISTS kiosk_devices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_by INTEGER NOT NULL,
    created REAL NOT NULL,
    expires REAL NOT NULL,
    last_used REAL,
    uses INTEGER NOT NULL DEFAULT 0,
    revoked INTEGER NOT NULL DEFAULT 0
);
"""


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(con: sqlite3.Connection, name: str, user_id: int, days: float = DEFAULT_DAYS,
           now: float | None = None) -> tuple[str, int]:
    """Neues Kiosk-Gerät; gibt (Klartext-Token, id) zurück – das Token wird nirgends gespeichert."""
    name = " ".join((name or "").split())[:60] or "Kiosk"
    token = "psk_" + secrets.token_urlsafe(32)
    now = time.time() if now is None else now
    with con:
        cur = con.execute("INSERT INTO kiosk_devices (name, token_hash, created_by, created, expires) "
                          "VALUES (?, ?, ?, ?, ?)", (name, _h(token), user_id, now, now + days * 86400))
    return token, int(cur.lastrowid)


def device(con: sqlite3.Connection, token: str | None, now: float | None = None) -> tuple[dict, User] | None:
    """Gültiges Gerät + die einrichtende Person (deren Rolle/Bereiche gelten). Ungültig, wenn widerrufen, abgelaufen
    oder die Person nicht mehr aktiv bzw. keine Bearbeiterin mehr ist (Rechte werden bei jedem Aufruf neu geprüft)."""
    if not token or not token.startswith("psk_"):
        return None
    now = time.time() if now is None else now
    r = con.execute(
        "SELECT d.id, d.name, u.id, u.username, u.role, u.units FROM kiosk_devices d JOIN users u ON u.id = d.created_by "
        "WHERE d.token_hash = ? AND d.revoked = 0 AND d.expires > ? AND u.active = 1", (_h(token), now)).fetchone()
    if r is None:
        return None
    user = User(r[2], r[3], r[4], tuple(json.loads(r[5] or "[]")))
    if not user.can_edit:
        return None
    return {"id": r[0], "name": r[1]}, user


def touch(con: sqlite3.Connection, device_id: int) -> None:
    with con:
        con.execute("UPDATE kiosk_devices SET last_used = ?, uses = uses + 1 WHERE id = ?", (time.time(), device_id))


def list_devices(con: sqlite3.Connection, user_id: int | None = None) -> list[dict]:
    """Geräte (ohne Token); user_id: nur die selbst eingerichteten (None = alle, für Admins)."""
    sql = ("SELECT d.id, d.name, d.created, d.expires, d.last_used, d.uses, d.revoked, u.username "
           "FROM kiosk_devices d LEFT JOIN users u ON u.id = d.created_by")
    args: tuple = ()
    if user_id is not None:
        sql += " WHERE d.created_by = ?"
        args = (user_id,)
    now = time.time()
    return [{"id": r[0], "name": r[1], "created": r[2], "expires": r[3], "last_used": r[4], "uses": r[5],
             "active": not r[6] and r[3] > now, "created_by": r[7] or ""}
            for r in con.execute(sql + " ORDER BY d.created DESC", args)]


def revoke(con: sqlite3.Connection, device_id: int, user_id: int | None = None) -> bool:
    """Gerät sperren; user_id: nur eigenes Gerät (None = jedes, für Admins)."""
    sql, args = "UPDATE kiosk_devices SET revoked = 1 WHERE id = ?", [device_id]
    if user_id is not None:
        sql += " AND created_by = ?"
        args.append(user_id)
    with con:
        return con.execute(sql, args).rowcount > 0
