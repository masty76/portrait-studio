"""SP-16: Login / Zugangsschutz (app-intern, ohne externe Dienste – ADR-007).

Bausteine:
- SQLite-Datei ``settings.auth_db`` mit Tabellen ``users`` und ``sessions`` (SP-23 erweitert das Schema).
- Passwörter: scrypt (Standardbibliothek, speicherhart), Format ``scrypt$n$r$p$salt$hash`` (Base64).
- Sessions serverseitig: Cookie enthält nur ein Zufallstoken; in der DB steht dessen SHA-256 (ein DB-Leck
  verrät keine gültigen Cookies). Ablauf ``session_hours``, Logout/Deaktivierung widerruft sofort.
- Rate-Limits im Speicher (ein Worker-Prozess, siehe systemd-Unit): fehlgeschlagene Logins pro IP und
  pro Benutzername, Uploads pro Benutzer und Stunde (schützt auch vor OpenAI-Kosten).
- FastAPI-Abhängigkeiten ``current_user`` / ``require_admin``.
- Passkeys (WebAuthn) in ``passkeys.py``; ``User.mfa`` = TOTP oder Passkey (erfüllt die 2FA-Pflicht).
- Profil (Anzeigename, E-Mail, Passwort ändern) und Admin-Funktionen per Benutzer-ID (SP-23); Schutz davor,
  dass der letzte aktive Admin entfernt/gesperrt/herabgestuft wird.
- Rollen (SP-42): admin (alles), editor (aufnehmen, einladen, freigeben, exportieren), viewer (nur ansehen,
  exportieren, drucken). Sichtbarkeit: ``users.units`` = Liste von Abteilungen/Wohnbereichen; leer = nur eigene
  Uploads (SP-56); Admins sehen immer alles.
Grenzen: Rate-Limits gehen bei Neustart verloren (bewusst einfach); keine Passwort-Reset-Mail (-> SP-24).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from fastapi import HTTPException, Request

COOKIE = "ps_session"
ROLES = ("admin", "editor", "viewer")  # SP-42; bisheriges "user" wird zu "editor" migriert
ROLE_LABEL = {"admin": "Admin", "editor": "Bearbeiter:in", "viewer": "Betrachter:in"}
MIN_PASSWORD_LEN = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    pw_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'editor',
    active INTEGER NOT NULL DEFAULT 1,
    created REAL NOT NULL,
    display_name TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    last_login REAL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created REAL NOT NULL,
    expires REAL NOT NULL,
    last_seen REAL
);
"""


@dataclass(frozen=True)
class User:
    id: int
    username: str
    role: str
    units: tuple[str, ...] = ()   # SP-42: sichtbare Bereiche; leer = nur eigene Uploads (SP-56), Admin = alles
    totp: bool = False            # SP-42c: Zwei-Faktor-Anmeldung eingerichtet
    passkey: bool = False         # Passkey(s) registriert – jede Anmeldung verlangt dann Passkey oder TOTP

    @property
    def mfa(self) -> bool:
        """Starke Anmeldung eingerichtet (TOTP oder Passkey) – erfüllt die 2FA-Pflicht für Admins."""
        return self.totp or self.passkey

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def can_edit(self) -> bool:
        """Darf aufnehmen, einladen, freigeben, löschen (nicht: Betrachter:in)."""
        return self.role in ("admin", "editor")

    def sees_all(self) -> bool:
        """SP-56 (Q13, 2026-12-13): „alles“ nur für Admins. Konten ohne Bereich sehen NICHTS außer den eigenen
        Uploads (deny by default, OWASP Authorization Cheat Sheet) – früher sahen sie alles."""
        return self.is_admin

    def public(self) -> dict:
        return {"id": self.id, "username": self.username, "role": self.role, "units": list(self.units),
                "totp_enabled": self.totp}


# --- Datenbank ------------------------------------------------------------------------
def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    new = not db_path.exists()
    con = sqlite3.connect(db_path, timeout=10)
    if new:
        db_path.chmod(0o600)  # enthält Hashes, Sessions, verschlüsselte Geheimnisse
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA)
    _migrate(con)
    from . import passkeys  # Passkeys: eigene Tabelle in derselben DB
    passkeys.ensure_schema(con)
    return con


def _migrate(con: sqlite3.Connection) -> None:
    """Spalten nachrüsten, die nach SP-16 dazukamen (bestehende DB ohne Datenverlust erweitern)."""
    have = {r[1] for r in con.execute("PRAGMA table_info(users)")}
    for col, ddl in (("display_name", "TEXT NOT NULL DEFAULT ''"), ("email", "TEXT NOT NULL DEFAULT ''"),
                     ("last_login", "REAL"), ("units", "TEXT NOT NULL DEFAULT '[]'"),
                     # SP-42c 2FA: Geheimnis verschlüsselt, Wiederherstellungscodes nur gehasht
                     ("totp_secret", "TEXT NOT NULL DEFAULT ''"), ("totp_enabled", "INTEGER NOT NULL DEFAULT 0"),
                     ("totp_last_step", "INTEGER"), ("recovery_codes", "TEXT NOT NULL DEFAULT '[]'")):
        if col not in have:
            con.execute(f"ALTER TABLE users ADD COLUMN {col} {ddl}")
    # SP-107: letzte Anfrage je Sitzung (Leerlaufgrenze); alte Sitzungen gelten ab ihrer Anmeldung
    if "last_seen" not in {r[1] for r in con.execute("PRAGMA table_info(sessions)")}:
        con.execute("ALTER TABLE sessions ADD COLUMN last_seen REAL")
    con.execute("UPDATE users SET role = 'editor' WHERE role = 'user'")  # SP-42: alte Rolle "user"
    con.commit()


# --- Passwörter -----------------------------------------------------------------------
_N, _R, _P = 2 ** 14, 8, 1  # ~16 MB RAM, ~50 ms pro Prüfung: bremst Raten, nicht den Nutzer


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    b = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b(salt).decode()}${b(h).decode()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p),
                             dklen=len(base64.b64decode(h)))
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, TypeError):
        return False


# Dummy-Hash: bei unbekanntem Benutzer trotzdem scrypt rechnen -> gleiche Antwortzeit (kein Benutzer-Raten)
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# --- Benutzerverwaltung (CLI, später Admin-GUI SP-23) ------------------------------------
def check_password(password: str, username: str = "") -> None:
    """Regeln für NEUE Passwörter: Mindestlänge + keine verbreiteten Passwörter/Benutzername (SP-95, NIST 800-63B).
    Bestehende Passwörter bleiben gültig. ValueError mit verständlichem Text."""
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"Passwort zu kurz (mindestens {MIN_PASSWORD_LEN} Zeichen)")
    if len(password) > 256:   # scrypt mit riesigen Eingaben = unnötige Last
        raise ValueError("Passwort zu lang (höchstens 256 Zeichen)")
    from .security import password_problem
    if problem := password_problem(password, username):
        raise ValueError(problem)


def add_user(con: sqlite3.Connection, username: str, password: str, role: str = "editor") -> int:
    if role not in ROLES:
        raise ValueError(f"Rolle muss eine von {ROLES} sein")
    check_password(password, username)
    if not username or not username.replace(".", "").replace("-", "").replace("_", "").isalnum():
        raise ValueError("Benutzername: nur Buchstaben, Ziffern, . - _")
    with con:
        cur = con.execute("INSERT INTO users (username, pw_hash, role, created) VALUES (?, ?, ?, ?)",
                          (username, hash_password(password), role, time.time()))
    return int(cur.lastrowid)


def set_password(con: sqlite3.Connection, username: str, password: str) -> None:
    check_password(password, username)
    with con:
        n = con.execute("UPDATE users SET pw_hash = ? WHERE username = ?", (hash_password(password), username)).rowcount
        # Passwortwechsel beendet alle bestehenden Sessions (z. B. nach Verdacht auf Missbrauch)
        con.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)", (username,))
    if not n:
        raise KeyError(username)


def set_active(con: sqlite3.Connection, username: str, active: bool) -> None:
    with con:
        n = con.execute("UPDATE users SET active = ? WHERE username = ?", (int(active), username)).rowcount
        if not active:
            con.execute("DELETE FROM sessions WHERE user_id = (SELECT id FROM users WHERE username = ?)", (username,))
    if not n:
        raise KeyError(username)


def reset_2fa(con: sqlite3.Connection, username: str) -> None:
    """SP-97: Notfall-Reset der 2FA (nur Kommandozeile): TOTP aus, Wiederherstellungscodes und Passkeys weg,
    Sessions beendet. Wird im Audit-Protokoll vermerkt, damit ein Reset nachvollziehbar bleibt."""
    row = con.execute("SELECT id FROM users WHERE username = ?", (username,)).fetchone()
    if row is None:
        raise KeyError(username)
    totp_disable(con, row[0])
    from . import passkeys
    passkeys.delete_all(con, row[0])
    with con:
        con.execute("DELETE FROM sessions WHERE user_id = ?", (row[0],))
    try:
        from . import audit
        audit.init(con)   # Tabelle anlegen, falls die Kommandozeile vor dem ersten Dienststart läuft
        audit.log(con, "user.2fa_reset_cli", None, "Kommandozeile", username)
    except Exception:  # noqa: BLE001 – Protokoll darf den Notfall-Reset nicht verhindern
        pass


def delete_user(con: sqlite3.Connection, username: str) -> None:
    with con:
        if not con.execute("DELETE FROM users WHERE username = ?", (username,)).rowcount:
            raise KeyError(username)


_USER_COLS = ("id", "username", "role", "active", "created", "display_name", "email", "last_login", "units",
              "totp_enabled")


def _user_row(r) -> dict:
    d = dict(zip(_USER_COLS, r, strict=True))
    d["units"] = json.loads(d["units"] or "[]")
    d["totp_enabled"] = bool(d["totp_enabled"])
    return d


def _with_passkeys(con: sqlite3.Connection, d: dict) -> dict:
    d["passkeys"] = con.execute("SELECT COUNT(*) FROM passkeys WHERE user_id = ?", (d["id"],)).fetchone()[0]
    return d


def list_users(con: sqlite3.Connection) -> list[dict]:
    rows = con.execute(f"SELECT {', '.join(_USER_COLS)} FROM users ORDER BY username").fetchall()
    return [_with_passkeys(con, _user_row(r)) for r in rows]


def get_user(con: sqlite3.Connection, user_id: int) -> dict | None:
    r = con.execute(f"SELECT {', '.join(_USER_COLS)} FROM users WHERE id = ?", (user_id,)).fetchone()
    return _with_passkeys(con, _user_row(r)) if r else None


# --- Profil + Admin per ID (SP-23) ----------------------------------------------------------
def check_email(email: str) -> str:
    email = email.strip()
    if email and ("@" not in email or " " in email or len(email) > 200):
        raise ValueError("Ungültige E-Mail-Adresse")
    return email


def update_profile(con: sqlite3.Connection, user_id: int, display_name: str | None = None,
                   email: str | None = None) -> None:
    with con:
        if display_name is not None:
            con.execute("UPDATE users SET display_name = ? WHERE id = ?", (" ".join(display_name.split())[:100], user_id))
        if email is not None:
            con.execute("UPDATE users SET email = ? WHERE id = ?", (check_email(email), user_id))


def change_password(con: sqlite3.Connection, user_id: int, old: str, new: str, keep_token: str | None) -> bool:
    """Eigenes Passwort ändern (altes nötig). Beendet alle ANDEREN Sessions. False = altes Passwort falsch."""
    row = con.execute("SELECT pw_hash, username FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None or not verify_password(old, row[0]):
        return False
    check_password(new, row[1])
    with con:
        con.execute("UPDATE users SET pw_hash = ? WHERE id = ?", (hash_password(new), user_id))
        con.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                    (user_id, _token_hash(keep_token or "")))
    return True


def reset_password(con: sqlite3.Connection, user_id: int, new: str) -> None:
    """Admin setzt Passwort neu (ohne altes); beendet alle Sessions der Person."""
    row = get_user(con, user_id)
    if row is None:
        raise KeyError(user_id)
    set_password(con, row["username"], new)


def logout_all(con: sqlite3.Connection, user_id: int) -> None:
    with con:
        con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))


def _active_admins(con: sqlite3.Connection) -> int:
    return con.execute("SELECT COUNT(*) FROM users WHERE role = 'admin' AND active = 1").fetchone()[0]


def admin_update(con: sqlite3.Connection, user_id: int, role: str | None = None, active: bool | None = None,
                 units: list[str] | None = None) -> None:
    """Rolle/Aktiv-Status/Bereiche ändern. Wirft ValueError, wenn danach kein aktiver Admin mehr übrig wäre."""
    u = get_user(con, user_id)
    if u is None:
        raise KeyError(user_id)
    if role is not None and role not in ROLES:
        raise ValueError(f"Rolle muss eine von {ROLES} sein")
    loses_admin = u["role"] == "admin" and u["active"] and (
        (role is not None and role != "admin") or active is False)
    if loses_admin and _active_admins(con) <= 1:
        raise ValueError("Der letzte aktive Admin kann nicht herabgestuft oder gesperrt werden.")
    with con:
        if role is not None:
            con.execute("UPDATE users SET role = ? WHERE id = ?", (role, user_id))
        if active is not None:
            con.execute("UPDATE users SET active = ? WHERE id = ?", (int(active), user_id))
            if not active:
                con.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        if units is not None:
            clean = sorted({" ".join(str(u).split())[:100] for u in units if str(u).strip()})
            con.execute("UPDATE users SET units = ? WHERE id = ?", (json.dumps(clean, ensure_ascii=False), user_id))


def delete_user_id(con: sqlite3.Connection, user_id: int) -> None:
    u = get_user(con, user_id)
    if u is None:
        raise KeyError(user_id)
    if u["role"] == "admin" and u["active"] and _active_admins(con) <= 1:
        raise ValueError("Der letzte aktive Admin kann nicht gelöscht werden.")
    with con:
        con.execute("DELETE FROM users WHERE id = ?", (user_id,))


# --- Login / Sessions -------------------------------------------------------------------
def authenticate(con: sqlite3.Connection, username: str, password: str) -> User | None:
    row = con.execute("SELECT id, username, pw_hash, role, active FROM users WHERE username = ?",
                      (username,)).fetchone()
    if row is None:
        verify_password(password, _DUMMY_HASH)
        return None
    uid, name, pw_hash, role, active = row
    if not verify_password(password, pw_hash) or not active:
        return None
    with con:
        con.execute("UPDATE users SET last_login = ? WHERE id = ?", (time.time(), uid))
    return User(uid, name, role)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# SP-107 (OWASP Session Management: Leerlauf- UND Höchstdauer): Sitzung endet nach IDLE_SECONDS ohne Anfrage.
# Gesetzt von api.py aus settings.session_idle_hours; 0 = keine Leerlaufgrenze. last_seen wird höchstens alle
# TOUCH_EVERY Sekunden geschrieben (sonst eine Schreibtransaktion je Anfrage – SQLite, viele Bild-Abrufe).
IDLE_SECONDS: float = 0.0
TOUCH_EVERY = 60.0


def create_session(con: sqlite3.Connection, user: User, hours: float) -> str:
    token = secrets.token_urlsafe(32)
    now = time.time()
    with con:
        con.execute("DELETE FROM sessions WHERE expires < ?", (now,))  # Aufräumen nebenbei
        con.execute("INSERT INTO sessions (token_hash, user_id, created, expires, last_seen) VALUES (?, ?, ?, ?, ?)",
                    (_token_hash(token), user.id, now, now + hours * 3600, now))
    return token


def session_user(con: sqlite3.Connection, token: str | None) -> User | None:
    if not token:
        return None
    now = time.time()
    th = _token_hash(token)
    row = con.execute(
        "SELECT u.id, u.username, u.role, u.units, u.totp_enabled, "
        "EXISTS(SELECT 1 FROM passkeys p WHERE p.user_id = u.id), COALESCE(s.last_seen, s.created) "
        "FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.expires > ? AND u.active = 1", (th, now)).fetchone()
    if row is None:
        return None
    if IDLE_SECONDS > 0 and now - row[6] > IDLE_SECONDS:
        delete_session(con, token)  # abgelaufen durch Leerlauf: Sitzung sofort entfernen
        return None
    if now - row[6] > TOUCH_EVERY:
        with con:
            con.execute("UPDATE sessions SET last_seen = ? WHERE token_hash = ?", (now, th))
    return User(row[0], row[1], row[2], tuple(json.loads(row[3] or "[]")), bool(row[4]), bool(row[5]))


def count_sessions(con: sqlite3.Connection, user_id: int) -> int:
    """SP-107: aktive Sitzungen (Geräte/Browser) eines Kontos – für die Anzeige im Profil."""
    now = time.time()
    q = "SELECT COUNT(*) FROM sessions WHERE user_id = ? AND expires > ?"
    args: list = [user_id, now]
    if IDLE_SECONDS > 0:
        q += " AND COALESCE(last_seen, created) > ?"
        args.append(now - IDLE_SECONDS)
    return con.execute(q, args).fetchone()[0]


def delete_session(con: sqlite3.Connection, token: str | None) -> None:
    if token:
        with con:
            con.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))


# --- Rate-Limit ---------------------------------------------------------------------------
class RateLimiter:
    """Gleitendes Fenster: höchstens ``limit`` Ereignisse je Schlüssel in ``window_s`` Sekunden."""

    def __init__(self, limit: int, window_s: float):
        self.limit, self.window = limit, window_s
        self._events: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        q = self._events[key]
        while q and q[0] <= now - self.window:
            q.popleft()
        return q

    def blocked(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, time.time())) >= self.limit

    def hit(self, key: str) -> None:
        with self._lock:
            now = time.time()
            self._prune(key, now).append(now)

    def reset(self, key: str) -> None:
        with self._lock:
            self._events.pop(key, None)


# --- FastAPI-Abhängigkeiten ----------------------------------------------------------------
def current_user(request: Request) -> User:
    """Angemeldeter Benutzer oder HTTP 401. Die DB-Verbindung stellt die App bereit (app.state.auth_db)."""
    user = session_user(request.app.state.auth_con(), request.cookies.get(COOKIE))
    if user is None:
        raise HTTPException(401, "Bitte anmelden.")
    return user


def require_editor(request: Request) -> User:
    """SP-42: Aufnehmen, Einladen, Freigeben, Löschen – nicht für Betrachter:innen."""
    user = current_user(request)
    if not user.can_edit:
        raise HTTPException(403, "Nur ansehen erlaubt (Rolle Betrachter:in).")
    return user


def require_admin(request: Request) -> User:
    user = current_user(request)
    if not user.is_admin:
        raise HTTPException(403, "Nur für Administration.")
    # SP-42c: optional 2FA-Pflicht für Admins – Admin-Funktionen erst nach Einrichtung (im Profil möglich)
    from . import appsettings
    if not user.mfa and appsettings.get(request.app.state.auth_con(), "require_2fa_admin") == "1":
        raise HTTPException(403, "Bitte zuerst die Zwei-Faktor-Anmeldung im Profil einrichten.")
    return user


# --- Zwei-Faktor-Anmeldung (SP-42c) ---------------------------------------------------------------
def _fernet(secret_key: str | None):
    from . import appsettings
    return appsettings._fernet(secret_key)


def totp_begin(con: sqlite3.Connection, user_id: int, secret_key: str | None) -> str:
    """Neues Geheimnis anlegen (noch nicht aktiv, bis ein Code bestätigt wurde)."""
    from . import totp
    secret = totp.new_secret()
    with con:
        con.execute("UPDATE users SET totp_secret = ?, totp_enabled = 0, totp_last_step = NULL WHERE id = ?",
                    (_fernet(secret_key).encrypt(secret.encode()).decode(), user_id))
    return secret


def _secret(con: sqlite3.Connection, user_id: int, secret_key: str | None) -> str:
    row = con.execute("SELECT totp_secret FROM users WHERE id = ?", (user_id,)).fetchone()
    return _fernet(secret_key).decrypt(row[0].encode()).decode() if row and row[0] else ""


def totp_enable(con: sqlite3.Connection, user_id: int, code: str, secret_key: str | None) -> list[str] | None:
    """Einrichtung abschließen. Gibt 8 Wiederherstellungscodes (Klartext, nur jetzt) oder None (Code falsch)."""
    from . import totp
    secret = _secret(con, user_id, secret_key)
    step = totp.verify(secret, code) if secret else None
    if step is None:
        return None
    codes = totp.new_recovery_codes()
    with con:
        con.execute("UPDATE users SET totp_enabled = 1, totp_last_step = ?, recovery_codes = ? WHERE id = ?",
                    (step, json.dumps([totp.hash_recovery(c) for c in codes]), user_id))
    return codes


def totp_disable(con: sqlite3.Connection, user_id: int) -> None:
    with con:
        con.execute("UPDATE users SET totp_secret = '', totp_enabled = 0, totp_last_step = NULL, recovery_codes = '[]' "
                    "WHERE id = ?", (user_id,))


def totp_check(con: sqlite3.Connection, user_id: int, code: str, secret_key: str | None) -> str | None:
    """Zweiter Faktor beim Login: TOTP-Code (Replay-geschützt) oder Wiederherstellungscode (danach verbraucht).
    Rückgabe "totp" | "recovery" | None."""
    from . import totp
    row = con.execute("SELECT totp_last_step, recovery_codes FROM users WHERE id = ? AND totp_enabled = 1",
                      (user_id,)).fetchone()
    if row is None:
        return None
    step = totp.verify(_secret(con, user_id, secret_key), code, row[0])
    if step is not None:
        with con:
            con.execute("UPDATE users SET totp_last_step = ? WHERE id = ?", (step, user_id))
        return "totp"
    hashes = json.loads(row[1] or "[]")
    h = totp.hash_recovery(code)
    if h in hashes:
        hashes.remove(h)
        with con:
            con.execute("UPDATE users SET recovery_codes = ? WHERE id = ?", (json.dumps(hashes), user_id))
        return "recovery"
    return None


def recovery_left(con: sqlite3.Connection, user_id: int) -> int:
    row = con.execute("SELECT recovery_codes FROM users WHERE id = ?", (user_id,)).fetchone()
    return len(json.loads(row[0] or "[]")) if row else 0
