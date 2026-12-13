"""SP-44: KI-bearbeitete Bilder tragen die IPTC-Kennzeichnung (XMP DigitalSourceType), andere nicht."""
import io

import numpy as np
from PIL import Image

from portrait_studio import render
from portrait_studio.pipeline.io import AI_SOURCE_TYPE, encode_image

MARK = AI_SOURCE_TYPE.encode()


def _job(tmp_path, with_ai: bool):
    rgba = np.zeros((1280, 1024, 4), np.uint8)
    rgba[300:1000, 300:700] = (120, 90, 70, 255)  # "Person"
    (tmp_path / "cutout.png").write_bytes(encode_image(rgba, "PNG"))
    if with_ai:
        (tmp_path / "enhanced.jpg").write_bytes(encode_image(np.full((1280, 1024, 3), 128, np.uint8), "JPEG",
                                                             ai_edited=True))
    return tmp_path


def test_encode_marks_jpeg_and_png():
    a = np.zeros((16, 16, 3), np.uint8)
    for fmt in ("JPEG", "PNG"):
        data = encode_image(a, fmt, ai_edited=True)
        assert MARK in data
        assert "xmp" in Image.open(io.BytesIO(data)).info
        assert MARK not in encode_image(a, fmt)


def test_render_marks_only_ai_images(tmp_path):
    job = _job(tmp_path, with_ai=True)
    args = (job, "white", "4:5")
    ai_jpg, _ = render.render(*args, "jpg", tmp_path, 0.4)
    ai_png, _ = render.render(*args, "png", tmp_path, 0.4)
    assert MARK in ai_jpg and MARK in ai_png
    # Original ohne KI (SP-11) und Freistellung sind nicht KI-bearbeitet -> keine Kennzeichnung
    plain, _ = render.render(*args, "jpg", tmp_path, 0.4, ai=False)
    cut, _ = render.render(*args, "cutout", tmp_path, 0.4)
    assert MARK not in plain and MARK not in cut


def test_render_without_ai_file_is_unmarked(tmp_path):
    data, _ = render.render(_job(tmp_path, with_ai=False), "white", "4:5", "jpg", tmp_path, 0.4)
    assert MARK not in data
