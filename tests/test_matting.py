"""SP-07: Tests für Kantenverfeinerung und Farbsaum-Entfernung (pipeline/matting.py).

Synthetische Szenen mit bekannter Wahrheit (Vordergrund F, alter Hintergrund B, Alpha a):
Foto I = a·F + (1-a)·B. Daran lässt sich messen, ob der Saum wirklich verschwindet.
"""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from portrait_studio.config import Settings
from portrait_studio.pipeline import compose, matting, process

NAVY = np.array([27, 42, 74], np.float32)


def _hair_scene(h=600, w=600, seed=0):
    """Dunkelbraune 'Haar'-Textur vor hellgrauem Hintergrund, weiche Kante mit Strähnen.
    Kantenbreite relativ zur Bildgröße wie in der Pipeline (sonst passt der Filterradius nicht)."""
    rng = np.random.default_rng(seed)
    f = np.clip(np.array([90, 65, 40], np.float32) + rng.normal(0, 12, (h, w, 1)), 0, 255)  # (h,w,3)
    b = np.full((h, w, 3), 215, np.float32)
    a = np.zeros((h, w), np.float32)
    cv2.circle(a, (w // 2, h), int(h * 0.75), 1.0, -1)        # Kopfrund
    a = cv2.GaussianBlur(a, (0, 0), 3)                        # weiche Haarkante
    strands = (rng.random((h, w)) < 0.005).astype(np.float32)  # einzelne Strähnen außerhalb
    a = np.clip(a + cv2.GaussianBlur(strands, (0, 0), 1.2) * 3, 0, 1)
    img = a[..., None] * f + (1 - a[..., None]) * b
    return img.astype(np.uint8), (a * 255).astype(np.uint8), f.astype(np.uint8)


def _band_error(fg_rgb, alpha, f_true):
    """Fehler der Komposition auf Navy gegenüber der Wahrheit, nur in der Kante."""
    a = alpha.astype(np.float32)[..., None] / 255
    band = (alpha > 10) & (alpha < 245)
    got = a * fg_rgb.astype(np.float32) + (1 - a) * NAVY
    want = a * f_true.astype(np.float32) + (1 - a) * NAVY
    return float(np.abs(got - want)[band].mean())


def test_decontamination_removes_halo():
    img, alpha, f_true = _hair_scene()
    naive = _band_error(img, alpha, f_true)                     # bisher: Foto-Pixel direkt
    est = _band_error(matting.estimate_foreground(img, alpha), alpha, f_true)
    # gemessen 2026-11-10: 19.0 -> 9.0 (-53 %); Rest v. a. isolierte Strähnen ohne Vordergrund-Nachbarn
    assert est < 0.6 * naive, (est, naive)


def test_decontamination_keeps_interior_and_background():
    img, alpha, _ = _hair_scene()
    out = matting.estimate_foreground(img, alpha)
    sure = (alpha >= 250) | (alpha == 0)
    assert np.array_equal(out[sure], img[sure])


def test_decontamination_noop_without_edges():
    img = np.full((50, 50, 3), 100, np.uint8)
    hard = np.zeros((50, 50), np.uint8); hard[10:40, 10:40] = 255
    assert np.array_equal(matting.estimate_foreground(img, hard), img)


def test_refine_alpha_sharpens_blurry_mask_at_image_edge():
    """Weiche Modellmaske an einer scharfen Bildkante -> Guided Filter macht sie etwas schärfer.
    Realistische Skala (1000 px, Unschärfe sigma 4 wie hochskalierte Modellmaske). Gemessener
    Gewinn ~20-25 % – bewusst nur moderat gefordert (Option, Default aus, siehe SP-07)."""
    n = 1000
    img = np.zeros((n, n, 3), np.uint8); img[:, :n // 2] = (60, 40, 30); img[:, n // 2:] = (210, 210, 210)
    truth = np.zeros((n, n), np.float32); truth[:, :n // 2] = 255
    blurry = cv2.GaussianBlur(truth, (0, 0), 4).astype(np.uint8)
    refined = matting.refine_alpha(img, blurry, eps=1e-3)
    err = lambda m: float(np.abs(m.astype(np.float32) - truth).mean())  # noqa: E731
    assert err(refined) < 0.85 * err(blurry), (err(refined), err(blurry))


def test_refine_alpha_keeps_sure_regions():
    rng = np.random.default_rng(1)
    img = rng.integers(0, 255, (300, 300, 3), dtype=np.uint8)
    a = np.zeros((300, 300), np.uint8); cv2.circle(a, (150, 150), 90, 255, -1)
    out = matting.refine_alpha(img, a)
    assert out[150, 150] == 255 and out[5, 5] == 0
    assert out.shape == a.shape and out.dtype == np.uint8


def test_halo_index_detects_light_fringe():
    bg = np.broadcast_to(NAVY.astype(np.uint8), (100, 100, 3)).copy()
    a = np.zeros((100, 100), np.uint8); a[30:70, 30:70] = 255
    clean = bg.copy(); clean[30:70, 30:70] = (80, 60, 40)
    fringe = clean.copy(); fringe[27:73, 27:73][a[27:73, 27:73] == 0] = 200   # heller Rand außen
    assert matting.halo_index(fringe, a, bg) > matting.halo_index(clean, a, bg) + 20


def test_pipeline_flags(fake_seg, astronaut_bytes):
    on = process(astronaut_bytes, Settings(alpha_refine=True), background="navy", seg_fn=fake_seg)
    off = process(astronaut_bytes, Settings(alpha_refine=False, fg_decontaminate=False),
                  background="navy", seg_fn=fake_seg)
    assert {"refine", "decontaminate"} <= set(on.meta["timings_s"])
    assert not {"refine", "decontaminate"} & set(off.meta["timings_s"])


@pytest.mark.slow
def test_astronaut_halo_reduced(astronaut_bytes):
    """Regression QA 2026-11-10: heller Saum um die Haare auf Navy (echtes Modell)."""
    cfg = Settings()
    bg = compose.render_background("navy", cfg.output_width, cfg.output_height, cfg.backgrounds_dir)
    raw = process(astronaut_bytes, Settings(fg_decontaminate=False), background="navy")
    new = process(astronaut_bytes, cfg, background="navy")
    h_raw = matting.halo_index(raw.image, raw.cutout[..., 3], bg)
    h_new = matting.halo_index(new.image, new.cutout[..., 3], bg)
    assert h_new < 0.6 * h_raw, (h_new, h_raw)


def test_session_without_memory_arena(monkeypatch):
    """SP-07b: ORT-Arena aus, sonst wächst der Speicher je Inferenz (BiRefNet: OOM bei Lauf 2)."""
    import rembg

    from portrait_studio.pipeline import segment
    seen = {}
    monkeypatch.setattr(rembg, "new_session", lambda name, sess_opts=None: seen.update(name=name, so=sess_opts))
    segment._session.cache_clear()
    try:
        segment._session("isnet-general-use")
    finally:
        segment._session.cache_clear()
    so = seen["so"]
    assert seen["name"] == "isnet-general-use"
    assert so.enable_cpu_mem_arena is False and so.enable_mem_pattern is False
    assert so.inter_op_num_threads == 1 and so.intra_op_num_threads >= 1


def test_heavy_models_serialized():
    """SP-07b: BiRefNet nur einzeln (Speicherspitze ~7 GB), kleine Modelle parallel."""
    from portrait_studio.pipeline import segment
    assert segment._is_heavy("birefnet-general-lite") and segment._is_heavy("birefnet-portrait")
    assert not segment._is_heavy("isnet-general-use") and not segment._is_heavy("u2net_human_seg")
