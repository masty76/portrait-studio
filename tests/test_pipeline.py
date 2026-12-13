"""Tests der Pipeline-Stufen. Jede Stufe hat mindestens einen Test für das
erwartete Verhalten und einen für einen Fehler-/Grenzfall."""
from __future__ import annotations

import io

import cv2
import numpy as np
import pytest
from PIL import Image

from portrait_studio.config import Settings
from portrait_studio.pipeline import align, compose, detect, normalize, process
from portrait_studio.pipeline import io as pio

from .conftest import encode

CFG = Settings()


# --- SP-01 Laden ---------------------------------------------------------------
def test_load_downscales_and_rgb():
    big = np.zeros((3000, 1000, 3), np.uint8)
    out = pio.load_image(encode(big), max_side=2048)
    assert max(out.shape[:2]) == 2048 and out.shape[2] == 3


def test_load_applies_exif_orientation():
    img = Image.new("RGB", (400, 200), "red")          # quer gespeichert
    exif = img.getexif(); exif[0x0112] = 6               # Orientation=6: 90° drehen
    buf = io.BytesIO(); img.save(buf, "JPEG", exif=exif)
    out = pio.load_image(buf.getvalue(), 2048)
    assert out.shape[:2] == (400, 200)                   # jetzt hochkant


def test_load_rejects_garbage():
    with pytest.raises(pio.InputError):
        pio.load_image(b"kein bild", 2048)


# --- SP-02 Gesichtserkennung ------------------------------------------------------
def test_detect_finds_astronaut(astronaut_bytes):
    rgb = pio.load_image(astronaut_bytes, 2048)
    f = detect.detect_face(rgb, CFG.models_dir / CFG.yunet_model)
    assert f.n_faces >= 1 and f.score > 0.8
    assert f.eye_r[0] < f.eye_l[0]                       # "rechtes" Auge liegt im Bild links
    assert 20 < f.eye_distance < 200


def test_detect_no_face_raises():
    with pytest.raises(detect.NoFaceError):
        detect.detect_face(np.full((400, 400, 3), 128, np.uint8), CFG.models_dir / CFG.yunet_model)


# --- SP-03 Ausrichtung ------------------------------------------------------------
def test_alignment_puts_eyes_at_target(astronaut_bytes):
    rgb = pio.load_image(astronaut_bytes, 2048)
    f = detect.detect_face(rgb, CFG.models_dir / CFG.yunet_model)
    W, H = CFG.output_width, CFG.output_height
    m = align.similarity_matrix(f, W, H, CFG.eye_center_x, CFG.eye_center_y, CFG.eye_distance)
    pts = np.vstack([np.array([f.eye_r, f.eye_l]).T, [1, 1]])  # homogene Koordinaten (3x2)
    er, el = (m @ pts).T
    assert abs(er[1] - el[1]) < 1.0                       # waagrecht
    assert abs(np.linalg.norm(el - er) - CFG.eye_distance * W) < 1.0
    assert np.allclose((er + el) / 2, [CFG.eye_center_x * W, CFG.eye_center_y * H], atol=1.0)


# --- SP-04 Hintergrund/Komposition ---------------------------------------------------
def test_presets_render_all():
    for name in compose.list_presets(CFG.backgrounds_dir):
        bg = compose.render_background(name, 64, 80, CFG.backgrounds_dir)
        assert bg is None or bg.shape == (80, 64, 3)


def test_composite_alpha():
    fg = np.full((2, 2, 3), 200, np.uint8); bg = np.zeros((2, 2, 3), np.uint8)
    a = np.array([[255, 0], [128, 0]], np.uint8)
    out = compose.composite(fg, a, bg)
    assert out[0, 0, 0] == 200 and out[0, 1, 0] == 0 and 95 < out[1, 0, 0] < 105


def test_unknown_background():
    with pytest.raises(KeyError):
        compose.render_background("gibtsnicht", 10, 10, CFG.backgrounds_dir)


# --- SP-05 Normalisierung (ADR-003) ---------------------------------------------------
def test_exposure_gain_is_bounded():
    dark = np.full((100, 100, 3), 20, np.uint8)            # ganzes Foto sehr dunkel
    _, gain = normalize.exposure(dark, dark, 0.95, 0.98, 0.75, 1.35)
    assert gain == pytest.approx(1.35)                       # nicht mehr als erlaubt


def _scene_with_face(face_value: int) -> np.ndarray:
    """Normal belichtete Szene (weiße Fläche = Lichter) mit Gesicht in beliebigem Hautton."""
    img = np.full((200, 200, 3), 120, np.uint8)
    img[:20] = 245                                           # Lichter (Wand/Hemd)
    img[60:140, 60:140] = (face_value, int(face_value * 0.8), int(face_value * 0.65))
    return img


def test_exposure_independent_of_skin_tone():
    """ADR-016: gleiche Szene, dunkles vs. helles Gesicht -> gleicher Faktor, Hautton bleibt."""
    gains = []
    for face in (45, 200):
        img = _scene_with_face(face)
        out, gain = normalize.exposure(img, img, 0.95, 0.98, 0.75, 1.35)
        gains.append(gain)
        assert abs(int(out[100, 100, 0]) - face) <= 0.05 * 255  # Gesicht kaum verändert
    assert gains[0] == gains[1]


def test_local_contrast_keeps_skin_tone():
    """ADR-016: Feinkontrast verändert die mittlere Helligkeit dunkler wie heller Flächen kaum."""
    rng = np.random.default_rng(0)
    for base in (45, 200):
        img = np.clip(rng.normal(base, 6, (200, 200, 3)), 0, 255).astype(np.uint8)
        img[:, :100] = np.clip(img[:, :100].astype(int) - 25, 0, 255)   # etwas Struktur/Ausleuchtung
        out = normalize.local_contrast(img)
        Li = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)[..., 0].astype(float)
        Lo = cv2.cvtColor(out, cv2.COLOR_RGB2LAB)[..., 0].astype(float)
        assert abs(Lo[50:150, 120:180].mean() - Li[50:150, 120:180].mean()) < 3


def test_exposure_is_linear_not_gamma():
    """Unterbelichtetes Foto: Schatten nicht stärker angehoben als Lichter (relativ)."""
    img = np.full((100, 100, 3), 40, np.uint8); img[:10] = 160
    out, gain = normalize.exposure(img, img, 0.95, 0.98, 0.75, 1.35)
    L_in = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)[..., 0].astype(float)
    L_out = cv2.cvtColor(out, cv2.COLOR_RGB2LAB)[..., 0].astype(float)
    assert gain > 1.2
    assert L_out[50, 50] / L_in[50, 50] == pytest.approx(L_out[0, 0] / L_in[0, 0], rel=0.05)


def test_white_balance_reduces_cast():
    img = np.zeros((50, 50, 3), np.uint8); img[:] = (180, 140, 110)   # warmer Farbstich
    alpha = np.full((50, 50), 255, np.uint8)
    out, _, info = normalize.white_balance(img, alpha, 1.0)
    assert info["method"] == "neutral-weighted"
    assert np.ptp(out[0, 0].astype(int)) < np.ptp(img[0, 0].astype(int))


# --- SP-18 Robuster Weißabgleich ------------------------------------------------------
def _wb_scene(cast=(1.0, 1.0, 1.0), clothing=(230, 110, 40), neutral_frac=0.25):
    """Synthetische Szene 200x200: Gesicht (Hautfarbe), farbige Kleidung, ein grauer
    Bereich (Kragen/Hemd). ``cast`` multipliziert alles = Farbstich der Aufnahme."""
    img = np.zeros((200, 200, 3), np.float32)
    img[:] = clothing
    img[: int(200 * neutral_frac)] = (128, 128, 128)          # neutrale Fläche oben
    face = np.zeros((200, 200), np.uint8); face[60:120, 60:140] = 255
    img[face > 0] = (190, 140, 115)                            # Haut (bleibt Referenz-frei)
    img = np.clip(img * np.array(cast), 0, 255).astype(np.uint8)
    return img, np.full((200, 200), 255, np.uint8), face


def test_wb_colored_clothing_no_counter_cast():
    """QA-Befund: oranger Anzug darf keinen Blaustich erzeugen (alte Version: B-Gain 1.25)."""
    img, alpha, face = _wb_scene()
    _, gains, info = normalize.white_balance(img, alpha, 1.0, face)
    assert info["method"] == "neutral-weighted"
    assert max(abs(g - 1) for g in gains) < 0.02, gains


def test_wb_still_corrects_real_cast_with_colored_clothing():
    """Echter Blaustich (Kunstlicht/Schatten) wird trotz oranger Kleidung korrigiert."""
    img, alpha, face = _wb_scene(cast=(0.88, 1.0, 1.15))
    out, gains, _ = normalize.white_balance(img, alpha, 1.0, face, max_face_shift=100)
    assert gains[0] > 1.05 and gains[2] < 0.95, gains
    gray = out[10, 10].astype(int)
    assert np.ptp(gray) < np.ptp(img[10, 10].astype(int)) / 3   # Grau wird wieder grau


def test_wb_skips_without_neutral_areas():
    """Nur gesättigte Flächen -> lieber gar nicht korrigieren als raten."""
    img, alpha, face = _wb_scene(neutral_frac=0.0)
    out, gains, info = normalize.white_balance(img, alpha, 1.0, face)
    assert info["method"] == "skipped" and gains == [1.0, 1.0, 1.0]
    assert np.array_equal(out, img)


def test_wb_face_shift_is_limited():
    """ADR-003: Korrektur darf die Gesichtsfarbe nur begrenzt verschieben."""
    img, alpha, face = _wb_scene(cast=(0.8, 1.0, 1.25))
    out, _, info = normalize.white_balance(img, alpha, 1.0, face, max_face_shift=3.0)
    assert info["face_ab_shift"] <= 3.05 and info["strength"] < 1.0
    lab0 = cv2.cvtColor(img, cv2.COLOR_RGB2LAB)[face > 0][:, 1:].astype(float).mean(0)
    lab1 = cv2.cvtColor(out, cv2.COLOR_RGB2LAB)[face > 0][:, 1:].astype(float).mean(0)
    assert np.linalg.norm(lab1 - lab0) <= 3.1


def test_wb_head_mask_excludes_hair():
    """Braune Haare (fast neutral, warm) dürfen nicht als Neutralreferenz dienen."""
    img, alpha, face = _wb_scene()
    img[:60, 40:160] = (150, 130, 105)                          # Haare über dem Gesicht
    head = np.zeros_like(face); head[:130, 40:160] = 255
    _, without, _ = normalize.white_balance(img, alpha, 1.0, face)        # Gegenprobe
    _, gains, _ = normalize.white_balance(img, alpha, 1.0, face, head)
    assert max(abs(g - 1) for g in without) > 0.03, without
    assert max(abs(g - 1) for g in gains) < 0.02, gains


@pytest.mark.slow
def test_wb_astronaut_no_blue_cast(astronaut_bytes):
    """Regression QA 2026-11-10: Astronautin im orangen Anzug."""
    res = process(astronaut_bytes, CFG, background="studio-grey")
    r, _, b = res.meta["white_balance_gains"]
    assert b < 1.08 and r > 0.92, res.meta["white_balance"]


# --- Gesamtpipeline (mit Attrappe statt rembg) ----------------------------------------
def test_process_end_to_end_fake_seg(astronaut_bytes, fake_seg):
    res = process(astronaut_bytes, CFG, background="navy", seg_fn=fake_seg)
    assert res.image.shape == (CFG.output_height, CFG.output_width, 3)
    assert res.cutout.shape[2] == 4
    assert res.meta["face"]["n_faces"] >= 1


def test_empty_mask_gives_pure_background(astronaut_bytes):
    """Wo die Maske 0 ist, muss exakt der Hintergrund erscheinen (keine Foto-Reste)."""
    res = process(astronaut_bytes, CFG, background="navy", seg_fn=lambda rgb, _m: np.zeros(rgb.shape[:2], np.uint8))
    bg = compose.render_background("navy", CFG.output_width, CFG.output_height, CFG.backgrounds_dir)
    assert np.array_equal(res.image, bg)


def test_process_transparent(astronaut_bytes, fake_seg):
    res = process(astronaut_bytes, CFG, background="transparent", seg_fn=fake_seg)
    assert res.image.shape[2] == 4 and res.image[0, 0, 3] == 0


def test_consistency_same_eye_position_across_scales(astronaut_bytes, fake_seg):
    """Kernversprechen: unabhängig von Fotogröße/Abstand landen die Augen gleich.
    Wir simulieren "weiter weg" durch Verkleinern + Einbetten in größere Fläche."""
    rgb = pio.load_image(astronaut_bytes, 2048)
    canvas = np.full((1400, 1400, 3), 90, np.uint8)
    small = np.asarray(Image.fromarray(rgb).resize((350, 350)))
    canvas[300:650, 800:1150] = small
    for data in (astronaut_bytes, encode(canvas)):
        f = detect.detect_face(pio.load_image(data, 2048), CFG.models_dir / CFG.yunet_model)
        m = align.similarity_matrix(f, CFG.output_width, CFG.output_height, CFG.eye_center_x,
                                    CFG.eye_center_y, CFG.eye_distance)
        c = m @ np.array([*f.eye_center, 1.0])
        assert np.allclose(c, [CFG.eye_center_x * CFG.output_width, CFG.eye_center_y * CFG.output_height], atol=1)


@pytest.mark.slow
def test_process_real_segmentation(astronaut_bytes):
    """Integrationstest mit echtem rembg-Modell."""
    res = process(astronaut_bytes, CFG, background="white")
    alpha = res.cutout[..., 3]
    h, w = alpha.shape
    # Augenregion muss Vordergrund sein, obere Ecken Hintergrund
    assert alpha[int(CFG.eye_center_y * h), int(CFG.eye_center_x * w)] > 200
    assert alpha[5, 5] < 30 and alpha[5, -5] < 30


def test_heic_upload_is_read(astronaut_bytes):
    """SP-19: iPhone-HEIC wird gelesen (pillow-heif), inkl. EXIF-Drehung."""
    import io as _io

    from PIL import Image

    from portrait_studio.pipeline import io as pio
    src = Image.open(_io.BytesIO(astronaut_bytes)).convert("RGB")
    exif = Image.Exif()
    exif[0x0112] = 6  # 90° im Uhrzeigersinn anzeigen
    buf = _io.BytesIO()
    src.save(buf, format="HEIF", quality=90, exif=exif.tobytes())
    data = buf.getvalue()
    assert data[4:12] == b"ftypheic"
    rgb = pio.load_image(data, 4000)
    assert rgb.shape[:2] == (src.width, src.height)   # gedreht: Breite/Höhe vertauscht
