"""SP-24: E-Mail-Versand über SMTP (Q7: Server in den Admin-Einstellungen konfigurierbar).

Liest Host/Port/Sicherheit/Benutzer/Absender aus ``appsettings``; das Passwort verschlüsselt (appsettings.SECRETS).
``send`` baut eine reine Text-Mail (UTF-8). Keine Warteschlange: Versand synchron mit Timeout; Fehler werden an
den Aufrufer gemeldet (pro Empfänger), damit die Oberfläche zeigen kann, was nicht ging.
"""
from __future__ import annotations

import logging
import smtplib
import sqlite3
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from . import appsettings

log = logging.getLogger(__name__)


class MailError(Exception):
    pass


def configured(con: sqlite3.Connection) -> bool:
    return bool(appsettings.get(con, "smtp_host") and appsettings.get(con, "smtp_from"))


def _connect(con: sqlite3.Connection, secret_key: str | None) -> smtplib.SMTP:
    host = appsettings.get(con, "smtp_host")
    if not host:
        raise MailError("SMTP-Server ist nicht eingerichtet (Einstellungen → E-Mail).")
    port = int(appsettings.get(con, "smtp_port") or 587)
    sec = appsettings.get(con, "smtp_security")
    ctx = ssl.create_default_context()
    try:
        smtp = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx) if sec == "ssl" else smtplib.SMTP(host, port, timeout=20)
        if sec == "starttls":
            smtp.starttls(context=ctx)
        user = appsettings.get(con, "smtp_user")
        if user:
            smtp.login(user, appsettings.get_secret(con, "smtp_password", secret_key))
        return smtp
    except smtplib.SMTPAuthenticationError as exc:
        log.warning("SMTP-Anmeldung abgelehnt (%s:%s, Benutzer %s): %s", host, port, appsettings.get(con, "smtp_user"), exc)
        raise MailError("Anmeldung am Mailserver abgelehnt – Benutzer/Passwort prüfen.") from exc
    except (OSError, smtplib.SMTPException) as exc:
        log.warning("SMTP-Verbindung fehlgeschlagen (%s:%s, %s): %s", host, port, sec, exc)
        hint = " – Port/Verschlüsselung prüfen (z. B. 465 + SSL/TLS)." if isinstance(exc, ConnectionRefusedError) else ""
        raise MailError(f"Verbindung zum Mailserver {host}:{port} fehlgeschlagen: {exc}{hint}") from exc


def test_connection(con: sqlite3.Connection, secret_key: str | None) -> None:
    _connect(con, secret_key).quit()


def send(con: sqlite3.Connection, secret_key: str | None, messages: list[tuple[str, str, str, str]]) -> dict[str, str]:
    """messages: (empfänger_name, empfänger_adresse, betreff, text). Eine Verbindung für alle.
    Rückgabe: {adresse: "ok" | Fehlertext}."""
    sender = appsettings.get(con, "smtp_from")
    if not sender:
        raise MailError("Absenderadresse fehlt (Einstellungen → E-Mail).")
    results: dict[str, str] = {}
    smtp = _connect(con, secret_key)
    try:
        for name, addr, subject, body in messages:
            msg = EmailMessage()
            msg["From"] = formataddr(("Portrait-Studio", sender))
            msg["To"] = formataddr((name, addr))
            msg["Subject"] = subject
            msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
            msg.set_content(body)
            try:
                smtp.send_message(msg)
                results[addr] = "ok"
            except smtplib.SMTPException as exc:
                results[addr] = f"Fehler: {exc}"
    finally:
        try:
            smtp.quit()
        except smtplib.SMTPException:
            pass
    return results
