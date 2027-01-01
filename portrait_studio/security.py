"""SP-95: Schutzschicht für den Betrieb im Internet (zusätzlich zu Firewall/Reverse-Proxy).

Bausteine (alle ohne zusätzliche Pakete):
- ``csp_header(static_dir)``: Content-Security-Policy. Skripte nur vom eigenen Server; die eine Inline-<script>-Stelle
  je Seite wird per SHA-256-Hash erlaubt (kein 'unsafe-inline' für Skripte -> eingeschleustes HTML kann kein JS
  ausführen). Stile bleiben 'unsafe-inline' (style-Attribute in den Seiten; geringes Risiko).
- ``security_headers(scheme)``: übrige Kopfzeilen (nosniff, Clickjacking-Schutz, Referrer, Permissions, HSTS bei https).
- ``BodyLimit``: ASGI-Middleware, bricht zu große Anfrage-Bodies ab (auch ohne Content-Length/chunked), bevor
  sie im Speicher landen (8-GB-Grenze; ein 1-GB-JSON an /api/login hätte den Dienst sonst beendet).
- ``Monitor``: erkennt Angriffsmuster je Client-IP (Scanner-Pfade wie /.env, /wp-admin, ../, falsche Logins,
  fremde Herkunft, Rate-Limits) mit Punkten in einem gleitenden Fenster. Ab ``alert_at`` -> Alarm (Log-Zeile
  ``SECURITY …`` für fail2ban/journald, Audit-Eintrag, Mail an Admins – gedrosselt); ab ``ban_at`` -> IP für
  ``ban_minutes`` gesperrt (HTTP 403). Nie gesperrt werden Loopback und bekannte Proxys (sonst sperrte ein
  falsch eingetragener Proxy alle Nutzer aus) – das meldet der Sicherheits-Check stattdessen.

Grenzen: Speicher nur im Prozess (Neustart leert Sperren); verteilte Angriffe von vielen IPs erkennt erst die
Firewall/NPM. Personendaten: gespeichert werden nur IP, Ereignisart und Pfad (gekürzt), keine Inhalte/Passwörter.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

log = logging.getLogger("portrait_studio.security")

# --- Kopfzeilen ------------------------------------------------------------------------------------------------
_SCRIPT_RE = re.compile(r"<script>(.*?)</script>", re.S)


def inline_script_hashes(static_dir: Path) -> list[str]:
    """SHA-256 (Base64) aller Inline-<script>-Blöcke ohne Attribute in den statischen HTML-Seiten."""
    out: set[str] = set()
    for p in sorted(Path(static_dir).glob("*.html")):
        for body in _SCRIPT_RE.findall(p.read_text(encoding="utf-8")):
            out.add("'sha256-" + base64.b64encode(hashlib.sha256(body.encode()).digest()).decode() + "'")
    return sorted(out)


def csp_header(static_dir: Path) -> str:
    return "; ".join([
        "default-src 'self'",
        "script-src 'self' " + " ".join(inline_script_hashes(static_dir)),
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data: blob:",        # Vorschau aus dem Kamerabild/Canvas
        "media-src 'self' blob:",            # Live-Kamera
        "connect-src 'self'",
        "font-src 'self'",
        "object-src 'none'",
        "base-uri 'none'",
        "form-action 'self'",
        "frame-ancestors 'none'",            # Clickjacking (moderne Browser)
        # SP-109 Trusted Types: Der Browser lehnt Text in innerHTML, script.src, eval & Co. ab (DOM-XSS). Die Seiten
        # brauchen keine dieser Stellen, darum auch keine Ausnahme ('none' = keine Policy erlaubt).
        "require-trusted-types-for 'script'",
        "trusted-types 'none'",
    ])


def security_headers(scheme: str) -> dict[str, str]:
    h = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",                       # Clickjacking (ältere Browser)
        "Referrer-Policy": "same-origin",
        "Permissions-Policy": "camera=(self), microphone=(), geolocation=(), payment=(), usb=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if scheme == "https":  # HSTS nur über HTTPS (im LAN per http würde es sonst ignoriert/irreführen)
        h["Strict-Transport-Security"] = "max-age=31536000"
    return h


# --- Größe der Anfragen ----------------------------------------------------------------------------------------
class BodyTooLarge(Exception):
    pass


class BodyLimit:
    """Begrenzt den Anfrage-Body: ``limit_for(path, content_type) -> Bytes``. Antwort 413, ohne die App zu rufen,
    wenn Content-Length zu groß ist; sonst werden die Bytes beim Lesen gezählt (chunked)."""

    def __init__(self, app, limit_for: Callable[[str, str], int]):
        self.app, self.limit_for = app, limit_for

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
        limit = self.limit_for(scope["path"], headers.get("content-type", ""))
        try:
            declared = int(headers.get("content-length", "0") or 0)
        except ValueError:
            declared = 0
        if declared > limit:
            return await _reply_413(send, limit)
        seen = 0
        started = False

        async def counting_receive():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body", b""))
                if seen > limit:
                    raise BodyTooLarge
            return msg

        async def tracking_send(msg):
            nonlocal started
            if msg["type"] == "http.response.start":
                started = True
            await send(msg)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                await _reply_413(send, limit)


async def _reply_413(send, limit: int) -> None:
    body = json.dumps({"detail": f"Anfrage zu groß (höchstens {max(1, limit // (1024 * 1024))} MB)."}).encode()
    await send({"type": "http.response.start", "status": 413,
                "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
    await send({"type": "http.response.body", "body": body})


# --- Angriffserkennung -----------------------------------------------------------------------------------------
# Pfade, die nur Scanner aufrufen (es gibt in dieser App weder PHP noch WordPress noch .git im Web).
PROBE_RE = re.compile(
    r"(\.\./|\.\.%2f|%2e%2e|/\.env|/\.git|/\.svn|/\.ht|/\.aws|/\.ssh|wp-(admin|login|content|includes)|xmlrpc|"
    r"phpmyadmin|\.php\b|\.aspx?\b|\.jsp\b|/cgi-bin|/etc/passwd|/actuator|/vendor/|/boaform|/HNAP1|/owa/|"
    r"/server-status|/config\.json|/console\b|/solr/|/\.DS_Store|/debug/|/autodiscover)",
    re.I)

# Punkte je Ereignis. Bewusst NICHT gezählt: 401 bei GET (abgelaufene Sitzung in offenem Tab fragt regelmäßig
# /api/me ab – im Büro hinter einer NAT-IP würde das sonst alle aussperren).
WEIGHTS = {
    "probe": 10,          # Scanner-Pfad
    "login_failed": 3,    # falsches Passwort / falscher 2FA-Code
    "token_invalid": 2,   # ungültiger Einladungs-/API-Token
    "origin": 5,          # schreibende Anfrage von fremder Website (CSRF-Versuch)
    "rate_limited": 3,    # 429
    "too_large": 3,       # 413
}


def is_probe(path: str, query: str = "") -> bool:
    return bool(PROBE_RE.search(path) or (query and PROBE_RE.search(query)))


class Monitor:
    def __init__(self, alert_at: int = 30, ban_at: int = 60, window_s: float = 600, ban_minutes: float = 30,
                 never_ban: Callable[[], set[str]] = set, on_alert: Callable[[str, dict], None] | None = None):
        self.alert_at, self.ban_at, self.window_s, self.ban_s = alert_at, ban_at, window_s, ban_minutes * 60
        self.never_ban, self.on_alert = never_ban, on_alert
        self._events: dict[str, deque[tuple[float, str, int]]] = {}
        self._banned: dict[str, float] = {}
        self._alerted: dict[str, float] = {}
        self.recent: deque[dict] = deque(maxlen=200)   # letzte Ereignisse (Sicherheits-Check, ohne Inhalte)
        self._lock = threading.Lock()

    def protected(self, ip: str) -> bool:
        try:
            if ipaddress.ip_address(ip).is_loopback:
                return True
        except ValueError:
            return True   # keine echte IP (z. B. "testclient") -> nie sperren
        return ip in self.never_ban()

    def banned(self, ip: str, now: float | None = None) -> bool:
        now = time.time() if now is None else now
        until = self._banned.get(ip)
        if until is None:
            return False
        if until < now:
            self._banned.pop(ip, None)
            return False
        return True

    def banned_list(self) -> list[dict]:
        now = time.time()
        return [{"ip": ip, "until": u} for ip, u in sorted(self._banned.items()) if u > now]

    def unban(self, ip: str) -> bool:
        with self._lock:
            self._events.pop(ip, None)
            return self._banned.pop(ip, None) is not None

    def score(self, ip: str, now: float | None = None) -> int:
        now = time.time() if now is None else now
        q = self._events.get(ip)
        if not q:
            return 0
        while q and q[0][0] < now - self.window_s:
            q.popleft()
        return sum(w for _, _, w in q)

    def record(self, ip: str, event: str, path: str = "", now: float | None = None) -> str | None:
        """Ereignis zählen. Rückgabe: "ban" | "alert" | None (was dadurch ausgelöst wurde)."""
        now = time.time() if now is None else now
        w = WEIGHTS.get(event, 1)
        with self._lock:
            q = self._events.setdefault(ip, deque())
            q.append((now, event, w))
            if len(self._events) > 5000:   # Speicher begrenzen (viele IPs): älteste Einträge verwerfen
                for k in list(self._events)[:1000]:
                    self._events.pop(k, None)
            self.recent.append({"ts": now, "ip": ip, "event": event, "path": path[:80]})
            s = self.score(ip, now)
            action = None
            if s >= self.ban_at and not self.protected(ip) and not self.banned(ip, now):
                self._banned[ip] = now + self.ban_s
                action = "ban"
            elif s >= self.alert_at and (ip not in self._alerted or now - self._alerted[ip] > 3600):
                action = "alert"
            if action:
                self._alerted[ip] = now
        if action:
            info = {"ip": ip, "event": event, "score": s, "path": path[:80], "action": action,
                    "protected": self.protected(ip)}
            # Eine Zeile, fester Aufbau -> fail2ban-Filter: failregex = ^.*SECURITY action=ban ip=<HOST>
            log.warning("SECURITY action=%s ip=%s score=%d event=%s path=%s", action, ip, s, event, path[:80])
            if self.on_alert:
                try:
                    self.on_alert(action, info)
                except Exception:  # noqa: BLE001 – Alarmweg darf die Anfrage nie scheitern lassen
                    log.exception("Sicherheitsalarm konnte nicht zugestellt werden")
        return action


# --- Passwörter ------------------------------------------------------------------------------------------------
# NIST SP 800-63B 3.1.1.2: neue Passwörter gegen eine Liste häufiger/kompromittierter Passwörter prüfen.
# Kleine eingebaute Liste (Top-Passwörter aus öffentlichen Leak-Auswertungen + Deutsch/Firma-typisch), ≥ 10 Zeichen,
# da kürzere ohnehin abgelehnt werden. Vergleich ohne Groß-/Kleinschreibung und ohne angehängte Ziffern/Zeichen.
COMMON_PASSWORDS = frozenset("""
1234567890 12345678910 0123456789 1q2w3e4r5t 1q2w3e4r5t6y qwertyuiop qwertzuiop asdfghjkl asdfghjklö yxcvbnm
passwort password passwort1 password1 passw0rd passwort123 password123 kennwort kennwort1 geheim geheimnis
iloveyou princess sunshine football baseball superman batman welcome willkommen letmein trustno1 dragon
monkey shadow master michael jennifer qwerty123 qwertz123 abc123456 admin1234 administrator adminadmin
changeme portrait portraitstudio portrait-studio fotostudio sommer winter fruehling herbst frühling
schatzi hallo123 hallohallo lieblings dasistgeheim startstart test12345 testtest testtesttest
""".split())


def password_problem(password: str, username: str = "") -> str | None:
    """None = in Ordnung, sonst ein verständlicher Grund (Deutsch)."""
    pw = password.strip().lower()
    core = re.sub(r"[\d\W_]+$", "", pw)   # "Passwort2026!" -> "passwort"
    if pw in COMMON_PASSWORDS or core in COMMON_PASSWORDS or len(set(pw)) <= 3:
        return "Dieses Passwort ist zu verbreitet oder zu einfach – bitte ein anderes wählen."
    u = username.strip().lower()
    if len(u) >= 3 and u in pw:
        return "Das Passwort darf den Benutzernamen nicht enthalten."
    return None
