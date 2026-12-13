"""Tests der Qualitätsprüfung (SP-05b): keine Fehlalarme bei gutem Bild,
korrekte Warnung bei typischen Handyfehlern (unscharf, dunkel, Kopf am Rand)."""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from portrait_studio.config import Settings
from portrait_studio.pipeline import process

from .conftest import encode

CFG = Settings()


def codes(res):
    return {w["code"] for w in res.meta["warnings"]}


def _rgb(b):
    return cv2.cvtColor(cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)


def test_good_photo_has_no_crop_or_blur_warning(astronaut_bytes, fake_seg):
    res = process(astronaut_bytes, CFG, seg_fn=fake_seg)
    assert not codes(res) & {"blurry", "head_cropped", "shoulders_cropped", "too_dark"}


def test_blurry_detected(astronaut_bytes, fake_seg):
    blurred = cv2.GaussianBlur(_rgb(astronaut_bytes), (0, 0), 6)
    assert "blurry" in codes(process(encode(blurred), CFG, seg_fn=fake_seg))


def test_dark_detected(astronaut_bytes, fake_seg):
    dark = (_rgb(astronaut_bytes).astype(np.float32) * 0.18).astype(np.uint8)
    res = process(encode(dark), CFG, seg_fn=fake_seg)
    assert "too_dark" in codes(res)
    assert res.meta["exposure_gain"] > 1.0   # wird aufgehellt, aber begrenzt


def test_dark_skin_in_lit_scene_not_too_dark(astronaut_bytes, fake_seg):
    """ADR-016: dunkles Gesicht in normal belichteter Szene ist kein Belichtungsfehler."""
    rgb = _rgb(astronaut_bytes).copy()
    from portrait_studio.pipeline import detect
    f = detect.detect_face(rgb, CFG.models_dir / CFG.yunet_model)
    x, y, w, h = (int(v) for v in f.box)
    rgb[y:y + h, x:x + w] = (rgb[y:y + h, x:x + w].astype(np.float32) * 0.3).astype(np.uint8)
    res = process(encode(rgb), CFG, seg_fn=fake_seg)
    assert res.meta["metrics"]["face_luma_before"] < 0.22
    assert "too_dark" not in codes(res)


def test_head_cropped_when_person_touches_top(astronaut_bytes):
    full = lambda rgb, _m: np.full(rgb.shape[:2], 255, np.uint8)  # noqa: E731 – Person bis an alle Ränder
    assert "head_cropped" in codes(process(astronaut_bytes, CFG, seg_fn=full))


def test_low_resolution_detected(astronaut_bytes, fake_seg):
    small = cv2.resize(_rgb(astronaut_bytes), (160, 160), interpolation=cv2.INTER_AREA)
    res = process(encode(small, ".png"), CFG, seg_fn=fake_seg)
    assert "low_resolution" in codes(res)


def test_yaw_ratio_frontal_vs_profile():
    """SP-08: Nase weit neben der Augenmitte = Profil -> head_turned."""
    from portrait_studio.pipeline.detect import Face
    def face(nose_x):
        return Face(box=(0, 0, 100, 100), eye_r=np.array([40.0, 50]), eye_l=np.array([60.0, 50]),
                    nose=np.array([nose_x, 60]), mouth_r=np.array([42.0, 75]), mouth_l=np.array([58.0, 75]),
                    score=0.9, n_faces=1)
    assert abs(face(50).yaw_ratio) < 0.01
    assert face(62).yaw_ratio == pytest.approx(0.6)
    assert face(62).yaw_ratio > CFG.max_yaw_ratio > face(55).yaw_ratio


def test_pitch_ratio_and_hint():
    """SP-15: Nase nahe der Augenlinie (Kopf im Nacken) bzw. nahe am Mund (Kinn gesenkt) -> head_pitched (Hinweis,
    blockiert per Standard nicht). Frontal (0.5–0.65) kein Hinweis."""
    from portrait_studio.invites import BLOCKING
    from portrait_studio.pipeline import quality
    from portrait_studio.pipeline.detect import Face

    def face(nose_y, nose_x=50.0):
        return Face(box=(0, 0, 100, 100), eye_r=np.array([40.0, 50]), eye_l=np.array([60.0, 50]),
                    nose=np.array([nose_x, nose_y]), mouth_r=np.array([42.0, 70]), mouth_l=np.array([58.0, 70]),
                    score=0.9, n_faces=1)
    assert face(61).pitch_ratio == pytest.approx(0.55)
    assert face(54).pitch_ratio < CFG.pitch_min and face(68).pitch_ratio > CFG.pitch_max
    img = np.full((100, 100, 3), 128, np.uint8)
    a = np.zeros((100, 100), np.uint8)

    def codes(f):
        return {w["code"] for w in quality.check(img, f, a, 1.0, np.ones_like(a), a, CFG)[0]}
    assert "head_pitched" not in codes(face(61))
    assert "head_pitched" in codes(face(54)) and "head_pitched" in codes(face(68))
    assert "head_pitched" not in codes(face(54, nose_x=62))   # Profil: nur head_turned, keine Nicken-Aussage
    assert "head_pitched" not in BLOCKING
