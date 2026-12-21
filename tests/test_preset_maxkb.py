"""SP-60: Ausgabeprofil mit höchster Dateigröße (z. B. Active Directory ≤ 100 KB).

Prüft: fit_size senkt erst die Qualität, dann die Breite; Grenze wird in Anbindung, öffentlicher URL und ZIP-Export
eingehalten; Profile ohne Grenze bleiben unverändert; ungültige Werte werden abgelehnt.
"""
from __future__ import annotations

import io
import zipfile

from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import output_presets

from .test_api import anon, login  # noqa: F401 – Fixtures
from .test_targets import admin, person_photo, run  # noqa: F401 – Fixture


def test_fit_size_lowers_quality_then_width():
    calls = []

    def fake(q, w):
        calls.append((q, w))
        return b"x" * (q * w)          # Größe wächst mit Qualität und Breite

    assert len(output_presets.fit_size(fake, 92, 1000, 0)) == 92000 and calls == [(92, 1000)]   # ohne Grenze
    calls.clear()
    data = output_presets.fit_size(fake, 92, 1000, 30)                                        # 30 KB = 30720 B
    assert len(data) <= 30 * 1024
    qs = [q for q, _ in calls]
    assert qs[:7] == [92, 82, 72, 62, 52, 42, 40] and set(qs[7:]) == {40}          # erst Qualität bis 40 …
    assert all(w == 1000 for _, w in calls[:7]) and calls[-1][1] < 1000            # … dann Breite
    calls.clear()
    output_presets.fit_size(fake, 92, 1000, 30, lossy=False)                                  # PNG: nur Breite
    assert all(q == 92 for q, _ in calls) and calls[-1][1] < 1000
    calls.clear()
    assert output_presets.fit_size(lambda q, w: b"x" * 10**6, 92, 1000, 10)                   # unmöglich -> kleinstes


def test_max_kb_in_target_url_and_export(admin, astronaut_bytes, tmp_path):  # noqa: F811
    r = admin.post("/api/admin/output-presets", json={"name": "AD-Foto", "fmt": "1:1", "width": 1024, "type": "jpg",
                                                      "quality": 95, "filename": "{personalnummer}", "max_kb": 25})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert admin.post("/api/admin/output-presets", json={"name": "x", "max_kb": 5}).status_code == 400
    full = admin.post("/api/admin/output-presets", json={"name": "Gross", "fmt": "1:1", "width": 1024, "type": "jpg",
                                                         "quality": 95}).json()["id"]

    out = tmp_path / "ad"
    out.mkdir()
    assert admin.post("/api/admin/targets", json={"name": "AD", "type": "local", "config": {"path": str(out)},
                                                  "preset_id": pid}).status_code == 200
    person = person_photo(admin, astronaut_bytes, name="Ada Klein", ext="900")
    run()
    files = list(out.iterdir())
    assert len(files) == 1 and files[0].stat().st_size <= 25 * 1024
    assert Image.open(files[0]).format == "JPEG"

    url = admin.post("/api/admin/public-links", json={"person_id": person, "preset_id": pid}).json()["url"]
    assert len(TestClient(api.app).get("/" + url.split("/", 3)[3]).content) <= 25 * 1024

    ids = next(p["id"] for p in admin.get("/api/portraits").json()["portraits"] if p.get("person_id") == person)
    small = admin.post("/api/export", data={"scope": "selected", "ids": ids, "preset": pid})
    big = admin.post("/api/export", data={"scope": "selected", "ids": ids, "preset": full})
    assert small.status_code == 200 and big.status_code == 200
    def size(r):   # ein Bild kommt direkt, mehrere als ZIP
        if r.content[:2] != b"PK":
            return len(r.content)
        return sum(i.file_size for i in zipfile.ZipFile(io.BytesIO(r.content)).infolist())
    assert size(small) <= 25 * 1024 < size(big)
