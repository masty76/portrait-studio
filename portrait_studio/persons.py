"""SP-32: Personenverzeichnis (Mitarbeitende + Bewohnende) mit Import aus CSV/Excel.

Eine Person hat Vorname, Nachname (``name`` = "Vorname Nachname" als Anzeigename, wird abgeleitet), Gruppe,
Nummer (``external_id``, Personal-/Bewohnernummer = fachlicher Schlüssel), Abteilung/Wohnbereich, E-Mail, Mobilnummer.

SP-62 (Verzeichnis im Lead, ADR-026): Personen werden zuerst im Verzeichnis erfasst – dort ist die Nummer Pflicht
(``require_number``). Einzige Ausnahme ist die Aufnahme im Studio: Dort kann eine Person nur mit Vor-/Nachname
angelegt werden; die Nummer wird nachgetragen (von Hand oder beim nächsten Import über den Namen verknüpft).
Portraits und Einladungen verweisen per ``person_id`` auf sie (Austritt löscht so zuverlässig alle Bilder, nicht
mehr über den Namen). Import: CSV (Trennzeichen/Kodierung automatisch) oder XLSX; Spalten werden anhand typischer
Überschriften erkannt und können in der Oberfläche umgemappt werden. Abgleich mit Bestehenden:
Personalnummer -> E-Mail -> Name+Gruppe (sonst neu anlegen).
"""
from __future__ import annotations

import csv
import io
import re
import sqlite3
import time

GROUPS = ("mitarbeitende", "bewohnende")
FIELDS = ("name", "first_name", "last_name", "group", "external_id", "unit", "email", "phone")
# v1.8 (2026-12-15): Import kann zusätzlich Eintritts-/Austrittsdatum übernehmen
IMPORT_FIELDS = (*FIELDS, "entry_date", "exit_date", "lang")
# SP-58b (b4): Sprache der Person für Nachrichten und Einladungsseite; "" = Standard (Deutsch bzw. Browser)
LANGS = ("de", "fr", "it", "en")
_LANG_WORDS = {"de": ("de", "d", "deu", "ger", "deutsch", "german", "allemand", "tedesco"),
               "fr": ("fr", "f", "fra", "fre", "francais", "franzosisch", "french", "franzoesisch", "francese"),
               "it": ("it", "i", "ita", "italiano", "italienisch", "italian", "italien"),
               "en": ("en", "e", "eng", "englisch", "english", "anglais", "inglese")}

SCHEMA = """
CREATE TABLE IF NOT EXISTS persons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,   -- AUTOINCREMENT: IDs gelöschter Personen nie wiederverwenden (ADR-009)
    name TEXT NOT NULL,                     -- Anzeigename "Vorname Nachname" (abgeleitet, SP-62)
    first_name TEXT NOT NULL DEFAULT '',
    last_name TEXT NOT NULL DEFAULT '',
    grp TEXT NOT NULL,
    external_id TEXT,                       -- Personal-/Bewohnernummer aus dem Quellsystem
    unit TEXT NOT NULL DEFAULT '',          -- Abteilung / Wohnbereich
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    created REAL NOT NULL,
    updated REAL NOT NULL,
    last_invited REAL,
    last_invite_channel TEXT,
    exit_date REAL,                         -- SP-40: Austritt (Zeitpunkt), NULL = aktiv
    delete_after REAL,                      -- SP-40: danach löscht der Scheduler Person + Portraits
    declined REAL                           -- SP-45: Person verzichtet auf ein Foto (Zeitpunkt), NULL = nein
);
CREATE UNIQUE INDEX IF NOT EXISTS persons_extid ON persons(external_id) WHERE external_id IS NOT NULL AND external_id != '';
"""
_COLS = ("id", "name", "first_name", "last_name", "grp", "external_id", "unit", "email", "phone", "created", "updated",
         "last_invited", "last_invite_channel", "exit_date", "delete_after", "declined",
         "entry_date", "planned_exit",  # v1.8: Eintritt; künftiger Austritt (wirkt am Stichtag, Scheduler)
         "avatar",  # SP-57: gewählter Standard-Avatar bei Verzicht ('' = keiner, sonst f/m/n, siehe avatar.KINDS)
         "avatar_exported",  # SP-74/SP-79: Avatar zuletzt exportiert (Export „nur neue“), NULL = noch nie
         "lang")  # SP-58b: Sprache für Nachrichten ('' = Standard), siehe LANGS


def init(con: sqlite3.Connection) -> None:
    con.executescript(SCHEMA)
    # person_id an Portraits und Einladungen nachrüsten (bestehende DBs)
    for table in ("portraits", "invites"):
        cols = {r[1] for r in con.execute(f"PRAGMA table_info({table})")}
        if cols and "person_id" not in cols:
            con.execute(f"ALTER TABLE {table} ADD COLUMN person_id INTEGER REFERENCES persons(id) ON DELETE SET NULL")
    have = {r[1] for r in con.execute("PRAGMA table_info(persons)")}
    for col in ("exit_date", "delete_after", "declined", "entry_date", "planned_exit",  # SP-40, SP-45, v1.8
                "avatar_exported"):                                                    # SP-74
        if col not in have:
            con.execute(f"ALTER TABLE persons ADD COLUMN {col} REAL")
    if "lang" not in have:  # SP-58b (b4)
        con.execute("ALTER TABLE persons ADD COLUMN lang TEXT NOT NULL DEFAULT ''")
    if "avatar" not in have:  # SP-57
        con.execute("ALTER TABLE persons ADD COLUMN avatar TEXT NOT NULL DEFAULT ''")
    if "first_name" not in have:  # SP-62: Vor-/Nachname getrennt; Bestand aus dem Namen ableiten (letztes Wort = Nachname)
        con.execute("ALTER TABLE persons ADD COLUMN first_name TEXT NOT NULL DEFAULT ''")
        con.execute("ALTER TABLE persons ADD COLUMN last_name TEXT NOT NULL DEFAULT ''")
        for pid, name in con.execute("SELECT id, name FROM persons").fetchall():
            first, last = split_name(name)
            con.execute("UPDATE persons SET first_name = ?, last_name = ? WHERE id = ?", (first, last, pid))
    con.commit()


def split_name(name: str) -> tuple[str, str]:
    """"Erika Maria Muster" -> ("Erika Maria", "Muster"). Nur für Altbestand/Import mit einer Namensspalte;
    mehrteilige Nachnamen ("van der Berg") lassen sich danach im Verzeichnis korrigieren."""
    parts = " ".join((name or "").split()).split(" ")
    if len(parts) < 2:
        return "", parts[0] if parts else ""
    return " ".join(parts[:-1]), parts[-1]


def full_name(first: str, last: str) -> str:
    return " ".join(x for x in (" ".join((first or "").split()), " ".join((last or "").split())) if x)


# --- Austritt mit Nachfrist (SP-40) ----------------------------------------------------------------
def set_exit(con: sqlite3.Connection, pid: int, exit_ts: float, grace_days: float) -> None:
    """Austritt vermerken; Löschung nach Nachfrist (ab Austrittsdatum gerechnet)."""
    with con:
        n = con.execute("UPDATE persons SET exit_date = ?, delete_after = ?, updated = ? WHERE id = ?",
                        (exit_ts, exit_ts + grace_days * 86400, time.time(), pid)).rowcount
    if not n:
        raise KeyError(pid)


def undo_exit(con: sqlite3.Connection, pid: int) -> None:
    with con:
        n = con.execute("UPDATE persons SET exit_date = NULL, delete_after = NULL, planned_exit = NULL, updated = ? "
                        "WHERE id = ?",
                        (time.time(), pid)).rowcount
    if not n:
        raise KeyError(pid)


# --- "Kein Foto" (SP-45) ---------------------------------------------------------------------------
AVATARS = ("", "f", "m", "n")  # SP-57: kein Avatar / weiblich / männlich / neutral (Zeichnung in avatar.py)


def set_declined(con: sqlite3.Connection, pid: int, declined: bool, now: float | None = None,
                 avatar: str | None = None) -> None:
    """Verzicht vermerken/aufheben. Verzichtende werden nicht erinnert und nicht als "veraltet" eingeladen;
    ein neuer Link durch die Verwaltung bleibt möglich (Person kann es sich anders überlegen).
    avatar (SP-57): beim Verzicht gewählter Standard-Avatar (None = unverändert). Aufheben löscht die Wahl."""
    if avatar is not None and avatar not in AVATARS:
        raise ValueError("Avatar muss f, m, n oder leer sein")
    ts = (time.time() if now is None else now) if declined else None
    with con:
        # erneutes Vermerken (z. B. nur Avatar ändern) lässt das ursprüngliche Verzichtsdatum stehen
        n = con.execute("UPDATE persons SET declined = CASE WHEN ? IS NULL THEN NULL ELSE COALESCE(declined, ?) END, "
                        "updated = ? WHERE id = ?", (ts, ts, time.time(), pid)).rowcount
        if n and (not declined or avatar is not None):
            # neuer/anderer Avatar gilt beim Export „nur neue“ wieder als neu
            con.execute("UPDATE persons SET avatar = ?, avatar_exported = CASE WHEN avatar = ? THEN avatar_exported "
                        "ELSE NULL END WHERE id = ?", (avatar if declined else "", avatar if declined else "", pid))
    if not n:
        raise KeyError(pid)


def avatar_persons(con: sqlite3.Connection, units: list[str] | tuple[str, ...] | None = None,
                   group: str | None = None, only_new: bool = False) -> list[dict]:
    """SP-74/SP-79: Personen, für die statt eines Fotos ihr Avatar ausgegeben wird – Verzicht mit gewähltem Avatar,
    aktiv (nicht ausgetreten), ohne freigegebenes Portrait. units wie ``search`` (None = alle)."""
    where = ["p.declined IS NOT NULL", "p.avatar != ''", "p.exit_date IS NULL",
             "NOT EXISTS (SELECT 1 FROM portraits r WHERE r.person_id = p.id AND r.status = 'approved')"]
    args: list = []
    if units is not None:
        where.append(f"p.unit IN ({', '.join('?' * len(units)) or 'NULL'})")
        args += list(units)
    if group:
        where.append("p.grp = ?")
        args.append(group)
    if only_new:
        where.append("p.avatar_exported IS NULL")
    sql = f"SELECT {', '.join('p.' + c for c in _COLS)} FROM persons p WHERE {' AND '.join(where)} ORDER BY p.name"
    return [_row(r) for r in con.execute(sql, args).fetchall()]


def mark_avatar_exported(con: sqlite3.Connection, ids: list[int]) -> None:
    now = time.time()
    with con:
        con.executemany("UPDATE persons SET avatar_exported = ? WHERE id = ?", [(now, i) for i in ids])


def apply_planned_exits(con: sqlite3.Connection, now: float, grace_days: float) -> list[int]:
    """v1.8: geplante Austritte (aus dem Import, Datum in der Zukunft) am Stichtag wirksam machen."""
    due = [r[0] for r in con.execute("SELECT id, planned_exit FROM persons WHERE planned_exit IS NOT NULL "
                                     "AND planned_exit <= ? AND exit_date IS NULL", (now,)).fetchall()]
    for pid in due:
        ts = con.execute("SELECT planned_exit FROM persons WHERE id = ?", (pid,)).fetchone()[0]
        set_exit(con, pid, ts, grace_days)
    with con:
        con.execute("UPDATE persons SET planned_exit = NULL WHERE planned_exit IS NOT NULL AND exit_date IS NOT NULL")
    return due


def parse_date(raw: str) -> float | None:
    """Datum aus Excel/CSV -> Zeitstempel (lokale Mitternacht). Leer -> None, unlesbar -> ValueError.
    Erkennt 31.12.2026, 31.12.26, 2026-12-31, „2026-12-31 00:00:00“ (Excel-Datumszelle) und Excel-Seriennummern."""
    import datetime as dt
    s = (raw or "").strip()
    if not s:
        return None
    if re.fullmatch(r"\d{4,5}(\.0+)?", s):  # Excel-Seriennummer (Zelle als Zahl formatiert)
        d = dt.date(1899, 12, 30) + dt.timedelta(days=int(float(s)))
    else:
        s = s.split(" ")[0].split("T")[0]
        for fmt in ("%d.%m.%Y", "%d.%m.%y", "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
            try:
                d = dt.datetime.strptime(s, fmt).date()
                break
            except ValueError:
                continue
        else:
            raise ValueError(f"Datum „{raw}“ nicht lesbar (z. B. 31.12.2026)")
    return time.mktime(d.timetuple())


def exited_ids(con: sqlite3.Connection) -> set[int]:
    return {r[0] for r in con.execute("SELECT id FROM persons WHERE exit_date IS NOT NULL")}


def due_deletions(con: sqlite3.Connection, now: float) -> list[int]:
    return [r[0] for r in con.execute("SELECT id FROM persons WHERE delete_after IS NOT NULL AND delete_after <= ?",
                                      (now,))]


def norm(s: str) -> str:
    return " ".join((s or "").split()).casefold()


def clean_email(email: str) -> str:
    email = (email or "").strip()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise ValueError(f"Ungültige E-Mail-Adresse: {email}")
    return email


def clean_phone(phone: str) -> str:
    phone = re.sub(r"[^\d+]", "", (phone or "").strip())
    if phone and not re.fullmatch(r"\+?\d{6,16}", phone):
        raise ValueError(f"Ungültige Telefonnummer: {phone}")
    return phone


def whatsapp_number(phone: str, country: str = "41") -> str:
    """Für wa.me: internationale Nummer ohne + und führende Nullen (CH-Standard: 079… -> 4179…)."""
    p = re.sub(r"[^\d+]", "", phone or "")
    if p.startswith("+"):
        return p[1:]
    if p.startswith("00"):
        return p[2:]
    if p.startswith("0"):
        return country + p[1:]
    return p


def _row(r) -> dict:
    d = dict(zip(_COLS, r, strict=True))
    d["group"] = d.pop("grp")
    return d


def get(con: sqlite3.Connection, pid: int) -> dict | None:
    r = con.execute(f"SELECT {', '.join(_COLS)} FROM persons WHERE id = ?", (pid,)).fetchone()
    return _row(r) if r else None


def search(con: sqlite3.Connection, q: str | None = None, group: str | None = None,
           units: list[str] | tuple[str, ...] | None = None) -> list[dict]:
    """Personen + Portrait-/Einladungsstatus (Anzahl Portraits, neuestes Portrait, offene Einladung).
    units (SP-42): nur Personen dieser Bereiche (None = alle; leere Liste = keine, SP-56)."""
    where, args = [], []
    if units is not None:
        where.append(f"p.unit IN ({', '.join('?' * len(units)) or 'NULL'})"); args += list(units)
    if group:
        where.append("p.grp = ?"); args.append(group)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(p.name LIKE ? ESCAPE '\\' OR p.email LIKE ? ESCAPE '\\' OR p.unit LIKE ? ESCAPE '\\' "
                     "OR p.external_id LIKE ? ESCAPE '\\' OR (p.last_name || ' ' || p.first_name) LIKE ? ESCAPE '\\')")
        args += [like] * 5
    sql = (f"SELECT {', '.join('p.' + c for c in _COLS)}, "
           "(SELECT COUNT(*) FROM portraits x WHERE x.person_id = p.id), "
           # v1.7: „aktuell“ = neuestes bzw. manuell gesetztes Bild (portraits.rank_sql), freigegebene zuerst
           "(SELECT x.id FROM portraits x WHERE x.person_id = p.id "
           "  ORDER BY x.status = 'approved' DESC, MAX(x.created, COALESCE(x.pinned, 0)) DESC LIMIT 1), "
           "(SELECT COUNT(*) FROM invites i WHERE i.person_id = p.id AND i.used IS NULL AND i.revoked IS NULL "
           "  AND i.expires > ?), "
           # SP-41: Datum des neuesten freigegebenen Portraits (für "Foto veraltet")
           "(SELECT MAX(x.created) FROM portraits x WHERE x.person_id = p.id AND x.status = 'approved') "
           f"FROM persons p {'WHERE ' + ' AND '.join(where) if where else ''} "
           "ORDER BY p.last_name COLLATE NOCASE, p.first_name COLLATE NOCASE, p.name COLLATE NOCASE")
    out = []
    for r in con.execute(sql, (time.time(), *args)).fetchall():
        d = _row(r[:len(_COLS)])
        d["portraits"], d["latest_portrait"], d["open_invites"], d["latest_approved"] = r[len(_COLS):]
        out.append(d)
    return out


def _names(name: str, first: str, last: str) -> tuple[str, str, str]:
    """(Anzeigename, Vorname, Nachname). Vor-/Nachname haben Vorrang; nur ``name`` -> aufteilen (Altaufrufe)."""
    first, last = " ".join((first or "").split())[:60], " ".join((last or "").split())[:60]
    if not (first or last):
        first, last = split_name(" ".join((name or "").split())[:100])
    if not last:
        raise ValueError("Nachname fehlt")
    return full_name(first, last)[:100], first, last


def _validate(name: str, group: str, email: str, phone: str) -> tuple[str, str, str]:
    name = " ".join((name or "").split())[:100]
    if not name:
        raise ValueError("Name fehlt")
    if group not in GROUPS:
        raise ValueError(f"Gruppe muss eine von {GROUPS} sein")
    return name, clean_email(email), clean_phone(phone)


def clean_lang(value: str | None) -> str:
    """Sprachangabe aus Verzeichnis/Import -> "de"/"fr"/"it"/"en" oder "" (Standard).
    Versteht Codes (auch „fr-CH“) und Sprachnamen auf DE/FR/IT/EN („Französisch“, „français“ …)."""
    k = _key((value or "").lower().replace("ç", "c").split("-")[0].split("_")[0])
    if not k:
        return ""
    for code, words in _LANG_WORDS.items():
        if k in words:
            return code
    raise ValueError(f"Unbekannte Sprache: {value} (erlaubt: Deutsch, Französisch, Italienisch, Englisch)")


def clean_number(external_id: str | None) -> str | None:
    nr = " ".join((external_id or "").split())[:40]
    return nr or None


def create(con: sqlite3.Connection, name: str = "", group: str = "mitarbeitende", external_id: str = "", unit: str = "",
           email: str = "", phone: str = "", first_name: str = "", last_name: str = "",
           require_number: bool = False, lang: str = "") -> int:
    """Person anlegen. require_number (SP-62): Erfassung im Verzeichnis -> Nummer ist Pflicht."""
    name, first, last = _names(name, first_name, last_name)
    name, email, phone = _validate(name, group, email, phone)
    nr = clean_number(external_id)
    if require_number and not nr:
        raise ValueError("Nummer fehlt – sie ist der Schlüssel der Person im Verzeichnis.")
    now = time.time()
    with con:
        cur = con.execute("INSERT INTO persons (name, first_name, last_name, grp, external_id, unit, email, phone, "
                          "created, updated, lang) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                          (name, first, last, group, nr, (unit or "").strip()[:100], email, phone, now, now,
                           clean_lang(lang)))
    return int(cur.lastrowid)


def update(con: sqlite3.Connection, pid: int, **fields) -> None:
    cur = get(con, pid)
    if cur is None:
        raise KeyError(pid)
    given = {k: v for k, v in fields.items() if v is not None}
    if "name" in given and not ({"first_name", "last_name"} & given.keys()):
        given["first_name"], given["last_name"] = split_name(given["name"])  # Altaufruf nur mit "name"
    merged = {**cur, **given}
    if cur["external_id"] and "external_id" in given and not clean_number(given["external_id"]):
        raise ValueError("Die Nummer kann nicht entfernt werden (Schlüssel der Person).")
    name, first, last = _names("", merged["first_name"], merged["last_name"])
    name, email, phone = _validate(name, merged["group"], merged["email"], merged["phone"])
    lang = clean_lang(merged.get("lang"))
    with con:
        con.execute("UPDATE persons SET name=?, first_name=?, last_name=?, grp=?, external_id=?, unit=?, email=?, "
                    "phone=?, lang=?, updated=? WHERE id=?",
                    (name, first, last, merged["group"], clean_number(merged["external_id"]),
                     (merged["unit"] or "").strip()[:100], email, phone, lang, time.time(), pid))
        # Portraits der Person mitziehen (Name/Gruppe in der Galerie)
        con.execute("UPDATE portraits SET person = ?, grp = ? WHERE person_id = ?", (name, merged["group"], pid))


def delete(con: sqlite3.Connection, pid: int) -> None:
    with con:
        con.execute("DELETE FROM persons WHERE id = ?", (pid,))


def mark_invited(con: sqlite3.Connection, pid: int, channel: str) -> None:
    with con:
        con.execute("UPDATE persons SET last_invited = ?, last_invite_channel = ? WHERE id = ?",
                    (time.time(), channel, pid))


def find_by_name(con: sqlite3.Connection, name: str, group: str | None = None) -> list[dict]:
    target = norm(name)
    return [p for p in search(con, group=group) if norm(p["name"]) == target]


def link_portraits_by_name(con: sqlite3.Connection) -> int:
    """Portraits ohne person_id einer Person zuordnen, wenn Name (+ Gruppe, falls gesetzt) eindeutig passt."""
    persons = con.execute("SELECT id, name, grp FROM persons").fetchall()
    by_name: dict[str, list[tuple[int, str]]] = {}
    for pid, name, grp in persons:
        by_name.setdefault(norm(name), []).append((pid, grp))
    n = 0
    with con:
        for port_id, person, grp in con.execute(
                "SELECT id, person, grp FROM portraits WHERE person_id IS NULL AND person != ''").fetchall():
            cands = [pid for pid, g in by_name.get(norm(person), []) if not grp or g == grp]
            if len(cands) == 1:
                con.execute("UPDATE portraits SET person_id = ? WHERE id = ?", (cands[0], port_id))
                n += 1
    return n


# --- Import -------------------------------------------------------------------------------------
# Überschriften (klein, ohne Sonderzeichen) -> Feld. Deckt übliche HR-/Bewohner-Exporte ab.
HEADER_HINTS = {
    "name": ("name", "vollername", "anzeigename", "displayname", "fullname", "mitarbeiter", "mitarbeitende",
             "bewohner", "bewohnerin", "bewohnende"),
    "first_name": ("vorname", "firstname", "givenname", "prenom"),
    "last_name": ("nachname", "familienname", "lastname", "surname", "nom"),
    "group": ("gruppe", "group", "typ", "art", "kategorie"),
    "external_id": ("personalnummer", "persnr", "personalnr", "mitarbeiternummer", "id", "nr", "nummer",
                    "bewohnernummer", "externalid", "employeeid"),
    "unit": ("abteilung", "bereich", "wohnbereich", "station", "team", "department", "abt", "wohngruppe"),
    "email": ("email", "mail", "emailadresse", "epost"),
    "phone": ("mobile", "mobil", "handy", "natel", "telefon", "phone", "tel", "mobilnummer", "handynummer",
              "whatsapp"),
    "entry_date": ("eintritt", "eintrittsdatum", "eintrittdatum", "eintrittam", "startdatum", "beginn", "arbeitsbeginn",
                   "entrydate", "startdate", "hiredate", "einzug", "einzugsdatum", "eintrittper"),
    "exit_date": ("austritt", "austrittsdatum", "austrittdatum", "austrittam", "enddatum", "ende", "exitdate",
                  "enddate", "terminationdate", "auszug", "auszugsdatum", "austrittper", "vertragsende"),
    "lang": ("sprache", "language", "lang", "langue", "lingua", "korrespondenzsprache", "muttersprache"),
}
_ALL_HINTS = {h for hs in HEADER_HINTS.values() for h in hs}


def _key(h: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (h or "").lower().replace("ä", "a").replace("ö", "o").replace("ü", "u"))


def suggest_mapping(headers: list[str]) -> dict[str, int | None]:
    """Feld -> Spaltenindex (oder None) aus den Überschriften raten."""
    mapping: dict[str, int | None] = dict.fromkeys(IMPORT_FIELDS)
    keys = [_key(h) for h in headers]
    for field, hints in HEADER_HINTS.items():
        for i, k in enumerate(keys):
            if k in hints and i not in mapping.values():
                mapping[field] = i
                break
    return mapping


def read_table(data: bytes, filename: str) -> tuple[list[str], list[list[str]]]:
    """CSV oder XLSX -> (Überschriften, Zeilen); siehe ``read_table_lines``."""
    headers, rows, _lines = read_table_lines(data, filename)
    return headers, rows


def _header_index(rows: list[list[str]]) -> int:
    """v1.8: Titelzeilen vor den Spaltenüberschriften überspringen. Gesucht wird in den ersten 30 Zeilen die Zeile
    mit den meisten bekannten Überschriften (mind. 2); sonst gilt wie bisher die erste Zeile."""
    best, best_score = 0, 1
    for i, r in enumerate(rows[:30]):
        score = sum(1 for c in r if _key(c) in _ALL_HINTS)
        if score > best_score:
            best, best_score = i, score
    return best


def _cell(v) -> str:
    import datetime as dt
    if v is None:
        return ""
    if isinstance(v, dt.datetime | dt.date):  # Excel-Datumszelle -> ISO, parse_date versteht das
        return v.strftime("%Y-%m-%d")
    if isinstance(v, float) and v.is_integer():  # 4711.0 -> "4711" (Nummern aus Excel)
        return str(int(v))
    return str(v).strip()


def read_table_lines(data: bytes, filename: str) -> tuple[list[str], list[list[str]], list[int]]:
    """CSV oder XLSX -> (Überschriften, Datenzeilen, Zeilennummern in der Datei). Leere Zeilen fallen weg;
    Titelzeilen oberhalb der Überschriften werden erkannt und übersprungen (``_header_index``)."""
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        try:
            ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).active
        except Exception as exc:  # noqa: BLE001 – kaputte/fremde Datei -> verständliche Meldung
            raise ValueError(f"Excel-Datei nicht lesbar: {exc}") from exc
        rows = [[_cell(c) for c in r] for r in ws.iter_rows(values_only=True)]
    else:
        for enc in ("utf-8-sig", "cp1252"):
            try:
                text = data.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=";,\t")
        except csv.Error:  # z. B. nur eine Spalte -> Trennzeichen schätzen (eigene Klasse, csv.excel nicht ändern)
            dialect = type("Guess", (csv.excel,), {"delimiter": ";" if text.count(";") >= text.count(",") else ","})
        rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text), dialect)]
    numbered = [(n, r) for n, r in enumerate(rows, start=1) if any(c for c in r)]
    if not numbered:
        raise ValueError("Die Datei enthält keine Daten.")
    width = max(len(r) for _n, r in numbered)
    lines = [n for n, _r in numbered]
    rows = [r + [""] * (width - len(r)) for _n, r in numbered]
    h = _header_index(rows)
    return rows[h], rows[h + 1:], lines[h + 1:]


def _group_value(raw: str, default: str) -> str:
    k = _key(raw)
    if k.startswith(("bew", "res", "klient")):
        return "bewohnende"
    if k.startswith(("mit", "ma", "staff", "emp", "pers")):
        return "mitarbeitende"
    return default


def _apply_dates(con: sqlite3.Connection, pid: int | None, current: dict, entry_ts: float | None,
                 exit_ts: float | None, now: float, grace_days: float, dry_run: bool, stats: dict) -> bool:
    """Eintritt/Austritt einer Importzeile übernehmen (v1.8). Gibt zurück, ob sich etwas ändert."""
    changed = False
    if entry_ts is not None and current.get("entry_date") != entry_ts:
        changed = True
        stats["entries"] += 1
        if not dry_run:
            with con:
                con.execute("UPDATE persons SET entry_date = ?, updated = ? WHERE id = ?", (entry_ts, now, pid))
    if exit_ts is not None:
        if exit_ts <= now:
            if current.get("exit_date") != exit_ts:
                changed = True
                stats["exits"] += 1
                if exit_ts + grace_days * 86400 <= now:  # Nachfrist schon vorbei -> nächster Lauf löscht
                    stats["exits_delete_now"] = stats.get("exits_delete_now", 0) + 1
                if not dry_run:
                    set_exit(con, pid, exit_ts, grace_days)
                    with con:
                        con.execute("UPDATE persons SET planned_exit = NULL WHERE id = ?", (pid,))
        elif current.get("planned_exit") != exit_ts and not current.get("exit_date"):
            changed = True
            stats["planned_exits"] += 1
            if not dry_run:
                with con:
                    con.execute("UPDATE persons SET planned_exit = ?, updated = ? WHERE id = ?", (exit_ts, now, pid))
    return changed


def import_rows(con: sqlite3.Connection, rows: list[list[str]], mapping: dict[str, int | None],
                default_group: str, dry_run: bool = False, full_sync: bool = False,
                lines: list[int] | None = None, grace_days: float = 30, now: float | None = None) -> dict:
    """Zeilen importieren (neu/aktualisieren). Rückgabe: Zähler + Fehler je Zeile (Zeilennummer wie in der Datei).
    full_sync (SP-40): Datei ist die vollständige Liste der betroffenen Gruppe(n) -> ``missing`` enthält aktive
    Personen dieser Gruppen, die in der Datei fehlen – nur als VORSCHLAG für einen Austritt, nie automatisch.
    Eintritt/Austritt (v1.8): leere Zellen ändern nichts. Austritt in der Vergangenheit/heute -> sofort vermerkt
    (Löschung nach ``grace_days`` ab Austrittsdatum, wie im Verzeichnis); in der Zukunft -> geplant, der Scheduler
    vermerkt ihn am Stichtag (``apply_planned_exits``). ``lines`` = Zeilennummern in der Datei (Fehlermeldungen)."""
    now = time.time() if now is None else now
    if default_group not in GROUPS:
        raise ValueError(f"Gruppe muss eine von {GROUPS} sein")
    if mapping.get("name") is None and mapping.get("last_name") is None:
        raise ValueError("Bitte die Spalte für den Namen (oder Nachname) zuordnen.")
    if mapping.get("external_id") is None:  # SP-62: Nummer ist der Schlüssel
        raise ValueError("Bitte die Spalte für die Nummer (Personal-/Bewohnernummer) zuordnen.")

    def col(row: list[str], field: str) -> str:
        i = mapping.get(field)
        return row[i].strip() if i is not None and i < len(row) else ""

    existing = search(con)
    by_ext = {p["external_id"]: p for p in existing if p["external_id"]}
    by_mail = {p["email"].lower(): p for p in existing if p["email"]}
    # SP-62: Name+Gruppe nur gegen Personen OHNE Nummer (im Studio angelegt) -> Nummer wird so nachgetragen.
    # Mehrdeutige Namen (zwei gleichnamige Personen ohne Nummer) werden nicht geraten.
    by_name: dict[tuple[str, str], dict | None] = {}
    for p in existing:
        if not p["external_id"]:
            k = (norm(p["name"]), p["group"])
            by_name[k] = None if k in by_name else p
    stats = {"created": 0, "updated": 0, "unchanged": 0, "errors": [], "exits": 0, "planned_exits": 0, "entries": 0}
    seen: set[str] = set()
    matched: set[int] = set()
    groups_in_file: set[str] = set()
    for idx, row in enumerate(rows):
        n = lines[idx] if lines else idx + 2
        first, last = col(row, "first_name"), col(row, "last_name")
        if not last:  # nur eine Namensspalte (ggf. + Vorname) -> aufteilen
            f2, last = split_name(col(row, "name"))
            first = first or f2
            if mapping.get("first_name") is not None and mapping.get("last_name") is None and col(row, "first_name"):
                first, last = col(row, "first_name"), col(row, "name")
        name = full_name(first, last)
        group = _group_value(col(row, "group"), default_group) if mapping.get("group") is not None else default_group
        rec = {"first_name": first, "last_name": last, "group": group, "external_id": col(row, "external_id"),
               "unit": col(row, "unit"), "email": col(row, "email"), "phone": col(row, "phone"), "lang": ""}
        try:
            rec["lang"] = clean_lang(col(row, "lang"))   # SP-58b: leere Zelle ändert nichts (wie die anderen Felder)
            _names("", first, last)
            _validate(name, rec["group"], rec["email"], rec["phone"])
            if not clean_number(rec["external_id"]):
                raise ValueError("Nummer fehlt")
            entry_ts, exit_ts = parse_date(col(row, "entry_date")), parse_date(col(row, "exit_date"))
            key = rec["external_id"] or rec["email"].lower() or f"{norm(name)}|{group}"
            if key in seen:
                raise ValueError("doppelt in der Datei")
            seen.add(key)
            match = (by_ext.get(rec["external_id"]) if rec["external_id"] else None) \
                or (by_mail.get(rec["email"].lower()) if rec["email"] else None) \
                or by_name.get((norm(name), group))
            groups_in_file.add(group)
            if match is not None:
                matched.add(match["id"])
            if match is None:
                pid = create(con, **rec, require_number=True) if not dry_run else None
                stats["created"] += 1
                _apply_dates(con, pid, {}, entry_ts, exit_ts, now, grace_days, dry_run, stats)
            else:
                # Leere Zellen überschreiben vorhandene Angaben nicht
                changes = {k: v for k, v in rec.items() if v and str(match.get(k) or "") != v}
                if match["external_id"] and changes.get("external_id"):
                    raise ValueError(f"Nummer passt nicht zur Person ({match['external_id']})")
                changed_dates = _apply_dates(con, match["id"], match, entry_ts, exit_ts, now, grace_days, dry_run, stats)
                if changes or changed_dates:
                    if not dry_run and changes:
                        update(con, match["id"], **changes)
                    stats["updated"] += 1
                else:
                    stats["unchanged"] += 1
        except (ValueError, sqlite3.IntegrityError) as exc:
            stats["errors"].append({"row": n, "name": name, "error": str(exc)})
    if not dry_run:
        stats["linked_portraits"] = link_portraits_by_name(con)
    if full_sync:
        sync = groups_in_file or {default_group}
        stats["missing"] = [{"id": p["id"], "name": p["name"], "group": p["group"], "unit": p["unit"],
                             "external_id": p["external_id"]}
                            for p in existing if p["group"] in sync and p["id"] not in matched and not p["exit_date"]]
    return stats
