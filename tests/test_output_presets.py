"""SP-35: Ausgabeprofile – Standardprofile, CRUD/Validierung, Export mit exakter Größe, DPI und Dateinamen-Schema."""
from __future__ import annotations

import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import output_presets

from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def presets_by_name(c):
    return {p["name"]: p for p in c.get("/api/output-presets").json()["presets"]}


def up(c, data, **form):
    r = c.post("/api/process", files={"file": ("a.png", data)}, data=form)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_defaults_present(client):  # noqa: F811
    names = list(presets_by_name(client))
    assert names[:3] == ["Standard 4:5", "Ausweis", "Medikamenten-Etikett"]


def test_crud_and_validation(admin, client):  # noqa: F811
    body = {"name": "Türschild", "fmt": "4:5", "width": 900, "dpi": 300, "type": "png",
            "filename": "{bereich}_{nachname}_{vorname}"}
    assert client.post("/api/admin/output-presets", json=body).status_code == 403
    r = admin.post("/api/admin/output-presets", json=body)
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert admin.post("/api/admin/output-presets", json=body).status_code == 409
    for bad in ({"width": 10}, {"dpi": 5000}, {"fmt": "16:9"}, {"type": "gif"}, {"filename": "{unbekannt}"},
                {"background": "gibtsnicht"}, {"name": " "}):
        assert admin.patch(f"/api/admin/output-presets/{pid}", json=bad).status_code == 400, bad
    assert admin.patch(f"/api/admin/output-presets/{pid}", json={"width": 450}).json()["width"] == 450
    assert admin.delete(f"/api/admin/output-presets/{pid}").status_code == 200
    assert "Türschild" not in presets_by_name(admin)


def test_export_with_preset_size_dpi_name(admin, astronaut_bytes):
    pid = admin.post("/api/persons", json={"name": "Erika Müller", "external_id": "4711", "unit": "Haus A",
                                           "group": "bewohnende"}).json()["id"]
    port = up(admin, astronaut_bytes, person_id=pid)
    etikett = presets_by_name(admin)["Medikamenten-Etikett"]
    r = admin.post("/api/export", data={"scope": "selected", "ids": port, "preset": etikett["id"]})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    img = Image.open(io.BytesIO(r.content))
    assert img.size == (300, 300) and round(img.info["dpi"][0]) == 300
    cd = r.headers["content-disposition"]
    assert 'filename="4711_Erika_M_ller.jpg"' in cd and "filename*=UTF-8''4711_Erika_M%C3%BCller.jpg" in cd
    # Vergrößern auf 2000 px (Master 1024) ist erlaubt
    big = admin.post("/api/admin/output-presets", json={"name": "Druck gross", "width": 2000, "dpi": 600,
                                                       "type": "png", "filename": "{name}_{profil}"}).json()
    r = admin.post("/api/export", data={"scope": "selected", "ids": port, "preset": big["id"]})
    img = Image.open(io.BytesIO(r.content))
    assert img.size == (2000, 2500) and round(img.info["dpi"][0]) == 600
    assert "Erika_Müller_Druck_gross.png" in r.headers["content-disposition"].replace("%C3%BC", "ü")
    assert admin.post("/api/export", data={"scope": "selected", "ids": port, "preset": 9999}).status_code == 404


def test_zip_names_unique_and_preview(admin, astronaut_bytes):
    a = up(admin, astronaut_bytes, person="Hans Muster")
    b = up(admin, astronaut_bytes, person="Hans Muster")
    web = presets_by_name(admin)["Website"]
    r = admin.post("/api/export", data={"scope": "selected", "ids": f"{a},{b}", "preset": web["id"]})
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert len(set(names)) == 2 and names[0] == "Hans_Muster.jpg"
    r = admin.get(f"/api/portraits/{a}/image?preset={web['id']}&w=200")
    assert r.status_code == 200 and Image.open(io.BytesIO(r.content)).size == (200, 200)


def test_deleted_background_resets_preset(admin):
    import cv2
    import numpy as np
    png = cv2.imencode(".png", np.full((600, 500, 3), 200, np.uint8))[1].tobytes()
    admin.post("/api/admin/backgrounds", files={"file": ("b.png", png)}, data={"name": "Wand"})
    pid = admin.post("/api/admin/output-presets", json={"name": "Mit Wand", "background": "img:Wand"}).json()["id"]
    admin.delete("/api/admin/backgrounds/img:Wand")
    assert next(p for p in admin.get("/api/output-presets").json()["presets"] if p["id"] == pid)["background"] == ""


@pytest.mark.parametrize("schema,person,expected", [
    ("{personalnummer}_{name}", {"name": "Erika Muster", "external_id": "12"}, "12_Erika_Muster.jpg"),
    ("{personalnummer}_{name}", {"name": "Erika Muster", "external_id": ""}, "Erika_Muster.jpg"),
    ("{nachname}, {vorname}", {"name": "Anna Maria Beispiel"}, "Beispiel_Anna_Maria.jpg"),
    ("{bereich}/{name}", {"name": "X Y", "unit": "Haus B"}, "Haus_B_X_Y.jpg"),
    ("{personalnummer}", None, "abcdef12.jpg"),
])
def test_filename_schema(schema, person, expected):
    assert output_presets.filename(schema, {"id": "abcdef1234", "person": "", "created": 0}, person, "P", "jpg") == expected
