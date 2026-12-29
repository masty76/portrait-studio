"""SP-41: "Foto veraltet" – Portraits regelmäßig erneuern (besonders Bewohnende: Identifikation auf Medikamenten).

Eine aktive Person gilt als veraltet, wenn ihr neuestes FREIGEGEBENES Portrait älter ist als
``stale_months_<gruppe>`` (Einstellung; Personen ganz ohne Portrait zählen als "kein Portrait", nicht als veraltet).
Scheduler-Aufgabe ``run``: höchstens einmal pro Woche eine Hinweis-Mail an alle Admins mit E-Mail-Adresse
(Liste je Gruppe), optional automatisch neue Einladungen an veraltete Personen mit E-Mail ohne offenen Link.
"""
from __future__ import annotations

import re
import sqlite3
import time

from . import appsettings, auth, invites, mailer, persons

MONTH = 30.44 * 86400
WEEK = 7 * 86400


def months_for(con: sqlite3.Connection, group: str) -> float:
    try:
        return float(appsettings.get(con, f"stale_months_{group}") or 0)
    except ValueError:
        return 0.0


def is_stale(p: dict, now: float, months: float) -> bool:
    return bool(months and not p.get("exit_date") and not p.get("declined") and p.get("latest_approved")
                and p["latest_approved"] < now - months * MONTH)


def stale_persons(con: sqlite3.Connection, now: float | None = None) -> list[dict]:
    now = time.time() if now is None else now
    limits = {g: months_for(con, g) for g in persons.GROUPS}
    return [p for p in persons.search(con) if is_stale(p, now, limits.get(p["group"], 0))]


def _fill(template: str, values: dict[str, str]) -> str:
    return re.sub(r"\{(name|link|gueltig_bis)\}", lambda m: values.get(m.group(1), ""), template)


def run(con: sqlite3.Connection, now: float, secret_key: str | None, invite_days: float, background: str) -> dict:
    stale = stale_persons(con, now)
    out: dict = {"veraltet": len(stale)}
    if not stale:
        return out
    # 1) Optional: automatisch neue Einladung (nur mit E-Mail, nur ohne offenen Link)
    admin_ids = [u["id"] for u in auth.list_users(con) if u["role"] == "admin" and u["active"]]
    if appsettings.get(con, "stale_auto_invite") == "1" and mailer.configured(con) and admin_ids:
        base = (appsettings.get(con, "external_url") or "").strip().rstrip("/")
        msgs, created = [], []
        for p in stale:
            if p["email"] and not p["open_invites"] and base:
                # Einladung gehört dem ersten Admin (Fremdschlüssel auf users; erscheint in dessen Liste)
                token, inv = invites.create(con, admin_ids[0], p["name"], p["group"], background, invite_days,
                                            p["id"], now=now)
                values = {"name": p["name"], "link": f"{base}/e#{token}",
                          "gueltig_bis": time.strftime("%d.%m.%Y", time.localtime(inv.expires))}
                msgs.append((p["name"], p["email"], _fill(appsettings.message(con, "mail_subject", p.get("lang")), values),
                             _fill(appsettings.message(con, "mail_body", p.get("lang")), values)))
                created.append((inv, p))
        if msgs:
            try:
                sent = mailer.send(con, secret_key, msgs)
            except mailer.MailError as exc:
                sent = {p["email"]: str(exc) for _, p in created}
            ok = 0
            for inv, p in created:
                if sent.get(p["email"]) == "ok":
                    persons.mark_invited(con, p["id"], "veraltet")
                    ok += 1
                else:
                    invites.revoke(con, inv.id)
            out["neu_eingeladen"] = ok
    # 2) Wöchentliche Hinweis-Mail an Admins
    last = float(appsettings.get(con, "stale_last_notify", "0") or 0)
    if appsettings.get(con, "stale_notify") == "1" and now - last >= WEEK and mailer.configured(con):
        admins = [u for u in auth.list_users(con) if u["role"] == "admin" and u["active"] and u["email"]]
        if admins:
            lines = []
            for g, label in (("bewohnende", "Bewohnende"), ("mitarbeitende", "Mitarbeitende")):
                ps = [p for p in stale if p["group"] == g]
                if ps:
                    lines.append(f"{label} ({len(ps)}):")
                    lines += [f"  - {p['name']}" + (f" ({p['unit']})" if p["unit"] else "") +
                              f", Foto vom {time.strftime('%d.%m.%Y', time.localtime(p['latest_approved']))}" for p in ps]
                    lines.append("")
            body = ("Folgende Portrait-Fotos sind älter als eingestellt und sollten erneuert werden:\n\n" + "\n".join(lines)
                    + "\nIm Portrait Studio: Verzeichnis → Filter „Foto veraltet“ → auswählen → Link senden.")
            try:
                mailer.send(con, secret_key, [(u["display_name"] or u["username"], u["email"],
                                               f"Portrait Studio: {len(stale)} Foto(s) veraltet", body) for u in admins])
                appsettings.put(con, "stale_last_notify", str(now))
                out["hinweis_an_admins"] = len(admins)
            except mailer.MailError as exc:
                out["hinweis_fehler"] = str(exc)
    return out
