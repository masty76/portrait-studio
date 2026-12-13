"""SP-07: Benchmark Freistellung – Segmentierungsmodelle x Kantenverfeinerung.

Rendert jedes Testbild aus tests/fixtures (plus optional --images) für jede Variante auf
dunklem Hintergrund (navy – dort ist ein heller Saum am deutlichsten) und erzeugt:
  data/qa/seg_benchmark.jpg   Kontaktbogen: Zeile = Variante, Spalten = Bild (ganz + Haar-Ausschnitt + Alpha)
  data/qa/seg_benchmark.json  Laufzeiten + Kennzahlen je Variante/Bild
Kennzahlen (ohne Ground Truth, nur Indizien – Bewertung erfolgt visuell!):
  seg_s      Laufzeit der Freistellung (CPU)
  soft_frac  Anteil halbtransparenter Pixel (5..250) an der Vordergrundfläche: hoch = breite, weiche Kante
  halo       mittlere Helligkeit (L) im äußeren Kantenring minus Hintergrund-L auf navy: hoch = heller Saum
Aufruf: .venv/bin/python -m scripts.seg_benchmark [--models isnet-general-use,u2net_human_seg] [--images a.jpg,b.jpg]
"""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from portrait_studio.config import Settings
from portrait_studio.pipeline import compose, matting, process

ap = argparse.ArgumentParser()
ap.add_argument("--models", default="isnet-general-use,u2net_human_seg,birefnet-general-lite,birefnet-portrait")
ap.add_argument("--images", default="")
args = ap.parse_args()

# Varianten der Kantenbehandlung: (Name, Settings-Overrides)
REFINES = [
    ("raw", {"alpha_refine": False, "fg_decontaminate": False}),
    ("decont", {"alpha_refine": False, "fg_decontaminate": True}),
    ("guided+decont", {"alpha_refine": True, "fg_decontaminate": True}),
]
images = sorted(Path("tests/fixtures").glob("*.[pjw][npe]*g")) + [Path(p) for p in args.images.split(",") if p]
out_dir = Settings().data_dir / "qa"
out_dir.mkdir(parents=True, exist_ok=True)
TW, TH = 205, 256                                    # Kachelgröße


def label(img, text):
    img = img.copy()
    cv2.putText(img, text, (4, 14), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 0), 1, cv2.LINE_AA)
    return img


def metrics(final, alpha, bg):
    fgm = alpha > 5
    soft = ((alpha > 5) & (alpha < 250)).sum() / max(1, fgm.sum())
    return round(float(soft), 4), matting.halo_index(final, alpha, bg)


rows, report = [], []
for model in args.models.split(","):
    for rname, over in REFINES:
        cfg = Settings(seg_model=model, **over)
        tiles = []
        for img in images:
            res = process(img.read_bytes(), cfg, background="navy")
            a = res.cutout[..., 3]
            bg = compose.render_background("navy", *res.image.shape[1::-1], cfg.backgrounds_dir)
            soft, halo = metrics(res.image, a, bg)
            report.append({"model": model, "refine": rname, "image": img.name,
                           "seg_s": res.meta["timings_s"]["segment"], "soft_frac": soft, "halo": halo})
            # Haar-Ausschnitt: oberhalb der Augen, um die obere Kopfkante
            H, W = a.shape
            cy = int(cfg.eye_center_y * H); ed = int(cfg.eye_distance * W)
            y0 = max(0, cy - int(2.2 * ed)); x0 = max(0, W // 2 - int(1.9 * ed))
            crop = res.image[y0:y0 + int(1.6 * ed), x0:x0 + int(1.3 * ed)]
            acrop = cv2.cvtColor(a[y0:y0 + int(1.6 * ed), x0:x0 + int(1.3 * ed)], cv2.COLOR_GRAY2RGB)
            tiles += [label(cv2.resize(res.image, (TW, TH)), f"{model[:14]} {rname}"),
                      label(cv2.resize(crop, (TW, TH), interpolation=cv2.INTER_NEAREST), f"halo {halo}"),
                      label(cv2.resize(acrop, (TW, TH), interpolation=cv2.INTER_NEAREST),
                            f"{res.meta['timings_s']['segment']}s soft {soft}")]
            print(json.dumps(report[-1]))
        rows.append(np.hstack(tiles))
sheet = np.vstack(rows)
cv2.imwrite(str(out_dir / "seg_benchmark.jpg"), cv2.cvtColor(sheet, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 88])
(out_dir / "seg_benchmark.json").write_text(json.dumps(report, indent=1))
print("Übersicht:", out_dir / "seg_benchmark.jpg")
