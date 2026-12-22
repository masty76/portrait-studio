"""SP-61: Qualitätsprüflauf über echte Portraits (portrait_studio/qacheck.py) – Kennzahlen, Befunde, nur lesend."""
from __future__ import annotations

import hashlib
import json
import sqlite3

import cv2
import numpy as np
from PIL import Image

from portrait_studio import qacheck
from portrait_studio.config import settings
from portrait_studio.pipeline import process


def _person_mask(h=400, w=320) -> np.ndarray:
    """Kopf (Ellipse) + Schultern bis zum unteren Rand – wie eine Kopf-Schulter-Vorlage."""
    a = np.zeros((h, w), np.uint8)
    cv2.ellipse(a, (w // 2, 140), (60, 80), 0, 0, 360, 255, -1)
    cv2.rectangle(a, (40, 260), (w - 40, h - 1), 255, -1)
    cv2.rectangle(a, (w // 2 - 30, 200), (w // 2 + 30, 270), 255, -1)
    return a


def test_mask_metrics_find_holes_islands_soft_edges_and_crop():
    a = _person_mask()
    clean = qacheck.mask_metrics(a)
    assert clean["hole_frac"] == 0 and clean["island_frac"] == 0 and clean["soft_frac"] < 0.01
    assert 0.1 < clean["top_margin"] < 0.2
    assert qacheck.findings({"face": None, "mask": clean}) == ["no_face"]

    bad = a.copy()
    bad[300:330, 140:180] = 0                      # Loch im Oberkörper
    bad[10:30, 5:25] = 255                         # Fleck im Hintergrund
    m = qacheck.mask_metrics(bad)
    assert m["hole_frac"] > qacheck.LIMITS["hole_frac"] and m["island_frac"] > qacheck.LIMITS["island_frac"]
    # Lücke zwischen Arm und Bildrand unten ist KEIN Loch (vom Rand aus erreichbar)
    open_bottom = a.copy(); open_bottom[340:, 150:170] = 0
    assert qacheck.mask_metrics(open_bottom)["hole_frac"] == 0

    soft = cv2.GaussianBlur(a, (0, 0), 12)        # verwaschene Kante
    assert qacheck.mask_metrics(soft)["soft_frac"] > qacheck.LIMITS["soft_frac"]
    cropped = np.roll(a, -70, axis=0); cropped[-70:] = 255
    assert qacheck.mask_metrics(cropped)["top_margin"] < qacheck.LIMITS["top_margin"]
    f = qacheck.findings({"face": {"eye_dx": 0.05, "eye_dy": 0, "eye_dist_rel": 0.2, "roll_deg": 6, "eyes_open": 90},
                          "mask": qacheck.mask_metrics(cropped)})
    assert f == ["misaligned", "scale", "tilted", "head_cropped"]
    assert "eyes_closed" in qacheck.findings({"face": {"eye_dx": 0, "eye_dy": 0, "eye_dist_rel": 0, "roll_deg": 0,
                                                       "eyes_open": 20.0}, "mask": qacheck.mask_metrics(a)})


def test_run_is_read_only_without_names_and_reports_per_model(tmp_path, astronaut_bytes):
    """Ende-zu-Ende: echte Vorlage aus der Pipeline, DB bleibt unverändert, Bericht ohne Namen."""
    jobs, out = tmp_path / "jobs", tmp_path / "qa"
    res = process(astronaut_bytes, settings, background="studio-grey")
    (jobs / "p1").mkdir(parents=True)
    Image.fromarray(res.cutout).save(jobs / "p1" / "cutout.png")
    (jobs / "p1" / "meta.json").write_text(json.dumps({"seg_model": res.meta["seg_model"], "warnings": []}))
    db = tmp_path / "portrait.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE portraits (id TEXT PRIMARY KEY, person TEXT, grp TEXT, status TEXT, created REAL)")
    con.execute("INSERT INTO portraits VALUES ('p1', 'Erika Muster', 'mitarbeitende', 'approved', 1)")
    con.execute("INSERT INTO portraits VALUES ('p2', 'Max Beispiel', '', 'approved', 2)")  # Vorlage fehlt
    con.commit(); con.close()
    before = hashlib.sha256(db.read_bytes()).hexdigest()

    r = qacheck.run(db, jobs, out, settings)

    assert hashlib.sha256(db.read_bytes()).hexdigest() == before  # nur lesend
    assert r["n"] == 2
    p1, p2 = r["items"]
    assert p2["findings"] == ["missing"]
    # Pipeline-Ergebnis sitzt im Zielrahmen: Augen an der Sollposition, keine Lage-Befunde
    assert p1["face"] is not None and abs(p1["face"]["eye_dx"]) < 0.02 and abs(p1["face"]["eye_dy"]) < 0.02
    assert not {"no_face", "misaligned", "head_cropped"} & set(p1["findings"])
    assert r["by_model"][res.meta["seg_model"]]["n"] == 1
    for name in ("report.md", "report.json", "sheet.jpg"):
        assert (out / name).is_file()
    text = (out / "report.md").read_text() + (out / "report.json").read_text()
    assert "Erika" not in text and "Max Beispiel" not in text  # keine Namen im Bericht
    # Ethik: keine Hautfarb-/Helligkeitskennzahl im Bericht
    assert "luma" not in text and "skin" not in text.lower()
