"""SP-65: Master + Versionen (ADR-027) – KI-Versionen aus dem Master neu erzeugen, "veraltet", entfernen.

OpenAI wird gemockt (conftest sperrt echte Aufrufe): die Attrappe färbt das Bild leicht, damit man die neue Version
erkennt, und prüft, dass sie den Master MIT Standard-Hintergrund bekommt.
"""
from __future__ import annotations

import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import appsettings, auth, versions
from portrait_studio.pipeline import enhance_openai

from .test_api import anon, client, login  # noqa: F401 – Fixtures

CALLS: list[dict] = []


@pytest.fixture
def admin(anon, monkeypatch):  # noqa: F811
    CALLS.clear()

    def fake_enhance(rgb, key, model, prompt=None, usage_out=None):
        assert rgb.ndim == 3 and rgb.shape[2] == 3          # Master auf Hintergrund, kein Alpha
        CALLS.append({"prompt": prompt, "shape": rgb.shape})
        if usage_out is not None:
            usage_out.update(input_tokens=10, output_tokens=20, total_tokens=30)
        return np.clip(rgb.astype(int) + 5, 0, 255).astype(np.uint8)

    monkeypatch.setattr(enhance_openai, "enhance", fake_enhance)
    monkeypatch.setattr(enhance_openai, "available", lambda cfg: True)
    return login(TestClient(api.app), "admin")


def _upload(c, data) -> str:
    r = c.post("/api/process", files={"file": ("a.png", data)})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _wait(c, job):
    for _ in range(200):
        st = c.get(f"/api/versions/regenerate/{job}").json()
        if not st["running"]:
            return st
        time.sleep(0.05)
    raise AssertionError("Neu-Erzeugung hängt")


def test_versions_regenerate_outdated_remove(admin, astronaut_bytes):
    pid = _upload(admin, astronaut_bytes)                      # ohne KI
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert v["ai"] is None and v["ai_url"] is None and "ai=false" in v["master"]["url"]
    assert admin.get(v["master"]["url"]).status_code == 200

    # KI-Version für ein Bild erzeugen (ohne Kleidung)
    st = _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "clothing": False}).json()["job"])
    assert st["ok"] == 1 and len(CALLS) == 1
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert v["ai"]["outdated"] is False and v["ai"]["clothing"] is False
    assert (api.JOBS / pid / "enhanced.jpg").exists()
    p = admin.get("/api/portraits").json()["portraits"][0]
    assert p["ai_enhanced"] is True and p["exported"] is None

    # Standard-Hintergrund ändern -> veraltet
    con = auth.connect(api.AUTH_DB)
    other = next(k for k in api._presets() if k not in (api._default_bg(), "transparent"))
    appsettings.put(con, "default_background", other)
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert v["ai"]["outdated"] and "Standard-Hintergrund geändert" in v["ai"]["reasons"]
    assert admin.get("/api/versions/regenerate/preview?scope=outdated").json()["count"] == 1
    st = _wait(admin, admin.post("/api/versions/regenerate", json={"scope": "outdated"}).json()["job"])
    assert st["ok"] == 1
    assert admin.get(f"/api/portraits/{pid}/versions").json()["ai"]["outdated"] is False
    assert admin.get("/api/versions/regenerate/preview?scope=outdated").json()["count"] == 0

    # Entfernen -> Master gilt wieder
    assert admin.post(f"/api/portraits/{pid}/ai/remove").status_code == 200
    assert admin.get(f"/api/portraits/{pid}/versions").json()["ai"] is None
    assert not (api.JOBS / pid / "enhanced.jpg").exists()


def test_clothing_only_single_and_kept_in_bulk(admin, astronaut_bytes):
    a, b = _upload(admin, astronaut_bytes), _upload(admin, astronaut_bytes)
    r = admin.post("/api/versions/regenerate", json={"ids": [a, b], "clothing": True})
    assert r.status_code == 400                                 # Kleidung nur für EIN Bild
    assert admin.post("/api/versions/regenerate", json={"scope": "all", "clothing": True}).status_code == 400
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [a], "clothing": True}).json()["job"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [b], "clothing": False}).json()["job"])
    clothing_prompt = appsettings.get(auth.connect(api.AUTH_DB), "ai_clothing_prompt")
    CALLS.clear()
    _wait(admin, admin.post("/api/versions/regenerate", json={"scope": "all"}).json()["job"])
    assert len(CALLS) == 2
    assert sum(clothing_prompt in (c["prompt"] or "") for c in CALLS) == 1   # nur a behält den Kleidungswechsel
    assert versions.uses_clothing(versions.read_meta(api.JOBS / a))
    assert not versions.uses_clothing(versions.read_meta(api.JOBS / b))


def test_ai_failure_keeps_master_and_old_version(admin, astronaut_bytes, monkeypatch):
    pid = _upload(admin, astronaut_bytes)
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "clothing": False}).json()["job"])
    before = (api.JOBS / pid / "enhanced.jpg").read_bytes()

    def boom(*a, **k):
        raise RuntimeError("Kontingent erschöpft")
    monkeypatch.setattr(enhance_openai, "enhance", boom)
    st = _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid]}).json()["job"])
    assert st["ok"] == 0 and "Kontingent" in st["results"][0]["error"]
    assert (api.JOBS / pid / "enhanced.jpg").read_bytes() == before


def test_rights_and_ai_off(admin, client, astronaut_bytes, monkeypatch):  # noqa: F811
    pid = _upload(admin, astronaut_bytes)
    # Bearbeitung darf nur ausgewählte (eigene/sichtbare) Bilder, keine Sammel-Neuerzeugung
    assert client.post("/api/versions/regenerate", json={"scope": "outdated"}).status_code == 403
    monkeypatch.setattr(enhance_openai, "available", lambda cfg: False)
    assert admin.post("/api/versions/regenerate", json={"ids": [pid]}).status_code == 400
    assert TestClient(api.app).get(f"/api/portraits/{pid}/versions").status_code == 401


def test_gallery_version_labels(admin, astronaut_bytes):
    """Galerie (2026-12-13): alle Bilder einer Person – neuestes freigegebenes "aktuell", nicht freigegebene
    "pendent", ältere "alt"; Kleidungs-Version mit Label aus den Einstellungen."""
    def up():
        r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}, data={"person": "Erika Muster"})
        assert r.status_code == 200, r.text
        return r.json()["id"]
    old, new, pend = up(), up(), up()
    con = auth.connect(api.AUTH_DB)
    from portrait_studio import portraits
    portraits.set_status(con, pend, "pending", None)
    appsettings.put(con, "ai_clothing_label", "Hemd")
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [new], "clothing": True}).json()["job"])
    got = {p["id"]: p for p in admin.get("/api/portraits").json()["portraits"]}
    assert (got[old]["version"], got[new]["version"], got[pend]["version"]) == ("alt", "aktuell", "pendent")
    assert got[new]["clothing_label"] == "Hemd" and got[old]["clothing_label"] is None
    # Label gehört zur erzeugten Version: späteres Umbenennen ändert nur neue Versionen
    appsettings.put(con, "ai_clothing_label", "Sakko")
    got = {p["id"]: p for p in admin.get("/api/portraits").json()["portraits"]}
    assert got[new]["clothing_label"] == "Hemd"
    # Filter ändern die Labels nicht
    only = admin.get("/api/portraits?status=approved").json()["portraits"]
    assert {p["id"]: p["version"] for p in only} == {new: "aktuell", old: "alt"}
