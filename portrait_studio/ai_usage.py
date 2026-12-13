"""SP-33: Protokoll der KI-Aufrufe (Token-Zähler) – Tabelle ``ai_usage`` in data/portrait.db.

Jeder Aufruf der Bild-KI wird mit Modell, Gruppe, Benutzer:in, Portrait und Tokens laut API gespeichert, auch
fehlgeschlagene (ok=0; die können je nach Fehler trotzdem kosten). ``summary`` liefert Summen für heute, den
laufenden Monat und gesamt, je Modell und die letzten Aufrufe – für die Einstellungsseite.
"""
from __future__ import annotations

import sqlite3
import time
from datetime import datetime

_now = time.time  # Uhr (Tests frieren sie ein – sonst kippen "heute"-Zahlen über Mitternacht)

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    user_id INTEGER,
    portrait_id TEXT,
    provider TEXT NOT NULL DEFAULT 'openai',
    model TEXT NOT NULL,
    grp TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    total_tokens INTEGER NOT NULL DEFAULT 0,
    ok INTEGER NOT NULL DEFAULT 1,
    error TEXT
);
CREATE INDEX IF NOT EXISTS ai_usage_ts ON ai_usage(ts);
"""


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def record(con: sqlite3.Connection, usage: dict, user_id: int | None, portrait_id: str | None, group: str) -> None:
    with con:
        con.execute("INSERT INTO ai_usage (ts, user_id, portrait_id, model, grp, input_tokens, output_tokens, "
                    "total_tokens, ok, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (_now(), user_id, portrait_id, usage.get("model", "?"), group or "",
                     int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0),
                     int(usage.get("total_tokens") or 0), int(bool(usage.get("ok"))), usage.get("error")))


def month_start(now: float | None = None) -> float:
    d = datetime.fromtimestamp(now or _now())
    return datetime(d.year, d.month, 1).timestamp()


def _sum(con: sqlite3.Connection, since: float) -> dict:
    r = con.execute("SELECT COUNT(*), COALESCE(SUM(ok), 0), COALESCE(SUM(input_tokens), 0), "
                    "COALESCE(SUM(output_tokens), 0), COALESCE(SUM(total_tokens), 0) FROM ai_usage WHERE ts >= ?",
                    (since,)).fetchone()
    return dict(zip(("calls", "ok", "input_tokens", "output_tokens", "total_tokens"), r, strict=True))


def summary(con: sqlite3.Connection, recent: int = 20) -> dict:
    now = _now()
    d = datetime.fromtimestamp(now)
    today = datetime(d.year, d.month, d.day).timestamp()
    by_model = [dict(zip(("model", "calls", "total_tokens"), r, strict=True)) for r in con.execute(
        "SELECT model, COUNT(*), SUM(total_tokens) FROM ai_usage WHERE ts >= ? GROUP BY model ORDER BY 3 DESC",
        (month_start(now),))]
    last = [dict(zip(("ts", "model", "grp", "total_tokens", "ok", "error", "username"), r, strict=True))
            for r in con.execute("SELECT a.ts, a.model, a.grp, a.total_tokens, a.ok, a.error, u.username FROM ai_usage a "
                                 "LEFT JOIN users u ON u.id = a.user_id ORDER BY a.ts DESC LIMIT ?", (recent,))]
    return {"today": _sum(con, today), "month": _sum(con, month_start(now)), "total": _sum(con, 0),
            "month_by_model": by_model, "recent": last}
