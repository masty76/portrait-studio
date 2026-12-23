"""SP-22/SP-20: Leichte Retusche (pipeline/retouch.py) + Retusche-Typ in Ausgabeprofilen und Export.

Kern-Invariante (Ethikregel, docs/GRUNDSAETZE.md): der Hautton bleibt – a*/b* der Haut unverändert, mittlere Helligkeit
praktisch gleich, für helle und dunkle Haut gleich behandelt. Aufgehellt werden nur Augenweiß/Zähne, und nur wenn
sie deutlich heller als die Haut der Person sind.
"""
from __future__ import annotations

import io

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

import portrait_studio.api as api
from portrait_studio import output_presets, render
from portrait_studio.config import Settings
from portrait_studio.pipeline import detect, retouch

from .test_api import anon, client, login  # noqa: F401 – Fixtures

CFG = Settings()


def _face(cx=200.0, cy=200.0, d=100.0) -> detect.Face:
    """Synthetische Landmarks: Augen waagerecht im Abstand d, Mund 0.9 d unter der Augenmitte."""
    return detect.Face(box=(cx - d, cy - d, 2 * d, 2.5 * d), eye_r=np.array([cx - d / 2, cy]),
                       eye_l=np.array([cx + d / 2, cy]), nose=np.array([cx, cy + 0.45 * d]),
                       mouth_r=np.array([cx - 0.35 * d, cy + 0.9 * d]), mouth_l=np.array([cx + 0.35 * d, cy + 0.9 * d]),
                       score=0.99, n_faces=1)


def _skin(lab_lab: tuple[float, float, float], size=400, noise=4.0, seed=0) -> np.ndarray:
    """Hautfläche mit Porenrauschen in L* (CIE-Lab), als RGB uint8."""
    rng = np.random.default_rng(seed)
    L = np.full((size, size), lab_lab[0], np.float32) + cv2.GaussianBlur(
        rng.normal(0, noise, (size, size)).astype(np.float32), (0, 0), 1.0) * 2.5
    lab = np.dstack([L, np.full_like(L, lab_lab[1]), np.full_like(L, lab_lab[2])]).astype(np.float32)
    rgb = cv2.cvtColor(lab, cv2.COLOR_Lab2RGB)
    return np.clip(rgb * 255 + 0.5, 0, 255).astype(np.uint8)


def _lab(rgb: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(rgb.astype(np.float32) / 255, cv2.COLOR_RGB2Lab)


def _skin_sel(face: detect.Face, shape) -> np.ndarray:
    return retouch.masks(shape, face)["skin_region"] > 0.9


ALPHA = np.full((400, 400), 255, np.uint8)
# Typische Haut-Lab-Werte (L*, a*, b*): hell, mittel, dunkel
TONES = {"hell": (72, 12, 16), "mittel": (55, 14, 22), "dunkel": (32, 12, 16)}


def test_none_and_no_face_unchanged():
    img = _skin(TONES["mittel"])
    assert retouch.apply(img, ALPHA, _face(), "none") is img
    assert retouch.apply(img, ALPHA, None, "light") is img
    with pytest.raises(ValueError):
        retouch.apply(img, ALPHA, _face(), "stark")


@pytest.mark.parametrize("tone", list(TONES))
def test_smoothing_keeps_skin_tone(tone):
    """Poren werden geglättet (Streuung von L* sinkt deutlich), Mittelwert L*, a*, b* bleibt (±0.5)."""
    img, f = _skin(TONES[tone]), _face()
    out = retouch.apply(img, ALPHA, f, "light")
    sel = _skin_sel(f, img.shape)
    li, lo = _lab(img)[sel], _lab(out)[sel]
    assert lo[:, 0].std() < 0.75 * li[:, 0].std()
    assert np.abs(lo.mean(0) - li.mean(0)).max() < 0.5


def test_light_and_dark_skin_treated_alike():
    """Gleiche Textur auf heller und dunkler Haut -> gleiche relative Glättung, gleiche (kleine) Mittelwert-Änderung."""
    f = _face()
    res = {}
    for tone in ("hell", "dunkel"):
        img = _skin(TONES[tone], seed=3)
        out = retouch.apply(img, ALPHA, f, "light")
        sel = _skin_sel(f, img.shape)
        li, lo = _lab(img)[sel], _lab(out)[sel]
        res[tone] = (lo[:, 0].std() / li[:, 0].std(), lo[:, 0].mean() - li[:, 0].mean())
    assert abs(res["hell"][0] - res["dunkel"][0]) < 0.1
    assert abs(res["hell"][1] - res["dunkel"][1]) < 0.3


def test_outside_face_untouched():
    img, f = _skin(TONES["hell"]), _face()
    out = retouch.apply(img, ALPHA, f, "light")
    far = retouch.masks(img.shape, f)["face"] < 1e-3
    assert np.array_equal(out[far], img[far])


def _with_patch(tone, center, lab_patch, r=(14, 6)):
    img = _skin(TONES[tone], noise=0.5)
    lab = _lab(img)
    cv2.ellipse(lab, (int(center[0]), int(center[1])), r, 0, 0, 360, lab_patch, -1)
    return np.clip(cv2.cvtColor(lab, cv2.COLOR_Lab2RGB) * 255 + 0.5, 0, 255).astype(np.uint8)


@pytest.mark.parametrize("tone", ["hell", "dunkel"])
def test_eye_white_brightened_and_less_yellow(tone):
    f = _face()
    sclera = (88.0, 1.0, 9.0)  # hell, farbarm, leicht gelblich
    img = _with_patch(tone, f.eye_r + [12, 0], sclera)
    out = retouch.apply(img, ALPHA, f, "light")
    p = (int(f.eye_r[1]), int(f.eye_r[0] + 12))
    li, lo = _lab(img)[p], _lab(out)[p]
    assert lo[0] > li[0] + 1.0      # heller
    assert lo[0] < li[0] + retouch.EYE_L_GAIN + 0.5   # aber dezent
    assert lo[2] < li[2]            # weniger gelb


def test_skin_around_eyes_not_brightened_for_dark_skin():
    """Dunkle, farbarme Haut neben dem Auge ist NICHT 'deutlich heller als die Haut' -> bleibt unverändert."""
    f = _face()
    patch = (TONES["dunkel"][0] + 5, 4.0, 6.0)   # farbarm, aber kaum heller als die Haut
    img = _with_patch("dunkel", f.eye_r + [12, 0], patch)
    out = retouch.apply(img, ALPHA, f, "light")
    p = (int(f.eye_r[1]), int(f.eye_r[0] + 12))
    assert abs(_lab(out)[p][0] - _lab(img)[p][0]) < 1.0


def test_teeth_brightened_lips_not():
    f = _face()
    mouth = (f.mouth_r + f.mouth_l) / 2
    img = _with_patch("mittel", mouth, (80.0, 2.0, 14.0), r=(20, 5))          # Zähne
    out = retouch.apply(img, ALPHA, f, "light")
    p = (int(mouth[1]), int(mouth[0]))
    assert _lab(out)[p][0] > _lab(img)[p][0] + 1.0
    lips = _with_patch("mittel", mouth, (50.0, 35.0, 15.0), r=(20, 5))        # rote Lippen
    out = retouch.apply(lips, ALPHA, f, "light")
    assert abs(_lab(out)[p][0] - _lab(lips)[p][0]) < 1.0
    assert abs(_lab(out)[p][1] - _lab(lips)[p][1]) < 0.5


def test_real_face_skin_tone_unchanged(astronaut_bytes):
    """Echtes Foto (Pipeline-Vorlage): mittlere Gesichtsfarbe ändert sich kaum."""
    from portrait_studio.pipeline import io as pio
    rgb = pio.load_image(astronaut_bytes, 1600)
    f = detect.detect_face(rgb, CFG.models_dir / CFG.yunet_model)
    out = retouch.apply(rgb, np.full(rgb.shape[:2], 255, np.uint8), f, "light")
    sel = retouch.masks(rgb.shape, f)["skin_region"] > 0.9
    d = _lab(out)[sel].mean(0) - _lab(rgb)[sel].mean(0)
    assert abs(d[0]) < 2.0 and abs(d[1]) < 0.5 and abs(d[2]) < 0.5


# --- Ausgabeprofile / API ----------------------------------------------------------------------------------
def test_preset_retouch_validation():
    v = output_presets.validate({"name": "x", "retouch": "light"}, {""})
    assert v["retouch"] == "light"
    assert output_presets.validate({"name": "x"}, {""})["retouch"] == "none"
    with pytest.raises(ValueError):
        output_presets.validate({"name": "x", "retouch": "stark"}, {""})


def test_migration_adds_retouch_column(tmp_path):
    import sqlite3
    con = sqlite3.connect(tmp_path / "old.db")
    con.execute("CREATE TABLE output_presets (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE, "
                "fmt TEXT NOT NULL DEFAULT '4:5', width INTEGER NOT NULL DEFAULT 1024, dpi INTEGER NOT NULL DEFAULT 300, "
                "background TEXT NOT NULL DEFAULT '', type TEXT NOT NULL DEFAULT 'jpg', quality INTEGER NOT NULL "
                "DEFAULT 92, filename TEXT NOT NULL DEFAULT '{name}', sort INTEGER NOT NULL DEFAULT 100, "
                "created REAL NOT NULL)")
    con.execute("INSERT INTO output_presets (name, created) VALUES ('Alt', 0)")
    output_presets.init(con)
    assert [p["retouch"] for p in output_presets.list_all(con)] == ["none"]


def test_render_retouch_param(tmp_path, astronaut_bytes):
    from portrait_studio.pipeline import process
    res = process(astronaut_bytes, CFG, seg_fn=lambda rgb, _m: np.full(rgb.shape[:2], 255, np.uint8))
    cv2.imwrite(str(tmp_path / "cutout.png"), cv2.cvtColor(res.cutout, cv2.COLOR_RGBA2BGRA))
    plain, _ = render.render(tmp_path, "white", "4:5", "png", CFG.backgrounds_dir, CFG.eye_center_y)
    soft, _ = render.render(tmp_path, "white", "4:5", "png", CFG.backgrounds_dir, CFG.eye_center_y, retouch="light")
    a, b = (np.asarray(Image.open(io.BytesIO(x)).convert("RGB")).astype(int) for x in (plain, soft))
    assert a.shape == b.shape and np.abs(a - b).max() > 0
    assert np.abs(a - b).mean() < 1.0          # nur Gesicht, dezent
    with pytest.raises(ValueError):
        render.render(tmp_path, "white", "4:5", "png", CFG.backgrounds_dir, CFG.eye_center_y, retouch="stark")


@pytest.fixture
def admin(anon):  # noqa: F811
    return login(TestClient(api.app), "admin")


def test_export_with_retouch_preset(admin, astronaut_bytes):
    r = admin.post("/api/process", files={"file": ("a.png", astronaut_bytes)})
    assert r.status_code == 200, r.text
    port = r.json()["id"]
    body = {"name": "Team-Seite", "fmt": "1:1", "width": 400, "dpi": 72, "type": "png", "retouch": "light"}
    pr = admin.post("/api/admin/output-presets", json=body)
    assert pr.status_code == 200 and pr.json()["retouch"] == "light"
    assert admin.post("/api/admin/output-presets", json={**body, "name": "B", "retouch": "x"}).status_code == 400
    soft = admin.post("/api/export", data={"scope": "selected", "ids": port, "preset": pr.json()["id"]})
    assert soft.status_code == 200 and Image.open(io.BytesIO(soft.content)).size == (400, 400)
    # ad hoc: retouch-Parameter, Vorschau-Cache getrennt nach Retusche
    q = {"fmt": "1:1", "type": "png", "w": 300}
    a = admin.get(f"/api/portraits/{port}/image", params=q)
    b = admin.get(f"/api/portraits/{port}/image", params={**q, "retouch": "light"})
    assert a.status_code == b.status_code == 200 and a.content != b.content
    assert admin.get(f"/api/portraits/{port}/image", params={**q, "retouch": "x"}).status_code == 400
    assert admin.post("/api/export", data={"scope": "selected", "ids": port, "retouch": "x"}).status_code == 400


def test_render_without_ai_uses_template(tmp_path):
    """SP-11: Für KI-veredelte Portraits bleibt das Original abrufbar (ai=False -> Vorlage + Hintergrund)."""
    rgba = np.zeros((1280, 1024, 4), np.uint8)
    rgba[300:1280, 300:724] = (40, 200, 40, 255)          # grüne "Person"
    cv2.imwrite(str(tmp_path / "cutout.png"), cv2.cvtColor(rgba, cv2.COLOR_RGBA2BGRA))
    cv2.imwrite(str(tmp_path / "enhanced.jpg"), np.full((1280, 1024, 3), (0, 0, 255), np.uint8))  # rot (BGR)
    args = (tmp_path, "white", "4:5", "jpg", CFG.backgrounds_dir, CFG.eye_center_y)
    ki = np.asarray(Image.open(io.BytesIO(render.render(*args)[0])).convert("RGB")).astype(int)
    orig = np.asarray(Image.open(io.BytesIO(render.render(*args, ai=False)[0])).convert("RGB")).astype(int)
    assert ki[600, 500, 0] > 200 and ki[600, 500, 1] < 60         # KI-Bild (rot)
    assert orig[600, 500, 1] > 150 and orig[600, 500, 0] < 100    # Vorlage (grün)
    assert orig[50, 50].min() > 240                                # weißer Hintergrund
