"""SP-08: Kennzahlen der Pipeline über den Testkorpus (Golden-Werte) + Kontaktbogen.

Eingabe:  data/corpus/* (scripts/fetch_corpus.py), tests/corpus/manifest.json
Ausgabe:  ohne --write: Tabelle auf stdout + data/qa/corpus_sheet.jpg (Original | Ergebnis je Bild)
          mit --write:  tests/corpus/golden.json (Sollwerte für tests/test_corpus.py)
Warum Kennzahlen statt Pixelvergleich: Pixel-Goldens brechen bei jeder Bibliotheks-/Modellversion; die
Kennzahlen bilden ab, was fachlich zählt (Ausrichtung, Belichtung, Weißabgleich, Saum, Prüfbefunde, Hautton).
Grenzen: Hautton wird im inneren Gesichtsoval gemessen (Median L*a*b*); Bart/Brille/Schatten gehen mit ein.
Aufruf:   .venv/bin/python -m scripts.corpus_golden [--write] [--only name1,name2]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from portrait_studio.config import Settings
from portrait_studio.pipeline import compose, detect, matting, normalize, process, retouch

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "tests" / "corpus" / "manifest.json"
# Je Freistellungsmodell eine Datei (golden.json = BiRefNet-lite, sonst golden-<modell>.json; 8-GB-Grenze)


def golden_file(model: str) -> Path:
    return ROOT / "tests" / "corpus" / ("golden.json" if model == "birefnet-general-lite" else f"golden-{model}.json")
BG = "navy"  # auf dunklem Grund sind Säume am deutlichsten (SP-07)


def face_lab(rgb: np.ndarray, cfg: Settings) -> tuple[list[float], dict]:
    """Median L*a*b* (CIE-Skala: L 0..100, a/b ±) im inneren Gesichtsoval; Gesicht wird neu erkannt."""
    f = detect.detect_face(rgb, cfg.models_dir / cfg.yunet_model, cfg.face_score_threshold)
    mask = normalize.face_ellipse_mask(rgb.shape[:2], tuple(f.eye_center), f.eye_distance) > 0
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)[mask]
    L, a, b = np.median(lab, axis=0)
    return [round(float(L) * 100 / 255, 1), round(float(a) - 128, 1), round(float(b) - 128, 1)], {
        "eye_center": [round(float(v), 1) for v in f.eye_center], "eye_distance": round(f.eye_distance, 1)}


def retouch_shift(cutout: np.ndarray, cfg: Settings) -> list[float] | None:
    """SP-22: mittlere Änderung L*a*b* im Gesichtsoval durch Retusche 'light' (Hautton-Invariante, kein Golden-Wert)."""
    rgb = np.ascontiguousarray(cutout[..., :3])
    try:
        f = detect.detect_face(rgb, cfg.models_dir / cfg.yunet_model, cfg.face_score_threshold)
    except detect.NoFaceError:
        return None
    out = retouch.apply(rgb, cutout[..., 3], f, "light")
    mask = normalize.face_ellipse_mask(rgb.shape[:2], tuple(f.eye_center), f.eye_distance) > 0
    d = (cv2.cvtColor(out, cv2.COLOR_RGB2LAB).astype(np.float32)[mask].mean(0)
         - cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)[mask].mean(0))
    return [round(float(d[0]) * 100 / 255, 2), round(float(d[1]), 2), round(float(d[2]), 2)]


def measure(path: Path, cfg: Settings) -> tuple[dict, np.ndarray, np.ndarray]:
    data = path.read_bytes()
    res = process(data, cfg, background=BG)
    W, H = res.image.shape[1], res.image.shape[0]
    from portrait_studio.pipeline import io
    src = io.load_image(data, cfg.max_input_side)
    lab_in, _ = face_lab(src, cfg)
    try:
        lab_out, geo = face_lab(res.image, cfg)
    except detect.NoFaceError:  # Befund: Gesicht im fertigen Portrait nicht mehr erkennbar
        lab_out, geo = None, None
    alpha = res.cutout[..., 3]
    bg = compose.render_background(BG, W, H, cfg.backgrounds_dir)
    m = res.meta
    out = {
        "warnings": sorted(w["code"] for w in m["warnings"]),
        "exposure_gain": m["exposure_gain"],
        "wb_gains": m["white_balance_gains"],
        "face_ab_shift": m["white_balance"].get("face_ab_shift"),
        # Ausrichtung im Ergebnis relativ zur Sollposition (Bruchteile der Bildbreite/-höhe)
        "eye_dx": round(geo["eye_center"][0] / W - cfg.eye_center_x, 4) if geo else None,
        "eye_dy": round(geo["eye_center"][1] / H - cfg.eye_center_y, 4) if geo else None,
        "eye_dist_rel": round(geo["eye_distance"] / W / cfg.eye_distance, 3) if geo else None,
        "fg_frac": round(float((alpha > 127).mean()), 3),
        "halo": matting.halo_index(res.image, alpha, bg),
        "face_lab_in": lab_in,
        "face_lab_out": lab_out,
        "seg_s": m["timings_s"]["segment"],
        "retouch_dlab": retouch_shift(res.cutout, cfg),  # nicht in golden.json verglichen (Invariante)
    }
    return out, src, res.image


def sheet(rows: list[tuple[str, np.ndarray, np.ndarray]], out: Path) -> None:
    th = 300
    tiles = []
    for name, src, img in rows:
        a = cv2.resize(src, (int(th * src.shape[1] / src.shape[0]), th))
        b = cv2.resize(img, (int(th * img.shape[1] / img.shape[0]), th))
        t = np.hstack([a, b])
        cv2.putText(t, name, (4, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1, cv2.LINE_AA)
        tiles.append(cv2.copyMakeBorder(t, 0, 0, 0, 700 - t.shape[1], cv2.BORDER_CONSTANT, value=(255, 255, 255))
                     if t.shape[1] < 700 else cv2.resize(t, (700, th)))
    if len(tiles) % 2:
        tiles.append(np.full_like(tiles[0], 255))
    grid = np.vstack([np.hstack(tiles[i:i + 2]) for i in range(0, len(tiles), 2)])
    out.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(out), cv2.cvtColor(grid, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 85])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--only", default="")
    args = ap.parse_args()
    cfg = Settings()
    items = json.loads(MANIFEST.read_text())
    if args.only:
        items = [i for i in items if Path(i["file"]).stem in args.only.split(",")]
    results, rows = {}, []
    for it in items:
        r, src, img = measure(cfg.data_dir / "corpus" / it["file"], cfg)
        results[Path(it["file"]).stem] = r
        rows.append((Path(it["file"]).stem, src, img))
        print(f"{Path(it['file']).stem:24s} {it['skin_tone']:6s} gain {r['exposure_gain']:.3f} "
              f"Lab {r['face_lab_in']}->{r['face_lab_out']} halo {r['halo']:5.1f} "
              f"eye {r['eye_dx']}/{r['eye_dy']} {r['warnings']}", flush=True)
    sheet(rows, cfg.data_dir / "qa" / "corpus_sheet.jpg")
    print("Kontaktbogen:", cfg.data_dir / "qa" / "corpus_sheet.jpg")
    if args.write:
        golden_file(cfg.seg_model).write_text(json.dumps({"seg_model": cfg.seg_model, "background": BG, "images": results},
                                     indent=1, ensure_ascii=False) + "\n")
        print("geschrieben:", golden_file(cfg.seg_model))


if __name__ == "__main__":
    main()
