"""SP-57: Standard-Avatar bei Verzicht auf ein Foto.

Prüft: Zeichnung (Geometrie wie ein Portrait, transparent um die Silhouette, keine Hautfarbe, deterministisch);
Wahl über den Einladungslink und durch die Verwaltung; Abruf nur bei Verzicht + Avatar und nur für berechtigte
Konten; öffentliche Vorschau ohne Personendaten; Aufheben des Verzichts löscht die Wahl; Verzichtsdatum bleibt.
"""
from __future__ import annotations

import io
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import avatar
from portrait_studio.config import settings

from .test_api import anon, login  # noqa: F401 – Fixtures
from .test_declined import _get, _link_token, _person


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def _cut(kind):
    return avatar.cutout(kind, settings.output_width, settings.output_height, settings.eye_center_y,
                         settings.eye_distance)


def test_cutout_geometry_and_neutral_colour():
    for kind in avatar.KINDS:
        a = _cut(kind)
        assert a.shape == (settings.output_height, settings.output_width, 4)
        alpha = a[..., 3]
        assert alpha[0, 0] == 0 and alpha[5, settings.output_width // 2] == 0       # oben transparent
        assert alpha[-1, settings.output_width // 2] == 255                         # Schultern bis zum Rand
        eye_row = round(settings.output_height * settings.eye_center_y)
        assert alpha[eye_row, settings.output_width // 2] == 255                    # Kopf auf Augenhöhe
        # grau: keine Hautfarbe (Kanäle fast gleich), keine Gesichtszüge
        rgb = a[alpha == 255][:, :3].astype(int)
        assert (rgb.max(axis=1) - rgb.min(axis=1)).max() <= 30
    assert np.array_equal(_cut("n"), _cut("n"))
    assert not np.array_equal(_cut("f"), _cut("m"))
    with pytest.raises(ValueError):
        _cut("x")


def test_render_formats():
    for fmt, ratio in (("4:5", 0.8), ("1:1", 1.0), ("2:3", 2 / 3)):
        data, mime = avatar.render("n", "white", fmt, "jpg", settings.backgrounds_dir, settings.output_width,
                                   settings.output_height, settings.eye_center_y, settings.eye_distance, width=200)
        im = Image.open(io.BytesIO(data))
        assert mime == "image/jpeg" and abs(im.width / im.height - ratio) < 0.02
    data, mime = avatar.render("f", "white", "4:5", "cutout", settings.backgrounds_dir, settings.output_width,
                               settings.output_height, settings.eye_center_y, settings.eye_distance, width=100)
    assert mime == "image/png" and Image.open(io.BytesIO(data)).mode == "RGBA"


def test_public_preview(anon):  # noqa: F811
    r = TestClient(api.app).get("/api/avatar/m?width=80")
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
    assert TestClient(api.app).get("/api/avatar/x").status_code == 404


def test_decline_with_avatar_via_link(admin):
    pid = _person(admin, "Ava Tar")
    token = _link_token(admin, pid)
    guest = TestClient(api.app)
    h = {"X-Invite-Token": token}
    assert guest.post("/api/invite/decline", headers=h, json={"avatar": "q"}).status_code == 422
    assert guest.post("/api/invite/decline", headers=h, json={"avatar": "f"}).status_code == 200
    p = _get(admin, pid)
    assert p["declined"] and p["avatar"] == "f"
    r = admin.get(f"/api/persons/{pid}/avatar?fmt=1:1&width=120")
    assert r.status_code == 200 and "avatar-" in r.headers["content-disposition"]
    assert Image.open(io.BytesIO(r.content)).size == (120, 120)
    # ohne Login kein Zugriff auf den Avatar einer Person
    assert TestClient(api.app).get(f"/api/persons/{pid}/avatar").status_code in (401, 403)


def test_admin_sets_avatar_keeps_date_and_undo_clears(admin):
    pid = _person(admin)
    assert admin.get(f"/api/persons/{pid}/avatar").status_code == 404          # kein Verzicht
    admin.post(f"/api/persons/{pid}/declined", json={"declined": True})
    since = _get(admin, pid)["declined"]
    assert admin.get(f"/api/persons/{pid}/avatar").status_code == 404          # Verzicht, aber kein Avatar
    assert admin.post(f"/api/persons/{pid}/declined", json={"declined": True, "avatar": "z"}).status_code == 422
    p = admin.post(f"/api/persons/{pid}/declined", json={"declined": True, "avatar": "n"}).json()
    assert p["avatar"] == "n" and p["declined"] == since                         # Datum bleibt
    assert admin.get(f"/api/persons/{pid}/avatar").status_code == 200
    p = admin.post(f"/api/persons/{pid}/declined", json={"declined": False}).json()
    assert not p["declined"] and p["avatar"] == ""
    assert admin.get(f"/api/persons/{pid}/avatar").status_code == 404


def test_pages_offer_avatar():
    static = Path(api.__file__).parent / "static"
    inv = (static / "invite.html").read_text()
    assert 'id="decline-box"' in inv and "/api/avatar/f" in inv and "avatar: avatarChoice" in inv
    assert "setAvatar(" in (static / "persons.html").read_text()
