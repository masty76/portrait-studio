"""Passkeys (WebAuthn) als Anmeldemethode.

Zweck
- **Anmelden ohne Passwort**: „Mit Passkey anmelden“ – das Gerät (Fingerabdruck, Gesicht, PIN, Sicherheitsschlüssel)
  bestätigt; der Benutzername wird nicht eingegeben (auffindbare Zugangsdaten, „discoverable credentials“).
- **Zweiter Faktor**: Hat ein Konto Passkeys, verlangt die Anmeldung mit Passwort danach den Passkey (oder, falls
  eingerichtet, einen TOTP-Code). Ein Passkey mit Benutzerverifikation gilt als Zwei-Faktor-Anmeldung – damit ist
  auch die 2FA-Pflicht für Admins erfüllt.

Ein-/Ausgabe
- Tabelle ``passkeys`` in der Auth-DB: nur Credential-ID, öffentlicher Schlüssel (COSE), Zähler, Name, Zeiten.
  Kein Geheimnis auf dem Server – ein DB-Leck erlaubt keine Anmeldung.
- Challenges liegen nur im Speicher (ein Worker-Prozess), 5 Minuten gültig, **einmal** verwendbar.

Prüfung (Bibliothek ``webauthn``, BSD-3): Challenge, Origin, RP-ID, Signatur, Benutzerverifikation (UV) Pflicht.
RP-ID ist der Hostname der Seite; ist in den Einstellungen eine externe Adresse eingetragen und wird die Seite
darüber aufgerufen, gilt deren Origin. Passkeys funktionieren nur über HTTPS (oder localhost) – Browser-Regel.

Grenzen: keine Attestierung (Geräte-Herstellerprüfung) – für eine interne App nicht nötig, schützt Privatsphäre.
"""
from __future__ import annotations

import json
import secrets
import sqlite3
import time
from dataclasses import dataclass
from urllib.parse import urlsplit

from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS passkeys (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cred_id TEXT NOT NULL UNIQUE,
    public_key BLOB NOT NULL,
    sign_count INTEGER NOT NULL DEFAULT 0,
    name TEXT NOT NULL DEFAULT '',
    transports TEXT NOT NULL DEFAULT '[]',
    created REAL NOT NULL,
    last_used REAL
);
"""
CHALLENGE_TTL = 300
MAX_PER_USER = 10
RP_NAME = "Portrait Studio"


class PasskeyError(ValueError):
    """Prüfung fehlgeschlagen (Text ist für Menschen, ohne technische Details für Angreifer)."""


def ensure_schema(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    have = {r[1] for r in con.execute("PRAGMA table_info(users)")}
    if "passkey_handle" not in have:   # zufällige, nicht sprechende WebAuthn-User-ID je Konto
        con.execute("ALTER TABLE users ADD COLUMN passkey_handle TEXT NOT NULL DEFAULT ''")
    con.commit()


# --- RP (Relying Party) ---------------------------------------------------------------------------
@dataclass(frozen=True)
class RP:
    rp_id: str
    origin: str


def rp_for(base_url: str, external_url: str = "") -> RP:
    """RP-ID/Origin aus der aufgerufenen Adresse. Passt der Host zur eingetragenen externen Adresse, gilt deren
    Origin (hinter dem Reverse-Proxy sieht die App sonst http statt https). Ein gefälschter Host-Header hilft nicht:
    Der Browser signiert die echte RP-ID, die Prüfung schlägt dann fehl."""
    req = urlsplit(base_url)
    ext = urlsplit(external_url.strip()) if external_url.strip() else None
    if ext and ext.hostname and ext.hostname == req.hostname:
        return RP(ext.hostname, f"{ext.scheme}://{ext.netloc}")
    return RP(req.hostname or "localhost", f"{req.scheme}://{req.netloc}")


# --- Challenges (nur im Speicher, einmalig) --------------------------------------------------------
_CHALLENGES: dict[str, dict] = {}


def _put(kind: str, challenge: bytes, rp: RP, user_id: int | None) -> str:
    now = time.time()
    for k in [k for k, v in _CHALLENGES.items() if v["exp"] < now]:
        _CHALLENGES.pop(k, None)
    cid = secrets.token_urlsafe(18)
    _CHALLENGES[cid] = {"kind": kind, "challenge": challenge, "rp": rp, "user_id": user_id, "exp": now + CHALLENGE_TTL}
    return cid


def _take(cid: str, kind: str) -> dict:
    c = _CHALLENGES.pop(cid or "", None)
    if c is None or c["kind"] != kind or c["exp"] < time.time():
        raise PasskeyError("Anfrage abgelaufen – bitte noch einmal versuchen.")
    return c


# --- Datenbank -----------------------------------------------------------------------------------
def _handle(con: sqlite3.Connection, user_id: int) -> bytes:
    row = con.execute("SELECT passkey_handle FROM users WHERE id = ?", (user_id,)).fetchone()
    if row and row[0]:
        return base64url_to_bytes(row[0])
    h = secrets.token_bytes(16)
    with con:
        con.execute("UPDATE users SET passkey_handle = ? WHERE id = ?", (bytes_to_base64url(h), user_id))
    return h


def list_for(con: sqlite3.Connection, user_id: int) -> list[dict]:
    rows = con.execute("SELECT id, name, created, last_used FROM passkeys WHERE user_id = ? ORDER BY created",
                       (user_id,)).fetchall()
    return [{"id": r[0], "name": r[1], "created": r[2], "last_used": r[3]} for r in rows]


def count(con: sqlite3.Connection, user_id: int) -> int:
    return con.execute("SELECT COUNT(*) FROM passkeys WHERE user_id = ?", (user_id,)).fetchone()[0]


def rename(con: sqlite3.Connection, user_id: int, pk_id: int, name: str) -> None:
    with con:
        if not con.execute("UPDATE passkeys SET name = ? WHERE id = ? AND user_id = ?",
                           (clean_name(name), pk_id, user_id)).rowcount:
            raise KeyError(pk_id)


def delete(con: sqlite3.Connection, user_id: int, pk_id: int) -> None:
    with con:
        if not con.execute("DELETE FROM passkeys WHERE id = ? AND user_id = ?", (pk_id, user_id)).rowcount:
            raise KeyError(pk_id)


def delete_all(con: sqlite3.Connection, user_id: int) -> int:
    with con:
        return con.execute("DELETE FROM passkeys WHERE user_id = ?", (user_id,)).rowcount


def clean_name(name: str) -> str:
    """Anzeigename eines Passkeys: eine Zeile, ≤ 60 Zeichen (wird nur als Text ausgegeben)."""
    return " ".join((name or "").split())[:60] or "Passkey"


# --- Registrieren (im Profil) ---------------------------------------------------------------------
def registration_options(con: sqlite3.Connection, user_id: int, username: str, rp: RP) -> tuple[str, dict]:
    if count(con, user_id) >= MAX_PER_USER:
        raise PasskeyError(f"Höchstens {MAX_PER_USER} Passkeys pro Konto.")
    existing = [r[0] for r in con.execute("SELECT cred_id FROM passkeys WHERE user_id = ?", (user_id,))]
    opts = generate_registration_options(
        rp_id=rp.rp_id, rp_name=RP_NAME, user_name=username, user_id=_handle(con, user_id),
        user_display_name=username,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED),
        # schon registrierte Geräte nicht doppelt anlegen
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c)) for c in existing])
    return _put("register", opts.challenge, rp, user_id), json.loads(options_to_json(opts))


def register(con: sqlite3.Connection, user_id: int, challenge_id: str, credential: dict, name: str) -> int:
    c = _take(challenge_id, "register")
    if c["user_id"] != user_id:
        raise PasskeyError("Anfrage gehört zu einem anderen Konto.")
    try:
        v = verify_registration_response(credential=credential, expected_challenge=c["challenge"],
                                         expected_rp_id=c["rp"].rp_id, expected_origin=c["rp"].origin,
                                         require_user_verification=True)
    except Exception as e:  # Bibliothek wirft verschiedene Fehlerklassen – nach außen eine verständliche Meldung
        raise PasskeyError("Passkey konnte nicht geprüft werden.") from e
    transports = (credential.get("response") or {}).get("transports") or []
    with con:
        try:
            cur = con.execute(
                "INSERT INTO passkeys (user_id, cred_id, public_key, sign_count, name, transports, created) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (user_id, bytes_to_base64url(v.credential_id), v.credential_public_key, v.sign_count,
                 clean_name(name), json.dumps([str(t)[:20] for t in transports][:6]), time.time()))
        except sqlite3.IntegrityError as e:
            raise PasskeyError("Dieser Passkey ist schon registriert.") from e
    return cur.lastrowid


# --- Anmelden ------------------------------------------------------------------------------------
def authentication_options(con: sqlite3.Connection, rp: RP, user_id: int | None = None) -> tuple[str, dict]:
    """Ohne user_id: Anmeldung ohne Benutzernamen (Gerät zeigt passende Passkeys). Mit user_id (zweiter Faktor
    nach dem Passwort): nur die Passkeys dieses Kontos sind erlaubt."""
    allow = None
    if user_id is not None:
        allow = [PublicKeyCredentialDescriptor(id=base64url_to_bytes(r[0]))
                 for r in con.execute("SELECT cred_id FROM passkeys WHERE user_id = ?", (user_id,))]
        if not allow:
            raise PasskeyError("Für dieses Konto ist kein Passkey eingerichtet.")
    opts = generate_authentication_options(rp_id=rp.rp_id, allow_credentials=allow,
                                           user_verification=UserVerificationRequirement.REQUIRED)
    return _put("login", opts.challenge, rp, user_id), json.loads(options_to_json(opts))


def authenticate(con: sqlite3.Connection, challenge_id: str, credential: dict) -> int:
    """Prüft die Antwort des Geräts; Rückgabe user_id. Aktualisiert Zähler und „zuletzt verwendet“."""
    c = _take(challenge_id, "login")
    cred_id = str((credential or {}).get("id") or "")
    row = con.execute("SELECT id, user_id, public_key, sign_count FROM passkeys WHERE cred_id = ?",
                      (cred_id,)).fetchone()
    if row is None:
        raise PasskeyError("Unbekannter Passkey.")
    pk_id, uid, public_key, sign_count = row
    if c["user_id"] is not None and c["user_id"] != uid:
        raise PasskeyError("Passkey gehört zu einem anderen Konto.")
    try:
        v = verify_authentication_response(credential=credential, expected_challenge=c["challenge"],
                                           expected_rp_id=c["rp"].rp_id, expected_origin=c["rp"].origin,
                                           credential_public_key=public_key, credential_current_sign_count=sign_count,
                                           require_user_verification=True)
    except Exception as e:
        raise PasskeyError("Passkey konnte nicht geprüft werden.") from e
    with con:
        con.execute("UPDATE passkeys SET sign_count = ?, last_used = ? WHERE id = ?",
                    (v.new_sign_count, time.time(), pk_id))
    return uid
