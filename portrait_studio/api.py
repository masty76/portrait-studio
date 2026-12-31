"""SP-06/SP-16: REST-API + Auslieferung der mobilen Web-Oberfläche (FastAPI), mit Login.

Endpunkte (alle außer /healthz, /login.html und /api/login brauchen eine Session):
  GET  /                       -> static/index.html (Handy-Oberfläche) bzw. Umleitung auf /login.html
  GET  /healthz                -> {"ok": true, ...}  (öffentlich, für Monitoring)
  POST /api/login              -> JSON {username, password} -> setzt Session-Cookie
  POST /api/logout             -> Session beenden
  GET  /api/me                 -> angemeldeter Benutzer
  GET  /api/presets            -> Hintergründe (+ aktueller Standard), Formate
  POST /api/process            -> multipart: file, person?, group?, enhance? -> Job-Metadaten + URLs
  GET  /api/jobs/{id}/{datei}  -> cutout.png / meta.json – nur für Besitzer:in oder Admin
  POST/GET /api/invites, DELETE /api/invites/{id}  -> Einladungslinks verwalten (SP-30)
Einladungslinks (ohne Login, Token im Header ``X-Invite-Token``; Seite ``/e#<token>``):
  GET  /api/invite             -> Name/Gruppe/Zustand        POST /api/invite/photo   -> Entwurf + Prüfung
  GET  /api/invite/preview     -> Entwurfsbild               POST /api/invite/confirm -> abgeben, Link ungültig
  DELETE /api/invite/photo     -> Entwurf verwerfen ("Nein, neue Aufnahme"), Link bleibt gültig
Profil (SP-23): GET/PATCH /api/me, POST /api/me/password, POST /api/me/logout-all
Admin (SP-23):  GET/POST /api/admin/users, PATCH/DELETE /api/admin/users/{id}, POST /api/admin/users/{id}/password
Galerie (SP-23): GET /api/portraits, PATCH/DELETE /api/portraits/{id}, POST /api/portraits/person-delete (Q28)
Bilder (SP-31, ADR-010): GET /api/portraits/{id}/image?bg=&fmt=&type=&w=  -> aus Vorlage erzeugt
                         POST /api/export (einzeln/ausgewählte/nur neue/alle) -> Datei oder ZIP, merkt Export
Hintergründe (SP-31): GET /api/backgrounds/preview, Admin: POST/DELETE /api/admin/backgrounds,
                      PUT /api/admin/default-background
Verzeichnis (SP-32): GET/POST /api/persons, PATCH/DELETE /api/persons/{id} (DELETE = Austritt),
                     POST /api/persons/import/preview + /api/persons/import (CSV/XLSX, nur Admin),
                     POST /api/persons/invite (Links per Mail / WhatsApp / nur Link)
Seiten: / (Aufnehmen), /gallery.html, /export.html, /invites.html, /persons.html, /profile.html, /admin.html,
/settings.html?s=…, /import.html, /aiversions.html
        – ohne Session -> /login.html
Gespeichert wird pro Portrait nur die Vorlage (data/jobs/<id>/cutout.png). Portraits bleiben bis zum Austritt
(Q10); Einladungs-Entwürfe werden nach ``retention_hours`` gelöscht.
Hinter NPM: X-Forwarded-* nur von ``trusted_proxies`` (sonst könnte jeder seine IP fürs Rate-Limit fälschen).
Start: uvicorn portrait_studio.api:app --host 0.0.0.0 --port 8000 --workers 1  (Rate-Limits sind prozesslokal)
"""
from __future__ import annotations

import asyncio
import contextvars
import functools
import inspect
import json
import logging
import queue
import re
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import uuid
import zipfile
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import (
    __version__,
    ai_usage,
    apitokens,
    appsettings,
    audit,
    auth,
    avatar,
    clothing_refs,
    clothing_styles,
    howto,
    invites,
    kiosk,
    mailer,
    msg_texts,
    output_presets,
    passkeys,
    persons,
    photo_import,
    portraits,
    printsheet,
    reminders,
    render,
    scheduler,
    selfservice,
    stale,
    targets,
    versions,
)
from .auth import User, current_user, require_admin, require_editor
from .config import settings
from .pipeline import ai_provider, compose, enhance_local, enhance_openai, process, quality, segment
from .pipeline.detect import NoFaceError
from .pipeline.io import AI_SOURCE_TYPE, InputError, encode_image, is_ai_marked, load_image
from .proxy import ProxyHeaders
from .security import BodyLimit, Monitor, csp_header, is_probe, security_headers

# Keine öffentliche API-Doku (/docs, /openapi.json): App wird über NPM aus dem Internet erreichbar (SP-16)
app = FastAPI(title="Portrait Studio", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
STATIC = Path(__file__).parent / "static"
JOBS = settings.data_dir / "jobs"
INVITE_DRAFTS = settings.data_dir / "invites"  # Entwürfe eingeladener Personen (je Einladung ein Ordner)
AUTH_DB = settings.auth_db
BACKGROUNDS = settings.backgrounds_dir          # hochgeladene Bild-Hintergründe (Tests ersetzen das)
CLOTHING_REFS = settings.data_dir / "clothing_refs"  # SP-76: Kleidungs-Vorgabebilder (Gesicht entfernt; Tests ersetzen das)
CACHE = settings.data_dir / "cache"             # Vorschaubilder (abgeleitet, jederzeit löschbar)
ALLOWED_FILES = {"cutout.png", "meta.json"}

# Rate-Limiter (Fenster in Sekunden). Tests ersetzen sie bei Bedarf.
LOGIN_USER = auth.RateLimiter(settings.login_max_failures_user, settings.login_window_min * 60)
LOGIN_IP = auth.RateLimiter(settings.login_max_failures_ip, settings.login_window_min * 60)
UPLOADS = auth.RateLimiter(settings.process_per_hour, 3600)
INVITE_TRIES = auth.RateLimiter(settings.invite_tries_per_hour, 3600)  # je Einladung
INVITE_IP = auth.RateLimiter(settings.invite_ip_per_hour, 3600)        # je IP, alle Link-Anfragen
API_RATE = auth.RateLimiter(1200, 3600)     # SP-43c: je API-Token
PUBLIC_RATE = auth.RateLimiter(3000, 3600)  # SP-43c: öffentliche Bild-URLs je IP

# SQLite-Verbindungen sind nicht threadsicher -> eine pro Thread (FastAPI nutzt einen Threadpool)
_local = threading.local()


def _auth_con():
    con = getattr(_local, "con", None)
    if con is None or getattr(_local, "path", None) != AUTH_DB:
        _local.con, _local.path = auth.connect(AUTH_DB), AUTH_DB
        invites.init(_local.con)
        portraits.init(_local.con)
        persons.init(_local.con)              # nach portraits/invites: ergänzt dort person_id
        ai_usage.init(_local.con)
        output_presets.init(_local.con)
        printsheet.init(_local.con)
        scheduler.init(_local.con)
        audit.init(_local.con)
        targets.init(_local.con)
        apitokens.init(_local.con)
        appsettings.init(_local.con)
        selfservice.init(_local.con)          # SP-28
        kiosk.init(_local.con)                # SP-59
        portraits.backfill(_local.con, JOBS)  # Jobs von vor SP-23 in die Galerie übernehmen (idempotent)
        portraits.migrate_files(JOBS)         # ADR-010: fertige Bilder alter Jobs entfernen (idempotent)
        versions.migrate_all(JOBS)            # SP-67/ADR-028: KI-Versionen getrennt (Veredelung/Kleidung)
        for d, v in versions.missing_cutouts(JOBS):  # Hintergrund-Tausch: fehlende Freistellungen nachholen
            _queue_cutout(d.name, v)
    return _local.con


app.state.auth_con = _auth_con
auth.IDLE_SECONDS = max(0.0, settings.session_idle_hours) * 3600  # SP-107: Leerlaufgrenze (0 = aus)


_client_ip: contextvars.ContextVar[str] = contextvars.ContextVar("client_ip", default="")


def _audit(action: str, user: User | None = None, target: str = "", username: str | None = None, **detail) -> None:
    """SP-42b: Eintrag ins Audit-Log. Darf eine Aktion nie scheitern lassen."""
    try:
        audit.log(_auth_con(), action, user.id if user else None,
                  username if username is not None else (user.username if user else "system"),
                  target, _client_ip.get(), **detail)
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Audit-Log fehlgeschlagen (%s)", action)


def audited(action: str, target=None, detail=None):
    """Dekorator: protokolliert eine ERFOLGREICHE Aktion (Ausnahme -> kein Eintrag).
    target: Name eines Parameters oder Funktion (kwargs, Ergebnis) -> str; detail: Funktion -> dict | None
    (None = nicht protokollieren, z. B. Probelauf). Signatur bleibt für FastAPI erhalten (functools.wraps)."""
    def make_entry(kwargs: dict, res) -> None:
        d = detail(kwargs, res) if detail else {}
        if d is None:
            return
        user = next((v for v in kwargs.values() if isinstance(v, User)), None)
        t = target(kwargs, res) if callable(target) else (kwargs.get(target, "") if target else "")
        _audit(action, user, str(t), **d)

    def deco(fn):
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def awrap(*args, **kwargs):
                res = await fn(*args, **kwargs)
                make_entry(kwargs, res)
                return res
            return awrap

        @functools.wraps(fn)
        def wrap(*args, **kwargs):
            res = fn(*args, **kwargs)
            make_entry(kwargs, res)
            return res
        return wrap
    return deco


# --- Schutzschicht Internet (SP-95) ------------------------------------------------------------------
# Hashes der Inline-Skripte. Neu berechnet, sobald sich eine HTML-Seite ändert (Änderungszeit/Größe): Der Dienst
# liefert die Seiten direkt von der Platte – ein nur beim Start berechneter Hash blockierte nach einem Update ohne
# Neustart das Seitenskript (Galerie ohne Menü, 2026-12-26).
_CSP_CACHE: tuple[tuple, str] = ((), "")


def _csp() -> str:
    global _CSP_CACHE
    key = tuple((p.name, st.st_mtime_ns, st.st_size) for p in sorted(STATIC.glob("*.html")) for st in [p.stat()])
    if key != _CSP_CACHE[0]:
        _CSP_CACHE = (key, csp_header(STATIC))
    return _CSP_CACHE[1]
_ALERT_MAIL_AT = [0.0]     # letzte Alarm-Mail (höchstens eine je 30 min, egal wie viele IPs)


def _sec_alert(action: str, info: dict) -> None:
    """Alarm aus dem Monitor: Audit-Eintrag + (gedrosselt) Mail an alle Admins mit Adresse. Mail im Hintergrund."""
    _audit("security." + action, None, info["ip"], username="(Schutz)", score=info["score"], ereignis=info["event"],
           pfad=info["path"], geschuetzt=info["protected"])
    if time.time() - _ALERT_MAIL_AT[0] < 1800:
        return
    _ALERT_MAIL_AT[0] = time.time()

    def mail():
        try:
            con = _auth_con()
            if not mailer.configured(con):
                return
            admins = [u for u in auth.list_users(con) if u["role"] == "admin" and u["active"] and u["email"]]
            what = "gesperrt" if action == "ban" else "auffällig"
            text = (f"Portrait Studio hat verdächtige Zugriffe erkannt.\n\nIP: {info['ip']} ({what})\n"
                    f"Letztes Ereignis: {info['event']} {info['path']}\nPunkte (10 min): {info['score']}\n\n"
                    "Details: Einstellungen -> Sicherheit bzw. Audit-Log. Weitere Mails frühestens in 30 Minuten.")
            mailer.send(con, settings.secret_key,
                        [(u["display_name"] or u["username"], u["email"], "Portrait Studio: Sicherheitsalarm", text)
                         for u in admins])
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Alarm-Mail fehlgeschlagen")
    threading.Thread(target=mail, daemon=True).start()


def _passkey_notice(user_id: int, what: str) -> None:
    """SP-108: Passkey hinzugefügt/entfernt -> Mail an die Person selbst und alle aktiven Admins (falls SMTP
    eingerichtet). Ein fremder Passkey ist ein dauerhafter Zugang – die Änderung soll nicht unbemerkt bleiben.
    Im Hintergrund: Ein langsamer oder defekter Mailserver darf die Änderung nicht aufhalten."""
    when = time.strftime("%d.%m.%Y %H:%M")

    def mail():
        try:
            con = _auth_con()
            if not mailer.configured(con):
                return
            users = [u for u in auth.list_users(con) if u["active"] and u["email"]]
            owner = auth.get_user(con, user_id)
            text = (f"Konto: {owner['username']}\nÄnderung: {what}\nZeit: {when}\n\n"
                    "War das nicht beabsichtigt? Dann bitte sofort das Passwort ändern, im Profil unbekannte Passkeys "
                    "entfernen und „Überall abmelden“ wählen – oder einen Admin die Zwei-Faktor-Anmeldung zurücksetzen "
                    "lassen.\n\nDiese Nachricht geht an das betroffene Konto und an die Admins.")
            to = {u["email"].lower(): u for u in users if u["id"] == user_id or u["role"] == "admin"}  # je Adresse eine
            if to:
                mailer.send(con, settings.secret_key,
                            [(u["display_name"] or u["username"], u["email"], "Portrait Studio: Passkey geändert", text)
                             for u in to.values()])
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Passkey-Mail fehlgeschlagen")
    threading.Thread(target=mail, daemon=True).start()


def _never_ban() -> set[str]:
    # Proxys nie sperren: ist NPM (noch) nicht als vertrauenswürdig eingetragen, sähe die App alle Nutzer mit
    # dessen IP – eine Sperre träfe alle. Der Sicherheits-Check meldet das stattdessen.
    return _trusted_proxies() | set(PROXY_SEEN)


MONITOR = Monitor(alert_at=settings.sec_alert_score, ban_at=settings.sec_ban_score,
                  ban_minutes=settings.sec_ban_minutes, never_ban=_never_ban, on_alert=_sec_alert)


def _sec_event(request: Request, status: int) -> str | None:
    """Antwort -> Ereignisart für den Monitor (oder None). 401 bei GET zählt bewusst nicht (offene Tabs)."""
    path = request.url.path
    if is_probe(path, request.url.query):
        return "probe"
    if status == 429:
        return "rate_limited"
    if status == 413:
        return "too_large"
    if status == 401 and path in ("/api/login", "/api/login/2fa", "/api/login/passkey"):
        return "login_failed"
    if status in (401, 404, 410) and (path.startswith("/api/invite") or path.startswith("/p/")):
        return "token_invalid"
    if status == 401 and path.startswith("/api/v1/"):   # 404 = Person ohne Portrait, normal für Anbindungen
        return "token_invalid"
    return None


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    """CSRF-Schutz zusätzlich zu SameSite=Lax: schreibende Anfragen mit fremdem Origin ablehnen.
    Merkt außerdem die Client-IP für das Audit-Log (SP-42b). SP-95: gesperrte IPs abweisen, Angriffsmuster
    zählen, Sicherheits-Kopfzeilen setzen."""
    ip = request.client.host if request.client else ""
    _client_ip.set(ip)
    if MONITOR.banned(ip):
        return JSONResponse({"detail": "Zugriff vorübergehend gesperrt."}, status_code=403)
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        # Sec-Fetch-Site (alle aktuellen Browser): "cross-site" = Anfrage kommt von einer fremden Website.
        # Fehlt Origin (ältere Browser) greift das zweite Merkmal; API-Clients ohne Browser senden beides nicht.
        cross = (origin and urlsplit(origin).netloc != request.headers.get("host")) or \
            request.headers.get("sec-fetch-site") == "cross-site"
        if cross:
            MONITOR.record(ip, "origin", request.url.path)
            return _harden(JSONResponse({"detail": "Fremde Herkunft (Origin) abgelehnt."}, status_code=403), request)
    response = await call_next(request)
    if ev := _sec_event(request, response.status_code):
        MONITOR.record(ip, ev, request.url.path)
    _harden(response, request)
    # API-Antworten nie zwischenspeichern: Chromium speichert z. B. 410-Antworten ohne Cache-Angabe UNBEGRENZT,
    # und zwar nur nach URL (der Einladungs-Token steht im Header). Folge war: nach einem benutzten Link meldete
    # jeder neue Link auf demselben Gerät "bereits verwendet", ohne den Server zu fragen (Fehler 2026-11-13).
    if request.url.path.startswith("/api/") and "cache-control" not in response.headers:
        response.headers["Cache-Control"] = "no-store"
    return response


def _harden(response, request: Request):
    """Sicherheits-Kopfzeilen (SP-95). CSP nur für HTML-Seiten (Bilder/JSON brauchen sie nicht)."""
    for k, v in security_headers(request.url.scheme).items():
        response.headers.setdefault(k, v)
    if response.headers.get("content-type", "").startswith("text/html"):
        response.headers.setdefault("Content-Security-Policy", _csp())
    # SP-103: Geschützte API-Antworten (Bilder, JSON) dürfen fremde Seiten nicht per <img>/<script> einbinden
    # (Schutz gegen seitenübergreifendes Auslesen, z. B. Spectre). Öffentliche Bild-URLs /p/… sind genau zum
    # Einbetten in Intranet/CRM da (SP-43c) -> ausdrücklich erlaubt. Statische Dateien (Logo in Mails) bleiben offen.
    path = request.url.path
    if path.startswith("/api/"):
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
    elif path.startswith("/p/"):
        response.headers.setdefault("Cross-Origin-Resource-Policy", "cross-origin")
    return response


# Außen um alles: setzt client-IP und Schema (https) aus den Proxy-Headern vertrauenswürdiger Proxys.
# Liste aus den Admin-Einstellungen (ohne Neustart änderbar), sonst PS_TRUSTED_PROXIES; 10 s zwischengespeichert.
PROXY_SEEN: dict[str, float] = {}
_proxy_cache: tuple[float, set[str]] = (0.0, set())


def _trusted_proxies() -> set[str]:
    global _proxy_cache
    if time.time() - _proxy_cache[0] > 10:
        raw = appsettings.get(_auth_con(), "trusted_proxies") or settings.trusted_proxies
        _proxy_cache = (time.time(), {h.strip() for h in raw.split(",") if h.strip()} | {"127.0.0.1"})
    return _proxy_cache[1]


def _body_limit(path: str, content_type: str) -> int:
    """SP-95: höchste Body-Größe je Anfrage. Datei-Uploads (multipart) etwas über max_upload_mb, sonst max_json_kb."""
    if content_type.startswith("multipart/form-data"):
        return (settings.max_upload_mb + 2) * 1024 * 1024
    return settings.max_json_kb * 1024


app.add_middleware(BodyLimit, limit_for=_body_limit)  # innen: nach ProxyHeaders, vor der App
app.add_middleware(ProxyHeaders, trusted=_trusted_proxies, seen_untrusted=PROXY_SEEN)


def _cleanup_old_jobs() -> None:
    """Aufbewahrungsfristen durchsetzen. Bei jedem Upload aufgerufen (billig).
    Portraits (Galerie): portrait_retention_days (0 = nie); Einladungs-Entwürfe: retention_hours."""
    now = time.time()
    rules = [(INVITE_DRAFTS, settings.retention_hours * 3600)]
    if settings.portrait_retention_days > 0:
        rules.append((JOBS, settings.portrait_retention_days * 86400))
    for base, max_age in rules:
        if not base.exists():
            continue
        for d in base.iterdir():
            if d.is_dir() and d.stat().st_mtime < now - max_age:
                shutil.rmtree(d, ignore_errors=True)
    portraits.prune_missing(_auth_con(), JOBS)


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def _perr(status: int, code: str, msg: str) -> HTTPException:
    """SP-58b: Fehler der öffentlichen Seiten (Einladung, /neu) mit stabilem Code in der Kopfzeile ``X-PS-Error``.
    Der Text bleibt deutsch (Studio, Protokolle, alte Seiten); die Seite übersetzt anhand des Codes (i18n.js
    ``err.<code>``) und fällt ohne Übersetzung auf den deutschen Text zurück."""
    return HTTPException(status, msg, headers={"X-PS-Error": code})


async def _read_upload(file: UploadFile) -> bytes:
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise _perr(413, "too_large", f"Datei größer als {settings.max_upload_mb} MB")
    return data


def _ai_cfg():
    """Effektive Konfiguration der Bild-KI (SP-33): Admin-Einstellungen vor .env.
    Gibt eine Kopie von ``settings`` mit openai_enabled/openai_api_key/openai_image_model zurück."""
    con = _auth_con()
    flag = appsettings.get(con, "ai_enabled")
    try:
        key = appsettings.get_secret(con, "openai_api_key", settings.secret_key)
    except Exception:  # noqa: BLE001 – falscher/fehlender PS_SECRET_KEY: auf .env zurückfallen statt 500
        key = ""
    provider = appsettings.get(con, "ai_provider") or "openai"
    if provider not in appsettings.PROVIDERS:
        provider = "openai"
    timeout = appsettings.get(con, "local_ai_timeout")
    try:
        compat_key = appsettings.get_secret(con, "ai_compat_key", settings.secret_key)
    except Exception:  # noqa: BLE001 – wie oben: lieber .env als 500
        compat_key = ""
    return settings.model_copy(update={
        "openai_enabled": settings.openai_enabled if flag == "" else flag == "1",
        "openai_api_key": key or settings.openai_api_key,
        "openai_image_model": appsettings.get(con, "ai_model") or settings.openai_image_model,
        # SP-77: Anbieter + lokale KI (ComfyUI)
        "ai_provider": provider,
        "local_ai_url": appsettings.get(con, "local_ai_url") or settings.local_ai_url,
        "local_ai_workflow": appsettings.get(con, appsettings.LOCAL_WORKFLOW_KEY[provider]) if provider in
        appsettings.LOCAL_WORKFLOW_KEY else "",
        "local_ai_timeout": int(timeout) if timeout.isdigit() else settings.local_ai_timeout,
        # SP-105: anderer Cloud-Dienst (OpenAI-kompatibel)
        "ai_compat_url": appsettings.get(con, "ai_compat_url") or settings.ai_compat_url,
        "ai_compat_key": compat_key or settings.ai_compat_key,
        "ai_compat_model": appsettings.get(con, "ai_compat_model") or settings.ai_compat_model})


def _seg_model() -> str:
    """SP-54: wirksames Freistellungsmodell – Admin-Einstellung vor .env (PS_SEG_MODEL)."""
    v = appsettings.get(_auth_con(), "seg_model") or ""
    return v if v in appsettings.SEG_MODELS else settings.seg_model


def _quality_cfg(base=None):
    """SP-21: Prüf-Schwellen aus den Admin-Einstellungen (leer = config.py) in eine Kopie der Konfiguration.
    SP-54: auch das gewählte Freistellungsmodell, damit ein Wechsel ohne Neustart wirkt."""
    con = _auth_con()
    upd = {}
    if (sm := _seg_model()) != (base or settings).seg_model:
        upd["seg_model"] = sm
    for key, (attr, _lo, _hi) in appsettings.QUALITY.items():
        v = appsettings.get(con, key) or ""
        if v:
            upd[attr] = float(v)
    base = base or settings
    return base.model_copy(update=upd) if upd else base


def _blocking() -> set[str]:
    """SP-21: Befund-Codes, die eine Abgabe verhindern (Einstellungen, sonst invites.BLOCKING)."""
    v = appsettings.get(_auth_con(), "q_blocking") or ""
    if v == "-":  # bewusst: nichts blockiert
        return set()
    return {c for c in v.split(",") if c} if v else set(invites.BLOCKING)


async def _run_pipeline(data: bytes, background: str | None, enhance: bool, prompt: str | None = None, cfg=None,
                        enhance_if=None):
    try:
        # Pipeline ist CPU-lastig -> im Threadpool, damit der Server ansprechbar bleibt
        return await run_in_threadpool(process, data, _quality_cfg(cfg), background, enhance, enhance_prompt=prompt,
                                       enhance_if=enhance_if)
    except NoFaceError as exc:
        raise _perr(422, "no_face", str(exc)) from exc
    except InputError as exc:
        raise _perr(422, "bad_image", str(exc)) from exc


# --- Freistellung der KI-Versionen (Hintergrund wechseln ohne KI, 2026-12-13) --------------------------
# EIN Hintergrund-Thread arbeitet die Warteschlange nacheinander ab (8-GB-Grenze: nie parallele Inferenzen aus
# dieser Quelle; schwere Modelle sind zusätzlich über segment._HEAVY_LOCK mit Uploads serialisiert).
_CUTOUT_Q: queue.Queue[tuple[str, str]] = queue.Queue()
_CUTOUT_WORKER: list[threading.Thread] = []


def _make_cutout(pid: str, variant: str) -> None:
    try:
        if versions.make_cutout(JOBS / pid, variant, settings.cutout_seg_model,
                                settings.alpha_refine_eps if settings.alpha_refine else None):
            shutil.rmtree(CACHE / pid, ignore_errors=True)  # Vorschaubilder mit neuem Hintergrund neu rechnen
    except Exception:  # noqa: BLE001 – Nacharbeit darf nie den Dienst stören; beim nächsten Start erneut
        log.exception("Freistellung der KI-Version %s/%s fehlgeschlagen", pid, variant)


def _cutout_worker() -> None:
    while True:
        pid, variant = _CUTOUT_Q.get()
        _make_cutout(pid, variant)
        _CUTOUT_Q.task_done()


def _queue_cutout(pid: str, variant: str) -> None:
    _CUTOUT_Q.put((pid, variant))
    if not _CUTOUT_WORKER:
        t = threading.Thread(target=_cutout_worker, daemon=True, name="ki-freistellung")
        _CUTOUT_WORKER.append(t)
        t.start()


def _clothing_from_ai(job_id: str, bg: str, user_id: int, group: str | None, variant: str = "clothing") -> bool:
    """ADR-030: Kleidungs-Version (SP-79: eines Stils) aus der gespeicherten Veredelung erzeugen.
    Fehler lassen Master und Veredelung unberührt; der Aufruf wird wie jeder KI-Aufruf gezählt."""
    cfg = _ai_cfg()
    con = _auth_con()
    usage = versions.regenerate(JOBS / job_id, variant, bg or _default_bg(), BACKGROUNDS, cfg,
                                label=_style_label(variant), **_ai_call(group or "", variant))
    ai_usage.record(con, usage, user_id, job_id, group)
    if usage.get("ok"):
        _queue_cutout(job_id, variant)
    return bool(usage.get("ok"))


_CLOTHING_Q: queue.Queue = queue.Queue()   # SP-79: Kleidungs-Versionen nach einer Einladung (nacheinander, Kosten)
_CLOTHING_WORKER: list[threading.Thread] = []


def _clothing_worker() -> None:
    while True:
        job_id, variants, user_id, group = _CLOTHING_Q.get()
        try:
            changed = False
            for v in variants:
                if (JOBS / job_id).is_dir() and "ai" in versions.present(JOBS / job_id):
                    changed |= _clothing_from_ai(job_id, _default_bg(), user_id, group, v)
            if changed:
                portraits.set_ai(_auth_con(), job_id, True)
                shutil.rmtree(CACHE / job_id, ignore_errors=True)
                p = portraits.get(_auth_con(), job_id)
                if p and p.get("status") == "approved":
                    _person_changed(p.get("person_id"), None, job_id)
        except Exception:  # noqa: BLE001 – ein Fehler darf den Arbeiter nicht beenden (Fehler stehen in ai_usage)
            logging.getLogger(__name__).exception("Kleidungs-Version für %s fehlgeschlagen", job_id)
        finally:
            _CLOTHING_Q.task_done()


def _queue_clothing(job_id: str, variants: list[str], user_id: int, group: str | None) -> None:
    """Vorgewählte Kleidungsstile (Bereich) im Hintergrund erzeugen – die Abgabe wartet nicht auf die KI."""
    if not variants:
        return
    _CLOTHING_Q.put((job_id, variants, user_id, group))
    if not _CLOTHING_WORKER:
        t = threading.Thread(target=_clothing_worker, daemon=True, name="ki-kleidung")
        _CLOTHING_WORKER.append(t)
        t.start()


def _unit_variants(person_id: int | None) -> list[str]:
    """SP-79: im Bereich der Person vorgewählte Kleidungsstile als Varianten-Schlüssel."""
    con = _auth_con()
    rec = persons.get(con, person_id) if person_id is not None else None
    return [clothing_styles.variant(i) for i in clothing_styles.for_unit(con, rec["unit"] if rec else "")]


def _style_label(variant: str) -> str:
    return clothing_styles.labels(_auth_con()).get(variant, "")


def _save_result(d: Path, res, meta: dict, variant: str = "ai", bg: str = "", prompt: str = "", label: str = "") -> None:
    """ADR-010: nur die Vorlage (cutout.png) + meta.json speichern; bei KI zusätzlich das KI-Bild der Variante
    (ADR-028: ``ai`` = Veredelung, ``clothing`` = mit Kleidungswechsel), weil es sich nicht neu erzeugen lässt."""
    d.mkdir(parents=True, exist_ok=True)
    (d / "cutout.png").write_bytes(encode_image(res.cutout, "PNG"))
    ai = bool(meta.get("ai_enhanced")) and res.image.shape[2] == 3
    (d / "meta.json").write_text(json.dumps({**meta, "ai_versions": {}, "ai_enhanced": False, "ai_options": []},
                                            indent=2, ensure_ascii=False))
    if ai:
        versions.store(d, variant, res.image, bg, prompt, label)
        if d.parent == JOBS:  # Entwürfe (Einladung) erst nach dem Abgeben, siehe invite_submit
            _queue_cutout(d.name, variant)


def _job_urls(job_id: str, _unused: str | None = None) -> dict:
    img = f"/api/portraits/{job_id}/image"
    return {"preview": img, "thumb": f"{img}?w=400", "png": f"{img}?type=png", "cutout": f"{img}?type=cutout",
            "meta": f"/api/jobs/{job_id}/meta.json"}


def _presets() -> dict[str, dict]:
    return compose.list_presets(BACKGROUNDS)


def _default_bg() -> str:
    """Standard-Hintergrund aus den Admin-Einstellungen; fällt auf config zurück, falls gelöscht."""
    bg = appsettings.get(_auth_con(), "default_background", settings.default_background)
    return bg if bg in _presets() else settings.default_background


def _check_bg(bg: str | None) -> str:
    bg = bg or _default_bg()
    if bg not in _presets():
        raise HTTPException(400, f"Unbekannter Hintergrund: {bg}")
    return bg


@app.get("/healthz")
def healthz():
    # seg_model = Einstellung; seg_model_effective = was die Speicherbremse gerade wirklich rechnen würde (SP-90)
    return {"ok": True, "version": __version__, "seg_model": _seg_model(),
            "seg_model_effective": segment.effective_model(_seg_model(), settings.heavy_min_free_mb),
            "openai": ai_provider.available(_ai_cfg())}


@app.get("/source", include_in_schema=False)
def source():
    """SP-100 (AGPL §13): öffentlicher Link „Quellcode“ – leitet auf das in den Einstellungen hinterlegte
    Repository weiter (Vorgabe: öffentliches Projekt-Repository). Ohne Anmeldung, da auch Eingeladene die App
    über das Netzwerk benutzen. Ziel ist nur durch Admins änderbar und auf http(s) geprüft (kein offener Redirect)."""
    url = (appsettings.get(_auth_con(), "source_url") or "").strip() or appsettings.SOURCE_URL_DEFAULT
    return RedirectResponse(url, status_code=302)


class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response):
    ip = request.client.host if request.client else "?"
    ukey = body.username.strip().lower()
    if LOGIN_IP.blocked(ip) or LOGIN_USER.blocked(ukey):
        raise HTTPException(429, f"Zu viele Fehlversuche – bitte {settings.login_window_min:.0f} Minuten warten.")
    user = auth.authenticate(_auth_con(), body.username.strip(), body.password)
    if user is None:
        LOGIN_IP.hit(ip)
        LOGIN_USER.hit(ukey)
        _audit("login.failed", None, body.username.strip()[:60], username="")
        raise HTTPException(401, "Benutzername oder Passwort falsch.")
    u = auth.get_user(_auth_con(), user.id)
    if u["totp_enabled"] or u["passkeys"]:
        # SP-42c: Passwort stimmt -> erst nach dem zweiten Faktor eine Session. Ticket 5 min, nur im Speicher.
        # Passkeys: ist einer registriert, gilt er als zweiter Faktor (methods sagt der Seite, was geht).
        _prune_tickets()
        ticket = secrets.token_urlsafe(24)
        TWO_FA_TICKETS[ticket] = (user.id, ukey, time.time() + 300)
        methods = (["totp"] if u["totp_enabled"] else []) + (["passkey"] if u["passkeys"] else [])
        return {"2fa_required": True, "ticket": ticket, "methods": methods}
    LOGIN_USER.reset(ukey)
    return _start_session(user, request, response)


def _start_session(user: User, request: Request, response: Response, **audit_detail) -> dict:
    _audit("login.ok", user, **audit_detail)
    token = auth.create_session(_auth_con(), user, settings.session_hours)
    response.set_cookie(auth.COOKIE, token, max_age=int(settings.session_hours * 3600), httponly=True,
                        samesite="lax", secure=request.url.scheme == "https", path="/")
    return user.public()


# --- Zwei-Faktor-Anmeldung (SP-42c) ---------------------------------------------------------------
TWO_FA_TICKETS: dict[str, tuple[int, str, float]] = {}  # Ticket -> (user_id, Rate-Limit-Schlüssel, Ablauf)


def _prune_tickets() -> None:
    now = time.time()
    for t in [t for t, (_, _, exp) in TWO_FA_TICKETS.items() if exp < now]:
        TWO_FA_TICKETS.pop(t, None)


class TwoFaIn(BaseModel):
    ticket: str
    code: str


@app.post("/api/login/2fa")
def login_2fa(body: TwoFaIn, request: Request, response: Response):
    """Zweiter Schritt: TOTP- oder Wiederherstellungscode. Fehlversuche zählen wie falsche Passwörter."""
    _prune_tickets()
    entry = TWO_FA_TICKETS.get(body.ticket)
    if entry is None:
        raise HTTPException(401, "Anmeldung abgelaufen – bitte erneut mit Passwort anmelden.")
    uid, ukey, _ = entry
    ip = _ip(request)
    if LOGIN_IP.blocked(ip) or LOGIN_USER.blocked(ukey):
        TWO_FA_TICKETS.pop(body.ticket, None)
        raise HTTPException(429, f"Zu viele Fehlversuche – bitte {settings.login_window_min:.0f} Minuten warten.")
    kind = auth.totp_check(_auth_con(), uid, body.code, settings.secret_key)
    u = auth.get_user(_auth_con(), uid)
    if kind is None or u is None or not u["active"]:
        LOGIN_IP.hit(ip)
        LOGIN_USER.hit(ukey)
        _audit("login.2fa_failed", None, u["username"] if u else "", username="")
        raise HTTPException(401, "Code falsch.")
    TWO_FA_TICKETS.pop(body.ticket, None)
    LOGIN_USER.reset(ukey)
    return _start_session(User(u["id"], u["username"], u["role"]), request, response, zweiter_faktor=kind)


# --- Passkeys (WebAuthn) ------------------------------------------------------------------------------
def _rp(request: Request) -> passkeys.RP:
    return passkeys.rp_for(str(request.base_url), appsettings.get(_auth_con(), "external_url") or "")


class PasskeyOptionsIn(BaseModel):
    ticket: str = ""     # leer = Anmeldung ohne Passwort; gesetzt = zweiter Faktor nach dem Passwort


class PasskeyLoginIn(BaseModel):
    challenge_id: str
    credential: dict
    ticket: str = ""


@app.post("/api/login/passkey/options")
def login_passkey_options(body: PasskeyOptionsIn, request: Request):
    uid = None
    if body.ticket:
        _prune_tickets()
        entry = TWO_FA_TICKETS.get(body.ticket)
        if entry is None:
            raise HTTPException(401, "Anmeldung abgelaufen – bitte erneut mit Passwort anmelden.")
        uid = entry[0]
    if LOGIN_IP.blocked(_ip(request)):
        raise HTTPException(429, f"Zu viele Fehlversuche – bitte {settings.login_window_min:.0f} Minuten warten.")
    try:
        cid, options = passkeys.authentication_options(_auth_con(), _rp(request), uid)
    except passkeys.PasskeyError as e:
        raise HTTPException(400, str(e)) from e
    return {"challenge_id": cid, "options": options}


@app.post("/api/login/passkey")
def login_passkey(body: PasskeyLoginIn, request: Request, response: Response):
    """Anmeldung mit Passkey – allein (ohne Passwort) oder als zweiter Faktor (mit Ticket aus /api/login).
    Fehlversuche zählen wie falsche Passwörter (Sperre pro IP)."""
    ip = _ip(request)
    if LOGIN_IP.blocked(ip):
        raise HTTPException(429, f"Zu viele Fehlversuche – bitte {settings.login_window_min:.0f} Minuten warten.")
    entry = None
    if body.ticket:
        _prune_tickets()
        entry = TWO_FA_TICKETS.get(body.ticket)
        if entry is None:
            raise HTTPException(401, "Anmeldung abgelaufen – bitte erneut mit Passwort anmelden.")
    try:
        uid = passkeys.authenticate(_auth_con(), body.challenge_id, body.credential)
    except passkeys.PasskeyError as e:
        LOGIN_IP.hit(ip)
        _audit("login.passkey_failed", None, "", username="")
        raise HTTPException(401, str(e)) from e
    u = auth.get_user(_auth_con(), uid)
    if u is None or not u["active"] or (entry is not None and entry[0] != uid):
        LOGIN_IP.hit(ip)
        raise HTTPException(401, "Anmeldung mit diesem Passkey nicht möglich.")
    if entry is not None:
        TWO_FA_TICKETS.pop(body.ticket, None)
        LOGIN_USER.reset(entry[1])
    with _auth_con() as con:
        con.execute("UPDATE users SET last_login = ? WHERE id = ?", (time.time(), uid))
    return _start_session(User(u["id"], u["username"], u["role"]), request, response,
                          zweiter_faktor="passkey" if entry else "passkey_allein")


class PasskeyRegOptionsIn(BaseModel):
    password: str        # neu bestätigen: eine gestohlene Sitzung allein darf keinen Passkey hinzufügen


class PasskeyRegIn(BaseModel):
    challenge_id: str
    credential: dict
    name: str = ""


class PasskeyNameIn(BaseModel):
    name: str


@app.get("/api/me/passkeys")
def me_passkeys(user: User = Depends(current_user)):
    return {"passkeys": passkeys.list_for(_auth_con(), user.id)}


@app.post("/api/me/passkeys/options")
def me_passkey_options(body: PasskeyRegOptionsIn, request: Request, user: User = Depends(current_user)):
    con = _auth_con()
    ip = _ip(request)
    if LOGIN_IP.blocked(ip):
        raise HTTPException(429, f"Zu viele Fehlversuche – bitte {settings.login_window_min:.0f} Minuten warten.")
    if auth.authenticate(con, user.username, body.password) is None:
        LOGIN_IP.hit(ip)
        raise HTTPException(400, "Passwort falsch.")
    try:
        cid, options = passkeys.registration_options(con, user.id, user.username, _rp(request))
    except passkeys.PasskeyError as e:
        raise HTTPException(400, str(e)) from e
    return {"challenge_id": cid, "options": options}


@app.post("/api/me/passkeys")
@audited("me.passkey_add")
def me_passkey_add(body: PasskeyRegIn, user: User = Depends(current_user)):
    try:
        pk_id = passkeys.register(_auth_con(), user.id, body.challenge_id, body.credential, body.name)
    except passkeys.PasskeyError as e:
        raise HTTPException(400, str(e)) from e
    _passkey_notice(user.id, "Passkey hinzugefügt")
    return {"ok": True, "id": pk_id}


@app.post("/api/me/passkeys/{pk_id}/rename")
def me_passkey_rename(pk_id: int, body: PasskeyNameIn, user: User = Depends(current_user)):
    try:
        passkeys.rename(_auth_con(), user.id, pk_id, body.name)
    except KeyError as e:
        raise HTTPException(404) from e
    return {"ok": True}


@app.delete("/api/me/passkeys/{pk_id}")
@audited("me.passkey_delete", "pk_id")
def me_passkey_delete(pk_id: int, user: User = Depends(current_user)):
    con = _auth_con()
    # Letzter starker Faktor eines Admins bei 2FA-Pflicht? Dann nicht löschen (sonst sperrt man sich aus).
    if (user.is_admin and not user.totp and passkeys.count(con, user.id) <= 1
            and appsettings.get(con, "require_2fa_admin") == "1"):
        raise HTTPException(400, "Für Admins ist die Zwei-Faktor-Anmeldung vorgeschrieben – zuerst einen weiteren "
                                 "Passkey oder einen Authenticator-Code einrichten.")
    try:
        passkeys.delete(con, user.id, pk_id)
    except KeyError as e:
        raise HTTPException(404) from e
    _passkey_notice(user.id, "Passkey entfernt")
    return {"ok": True}


@app.post("/api/me/2fa/setup")
def me_2fa_setup(user: User = Depends(current_user)):
    """Einrichtung starten: neues Geheimnis + QR-Code. Aktiv erst nach Bestätigung (enable)."""
    from . import totp
    if auth.get_user(_auth_con(), user.id)["totp_enabled"]:
        raise HTTPException(409, "Zwei-Faktor-Anmeldung ist schon eingerichtet.")
    try:
        secret = auth.totp_begin(_auth_con(), user.id, settings.secret_key)
    except RuntimeError as exc:
        raise HTTPException(500, str(exc)) from exc
    uri = totp.otpauth_uri(secret, user.username)
    return {"secret": secret, "uri": uri, "qr_svg": totp.qr_svg(uri)}


class CodeIn(BaseModel):
    code: str


@app.post("/api/me/2fa/enable")
@audited("me.2fa_on")
def me_2fa_enable(body: CodeIn, user: User = Depends(current_user)):
    codes = auth.totp_enable(_auth_con(), user.id, body.code, settings.secret_key)
    if codes is None:
        raise HTTPException(400, "Code falsch – bitte den aktuellen Code aus der App eingeben.")
    return {"recovery_codes": codes}


class PasswordOnlyIn(BaseModel):
    password: str


@app.post("/api/me/2fa/disable")
@audited("me.2fa_off")
def me_2fa_disable(body: PasswordOnlyIn, user: User = Depends(current_user)):
    con = _auth_con()
    if user.is_admin and not user.passkey and appsettings.get(con, "require_2fa_admin") == "1":
        raise HTTPException(400, "Für Admins ist die Zwei-Faktor-Anmeldung vorgeschrieben.")
    if auth.authenticate(con, user.username, body.password) is None:
        raise HTTPException(400, "Passwort falsch.")
    auth.totp_disable(con, user.id)
    return {"ok": True}


@app.post("/api/admin/users/{user_id}/2fa/reset")
@audited("user.2fa_reset", "user_id")
def admin_2fa_reset(user_id: int, _admin: User = Depends(require_admin)):
    """Handy verloren: 2FA eines Kontos abschalten – TOTP und Passkeys (Person richtet sie danach neu ein).
    Sessions enden."""
    if auth.get_user(_auth_con(), user_id) is None:
        raise HTTPException(404)
    auth.totp_disable(_auth_con(), user_id)
    had_passkeys = passkeys.count(_auth_con(), user_id) > 0
    passkeys.delete_all(_auth_con(), user_id)
    auth.logout_all(_auth_con(), user_id)
    if had_passkeys:
        _passkey_notice(user_id, "Zwei-Faktor-Anmeldung durch einen Admin zurückgesetzt, alle Passkeys entfernt")
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response):
    u = auth.session_user(_auth_con(), request.cookies.get(auth.COOKIE))
    if u:
        _audit("logout", u)
    auth.delete_session(_auth_con(), request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


# --- Profil (SP-23) ---------------------------------------------------------------------------
def _user_out(u: dict) -> dict:
    return {k: u[k] for k in ("id", "username", "role", "active", "created", "display_name", "email", "last_login",
                              "units", "totp_enabled", "passkeys")}


@app.get("/api/me")
def me(user: User = Depends(current_user)):
    out = _user_out(auth.get_user(_auth_con(), user.id))
    out["recovery_left"] = auth.recovery_left(_auth_con(), user.id)
    out["require_2fa"] = user.is_admin and appsettings.get(_auth_con(), "require_2fa_admin") == "1"
    out["version"] = __version__
    # SP-107: auf wie vielen Geräten angemeldet + Grenzen (Anzeige im Profil)
    out["sessions"] = auth.count_sessions(_auth_con(), user.id)
    out["session_idle_hours"] = settings.session_idle_hours
    out["session_hours"] = settings.session_hours
    return out


@app.get("/api/version")
def version(_user: User = Depends(current_user)):
    """App-Version (nur angemeldet – verrät Unbekannten nichts über den Softwarestand)."""
    return {"version": __version__}


class ProfileIn(BaseModel):
    display_name: str | None = None
    email: str | None = None


@app.patch("/api/me")
def update_me(body: ProfileIn, user: User = Depends(current_user)):
    try:
        auth.update_profile(_auth_con(), user.id, body.display_name, body.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _user_out(auth.get_user(_auth_con(), user.id))


class PasswordIn(BaseModel):
    old: str
    new: str


@app.post("/api/me/password")
@audited("me.password")
def change_my_password(body: PasswordIn, request: Request, user: User = Depends(current_user)):
    # Gleiches Fehl-Limit wie beim Login: sonst ließe sich mit gestohlener Session das Passwort raten
    key = user.username.lower()
    if LOGIN_USER.blocked(key):
        raise HTTPException(429, f"Zu viele Fehlversuche – bitte {settings.login_window_min:.0f} Minuten warten.")
    try:
        ok = auth.change_password(_auth_con(), user.id, body.old, body.new, request.cookies.get(auth.COOKIE))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if not ok:
        LOGIN_USER.hit(key)
        raise HTTPException(400, "Bisheriges Passwort ist falsch.")
    return {"ok": True}


@app.post("/api/me/logout-all")
@audited("me.logout_all")
def logout_everywhere(response: Response, user: User = Depends(current_user)):
    auth.logout_all(_auth_con(), user.id)
    response.delete_cookie(auth.COOKIE, path="/")
    return {"ok": True}


# --- Benutzerverwaltung (SP-23, nur Admin) -------------------------------------------------------
class NewUserIn(BaseModel):
    username: str
    role: str = "editor"
    display_name: str = ""
    email: str = ""
    units: list[str] = []
    password: str | None = None  # leer -> Zufallspasswort, wird EINMAL zurückgegeben


class UserPatchIn(BaseModel):
    role: str | None = None
    active: bool | None = None
    units: list[str] | None = None
    display_name: str | None = None
    email: str | None = None


def _new_password() -> str:
    return secrets.token_urlsafe(14)  # wie scripts/users.py: ~108 bit, ohne Sonderzeichen


@app.get("/api/units")
def list_units(_user: User = Depends(current_user)):
    """Alle Abteilungen/Wohnbereiche aus dem Verzeichnis (für Bereichs-Zuweisung und Filter)."""
    rows = _auth_con().execute("SELECT DISTINCT unit FROM persons WHERE unit != '' ORDER BY unit COLLATE NOCASE")
    return {"units": [r[0] for r in rows], "roles": auth.ROLE_LABEL}


@app.get("/api/admin/users")
def admin_list_users(_admin: User = Depends(require_admin)):
    return {"users": [_user_out(u) for u in auth.list_users(_auth_con())]}


@app.post("/api/admin/users")
@audited("user.create", lambda k, r: r["username"], lambda k, r: {"role": r["role"]})
def admin_create_user(body: NewUserIn, _admin: User = Depends(require_admin)):
    pw = body.password or _new_password()
    con = _auth_con()
    try:
        auth.check_email(body.email)  # vor dem Anlegen prüfen -> kein halb angelegtes Konto
        uid = auth.add_user(con, body.username.strip(), pw, body.role)
        auth.update_profile(con, uid, body.display_name, body.email)
        if body.units:
            auth.admin_update(con, uid, units=body.units)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Benutzername ist schon vergeben.") from exc
    out = _user_out(auth.get_user(con, uid))
    if not body.password:
        out["password"] = pw
    return out


@app.patch("/api/admin/users/{user_id}")
@audited("user.update", lambda k, r: r["username"], lambda k, r: k["body"].model_dump(exclude_none=True))
def admin_update_user(user_id: int, body: UserPatchIn, admin: User = Depends(require_admin)):
    con = _auth_con()
    if auth.get_user(con, user_id) is None:
        raise HTTPException(404)
    if user_id == admin.id and (body.active is False or (body.role and body.role != "admin")):
        raise HTTPException(400, "Eigenes Konto nicht sperren/herabstufen – das macht ein anderer Admin.")
    try:
        auth.admin_update(con, user_id, body.role, body.active, body.units)
        auth.update_profile(con, user_id, body.display_name, body.email)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _user_out(auth.get_user(con, user_id))


@app.post("/api/admin/users/{user_id}/password")
@audited("user.password_reset", "user_id")
def admin_reset_password(user_id: int, _admin: User = Depends(require_admin)):
    pw = _new_password()
    try:
        auth.reset_password(_auth_con(), user_id, pw)
    except KeyError as exc:
        raise HTTPException(404) from exc
    return {"password": pw}


@app.delete("/api/admin/users/{user_id}")
@audited("user.delete", "user_id")
def admin_delete_user(user_id: int, admin: User = Depends(require_admin)):
    if user_id == admin.id:
        raise HTTPException(400, "Eigenes Konto kann nicht gelöscht werden.")
    try:
        auth.delete_user_id(_auth_con(), user_id)
    except KeyError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True}


@app.get("/api/presets")
def presets(_user: User = Depends(current_user)):
    p = _presets()
    return {"default": _default_bg(), "enhance_available": ai_provider.available(_ai_cfg()),
            "presets": {k: v.get("label", k) for k, v in p.items()},
            "kinds": {k: v["type"] for k, v in p.items()}, "formats": list(render.FORMATS)}


@app.post("/api/process")
@audited("portrait.upload", lambda k, r: r["id"], lambda k, r: {"person": r.get("person"), "ki": r.get("ai_enhanced")})
async def process_upload(file: UploadFile = File(...), background: str | None = Form(None),
                         enhance: bool = Form(False), clothing: bool = Form(False), styles: str | None = Form(None),
                         person: str = Form(""), group: str = Form(""),
                         person_id: int | None = Form(None), first_name: str = Form(""), last_name: str = Form(""),
                         user: User = Depends(require_editor)):
    if UPLOADS.blocked(str(user.id)):
        raise HTTPException(429, f"Upload-Limit erreicht ({settings.process_per_hour}/Stunde).")
    UPLOADS.hit(str(user.id))
    data = await _read_upload(file)
    # Hintergrund nur noch für die KI-Veredelung relevant (sie braucht ein fertiges Bild); sonst Vorlage
    background = _check_bg(background)
    _cleanup_old_jobs()
    new_person = None
    if person_id is not None:  # aus dem Verzeichnis gewählt -> Name/Gruppe von dort
        rec = persons.get(_auth_con(), person_id)
        if rec is None or (not user.sees_all() and rec["unit"] not in user.units):
            raise HTTPException(400, "Unbekannte Person.")
        person, group = rec["name"], rec["group"]
    elif first_name.strip() or last_name.strip():
        # SP-62 (Ausnahme vom "Verzeichnis im Lead"): neue Person nur mit Vor-/Nachname; sie wird erst nach
        # erfolgreicher Verarbeitung angelegt (kein Karteileichen bei abgelehntem Foto), Nummer folgt später.
        try:
            new_person = persons._names("", first_name, last_name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        person, group = new_person[0], group or "mitarbeitende"
    if group and group not in invites.GROUPS:
        raise HTTPException(400, f"Gruppe muss eine von {invites.GROUPS} sein")
    # Q9 (2026-11-10): auch Bewohnende dürfen veredelt werden; Prompt je Gruppe aus den Einstellungen
    prompt = appsettings.get(_auth_con(), f"prompt_{group or 'mitarbeitende'}")
    # SP-79: welche Kleidungsstile (Komma-Liste). Ohne Angabe: alter Schalter ``clothing`` = erster Stil.
    known = [s["id"] for s in clothing_styles.load(_auth_con())]
    chosen = [x for x in (styles or "").split(",") if x] if styles is not None else (known[:1] if clothing else [])
    if bad := [x for x in chosen if x not in known]:
        raise HTTPException(400, f"Unbekannter Kleidungsstil: {bad[0]}")
    clothing = bool(chosen)
    if clothing:
        # SP-29/CLAUDE.md: generative Veränderung (Kleidung) nur auf ausdrücklichen Wunsch pro Foto, nur mit KI an,
        # gekennzeichnet in meta (ai_options) und Galerie. Gesicht/Identität/Hautton bleiben laut Prompt unverändert.
        # ADR-030: erst die normale Veredelung (unten), dann die Kleidungs-Version AUS der Veredelung
        if not enhance:
            raise HTTPException(400, "Kleidung vereinheitlichen geht nur zusammen mit der KI-Veredelung.")
    block = _blocking()
    studio_block = appsettings.get(_auth_con(), "q_studio_block") == "1"
    res = await _run_pipeline(data, background, enhance, prompt, _ai_cfg() if enhance else None,
                              enhance_if=(lambda w: not invites.blocking_warnings(w, block)) if studio_block else None)
    if studio_block and (bad := invites.blocking_warnings(res.meta["warnings"], block)):
        # SP-21: ablehnen mit Tipps statt nur warnen (Einstellung "auch im Studio ablehnen"); nichts gespeichert
        raise HTTPException(422, "Foto abgelehnt: " + " ".join(
            f"{w['text']} Tipp: {w.get('tip') or '-'}" for w in bad))
    job_id = uuid.uuid4().hex[:16]
    if res.meta.get("ai_usage"):  # SP-33: Token-Zähler
        ai_usage.record(_auth_con(), res.meta["ai_usage"], user.id, job_id, group)
    if new_person is not None:
        unit = user.units[0] if not user.sees_all() and user.units else ""  # SP-56: im eigenen Bereich sichtbar
        person_id = persons.create(_auth_con(), group=group, unit=unit, first_name=new_person[1], last_name=new_person[2])
        _audit("person.create", user, person, quelle="Aufnahme, Nummer folgt")
    meta = {"id": job_id, "filename": file.filename, "owner": user.id, "person": person.strip()[:100],
            "group": group, **res.meta}
    # ADR-030: zuerst immer die Veredelung speichern …
    _save_result(JOBS / job_id, res, meta, "ai", background, prompt)
    if clothing and "ai" in versions.present(JOBS / job_id):
        # … und nur wenn es sie gibt, daraus die Kleidungs-Versionen (je Stil ein weiterer KI-Aufruf)
        for sid in dict.fromkeys(chosen):
            await run_in_threadpool(_clothing_from_ai, job_id, background, user.id, group,
                                    clothing_styles.variant(sid))
    meta = versions.read_meta(JOBS / job_id)
    portraits.add(_auth_con(), job_id, user.id, meta, "studio", person, group, person_id)
    _person_changed(person_id, "portrait.approved", job_id)  # SP-43: Studio-Uploads sind sofort freigegeben
    meta["urls"] = _job_urls(job_id)
    meta["person_id"] = person_id
    return meta


# --- SP-30: Einladungslinks verwalten (angemeldet) ------------------------------------------
class InviteIn(BaseModel):
    person: str = ""                 # Altform: Name muss eindeutig im Verzeichnis stehen
    person_id: int | None = None     # SP-62: Person aus dem Verzeichnis (Normalfall)
    group: str = "mitarbeitende"
    background: str | None = None


def _invite_out(inv: invites.Invite) -> dict:
    out = inv.public()
    if inv.job_id and (JOBS / inv.job_id / "meta.json").exists():
        out["urls"] = _job_urls(inv.job_id)
    return out


@app.post("/api/invites")
@audited("invite.create", lambda k, r: r["person"])
def create_invite(body: InviteIn, request: Request, user: User = Depends(require_editor)):
    bg = _check_bg(body.background)  # nur noch informativ: Vorschau/Export nutzen den Standard (SP-31)
    con = _auth_con()
    # SP-62: Verzeichnis im Lead – eingeladen wird eine Person aus dem Verzeichnis
    if body.person_id is not None:
        rec = persons.get(con, body.person_id)
    else:
        hits = persons.find_by_name(con, body.person, body.group) if body.person.strip() else []
        if len(hits) > 1:
            raise HTTPException(400, "Name nicht eindeutig – bitte die Person im Verzeichnis wählen.")
        rec = hits[0] if hits else None
    if rec is None or (not user.sees_all() and rec["unit"] not in user.units):
        raise HTTPException(400, "Person nicht im Verzeichnis – bitte zuerst im Verzeichnis erfassen.")
    if rec["exit_date"] is not None:
        raise HTTPException(400, "Person ist ausgetreten.")
    try:
        token, inv = invites.create(con, user.id, rec["name"], rec["group"], bg, settings.invite_days,
                                    person_id=rec["id"])
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {**_invite_out(inv), "link": _invite_link(request, token)}


def _base_url(request: Request) -> str:
    """Externe Adresse aus den Einstellungen (Q5b, z. B. https://portrait.example.org), sonst die aufgerufene."""
    ext = (appsettings.get(_auth_con(), "external_url") or "").strip().rstrip("/")
    return (ext or str(request.base_url).rstrip("/")) + "/"


def _invite_link(request: Request, token: str) -> str:
    # Token im Fragment (#): wird vom Browser nie an den Server gesendet -> nicht in Access-Logs/Referer
    return f"{_base_url(request)}e#{token}"


@app.get("/api/invites")
def list_invites(user: User = Depends(current_user)):
    rows = invites.list_for(_auth_con(), None if user.is_admin else user.id)
    return {"invites": [_invite_out(i) for i in rows]}


@app.delete("/api/invites/{invite_id}")
@audited("invite.revoke", "invite_id")
def revoke_invite(invite_id: int, user: User = Depends(require_editor)):
    inv = invites.get(_auth_con(), invite_id)
    if inv is None or (inv.created_by != user.id and not user.is_admin):
        raise HTTPException(404)
    if not invites.revoke(_auth_con(), invite_id):
        raise HTTPException(409, "Einladung ist nicht mehr offen.")
    shutil.rmtree(INVITE_DRAFTS / str(invite_id), ignore_errors=True)
    return _invite_out(invites.get(_auth_con(), invite_id))


# --- SP-30: Einladungslink benutzen (OHNE Login, Token = Berechtigung) ------------------------
_GONE = {"used": "Dieser Link wurde bereits verwendet – das Foto ist abgegeben.",
         "revoked": "Dieser Link gilt nicht mehr – bitte den Link aus der neuesten Nachricht verwenden.",
         "expired": "Dieser Link ist abgelaufen."}


@dataclass
class _Guest:
    invite: invites.Invite
    draft: Path


def open_invite(request: Request, x_invite_token: str | None = Header(None)) -> _Guest:
    """Abhängigkeit: gültige, offene Einladung zum Token, sonst 404/410. Bremst Raten per IP-Limit."""
    ip = _ip(request)
    if INVITE_IP.blocked(ip):
        raise _perr(429, "rate", "Zu viele Anfragen – bitte später erneut versuchen.")
    INVITE_IP.hit(ip)
    inv = invites.by_token(_auth_con(), x_invite_token)
    if inv is None:
        raise _perr(404, "link_unknown", "Unbekannter Link – bitte den Link vollständig öffnen.")
    if inv.state != "open":
        raise _perr(410, inv.state, _GONE[inv.state])
    return _Guest(inv, INVITE_DRAFTS / str(inv.id))


@app.get("/api/invite")
def invite_info(g: _Guest = Depends(open_invite)):
    # SP-58b (b4): Sprache aus dem Verzeichnis = Startsprache der Seite (eigene Wahl im Browser geht vor)
    person = persons.get(_auth_con(), g.invite.person_id) if g.invite.person_id else None
    return {"person": g.invite.person, "lang": (person or {}).get("lang") or "",
            "group": g.invite.group, "expires": g.invite.expires,
            "has_draft": (g.draft / "meta.json").exists(), "consent_required": _consent_required(g.invite.group),
            "consent_text": _consent_text(g.invite.group)[1],
            "consent_texts": {lg: _consent_text(g.invite.group, lg)[1] for lg in CONSENT_LANGS},  # SP-58b
            "ai": ai_provider.available(_ai_cfg()),  # ADR-014: Hinweis auf KI-Bearbeitung anzeigen
            "org": appsettings.org_name(_auth_con()),  # SP-58a: wer einlädt
            "styling": [ln.strip() for ln in (appsettings.get(_auth_con(), "styling_hints") or "").splitlines()
                        if ln.strip() not in ("", "-")][:12]}  # SP-24 ("-" = keine)


# SP-27: Einwilligungstext mit Version – wird angezeigt UND so beim Portrait gespeichert (Nachweis, was zugestimmt wurde).
# Bei Textänderung die Version erhöhen; alte Nachweise behalten ihren damaligen Text.
CONSENT_VERSION = "2026-11-10"
CONSENT_TEXT = ("Ich bin einverstanden, dass dieses Foto von der Einrichtung als Portrait verwendet wird "
                "(z. B. Ausweis, Teamseite, Intranet).")
CONSENT_VERSION_USES = "2026-12-20"   # SP-86: Text mit konkreten Verwendungszwecken
# SP-58b: Übersetzungen derselben Fassung (gleiche Version). Gespeichert wird der Text in der Sprache, die die Person
# gesehen hat, plus Sprachcode – so bleibt der Nachweis genau das, was angezeigt wurde.
CONSENT_TEXTS = {
    "de": CONSENT_TEXT,
    "fr": "J’accepte que cette photo soit utilisée par l’institution comme portrait (p. ex. badge, page d’équipe, intranet).",
    "it": "Acconsento che questa foto venga utilizzata dall’istituzione come ritratto (p. es. badge, pagina del team, intranet).",
    "en": "I agree that this photo may be used by the organisation as a portrait (e.g. ID card, team page, intranet).",
}
CONSENT_USES_TEXTS = {
    "de": "Ich bin einverstanden, dass dieses Foto von der Einrichtung als Portrait verwendet wird, und zwar für: {uses}.",
    "fr": "J’accepte que cette photo soit utilisée par l’institution comme portrait, à savoir pour : {uses}.",
    "it": "Acconsento che questa foto venga utilizzata dall’istituzione come ritratto, e precisamente per: {uses}.",
    "en": "I agree that this photo may be used by the organisation as a portrait, namely for: {uses}.",
}
CONSENT_LANGS = tuple(CONSENT_TEXTS)


def _consent_text(group: str | None, lang: str = "de") -> tuple[str, str]:
    """SP-86: (Version, Text) der Einwilligung. Haben Anbindungen dieser Gruppe einen Verwendungszweck, nennt der Text
    genau diese Zwecke statt der allgemeinen Beispiele. Gespeichert wird beim Portrait derselbe Text (Nachweis).
    SP-58b: ``lang`` wählt die Übersetzung (unbekannt -> Deutsch); die Zwecke selbst stehen so, wie sie eingestellt sind."""
    lang = lang if lang in CONSENT_TEXTS else "de"
    uses = targets.uses(_auth_con(), group)
    if not uses:
        return CONSENT_VERSION, CONSENT_TEXTS[lang]
    return CONSENT_VERSION_USES, CONSENT_USES_TEXTS[lang].format(uses=", ".join(uses))


def _consent_required(group: str) -> bool:
    # Q9 (2026-11-10): Bewohnende – Nutzung zur Identifikation ist in den Verträgen geregelt
    return group != "bewohnende"


class InviteDeclineIn(BaseModel):
    avatar: str = ""  # SP-57: gewählter Standard-Avatar (f/m/n) oder leer


@app.post("/api/invite/decline")
def invite_decline(body: InviteDeclineIn | None = None, g: _Guest = Depends(open_invite)):
    """SP-45: Person möchte kein Foto. Link wird ungültig, Entwurf gelöscht, Person als "verzichtet" vermerkt
    (keine Erinnerungen mehr). Die Verwaltung sieht das im Verzeichnis und kann es rückgängig machen.
    SP-57: optional wählt die Person einen Standard-Avatar, der statt eines Fotos verwendet werden darf."""
    av = (body.avatar if body else "") or ""
    if av not in persons.AVATARS:
        raise HTTPException(422, "Unbekannter Avatar")
    con = _auth_con()
    shutil.rmtree(g.draft, ignore_errors=True)
    invites.revoke(con, g.invite.id)
    if g.invite.person_id is not None:
        try:
            persons.set_declined(con, g.invite.person_id, True, avatar=av)
        except KeyError:
            pass
        _person_changed(g.invite.person_id)  # SP-74: gewählten Avatar an die Anbindungen geben
    _audit("invite.declined", None, g.invite.person, username="(Einladungslink)")
    return {"ok": True}


@app.post("/api/invite/photo")
async def invite_photo(file: UploadFile = File(...), g: _Guest = Depends(open_invite)):
    if INVITE_TRIES.blocked(str(g.invite.id)):
        raise _perr(429, "too_many_photos", f"Zu viele Aufnahmen ({settings.invite_tries_per_hour}/Stunde) – bitte später.")
    INVITE_TRIES.hit(str(g.invite.id))
    data = await _read_upload(file)
    _cleanup_old_jobs()
    # ADR-014 (2026-11-11): Einladungsfotos IMMER mit KI veredeln, sofern die KI eingeschaltet ist –
    # aber erst, wenn die lokale Prüfung bestanden ist (keine Kosten für Fotos, die neu aufgenommen werden müssen).
    # An OpenAI gehen nur Bildpunkte + Gruppen-Prompt, kein Name (enhance_openai.safe_prompt).
    cfg = _ai_cfg()
    enh = ai_provider.available(cfg)
    bg = g.invite.background if g.invite.background in _presets() else _default_bg()
    prompt = appsettings.get(_auth_con(), f"prompt_{g.invite.group or 'mitarbeitende'}")
    block = _blocking()
    res = await _run_pipeline(data, bg, enh, prompt, cfg if enh else None,
                              enhance_if=lambda w: not invites.blocking_warnings(w, block))
    if res.meta.get("ai_usage"):  # SP-33: Token-Zähler (Entwurf: noch keine Portrait-ID)
        ai_usage.record(_auth_con(), res.meta["ai_usage"], None, None, g.invite.group)
    blocking = invites.blocking_warnings(res.meta["warnings"], block)
    shutil.rmtree(g.draft, ignore_errors=True)  # neuer Entwurf ersetzt den alten (Datensparsamkeit)
    meta = {**res.meta, "ok": not blocking}
    _save_result(g.draft, res, meta, "ai", bg, prompt)
    # KI-Hinweise (fehlgeschlagen/nicht verfügbar) sind Sache der Verwaltung, nicht der fotografierten Person
    shown = quality.rank([w for w in res.meta["warnings"] if not w.get("code", "").startswith("enhance_")])
    # SP-85: „primary“ = die eine Ursache, die die Seite mit Handlungsanweisung voranstellt (sonst None)
    return {"ok": not blocking, "warnings": shown, "blocking": blocking, "primary": blocking[0] if blocking else None}


@app.delete("/api/invite/photo")
def invite_discard(g: _Guest = Depends(open_invite)):
    """"Nein, neue Aufnahme": Entwurf sofort löschen (Datensparsamkeit). Der Link bleibt gültig."""
    shutil.rmtree(g.draft, ignore_errors=True)
    return {"ok": True}


@app.get("/api/invite/preview")
def invite_preview(g: _Guest = Depends(open_invite)):
    meta_p = g.draft / "meta.json"
    if not meta_p.exists():
        raise _perr(404, "no_photo", "Noch kein Foto aufgenommen.")
    data, mime = render.render(g.draft, _default_bg(), "4:5", "jpg", BACKGROUNDS, settings.eye_center_y,
                               width=800, preview=True)
    return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store"})


class ConfirmIn(BaseModel):
    consent: bool
    consent_by: str = "self"            # "self" | "representative" (Q9)
    representative: str | None = None   # Name der vertretungsberechtigten Person
    lang: str = "de"                    # SP-58b: Sprache, in der die Einwilligung angezeigt wurde


@app.post("/api/invite/confirm")
def invite_confirm(body: ConfirmIn, g: _Guest = Depends(open_invite)):
    meta_p = g.draft / "meta.json"
    if not meta_p.exists():
        raise _perr(409, "no_photo", "Bitte zuerst ein Foto aufnehmen.")
    meta = json.loads(meta_p.read_text())
    if not meta.get("ok"):
        raise _perr(409, "not_passed", "Das Foto hat die Prüfung nicht bestanden – bitte neu aufnehmen.")
    rep = " ".join((body.representative or "").split())[:100]
    lang = body.lang if body.lang in CONSENT_LANGS else "de"
    version, text = _consent_text(g.invite.group, lang)
    if _consent_required(g.invite.group):
        if not body.consent:
            raise _perr(400, "consent_missing", "Ohne Einwilligung kann das Foto nicht abgegeben werden.")
        if body.consent_by not in ("self", "representative"):
            raise HTTPException(400, "consent_by muss 'self' oder 'representative' sein.")
        if body.consent_by == "representative" and not rep:
            raise _perr(400, "rep_missing", "Bitte den Namen der vertretungsberechtigten Person angeben.")
        consent = {"given": True, "by": body.consent_by, "representative": rep or None, "at": time.time(),
                   "version": version, "text": text, "lang": lang}
    else:
        consent = {"given": True, "by": "contract", "at": time.time()}  # Q9: Vertrag mit der Einrichtung

    job_id = uuid.uuid4().hex[:16]
    # Erst den Link atomar verbrauchen – bei zwei gleichzeitigen Bestätigungen gewinnt genau eine
    if not invites.consume(_auth_con(), g.invite.id, job_id):
        raise _perr(410, "link_gone", "Dieser Link ist nicht mehr gültig.")
    meta.update({"id": job_id, "owner": g.invite.created_by, "filename": None,
                 "invite": {"id": g.invite.id, "person": g.invite.person, "group": g.invite.group,
                            "consent": consent}})
    meta_p.write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    JOBS.mkdir(parents=True, exist_ok=True)
    shutil.move(str(g.draft), str(JOBS / job_id))  # gleiche Partition -> rename, kein Kopieren
    for v in versions.present(JOBS / job_id):     # KI-Version freistellen (Hintergrund wechselbar)
        _queue_cutout(job_id, v)
    (JOBS / job_id).touch()  # Aufbewahrungsfrist ab Abgabe zählen
    pending = _approval_required(g.invite.group)
    _audit("invite.submitted", None, g.invite.person, username="(Einladungslink)", portrait=job_id)
    portraits.add(_auth_con(), job_id, g.invite.created_by, meta, "invite", g.invite.person, g.invite.group,
                  g.invite.person_id, status="pending" if pending else "approved")
    if g.invite.person_id is not None:  # SP-45: Foto abgegeben -> früherer Verzicht erledigt
        try:
            persons.set_declined(_auth_con(), g.invite.person_id, False)
        except KeyError:
            pass
    if "ai" in versions.present(JOBS / job_id):  # SP-79: im Bereich vorgewählte Kleidungsstile nachziehen
        _queue_clothing(job_id, _unit_variants(g.invite.person_id), g.invite.created_by, g.invite.group)
    return {"ok": True, "person": g.invite.person, "pending": pending}


def _approval_required(group: str) -> bool:
    """SP-38: Einladungsfotos dieser Gruppe brauchen eine Freigabe (Einstellung, Default an – Q12)."""
    return appsettings.get(_auth_con(), f"approval_{group or 'mitarbeitende'}") == "1"


@app.get("/api/jobs/{job_id}/{name}")
def job_file(job_id: str, name: str, user: User = Depends(current_user)):
    # Pfad-Traversal verhindern: nur hex-IDs und bekannte Dateinamen
    if not job_id.isalnum() or name not in ALLOWED_FILES:
        raise HTTPException(404)
    p = JOBS / job_id / name
    row = portraits.get(_auth_con(), job_id)
    if not p.exists() or row is None:
        raise HTTPException(404)
    # Besitz aus der DB, NICHT aus meta.json: SQLite vergibt IDs gelöschter Konten neu, die DB setzt den
    # Besitz beim Löschen auf NULL (ON DELETE SET NULL) -> ein neues Konto erbt keine fremden Bilder.
    # Fremde Jobs: 404 statt 403, damit niemand die Existenz von Job-IDs prüfen kann.
    if row["owner"] != user.id and not user.is_admin:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "private, no-store"})


# --- Galerie (SP-23) ---------------------------------------------------------------------------
def _portrait_out(p: dict) -> dict:
    p = {**p, "group": p.pop("grp"), "ai_enhanced": bool(p["ai_enhanced"]), "urls": _job_urls(p["id"])}
    if p.get("adjusted"):  # SP-46: Editor startet mit der gespeicherten Nachjustierung
        p["adjust"] = render.load_adjust(JOBS / p["id"])
    p.pop("preview_file", None)
    return p


def _vis(user: User) -> tuple[int, list[str]] | None:
    """SP-42: Sichtbarkeitsfilter für Listen – None = alles (Admin oder Konto ohne Bereiche)."""
    return None if user.sees_all() else (user.id, list(user.units))


def _can_see(user: User, p: dict) -> bool:
    if user.sees_all() or p["owner"] == user.id:
        return True
    person = persons.get(_auth_con(), p["person_id"]) if p.get("person_id") else None
    return bool(person and person["unit"] in user.units)


def _own_portrait(pid: str, user: User) -> dict:
    """Portrait, das die Person sehen darf – sonst 404 (Existenz fremder IDs nicht verraten)."""
    p = portraits.get(_auth_con(), pid) if pid.isalnum() else None
    if p is None or not _can_see(user, p):
        raise HTTPException(404)
    return p


@app.get("/api/portraits")
def list_portraits(group: str | None = None, q: str | None = None, source: str | None = None,
                   mine: bool = False, new: bool = False, status: str | None = None, person_id: int | None = None,
                   user: User = Depends(current_user)):
    owner = user.id if mine else None
    rows = portraits.search(_auth_con(), owner, group or None, (q or "").strip() or None, source or None,
                            only_new=new, status=status or None, visible=_vis(user), person_id=person_id)
    # v1.7: Nummer + Vor-/Nachname aus dem Verzeichnis (Anzeige/Sortierung in der Galerie)
    dir_ = {r[0]: r[1:] for r in _auth_con().execute(
        "SELECT id, external_id, first_name, last_name FROM persons").fetchall()}
    # Gallery shows ALL photos of a person, labelled aktuell/pendent/alt plus the clothing version label
    states = portraits.version_states(_auth_con())
    labels = clothing_styles.labels(_auth_con())
    out = []
    for p in rows:
        d = _portrait_out(p)
        d["version"] = states.get(p["id"], "aktuell")
        number, first, last = dir_.get(p.get("person_id"), (None, None, None))
        d["number"], d["first_name"], d["last_name"] = number or "", first or "", last or ""
        meta = versions.read_meta(JOBS / p["id"])
        d["clothing"] = versions.clothing_labels(meta, labels)          # SP-79: alle Kleidungsstile des Bildes
        d["clothing_label"] = " · ".join(c["label"] for c in d["clothing"]) or None
        d["variants"] = versions.present(JOBS / p["id"])
        out.append(d)
    return {"portraits": out}


@app.post("/api/portraits/{pid}/current")
@audited("portrait.set_current", "pid")
def set_current_portrait(pid: str, user: User = Depends(require_editor)):
    """v1.7 (2026-12-14): ein älteres Bild der Person manuell auf „aktuell“ setzen. Gilt überall, wo das
    aktuelle Bild zählt (Galerie-Label, Verzeichnis, Anbindungen/öffentliche URL, Druck), bis ein neueres dazukommt."""
    p = _own_portrait(pid, user)
    if p.get("status") != "approved":
        raise HTTPException(409, "Nur freigegebene Bilder können aktuell sein.")
    portraits.set_current(_auth_con(), pid)
    _person_changed(p.get("person_id"), None, pid)  # Anbindungen erfahren vom neuen aktuellen Bild
    return {"ok": True}


class PortraitPatchIn(BaseModel):
    person: str | None = None
    group: str | None = None


@app.patch("/api/portraits/{pid}")
@audited("portrait.update", "pid", lambda k, r: k["body"].model_dump(exclude_none=True))
def update_portrait(pid: str, body: PortraitPatchIn, user: User = Depends(require_editor)):
    _own_portrait(pid, user)
    if body.group not in (None, "", *invites.GROUPS):
        raise HTTPException(400, f"Gruppe muss eine von {invites.GROUPS} sein")
    portraits.update(_auth_con(), pid, body.person, body.group)
    return _portrait_out(portraits.get(_auth_con(), pid))


@app.delete("/api/portraits/{pid}")
@audited("portrait.delete", "pid")
def delete_portrait(pid: str, user: User = Depends(require_editor)):
    p = _own_portrait(pid, user)
    _remove_portrait(pid)
    _person_changed(p.get("person_id"), "portrait.removed", pid)
    return {"ok": True}


def _remove_portrait(pid: str) -> None:
    shutil.rmtree(JOBS / pid, ignore_errors=True)
    shutil.rmtree(CACHE / pid, ignore_errors=True)
    portraits.delete(_auth_con(), pid)


# --- SP-65: Master + Versionen, KI-Versionen neu erzeugen (ADR-027) -------------------------------------------
REGEN_JOBS: dict[str, dict] = {}       # Auftrags-ID -> Fortschritt (prozesslokal)
REGEN_OWNER: dict[str, int] = {}       # Auftrags-ID -> Benutzer-ID (wer den Status sehen darf)
_REGEN_LOCK = threading.Lock()         # höchstens EIN Auftrag gleichzeitig (Kosten, Reihenfolge)


def _check_variant(v: str) -> str:
    if v not in ("", "master") and not render.is_variant(v):
        raise HTTPException(400, "Version muss ai, clothing[-stil] oder master sein.")
    return v


def _clothing_request(variant: str = "clothing") -> tuple[str, str, list[bytes] | None] | None:
    """SP-76/SP-79: (Stand für „veraltet“, Text an die KI, Vorgabebilder|None) des Stils zur Variante;
    None, wenn der Stil inzwischen gelöscht wurde."""
    style = clothing_styles.get(_auth_con(), clothing_styles.style_of(variant) or "")
    return clothing_styles.request(style, CLOTHING_REFS) if style else None


def _ai_prompt(group: str, variant: str = "ai") -> str:
    """Veredelung: Prompt der Gruppe. Kleidung (ADR-030): nur die Kleidungsvorgabe des Stils – das Bild ist schon
    veredelt. Bei Vorgabebildern (SP-76) der Stand inkl. Fingerabdruck (für die Veraltet-Prüfung)."""
    if versions.is_clothing(variant):
        req = _clothing_request(variant)
        return req[0] if req else "(Stil gelöscht)"
    return appsettings.get(_auth_con(), f"prompt_{group or 'mitarbeitende'}")


def _ai_call(group: str, variant: str = "ai") -> dict:
    """Argumente für versions.regenerate: prompt (Stand), send_prompt, refs."""
    if versions.is_clothing(variant):
        req = _clothing_request(variant)
        if req is None:
            raise ValueError("Dieser Kleidungsstil wurde in den Einstellungen gelöscht.")
        basis, text, refs = req
        return {"prompt": basis, "send_prompt": text, "refs": refs}
    return {"prompt": _ai_prompt(group, "ai")}


def _ai_state(p: dict, variant: str) -> dict | None:
    cur = versions.basis(_default_bg(), _ai_prompt(p["grp"], variant))
    return versions.state(JOBS / p["id"], variant, cur)


@app.get("/api/portraits/{pid}/versions")
def portrait_versions(pid: str, user: User = Depends(current_user)):
    """Master + Versionen eines Portraits: KI-Versionen (Veredelung, Kleidung) mit Status, Ausgabeprofile als
    abgeleitete Versionen (die nutzen die Standard-Version, ADR-028)."""
    p = _own_portrait(pid, user)
    img = f"/api/portraits/{pid}/image"
    out_presets = [{"id": x["id"], "name": x["name"], "preview": f"{img}?preset={x['id']}&w=400",
                    "download": f"{img}?preset={x['id']}&dl=true"}
                   for x in output_presets.list_all(_auth_con())]
    labels = clothing_styles.labels(_auth_con())
    var = {}
    # SP-79: Veredelung, jeder eingestellte Kleidungsstil (auch ohne Version -> „erzeugen“) und vorhandene
    # Versionen gelöschter Stile (nur noch entfernbar)
    for v in dict.fromkeys(["ai", *labels, *versions.present(JOBS / pid)]):
        st = _ai_state(p, v)
        if st is not None:
            st["url"] = f"{img}?w=600&v={v}"
            if versions.is_clothing(v):
                st["label"] = st["label"] or labels.get(v) or "Kleidung"
        var[v] = st
    styles = [{"variant": v, "label": lab, "deleted": False} for v, lab in labels.items()]
    styles += [{"variant": v, "label": (var[v] or {}).get("label") or v, "deleted": True}
               for v in var if versions.is_clothing(v) and v not in labels]
    return {"master": {"url": f"{img}?w=600&v=master", "background": _default_bg()},
            "variants": var, "styles": styles, "ai_available": ai_provider.available(_ai_cfg()),
            "clothing_label": labels.get("clothing") or next(iter(labels.values()), "Kleidung"),
            "presets": out_presets}


@app.post("/api/portraits/{pid}/ai/remove")
@audited("portrait.ai_remove", "pid", lambda k, r: {"version": k["variant"]})
def portrait_ai_remove(pid: str, variant: str = "ai", user: User = Depends(require_editor)):
    p = _own_portrait(pid, user)
    if not render.is_variant(variant):
        raise HTTPException(400, "Version muss ai oder clothing[-stil] sein.")
    versions.remove(JOBS / pid, variant)
    portraits.set_ai(_auth_con(), pid, bool(versions.present(JOBS / pid)))
    shutil.rmtree(CACHE / pid, ignore_errors=True)
    if p.get("status") == "approved":
        _person_changed(p.get("person_id"), None, pid)
    return {"ok": True}


class RegenIn(BaseModel):
    scope: str = "selected"            # selected | outdated | all  (outdated/all: nur vorhandene KI-Versionen)
    ids: list[str] = []
    variant: str | None = None         # ai | clothing[-stil]; None = vorhandene Versionen (ohne: Veredelung)


def _regen_targets(body: RegenIn, user: User) -> list[tuple[dict, str]]:
    """(Portrait, Variante)-Paare. Kleidungswechsel NEU nur für EIN Bild (ADR-022); bestehende Kleidungs-Versionen
    werden bei Sammelaufträgen mit erneuert."""
    if body.scope not in ("selected", "outdated", "all"):
        raise HTTPException(400, "scope muss selected, outdated oder all sein.")
    if body.scope != "selected" and not user.is_admin:
        raise HTTPException(403, "Sammel-Neuerzeugung nur für Admins.")
    if body.variant is not None and not render.is_variant(body.variant):
        raise HTTPException(400, "Version muss ai oder clothing[-stil] sein.")
    if body.variant is not None and body.scope != "selected":
        raise HTTPException(400, "Eine bestimmte Version kann nur für ausgewählte Bilder gewählt werden.")
    clothing = body.variant is not None and versions.is_clothing(body.variant)
    if clothing and len(body.ids) != 1:
        raise HTTPException(400, "Kleidungswechsel kann nur für ein einzelnes Bild gewählt werden.")
    if clothing and _clothing_request(body.variant) is None:
        raise HTTPException(400, "Dieser Kleidungsstil existiert nicht (mehr).")
    if clothing and "ai" not in versions.present(JOBS / _own_portrait(body.ids[0], user)["id"]):
        raise HTTPException(409, versions.NEEDS_AI)
    con = _auth_con()
    if body.scope == "selected":
        if not body.ids or len(body.ids) > 500:
            raise HTTPException(400, "Bitte 1 bis 500 Bilder wählen.")
        rows = [_own_portrait(i, user) for i in dict.fromkeys(body.ids)]
        pairs = [(p, v) for p in rows for v in ([body.variant] if body.variant else versions.present(JOBS / p["id"]) or ["ai"])]
    else:
        rows = portraits.search(con, None, limit=10**6, visible=_vis(user))
        pairs = [(p, v) for p in rows for v in versions.present(JOBS / p["id"])]
        if body.scope == "outdated":
            out = {(p["id"], v) for p, v in pairs if (_ai_state(p, v) or {}).get("outdated")}
            # ADR-030: wird die Veredelung erneuert, ist danach auch die Kleidungs-Version veraltet -> gleich mit
            out |= {(p["id"], v) for p, v in pairs if versions.is_clothing(v) and (p["id"], "ai") in out}
            pairs = [(p, v) for p, v in pairs if (p["id"], v) in out]  # Reihenfolge bleibt: ai vor clothing
    exited = persons.exited_ids(con)
    return [(p, v) for p, v in pairs if p.get("person_id") not in exited]


@app.get("/api/versions/regenerate/preview")
def regen_preview(scope: str = "outdated", user: User = Depends(require_editor)):
    """Wie viele KI-Aufrufe eine Sammel-Neuerzeugung auslösen würde (+ Ø Tokens je Aufruf bisher)."""
    pairs = _regen_targets(RegenIn(scope=scope, ids=[]), user) if scope != "selected" else []
    tot = ai_usage.summary(_auth_con(), recent=0)["total"]
    avg = round(tot["total_tokens"] / tot["calls"]) if tot["calls"] else None
    return {"count": len(pairs), "images": len({p["id"] for p, _ in pairs}),
            "by_variant": {v: sum(1 for _, x in pairs if x == v) for v in dict.fromkeys(x for _, x in pairs)},
            "avg_tokens": avg, "ai_available": ai_provider.available(_ai_cfg())}


@app.post("/api/versions/regenerate")
@audited("versions.regenerate", lambda k, r: k["body"].scope, lambda k, r: {"aufrufe": r["total"]})
def regen_start(body: RegenIn, user: User = Depends(require_editor)):
    cfg = _ai_cfg()
    if not ai_provider.available(cfg):
        raise HTTPException(400, "Die Bild-KI ist nicht eingeschaltet (Einstellungen → KI).")
    todo = _regen_targets(body, user)
    if _REGEN_LOCK.locked():
        raise HTTPException(409, "Es läuft bereits eine Neu-Erzeugung – bitte warten.")
    job = uuid.uuid4().hex[:12]
    REGEN_JOBS[job] = {"job": job, "total": len(todo), "done": 0, "ok": 0, "running": True, "results": []}
    REGEN_OWNER[job] = user.id   # SP-97: Ergebnisse (mit Personennamen) nur für Auftraggeber/Admins
    threading.Thread(target=_run_regen, args=(job, todo, cfg, user.id), daemon=True).start()
    return REGEN_JOBS[job]


def _run_regen(job: str, todo: list[tuple[dict, str]], cfg, user_id: int) -> None:
    st = REGEN_JOBS[job]
    with _REGEN_LOCK:
        try:
            bg = _default_bg()
            con = _auth_con()
            labels = clothing_styles.labels(con)
            for p, variant in todo:
                d = JOBS / p["id"]
                try:
                    usage = versions.regenerate(d, variant, bg, BACKGROUNDS, cfg, label=labels.get(variant, ""),
                                                **_ai_call(p["grp"], variant))
                except (OSError, ValueError) as exc:
                    usage = {"ok": False, "error": str(exc), "model": cfg.openai_image_model, "local": True}
                if not usage.get("local"):
                    ai_usage.record(con, usage, user_id, p["id"], p["grp"])
                if usage.get("ok"):
                    _make_cutout(p["id"], variant)   # gleich hier: Hintergrund ist sofort wechselbar
                    portraits.set_ai(con, p["id"], True)
                    shutil.rmtree(CACHE / p["id"], ignore_errors=True)
                    if p.get("status") == "approved":
                        _person_changed(p.get("person_id"), None, p["id"])
                    st["ok"] += 1
                st["results"].append({"id": p["id"], "person": p["person"], "variant": variant,
                                      "ok": bool(usage.get("ok")), "error": usage.get("error")})
                st["done"] += 1
        finally:
            st["running"] = False


@app.get("/api/versions/regenerate/{job}")
def regen_status(job: str, user: User = Depends(require_editor)):
    st = REGEN_JOBS.get(job)
    if st is None or not (user.is_admin or REGEN_OWNER.get(job) == user.id):
        raise HTTPException(404)
    return st


# --- Übersicht (SP-39) ---------------------------------------------------------------------------------
@app.get("/api/stats")
def stats(user: User = Depends(current_user)):
    """Kennzahlen für die Startseite: Abdeckung je Gruppe und Bereich, offene Arbeit, anstehende Löschungen.
    Abdeckung = aktive Personen mit freigegebenem Portrait / aktive Personen."""
    con = _auth_con()
    now = time.time()
    rows = persons.search(con, units=None if user.sees_all() else user.units)
    due = reminders.due_person_ids(con, now)
    limits = {g: stale.months_for(con, g) for g in persons.GROUPS}
    active = [p for p in rows if not p["exit_date"]]

    def summarize(ps: list[dict]) -> dict:
        return {"total": len(ps), "with_photo": sum(1 for p in ps if p["latest_approved"]),
                "open_invites": sum(1 for p in ps if p["open_invites"]),
                "stale": sum(1 for p in ps if stale.is_stale(p, now, limits.get(p["group"], 0))),
                "reminder_due": sum(1 for p in ps if p["id"] in due),
                "declined": sum(1 for p in ps if p["declined"] and not p["latest_approved"])}  # SP-45
    groups = {g: summarize([p for p in active if p["group"] == g]) for g in persons.GROUPS}
    units: dict[tuple[str, str], list[dict]] = {}
    for p in active:
        units.setdefault((p["group"], p["unit"] or ""), []).append(p)
    by_unit = [{"group": g, "unit": u, **summarize(ps)} for (g, u), ps in sorted(units.items())]
    exits = sorted(({"id": p["id"], "name": p["name"], "group": p["group"], "delete_after": p["delete_after"]}
                    for p in rows if p["exit_date"]), key=lambda x: x["delete_after"] or 0)
    out = {"groups": groups, "by_unit": by_unit, "exits": exits[:50], "exited": len(exits),
           "no_number": sum(1 for p in active if not p["external_id"]),  # SP-62: bei der Aufnahme angelegt
           "pending": portraits.count_pending(con, None, _vis(user)),
           "portraits_total": len(portraits.search(con, None, limit=10**6, visible=_vis(user))),
           "new_unexported": len(portraits.search(con, None, limit=10**6, only_new=True, status="approved",
                                                   visible=_vis(user)))}
    if user.is_admin:
        out["ai_month"] = ai_usage.summary(con, recent=0)["month"]
    return out


# --- Freigabe (SP-38) ----------------------------------------------------------------------------------
@app.get("/api/portraits/pending-count")
def pending_count(user: User = Depends(current_user)):
    return {"pending": portraits.count_pending(_auth_con(), None, _vis(user))}


@app.post("/api/portraits/{pid}/approve")
@audited("portrait.approve", "pid")
def approve_portrait(pid: str, user: User = Depends(require_editor)):
    p = _own_portrait(pid, user)
    if p["status"] != "pending":
        raise HTTPException(409, "Dieses Portrait wartet nicht auf Freigabe.")
    portraits.set_status(_auth_con(), pid, "approved", user.id)
    _person_changed(p.get("person_id"), "portrait.approved", pid)
    return _portrait_out(portraits.get(_auth_con(), pid))


class RejectIn(BaseModel):
    reason: str
    notify: bool = True   # neuen Link per Mail senden (falls E-Mail bekannt), sonst Link/WhatsApp zurückgeben


@app.post("/api/portraits/{pid}/reject")
@audited("portrait.reject", "pid", lambda k, r: {"grund": k["body"].reason[:200], "mail": r.get("mail")})
def reject_portrait(pid: str, body: RejectIn, request: Request, user: User = Depends(require_editor)):
    """Ablehnen: Bild löschen, neuen Einladungslink erzeugen (alte offene der Person zurückziehen) und – wenn
    möglich – mit Begründung per Mail senden. Ohne E-Mail: Link + WhatsApp-Link für den manuellen Versand."""
    from urllib.parse import quote
    con = _auth_con()
    p = _own_portrait(pid, user)
    if p["status"] != "pending":
        raise HTTPException(409, "Dieses Portrait wartet nicht auf Freigabe.")
    reason = " ".join(body.reason.split())[:300]
    if not reason:
        raise HTTPException(400, "Bitte einen Grund angeben.")
    person = persons.get(con, p["person_id"]) if p.get("person_id") else None
    name, group = (person or {}).get("name") or p["person"], (person or {}).get("group") or p["grp"] or "mitarbeitende"
    _remove_portrait(pid)
    if person:
        invites.revoke_open_for_person_id(con, person["id"])
    token, inv = invites.create(con, p["owner"] or user.id, name or "Unbekannt", group, _default_bg(),
                                settings.invite_days, person["id"] if person else None)
    link = _invite_link(request, token)
    values = {"name": name, "link": link, "grund": reason,
              "gueltig_bis": time.strftime("%d.%m.%Y", time.localtime(inv.expires))}
    out = {"ok": True, "link": link, "mail": None}
    if body.notify and person and person["email"] and mailer.configured(con):
        try:
            msg = (name, person["email"], _fill(appsettings.message(con, "reject_subject", person["lang"]), values),
                   _fill(appsettings.message(con, "reject_body", person["lang"]), values))
            res = mailer.send(con, settings.secret_key, [msg])
            out["mail"] = res.get(person["email"], "Fehler")
        except mailer.MailError as exc:
            out["mail"] = str(exc)
        if out["mail"] == "ok":
            persons.mark_invited(con, person["id"], "mail")
    if person and person["phone"]:
        text = _fill(appsettings.message(con, "reject_whatsapp", person["lang"]), values)
        out["whatsapp_url"] = f"https://wa.me/{persons.whatsapp_number(person['phone'])}?text={quote(text)}"
    return out


class ExitIn(BaseModel):
    person: str = ""
    person_id: int | None = None


@app.post("/api/portraits/person-delete")
@app.post("/api/portraits/exit", include_in_schema=False)  # alter Pfad (bis v1.27), gleiche Wirkung
@audited("portraits.delete_person", lambda k, r: k["body"].person or k["body"].person_id, lambda k, r: r)
def person_delete_portraits(body: ExitIn, user: User = Depends(require_editor)):
    """Galerie: alle (sichtbaren) Portraits einer Person sofort löschen – Zuordnung über Verzeichnis-ID oder Namen.
    Q28 (2026-12-26): unabhängig vom Status der Person. Austritt wird nur im Verzeichnis vermerkt (Nachfrist,
    Admin kann sofort löschen); hier bleiben Person und offene Einladungslinks unverändert – z. B. für ein neues Foto."""
    owner = None if user.sees_all() else user.id
    con = _auth_con()
    ids = portraits.ids_of_person(con, owner, body.person, body.person_id)
    if not ids:
        raise HTTPException(404, "Keine Portraits mit diesem Namen gefunden.")
    affected = {portraits.get(con, pid)["person_id"] for pid in ids} - {None}
    for pid in ids:
        _remove_portrait(pid)
    for person_id in affected:
        _person_changed(person_id, "portrait.removed")
    return {"deleted": len(ids)}


# --- Personenverzeichnis (SP-32) ---------------------------------------------------------------------
# Lesen + Einladen: alle Angemeldeten (sie fotografieren/laden ein). Anlegen/Ändern/Import/Austritt: nur Admin.
class PersonIn(BaseModel):
    name: str | None = None          # Altform "Vorname Nachname" (wird aufgeteilt); neu: first_name/last_name
    first_name: str | None = None
    last_name: str | None = None
    group: str | None = None
    external_id: str | None = None
    unit: str | None = None
    email: str | None = None
    phone: str | None = None
    lang: str | None = None          # SP-58b: Sprache für Nachrichten ("" = Standard)


def _person_out(p: dict) -> dict:
    if p.get("latest_portrait"):
        p["thumb"] = f"/api/portraits/{p['latest_portrait']}/image?w=200"
    p["whatsapp"] = bool(p["phone"])
    return p


@app.get("/api/persons")
def list_persons(q: str | None = None, group: str | None = None, user: User = Depends(current_user)):
    rows = persons.search(_auth_con(), (q or "").strip() or None, group or None,
                          units=None if user.sees_all() else user.units)
    con = _auth_con()
    due = reminders.due_person_ids(con)  # SP-37: fällige Erinnerungen ohne E-Mail (WhatsApp nachfassen)
    limits = {g: stale.months_for(con, g) for g in persons.GROUPS}  # SP-41
    now = time.time()
    return {"persons": [{**_person_out(p), "reminder_due": p["id"] in due,
                         "stale": stale.is_stale(p, now, limits.get(p["group"], 0))} for p in rows]}


@app.post("/api/persons")
@audited("person.create", lambda k, r: r["name"])
def create_person(body: PersonIn, _admin: User = Depends(require_admin)):
    try:
        # SP-62: Erfassung im Verzeichnis -> Nummer ist Pflicht (Schlüssel)
        pid = persons.create(_auth_con(), body.name or "", body.group or "mitarbeitende", body.external_id or "",
                             body.unit or "", body.email or "", body.phone or "", body.first_name or "",
                             body.last_name or "", require_number=True, lang=body.lang or "")
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Personalnummer ist schon vergeben.") from exc
    persons.link_portraits_by_name(_auth_con())
    return persons.get(_auth_con(), pid)


@app.patch("/api/persons/{pid}")
@audited("person.update", lambda k, r: r["name"], lambda k, r: {"felder": sorted(k["body"].model_dump(exclude_none=True))})
def update_person(pid: int, body: PersonIn, _admin: User = Depends(require_admin)):
    try:
        persons.update(_auth_con(), pid, **body.model_dump())
        _person_changed(pid)  # Name/Bereich/Gruppe -> Dateiname/Ziel kann sich ändern
    except KeyError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Personalnummer ist schon vergeben.") from exc
    return persons.get(_auth_con(), pid)


@app.delete("/api/persons/{pid}")
@audited("person.delete", "pid", lambda k, r: r)
def delete_person(pid: int, _admin: User = Depends(require_admin)):
    """Austritt (Q10): Person, alle ihre Portraits und offenen Links löschen."""
    if persons.get(_auth_con(), pid) is None:
        raise HTTPException(404)
    return _delete_person(pid)


def _delete_person(pid: int) -> dict:
    """Person endgültig löschen: alle Portraits (Dateien + Cache), offene Links, Eintrag."""
    con = _auth_con()
    before = persons.get(con, pid)
    ids = portraits.ids_of_person(con, None, "", pid)
    for port in ids:
        _remove_portrait(port)
    revoked = invites.revoke_open_for_person_id(con, pid)
    persons.delete(con, pid)
    _person_changed(pid, "person.deleted", person=before)  # Dateien in Zielen entfernen (export_files bleibt bis dahin)
    return {"deleted_portraits": len(ids), "invites_revoked": revoked}


class ExitPersonsIn(BaseModel):
    ids: list[int]
    date: str | None = None      # YYYY-MM-DD, Standard heute
    immediate: bool = False      # sofort endgültig löschen statt Nachfrist


@app.post("/api/persons/exit")
@audited("person.exit", lambda k, r: ",".join(map(str, k["body"].ids))[:200],
         lambda k, r: {"anzahl": r["done"], "sofort": k["body"].immediate, "datum": k["body"].date})
def exit_persons(body: ExitPersonsIn, _admin: User = Depends(require_admin)):
    """SP-40: Austritt setzen (Löschung nach Nachfrist durch den Scheduler) oder sofort löschen.
    Offene Links werden sofort zurückgezogen; Ausgetretene werden nicht mehr eingeladen/erinnert/exportiert."""
    from datetime import datetime
    con = _auth_con()
    try:
        ts = datetime.strptime(body.date, "%Y-%m-%d").timestamp() if body.date else time.time()
    except ValueError as exc:
        raise HTTPException(400, "Datum bitte als JJJJ-MM-TT.") from exc
    grace = float(appsettings.get(con, "exit_grace_days") or 30)
    done = 0
    for pid in dict.fromkeys(body.ids):
        if persons.get(con, pid) is None:
            continue
        if body.immediate:
            _delete_person(pid)
        else:
            persons.set_exit(con, pid, ts, grace)
            invites.revoke_open_for_person_id(con, pid)
            _person_changed(pid, "person.exited")
        done += 1
    return {"done": done, "delete_after": None if body.immediate else ts + grace * 86400}


class DeclinedIn(BaseModel):
    declined: bool
    avatar: str | None = None  # SP-57: f/m/n/'' (None = unverändert)


@app.post("/api/persons/{pid}/declined")
@audited("person.declined", lambda k, r: r["name"], lambda k, r: {"verzichtet": k["body"].declined, "avatar": r["avatar"]})
def set_person_declined(pid: int, body: DeclinedIn, user: User = Depends(require_editor)):
    """SP-45: "Kein Foto" vermerken (z. B. mündlich mitgeteilt) oder aufheben. Beim Vermerken werden offene
    Einladungslinks der Person ungültig (keine Erinnerungen mehr); beim Aufheben bleibt alles, wie es ist."""
    con = _auth_con()
    p = persons.get(con, pid)
    if p is None or not (user.sees_all() or p["unit"] in user.units):
        raise HTTPException(404)
    try:
        persons.set_declined(con, pid, body.declined, avatar=body.avatar)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if body.declined:
        invites.revoke_open_for_person_id(con, pid)  # konsequent: keine offene Einladung mehr
    _person_changed(pid)  # SP-74: Avatar in Anbindungen übertragen bzw. entfernen
    return persons.get(con, pid)


# --- SP-57: Standard-Avatar ------------------------------------------------------------------------------------------
def _avatar_render(kind: str, bg: str, fmt: str, img_type: str, out_width: int | None = None, dpi: int | None = None,
                   quality: int | None = None) -> bytes:
    """SP-74: Avatar wie ein Portrait im Ausgabeprofil (Anbindungen, öffentliche URL, Druckbogen)."""
    return avatar.render(kind, bg, fmt, img_type, settings.backgrounds_dir, settings.output_width,
                         settings.output_height, settings.eye_center_y, settings.eye_distance,
                         out_width=out_width, dpi=dpi, quality=quality)[0]


def _avatar_bytes(kind: str, bg: str | None, fmt: str, img_type: str, width: int | None) -> Response:
    bg = bg or _default_bg()
    if bg not in _presets():
        raise HTTPException(422, "Unbekannter Hintergrund")
    try:
        data, mime = avatar.render(kind, bg, fmt, img_type, settings.backgrounds_dir, settings.output_width,
                                   settings.output_height, settings.eye_center_y, settings.eye_distance, width=width)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return Response(data, media_type=mime, headers={"Cache-Control": "private, max-age=300"})


@app.get("/api/avatar/{kind}")
def avatar_preview(kind: str, bg: str | None = None, width: int | None = Query(None, ge=32, le=600)):
    """Vorschau eines Standard-Avatars (ohne Personendaten) – auch für die Einladungsseite ohne Login."""
    if kind not in avatar.KINDS:
        raise HTTPException(404)
    return _avatar_bytes(kind, bg, "4:5", "jpg", width or 240)


@app.get("/api/persons/{pid}/avatar")
def person_avatar(pid: int, bg: str | None = None, fmt: str = "4:5", type: str = "jpg",
                  width: int | None = Query(None, ge=32, le=4000), user: User = Depends(current_user)):
    """Avatar einer Person (nur wenn sie auf ein Foto verzichtet und einen Avatar gewählt hat), wie ein Portrait
    in Format/Hintergrund wählbar. Dateiname mit „avatar“, damit er nirgends für ein Foto gehalten wird."""
    p = persons.get(_auth_con(), pid)
    if p is None or not (user.sees_all() or p["unit"] in user.units) or not (p["declined"] and p["avatar"]):
        raise HTTPException(404)
    r = _avatar_bytes(p["avatar"], bg, fmt, type, width)
    ext = "jpg" if type == "jpg" else "png"
    r.headers["Content-Disposition"] = f'inline; filename="avatar-{pid}.{ext}"'
    return r


@app.post("/api/persons/{pid}/exit/undo")
@audited("person.exit_undo", lambda k, r: r["name"])
def undo_exit_person(pid: int, _admin: User = Depends(require_admin)):
    try:
        persons.undo_exit(_auth_con(), pid)
    except KeyError as exc:
        raise HTTPException(404) from exc
    _person_changed(pid)
    return persons.get(_auth_con(), pid)


# --- SP-47: Bestandsfotos aus ZIP importieren ------------------------------------------------------------
IMPORT_DIR = settings.data_dir / "tmp"          # ZIP liegt nur während des Auftrags hier (nicht im RAM)
IMPORT_JOBS: dict[str, dict] = {}                # Auftrags-ID -> Fortschritt (prozesslokal, wie die Rate-Limits)
_IMPORT_LOCK = threading.Lock()                  # höchstens EIN Import gleichzeitig (8-GB-Grenze, ADR-015)


async def _save_zip(file: UploadFile) -> Path:
    """Upload in Blöcken auf die Platte schreiben (kein ganzes ZIP im Speicher), Größe begrenzen."""
    IMPORT_DIR.mkdir(parents=True, exist_ok=True)
    path = IMPORT_DIR / f"import_{uuid.uuid4().hex[:12]}.zip"
    size, limit = 0, photo_import.MAX_TOTAL_MB * 1024 * 1024
    with path.open("wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                f.close(); path.unlink(missing_ok=True)
                raise HTTPException(413, f"ZIP größer als {photo_import.MAX_TOTAL_MB} MB – bitte aufteilen.")
            f.write(chunk)
    return path


def _scan_zip(path: Path) -> list[photo_import.Entry]:
    try:
        with zipfile.ZipFile(path) as zf:
            return photo_import.match_all(_auth_con(), photo_import.list_images(zf))
    except zipfile.BadZipFile as exc:
        raise HTTPException(422, "Das ist keine gültige ZIP-Datei.") from exc
    except photo_import.ImportError_ as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/persons/photos/preview")
async def photo_import_preview(file: UploadFile = File(...), _admin: User = Depends(require_admin)):
    """Probelauf: welche Datei gehört zu wem? Nichts wird gespeichert, das ZIP sofort gelöscht."""
    path = await _save_zip(file)
    try:
        entries = _scan_zip(path)
    finally:
        path.unlink(missing_ok=True)
    return {"entries": [e.public() for e in entries], "matched": sum(1 for e in entries if e.person_id)}


@app.post("/api/persons/photos/import")
@audited("photos.import", lambda k, r: r["job"], lambda k, r: {"anzahl": r["total"], "ersetzen": k["replace"]})
async def photo_import_start(file: UploadFile = File(...), replace: bool = Form(False),
                             user: User = Depends(require_admin)):
    """Import starten (Hintergrundauftrag, Fotos nacheinander durch die Pipeline, ohne KI). replace=False:
    Personen, die schon ein freigegebenes Portrait haben, werden übersprungen."""
    if _IMPORT_LOCK.locked():
        raise HTTPException(409, "Es läuft bereits ein Import – bitte warten.")
    path = await _save_zip(file)
    try:
        entries = _scan_zip(path)
    except HTTPException:
        path.unlink(missing_ok=True)
        raise
    todo = [e for e in entries if e.person_id and (replace or not e.extra.get("has_photo"))]
    job = uuid.uuid4().hex[:12]
    IMPORT_JOBS[job] = {"job": job, "total": len(todo), "done": 0, "ok": 0, "running": True, "results": [],
                        "skipped": [e.public() for e in entries if e not in todo]}
    threading.Thread(target=_run_photo_import, args=(job, path, todo, user.id), daemon=True,
                     name=f"import-{job}").start()
    return {"job": job, "total": len(todo), "skipped": len(entries) - len(todo)}


def _run_photo_import(job: str, path: Path, todo: list[photo_import.Entry], owner: int) -> None:
    """Fotos einzeln verarbeiten. Fehler je Foto werden gemeldet, nie abgebrochen. ZIP danach immer gelöscht."""
    state = IMPORT_JOBS[job]
    with _IMPORT_LOCK:
        try:
            with zipfile.ZipFile(path) as zf:
                for e in todo:
                    res_entry = {"file": e.name, "person": e.person}
                    try:
                        data = zf.read(e.name)
                        res = process(data, _quality_cfg(None), _default_bg(), False)
                        con = _auth_con()
                        rec = persons.get(con, e.person_id)
                        if rec is None or rec.get("exit_date"):
                            raise InputError("Person nicht mehr aktiv")
                        job_id = uuid.uuid4().hex[:16]
                        meta = {"id": job_id, "filename": PurePosixPath(e.name).name, "owner": owner,
                                "person": rec["name"], "group": rec["group"], **res.meta, "import": True}
                        _save_result(JOBS / job_id, res, meta)
                        portraits.add(con, job_id, owner, meta, "import", rec["name"], rec["group"], rec["id"])
                        _person_changed(rec["id"], "portrait.approved", job_id)
                        res_entry.update(ok=True, id=job_id, warnings=[w["text"] for w in res.meta["warnings"]])
                        state["ok"] += 1
                    except (InputError, NoFaceError, KeyError, zipfile.BadZipFile) as exc:
                        res_entry.update(ok=False, error=str(exc) or type(exc).__name__)
                    except Exception as exc:  # noqa: BLE001 – ein kaputtes Foto darf den Auftrag nicht beenden
                        log.exception("Import %s: %s", job, e.name)
                        res_entry.update(ok=False, error=f"Fehler: {type(exc).__name__}")
                    state["results"].append(res_entry)
                    state["done"] += 1
        finally:
            path.unlink(missing_ok=True)
            state["running"] = False


@app.get("/api/persons/photos/import/{job}")
def photo_import_status(job: str, _admin: User = Depends(require_admin)):
    state = IMPORT_JOBS.get(job)
    if state is None:
        raise HTTPException(404, "Unbekannter Import-Auftrag (nach Neustart des Dienstes nicht mehr verfügbar).")
    return state


def _read_import(data: bytes, filename: str):
    try:
        return persons.read_table_lines(data, filename or "")
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@app.post("/api/persons/import/preview")
async def import_preview(file: UploadFile = File(...), _admin: User = Depends(require_admin)):
    headers, rows, lines = _read_import(await _read_upload(file), file.filename)
    return {"headers": headers, "mapping": persons.suggest_mapping(headers), "rows": rows[:5], "total": len(rows),
            "fields": list(persons.IMPORT_FIELDS), "header_line": (lines[0] - 1) if lines else None}


@app.post("/api/persons/import")
@audited("persons.import", lambda k, r: k["file"].filename,
         lambda k, r: None if k["dry_run"] else {"neu": r["created"], "aktualisiert": r["updated"],
                                                  "fehler": len(r["errors"])})
async def import_persons(file: UploadFile = File(...), mapping: str = Form(...), group: str = Form("mitarbeitende"),
                         dry_run: bool = Form(False), full_sync: bool = Form(False),
                         _admin: User = Depends(require_admin)):
    headers, rows, lines = _read_import(await _read_upload(file), file.filename)
    try:
        raw = json.loads(mapping)
        m = {f: (int(raw[f]) if raw.get(f) not in (None, "") else None) for f in persons.IMPORT_FIELDS}
        if any(i is not None and not 0 <= i < len(headers) for i in m.values()):
            raise ValueError("Spaltenzuordnung passt nicht zur Datei")
        grace = float(appsettings.get(_auth_con(), "exit_grace_days") or 30)
        return persons.import_rows(_auth_con(), rows, m, group, dry_run=dry_run, full_sync=full_sync, lines=lines,
                                   grace_days=grace)
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(400, str(exc)) from exc


class SendIn(BaseModel):
    ids: list[int]
    channel: str  # mail | whatsapp | link


def _fill(template: str, values: dict[str, str]) -> str:
    """Nur bekannte Platzhalter ersetzen; {organisation} kommt aus den Einstellungen (SP-58a)."""
    values = {"organisation": appsettings.org_name(_auth_con()), **values}
    return appsettings.fill(template, values, ("name", "link", "gueltig_bis", "grund", "organisation"))


@app.post("/api/persons/invite")
@audited("invite.send", lambda k, r: k["body"].channel, lambda k, r: {"ok": r["ok"], "fehler": r["errors"]})
def send_invites(body: SendIn, request: Request, user: User = Depends(require_editor)):
    """Für jede gewählte Person einen NEUEN Einladungslink erzeugen (ältere offene Links der Person werden
    zurückgezogen – es gilt immer nur der zuletzt verschickte) und per Mail versenden bzw. WhatsApp-Link liefern.
    Ergebnis pro Person, damit die Oberfläche Fehler (keine Adresse, Mailserver) zeigen kann."""
    from urllib.parse import quote
    if body.channel not in ("mail", "whatsapp", "link"):
        raise HTTPException(400, "Kanal muss mail, whatsapp oder link sein.")
    if not body.ids or len(body.ids) > 500:
        raise HTTPException(400, "Bitte 1 bis 500 Personen auswählen.")
    con = _auth_con()
    if body.channel == "mail" and not mailer.configured(con):
        raise HTTPException(400, "E-Mail ist nicht eingerichtet (Einstellungen → E-Mail).")
    results, mails = [], []
    for pid in dict.fromkeys(body.ids):
        p = persons.get(con, pid)
        if p is None or not (user.sees_all() or p["unit"] in user.units):  # SP-42: nur eigene Bereiche
            results.append({"id": pid, "status": "error", "error": "unbekannte Person"})
            continue
        r = {"id": pid, "name": p["name"]}
        if p.get("exit_date"):
            results.append({**r, "status": "error", "error": "ausgetreten"})
            continue
        if body.channel == "mail" and not p["email"]:
            results.append({**r, "status": "error", "error": "keine E-Mail-Adresse"})
            continue
        if body.channel == "whatsapp" and not p["phone"]:
            results.append({**r, "status": "error", "error": "keine Mobilnummer"})
            continue
        invites.revoke_open_for_person_id(con, pid)
        selfservice.close_for_person(con, pid, user.id)  # SP-28: offene Anfragen sind damit erledigt
        token, inv = invites.create(con, user.id, p["name"], p["group"], _default_bg(), settings.invite_days, pid)
        link = _invite_link(request, token)
        values = {"name": p["name"], "link": link, "gueltig_bis": time.strftime("%d.%m.%Y", time.localtime(inv.expires))}
        r.update(link=link, invite_id=inv.id)
        if body.channel == "mail":
            mails.append((p, r, _fill(appsettings.message(con, "mail_subject", p["lang"]), values),
                          _fill(appsettings.message(con, "mail_body", p["lang"]), values)))
        elif body.channel == "whatsapp":
            text = _fill(appsettings.message(con, "whatsapp_text", p["lang"]), values)
            r.update(status="ok", whatsapp_url=f"https://wa.me/{persons.whatsapp_number(p['phone'])}?text={quote(text)}")
            persons.mark_invited(con, pid, "whatsapp")
        else:
            r["status"] = "ok"
            persons.mark_invited(con, pid, "link")
        results.append(r)
    if mails:
        try:
            sent = mailer.send(con, settings.secret_key, [(p["name"], p["email"], subj, text) for p, _, subj, text in mails])
        except mailer.MailError as exc:
            sent = {p["email"]: str(exc) for p, *_ in mails}
        for p, r, *_ in mails:
            status = sent.get(p["email"], "nicht gesendet")
            if status == "ok":
                r["status"] = "ok"
                persons.mark_invited(con, p["id"], "mail")
            else:
                r.update(status="error", error=status)
    return {"results": results, "ok": sum(r.get("status") == "ok" for r in results),
            "errors": sum(r.get("status") == "error" for r in results)}


def _safe_name(s: str) -> str:
    return re.sub(r"[^\w.-]+", "_", s, flags=re.UNICODE).strip("_")[:60] or "portrait"


def _prefer() -> list[str]:
    """SP-79: Kleidungsstile in der Reihenfolge der Einstellungen (Standard-Version eines Bildes)."""
    return clothing_styles.variants(_auth_con())


def _render(pid: str, bg: str, fmt: str, kind: str, width: int | None = None, **profile) -> tuple[bytes, str]:
    """profile: out_width/dpi/quality/retouch aus einem Ausgabeprofil (SP-35/SP-20)."""
    profile.setdefault("prefer", _prefer())   # SP-79: Standard-Version = erster vorhandener Kleidungsstil
    try:
        return render.render(JOBS / pid, bg, fmt, kind, BACKGROUNDS, settings.eye_center_y, width=width,
                             preview=width is not None, **profile)
    except ValueError as exc:
        raise HTTPException(400 if fmt not in render.FORMATS or kind not in render.TYPES else 404, str(exc)) from exc


def _disposition(name: str) -> str:
    """Content-Disposition mit Umlauten: ASCII-Fallback + RFC 5987 (filename*)."""
    from urllib.parse import quote
    ascii_name = name.encode("ascii", "replace").decode().replace("?", "_").replace('"', "")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(name)}"


def _filename(p: dict, fmt: str, kind: str) -> str:
    base = _safe_name(p["person"] or p["id"])
    suffix = "" if fmt == "4:5" else "_" + fmt.replace(":", "x")
    return f"{base}{suffix}{'_freigestellt' if kind == 'cutout' else ''}.{'jpg' if kind == 'jpg' else 'png'}"


# --- SP-27: Einwilligungsnachweis + Datenauskunft -------------------------------------------------------
def _consent_of(pid: str) -> dict | None:
    """Einwilligung aus meta.json (Einladung: Person selbst/Vertretung/Vertrag); Studio-Aufnahmen: None."""
    try:
        meta = json.loads((JOBS / pid / "meta.json").read_text())
    except (OSError, ValueError):
        return None
    return (meta.get("invite") or {}).get("consent")


def _consent_label(source: str, c: dict | None) -> str:
    if c is None:
        return {"studio": "Studio-Aufnahme – Einwilligung nicht digital erfasst",
                "import": "Bestandsfoto (Import) – Einwilligung nicht digital erfasst"}.get(source, "keine Angabe")
    return {"self": "von der Person selbst", "representative": f"durch Vertretung ({c.get('representative') or '?'})",
            "contract": "über den Vertrag mit der Einrichtung (Bewohnende, Q9)"}.get(c.get("by"), c.get("by") or "?")


@app.get("/api/portraits/{pid}/consent")
def portrait_consent(pid: str, user: User = Depends(current_user)):
    p = _own_portrait(pid, user)
    c = _consent_of(pid)
    return {"source": p["source"], "consent": c, "label": _consent_label(p["source"], c)}


@app.get("/api/admin/consents.csv")
@audited("consents.export")
def consents_csv(_admin: User = Depends(require_admin)):
    """Alle Portraits mit Einwilligungsnachweis als CSV (Semikolon, UTF-8 mit BOM -> Excel)."""
    import csv
    import io as _io
    buf = _io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["portrait_id", "person", "personalnummer", "gruppe", "quelle", "erstellt", "status", "einwilligung",
                "einwilligung_am", "textversion", "text"])
    con = _auth_con()
    for p in portraits.search(con, None, limit=1_000_000):
        c = _consent_of(p["id"])
        person = persons.get(con, p["person_id"]) if p.get("person_id") else None
        w.writerow([p["id"], p["person"], (person or {}).get("external_id") or "", p["grp"], p["source"],
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(p["created"])), p["status"],
                    _consent_label(p["source"], c),
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(c["at"])) if c and c.get("at") else "",
                    (c or {}).get("version", ""), (c or {}).get("text", "")])
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="einwilligungen_{time.strftime("%Y-%m-%d")}.csv"',
        "Cache-Control": "private, no-store"})


@app.get("/api/admin/persons/{person_id}/export")
@audited("person.dsar", "person_id")
def person_export(person_id: int, _admin: User = Depends(require_admin)):
    """Datenauskunft (DSGVO Art. 15) für eine Person: Stammdaten, Portraits mit Metadaten/Einwilligung, Bilder
    (Standard 4:5 auf Standard-Hintergrund) und Einladungen – als ZIP. Nur Admins, wird im Audit-Log vermerkt."""
    con = _auth_con()
    person = persons.get(con, person_id)
    if person is None:
        raise HTTPException(404)
    rows = [p for p in portraits.search(con, None, limit=1_000_000) if p.get("person_id") == person_id]
    invs = [dict(zip(("id", "person", "grp", "created", "expires", "used", "revoked", "job_id"), r, strict=True))
            for r in con.execute("SELECT id, person, grp, created, expires, used, revoked, job_id FROM invites "
                                 "WHERE person_id = ?", (person_id,))]
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("person.json", json.dumps(person, indent=2, ensure_ascii=False, default=str))
        out = []
        for p in rows:
            try:
                meta = json.loads((JOBS / p["id"] / "meta.json").read_text())
            except (OSError, ValueError):
                meta = {}
            out.append({**p, "einwilligung": _consent_label(p["source"], _consent_of(p["id"])),
                        "verarbeitung": {k: meta.get(k) for k in ("warnings", "metrics", "ai_enhanced", "seg_model",
                                                                  "exposure_gain", "white_balance_gains", "invite",
                                                                  "ai_options")}})
            try:
                z.writestr(f"portraits/{p['id']}.jpg", _render(p["id"], _default_bg(), "4:5", "jpg")[0])
            except HTTPException:
                pass  # Vorlage fehlt -> nur Metadaten
        z.writestr("portraits.json", json.dumps(out, indent=2, ensure_ascii=False, default=str))
        z.writestr("einladungen.json", json.dumps(invs, indent=2, ensure_ascii=False, default=str))
        z.writestr("LIESMICH.txt", "Datenauskunft Portrait Studio\n\nperson.json: Stammdaten im Verzeichnis\n"
                   "portraits.json: gespeicherte Portraits mit Prüf-/Verarbeitungsdaten und Einwilligung\n"
                   "portraits/: die Portraits als Bild\neinladungen.json: Einladungslinks (ohne Zugangscode)\n"
                   f"Erstellt: {time.strftime('%Y-%m-%d %H:%M')}\n")
    tmp.seek(0)
    name = f"auskunft_{_safe_name(person['name'])}_{time.strftime('%Y-%m-%d')}.zip"
    return StreamingResponse(tmp, media_type="application/zip", headers={
        "Content-Disposition": _disposition(name), "Cache-Control": "private, no-store"})


@app.get("/api/portraits/{pid}/image")
def portrait_image(pid: str, bg: str | None = None, fmt: str = "4:5", type: str = "jpg",  # noqa: A002
                   w: int | None = None, dl: bool = False, preset: int | None = None, retouch: str = "none",
                   ai: bool = True, adj: str | None = None, v: str = "", user: User = Depends(current_user)):
    """Portrait aus der Vorlage erzeugen. Mit w (Vorschau) wird zwischengespeichert; Cache-Schlüssel enthält die
    Hintergrund-Version, damit ein ersetzter Hintergrund sofort sichtbar ist.
    adj (SP-46): "zoom,dx,dy,drehung" – ungespeicherte Nachjustierung für die Editor-Vorschau (nie gecacht).
    v (SP-67): Version – "" Standard (Kleidung > Veredelung > Master) | ai | clothing | master."""
    p = _own_portrait(pid, user)
    v = _check_variant(v)
    if adj is not None:
        try:
            z, dx, dy, rot = (float(v) for v in adj.split(","))
            draft = render.normalize_adjust({"zoom": z, "dx": dx, "dy": dy, "rotate": rot}) or {}
        except ValueError as exc:
            raise HTTPException(400, "adj: zoom,dx,dy,drehung") from exc
        if fmt not in render.FORMATS or type not in render.TYPES:
            raise HTTPException(400, "Unbekanntes Format oder unbekannter Dateityp")
        data, mime = _render(pid, _check_bg(bg), fmt, type, max(64, min(w or 600, render.MAX_THUMB)), adjust=draft)
        return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store"})
    pr = _preset_or_404(preset)
    if pr:  # Vorschau eines Ausgabeprofils: dessen Hintergrund/Format/Typ/Retusche (Größe bestimmt w)
        bg, fmt, type, retouch = pr["background"] or None, pr["fmt"], pr["type"], pr["retouch"]  # noqa: A001
    if retouch not in output_presets.RETOUCH:
        raise HTTPException(400, "Unbekannter Retusche-Typ")
    bg = _check_bg(bg)
    if w is not None:
        w = max(64, min(w, render.MAX_THUMB))
        rt = ("" if retouch == "none" else f"_rt{retouch}") + ("" if ai else "_noai") + (f"_v{v}" if v else "")
        key = f"{render.background_version(bg, BACKGROUNDS)}_{fmt}_{type}_{w}{rt}".replace(":", "x").replace("/", "_")
        cached = CACHE / pid / f"{_safe_name(key)}.{'jpg' if type == 'jpg' else 'png'}"
        if not cached.exists():
            data, _ = _render(pid, bg, fmt, type, w, retouch=retouch, ai=ai, variant=v)
            cached.parent.mkdir(parents=True, exist_ok=True)
            cached.write_bytes(data)
        return FileResponse(cached, media_type=render.TYPES.get(type, "image/png"),
                            headers={"Cache-Control": "private, max-age=300"})
    target = _Target(pr, bg, fmt, type, retouch, ai, v)
    data, mime = target.render(p)
    headers = {"Cache-Control": "private, no-store"}
    if dl:
        headers["Content-Disposition"] = _disposition(target.filename(p))
    return Response(data, media_type=mime, headers=headers)


class EditIn(BaseModel):
    zoom: float = 1.0
    dx: float = 0.0
    dy: float = 0.0
    rotate: float = 0.0
    comment: str = ""


@app.put("/api/portraits/{pid}/edit")
@audited("portrait.edit", "pid", lambda k, r: {"nachjustiert": r["adjusted_changed"]})
def edit_portrait(pid: str, body: EditIn, user: User = Depends(require_editor)):
    """SP-46: Ausschnitt nachjustieren (Zoom/Position/Drehung) + Kommentar. Gespeichert wird nur die Einstellung
    (adjust.json neben der Vorlage, ADR-010); alle Exporte/Anbindungen rendern damit. Zurücksetzen = Standardwerte."""
    p = _own_portrait(pid, user)
    try:
        adj = render.normalize_adjust(body.model_dump(exclude={"comment"}))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    job = JOBS / pid
    f = job / render.ADJUST_FILE
    before = render.load_adjust(job)
    if adj:
        f.write_text(json.dumps(adj))
    else:
        f.unlink(missing_ok=True)
    changed = adj != before
    portraits.set_edit(_auth_con(), pid, " ".join(body.comment.split())[:500], changed)
    if changed:
        shutil.rmtree(CACHE / pid, ignore_errors=True)  # Vorschaubilder neu erzeugen
        if p.get("status") == "approved":
            _person_changed(p.get("person_id"))  # Anbindungen mit dem neuen Ausschnitt abgleichen
    return {"adjust": adj, "comment": " ".join(body.comment.split())[:500], "adjusted_changed": changed}


class _Target:
    """Wie ein Export gerendert und benannt wird: aus einem Ausgabeprofil (SP-35) oder ad hoc (bg/fmt/type)."""

    def __init__(self, preset: dict | None, bg: str | None, fmt: str, kind: str, retouch: str = "none",
                 ai: bool = True, variant: str = ""):
        if preset:
            self.bg, self.fmt, self.kind = _check_bg(preset["background"] or None), preset["fmt"], preset["type"]
            self.profile = {"out_width": preset["width"], "dpi": preset["dpi"], "quality": preset["quality"],
                            "retouch": preset["retouch"]}
            self.schema, self.name = preset["filename"], preset["name"]
            self.max_kb = preset.get("max_kb") or 0   # SP-60
        else:
            if fmt not in render.FORMATS or kind not in render.TYPES:
                raise HTTPException(400, "Unbekanntes Format oder unbekannter Dateityp")
            if retouch not in output_presets.RETOUCH:
                raise HTTPException(400, "Unbekannter Retusche-Typ")
            self.bg, self.fmt, self.kind, self.schema, self.name = _check_bg(bg), fmt, kind, None, ""
            self.max_kb = 0
            self.profile = {"retouch": retouch} if retouch != "none" else {}
        if not ai:  # SP-11: Original ohne KI-Bearbeitung (Vorlage + gewählter Hintergrund)
            self.profile["ai"] = False
        if variant:  # SP-67: bestimmte KI-Version (ai/clothing[-stil]) oder Master
            self.profile["variant"] = variant

    def render(self, p: dict) -> tuple[bytes, str]:
        if not self.max_kb:
            return _render(p["id"], self.bg, self.fmt, self.kind, **self.profile)
        mime = ""

        def one(quality: int, width: int) -> bytes:   # SP-60: höchste Dateigröße des Profils einhalten
            nonlocal mime
            data, mime = _render(p["id"], self.bg, self.fmt, self.kind, **{**self.profile, "quality": quality,
                                                                           "out_width": width})
            return data
        data = output_presets.fit_size(one, self.profile["quality"], self.profile["out_width"], self.max_kb,
                                       lossy=self.kind == "jpg")
        return data, mime

    def filename(self, p: dict) -> str:
        if self.schema is None:
            return _filename(p, self.fmt, self.kind)
        person = persons.get(_auth_con(), p["person_id"]) if p.get("person_id") else None
        return output_presets.filename(self.schema, {**p, "group": p.get("group") or p.get("grp")}, person,
                                       self.name, self.kind)


def _preset_or_404(preset_id: int | None) -> dict | None:
    if preset_id is None:
        return None
    pr = output_presets.get(_auth_con(), preset_id)
    if pr is None:
        raise HTTPException(404, "Unbekanntes Ausgabeprofil.")
    return pr


def _export_variants(variant: str, variants: str) -> list[str]:
    """SP-79: Liste der zu exportierenden Versionen. ``variants`` (Komma-Liste, Filter) hat Vorrang vor dem älteren
    Einzelwert ``variant``. "" = Standard-Version (Kleidung > Veredelung > Master), "master", "ai", "clothing[-x]"."""
    if not variants:
        return [_check_variant(variant)]
    out = [_check_variant(v.strip()) for v in variants.split(",")]
    if len(out) > 12:
        raise HTTPException(400, "Zu viele Versionen gewählt.")
    return list(dict.fromkeys(out))


def _has_version(p: dict, v: str) -> bool:
    """Gibt es diese Version am Bild? Standard und Master immer, KI-Versionen nur mit Datei."""
    return v in ("", "master") or v in versions.present(JOBS / p["id"])


def _version_suffix(v: str, labels: dict[str, str]) -> str:
    name = {"": "standard", "master": "master", "ai": "ki"}.get(v) or labels.get(v) or v
    return "_" + _safe_name(name).lower()


@app.post("/api/export")
@audited("export", lambda k, r: k["scope"],
         lambda k, r: {"anzahl": int(r.headers.get("X-Exported-Count", "1")), "profil": k["preset"],
                       "versionen": k["variants"] or k["variant"] or "standard",
                       "avatare": int(r.headers.get("X-Exported-Avatars", "0"))})
def export(scope: str = Form("selected"), ids: str = Form(""), bg: str | None = Form(None), fmt: str = Form("4:5"),
           type: str = Form("jpg"), group: str = Form(""), preset: int | None = Form(None),  # noqa: A002
           retouch: str = Form("none"), ai: bool = Form(True), variant: str = Form(""), variants: str = Form(""),
           user: User = Depends(current_user)):
    """Export: scope = selected (ids) | new (noch nie exportiert) | all. Eine Datei -> Einzeldatei, sonst ZIP.
    Mit ``preset`` (Ausgabeprofil, SP-35) bestimmen dessen Werte Größe, DPI, Hintergrund und Dateiname;
    sonst ad hoc bg/fmt/type. Bilder werden jetzt erzeugt und als exportiert markiert.
    SP-79: ``variants`` filtert die Unterversionen (je Bild eine Datei pro gewählter, VORHANDENER Version; bei
    mehreren mit Namenszusatz). Personen mit Avatar statt Foto (SP-57) bekommen bei „neue/alle“ immer ihren Avatar.
    POST statt GET: der Export ändert Daten (Export-Vermerk) -> nicht per fremdem Link auslösbar."""
    vlist = _export_variants(variant, variants)
    strict = bool(variants)                       # Filter: fehlende KI-Version -> Bild auslassen
    targets_ = {v: _Target(_preset_or_404(preset), bg, fmt, type, retouch, ai, v) for v in vlist}
    target = targets_[vlist[0]]
    if scope == "selected":
        rows = [_own_portrait(i, user) for i in dict.fromkeys(i for i in ids.split(",") if i)]
        if rows and not any(r["status"] == "approved" for r in rows):
            raise HTTPException(409, "Die gewählten Portraits sind noch nicht freigegeben.")
        rows = [r for r in rows if r["status"] == "approved"]  # SP-38: nur Freigegebene verlassen das System
    elif scope in ("new", "all"):
        rows = portraits.search(_auth_con(), None, group or None, limit=100_000, only_new=scope == "new",
                                status="approved", visible=_vis(user))
    else:
        raise HTTPException(400, "scope muss selected, new oder all sein")
    exited = persons.exited_ids(_auth_con())  # SP-40: Ausgetretene verlassen das System nicht mehr
    before = len(rows)
    rows = [r for r in rows if r.get("person_id") not in exited]
    if scope == "selected" and before and not rows:
        raise HTTPException(409, "Die gewählten Personen sind ausgetreten.")
    labels = clothing_styles.labels(_auth_con())
    files = [(p, v) for p in rows for v in vlist if not strict or _has_version(p, v)]
    # SP-74/SP-79 (2026-12-17): bei Avataren wird immer der Avatar abgegeben – unabhängig vom Versionsfilter
    avatars = []
    if scope in ("new", "all") and (user.sees_all() or user.units):   # Sichtbarkeit wie im Verzeichnis (SP-56)
        avatars = persons.avatar_persons(_auth_con(), None if user.sees_all() else list(user.units),
                                         group or None, only_new=scope == "new")
    if not files and not avatars:
        if rows and strict:
            raise HTTPException(404, "Keines der Bilder hat die gewählte Version.")
        raise HTTPException(404, "Keine Portraits zum Exportieren." if scope != "new" else "Keine neuen Portraits.")
    multi = len(vlist) > 1
    if len(files) == 1 and not avatars:
        p, v = files[0]
        data, mime = targets_[v].render(p)
        portraits.mark_exported(_auth_con(), [p["id"]])
        name = targets_[v].filename(p)
        return Response(data, media_type=mime, headers={
            "Content-Disposition": _disposition(name), "Cache-Control": "private, no-store"})
    tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)  # große ZIPs auf Platte statt RAM
    used: set[str] = set()
    done: list[str] = []
    done_avatars: list[int] = []

    def unique(name: str, tag: str) -> str:
        if name in used:
            stem, ext = name.rsplit(".", 1)
            name = f"{stem}_{tag}.{ext}"
        used.add(name)
        return name

    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:  # JPEG/PNG sind schon komprimiert
        for p, v in files:
            try:
                data, _ = targets_[v].render(p)
            except HTTPException:
                continue  # Vorlage fehlt (z. B. gerade gelöscht) -> überspringen statt Export abbrechen
            name = targets_[v].filename(p)
            if multi:
                stem, ext = name.rsplit(".", 1)
                name = f"{stem}{_version_suffix(v, labels)}.{ext}"
            z.writestr(unique(name, p["id"][:6]), data)
            done.append(p["id"])
        for a in avatars:
            try:
                data, name = _avatar_export(a, target)
            except HTTPException:
                continue
            z.writestr(unique(name, f"avatar{a['id']}"), data)
            done_avatars.append(a["id"])
    portraits.mark_exported(_auth_con(), list(dict.fromkeys(done)))
    persons.mark_avatar_exported(_auth_con(), done_avatars)
    tmp.seek(0)
    stamp = time.strftime("%Y-%m-%d")
    return StreamingResponse(tmp, media_type="application/zip", headers={
        "Content-Disposition": f'attachment; filename="portraits_{scope}_{stamp}.zip"',
        "Cache-Control": "private, no-store", "X-Exported-Count": str(len(set(done))),
        "X-Exported-Avatars": str(len(done_avatars))})


def _avatar_export(person: dict, target: _Target) -> tuple[bytes, str]:
    """Avatar einer Person wie ein Portrait des Ziels (Hintergrund, Format, Größe, DPI) + Dateiname mit „avatar“
    (Schema des Profils + Zusatz „_avatar“), damit er nie für ein Foto gehalten wird."""
    kind = target.kind
    try:
        data, _ = avatar.render(person["avatar"], target.bg, target.fmt, kind, settings.backgrounds_dir,
                                settings.output_width, settings.output_height, settings.eye_center_y,
                                settings.eye_distance, out_width=target.profile.get("out_width"),
                                dpi=target.profile.get("dpi"), quality=target.profile.get("quality"))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    pseudo = {"id": f"avatar{person['id']}", "person": person["name"], "group": person["group"],
              "grp": person["group"], "person_id": person["id"], "created": time.time()}
    name = target.filename(pseudo)
    stem, ext = name.rsplit(".", 1)
    return data, f"{stem}_avatar.{'jpg' if kind == 'jpg' else 'png'}"


# --- Ausgabeprofile (SP-35) ----------------------------------------------------------------------------
@app.get("/api/output-presets")
def list_output_presets(_user: User = Depends(current_user)):
    return {"presets": output_presets.list_all(_auth_con()), "placeholders": list(output_presets.PLACEHOLDERS)}


def _bg_keys() -> set[str]:
    return set(_presets()) | {""}


@app.post("/api/admin/output-presets")
@audited("preset.save", lambda k, r: r["name"])
def create_output_preset(body: dict, _admin: User = Depends(require_admin)):
    try:
        pid = output_presets.create(_auth_con(), body, _bg_keys())
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ein Profil mit diesem Namen existiert schon.") from exc
    return output_presets.get(_auth_con(), pid)


@app.patch("/api/admin/output-presets/{pid}")
@audited("preset.save", lambda k, r: r["name"])
def update_output_preset(pid: int, body: dict, _admin: User = Depends(require_admin)):
    try:
        output_presets.update(_auth_con(), pid, body, _bg_keys())
    except KeyError as exc:
        raise HTTPException(404) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ein Profil mit diesem Namen existiert schon.") from exc
    return output_presets.get(_auth_con(), pid)


@app.delete("/api/admin/output-presets/{pid}")
@audited("preset.delete", "pid")
def delete_output_preset(pid: int, _admin: User = Depends(require_admin)):
    if output_presets.get(_auth_con(), pid) is None:
        raise HTTPException(404)
    output_presets.delete(_auth_con(), pid)
    return {"ok": True}


# --- Druckbogen (SP-36) --------------------------------------------------------------------------------
@app.get("/api/print-layouts")
def list_print_layouts(_user: User = Depends(current_user)):
    return {"layouts": printsheet.list_all(_auth_con()), "fields": printsheet.FIELDS}


@app.post("/api/admin/print-layouts")
@audited("layout.save", lambda k, r: r["name"])
def create_print_layout(body: dict, _admin: User = Depends(require_admin)):
    try:
        lid = printsheet.create(_auth_con(), body)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ein Layout mit diesem Namen existiert schon.") from exc
    return printsheet.get(_auth_con(), lid)


@app.patch("/api/admin/print-layouts/{lid}")
@audited("layout.save", lambda k, r: r["name"])
def update_print_layout(lid: int, body: dict, _admin: User = Depends(require_admin)):
    try:
        printsheet.update(_auth_con(), lid, body)
    except KeyError as exc:
        raise HTTPException(404) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ein Layout mit diesem Namen existiert schon.") from exc
    return printsheet.get(_auth_con(), lid)


@app.delete("/api/admin/print-layouts/{lid}")
@audited("layout.delete", "lid")
def delete_print_layout(lid: int, _admin: User = Depends(require_admin)):
    if printsheet.get(_auth_con(), lid) is None:
        raise HTTPException(404)
    printsheet.delete(_auth_con(), lid)
    return {"ok": True}


class PrintIn(BaseModel):
    layout_id: int
    portrait_ids: list[str] = []
    person_ids: list[int] = []
    background: str | None = None
    include_missing: bool = False   # Personen ohne Foto als Platzhalter drucken (sonst überspringen)
    retouch: str = "none"           # SP-22: none | light


def _visible_portrait(pid: str, user: User) -> dict | None:
    try:
        return _own_portrait(pid, user)
    except HTTPException:
        return None


@app.post("/api/print")
@audited("print", lambda k, r: k["body"].layout_id, lambda k, r: {"anzahl": int(r.headers.get("X-Printed-Count", "0"))})
def print_sheet(body: PrintIn, user: User = Depends(current_user)):
    """Druckbogen-PDF: ausgewählte Portraits (Galerie) oder Personen (Verzeichnis, jeweils neuestes Portrait)."""
    con = _auth_con()
    layout = printsheet.get(con, body.layout_id)
    if layout is None:
        raise HTTPException(404, "Unbekanntes Drucklayout.")
    if not body.portrait_ids and not body.person_ids:
        raise HTTPException(400, "Bitte Portraits oder Personen auswählen.")
    if len(body.portrait_ids) + len(body.person_ids) > 2000:
        raise HTTPException(400, "Höchstens 2000 Einträge pro Druckbogen.")
    bg = _check_bg(body.background)
    if body.retouch not in output_presets.RETOUCH:
        raise HTTPException(400, "Unbekannter Retusche-Typ")
    items, skipped = [], []
    for pid in dict.fromkeys(body.portrait_ids):
        p = _own_portrait(pid, user)
        if p["status"] != "approved" or (p.get("person_id") and p["person_id"] in persons.exited_ids(con)):  # SP-38/40
            skipped.append(p["person"] or pid)
            continue
        person = persons.get(con, p["person_id"]) if p.get("person_id") else None
        items.append({"portrait_id": pid, "name": (person or {}).get("name") or p["person"],
                      "unit": (person or {}).get("unit", ""), "external_id": (person or {}).get("external_id") or "",
                      "group": (person or {}).get("group") or p["grp"]})
    for person_id in dict.fromkeys(body.person_ids):
        person = persons.get(con, person_id)
        if person is not None and not (user.sees_all() or person["unit"] in user.units):  # SP-42
            person = None
        if person is None or person.get("exit_date"):
            if person:
                skipped.append(person["name"])
            continue
        latest = _latest(con, person_id, user) or targets.avatar_ref(person)   # SP-74: Avatar statt Foto
        if latest is None and not body.include_missing:
            skipped.append(person["name"])
            continue
        items.append({"portrait_id": latest, "name": person["name"], "unit": person["unit"],
                      "external_id": person["external_id"] or "", "group": person["group"]})
    if not items:
        raise HTTPException(404, "Keine druckbaren Einträge (keine Fotos vorhanden).")

    def photo(pid: str, fmt: str, width_px: int) -> bytes:
        if pid.startswith(targets.AVATAR_PREFIX):
            return _avatar_render(pid[len(targets.AVATAR_PREFIX):], bg, fmt, "jpg", width_px, printsheet.DPI, 92)
        return render.render(JOBS / pid, bg, fmt, "jpg", BACKGROUNDS, settings.eye_center_y,
                             out_width=width_px, dpi=printsheet.DPI, quality=92, retouch=body.retouch,
                             prefer=_prefer())[0]
    pdf = printsheet.build_pdf(items, layout, photo, title=layout["name"],
                               ai_note=appsettings.get(_auth_con(), "print_ai_note") == "1")
    name = f"druckbogen_{_safe_name(layout['name'])}_{time.strftime('%Y-%m-%d')}.pdf"
    return Response(pdf, media_type="application/pdf", headers={
        "Content-Disposition": _disposition(name), "Cache-Control": "private, no-store",
        "X-Printed-Count": str(len(items)), "X-Skipped": str(len(skipped))})


def _latest(con, person_id: int, user: User) -> str | None:
    """Neuestes sichtbares, freigegebenes Portrait der Person."""
    rows = con.execute("SELECT id FROM portraits WHERE person_id = ? AND status = 'approved' "
                       f"ORDER BY {portraits.rank_sql()} DESC", (person_id,)).fetchall()
    return next((r[0] for r in rows if _visible_portrait(r[0], user)), None)


# --- Anbindungen verwalten (SP-43) ----------------------------------------------------------------------
@app.get("/api/admin/targets")
def list_targets(_admin: User = Depends(require_admin)):
    st = targets.queue_status(_auth_con())
    return {"targets": [targets.public(t) for t in targets.list_all(_auth_con())], "types": targets.TYPES,
            "events": list(targets.EVENTS), **st}


def _preset_ids() -> set[int]:
    return {p["id"] for p in output_presets.list_all(_auth_con())}


@app.post("/api/admin/targets")
@audited("target.save", lambda k, r: r["name"])
def create_target(body: dict, _admin: User = Depends(require_admin)):
    try:
        tid = targets.save(_auth_con(), body, settings.secret_key, _preset_ids())
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ein Ziel mit diesem Namen existiert schon.") from exc
    return targets.public(targets.get(_auth_con(), tid))


@app.patch("/api/admin/targets/{tid}")
@audited("target.save", lambda k, r: r["name"])
def update_target(tid: int, body: dict, _admin: User = Depends(require_admin)):
    try:
        targets.save(_auth_con(), body, settings.secret_key, _preset_ids(), tid)
    except KeyError as exc:
        raise HTTPException(404) from exc
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc)) from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Ein Ziel mit diesem Namen existiert schon.") from exc
    return targets.public(targets.get(_auth_con(), tid))


@app.delete("/api/admin/targets/{tid}")
@audited("target.delete", "tid")
def delete_target(tid: int, _admin: User = Depends(require_admin)):
    if targets.get(_auth_con(), tid) is None:
        raise HTTPException(404)
    targets.delete(_auth_con(), tid)  # Dateien im Ziel bleiben liegen (bewusst – nur die Verknüpfung endet)
    return {"ok": True}


@app.post("/api/admin/targets/{tid}/test")
def test_target(tid: int, _admin: User = Depends(require_admin)):
    if targets.get(_auth_con(), tid) is None:
        raise HTTPException(404)
    try:
        return {"ok": True, "message": targets.test(_auth_con(), tid, settings.secret_key)}
    except Exception as exc:  # noqa: BLE001 – Verbindungsfehler verständlich zurückgeben
        raise HTTPException(502, str(exc)[:300]) from exc


@app.post("/api/admin/targets/{tid}/sync-all")
@audited("target.sync_all", "tid", lambda k, r: {"auftraege": r["queued"]})
def sync_all_target(tid: int, _admin: User = Depends(require_admin)):
    n = targets.enqueue_all(_auth_con(), tid)
    _kick_targets()
    return {"queued": n}


@app.post("/api/admin/targets/{tid}/retry")
def retry_target(tid: int, _admin: User = Depends(require_admin)):
    n = targets.retry_failed(_auth_con(), tid)
    _kick_targets()
    return {"retried": n}


# --- API-Tokens + öffentliche Bild-URLs (SP-43c) ------------------------------------------------------
class TokenIn(BaseModel):
    name: str


@app.get("/api/admin/api-tokens")
def list_api_tokens(_admin: User = Depends(require_admin)):
    return {"tokens": apitokens.list_tokens(_auth_con())}


@app.post("/api/admin/api-tokens")
@audited("apitoken.create", lambda k, r: k["body"].name)
def create_api_token(body: TokenIn, _admin: User = Depends(require_admin)):
    try:
        tid, token = apitokens.create_token(_auth_con(), body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"id": tid, "token": token}  # nur jetzt sichtbar


@app.delete("/api/admin/api-tokens/{tid}")
@audited("apitoken.delete", "tid")
def delete_api_token(tid: int, _admin: User = Depends(require_admin)):
    if not apitokens.revoke_token(_auth_con(), tid):
        raise HTTPException(404)
    return {"ok": True}


def _need_secret() -> str:
    if not settings.secret_key:
        raise HTTPException(503, "PS_SECRET_KEY fehlt in .env – öffentliche Links nicht verfügbar.")
    return settings.secret_key


def _public_url(request: Request, link_id: int) -> str:
    return f"{_base_url(request)}p/{apitokens.link_token(_auth_con(), link_id, _need_secret())}"


@app.get("/api/admin/public-links")
def list_public_links(request: Request, person_id: int | None = None, _admin: User = Depends(require_admin)):
    return {"links": [{**link, "url": _public_url(request, link["id"])}
                      for link in apitokens.list_links(_auth_con(), person_id)]}


class PublicLinkIn(BaseModel):
    person_id: int
    preset_id: int


@app.post("/api/admin/public-links")
@audited("publiclink.create", lambda k, r: r["person"], lambda k, r: {"profil": r["preset"]})
def create_public_link(body: PublicLinkIn, request: Request, _admin: User = Depends(require_admin)):
    _need_secret()
    p, pr = persons.get(_auth_con(), body.person_id), output_presets.get(_auth_con(), body.preset_id)
    if p is None or pr is None:
        raise HTTPException(404, "Person oder Ausgabeprofil unbekannt.")
    lid = apitokens.create_link(_auth_con(), body.person_id, body.preset_id)
    return {"id": lid, "url": _public_url(request, lid), "person": p["name"], "preset": pr["name"]}


@app.delete("/api/admin/public-links/{lid}")
@audited("publiclink.delete", "lid")
def delete_public_link(lid: int, _admin: User = Depends(require_admin)):
    if not apitokens.delete_link(_auth_con(), lid):
        raise HTTPException(404)
    return {"ok": True}


def _person_image(person_id: int, preset: dict) -> Response:
    """Neuestes freigegebenes Portrait einer aktiven Person im Profil – gemeinsam für API und öffentliche URL."""
    p = persons.get(_auth_con(), person_id)
    port = targets._latest_approved(_auth_con(), person_id) if p and not p.get("exit_date") else None
    if port is None and (ref := targets.avatar_ref(p)):
        # SP-74: Avatar statt Foto – erkennbar am Header X-Avatar (Fremdsysteme können ihn anders behandeln)
        data = _target_render(ref, preset)
        return Response(data, media_type="image/jpeg" if preset["type"] == "jpg" else "image/png",
                        headers={"X-Avatar": p["avatar"], "Last-Modified": time.strftime(
                            "%a, %d %b %Y %H:%M:%S GMT", time.gmtime(p["declined"]))})
    if port is None:
        raise HTTPException(404, "Kein freigegebenes Portrait.")
    data = _target_render(port["id"], preset)
    mime = "image/jpeg" if preset["type"] == "jpg" else "image/png"
    headers = {"Last-Modified": time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime(port["created"])),
               "X-Portrait-Id": port["id"]}
    if is_ai_marked(data):
        # SP-69/81 (AI Act Art. 50): Offenlegung auch für Systeme, die XMP-Metadaten verwerfen
        headers["X-AI-Edited"] = AI_SOURCE_TYPE.rsplit("/", 1)[1]
    return Response(data, media_type=mime, headers=headers)


@app.get("/p/{token}", include_in_schema=False)
def public_image(token: str, request: Request):
    ip = _ip(request)
    if PUBLIC_RATE.blocked(ip):
        raise HTTPException(429)
    PUBLIC_RATE.hit(ip)
    link = apitokens.resolve_link(_auth_con(), token, _need_secret()) if len(token) < 200 else None
    preset = output_presets.get(_auth_con(), link["preset_id"]) if link else None
    if link is None or preset is None:
        raise HTTPException(404)
    resp = _person_image(link["person_id"], preset)
    resp.headers["Cache-Control"] = "public, max-age=3600"  # Intranet-Seiten dürfen eine Stunde zwischenspeichern
    return resp


# Lese-API für Fremdsysteme (Bearer-Token)
def api_client(request: Request) -> int:
    auth_h = request.headers.get("authorization", "")
    tid = apitokens.check_token(_auth_con(), auth_h[7:] if auth_h.lower().startswith("bearer ") else None)
    if tid is None:
        raise HTTPException(401, "Gültiges API-Token nötig (Authorization: Bearer ps_…).")
    if API_RATE.blocked(str(tid)):
        raise HTTPException(429, "Rate-Limit erreicht.")
    API_RATE.hit(str(tid))
    return tid


@app.get("/api/v1/persons")
def v1_persons(group: str | None = None, _tid: int = Depends(api_client)):
    """Aktive Personen mit Kennzeichen, ob ein freigegebenes Portrait vorliegt."""
    return {"persons": [{"id": p["id"], "name": p["name"], "group": p["group"], "unit": p["unit"],
                         "external_id": p["external_id"], "has_portrait": bool(p["latest_approved"]),
                         "portrait_updated": p["latest_approved"],
                         "avatar": (p["avatar"] or None) if p["declined"] and not p["latest_approved"] else None}
                        for p in persons.search(_auth_con(), group=group or None) if not p["exit_date"]]}


@app.get("/api/v1/persons/{ref}/portrait")
def v1_portrait(ref: str, preset: str | None = None, _tid: int = Depends(api_client)):
    """ref: Personen-ID oder "nr:<Personalnummer>"; preset: Profil-ID oder -Name (Standard: erstes Profil)."""
    con = _auth_con()
    if ref.startswith("nr:"):
        row = con.execute("SELECT id FROM persons WHERE external_id = ?", (ref[3:],)).fetchone()
        person_id = row[0] if row else None
    else:
        person_id = int(ref) if ref.isdigit() else None
    presets_all = output_presets.list_all(con)
    pr = next((x for x in presets_all if preset is None or str(x["id"]) == preset or x["name"].lower() == preset.lower()), None)
    if person_id is None or pr is None:
        raise HTTPException(404, "Person oder Ausgabeprofil unbekannt.")
    return _person_image(person_id, pr)


# --- Hintergründe (SP-31) ------------------------------------------------------------------------------
@app.get("/api/backgrounds/preview")
def background_preview(key: str, w: int = 160, _user: User = Depends(current_user)):
    if key not in _presets():
        raise HTTPException(404)
    return Response(render.background_preview(key, BACKGROUNDS, max(40, min(w, 400))), media_type="image/jpeg",
                    headers={"Cache-Control": "private, max-age=60"})


@app.post("/api/admin/backgrounds")
@audited("background.upload", lambda k, r: r["key"])
async def upload_background(file: UploadFile = File(...), name: str = Form(...), replace: bool = Form(False),
                            _admin: User = Depends(require_admin)):
    """Bild-Hintergrund hochladen. Wird dekodiert und neu als JPEG gespeichert (entfernt Metadaten und
    alles, was kein Bild ist); längste Seite höchstens 3000 px."""
    clean = re.sub(r"[^\w -]+", "", name, flags=re.UNICODE).strip()[:40]
    if not clean:
        raise HTTPException(400, "Bitte einen Namen angeben (Buchstaben, Ziffern, Leerzeichen, - _).")
    data = await _read_upload(file)
    try:
        img = load_image(data, 3000)
    except InputError as exc:
        raise HTTPException(422, str(exc)) from exc
    if min(img.shape[:2]) < 400:
        raise HTTPException(422, "Bild zu klein – mindestens 400 px an der kürzeren Seite.")
    target = BACKGROUNDS / f"{clean}.jpg"
    key = f"img:{clean}"
    if (key in _presets() or target.exists()) and not replace:
        raise HTTPException(409, "Ein Hintergrund mit diesem Namen existiert schon.")
    BACKGROUNDS.mkdir(parents=True, exist_ok=True)
    for old in BACKGROUNDS.glob(f"{clean}.*"):  # andere Endung desselben Namens ersetzen
        old.unlink()
    target.write_bytes(encode_image(img, "JPEG", quality=92))
    return {"key": key, "label": clean}


@app.delete("/api/admin/backgrounds/{key:path}")
@audited("background.delete", "key")
def delete_background(key: str, _admin: User = Depends(require_admin)):
    spec = _presets().get(key)
    if spec is None or spec["type"] != "image":
        raise HTTPException(400 if spec else 404, "Nur hochgeladene Bild-Hintergründe können gelöscht werden.")
    (BACKGROUNDS / spec["file"]).unlink(missing_ok=True)
    with _auth_con() as con:  # Profile mit diesem Hintergrund -> Standard-Hintergrund
        con.execute("UPDATE output_presets SET background = '' WHERE background = ?", (key,))
    if appsettings.get(_auth_con(), "default_background") == key:
        appsettings.put(_auth_con(), "default_background", settings.default_background)
    return {"ok": True, "default": _default_bg()}


# --- Admin-Einstellungen (SP-23 Teil 2) ----------------------------------------------------------------
EDITABLE = set(appsettings.DEFAULTS) | set(appsettings.SECRETS)


# --- SP-77: lokale Bild-KI (ComfyUI) prüfen ------------------------------------------------------------------------
@app.post("/api/admin/local-ai/check")
def check_local_ai(body: dict, _admin: User = Depends(require_admin)):
    """Verbindung + GPU + fehlende Modelldateien für einen lokalen Anbieter prüfen (ändert nichts).
    body: provider (comfyui-qwen|comfyui-flux), optional url/workflow (sonst gespeicherte Werte/Vorlage)."""
    provider = body.get("provider") or ""
    if provider not in appsettings.LOCAL_WORKFLOW_KEY:
        raise HTTPException(400, "Unbekannter lokaler Anbieter.")
    con = _auth_con()
    url = (body.get("url") or appsettings.get(con, "local_ai_url") or "").strip()
    if not url:
        raise HTTPException(400, "Bitte die Adresse des ComfyUI-Servers eintragen.")
    wf = (body.get("workflow") or appsettings.get(con, appsettings.LOCAL_WORKFLOW_KEY[provider]) or "").strip()
    if not wf:
        if provider not in enhance_local.TEMPLATES:  # SP-105: eigener Workflow hat keine Vorlage
            raise HTTPException(400, "Eigener Workflow: bitte zuerst den Workflow eintragen.")
        wf = enhance_local.default_workflow(provider)
    try:
        return enhance_local.check(url, wf)
    except enhance_local.LocalAIError as exc:
        raise HTTPException(502, str(exc)) from exc


@app.get("/api/admin/local-ai/template/{provider}")
def local_ai_template(provider: str, _admin: User = Depends(require_admin)):
    """Mitgelieferte Workflow-Vorlage (zum Ansehen/Anpassen in ComfyUI)."""
    if provider not in enhance_local.TEMPLATES:
        raise HTTPException(404)
    return Response(enhance_local.default_workflow(provider), media_type="application/json")


# --- SP-76: Kleidungs-Vorgabebilder (Admin) -------------------------------------------------------------------------
def _refs_dir(style: str) -> Path:
    """SP-79: Ordner der Vorgabebilder eines Stils (404 bei unbekanntem Stil)."""
    if clothing_styles.get(_auth_con(), style) is None:
        raise HTTPException(404, "Unbekannter Kleidungsstil.")
    return clothing_styles.refs_dir(CLOTHING_REFS, style)


@app.get("/api/admin/clothing-refs")
def list_clothing_refs(style: str = clothing_styles.STANDARD, _admin: User = Depends(require_admin)):
    st = clothing_styles.get(_auth_con(), style)
    return {"refs": clothing_refs.names(_refs_dir(style)), "max": clothing_refs.MAX_REFS, "mode": st["mode"]}


@app.post("/api/admin/clothing-refs")
@audited("settings.clothing_ref_add", lambda k, r: r["name"], lambda k, r: {"stil": k["style"]})
async def add_clothing_ref(file: UploadFile = File(...), style: str = Form(clothing_styles.STANDARD),
                           _admin: User = Depends(require_admin)):
    """Vorgabebild hochladen: Gesicht wird abgeschnitten, nur Kleidung bleibt (ADR-032)."""
    d = _refs_dir(style)
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"Bild größer als {settings.max_upload_mb} MB.")
    try:
        return await run_in_threadpool(clothing_refs.add, d, data, settings.models_dir / settings.yunet_model)
    except (clothing_refs.RefError, InputError) as exc:
        raise HTTPException(422, str(exc)) from exc


@app.get("/api/admin/clothing-refs/{name}")
def get_clothing_ref(name: str, style: str = clothing_styles.STANDARD, _admin: User = Depends(require_admin)):
    try:
        return FileResponse(clothing_refs.path(_refs_dir(style), name), media_type="image/png",
                            headers={"Cache-Control": "private, max-age=3600"})
    except KeyError as exc:
        raise HTTPException(404) from exc


@app.delete("/api/admin/clothing-refs/{name}")
@audited("settings.clothing_ref_delete", lambda k, r: k["name"], lambda k, r: {"stil": k["style"]})
def delete_clothing_ref(name: str, style: str = clothing_styles.STANDARD, _admin: User = Depends(require_admin)):
    try:
        clothing_refs.delete(_refs_dir(style), name)
    except KeyError as exc:
        raise HTTPException(404) from exc
    return {"ok": True}


# --- SP-79: Kleidungsstile + Vorauswahl je Bereich (Q19) --------------------------------------------------
def _units() -> list[str]:
    """Alle Bereiche aus dem Verzeichnis (für die Vorauswahl-Tabelle)."""
    rows = _auth_con().execute("SELECT DISTINCT unit FROM persons WHERE unit != '' ORDER BY unit").fetchall()
    return [r[0] for r in rows]


@app.get("/api/clothing-styles")
def list_clothing_styles(person_id: int | None = None, user: User = Depends(current_user)):
    """Stile (ohne Prompts) + für eine Person die im Bereich vorgewählten (Aufnahme-Seite)."""
    con = _auth_con()
    out = {"styles": [{"id": s["id"], "label": s["label"], "variant": clothing_styles.variant(s["id"])}
                      for s in clothing_styles.load(con)]}
    if person_id is not None:
        rec = persons.get(con, person_id)
        if rec is None or not (user.sees_all() or rec["unit"] in user.units):
            raise HTTPException(404)
        out["preselected"] = clothing_styles.for_unit(con, rec["unit"])
    else:
        out["preselected"] = clothing_styles.for_unit(con, "")
    return out


@app.get("/api/admin/clothing-styles")
def get_clothing_styles(_admin: User = Depends(require_admin)):
    con = _auth_con()
    return {"styles": clothing_styles.load(con), "units": _units(), "by_unit": clothing_styles.unit_map(con),
            "max": clothing_styles.MAX_STYLES, "all_units": clothing_styles.ALL_UNITS}


class StylesIn(BaseModel):
    styles: list[dict]


@app.put("/api/admin/clothing-styles")
@audited("settings.clothing_styles", lambda k, r: ", ".join(s["label"] for s in r["styles"]))
def put_clothing_styles(body: StylesIn, _admin: User = Depends(require_admin)):
    """Stile speichern. Ein gelöschter Stil behält seine Vorgabebilder nicht (Ordner wird entfernt); bestehende
    Versionen bleiben am Bild, bis sie dort entfernt werden."""
    con = _auth_con()
    before = {s["id"] for s in clothing_styles.load(con)}
    try:
        styles = clothing_styles.save(con, body.styles)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    for sid in before - {s["id"] for s in styles} - {clothing_styles.STANDARD}:
        shutil.rmtree(clothing_styles.refs_dir(CLOTHING_REFS, sid), ignore_errors=True)
    return {"styles": styles}


class UnitsIn(BaseModel):
    by_unit: dict[str, list[str]]


@app.put("/api/admin/clothing-units")
@audited("settings.clothing_units", lambda k, r: f"{len(r['by_unit'])} Bereiche")
def put_clothing_units(body: UnitsIn, _admin: User = Depends(require_admin)):
    try:
        return {"by_unit": clothing_styles.save_units(_auth_con(), body.by_unit)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


# --- Sicherheits-Check (SP-95) ----------------------------------------------------------------------------
def _security_checks() -> list[dict]:
    """Ampel für den Betrieb im Internet: was ist gut eingestellt, was fehlt? (nur lesend, ohne Geheimnisse)."""
    con = _auth_con()
    users = auth.list_users(con)
    admins = [u for u in users if u["role"] == "admin" and u["active"]]
    no2fa = [u["username"] for u in admins if not (u.get("totp_enabled") or u.get("passkeys"))]
    ext = (appsettings.get(con, "external_url") or "").strip()
    untrusted = sorted(ip for ip in PROXY_SEEN if ip not in _trusted_proxies())
    req2fa = appsettings.get(con, "require_2fa_admin") == "1"

    def c(key, ok, text, fix=""):
        return {"key": key, "ok": bool(ok), "text": text, "fix": "" if ok else fix}
    return [
        c("https", ext.startswith("https://"), f"Externe Adresse über HTTPS ({ext or 'nicht gesetzt'})",
          "Externe Adresse mit https:// eintragen; HTTPS am Reverse-Proxy (NPM) mit gültigem Zertifikat."),
        c("proxy", not untrusted and _trusted_proxies() - {"127.0.0.1"},
          "Reverse-Proxy eingetragen – echte Besucher-IP für Sperren und Rate-Limits",
          "Proxy-IP oben bei „Vertrauenswürdige Reverse-Proxys“ eintragen"
          + (f" (erkannt: {', '.join(untrusted)})" if untrusted else "") + "."),
        c("secret_key", bool(settings.secret_key), "Schlüssel für gespeicherte Geheimnisse gesetzt (PS_SECRET_KEY)",
          "PS_SECRET_KEY in .env setzen (Fernet-Schlüssel), Dienst neu starten."),
        c("require_2fa", req2fa, "Zwei-Faktor-Anmeldung für Admins vorgeschrieben",
          "Oben „Zwei-Faktor-Anmeldung für Admins“ auf „vorgeschrieben“ stellen."),
        c("admins_2fa", not no2fa, f"Alle {len(admins)} Admins haben 2FA eingerichtet",
          f"{len(no2fa)} von {len(admins)} Admins ohne 2FA: {', '.join(no2fa)} – im Profil einrichten "
          "oder nicht benötigte Admin-Konten auf Editor/inaktiv setzen."),
        c("alerts", mailer.configured(con) and any(u["email"] for u in admins),
          "Alarm-Mails möglich (SMTP eingerichtet, Admin mit E-Mail-Adresse)",
          "SMTP unter „E-Mail & Nachrichten“ einrichten und im Profil eine E-Mail-Adresse hinterlegen."),
        c("session", settings.session_hours <= 12, f"Sitzungen enden nach {settings.session_hours:g} h", "PS_SESSION_HOURS ≤ 12"),
    ]


@app.get("/api/admin/security")
def admin_security(_admin: User = Depends(require_admin)):
    since = time.time() - 7 * 86400
    alerts = audit.search(_auth_con(), action="security.", since=since, limit=50)
    return {"checks": _security_checks(), "banned": MONITOR.banned_list(), "recent": list(MONITOR.recent)[-50:][::-1],
            "alerts": alerts, "limits": {"alert": MONITOR.alert_at, "ban": MONITOR.ban_at,
                                         "ban_minutes": MONITOR.ban_s / 60, "window_min": MONITOR.window_s / 60}}


class UnbanIn(BaseModel):
    ip: str


@app.post("/api/admin/security/unban")
@audited("security.unban", lambda k, r: k["body"].ip)
def admin_security_unban(body: UnbanIn, _admin: User = Depends(require_admin)):
    return {"ok": MONITOR.unban(body.ip.strip())}


@app.get("/api/admin/settings")
def get_settings(_admin: User = Depends(require_admin)):
    con = _auth_con()
    cfg = _ai_cfg()
    key_source = "einstellungen" if appsettings.get(con, "openai_api_key", "") else (
        ".env" if settings.openai_api_key else "keiner")
    return {**appsettings.all_public(con), "defaults": appsettings.DEFAULTS,
            "seg_models": appsettings.SEG_MODELS, "seg_effective": _seg_model(), "seg_server_default": settings.seg_model,
            # SP-90: Speicherbremse sichtbar machen (BiRefNet passt nicht in 8 GB -> rechnet isnet)
            "seg_brake": {"now": segment.effective_model(_seg_model(), settings.heavy_min_free_mb),
                          "free_mb": segment.mem_available_mb(), "min_free_mb": settings.heavy_min_free_mb},
            "trusted_proxies_effective": sorted(_trusted_proxies()),
            "proxies_seen": sorted(ip for ip in PROXY_SEEN if ip not in _trusted_proxies()),
            "openai_available": ai_provider.available(cfg),
            "openai_reason": None if ai_provider.available(cfg) else ai_provider.unavailable_reason(cfg),
            "ai_effective": {"enabled": cfg.openai_enabled, "model": ai_provider.model_name(cfg),
                             "key_source": key_source, "env_enabled": settings.openai_enabled},
            "ai_providers": appsettings.PROVIDERS,
            "ai_provider_info": ai_provider.INFO,  # SP-105: Art + Lizenz-/Datenschutzhinweis je Anbieter
            "mail_configured": mailer.configured(con),
            # SP-21: Standardwerte der Prüf-Schwellen + alle Befund-Codes mit Standard-Blockierung
            "quality_defaults": {k: getattr(settings, attr) for k, (attr, _lo, _hi) in appsettings.QUALITY.items()},
            "quality_codes": [{"code": c, "tip": quality.TIPS[c], "blocking_default": c in invites.BLOCKING}
                              for c in quality.TIPS],
            "quality_blocking": sorted(_blocking())}


@app.put("/api/admin/settings")
@audited("settings.update", detail=lambda k, r: {"schluessel": sorted(k["body"])})
def put_settings(body: dict, _admin: User = Depends(require_admin)):
    """Teil-Update. Leerer Wert = zurück auf Standard (bei smtp_password: Passwort entfernen).
    Geheimnisse werden verschlüsselt gespeichert und nie zurückgegeben."""
    global _proxy_cache
    con = _auth_con()
    unknown = set(body) - EDITABLE
    if unknown:
        raise HTTPException(400, f"Unbekannte Einstellung(en): {', '.join(sorted(unknown))}")
    for key, value in body.items():
        value = "" if value is None else str(value).strip()
        if key == "external_url" and value and not re.fullmatch(r"https?://[\w.-]+(:\d+)?(/[\w./-]*)?", value):
            raise HTTPException(400, "Externe Adresse bitte als https://name.domain angeben.")
        if key == "org_name" and (len(value) > 80 or any(ch in value for ch in "\r\n<>")):
            raise HTTPException(400, "Organisationsname: höchstens 80 Zeichen, eine Zeile, ohne < >.")
        if key == "source_url" and value and not re.fullmatch(r"https?://[\w.-]+(:\d+)?(/[\w./~%+-]*)?", value):
            raise HTTPException(400, "Quellcode-Adresse bitte als https://… angeben (z. B. Link zum eigenen Repository).")
        if key == "trusted_proxies" and value and not all(
                re.fullmatch(r"[0-9a-fA-F:.]+", h.strip()) for h in value.split(",")):
            raise HTTPException(400, "Proxy-Adressen: IP-Adressen, mit Komma getrennt.")
        if key == "smtp_port" and value and not value.isdigit():
            raise HTTPException(400, "SMTP-Port muss eine Zahl sein.")
        if key == "smtp_security" and value not in ("", "starttls", "ssl", "none"):
            raise HTTPException(400, "SMTP-Sicherheit: starttls, ssl oder none.")
        if key == "ai_clothing_mode" and value not in ("", "text", "image"):
            raise HTTPException(400, "Kleidungsvorgabe: text (Beschreibung) oder image (Vorgabebild).")
        if key == "ai_enabled" and value not in ("", "0", "1"):
            raise HTTPException(400, "ai_enabled: 1, 0 oder leer.")
        if key == "ai_provider" and value and value not in appsettings.PROVIDERS:
            raise HTTPException(400, f"Unbekannter KI-Anbieter: {value}")
        if key == "ai_provider" and value in appsettings.LOCAL_WORKFLOW_KEY and not (
                body.get("local_ai_url") or appsettings.get(con, "local_ai_url")):
            raise HTTPException(400, "Lokale KI: zuerst die Server-Adresse (ComfyUI) eintragen und testen.")
        if key == "local_ai_url" and value and not re.fullmatch(r"https?://[\w.-]+(:\d+)?/?", value):
            raise HTTPException(400, "Lokale KI: Adresse wie http://192.168.1.20:8188 angeben.")
        if key == "local_ai_timeout" and value and not (value.isdigit() and 30 <= int(value) <= 3600):
            raise HTTPException(400, "Lokale KI: Zeitlimit 30–3600 Sekunden.")
        if key == "ai_provider" and value == "comfyui-custom" and not (
                body.get("local_ai_workflow_custom") or appsettings.get(con, "local_ai_workflow_custom")):
            raise HTTPException(400, "Eigener Workflow: zuerst den Workflow (ComfyUI „Save (API Format)“) eintragen.")
        if key == "ai_provider" and value == "openai-compat" and not (
                body.get("ai_compat_url") or appsettings.get(con, "ai_compat_url")):
            raise HTTPException(400, "Cloud-Dienst: zuerst Adresse, API-Key und Modell eintragen.")
        if key == "ai_compat_url" and value and not re.fullmatch(r"https://[\w.-]+(:\d+)?(/[\w./-]*)?", value):
            # nur https: Fotos gehen über das Internet – unverschlüsselt wäre ein Datenleck
            raise HTTPException(400, "Cloud-Dienst: Adresse bitte als https://… angeben (z. B. https://anbieter.example/v1).")
        if key == "ai_compat_model" and value and not re.fullmatch(r"[\w./:@-]{1,120}", value):
            raise HTTPException(400, "Cloud-Dienst: ungültiger Modellname.")
        if key == "ai_compat_key" and value and (len(value) > 400 or any(c.isspace() for c in value)):
            raise HTTPException(400, "Cloud-Dienst: API-Key ohne Leerzeichen, höchstens 400 Zeichen.")
        if key in ("local_ai_workflow_qwen", "local_ai_workflow_flux", "local_ai_workflow_custom") and value:
            try:
                enhance_local.parse_workflow(value)
            except enhance_local.LocalAIError as exc:
                raise HTTPException(400, str(exc)) from exc
        if key == "ai_model" and value and not re.fullmatch(r"[\w.:-]{1,80}", value):
            raise HTTPException(400, "Ungültiger Modellname.")
        if key in ("openai_api_key", "openai_admin_key") and value and (not value.startswith("sk-") or " " in value):
            raise HTTPException(400, "Ein OpenAI-Key beginnt mit sk- und enthält keine Leerzeichen.")
        if key.startswith("stale_months_") and value and not (value.isdigit() and int(value) <= 240):
            raise HTTPException(400, "Foto veraltet: Monate als ganze Zahl 0–240 (0 = nie).")
        if key in ("stale_notify", "stale_auto_invite") and value not in ("", "0", "1"):
            raise HTTPException(400, "1 oder 0.")
        if key == "exit_grace_days" and value and not (value.isdigit() and int(value) <= 3650):
            raise HTTPException(400, "Nachfrist: ganze Zahl 0–3650 Tage.")
        if key == "print_ai_note" and value not in ("", "0", "1"):
            raise HTTPException(400, "print_ai_note: 1, 0 oder leer.")
        if key == "require_2fa_admin" and value not in ("", "0", "1"):
            raise HTTPException(400, "1 oder 0.")
        if key in ("reminders_enabled",) and value not in ("", "0", "1"):
            raise HTTPException(400, "Erinnerungen: 1 oder 0.")
        if key in ("reminder_first_days", "reminder_interval_days", "reminder_max") and value and not (
                value.isdigit() and 0 < int(value) <= 60):
            raise HTTPException(400, "Erinnerungen: Tage/Anzahl als ganze Zahl 1–60.")
        if key in appsettings.QUALITY and value:
            lo, hi = appsettings.QUALITY[key][1:]
            try:
                ok = lo <= float(value) <= hi
            except ValueError:
                ok = False
            if not ok:
                raise HTTPException(400, f"Prüf-Schwelle {key}: Zahl zwischen {lo:g} und {hi:g}.")
        if key == "q_blocking" and value and value != "-":
            codes = [c.strip() for c in value.split(",") if c.strip()]
            if set(codes) - set(quality.TIPS):
                raise HTTPException(400, f"Unbekannte Befunde: {', '.join(sorted(set(codes) - set(quality.TIPS)))}")
            value = ",".join(sorted(set(codes)))
        if key == "self_service" and value not in ("",) + selfservice.MODES:
            raise HTTPException(400, "Self-Service: 0, manual oder auto.")
        if key == "q_studio_block" and value not in ("", "0", "1"):
            raise HTTPException(400, "1 oder 0.")
        if key == "seg_model" and value and value not in appsettings.SEG_MODELS:
            raise HTTPException(400, "Freistellung: " + " oder ".join(appsettings.SEG_MODELS) + ".")
        if key.startswith("approval_") and value not in ("", "0", "1"):
            raise HTTPException(400, "Freigabe: 1 oder 0.")
        # SP-58b: gilt auch für die Vorlagen je Sprache (mail_body_fr …)
        base = key.rsplit("_", 1)[0] if key.rsplit("_", 1)[-1] in msg_texts.LANGS else key
        if base in msg_texts.NEED_LINK and value and "{link}" not in value:
            raise HTTPException(400, "Die Vorlage muss den Platzhalter {link} enthalten.")
        if key in appsettings.SECRETS:
            try:
                appsettings.put_secret(con, key, value, settings.secret_key)
            except RuntimeError as exc:
                raise HTTPException(500, str(exc)) from exc
        elif value == "" or value == appsettings.DEFAULTS.get(key):
            appsettings.delete(con, key)
        else:
            appsettings.put(con, key, value)
    _proxy_cache = (0.0, set())  # Proxy-Liste sofort neu laden
    if "seg_model" in body:
        # SP-54: nur das neue Hauptmodell + das leichte Modell der KI-Freistellung bleiben geladen (8-GB-Grenze)
        segment.release_except({_seg_model(), settings.cutout_seg_model})
    return get_settings(_admin)


# --- Bild-KI: Verbrauch, Modelle, Kosten (SP-33) ----------------------------------------------------------
@app.get("/api/admin/ai/usage")
def get_ai_usage(_admin: User = Depends(require_admin)):
    return ai_usage.summary(_auth_con())


@app.get("/api/admin/ai/models")
def get_ai_models(_admin: User = Depends(require_admin)):
    """Prüft den Key und liefert die Bildmodelle, die er nutzen darf."""
    cfg = _ai_cfg()
    if not cfg.openai_api_key:
        raise HTTPException(400, "Kein API-Key hinterlegt.")
    try:
        return {"models": enhance_openai.list_image_models(cfg.openai_api_key), "current": cfg.openai_image_model}
    except Exception as exc:  # noqa: BLE001 – Netz/Key-Fehler verständlich melden
        raise HTTPException(502, f"OpenAI-Abfrage fehlgeschlagen: {str(exc)[:200]}") from exc


@app.get("/api/admin/ai/costs")
def get_ai_costs(_admin: User = Depends(require_admin)):
    """Kosten des laufenden Monats laut OpenAI. Braucht einen Admin-Key (normale Keys dürfen das nicht);
    ein Restguthaben gibt OpenAI über keine offizielle API heraus."""
    try:
        admin_key = appsettings.get_secret(_auth_con(), "openai_admin_key", settings.secret_key)
    except Exception:  # noqa: BLE001
        admin_key = ""
    if not admin_key:
        raise HTTPException(400, "Für die Kostenabfrage einen OpenAI-Admin-Key hinterlegen (optional).")
    try:
        return {**enhance_openai.month_costs(admin_key, int(ai_usage.month_start())), "since": ai_usage.month_start()}
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Kostenabfrage fehlgeschlagen: {str(exc)[:200]}") from exc


# --- Anbindungen (SP-43): Aufträge bei Änderungen -------------------------------------------------------
def _target_render(portrait_id: str, preset: dict) -> bytes:
    """Bild im Ausgabeprofil für Anbindungen und öffentliche URL – mit höchster Dateigröße (SP-60)."""
    bg = preset["background"] or _default_bg()

    def one(quality: int, width: int) -> bytes:
        if portrait_id.startswith(targets.AVATAR_PREFIX):   # SP-74: Avatar statt Foto
            return _avatar_render(portrait_id[len(targets.AVATAR_PREFIX):], bg, preset["fmt"], preset["type"], width,
                                  preset["dpi"], quality)
        return render.render(JOBS / portrait_id, bg, preset["fmt"], preset["type"], BACKGROUNDS, settings.eye_center_y,
                             out_width=width, dpi=preset["dpi"], quality=quality,
                             retouch=preset.get("retouch") or "none", prefer=_prefer())[0]
    return output_presets.fit_size(one, preset["quality"], preset["width"], preset.get("max_kb") or 0,
                                   lossy=preset["type"] == "jpg")


def _process_targets() -> dict:
    return targets.process(_auth_con(), settings.secret_key, _target_render)


def _kick_targets() -> None:
    """Warteschlange sofort im Hintergrund abarbeiten (Antwort an den Browser wartet nicht auf SMB/SFTP)."""
    threading.Thread(target=_process_targets, name="targets", daemon=True).start()


def _person_changed(person_id: int | None, event: str | None = None, portrait_id: str | None = None,
                    person: dict | None = None) -> None:
    """Person hat sich geändert -> Ziele abgleichen (+ Webhook-Ereignis). Fehler hier dürfen nie eine Aktion stören."""
    if person_id is None:
        return
    try:
        p = person or persons.get(_auth_con(), person_id)
        payload = {"person": {k: (p or {}).get(k) for k in ("id", "name", "group", "unit", "external_id")},
                   "portrait_id": portrait_id, "ts": time.time()}
        if targets.enqueue_sync(_auth_con(), person_id, (p or {}).get("group"), event, payload):
            _kick_targets()
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Anbindungen: Auftrag fehlgeschlagen")


# --- Hintergrund-Aufgaben (SP-37) ----------------------------------------------------------------------
log = logging.getLogger(__name__)


def _scheduler_tasks() -> dict:
    return {"erinnerungen": lambda con, now: reminders.run(con, now, settings.secret_key, settings.invite_days,
                                                            _default_bg()),
            "austritte": _task_exits,
            "protokoll": lambda con, now: {"entfernt": audit.prune(con, now)},
            "anbindungen": lambda con, now: _process_targets(),
            "veraltet": lambda con, now: stale.run(con, now, settings.secret_key, settings.invite_days, _default_bg())}


def _task_exits(con, now: float) -> dict:
    """SP-40: Personen nach Ablauf der Nachfrist samt Portraits löschen. v1.8: vorher geplante Austritte (Import mit
    Datum in der Zukunft) am Stichtag vermerken."""
    planned = persons.apply_planned_exits(con, now, float(appsettings.get(con, "exit_grace_days") or 30))
    due = persons.due_deletions(con, now)
    names = [persons.get(con, pid)["name"] for pid in due]
    removed = sum(_delete_person(pid)["deleted_portraits"] for pid in due)
    for n in names:
        _audit("system.exit_delete", None, n)
    return {"geloescht_personen": len(due), "geloescht_portraits": removed, "austritte_wirksam": len(planned)}


def _scheduler_tick() -> dict:
    return scheduler.run_all(_auth_con(), _scheduler_tasks())


async def _scheduler_loop() -> None:
    await asyncio.sleep(settings.scheduler_first_delay_s)
    while True:
        try:
            await run_in_threadpool(_scheduler_tick)
        except Exception:  # noqa: BLE001 – Schleife darf nie sterben
            log.exception("Scheduler-Lauf fehlgeschlagen")
        await asyncio.sleep(settings.scheduler_interval_s)


@asynccontextmanager
async def _lifespan(_app):
    """Scheduler mit dem Dienst starten/stoppen. Tests nutzen TestClient ohne "with" -> kein Lifespan -> kein Lauf."""
    task = asyncio.create_task(_scheduler_loop()) if settings.scheduler_enabled else None
    yield
    if task:
        task.cancel()


app.router.lifespan_context = _lifespan


@app.get("/api/admin/audit")
def get_audit(action: str | None = None, user: str | None = None, q: str | None = None, days: float | None = None,
              limit: int = 500, _admin: User = Depends(require_admin)):
    since = time.time() - days * 86400 if days else None
    return {"entries": audit.search(_auth_con(), action or None, user or None, q or None, since, min(limit, 5000)),
            "labels": audit.LABELS}


@app.get("/api/admin/scheduler")
def scheduler_status(_admin: User = Depends(require_admin)):
    return {"enabled": settings.scheduler_enabled, "interval_s": settings.scheduler_interval_s,
            "runs": scheduler.status(_auth_con())}


@app.post("/api/admin/scheduler/run")
def scheduler_run_now(_admin: User = Depends(require_admin)):
    return _scheduler_tick()


class TestMailIn(BaseModel):
    to: str


@app.post("/api/admin/settings/test-mail")
def test_mail(body: TestMailIn, _admin: User = Depends(require_admin)):
    try:
        auth.check_email(body.to)
        res = mailer.send(_auth_con(), settings.secret_key, [("", body.to.strip(), "Portrait Studio: Testmail",
                          "Diese Testmail bestätigt, dass der Mailversand von Portrait Studio funktioniert.")])
    except (ValueError, mailer.MailError) as exc:
        raise HTTPException(400, str(exc)) from exc
    if res.get(body.to.strip()) != "ok":
        raise HTTPException(502, res.get(body.to.strip(), "Versand fehlgeschlagen"))
    return {"ok": True}


class DefaultBgIn(BaseModel):
    key: str


@app.put("/api/admin/default-background")
@audited("background.default", lambda k, r: r["default"])
def set_default_background(body: DefaultBgIn, _admin: User = Depends(require_admin)):
    appsettings.put(_auth_con(), "default_background", _check_bg(body.key))
    return {"default": body.key}


# --- Seiten (nur mit Session; Inhalte kommen über die geschützte API) ------------------------------
PAGES = {"index.html", "dashboard.html", "audit.html", "gallery.html", "invites.html", "persons.html", "profile.html",
         "admin.html", "settings.html", "export.html", "import.html", "aiversions.html"}  # 1.3: eigene Menüpunkte


def _page_route(name: str):
    def handler(request: Request):
        """Oberfläche nur mit Session; sonst zur Anmeldeseite."""
        if auth.session_user(_auth_con(), request.cookies.get(auth.COOKIE)) is None:
            return RedirectResponse("/login.html", status_code=303)
        return FileResponse(STATIC / name, headers={"Cache-Control": "no-store"})
    return handler


# Explizite Routen (kein /{page}-Platzhalter, der /e, /healthz o. Ä. verdecken würde)
app.get("/", include_in_schema=False)(_page_route("index.html"))
for _p in PAGES:
    app.get(f"/{_p}", include_in_schema=False)(_page_route(_p))


# --- SP-28: Self-Service ------------------------------------------------------------------------------
SELF_IP = auth.RateLimiter(10, 3600)
_SELF_ANSWER = ("Danke! Wenn deine Angaben zu unserem Verzeichnis passen, bekommst du in Kürze einen Link per E-Mail "
                "oder die Verwaltung meldet sich bei dir.")


class SelfRequestIn(BaseModel):
    number: str = ""
    last_name: str = ""
    email: str = ""


def _self_mode() -> str:
    return appsettings.get(_auth_con(), "self_service") or "0"


@app.get("/api/self-service")
def self_service_info():
    return {"enabled": _self_mode() != "0", "org": appsettings.org_name(_auth_con())}


@app.post("/api/self-service/request")
def self_service_request(body: SelfRequestIn, request: Request):
    """Öffentlich. Antwort immer gleich (verrät nicht, ob die Person im Verzeichnis steht)."""
    mode = _self_mode()
    if mode == "0":
        raise _perr(404, "unavailable", "Nicht verfügbar.")
    ip = _ip(request)
    if SELF_IP.blocked(ip):
        raise _perr(429, "rate", "Zu viele Anfragen – bitte später erneut versuchen.")
    SELF_IP.hit(ip)
    number, last, mail = body.number.strip()[:40], body.last_name.strip()[:80], body.email.strip()[:120]
    if not ((number and last) or mail):
        raise _perr(400, "self_missing", "Bitte Personalnummer und Nachname oder die E-Mail-Adresse angeben.")
    con = _auth_con()
    pid = selfservice.find_person(con, number, last, mail)
    if pid is None:
        return {"ok": True, "message": _SELF_ANSWER}
    rid = selfservice.create(con, pid)
    persons.set_declined(con, pid, False)  # SP-45: wer selbst ein Foto anfordert, verzichtet nicht mehr
    p = persons.get(con, pid)
    _audit("selfservice.request", None, p["name"], username="(Self-Service)")
    last_auto = selfservice.last_auto_sent(con, pid)
    if (mode == "auto" and p["email"] and mailer.configured(con)
            and (last_auto is None or time.time() - last_auto > selfservice.AUTO_COOLDOWN)):
        # Ersteller:in des Links = erstes aktives Admin-Konto (Ergebnis landet dort in der Galerie/Freigabe)
        owner = con.execute("SELECT id FROM users WHERE role = 'admin' AND active = 1 ORDER BY id").fetchone()
        if owner is None:
            return {"ok": True, "message": _SELF_ANSWER}
        invites.revoke_open_for_person_id(con, pid)
        token, inv = invites.create(con, owner[0], p["name"], p["group"], _default_bg(), settings.invite_days, pid)
        link = _invite_link(request, token)
        values = {"name": p["name"], "link": link,
                  "gueltig_bis": time.strftime("%d.%m.%Y", time.localtime(inv.expires))}
        try:
            subject = _fill(appsettings.message(con, "mail_subject", p["lang"]), values)   # SP-58b: Sprache der Person
            text = _fill(appsettings.message(con, "mail_body", p["lang"]), values)
            res = mailer.send(con, settings.secret_key, [(p["name"], p["email"], subject, text)])
        except mailer.MailError as exc:
            res = {p["email"]: str(exc)}
        if res.get(p["email"]) == "ok":
            selfservice.close(con, rid, "sent", None, "automatisch")
            persons.mark_invited(con, pid, "mail")
    elif mode == "auto" and last_auto is not None and time.time() - last_auto <= selfservice.AUTO_COOLDOWN:
        selfservice.close(con, rid, "dismissed", None, "Abkühlzeit")  # kurz zuvor schon gesendet
    return {"ok": True, "message": _SELF_ANSWER}


# --- Kiosk/Fotobox (SP-59) -------------------------------------------------------------------------
KIOSK_FAIL = auth.RateLimiter(20, 600)   # Fehleingaben je Gerät (kein Durchprobieren des Verzeichnisses)


class KioskSetupIn(BaseModel):
    name: str = ""


class KioskLookupIn(BaseModel):
    number: str = ""
    last_name: str = ""


def _kiosk_device(request: Request) -> tuple[dict, User]:
    d = kiosk.device(_auth_con(), request.cookies.get(kiosk.COOKIE))
    if d is None:
        raise _perr(401, "kiosk_off", "Dieses Gerät ist nicht (mehr) als Kiosk eingerichtet.")
    return d


@app.get("/api/kiosk")
def kiosk_info(request: Request):
    """Öffentlich: Zustand des Geräts für die Kiosk-Seite (eingerichtet? darf hier eingerichtet werden?)."""
    con = _auth_con()
    d = kiosk.device(con, request.cookies.get(kiosk.COOKIE))
    u = auth.session_user(con, request.cookies.get(auth.COOKIE))
    return {"kiosk": d is not None, "name": d[0]["name"] if d else "", "can_setup": bool(u and u.can_edit),
            "org": appsettings.org_name(con)}


@app.post("/api/kiosk/setup")
def kiosk_setup(body: KioskSetupIn, request: Request, response: Response, user: User = Depends(require_editor)):
    """Dieses Gerät als Kiosk einrichten. Die eigene Anmeldung wird dabei beendet: am Tablet bleibt nur der Kiosk."""
    con = _auth_con()
    token, did = kiosk.create(con, body.name, user.id)
    _audit("kiosk.setup", user, body.name.strip()[:60] or "Kiosk")
    auth.delete_session(con, request.cookies.get(auth.COOKIE))
    response.delete_cookie(auth.COOKIE, path="/")
    # SameSite=Strict: das Token geht nie bei Aufrufen von fremden Seiten mit; HttpOnly: kein Zugriff per Script
    response.set_cookie(kiosk.COOKIE, token, max_age=int(kiosk.DEFAULT_DAYS * 86400), httponly=True,
                        samesite="strict", secure=request.url.scheme == "https", path="/")
    return {"ok": True, "id": did}


@app.post("/api/kiosk/lookup")
def kiosk_lookup(body: KioskLookupIn, request: Request):
    """Kiosk: Person per Personalnummer + Nachname finden und eine kurzlebige Einladung für die Aufnahme erzeugen.
    Gefunden werden nur aktive Personen in den Bereichen der einrichtenden Person (wie im Verzeichnis)."""
    dev, owner = _kiosk_device(request)
    key = f"kiosk:{dev['id']}"
    if KIOSK_FAIL.blocked(key):
        raise _perr(429, "rate", "Zu viele Anfragen – bitte später erneut versuchen.")
    number, last = body.number.strip()[:40], body.last_name.strip()[:80]
    if not (number and last):
        raise _perr(400, "kiosk_missing", "Bitte Personalnummer und Nachname angeben.")
    con = _auth_con()
    pid = selfservice.find_person(con, number, last)
    p = persons.get(con, pid) if pid is not None else None
    if p is None or not (owner.sees_all() or p["unit"] in owner.units):
        KIOSK_FAIL.hit(key)
        raise _perr(404, "kiosk_unknown", "Nicht gefunden – bitte Eingabe prüfen oder am Empfang melden.")
    token, _inv = invites.create(con, owner.id, p["name"], p["group"], _default_bg(), kiosk.LINK_MINUTES / 1440, pid)
    kiosk.touch(con, dev["id"])
    _audit("kiosk.invite", owner, p["name"], device=dev["name"])
    return {"token": token}


@app.post("/api/kiosk/leave")
def kiosk_leave(request: Request, response: Response, user: User = Depends(require_editor)):
    """Kiosk auf diesem Gerät beenden (nur angemeldet: Admin oder wer das Gerät eingerichtet hat)."""
    con = _auth_con()
    d = kiosk.device(con, request.cookies.get(kiosk.COOKIE))
    if d is not None:
        kiosk.revoke(con, d[0]["id"], None if user.is_admin else user.id)
        _audit("kiosk.revoke", user, d[0]["name"])
    response.delete_cookie(kiosk.COOKIE, path="/")
    return {"ok": True}


@app.get("/api/kiosk/devices")
def kiosk_devices(user: User = Depends(require_editor)):
    return {"devices": kiosk.list_devices(_auth_con(), None if user.is_admin else user.id)}


@app.post("/api/kiosk/devices/{did}/revoke")
@audited("kiosk.revoke", "did")
def kiosk_revoke(did: int, user: User = Depends(require_editor)):
    if not kiosk.revoke(_auth_con(), did, None if user.is_admin else user.id):
        raise HTTPException(404)
    return {"ok": True}


@app.get("/api/requests")
def list_requests(user: User = Depends(require_editor)):
    return {"requests": selfservice.list_open(_auth_con(), None if user.sees_all() else list(user.units)),
            "mode": _self_mode()}


@app.post("/api/requests/{rid}/dismiss")
@audited("selfservice.dismiss", "rid")
def dismiss_request(rid: int, user: User = Depends(require_editor)):
    visible = {r["id"] for r in selfservice.list_open(_auth_con(), None if user.sees_all() else list(user.units))}
    if rid not in visible:
        raise HTTPException(404)
    selfservice.close(_auth_con(), rid, "dismissed", user.id)
    return {"ok": True}


@app.get("/neu", include_in_schema=False)
def request_page():
    return FileResponse(STATIC / "request.html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                                          "X-Robots-Tag": "noindex"})


@app.get("/kiosk", include_in_schema=False)
def kiosk_page():
    """SP-59: Startbildschirm des Kiosk-Tablets (Einrichten bzw. Personalnummer + Nachname)."""
    return FileResponse(STATIC / "kiosk.html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                                       "X-Robots-Tag": "noindex"})


@app.get("/e", include_in_schema=False)
def invite_page():
    """Aufnahmeseite für Eingeladene. Token steht im Fragment (#) und wird per JS als Header gesendet."""
    return FileResponse(STATIC / "invite.html", headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                                                        "X-Robots-Tag": "noindex"})


@app.get("/howto/{lang}.svg", include_in_schema=False)
def howto_film(lang: str):
    """SP-58b: Erklärfilm in der Sprache der Einladungsseite (öffentlich wie /howto.svg; unbekannt -> Deutsch)."""
    return Response(howto.render(lang), media_type="image/svg+xml", headers={"Cache-Control": "public, max-age=3600"})


app.mount("/", StaticFiles(directory=STATIC, html=False), name="static")
