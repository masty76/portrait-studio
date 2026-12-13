"""SP-46: Ausschnitt manuell nachjustieren (Zoom/Position/Drehung) + Kommentar je Bild.

Prüft: Grenzen/Identität; Unterkante der Person rutscht nie ins Bild; Render nutzt adjust.json (alle Wege);
Editor-Vorschau mit adj ohne Speichern; Speichern setzt "neu" + leert Vorschau-Cache; Zurücksetzen löscht die Datei.
"""
from __future__ import annotations

import numpy as np
import pytest

import portrait_studio.api as api
from portrait_studio import render
from portrait_studio.pipeline.io import encode_image

from .test_api import anon, client  # noqa: F401 – Fixtures


def test_normalize_limits_and_identity():
    assert render.normalize_adjust(None) is None
    assert render.normalize_adjust({"zoom": 1, "dx": 0, "dy": 0, "rotate": 0}) is None
    a = render.normalize_adjust({"zoom": 9, "dx": -5, "dy": 0.1, "rotate": 99})
    assert a == {"zoom": 1.6, "dx": -0.2, "dy": 0.1, "rotate": 15.0}
    with pytest.raises(ValueError):
        render.normalize_adjust({"zoom": float("nan")})


@pytest.mark.parametrize("adj", [{"zoom": 1.5, "dx": 0.1, "dy": -0.2, "rotate": 0.0},
                                 {"zoom": 1.0, "dx": 0.0, "dy": -0.2, "rotate": 12.0}])
def test_bottom_edge_stays_out_of_frame(adj):
    """Person reicht bis zum unteren Rand -> auch nach Zoom/Verschieben nach oben/Drehen keine Lücke unten."""
    h, w = 500, 400
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[150:, 50:350] = (120, 90, 70, 255)  # Oberkörper bis zum unteren Rand
    out = render.apply_adjust(rgba, render.normalize_adjust(adj), 0.4)
    # Mitte der untersten Zeile bleibt Person (Alpha > 0): keine sichtbare Kante
    assert out[-1, w // 2, 3] > 200


def test_identity_returns_same_array():
    a = np.zeros((10, 10, 4), np.uint8)
    assert render.apply_adjust(a, None, 0.4) is a


def _job(tmp_path):
    rgba = np.zeros((1280, 1024, 4), np.uint8)
    rgba[300:, 300:700] = (120, 90, 70, 255)
    (tmp_path / "cutout.png").write_bytes(encode_image(rgba, "PNG"))
    return tmp_path


def test_render_uses_saved_adjust(tmp_path):
    job = _job(tmp_path)
    base, _ = render.render(job, "white", "4:5", "jpg", tmp_path, 0.4, width=200)
    (job / render.ADJUST_FILE).write_text('{"zoom": 1.4, "dx": 0.1, "dy": 0, "rotate": 0}')
    moved, _ = render.render(job, "white", "4:5", "jpg", tmp_path, 0.4, width=200)
    assert moved != base
    (job / render.ADJUST_FILE).write_text("kaputt")  # defekte Datei -> unverändert rendern statt Fehler
    assert render.render(job, "white", "4:5", "jpg", tmp_path, 0.4, width=200)[0] == base


def test_api_edit_preview_save_reset(client, astronaut_bytes):  # noqa: F811
    pid = client.post("/api/process", files={"file": ("a.png", astronaut_bytes)}).json()["id"]
    thumb = client.get(f"/api/portraits/{pid}/image?w=200").content
    prev = client.get(f"/api/portraits/{pid}/image?w=200&adj=1.4,0.1,0,5")
    assert prev.status_code == 200 and prev.content != thumb
    assert client.get(f"/api/portraits/{pid}/image?w=200&adj=x").status_code == 400
    assert not (api.JOBS / pid / render.ADJUST_FILE).exists()           # Vorschau speichert nichts

    r = client.put(f"/api/portraits/{pid}/edit", json={"zoom": 1.4, "dx": 0.1, "dy": 0, "rotate": 5,
                                                       "comment": "  Brille   spiegelt "})
    assert r.status_code == 200 and r.json()["adjusted_changed"]
    assert (api.JOBS / pid / render.ADJUST_FILE).exists()
    p = next(x for x in client.get("/api/portraits").json()["portraits"] if x["id"] == pid)
    assert p["comment"] == "Brille spiegelt" and p["adjust"]["zoom"] == 1.4 and p["exported"] is None
    assert client.get(f"/api/portraits/{pid}/image?w=200").content != thumb  # Cache geleert

    # nur Kommentar ändern -> keine Nachjustierung
    assert not client.put(f"/api/portraits/{pid}/edit", json={"zoom": 1.4, "dx": 0.1, "rotate": 5,
                                                              "comment": "ok"}).json()["adjusted_changed"]
    r = client.put(f"/api/portraits/{pid}/edit", json={"comment": ""})   # zurücksetzen
    assert r.json()["adjust"] is None and not (api.JOBS / pid / render.ADJUST_FILE).exists()
    assert client.get(f"/api/portraits/{pid}/image?w=200").content == thumb
