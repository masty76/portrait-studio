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
        CALLS.append({"prompt": prompt, "shape": rgb.shape, "mean": float(rgb.mean())})
        if usage_out is not None:
            usage_out.update(input_tokens=10, output_tokens=20, total_tokens=30)
        return np.clip(rgb.astype(int) + 5 * len(CALLS), 0, 255).astype(np.uint8)  # je Aufruf anders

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
    assert v["variants"] == {"ai": None, "clothing": None} and "v=master" in v["master"]["url"]
    assert admin.get(v["master"]["url"]).status_code == 200

    # KI-Veredelung für ein Bild erzeugen
    st = _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "ai"}).json()["job"])
    assert st["ok"] == 1 and len(CALLS) == 1
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert v["variants"]["ai"]["outdated"] is False and v["variants"]["clothing"] is None
    assert (api.JOBS / pid / "enhanced.jpg").exists()
    p = admin.get("/api/portraits").json()["portraits"][0]
    assert p["ai_enhanced"] is True and p["exported"] is None and p["variants"] == ["ai"]

    # KI-Version ist freigestellt -> anderer Hintergrund wirkt sofort, ohne neuen KI-Aufruf (2026-12-13)
    assert (api.JOBS / pid / "enhanced_cutout.png").exists()
    con = auth.connect(api.AUTH_DB)
    base = api._default_bg()
    other = next(k for k in api._presets() if k not in (base, "transparent"))
    img = f"/api/portraits/{pid}/image?v=ai&w=200"
    on_base, on_other = admin.get(f"{img}&bg={base}").content, admin.get(f"{img}&bg={other}").content
    assert on_base != on_other
    appsettings.put(con, "default_background", other)
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert v["variants"]["ai"]["outdated"] is False                 # Hintergrund macht nicht mehr veraltet
    # Ohne Freistellung (z. B. noch in Arbeit) gilt der Hintergrund weiterhin als Grund -> veraltet
    (api.JOBS / pid / "enhanced_cutout.png").unlink()
    v = admin.get(f"/api/portraits/{pid}/versions").json()
    assert v["variants"]["ai"]["outdated"] and "Standard-Hintergrund geändert" in v["variants"]["ai"]["reasons"]
    assert admin.get("/api/versions/regenerate/preview?scope=outdated").json()["count"] == 1
    st = _wait(admin, admin.post("/api/versions/regenerate", json={"scope": "outdated"}).json()["job"])
    assert st["ok"] == 1
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["ai"]["outdated"] is False
    assert admin.get("/api/versions/regenerate/preview?scope=outdated").json()["count"] == 0

    # Entfernen -> Master gilt wieder
    assert admin.post(f"/api/portraits/{pid}/ai/remove?variant=ai").status_code == 200
    assert admin.get(f"/api/portraits/{pid}/versions").json()["variants"]["ai"] is None
    assert not (api.JOBS / pid / "enhanced.jpg").exists()
    assert admin.get("/api/portraits").json()["portraits"][0]["ai_enhanced"] is False


def test_two_variants_side_by_side(admin, astronaut_bytes):
    """ADR-028: Veredelung UND Kleidungs-Version bleiben nebeneinander; Standard-Ausgabe = Kleidung."""
    pid = _upload(admin, astronaut_bytes)
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "ai"}).json()["job"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "clothing"}).json()["job"])
    clothing_prompt = appsettings.get(auth.connect(api.AUTH_DB), "ai_clothing_prompt")
    assert [c["prompt"] == clothing_prompt for c in CALLS] == [False, True]
    # ADR-030: Kleidung entsteht aus der Veredelung (Fake hellt je Aufruf auf -> Eingabe heller als der Master)
    assert CALLS[1]["mean"] > CALLS[0]["mean"] + 3
    d = api.JOBS / pid
    assert (d / "enhanced.jpg").exists() and (d / "clothing.jpg").exists()
    assert versions.present(d) == ["ai", "clothing"]
    v = admin.get(f"/api/portraits/{pid}/versions").json()["variants"]
    assert v["ai"] and v["clothing"] and v["clothing"]["label"]
    img = f"/api/portraits/{pid}/image"
    # Standard = Kleidung; v=ai / v=master gezielt (unterschiedliche Bilder)
    std, cl, ai, master = (admin.get(img + q).content for q in ("", "?v=clothing", "?v=ai", "?v=master"))
    assert std == cl and ai != cl and master != ai
    assert admin.get(img + "?v=xyz").status_code == 400
    # Export mit bestimmter Version
    r = admin.post("/api/export", data={"scope": "selected", "ids": pid, "variant": "ai"})
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    # Kleidung entfernen -> Veredelung bleibt, Standard wird die Veredelung
    admin.post(f"/api/portraits/{pid}/ai/remove?variant=clothing")
    assert versions.present(d) == ["ai"] and admin.get(img).content == ai


def test_clothing_only_single_and_kept_in_bulk(admin, astronaut_bytes):
    a, b = _upload(admin, astronaut_bytes), _upload(admin, astronaut_bytes)
    r = admin.post("/api/versions/regenerate", json={"ids": [a, b], "variant": "clothing"})
    assert r.status_code == 400                                 # Kleidung neu nur für EIN Bild
    assert admin.post("/api/versions/regenerate", json={"scope": "all", "variant": "clothing"}).status_code == 400
    # ADR-030: Kleidung nur, wenn es die Veredelung gibt
    r = admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "clothing"})
    assert r.status_code == 409 and "KI-Veredelung" in r.json()["detail"]
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "ai"}).json()["job"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "clothing"}).json()["job"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [b], "variant": "ai"}).json()["job"])
    clothing_prompt = appsettings.get(auth.connect(api.AUTH_DB), "ai_clothing_prompt")
    CALLS.clear()
    pre = admin.get("/api/versions/regenerate/preview?scope=all").json()
    assert pre["count"] == 3 and pre["by_variant"] == {"ai": 2, "clothing": 1}
    _wait(admin, admin.post("/api/versions/regenerate", json={"scope": "all"}).json()["job"])
    assert len(CALLS) == 3
    prompts = [c["prompt"] == clothing_prompt for c in CALLS]
    assert sum(prompts) == 1 and prompts.index(True) > 0       # Kleidung erst nach der Veredelung
    assert versions.present(api.JOBS / a) == ["ai", "clothing"] and versions.present(api.JOBS / b) == ["ai"]
    assert not admin.get(f"/api/portraits/{a}/versions").json()["variants"]["clothing"]["outdated"]


def test_clothing_outdated_after_new_enhancement(admin, astronaut_bytes):
    """ADR-030: neue Veredelung -> Kleidungs-Version veraltet; „veraltete erneuern“ macht beide in richtiger Reihenfolge."""
    a = _upload(admin, astronaut_bytes)
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "ai"}).json()["job"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "clothing"}).json()["job"])
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "ai"}).json()["job"])
    st = admin.get(f"/api/portraits/{a}/versions").json()["variants"]["clothing"]
    assert st["outdated"] and "KI-Veredelung wurde neu erzeugt" in st["reasons"]
    # Veredelung entfernen -> Kleidung bleibt, aber veraltet; neu erzeugen geht erst wieder mit Veredelung
    admin.post(f"/api/portraits/{a}/ai/remove?variant=ai")
    st = admin.get(f"/api/portraits/{a}/versions").json()["variants"]["clothing"]
    assert "KI-Veredelung fehlt" in st["reasons"]
    assert admin.post("/api/versions/regenerate", json={"ids": [a], "variant": "clothing"}).status_code == 409


def test_migrate_legacy_job(tmp_path):
    """Vor 1.3: eine KI-Version in enhanced.jpg; mit Kleidung -> clothing.jpg. Idempotent."""
    import json
    for name, opts in (("a", ["clothing"]), ("b", [])):
        d = tmp_path / name
        d.mkdir()
        (d / "enhanced.jpg").write_bytes(b"x")
        (d / "meta.json").write_text(json.dumps({"ai_enhanced": True, "ai_options": opts,
                                                 "ai_basis": {"background": "bg", "prompt": "p", "clothing_label": "Hemd"}}))
    assert versions.migrate_all(tmp_path) == 2
    assert versions.present(tmp_path / "a") == ["clothing"] and not (tmp_path / "a" / "enhanced.jpg").exists()
    assert versions.clothing_label(versions.read_meta(tmp_path / "a"), "X") == "Hemd"
    assert versions.present(tmp_path / "b") == ["ai"]
    assert versions.migrate_all(tmp_path) == 2 and versions.present(tmp_path / "a") == ["clothing"]


def test_ai_failure_keeps_master_and_old_version(admin, astronaut_bytes, monkeypatch):
    pid = _upload(admin, astronaut_bytes)
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [pid], "variant": "ai"}).json()["job"])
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
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [new], "variant": "ai"}).json()["job"])  # ADR-030
    _wait(admin, admin.post("/api/versions/regenerate", json={"ids": [new], "variant": "clothing"}).json()["job"])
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


def test_new_pages_need_login(admin):
    """1.3: Export, Bestandsfotos, KI-Versionen als eigene Seiten (nur mit Anmeldung)."""
    for page in ("export.html", "import.html", "aiversions.html"):
        assert admin.get(f"/{page}").status_code == 200
        r = TestClient(api.app).get(f"/{page}", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/login.html"
