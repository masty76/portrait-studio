"""SP-36: Druckbogen-PDF – Layouts (CRUD/Validierung), Raster/Seitenzahl, Text, Platzhalter, Rechte."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import printsheet

from .conftest import nr
from .test_api import anon, client, login, restrict  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def layouts(c):
    return {lay["name"]: lay for lay in c.get("/api/print-layouts").json()["layouts"]}


def pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type /Page\b", pdf))


def test_default_layouts_and_grid():
    lay = printsheet.validate(printsheet.DEFAULT_LAYOUTS[0])     # 30×40 mm, Abstand 4 mm, Rand 10 mm
    cols, rows, _, _ = printsheet.grid(lay)
    assert (cols, rows) == (5, 6)                                 # (190+4)//34, (277+4)//44
    w, h = printsheet.photo_box(lay)
    assert w == h and w <= 27                                     # 1:1, passt in die Zelle


def test_layout_crud_validation(admin, client):  # noqa: F811
    body = {"name": "Schrankfach", "cell_w": 40, "cell_h": 50, "fmt": "1:1", "fields": ["name"]}
    assert client.post("/api/admin/print-layouts", json=body).status_code == 403
    lid = admin.post("/api/admin/print-layouts", json=body).json()["id"]
    for bad in ({"cell_w": 500}, {"fields": ["x"]}, {"fmt": "9:16"}, {"cell_h": 12, "fields": ["name", "unit", "group"]}):
        assert admin.patch(f"/api/admin/print-layouts/{lid}", json=bad).status_code == 400, bad
    assert admin.patch(f"/api/admin/print-layouts/{lid}", json={"font_size": 12}).json()["font_size"] == 12
    assert admin.delete(f"/api/admin/print-layouts/{lid}").status_code == 200


def test_print_persons_pages_text_missing(admin, astronaut_bytes):
    ids = []
    for i in range(32):  # 30 pro Seite -> 2 Seiten
        ids.append(admin.post("/api/persons", json={"external_id": nr(), "name": f"Person {i:02d}", "unit": "Haus A",
                                                     "group": "bewohnende"}).json()["id"])
    admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person_id": ids[0]})
    etikett = layouts(admin)["Medikamenten-Etikett 30×40 mm"]["id"]
    r = admin.post("/api/print", json={"layout_id": etikett, "person_ids": ids})  # ohne Platzhalter: nur 1
    assert r.status_code == 200 and r.headers["x-printed-count"] == "1" and r.headers["x-skipped"] == "31"
    assert pages(r.content) == 1 and b"Person 00" in r.content and b"/DCTDecode" in r.content
    r = admin.post("/api/print", json={"layout_id": etikett, "person_ids": ids, "include_missing": True})
    assert r.headers["x-printed-count"] == "32" and pages(r.content) == 2 and b"kein Foto" in r.content
    assert r.headers["content-type"] == "application/pdf"
    assert b"/MediaBox [ 0 0 595.2756 841.8898 ]" in r.content                       # A4


def test_print_portraits_and_rights(client, admin, astronaut_bytes):  # noqa: F811
    restrict()  # SP-42: eingeschränktes Konto -> nur eigene Uploads
    own = client.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Anna Eigen"}).json()["id"]
    foreign = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Fremd"}).json()["id"]
    ausweis = layouts(client)["Ausweis 54×86 mm"]["id"]
    r = client.post("/api/print", json={"layout_id": ausweis, "portrait_ids": [own]})
    assert r.status_code == 200 and b"Anna Eigen" in r.content
    assert client.post("/api/print", json={"layout_id": ausweis, "portrait_ids": [foreign]}).status_code == 404
    assert client.post("/api/print", json={"layout_id": 999, "portrait_ids": [own]}).status_code == 404
    assert client.post("/api/print", json={"layout_id": ausweis}).status_code == 400


def test_long_names_shrink_or_truncate():
    text, size = printsheet._fit_text("Maximiliane-Anastasia von Hohenberg-Schwarzenbach", "Helvetica-Bold", 7, 27 * 2.835)
    assert size >= 7 * 0.75 and text.endswith("…")
