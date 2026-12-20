"""SP-43: Anbindungen – Export-Ziele (Ordner/SMB/SFTP/WebDAV) und Webhooks mit Warteschlange.

Modell: pro Ziel und Person liegt höchstens EINE Datei im Ziel (neuestes freigegebenes Portrait, im Ausgabeprofil
des Ziels, Dateiname nach dessen Schema). ``sync`` stellt diesen Soll-Zustand her:
- Person aktiv + freigegebenes Portrait -> Datei schreiben (alte Datei mit anderem Namen wird gelöscht).
- sonst (ausgetreten, gelöscht, kein Foto) -> Datei im Ziel löschen, falls ``delete_on_remove``.
Was wo liegt, merkt ``export_files`` (überlebt das Löschen der Person -> Datei kann noch entfernt werden).

Änderungen (Freigabe, Upload, Löschen, Austritt, Umbenennen) legen Aufträge in ``export_queue``. Abgearbeitet wird
sofort im Hintergrund-Thread (``api._kick_targets``) und zusätzlich durch den Scheduler (Wiederholungen mit
Backoff 2/10/30/120 min, danach als Fehler stehen gelassen und in den Einstellungen sichtbar).
Webhooks bekommen Ereignisse (portrait.approved, portrait.removed, person.exited, person.deleted) als JSON.
Personen ohne Verzeichnis-Eintrag (Studio-Uploads ohne Person) werden nicht übertragen – es fehlt die Identität.

SP-86: Jedes Ziel kann einen Verwendungszweck tragen („Dokumentationssystem“, „Intranet“). ``uses(con, group)`` liefert
die Zwecke der aktiven Datei-Ziele einer Gruppe – die Einwilligung auf der Einladungsseite nennt sie konkret
(EDÖB/DSGVO: die Person muss wissen, wo ihr Foto verwendet wird).
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Callable

from . import appsettings, connectors, output_presets, persons

TYPES = {"local": "Ordner auf dem Server", "smb": "Windows-Freigabe (SMB)", "sftp": "SFTP", "webdav": "WebDAV",
         "webhook": "Webhook (Benachrichtigung)"}
EVENTS = ("portrait.approved", "portrait.removed", "person.exited", "person.deleted")
BACKOFF_MIN = (2, 10, 30, 120)
MAX_ATTEMPTS = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS export_targets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    type TEXT NOT NULL,
    config TEXT NOT NULL DEFAULT '{}',     -- nicht-geheime Angaben (host, port, share, path, url, username, …)
    secret TEXT NOT NULL DEFAULT '',       -- Passwort bzw. Webhook-Geheimnis, Fernet-verschlüsselt
    preset_id INTEGER,                     -- Ausgabeprofil (SP-35)
    groups TEXT NOT NULL DEFAULT '[]',     -- [] = alle Gruppen
    auto INTEGER NOT NULL DEFAULT 1,       -- bei Änderungen automatisch übertragen
    delete_on_remove INTEGER NOT NULL DEFAULT 1,
    active INTEGER NOT NULL DEFAULT 1,
    purpose TEXT NOT NULL DEFAULT '',      -- SP-86: Verwendungszweck für den Einwilligungstext ('' = nicht nennen)
    created REAL NOT NULL,
    last_ok REAL, last_error TEXT
);
CREATE TABLE IF NOT EXISTS export_files (
    target_id INTEGER NOT NULL, person_id INTEGER NOT NULL, filename TEXT NOT NULL, portrait_id TEXT,
    synced REAL NOT NULL, PRIMARY KEY (target_id, person_id)
);
CREATE TABLE IF NOT EXISTS export_queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_id INTEGER NOT NULL, person_id INTEGER, action TEXT NOT NULL,   -- sync | event
    payload TEXT NOT NULL DEFAULT '{}', attempts INTEGER NOT NULL DEFAULT 0, next_try REAL NOT NULL,
    last_error TEXT, created REAL NOT NULL
);
"""
_COLS = ("id", "name", "type", "config", "secret", "preset_id", "groups", "auto", "delete_on_remove", "active",
         "purpose", "created", "last_ok", "last_error")
_lock = threading.Lock()


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(export_targets)")}
    if "purpose" not in cols:   # SP-86: Migration bestehender Datenbanken
        with con:
            con.execute("ALTER TABLE export_targets ADD COLUMN purpose TEXT NOT NULL DEFAULT ''")


# --- Ziele verwalten ---------------------------------------------------------------------------
def _row(r) -> dict:
    d = dict(zip(_COLS, r, strict=True))
    d["config"], d["groups"] = json.loads(d["config"]), json.loads(d["groups"])
    for k in ("auto", "delete_on_remove", "active"):
        d[k] = bool(d[k])
    return d


def public(t: dict) -> dict:
    """Für die API: ohne Geheimnis, nur 'gesetzt ja/nein'."""
    return {**{k: v for k, v in t.items() if k != "secret"}, "secret_set": bool(t["secret"])}


def list_all(con: sqlite3.Connection) -> list[dict]:
    return [_row(r) for r in con.execute(f"SELECT {', '.join(_COLS)} FROM export_targets ORDER BY name")]


def get(con: sqlite3.Connection, tid: int) -> dict | None:
    r = con.execute(f"SELECT {', '.join(_COLS)} FROM export_targets WHERE id = ?", (tid,)).fetchone()
    return _row(r) if r else None


CONFIG_KEYS = {"local": ("path",), "smb": ("host", "port", "share", "path", "username"),
               "sftp": ("host", "port", "path", "username", "hostkey"), "webdav": ("url", "username"),
               "webhook": ("url", "events")}


def validate(d: dict, preset_ids: set[int]) -> dict:
    t = d.get("type")
    if t not in TYPES:
        raise ValueError(f"Typ muss einer von {', '.join(TYPES)} sein")
    name = " ".join(str(d.get("name", "")).split())[:60]
    if not name:
        raise ValueError("Name fehlt")
    cfg = {k: v for k, v in (d.get("config") or {}).items() if k in CONFIG_KEYS[t]}
    if t in ("smb", "sftp") and not cfg.get("host"):
        raise ValueError("Server (host) fehlt")
    if t == "smb" and not cfg.get("share"):
        raise ValueError("Freigabe (share) fehlt")
    if t == "local" and not str(cfg.get("path", "")).startswith("/"):
        raise ValueError("Ordner als absoluter Pfad, z. B. /mnt/dok/portraits")
    if t in ("webdav", "webhook") and not str(cfg.get("url", "")).startswith(("https://", "http://")):
        raise ValueError("URL muss mit https:// beginnen")
    if "port" in cfg and cfg["port"] not in ("", None):
        cfg["port"] = int(cfg["port"])
    if t == "webhook":
        cfg["events"] = [e for e in (cfg.get("events") or list(EVENTS)) if e in EVENTS] or list(EVENTS)
    preset = d.get("preset_id")
    if t != "webhook":
        if preset in (None, "") or int(preset) not in preset_ids:
            raise ValueError("Bitte ein Ausgabeprofil wählen")
        preset = int(preset)
    else:
        preset = None
    groups = [g for g in (d.get("groups") or []) if g in persons.GROUPS]
    return {"name": name, "type": t, "config": cfg, "preset_id": preset, "groups": groups,
            "auto": bool(d.get("auto", True)), "delete_on_remove": bool(d.get("delete_on_remove", True)),
            "active": bool(d.get("active", True)), "purpose": " ".join(str(d.get("purpose") or "").split())[:60]}


def save(con: sqlite3.Connection, d: dict, secret_key: str | None, preset_ids: set[int], tid: int | None = None) -> int:
    cur = get(con, tid) if tid else None
    if tid and cur is None:
        raise KeyError(tid)
    merged = {**(cur or {}), **{k: v for k, v in d.items() if v is not None}}
    if cur and "config" in d:  # Teil-Update der Konfiguration
        merged["config"] = {**cur["config"], **(d["config"] or {})}
    v = validate(merged, preset_ids)
    if cur and (v["config"].get("host") != cur["config"].get("host") or v["config"].get("port") != cur["config"].get("port")):
        v["config"].pop("hostkey", None)  # anderer Server -> Schlüssel neu prüfen
    secret = cur["secret"] if cur else ""
    if d.get("secret"):
        secret = appsettings._fernet(secret_key).encrypt(str(d["secret"]).encode()).decode()
    vals = (v["name"], v["type"], json.dumps(v["config"]), secret, v["preset_id"], json.dumps(v["groups"]),
            int(v["auto"]), int(v["delete_on_remove"]), int(v["active"]), v["purpose"])
    with con:
        if cur:
            con.execute("UPDATE export_targets SET name=?, type=?, config=?, secret=?, preset_id=?, groups=?, auto=?, "
                        "delete_on_remove=?, active=?, purpose=? WHERE id=?", (*vals, tid))
            return tid
        c = con.execute("INSERT INTO export_targets (name, type, config, secret, preset_id, groups, auto, "
                        "delete_on_remove, active, purpose, created) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (*vals, time.time()))
        return int(c.lastrowid)


def uses(con: sqlite3.Connection, group: str | None) -> list[str]:
    """SP-86: Verwendungszwecke der aktiven Datei-Ziele, die Personen dieser Gruppe bekommen (ohne Doppel, sortiert
    nach Zielname). Webhooks übertragen kein Bild und zählen nicht."""
    out: list[str] = []
    for t in list_all(con):
        if t["type"] != "webhook" and t["purpose"] and t["active"] and (not t["groups"] or group in t["groups"]):
            if t["purpose"].lower() not in (u.lower() for u in out):
                out.append(t["purpose"])
    return out


def delete(con: sqlite3.Connection, tid: int) -> None:
    with con:
        for table in ("export_queue", "export_files"):
            con.execute(f"DELETE FROM {table} WHERE target_id = ?", (tid,))
        con.execute("DELETE FROM export_targets WHERE id = ?", (tid,))


def connector(t: dict, secret_key: str | None):
    pw = appsettings._fernet(secret_key).decrypt(t["secret"].encode()).decode() if t["secret"] else ""
    c = t["config"]
    if t["type"] == "local":
        return connectors.LocalConnector(c["path"])
    if t["type"] == "webdav":
        return connectors.WebDavConnector(c["url"], c.get("username", ""), pw)
    if t["type"] == "sftp":
        return connectors.SftpConnector(c["host"], c.get("port") or 22, c.get("username", ""), pw, c.get("path", "."),
                                        c.get("hostkey", ""))
    if t["type"] == "smb":
        return connectors.SmbConnector(c["host"], c["share"], c.get("path", ""), c.get("username", ""), pw,
                                       c.get("port") or 445)
    return connectors.WebhookConnector(c["url"], pw)


def test(con: sqlite3.Connection, tid: int, secret_key: str | None) -> str:
    """Verbindung prüfen; bei SFTP wird der Server-Schlüssel dabei gemerkt (Trust on first use)."""
    t = get(con, tid)
    conn = connector(t, secret_key)
    msg = conn.test()
    if t["type"] == "sftp" and conn.hostkey != t["config"].get("hostkey"):
        with con:
            con.execute("UPDATE export_targets SET config = ? WHERE id = ?",
                        (json.dumps({**t["config"], "hostkey": conn.hostkey}), tid))
    return msg


# --- Aufträge ----------------------------------------------------------------------------------
def _applies(t: dict, group: str | None) -> bool:
    return t["active"] and (not t["groups"] or group in t["groups"])


def enqueue_sync(con: sqlite3.Connection, person_id: int, group: str | None, event: str | None = None,
                 payload: dict | None = None, manual: bool = False) -> int:
    """Auftrag je passendem Ziel. Datei-Ziele: 'sync' (nur auto oder manual); Webhooks: Ereignis (falls abonniert)."""
    now, n = time.time(), 0
    with con:
        for t in list_all(con):
            if not _applies(t, group):
                continue
            if t["type"] == "webhook":
                if event and event in t["config"].get("events", EVENTS):
                    con.execute("INSERT INTO export_queue (target_id, person_id, action, payload, next_try, created) "
                                "VALUES (?, ?, 'event', ?, ?, ?)",
                                (t["id"], person_id, json.dumps({"event": event, **(payload or {})}), now, now))
                    n += 1
            elif t["auto"] or manual:
                # gleichen offenen Auftrag nicht doppelt anlegen
                if not con.execute("SELECT 1 FROM export_queue WHERE target_id = ? AND person_id = ? AND action = 'sync' "
                                   "AND attempts < ?", (t["id"], person_id, MAX_ATTEMPTS)).fetchone():
                    con.execute("INSERT INTO export_queue (target_id, person_id, action, next_try, created) "
                                "VALUES (?, ?, 'sync', ?, ?)", (t["id"], person_id, now, now))
                    n += 1
    return n


def enqueue_all(con: sqlite3.Connection, tid: int) -> int:
    """Manuell: alle Personen (und verwaiste Dateien) mit diesem Ziel abgleichen."""
    t = get(con, tid)
    if t is None or t["type"] == "webhook":
        return 0
    ids = {p["id"] for p in persons.search(con) if _applies(t, p["group"])}
    ids |= {r[0] for r in con.execute("SELECT person_id FROM export_files WHERE target_id = ?", (tid,))}
    now = time.time()
    with con:
        con.execute("DELETE FROM export_queue WHERE target_id = ? AND action = 'sync'", (tid,))
        con.executemany("INSERT INTO export_queue (target_id, person_id, action, next_try, created) "
                        "VALUES (?, ?, 'sync', ?, ?)", [(tid, pid, now, now) for pid in ids])
    return len(ids)


def _latest_approved(con: sqlite3.Connection, person_id: int) -> dict | None:
    r = con.execute("SELECT id, created FROM portraits WHERE person_id = ? AND status = 'approved' "
                    "ORDER BY MAX(created, COALESCE(pinned, 0)) DESC LIMIT 1", (person_id,)).fetchone()  # v1.7
    return {"id": r[0], "created": r[1]} if r else None


AVATAR_PREFIX = "avatar:"   # SP-74: Pseudo-Portrait-ID -> render() zeichnet den Standard-Avatar der Person


def avatar_ref(p: dict | None) -> str | None:
    """SP-74: Avatar statt Foto – Verzicht mit gewähltem Avatar, aktiv. (Ohne freigegebenes Portrait prüft der Aufrufer.)"""
    if p and p.get("declined") and p.get("avatar") and not p.get("exit_date"):
        return AVATAR_PREFIX + p["avatar"]
    return None


def _do_sync(con, t: dict, conn, person_id: int, render: Callable) -> str:
    p = persons.get(con, person_id)
    port = _latest_approved(con, person_id) if p and not p.get("exit_date") else None
    if port is None and (ref := avatar_ref(p)):
        # SP-74: kein Foto, aber Avatar gewählt -> Avatar übertragen (Dateiname mit „_avatar“); sobald ein Foto
        # freigegeben ist, ersetzt es den Avatar (anderer Name -> alte Datei wird gelöscht)
        port = {"id": ref, "created": p["declined"], "avatar": True}
    if p and not _applies(t, p["group"]):
        port = None
    prev = con.execute("SELECT filename FROM export_files WHERE target_id = ? AND person_id = ?",
                       (t["id"], person_id)).fetchone()
    if port is None:
        if prev and t["delete_on_remove"]:
            conn.delete(prev[0])
            with con:
                con.execute("DELETE FROM export_files WHERE target_id = ? AND person_id = ?", (t["id"], person_id))
            return "gelöscht"
        return "nichts zu tun"
    preset = output_presets.get(con, t["preset_id"])
    if preset is None:
        raise connectors.ConnectorError("Ausgabeprofil des Ziels existiert nicht mehr")
    name = output_presets.filename(preset["filename"], {**port, "person": p["name"], "group": p["group"]}, p,
                                   preset["name"], preset["type"])
    if port.get("avatar"):
        stem, ext = name.rsplit(".", 1)
        name = f"{stem}_avatar.{ext}"
    conn.put(name, render(port["id"], preset))
    if prev and prev[0] != name:
        conn.delete(prev[0])  # z. B. nach Umbenennung
    with con:
        con.execute("INSERT INTO export_files (target_id, person_id, filename, portrait_id, synced) VALUES (?, ?, ?, ?, ?) "
                    "ON CONFLICT(target_id, person_id) DO UPDATE SET filename = excluded.filename, "
                    "portrait_id = excluded.portrait_id, synced = excluded.synced",
                    (t["id"], person_id, name, port["id"], time.time()))
    return "übertragen"


def process(con: sqlite3.Connection, secret_key: str | None, render: Callable, now: float | None = None,
            limit: int = 200) -> dict:
    """Fällige Aufträge abarbeiten. render(portrait_id, preset) -> Bytes. Überlappende Läufe -> {"busy": True}."""
    if not _lock.acquire(blocking=False):
        return {"busy": True}
    try:
        now = time.time() if now is None else now
        rows = con.execute("SELECT id, target_id, person_id, action, payload, attempts FROM export_queue "
                           "WHERE next_try <= ? AND attempts < ? ORDER BY id LIMIT ?", (now, MAX_ATTEMPTS, limit)).fetchall()
        stats = {"ok": 0, "fehler": 0}
        conns: dict[int, object] = {}
        for qid, tid, pid, action, payload, attempts in rows:
            t = get(con, tid)
            if t is None:
                with con:
                    con.execute("DELETE FROM export_queue WHERE id = ?", (qid,))
                continue
            try:
                conn = conns.get(tid) or connector(t, secret_key)
                conns[tid] = conn
                if action == "event":
                    data = json.loads(payload)
                    conn.send(data.pop("event"), data)
                else:
                    _do_sync(con, t, conn, pid, render)
                with con:
                    con.execute("DELETE FROM export_queue WHERE id = ?", (qid,))
                    con.execute("UPDATE export_targets SET last_ok = ?, last_error = NULL WHERE id = ?", (now, tid))
                stats["ok"] += 1
            except Exception as exc:  # noqa: BLE001 – ein Ziel/Auftrag darf die anderen nicht stoppen
                msg = str(exc)[:300]
                wait = BACKOFF_MIN[min(attempts, len(BACKOFF_MIN) - 1)] * 60
                with con:
                    con.execute("UPDATE export_queue SET attempts = attempts + 1, next_try = ?, last_error = ? WHERE id = ?",
                                (now + wait, msg, qid))
                    con.execute("UPDATE export_targets SET last_error = ? WHERE id = ?", (msg, tid))
                stats["fehler"] += 1
        return stats
    finally:
        _lock.release()


def queue_status(con: sqlite3.Connection) -> dict:
    rows = con.execute("SELECT q.target_id, t.name, COUNT(*), SUM(q.attempts >= ?), MAX(q.last_error) "
                       "FROM export_queue q LEFT JOIN export_targets t ON t.id = q.target_id GROUP BY q.target_id",
                       (MAX_ATTEMPTS,)).fetchall()
    files = dict(con.execute("SELECT target_id, COUNT(*) FROM export_files GROUP BY target_id").fetchall())
    return {"queue": [{"target_id": r[0], "name": r[1], "pending": r[2], "failed": r[3] or 0, "last_error": r[4]}
                      for r in rows], "files": files}


def retry_failed(con: sqlite3.Connection, tid: int) -> int:
    with con:
        return con.execute("UPDATE export_queue SET attempts = 0, next_try = ? WHERE target_id = ?",
                           (time.time(), tid)).rowcount
