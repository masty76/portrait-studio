"""SP-37: Hintergrund-Aufgaben (Erinnerungen, später Austritts-Löschung SP-40, "Foto veraltet" SP-41).

Die App startet beim Hochfahren eine asyncio-Schleife (api.py), die alle ``scheduler_interval_s`` Sekunden
``run_all`` im Threadpool ausführt. Es läuft genau ein uvicorn-Worker (systemd-Unit), daher keine Doppelausführung;
zusätzlich verhindert ein Prozess-Lock überlappende Läufe (z. B. "Jetzt ausführen" während eines Laufs).
Jede Aufgabe ist eine Funktion ``(con, now) -> dict`` (Zeit injizierbar -> testbar). Ergebnis/Fehler je Aufgabe
landen in ``scheduler_runs`` und werden in den Einstellungen angezeigt. Ein Fehler stoppt die anderen nicht.
"""
from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable

log = logging.getLogger(__name__)
Task = Callable[[sqlite3.Connection, float], dict]

SCHEMA = """
CREATE TABLE IF NOT EXISTS scheduler_runs (
    task TEXT PRIMARY KEY,
    last_run REAL, last_ok REAL, last_error TEXT, detail TEXT
);
"""
_lock = threading.Lock()


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def run_all(con: sqlite3.Connection, tasks: dict[str, Task], now: float | None = None) -> dict:
    """Alle Aufgaben ausführen. Gibt {task: detail | {"error": ...}} zurück; überlappende Läufe -> {"busy": True}."""
    if not _lock.acquire(blocking=False):
        return {"busy": True}
    try:
        now = time.time() if now is None else now
        out = {}
        for name, fn in tasks.items():
            try:
                detail = fn(con, now) or {}
                with con:
                    con.execute("INSERT INTO scheduler_runs (task, last_run, last_ok, last_error, detail) "
                                "VALUES (?, ?, ?, NULL, ?) ON CONFLICT(task) DO UPDATE SET last_run = excluded.last_run, "
                                "last_ok = excluded.last_ok, last_error = NULL, detail = excluded.detail",
                                (name, now, now, json.dumps(detail, ensure_ascii=False)))
                out[name] = detail
            except Exception as exc:  # noqa: BLE001 – eine Aufgabe darf die anderen nicht stoppen
                log.exception("Hintergrund-Aufgabe %s fehlgeschlagen", name)
                with con:
                    con.execute("INSERT INTO scheduler_runs (task, last_run, last_error) VALUES (?, ?, ?) "
                                "ON CONFLICT(task) DO UPDATE SET last_run = excluded.last_run, last_error = excluded.last_error",
                                (name, now, str(exc)[:500]))
                out[name] = {"error": str(exc)[:500]}
        return out
    finally:
        _lock.release()


def status(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute("SELECT task, last_run, last_ok, last_error, detail FROM scheduler_runs ORDER BY task").fetchall()
    return [{"task": t, "last_run": lr, "last_ok": lo, "last_error": le, "detail": json.loads(d) if d else None}
            for t, lr, lo, le, d in rows]
