"""SP-79 (Q19): mehrere Kleidungsstile, Vorauswahl je Bereich, Erzeugen je Foto, Export-Filter, Avatare im Export.

Prüft: Übernahme des bisherigen Einzel-Stils, Prüfung/Speichern der Stile, Vorauswahl mit „alle übrigen Bereiche“,
Varianten-Schlüssel ohne Pfad-Tricks, Standard-Version nach Stil-Reihenfolge, Upload mit zwei Stilen (zwei
Kleidungs-Versionen mit eigenem Prompt/Label), Erzeugen eines Stils für ein Bild, Einladung im Bereich mit
Vorauswahl erzeugt die Stile automatisch, Export filtert nach Version und gibt Avatare immer mit aus.
"""
from __future__ import annotations

import io
import time
import zipfile

import numpy as np
import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import auth, clothing_styles, invites, persons, render
from portrait_studio.pipeline import enhance_openai

from .conftest import dir_person
from .test_api import anon, login, restrict  # noqa: F401 – Fixtures

CALLS: list[dict] = []
SHIRT = {"id": "shirt", "label": "Firmen-Shirt", "mode": "text", "prompt": "Dress in a blue company t-shirt."}


@pytest.fixture
def admin(anon, monkeypatch, tmp_path):  # noqa: F811
    CALLS.clear()

    def fake_enhance(rgb, key, model, prompt=None, usage_out=None, refs=None):
        CALLS.append({"prompt": prompt, "refs": len(refs or [])})
        return np.clip(rgb.astype(int) + 5 * len(CALLS), 0, 255).astype(np.uint8)

    monkeypatch.setattr(enhance_openai, "enhance", fake_enhance)
    monkeypatch.setattr(enhance_openai, "available", lambda cfg: True)
    monkeypatch.setattr(api, "CLOTHING_REFS", tmp_path / "refs")
    return login(TestClient(api.app), "admin")


def _con():
    return auth.connect(api.AUTH_DB)


def _two_styles(admin) -> None:
    std = clothing_styles.load(_con())[0]
    r = admin.put("/api/admin/clothing-styles", json={"styles": [std, SHIRT]})
    assert r.status_code == 200, r.text


def _wait(c, job):
    for _ in range(200):
        st = c.get(f"/api/versions/regenerate/{job}").json()
        if not st["running"]:
            return st
        time.sleep(0.05)
    raise AssertionError("Neu-Erzeugung hängt")


def test_legacy_style_and_validation(admin):
    con = _con()
    st = clothing_styles.load(con)
    assert [s["id"] for s in st] == ["standard"] and st[0]["label"] == "Sakko & Hemd"     # bisheriger Einzel-Stil
    assert clothing_styles.variant("standard") == "clothing" and clothing_styles.variant("shirt") == "clothing-shirt"
    assert clothing_styles.style_of("clothing-shirt") == "shirt" and clothing_styles.style_of("ai") is None
    for bad in ([], [{"id": "A B", "label": "x"}], [SHIRT, SHIRT], [{"id": "x", "label": ""}],
                [{"id": "x", "label": "x", "mode": "foo"}], [{"id": f"s{i}", "label": "x"} for i in range(9)]):
        with pytest.raises(ValueError):
            clothing_styles.clean(bad)
    assert admin.put("/api/admin/clothing-styles", json={"styles": [SHIRT, SHIRT]}).status_code == 400
    assert TestClient(api.app).get("/api/admin/clothing-styles").status_code in (401, 403)


def test_unit_preselection(admin):
    _two_styles(admin)
    con = _con()
    assert clothing_styles.for_unit(con, "Pflege") == []                     # Standard: keine Vorauswahl
    r = admin.put("/api/admin/clothing-units", json={"by_unit": {"*": ["standard"], "Pflege": ["shirt"], "Leitung": []}})
    assert r.status_code == 200, r.text
    assert clothing_styles.for_unit(con, "Pflege") == ["shirt"]
    assert clothing_styles.for_unit(con, "Leitung") == []                    # bewusst keine
    assert clothing_styles.for_unit(con, "Küche") == ["standard"]            # alle übrigen Bereiche
    assert admin.put("/api/admin/clothing-units", json={"by_unit": {"Pflege": ["gibtsnicht"]}}).status_code == 400
    # Stil löschen -> verschwindet aus der Vorauswahl
    admin.put("/api/admin/clothing-styles", json={"styles": [clothing_styles.load(con)[0]]})
    assert clothing_styles.for_unit(con, "Pflege") == []
    pid = dir_person("Paula Pflege", unit="Pflege")
    j = admin.get(f"/api/clothing-styles?person_id={pid}").json()
    assert j["preselected"] == [] and [s["id"] for s in j["styles"]] == ["standard"]


def test_variant_keys_and_default_order(tmp_path):
    for bad in ("../x", "clothing-", "clothing-A", "clothing/x", "enhanced", "clothing-" + "x" * 21):
        assert not render.is_variant(bad)
        with pytest.raises(ValueError):
            render.variant_file(bad)
    assert render.variant_file("clothing-shirt") == "clothing-shirt.jpg"
    assert render.cutout_file("ai") == "enhanced_cutout.png"
    for f in ("enhanced.jpg", "clothing.jpg", "clothing-shirt.jpg"):
        (tmp_path / f).write_bytes(b"x")
    assert render.ai_file(tmp_path).name == "clothing.jpg"
    assert render.ai_file(tmp_path, prefer=["clothing-shirt", "clothing"]).name == "clothing-shirt.jpg"
    assert render.ai_file(tmp_path, "clothing-shirt").name == "clothing-shirt.jpg"
    assert render.ai_file(tmp_path, "clothing-other") is None and render.ai_file(tmp_path, "master") is None


def test_upload_with_two_styles_and_on_demand(admin, astronaut_bytes):
    _two_styles(admin)
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)},
                   data={"enhance": "true", "styles": "standard,shirt"})
    assert r.status_code == 200, r.text
    pid = r.json()["id"]
    assert r.json()["ai_options"] == ["clothing", "clothing-shirt"]
    assert CALLS[-1]["prompt"] == SHIRT["prompt"] and len(CALLS) == 3          # Veredelung + 2 Stile
    assert admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)},
                      data={"enhance": "true", "styles": "nope"}).status_code == 400
    g = next(p for p in admin.get("/api/portraits").json()["portraits"] if p["id"] == pid)
    assert [c["label"] for c in g["clothing"]] == ["Sakko & Hemd", "Firmen-Shirt"]
    assert g["variants"] == ["ai", "clothing", "clothing-shirt"]
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert [s["variant"] for s in v["styles"]] == ["clothing", "clothing-shirt"]
    assert v["variants"]["clothing-shirt"]["label"] == "Firmen-Shirt"
    assert admin.get(f"/api/portraits/{pid}/image?v=clothing-shirt&w=100").status_code == 200
    assert admin.get(f"/api/portraits/{pid}/image?v=clothing-..&w=100").status_code == 400

    # einen Stil entfernen und bei Bedarf einzeln neu erzeugen
    assert admin.post(f"/api/portraits/{pid}/ai/remove?variant=clothing-shirt").status_code == 200
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing-shirt"] is None
    n = len(CALLS)
    st = _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "clothing-shirt"}).json()["job"])
    assert st["ok"] == 1 and len(CALLS) == n + 1 and CALLS[-1]["prompt"] == SHIRT["prompt"]
    assert admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "clothing-weg"}).status_code == 400

    # Stil löschen: Version bleibt am Bild (nur noch entfernbar), Erzeugen ist nicht mehr möglich
    admin.put("/api/admin/clothing-styles", json={"styles": [clothing_styles.load(_con())[0]]})
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert {"variant": "clothing-shirt", "label": "Firmen-Shirt", "deleted": True} in v["styles"]


def test_invite_in_preselected_unit_creates_styles(admin, astronaut_bytes, monkeypatch, tmp_path):
    monkeypatch.setattr(api, "INVITE_DRAFTS", tmp_path / "invites")
    monkeypatch.setattr(api, "INVITE_TRIES", auth.RateLimiter(100, 3600))
    monkeypatch.setattr(api, "INVITE_IP", auth.RateLimiter(1000, 3600))
    monkeypatch.setattr(invites, "BLOCKING", set())
    _two_styles(admin)
    admin.put("/api/admin/clothing-units", json={"by_unit": {"Pflege": ["shirt"]}})
    dir_person("Erika Pflege", unit="Pflege")
    token = admin.post("/api/invites", json={"person": "Erika Pflege", "background": "white"}).json()["link"].split("#")[1]
    g = TestClient(api.app, headers={"X-Invite-Token": token})
    assert g.post("/api/invite/photo", files={"file": ("a.png", astronaut_bytes, "image/png")}).status_code == 200
    r = g.post("/api/invite/confirm", json={"consent": True})
    assert r.status_code == 200, r.text
    api._CLOTHING_Q.join()                                   # Hintergrund-Erzeugung abwarten
    pid = next(p["id"] for p in admin.get("/api/portraits").json()["portraits"] if p["person"] == "Erika Pflege")
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing-shirt"] is not None
    assert CALLS[-1]["prompt"] == SHIRT["prompt"]
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["clothing"] is None   # nicht vorgewählt


def test_export_filter_and_avatars(admin, astronaut_bytes):
    _two_styles(admin)
    a = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)},
                   data={"enhance": "true", "styles": "shirt", "person": "Anna Shirt"}).json()["id"]
    b = admin.post("/api/process", files={"file": ("b.png", astronaut_bytes)},
                   data={"enhance": "false", "person": "Bert Master"}).json()["id"]
    ids = f"{a},{b}"
    # Filter auf einen Stil: nur das Bild mit dieser Version -> Einzeldatei
    r = admin.post("/api/export", data={"scope": "selected", "ids": ids, "variants": "clothing-shirt"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg", r.text
    assert admin.post("/api/export", data={"scope": "selected", "ids": b, "variants": "clothing-shirt"}).status_code == 404
    # mehrere Versionen: je Bild und Version eine Datei mit Namenszusatz
    r = admin.post("/api/export", data={"scope": "selected", "ids": ids, "variants": "master,clothing-shirt"})
    names = sorted(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    assert len(names) == 3 and sum("_firmen-shirt" in n for n in names) == 1 and sum("_master" in n for n in names) == 2
    assert admin.post("/api/export", data={"scope": "selected", "ids": ids, "variants": "../x"}).status_code == 400

    # Avatar: Person ohne Foto mit gewähltem Avatar -> bei „alle“/„neue“ immer dabei, auch mit Versionsfilter
    con = _con()
    pid = persons.create(con, "Vera Avatar", "mitarbeitende")
    persons.set_declined(con, pid, True, avatar="f")
    r = admin.post("/api/export", data={"scope": "all", "variants": "clothing-shirt"})
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert r.headers["x-exported-avatars"] == "1" and any(n.endswith("_avatar.jpg") for n in names), names
    r = admin.post("/api/export", data={"scope": "new"})
    assert r.status_code == 404 or "_avatar" not in "".join(zipfile.ZipFile(io.BytesIO(r.content)).namelist())
    persons.set_declined(con, pid, True, avatar="n")                 # anderer Avatar -> wieder „neu“
    assert persons.avatar_persons(con, only_new=True)[0]["id"] == pid
    restrict("anna", ("Anderswo",))                                  # andere Bereiche sehen den Avatar nicht
    assert persons.avatar_persons(con, units=["Anderswo"]) == []
