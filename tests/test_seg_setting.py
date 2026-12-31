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
    assert set(j["seg_models"]) == {"birefnet-general-lite", "isnet-general-use", "modnet"}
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


def test_brake_default_protects_8gb_container():
    """SP-90: BiRefNet-lite braucht > 5.8 GB allein (+ Dienst ~1 GB) – bei 8 GB RAM (≈ 7.1 GB frei) muss die
    Bremse schon im Code-Standard isnet wählen, nicht erst über eine .env-Zeile."""
    from portrait_studio.config import Settings
    need = Settings.model_fields["heavy_min_free_mb"].default  # Code-Standard, unabhängig von .env
    assert need >= 8000  # auch frisch gestartet (≈ 7.5 GB frei) einheitlich isnet
    assert segment.effective_model("birefnet-general-lite", need, free_mb=7600) == "isnet-general-use"
    assert segment.effective_model("birefnet-general-lite", need, free_mb=10000) == "birefnet-general-lite"
    assert segment.effective_model("isnet-general-use", need, free_mb=100) == "isnet-general-use"


def test_effective_model_shown_in_healthz_and_settings(admin, monkeypatch):
    """SP-90: /healthz und die Einstellungen zeigen, welches Modell die Speicherbremse gerade wirklich rechnet."""
    admin.put("/api/admin/settings", json={"seg_model": "birefnet-general-lite"})
    try:
        monkeypatch.setattr(segment, "mem_available_mb", lambda: 3000)
        h = admin.get("/healthz").json()
        assert h["seg_model"] == "birefnet-general-lite" and h["seg_model_effective"] == "isnet-general-use"
        b = admin.get("/api/admin/settings").json()["seg_brake"]
        assert b == {"now": "isnet-general-use", "free_mb": 3000, "min_free_mb": api.settings.heavy_min_free_mb}
        monkeypatch.setattr(segment, "mem_available_mb", lambda: 20000)
        assert admin.get("/healthz").json()["seg_model_effective"] == "birefnet-general-lite"
    finally:
        admin.put("/api/admin/settings", json={"seg_model": ""})
