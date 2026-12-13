"""SP-42c: Zwei-Faktor-Anmeldung mit TOTP (RFC 6238, kompatibel mit Google/Microsoft Authenticator, 1Password …).

- Geheimnis: 20 Zufallsbytes, Base32; in der DB nur verschlüsselt (Fernet, ``PS_SECRET_KEY`` – ADR-011).
- Code: 6 Ziffern, 30-s-Schritte, SHA-1 (Standard der Apps). Akzeptiert ±1 Schritt (Uhrabweichung).
- Replay-Schutz: ein einmal benutzter Zeitschritt wird nicht noch einmal akzeptiert (``last_step``).
- Wiederherstellungscodes: 8 × 10 Zeichen, nur als SHA-256 gespeichert, je einmal verwendbar.
- QR-Code für die Einrichtung als SVG (segno, rein Python).
Ein-/Ausgabe: reine Funktionen; Speicherung macht auth.py.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import secrets
import struct
import time
from urllib.parse import quote

STEP = 30
DIGITS = 6
ISSUER = "Portrait-Studio"


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    s = secret.upper().replace(" ", "")
    return base64.b32decode(s + "=" * (-len(s) % 8))


def code_at(secret: str, step: int) -> str:
    mac = hmac.new(_key(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    num = struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF
    return str(num % 10 ** DIGITS).zfill(DIGITS)


def now_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP)


def verify(secret: str, code: str, last_step: int | None = None, now: float | None = None) -> int | None:
    """Gibt den akzeptierten Zeitschritt zurück (für Replay-Schutz speichern) oder None."""
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != DIGITS:
        return None
    cur = now_step(now)
    for step in (cur, cur - 1, cur + 1):
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(code_at(secret, step), code):
            return step
    return None


def otpauth_uri(secret: str, account: str) -> str:
    label = quote(f"{ISSUER}:{account}", safe=":")  # Doppelpunkt wörtlich (Key-URI-Format, alle Apps)
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}&digits={DIGITS}&period={STEP}"


def qr_svg(uri: str) -> str:
    import segno
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=5, border=2, dark="#0f172a", light="#ffffff",
                                    xmldecl=False, svgns=True)
    return buf.getvalue().decode()


# --- Wiederherstellungscodes -------------------------------------------------------------------
def new_recovery_codes(n: int = 8) -> list[str]:
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"  # ohne verwechselbare Zeichen
    return ["".join(secrets.choice(alphabet) for _ in range(10)) for _ in range(n)]


def hash_recovery(code: str) -> str:
    return hashlib.sha256(code.strip().lower().replace("-", "").replace(" ", "").encode()).hexdigest()
