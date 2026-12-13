"""SP-47: Bestandsfotos aus ZIP importieren.

Prüft: Zuordnung über Nummer/Name (auch umgekehrt), Mehrdeutigkeit, Doppelte, Ausgetretene; ZIP-Sicherheit
(Beifang, '..', Grenzen); Probelauf speichert nichts; Import legt Portraits (Quelle "import") an, überspringt
Personen mit Portrait (außer "ersetzen"), meldet Fotos ohne Gesicht als Fehler; nur Admins.
"""
from __future__ import annotations

import io
import time
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, persons, photo_import

from .conftest import encode
from .test_api import anon, login  # noqa: F401 – Fixtures


def _zip(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


@pytest.fixture
def admin(anon):  # noqa: F811
    c = login(TestClient(api.app), "admin")
    for name, ext in (("Erika Muster", "4711"), ("Hans Beispiel", "0815"), ("Anna Weg", "999"),
                      ("Max Doppelt", "71"), ("Max Doppelt", "72")):
        c.post("/api/persons", json={"name": name, "external_id": ext, "group": "mitarbeitende"})
    con = auth.connect(api.AUTH_DB)
    weg = next(p for p in persons.search(con) if p["name"] == "Anna Weg")
    persons.set_exit(con, weg["id"], time.time(), 30)
    return c


def test_matching_rules(admin):
    con = auth.connect(api.AUTH_DB)
    z = zipfile.ZipFile(io.BytesIO(_zip({
        "fotos/4711_irgendwas.jpg": b"x", "Beispiel-Hans.PNG": b"x", "999.jpg": b"x", "Max Doppelt.jpg": b"x",
        "unbekannt.jpg": b"x", "0815.jpg": b"x", "4711-0815.jpg": b"x",
        "__MACOSX/._4711.jpg": b"x", ".versteckt.jpg": b"x", "liesmich.txt": b"x"})))
    got = {e.name: e for e in photo_import.match_all(con, photo_import.list_images(z))}
    assert set(got) == {"fotos/4711_irgendwas.jpg", "Beispiel-Hans.PNG", "999.jpg", "Max Doppelt.jpg",
                        "unbekannt.jpg", "0815.jpg", "4711-0815.jpg"}             # Beifang ignoriert
    assert got["fotos/4711_irgendwas.jpg"].person == "Erika Muster" and got["fotos/4711_irgendwas.jpg"].rule == "nummer"
    assert got["Beispiel-Hans.PNG"].person == "Hans Beispiel" and got["Beispiel-Hans.PNG"].rule == "name"
    assert got["999.jpg"].person_id is None                                      # ausgetreten
    assert got["Max Doppelt.jpg"].problem == "Name nicht eindeutig"
    assert got["unbekannt.jpg"].problem == "keine Person gefunden"
    assert got["0815.jpg"].problem.startswith("zweites Foto")                    # Hans hat schon eins
    assert got["4711-0815.jpg"].problem == "mehrere Nummern im Dateinamen"


def test_zip_limits(monkeypatch):
    with pytest.raises(photo_import.ImportError_):
        photo_import.list_images(zipfile.ZipFile(io.BytesIO(_zip({"a.txt": b"x"}))))
    monkeypatch.setattr(photo_import, "MAX_FILES", 2)
    with pytest.raises(photo_import.ImportError_, match="Zu viele"):
        photo_import.list_images(zipfile.ZipFile(io.BytesIO(_zip({f"{i}.jpg": b"x" for i in range(3)}))))
    z = zipfile.ZipFile(io.BytesIO(_zip({"../boese.jpg": b"x", "ok.jpg": b"x"})))
    assert [i.filename for i in photo_import.list_images(z)] == ["ok.jpg"]


def _wait(c, job):
    for _ in range(200):
        st = c.get(f"/api/persons/photos/import/{job}").json()
        if not st["running"]:
            return st
        time.sleep(0.1)
    raise AssertionError("Import hängt")


def test_preview_and_import(admin, astronaut_bytes):
    gray = encode(np.full((600, 500, 3), 128, np.uint8))                          # kein Gesicht
    data = _zip({"4711.png": astronaut_bytes, "Hans Beispiel.jpg": gray, "x.jpg": gray})
    r = admin.post("/api/persons/photos/preview", files={"file": ("b.zip", data)})
    assert r.status_code == 200 and r.json()["matched"] == 2
    assert admin.get("/api/portraits").json()["portraits"] == []                 # Probelauf speichert nichts
    assert not list(api.IMPORT_DIR.glob("*.zip"))
    assert admin.post("/api/persons/photos/preview", files={"file": ("b.zip", b"kein zip")}).status_code == 422

    r = admin.post("/api/persons/photos/import", files={"file": ("b.zip", data)})
    assert r.status_code == 200 and r.json()["total"] == 2
    st = _wait(admin, r.json()["job"])
    res = {x["file"]: x for x in st["results"]}
    assert res["4711.png"]["ok"] and not res["Hans Beispiel.jpg"]["ok"]
    ports = admin.get("/api/portraits").json()["portraits"]
    assert len(ports) == 1 and ports[0]["source"] == "import" and ports[0]["person"] == "Erika Muster"
    assert not list(api.IMPORT_DIR.glob("*.zip"))                                 # ZIP gelöscht

    # Erika hat jetzt ein Portrait -> ohne "ersetzen" übersprungen
    r = admin.post("/api/persons/photos/import", files={"file": ("b.zip", _zip({"4711.png": astronaut_bytes}))})
    assert r.json()["total"] == 0 and r.json()["skipped"] == 1
    _wait(admin, r.json()["job"])
    r = admin.post("/api/persons/photos/import", files={"file": ("b.zip", _zip({"4711.png": astronaut_bytes}))},
                   data={"replace": "true"})
    assert _wait(admin, r.json()["job"])["ok"] == 1
    cons = admin.get(f"/api/portraits/{ports[0]['id']}/consent").json()
    assert "Bestandsfoto" in cons["label"]


def test_only_admins(anon, astronaut_bytes):  # noqa: F811
    c = login(TestClient(api.app))  # anna (kein Admin)
    assert c.post("/api/persons/photos/preview", files={"file": ("b.zip", _zip({"1.jpg": b"x"}))}).status_code == 403
