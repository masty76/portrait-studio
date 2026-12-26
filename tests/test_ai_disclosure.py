"""SP-69/81 (EU AI Act Art. 50): KI-bearbeitete Versionen sind in jedem Ausgabekanal gekennzeichnet.

Prüft je Kleidungsstil (SP-79): ZIP-Export (auch mit getauschtem Hintergrund, ADR-029) trägt die XMP-Kennzeichnung,
das Original nicht; Druckbogen nennt KI-Fotos sichtbar + in den PDF-Metadaten, ohne KI nicht; öffentliche Bild-URL
setzt den Header X-AI-Edited; Anbindungen schreiben gekennzeichnete Dateien.
"""
from __future__ import annotations

import io
import time
import zipfile

from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio.pipeline.io import is_ai_marked

from .test_api import anon, login, restrict  # noqa: F401 – Fixtures
from .test_clothing_styles import _two_styles, admin  # noqa: F401 – Fixture
from .test_targets import local_target, run


def _upload(c, data, **form):
    r = c.post("/api/process", files={"file": ("a.png", data)}, data=form)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_every_style_marked_in_export_print_url_and_target(admin, astronaut_bytes, tmp_path):  # noqa: F811
    out = tmp_path / "dok"
    out.mkdir()
    local_target(admin, out)                     # Anbindung zuerst: synchronisiert bei Upload/Änderung
    _two_styles(admin)
    pid = _upload(admin, astronaut_bytes, enhance="true", styles="standard,shirt")
    plain = _upload(admin, astronaut_bytes)                                        # ohne KI

    # Export: jede Kleidungs-Version gekennzeichnet, auch auf anderem Hintergrund; Original nicht
    for bg in ("white", "navy"):
        r = admin.post("/api/export", data={"scope": "selected", "ids": pid, "bg": bg,
                                             "variants": "master,clothing,clothing-shirt"})
        assert r.status_code == 200, r.text
        z = zipfile.ZipFile(io.BytesIO(r.content))
        marks = {n: is_ai_marked(z.read(n)) for n in z.namelist()}
        assert len(marks) == 3 and sum(marks.values()) == 2, marks
    for typ in ("jpg", "png"):
        assert is_ai_marked(admin.get(f"/api/portraits/{pid}/image?v=clothing-shirt&type={typ}&bg=navy").content)

    # Druckbogen: Metadaten nur mit KI-Foto; sichtbare Zeile nur wenn eingeschaltet (Q21: Standard aus)
    lay = admin.get("/api/print-layouts").json()["layouts"][0]["id"]
    off = admin.post("/api/print", json={"layout_id": lay, "portrait_ids": [pid]})
    assert b"KI-bearbeitet" in off.content and b"auf dieser Seite" not in off.content
    assert admin.put("/api/admin/settings", json={"print_ai_note": "1"}).status_code == 200
    ai_pdf = admin.post("/api/print", json={"layout_id": lay, "portrait_ids": [pid]})
    no_pdf = admin.post("/api/print", json={"layout_id": lay, "portrait_ids": [plain]})
    assert ai_pdf.status_code == 200 and no_pdf.status_code == 200
    assert b"auf dieser Seite" in ai_pdf.content and b"KI-bearbeitet" in ai_pdf.content
    assert b"generativer KI bearbeitet" not in no_pdf.content and b"KI-bearbeitet" not in no_pdf.content

    # Öffentliche URL + Anbindung (Person mit KI-Portrait)
    person = admin.post("/api/persons", json={"name": "Kim Kleid", "external_id": "77", "group": "mitarbeitende"}).json()["id"]
    _upload(admin, astronaut_bytes, enhance="true", styles="shirt", person_id=str(person))
    web = next(p for p in admin.get("/api/output-presets").json()["presets"] if p["name"] == "Website")
    url = admin.post("/api/admin/public-links", json={"person_id": person, "preset_id": web["id"]}).json()["url"]
    img = TestClient(api.app).get("/" + url.split("/", 3)[3])
    assert img.status_code == 200 and img.headers["x-ai-edited"] == "compositeWithTrainedAlgorithmicMedia"
    assert is_ai_marked(img.content)
    files: list = []
    for _ in range(100):   # Abgleich läuft auch im Hintergrund-Thread (_kick_targets) – kurz auf die Datei warten
        run()
        if files := list(out.iterdir()):
            break
        time.sleep(0.1)
    assert files and all(is_ai_marked(f.read_bytes()) for f in files)


def test_public_url_without_ai_has_no_header(admin, astronaut_bytes):  # noqa: F811
    person = admin.post("/api/persons", json={"name": "Ole Original", "external_id": "78", "group": "mitarbeitende"}).json()["id"]
    _upload(admin, astronaut_bytes, person_id=str(person))
    web = next(p for p in admin.get("/api/output-presets").json()["presets"] if p["name"] == "Website")
    url = admin.post("/api/admin/public-links", json={"person_id": person, "preset_id": web["id"]}).json()["url"]
    img = TestClient(api.app).get("/" + url.split("/", 3)[3])
    assert img.status_code == 200 and "x-ai-edited" not in img.headers and not is_ai_marked(img.content)
