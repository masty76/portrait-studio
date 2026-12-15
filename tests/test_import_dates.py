"""v1.8 (2026-12-15): Personen-Import aus Excel mit Titelzeilen über den Spaltenüberschriften und mit
Eintritts-/Austrittsdatum (sofort wirksam bzw. geplant bis zum Stichtag)."""
from __future__ import annotations

import datetime as dt
import io
import json
import time

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, persons

from .test_api import anon, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def _xlsx(rows) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _run(c, data, name="hr.xlsx", **extra):
    prev = c.post("/api/persons/import/preview", files={"file": (name, data)})
    assert prev.status_code == 200, prev.text
    r = c.post("/api/persons/import", files={"file": (name, data)},
               data={"mapping": json.dumps(prev.json()["mapping"]), "group": "mitarbeitende", **extra})
    assert r.status_code == 200, r.text
    return prev.json(), r.json()


def test_title_rows_skipped_and_dates_imported(admin):
    today = dt.date.today()
    past, future = today - dt.timedelta(days=10), today + dt.timedelta(days=90)
    data = _xlsx([
        ["Personalliste Pflegeheim"],                     # Titelzeile
        ["Stand: 15.12.2026", None, None],                # noch eine Titelzeile
        [],
        ["Personalnummer", "Nachname", "Vorname", "Abteilung", "Eintritt", "Austritt"],
        [1001, "Muster", "Erika", "Haus A", dt.datetime(2020, 3, 1), None],
        [1002, "Beispiel", "Hans", "Haus B", "01.06.2026", past.strftime("%d.%m.%Y")],
        [1003, "Zukunft", "Zora", "Haus A", None, dt.datetime(future.year, future.month, future.day)],
        [1004, "Falsch", "Fritz", "Haus A", "irgendwann", None],
    ])
    prev, r = _run(admin, data, dry_run="true")
    assert prev["header_line"] == 4 and prev["total"] == 4
    m = prev["mapping"]
    assert prev["headers"][m["entry_date"]] == "Eintritt" and prev["headers"][m["exit_date"]] == "Austritt"
    assert prev["rows"][0][0] == "1001"                    # Excel-Zahl ohne „.0“
    assert (r["created"], r["exits"], r["planned_exits"]) == (3, 1, 1)
    assert r["errors"] == [{"row": 8, "name": "Fritz Falsch", "error": "Datum „irgendwann“ nicht lesbar (z. B. 31.12.2026)"}]
    assert admin.get("/api/persons").json()["persons"] == []  # Probelauf schreibt nichts

    _, r = _run(admin, data)
    ps = {p["external_id"]: p for p in admin.get("/api/persons").json()["persons"]}
    assert dt.date.fromtimestamp(ps["1001"]["entry_date"]) == dt.date(2020, 3, 1) and not ps["1001"]["exit_date"]
    assert dt.date.fromtimestamp(ps["1002"]["exit_date"]) == past and ps["1002"]["delete_after"]
    assert not ps["1003"]["exit_date"] and dt.date.fromtimestamp(ps["1003"]["planned_exit"]) == future
    # erneuter Import: nichts mehr zu tun
    _, r = _run(admin, data)
    assert (r["created"], r["updated"], r["exits"], r["planned_exits"]) == (0, 0, 0, 0)

    # Scheduler macht den geplanten Austritt am Stichtag wirksam
    con = auth.connect(api.AUTH_DB)
    assert api._task_exits(con, time.time())["austritte_wirksam"] == 0
    out = api._task_exits(con, ps["1003"]["planned_exit"] + 3600)
    assert out["austritte_wirksam"] == 1
    p = persons.get(con, ps["1003"]["id"])
    assert p["exit_date"] == ps["1003"]["planned_exit"] and p["planned_exit"] is None


def test_parse_date_formats():
    ts = persons.parse_date
    d = dt.date(2026, 12, 31)
    for raw in ("31.12.2026", "31.12.26", "2026-12-31", "2026-12-31 00:00:00", "46387"):
        assert dt.date.fromtimestamp(ts(raw)) == d, raw
    assert ts("") is None
    with pytest.raises(ValueError):
        ts("32.13.2026")


def test_csv_with_title_row(admin):
    data = b"Export HR-System;;\n;;\nNr;Name;Eintrittsdatum\n77;Eva Test;01.01.2025\n"
    prev, r = _run(admin, data, name="liste.csv")
    assert prev["header_line"] == 3 and r["created"] == 1 and r["entries"] == 1
