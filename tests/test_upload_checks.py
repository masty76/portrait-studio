"""SP-21: Upload-Prüfung – Tipps je Befund, Gegenlicht-Hinweis (hautton-unabhängig), einstellbare Schwellen und
blockierende Befunde, optional Ablehnung auch im Studio, Vorprüfung im Browser (precheck.js wird ausgeliefert)."""
from __future__ import annotations

import re
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

import portrait_studio.api as api
from portrait_studio import invites
from portrait_studio.config import Settings
from portrait_studio.pipeline import detect, quality

from .test_api import anon, client, login  # noqa: F401 – Fixtures
from .test_invites import guest, inv_env, make_invite, upload  # noqa: F401

CFG = Settings()
SRC = Path(quality.__file__).read_text()


def test_every_finding_has_a_tip():
    codes = set(re.findall(r'warn\("(\w+)"', SRC))
    assert codes and codes <= set(quality.TIPS), codes - set(quality.TIPS)
    assert invites.BLOCKING <= set(quality.TIPS)
    assert all(len(t) > 20 for t in quality.TIPS.values())


def _face(cx=200.0, cy=170.0, d=80.0) -> detect.Face:
    return detect.Face(box=(cx - d, cy - 0.8 * d, 2 * d, 2.4 * d), eye_r=np.array([cx - d / 2, cy]),
                       eye_l=np.array([cx + d / 2, cy]), nose=np.array([cx, cy + 0.45 * d]),
                       mouth_r=np.array([cx - 0.35 * d, cy + 0.9 * d]), mouth_l=np.array([cx + 0.35 * d, cy + 0.9 * d]),
                       score=0.99, n_faces=1)


def _scene(face_level: int, highlights: bool, bg: int = 255) -> np.ndarray:
    """Heller Hintergrund, Gesichtsoval in face_level; optional Glanzlichter (Stirn/Nase) wie bei Licht von vorne."""
    rng = np.random.default_rng(1)
    img = np.full((420, 400, 3), bg, np.uint8)
    f = _face()
    cv2.ellipse(img, (200, 200), (95, 125), 0, 0, 360, (face_level,) * 3, -1)
    img = np.clip(img.astype(int) + rng.integers(-3, 4, img.shape), 0, 255).astype(np.uint8)
    if highlights:
        for x, y in ((200, 140), (200, 205), (175, 150), (225, 150)):
            cv2.circle(img, (x, y), 6, (215, 210, 205), -1)
    return img, f


def _check(img, f):
    a = np.zeros(img.shape[:2], np.uint8)
    return {w["code"]: w for w in quality.check(img, f, a, 1.0, np.ones_like(a), a, CFG)[0]}


def test_backlit_hint_on_flat_face_in_bright_scene():
    w = _check(*_scene(70, highlights=False))
    assert "backlit" in w and w["backlit"]["tip"]
    assert "backlit" not in invites.BLOCKING          # nur Hinweis, blockiert nie per Standard


@pytest.mark.parametrize("level", [45, 90, 160])  # dunkle, mittlere, helle Haut bei Licht von vorne
def test_no_backlit_for_frontally_lit_face_any_skin_tone(level):
    """Fairness: entscheidend sind Glanzlichter IM Gesicht, nicht die Hautfarbe."""
    assert "backlit" not in _check(*_scene(level, highlights=True))


def test_warning_has_tip():
    w = _check(*_scene(70, highlights=False))
    assert all(v["tip"] for v in w.values())


# --- Einstellungen ---------------------------------------------------------------------------------------
@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def test_quality_settings_validation_and_effect(admin):
    j = admin.get("/api/admin/settings").json()
    assert j["quality_defaults"]["q_blur_threshold"] == CFG.blur_threshold
    assert {c["code"] for c in j["quality_codes"]} == set(quality.TIPS)
    assert set(j["quality_blocking"]) == invites.BLOCKING
    for bad in ({"q_blur_threshold": "abc"}, {"q_max_roll_deg": "90"}, {"q_max_yaw_ratio": "0"},
                {"q_blocking": "blurry,erfunden"}, {"q_studio_block": "2"}):
        assert admin.put("/api/admin/settings", json=bad).status_code == 400, bad
    r = admin.put("/api/admin/settings", json={"q_blur_threshold": "123", "q_max_yaw_ratio": "0.3",
                                               "q_blocking": "too_dark,blurry,blurry"})
    assert r.status_code == 200, r.text
    cfg = api._quality_cfg()
    assert cfg.blur_threshold == 123 and cfg.max_yaw_ratio == 0.3 and cfg.max_roll_deg == CFG.max_roll_deg
    assert api._blocking() == {"blurry", "too_dark"}
    assert r.json()["q_blocking"] == "blurry,too_dark"
    admin.put("/api/admin/settings", json={"q_blocking": "-"})
    assert api._blocking() == set()
    admin.put("/api/admin/settings", json={"q_blocking": "", "q_blur_threshold": ""})
    assert api._blocking() == invites.BLOCKING and api._quality_cfg().blur_threshold == CFG.blur_threshold


@pytest.fixture
def blurry(monkeypatch):
    """Prüfung meldet immer 'unscharf' (mit Tipp), sonst nichts."""
    def fake(*_a, **_k):
        return [{"code": "blurry", "text": "Bild wirkt unscharf.", "tip": "Handy ruhig halten."}], {}
    monkeypatch.setattr(quality, "check", fake)


def test_studio_warns_by_default_rejects_when_configured(admin, astronaut_bytes, blurry):
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)})
    assert r.status_code == 200 and r.json()["warnings"][0]["tip"] == "Handy ruhig halten."
    admin.put("/api/admin/settings", json={"q_studio_block": "1"})
    n = len(list(api.JOBS.iterdir())) if api.JOBS.exists() else 0
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)})
    assert r.status_code == 422 and "Tipp: Handy ruhig halten." in r.json()["detail"]
    assert (len(list(api.JOBS.iterdir())) if api.JOBS.exists() else 0) == n   # nichts gespeichert
    admin.put("/api/admin/settings", json={"q_blocking": "too_dark"})       # unscharf blockiert nicht mehr
    assert admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)}).status_code == 200
    admin.put("/api/admin/settings", json={"q_studio_block": "", "q_blocking": ""})


def test_invite_blocking_follows_settings(inv_env, astronaut_bytes, blurry):  # noqa: F811
    c = login(inv_env, "admin")
    token, _ = make_invite(c)
    g = guest(token)
    r = upload(g, astronaut_bytes).json()
    assert r["ok"] is False and r["blocking"][0]["tip"]
    c.put("/api/admin/settings", json={"q_blocking": "-"})
    assert upload(g, astronaut_bytes).json()["ok"] is True
    c.put("/api/admin/settings", json={"q_blocking": ""})


def test_precheck_script_served_and_used(client):  # noqa: F811
    js = TestClient(api.app).get("/precheck.js")
    assert js.status_code == 200 and "window.precheck" in js.text
    for page in ("invite.html", "index.html"):
        assert "/precheck.js" in (api.STATIC / page).read_text()
