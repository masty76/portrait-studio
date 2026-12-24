"""SP-16: Benutzerverwaltung auf der Kommandozeile (bis das Admin-GUI aus SP-23 existiert).

Aufruf (im Projektverzeichnis):
  .venv/bin/python -m scripts.users add <name> [--admin | --viewer]   # Passwort wird erzeugt und EINMAL angezeigt
  .venv/bin/python -m scripts.users add <name> --password-stdin < datei
  .venv/bin/python -m scripts.users passwd <name>           # neues Zufallspasswort, beendet alle Sessions
  .venv/bin/python -m scripts.users list | disable <name> | enable <name> | delete <name>
  .venv/bin/python -m scripts.users reset-2fa <name>        # SP-97: Notfall, wenn Handy UND Codes fehlen
Der 2FA-Reset ist bewusst nur hier (Shell-Zugang zum Server = höchste Berechtigung) und nicht über das Web möglich;
er schaltet die Zwei-Faktor-Anmeldung aus, löscht die Wiederherstellungscodes und beendet alle Sessions der Person.
Passwörter werden nie gespeichert oder geloggt, nur ihr scrypt-Hash (portrait_studio/auth.py).
"""
import argparse
import secrets
import sqlite3
import sys
from datetime import datetime

from portrait_studio import auth
from portrait_studio.config import settings


def _new_password() -> str:
    # 18 Zeichen URL-sicher (~108 bit) – gut abtippbar, kein Sonderzeichen-Ärger auf dem Handy
    return secrets.token_urlsafe(14)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="scripts.users", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("name"); a.add_argument("--admin", action="store_true")
    a.add_argument("--viewer", action="store_true", help="nur ansehen/exportieren (SP-42)")
    a.add_argument("--password-stdin", action="store_true")
    p = sub.add_parser("passwd"); p.add_argument("name"); p.add_argument("--password-stdin", action="store_true")
    sub.add_parser("list")
    for c in ("disable", "enable", "delete", "reset-2fa"):
        sub.add_parser(c).add_argument("name")
    args = ap.parse_args(argv)
    con = auth.connect(settings.auth_db)

    def password() -> tuple[str, bool]:
        if getattr(args, "password_stdin", False):
            return sys.stdin.readline().rstrip("\n"), False
        return _new_password(), True

    try:
        if args.cmd == "add":
            pw, generated = password()
            role = "admin" if args.admin else "viewer" if args.viewer else "editor"
            auth.add_user(con, args.name, pw, role)
            print(f"Benutzer '{args.name}' angelegt ({role}).")
            if generated:
                print(f"Passwort (nur jetzt sichtbar): {pw}")
        elif args.cmd == "passwd":
            pw, generated = password()
            auth.set_password(con, args.name, pw)
            print(f"Passwort für '{args.name}' geändert, alle Sessions beendet.")
            if generated:
                print(f"Neues Passwort (nur jetzt sichtbar): {pw}")
        elif args.cmd == "list":
            for u in auth.list_users(con):
                when = datetime.fromtimestamp(u["created"]).strftime("%Y-%m-%d")
                print(f"{u['username']:<20} {u['role']:<6} {'aktiv' if u['active'] else 'gesperrt':<9} seit {when}")
        elif args.cmd in ("disable", "enable"):
            auth.set_active(con, args.name, args.cmd == "enable")
            print(f"'{args.name}' {'entsperrt' if args.cmd == 'enable' else 'gesperrt (Sessions beendet)'}.")
        elif args.cmd == "reset-2fa":
            auth.reset_2fa(con, args.name)
            print(f"Zwei-Faktor-Anmeldung für '{args.name}' zurückgesetzt, alle Sessions beendet. "
                  "Bitte nach der Anmeldung im Profil neu einrichten.")
        elif args.cmd == "delete":
            auth.delete_user(con, args.name)
            print(f"'{args.name}' gelöscht.")
    except KeyError:
        print(f"Unbekannter Benutzer: {args.name}", file=sys.stderr)
        return 1
    except (ValueError, sqlite3.IntegrityError) as exc:
        print(f"Fehler: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
