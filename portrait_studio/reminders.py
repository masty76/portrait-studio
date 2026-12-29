"""SP-37: Automatische Erinnerungen per E-Mail, solange kein Foto abgegeben ist.

Regeln (Einstellungen, appsettings): ``reminders_enabled``, erste Erinnerung ``reminder_first_days`` nach dem Versand,
danach alle ``reminder_interval_days``, höchstens ``reminder_max``. Erinnert werden offene Einladungen mit Verknüpfung
zum Verzeichnis, deren Person eine E-Mail-Adresse hat. Da Tokens nur gehasht gespeichert sind, enthält jede Erinnerung
einen NEUEN Link; der alte wird erst nach erfolgreichem Versand zurückgezogen (bei Fehler bleibt er gültig).
Personen ohne E-Mail (nur WhatsApp) werden nicht automatisch erinnert, sondern im Verzeichnis als
"Erinnerung fällig" angezeigt (``due_person_ids``) – WhatsApp lässt sich ohne Business-API nicht automatisch senden.
"""
from __future__ import annotations

import sqlite3
import time

from . import appsettings, invites, mailer, persons

DAY = 86400.0


def _cfg(con: sqlite3.Connection) -> dict:
    def num(key: str, default: float) -> float:
        try:
            return float(appsettings.get(con, key) or default)
        except ValueError:
            return default
    return {"enabled": appsettings.get(con, "reminders_enabled") == "1", "first": num("reminder_first_days", 3),
            "interval": num("reminder_interval_days", 4), "max": int(num("reminder_max", 3))}


def is_due(inv: invites.Invite, now: float, first: float, interval: float, max_n: int) -> bool:
    if inv.reminders_sent >= max_n:
        return False
    ref = inv.last_reminder or inv.created
    wait = first if inv.reminders_sent == 0 else interval
    return now >= ref + wait * DAY


def _open_person_invites(con: sqlite3.Connection, now: float) -> list[invites.Invite]:
    return [i for i in invites.list_for(con, None)
            if i.person_id and not i.used and not i.revoked and i.expires > now]


def due_person_ids(con: sqlite3.Connection, now: float | None = None, without_email: bool = True) -> set[int]:
    """Personen, deren Erinnerung fällig ist (für die Anzeige; Standard: nur solche ohne E-Mail)."""
    now = time.time() if now is None else now
    c = _cfg(con)
    out = set()
    for inv in _open_person_invites(con, now):
        if is_due(inv, now, c["first"], c["interval"], c["max"]):
            p = persons.get(con, inv.person_id)
            if p and not p.get("exit_date") and not p.get("declined") and (not without_email or not p["email"]):
                out.add(p["id"])
    return out


def _fill(template: str, values: dict[str, str]) -> str:
    return appsettings.fill(template, values, ("name", "link", "gueltig_bis", "organisation"))


def run(con: sqlite3.Connection, now: float, secret_key: str | None, invite_days: float, background: str) -> dict:
    """Fällige Erinnerungen senden. Rückgabe: Zähler + Fehler (für Statusanzeige)."""
    c = _cfg(con)
    if not c["enabled"]:
        return {"enabled": False}
    base = (appsettings.get(con, "external_url") or "").strip().rstrip("/")
    due = [(inv, persons.get(con, inv.person_id)) for inv in _open_person_invites(con, now)
           if is_due(inv, now, c["first"], c["interval"], c["max"])]
    # SP-40/45: Ausgetretene und Personen, die auf ein Foto verzichten, nie erinnern
    due = [(inv, p) for inv, p in due if p and p["email"] and not p.get("exit_date") and not p.get("declined")]
    if not due:
        return {"sent": 0, "due_without_email": len(due_person_ids(con, now))}
    if not base:
        raise RuntimeError("Externe Adresse fehlt (Einstellungen → Allgemein) – Erinnerungen brauchen sie für den Link.")
    if not mailer.configured(con):
        raise RuntimeError("E-Mail ist nicht eingerichtet – Erinnerungen können nicht gesendet werden.")
    msgs, pairs = [], []
    for inv, p in due:
        token, new = invites.create(con, inv.created_by, p["name"], p["group"], background, invite_days, p["id"],
                                    reminders_sent=inv.reminders_sent + 1, now=now)
        values = {"name": p["name"], "link": f"{base}/e#{token}", "organisation": appsettings.org_name(con),
                  "gueltig_bis": time.strftime("%d.%m.%Y", time.localtime(new.expires))}
        msgs.append((p["name"], p["email"], _fill(appsettings.message(con, "reminder_subject", p.get("lang")), values),
                     _fill(appsettings.message(con, "reminder_body", p.get("lang")), values)))
        pairs.append((inv, new, p))
    try:
        sent = mailer.send(con, secret_key, msgs)
    except mailer.MailError as exc:
        sent = {p["email"]: str(exc) for _, _, p in pairs}
    ok, errors = 0, []
    for old, new, p in pairs:
        if sent.get(p["email"]) == "ok":
            invites.revoke(con, old.id)       # erst jetzt: alter Link ungültig, neuer gilt
            persons.mark_invited(con, p["id"], "erinnerung")
            ok += 1
        else:
            invites.revoke(con, new.id)       # Versand fehlgeschlagen -> neuen Link verwerfen, alter bleibt
            errors.append(f"{p['name']}: {sent.get(p['email'], 'nicht gesendet')}")
    return {"sent": ok, "errors": errors, "due_without_email": len(due_person_ids(con, now))}
