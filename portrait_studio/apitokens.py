"""SP-43c: Zugriff für Fremdsysteme – API-Tokens (nur lesen) und öffentliche Bild-URLs.

API-Tokens: ``Authorization: Bearer ps_…``; gespeichert wird nur der SHA-256 (Token einmal sichtbar, wie Passwörter).
Rechte: nur lesen (Personenliste, aktuelles freigegebenes Portrait in einem Ausgabeprofil).

Öffentliche Bild-URLs (z. B. Intranet-Profilbild): ``/p/<id>.<mac>``. ``mac`` = HMAC-SHA256(PS_SECRET_KEY,
"<id>:<nonce>") – reproduzierbar (Admins können die URL jederzeit wieder anzeigen), aber ohne den Schlüssel aus .env
nicht aus der DB ableitbar. Widerruf = Eintrag löschen. Ausgeliefert wird immer das neueste FREIGEGEBENE Portrait der
Person im gewählten Ausgabeprofil; ausgetretene Personen -> 404.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL, token_hash TEXT NOT NULL UNIQUE, created REAL NOT NULL, last_used REAL,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS public_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person_id INTEGER NOT NULL REFERENCES persons(id) ON DELETE CASCADE,
    preset_id INTEGER NOT NULL, nonce TEXT NOT NULL, created REAL NOT NULL, hits INTEGER NOT NULL DEFAULT 0
);
"""


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def _h(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- API-Tokens ----------------------------------------------------------------------------------
def create_token(con: sqlite3.Connection, name: str) -> tuple[int, str]:
    name = " ".join(name.split())[:60]
    if not name:
        raise ValueError("Name fehlt")
    token = "ps_" + secrets.token_urlsafe(32)
    with con:
        cur = con.execute("INSERT INTO api_tokens (name, token_hash, created) VALUES (?, ?, ?)", (name, _h(token), time.time()))
    return int(cur.lastrowid), token


def list_tokens(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT id, name, created, last_used, active FROM api_tokens ORDER BY created DESC").fetchall()
    return [dict(zip(("id", "name", "created", "last_used", "active"), r, strict=True)) for r in rows]


def revoke_token(con: sqlite3.Connection, tid: int) -> bool:
    with con:
        return con.execute("DELETE FROM api_tokens WHERE id = ?", (tid,)).rowcount == 1


def check_token(con: sqlite3.Connection, token: str | None) -> int | None:
    if not token or not token.startswith("ps_"):
        return None
    r = con.execute("SELECT id FROM api_tokens WHERE token_hash = ? AND active = 1", (_h(token),)).fetchone()
    if r:
        with con:
            con.execute("UPDATE api_tokens SET last_used = ? WHERE id = ?", (time.time(), r[0]))
    return r[0] if r else None


# --- Öffentliche Bild-URLs -------------------------------------------------------------------------
def _mac(secret_key: str, link_id: int, nonce: str) -> str:
    d = hmac.new(secret_key.encode(), f"{link_id}:{nonce}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(d[:24]).decode().rstrip("=")


def create_link(con: sqlite3.Connection, person_id: int, preset_id: int) -> int:
    with con:
        cur = con.execute("INSERT INTO public_links (person_id, preset_id, nonce, created) VALUES (?, ?, ?, ?)",
                          (person_id, preset_id, secrets.token_hex(16), time.time()))
    return int(cur.lastrowid)


def link_token(con: sqlite3.Connection, link_id: int, secret_key: str) -> str:
    nonce = con.execute("SELECT nonce FROM public_links WHERE id = ?", (link_id,)).fetchone()[0]
    return f"{link_id}.{_mac(secret_key, link_id, nonce)}"


def list_links(con: sqlite3.Connection, person_id: int | None = None) -> list[dict]:
    sql = ("SELECT l.id, l.person_id, p.name, l.preset_id, o.name, l.created, l.hits FROM public_links l "
           "JOIN persons p ON p.id = l.person_id LEFT JOIN output_presets o ON o.id = l.preset_id")
    rows = con.execute(sql + (" WHERE l.person_id = ?" if person_id else "") + " ORDER BY l.created DESC",
                       (person_id,) if person_id else ()).fetchall()
    return [dict(zip(("id", "person_id", "person", "preset_id", "preset", "created", "hits"), r, strict=True)) for r in rows]


def delete_link(con: sqlite3.Connection, link_id: int) -> bool:
    with con:
        return con.execute("DELETE FROM public_links WHERE id = ?", (link_id,)).rowcount == 1


def resolve_link(con: sqlite3.Connection, token: str, secret_key: str) -> dict | None:
    """Token prüfen (konstante Zeit) -> {person_id, preset_id} oder None."""
    try:
        sid, mac = token.split(".", 1)
        link_id = int(sid)
    except ValueError:
        return None
    r = con.execute("SELECT person_id, preset_id, nonce FROM public_links WHERE id = ?", (link_id,)).fetchone()
    if r is None or not hmac.compare_digest(_mac(secret_key, link_id, r[2]), mac):
        return None
    with con:
        con.execute("UPDATE public_links SET hits = hits + 1 WHERE id = ?", (link_id,))
    return {"person_id": r[0], "preset_id": r[1]}
