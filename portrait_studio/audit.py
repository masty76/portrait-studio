"""SP-42b: Audit-Log – wer hat wann was getan (Tabelle ``audit_log`` in data/portrait.db).

Protokolliert werden sicherheits- und datenschutzrelevante Aktionen: Anmeldungen (auch fehlgeschlagene), Uploads,
Freigabe/Ablehnung, Export/Druck (mit Anzahl), Löschen/Austritt, Versand von Links, Einstellungen (nur Schlüssel,
NIE Werte – Geheimnisse!), Benutzerverwaltung, automatische Löschungen. ``detail`` ist ein kleines JSON-Objekt.
Aufbewahrung: ``RETENTION_DAYS`` (Scheduler-Aufgabe ``prune``). Lesen nur für Admins.
"""
from __future__ import annotations

import json
import sqlite3
import time

RETENTION_DAYS = 365
SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    user_id INTEGER,
    username TEXT NOT NULL DEFAULT '',     -- Name zum Zeitpunkt der Aktion (Konto kann später gelöscht sein)
    action TEXT NOT NULL,
    target TEXT NOT NULL DEFAULT '',
    detail TEXT NOT NULL DEFAULT '{}',
    ip TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS audit_ts ON audit_log(ts);
"""
_COLS = ("id", "ts", "user_id", "username", "action", "target", "detail", "ip")

# Lesbare Bezeichnungen für die Oberfläche
LABELS = {
    "login.ok": "Anmeldung", "login.failed": "Anmeldung fehlgeschlagen", "logout": "Abmeldung",
    "login.2fa_failed": "2FA-Code falsch",
    "portrait.upload": "Foto aufgenommen (Studio)", "invite.submitted": "Foto über Einladung abgegeben",
    "portrait.approve": "Foto freigegeben", "portrait.reject": "Foto abgelehnt", "portrait.update": "Foto bearbeitet",
    "portrait.edit": "Ausschnitt/Kommentar",
    "portrait.delete": "Foto gelöscht", "portraits.exit": "Fotos einer Person gelöscht (Austritt)",
    "portraits.delete_person": "Alle Fotos einer Person gelöscht (Galerie)",
    "export": "Export", "print": "Druckbogen",
    "invite.create": "Einladungslink erstellt", "invite.revoke": "Einladungslink zurückgezogen",
    "invite.send": "Links versendet",
    "person.create": "Person angelegt", "person.update": "Person geändert", "person.delete": "Person gelöscht",
    "person.exit": "Austritt vermerkt",
    "person.declined": "Verzicht auf Foto", "invite.declined": "Foto abgelehnt (Link)",
    "person.exit_undo": "Austritt rückgängig", "persons.import": "Import", "photos.import": "Fotos importiert",
    "versions.regenerate": "KI-Versionen neu erzeugt", "portrait.ai_remove": "KI-Version entfernt",
    "portrait.set_current": "Bild als aktuell gesetzt",
    "settings.update": "Einstellungen geändert", "settings.clothing_ref_add": "Kleidungs-Vorgabebild hochgeladen",
    "settings.clothing_ref_delete": "Kleidungs-Vorgabebild gelöscht",
    "settings.clothing_styles": "Kleidungsstile geändert", "settings.clothing_units": "Kleidung je Bereich geändert",
    "background.upload": "Hintergrund hochgeladen",
    "background.delete": "Hintergrund gelöscht", "background.default": "Standard-Hintergrund gesetzt",
    "preset.save": "Ausgabeprofil gespeichert", "preset.delete": "Ausgabeprofil gelöscht",
    "layout.save": "Drucklayout gespeichert", "layout.delete": "Drucklayout gelöscht",
    "user.create": "Konto angelegt", "user.update": "Konto geändert", "user.delete": "Konto gelöscht",
    "user.password_reset": "Passwort zurückgesetzt", "me.password": "Eigenes Passwort geändert",
    "me.logout_all": "Überall abgemeldet", "me.2fa_on": "2FA eingerichtet", "me.2fa_off": "2FA ausgeschaltet",
    "me.passkey_add": "Passkey hinzugefügt", "me.passkey_delete": "Passkey entfernt",
    "login.passkey_failed": "Anmeldung mit Passkey fehlgeschlagen",
    "user.2fa_reset": "2FA eines Kontos zurückgesetzt", "user.2fa_reset_cli": "2FA per Kommandozeile zurückgesetzt",
    "target.save": "Anbindung gespeichert", "target.delete": "Anbindung gelöscht",
    "target.sync_all": "Anbindung: alle übertragen",
    "apitoken.create": "API-Token erstellt", "apitoken.delete": "API-Token gelöscht",
    "publiclink.create": "Öffentliche Bild-URL erstellt", "publiclink.delete": "Öffentliche Bild-URL gelöscht",
    "system.exit_delete": "Automatische Löschung nach Austritt", "system.audit_prune": "Protokoll bereinigt",
    "consents.export": "Einwilligungsnachweise exportiert", "person.dsar": "Datenauskunft erstellt",
    "selfservice.request": "Self-Service: Foto angefordert", "selfservice.dismiss": "Self-Service-Anfrage verworfen",
    "kiosk.setup": "Kiosk eingerichtet", "kiosk.invite": "Kiosk: Aufnahme gestartet", "kiosk.revoke": "Kiosk beendet",
}


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)


def log(con: sqlite3.Connection, action: str, user_id: int | None = None, username: str = "", target: str = "",
        ip: str = "", **detail) -> None:
    with con:
        con.execute("INSERT INTO audit_log (ts, user_id, username, action, target, detail, ip) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (time.time(), user_id, username, action, str(target)[:200],
                     json.dumps(detail, ensure_ascii=False, default=str)[:2000], ip))


def search(con: sqlite3.Connection, action: str | None = None, username: str | None = None, q: str | None = None,
           since: float | None = None, limit: int = 500) -> list[dict]:
    where, args = [], []
    if action:
        where.append("action LIKE ?"); args.append(action.rstrip("*") + "%")
    if username:
        where.append("username = ?"); args.append(username)
    if q:
        where.append("(target LIKE ? OR detail LIKE ?)"); args += [f"%{q}%", f"%{q}%"]
    if since:
        where.append("ts >= ?"); args.append(since)
    rows = con.execute(f"SELECT {', '.join(_COLS)} FROM audit_log {'WHERE ' + ' AND '.join(where) if where else ''} "
                       "ORDER BY ts DESC, id DESC LIMIT ?", (*args, limit)).fetchall()
    out = []
    for r in rows:
        d = dict(zip(_COLS, r, strict=True))
        d["detail"] = json.loads(d["detail"] or "{}")
        d["label"] = LABELS.get(d["action"], d["action"])
        out.append(d)
    return out


def prune(con: sqlite3.Connection, now: float) -> int:
    with con:
        return con.execute("DELETE FROM audit_log WHERE ts < ?", (now - RETENTION_DAYS * 86400,)).rowcount
