"""Visuelle QA: rendert alle Testbilder aus tests/fixtures mit allen Hintergründen
nach data/qa/<bild>__<hintergrund>.jpg und eine Kontaktbogen-Übersicht data/qa/_sheet.jpg.
Aufruf: .venv/bin/python -m scripts.qa_render [--bg studio-grey,navy]
"""
import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image

from portrait_studio.config import settings
from portrait_studio.pipeline import process

ap = argparse.ArgumentParser()
ap.add_argument("--bg", default="studio-grey,white,navy,transparent")
args = ap.parse_args()
out = settings.data_dir / "qa"
out.mkdir(parents=True, exist_ok=True)
tiles = []
for img in sorted(Path("tests/fixtures").glob("*.[pjw][npe]*g")):
    for bg in args.bg.split(","):
        res = process(img.read_bytes(), settings, background=bg)
        im = Image.fromarray(res.image)
        if im.mode == "RGBA":  # Schachbrett zeigt Transparenz
            chk = np.indices((im.height, im.width)).sum(0) // 32 % 2 * 60 + 160
            base = Image.fromarray(np.dstack([chk] * 3).astype(np.uint8)); base.paste(im, mask=im)
            im = base
        name = f"{img.stem}__{bg}.jpg"
        im.convert("RGB").save(out / name, quality=88)
        tiles.append(im.convert("RGB").resize((256, 320)))
        print(name, json.dumps({k: res.meta[k] for k in ("warnings", "exposure_gain", "timings_s")}, ensure_ascii=False))
if tiles:
    cols = len(args.bg.split(","))
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (256 * cols, 320 * rows), "black")
    for i, t in enumerate(tiles):
        sheet.paste(t, (256 * (i % cols), 320 * (i // cols)))
    sheet.save(out / "_sheet.jpg", quality=85)
    print("Übersicht:", out / "_sheet.jpg")
