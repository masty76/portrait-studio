"""SP-54: Freistellungsmodell in den Einstellungen wählbar (Qualität BiRefNet-lite / Tempo isnet).

Geprüft: Validierung, Wirkung ohne Neustart (nächstes Foto nutzt das gewählte Modell), Anzeige des wirksamen
Modells, Freigabe nicht mehr gebrauchter Modelle beim Wechsel. Das schwere BiRefNet wird hier NIE geladen
(8-GB-Grenze): die Freistellung wird abgefangen und mit isnet gerechnet.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio.pipeline import segment

from .test_api import anon, client, login  # noqa: F401 – Fixtures


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def test_choice_validated_and_shown(admin):
    j = admin.get("/api/admin/settings").json()
    assert set(j["seg_models"]) == {"birefnet-general-lite", "isnet-general-use"}
    assert j["seg_effective"] == api.settings.seg_model  # nichts gewählt -> Server-Standard
    r = admin.put("/api/admin/settings", json={"seg_model": "u2net"})
    assert r.status_code == 400
    j = admin.put("/api/admin/settings", json={"seg_model": "birefnet-general-lite"}).json()
    assert j["seg_model"] == "birefnet-general-lite" and j["seg_effective"] == "birefnet-general-lite"
    assert admin.get("/healthz").json()["seg_model"] == "birefnet-general-lite"
    j = admin.put("/api/admin/settings", json={"seg_model": ""}).json()  # zurück auf Standard
    assert j["seg_effective"] == api.settings.seg_model


def test_next_photo_uses_chosen_model(admin, astronaut_bytes, monkeypatch):
    real = segment.person_mask
    used = []

    def spy(rgb, model_name):
        used.append(model_name)
        return real(rgb, "isnet-general-use")  # nie das schwere Modell im Test rechnen

    monkeypatch.setattr(segment, "person_mask", spy)
    monkeypatch.setattr(segment, "mem_available_mb", lambda: 8000)  # genug RAM -> keine Speicherbremse
    monkeypatch.setattr(segment, "release_except", lambda keep: [])  # echte Sitzungen hier nicht anfassen
    admin.put("/api/admin/settings", json={"seg_model": "birefnet-general-lite"})
    try:
        r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)})
        assert r.status_code == 200, r.text
        assert used == ["birefnet-general-lite"]
    finally:
        admin.put("/api/admin/settings", json={"seg_model": ""})


def test_switch_releases_other_models(admin, monkeypatch):
    monkeypatch.setattr(segment, "_SESSIONS", {"birefnet-general-lite": object(), "isnet-general-use": object()})
    admin.put("/api/admin/settings", json={"seg_model": "isnet-general-use"})
    try:
        # Nur das gewählte Modell + das leichte der KI-Freistellung bleiben geladen
        assert segment.loaded_models() == ["isnet-general-use"]
    finally:
        admin.put("/api/admin/settings", json={"seg_model": ""})


def test_memory_brake_falls_back_to_light_model(admin, astronaut_bytes, monkeypatch):
    """v1.5.1: Bei knappem RAM rechnet die Pipeline mit isnet statt BiRefNet (sonst OOM-Kill des Dienstes)."""
    assert segment.choose_model("birefnet-general-lite", 6500, free_mb=2000) == "isnet-general-use"
    assert segment.choose_model("birefnet-general-lite", 6500, free_mb=7000) == "birefnet-general-lite"
    assert segment.choose_model("isnet-general-use", 6500, free_mb=100) == "isnet-general-use"
    assert segment.choose_model("birefnet-general-lite", 6500, free_mb=-1) == "birefnet-general-lite"  # unbekannt
    used = []
    real = segment.person_mask
    monkeypatch.setattr(segment, "person_mask", lambda rgb, m: used.append(m) or real(rgb, "isnet-general-use"))
    monkeypatch.setattr(segment, "mem_available_mb", lambda: 1000)
    monkeypatch.setattr(segment, "release_except", lambda keep: [])
    admin.put("/api/admin/settings", json={"seg_model": "birefnet-general-lite"})
    try:
        r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)})
        assert r.status_code == 200, r.text
        assert used == ["isnet-general-use"]
    finally:
        admin.put("/api/admin/settings", json={"seg_model": ""})
