"""SP-09: Live-Kamera – Bildaufbau-Hinweise (static/livecam.js framingHints) mit node; Einbindung in die Seiten."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / "portrait_studio/static/livecam.js"


def hints(*cases):
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/livecam_check.js"), str(LIB)], input=json.dumps(list(cases)),
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def box(cx, cy, fh, w=320, h=240):
    """Gesicht mit Mittelpunkt (cx, cy) als Bildanteil und Höhe fh (Anteil der Bildhöhe), quadratisch."""
    s = fh * h
    return {"box": {"x": cx * w - s / 2, "y": cy * h - s / 2, "width": s, "height": s}, "w": w, "h": h}


def test_well_framed_no_hints():
    assert hints(box(0.5, 0.38, 0.32)) == [[]]


def test_size_and_position_hints():
    small, big, left, low, none = hints(box(0.5, 0.38, 0.12), box(0.5, 0.4, 0.6), box(0.2, 0.38, 0.32),
                                        box(0.5, 0.7, 0.32), {"box": None, "w": 320, "h": 240})
    assert any("Näher" in t for t in small)
    assert any("weiter weg" in t for t in big)
    assert any("links" in t for t in left)
    assert any("höher" in t for t in low)
    assert any("Kein Gesicht" in t for t in none)


def test_mirrored_selfie_swaps_direction():
    normal, mirrored = hints(box(0.2, 0.38, 0.32), {**box(0.2, 0.38, 0.32), "mirrored": True})
    assert any("links" in t for t in normal) and any("rechts" in t for t in mirrored)


def test_pages_include_livecam():
    src = (ROOT / "portrait_studio/static/invite.html").read_text()
    assert "/livecam.js" in src and "livecam.supported()" in src


# --- Objektivwahl (v1.9.0): Hauptkamera statt Ultraweitwinkel -------------------------------------------------------

def lens(*cases):
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/livecam_lens_check.js"), str(LIB)], input=json.dumps(list(cases)),
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def cams(*labels):
    return [{"kind": "videoinput", "deviceId": f"id{i}", "label": label} for i, label in enumerate(labels)]


def test_lens_android_main_camera():
    """Android: "camera2 0" ist die Hauptkamera, Frontkamera und Ultraweitwinkel scheiden aus."""
    devs = cams("camera2 1, facing front", "camera2 2, facing back", "camera2 0, facing back", "camera2 3, facing front")
    assert lens({"devices": devs}) == ["id2"]


def test_lens_ios_avoids_ultra_wide_and_virtual():
    devs = cams("Front Camera", "Back Triple Camera", "Back Ultra Wide Camera", "Back Camera", "Back Telephoto Camera")
    assert lens({"devices": devs}) == ["id3"]


def test_lens_saved_choice_wins_and_stale_ignored():
    devs = cams("camera2 0, facing back", "camera2 2, facing back")
    assert lens({"devices": devs, "saved": "id1"}, {"devices": devs, "saved": "weg"}) == ["id1", "id0"]


def test_lens_no_cameras():
    assert lens({"devices": [{"kind": "audioinput", "deviceId": "a", "label": "Mikrofon"}]}) == [""]


def test_pages_load_new_livecam():
    for page in ("index.html", "invite.html"):
        assert "/livecam.js?v=5" in (ROOT / "portrait_studio/static" / page).read_text()


# --- SP-72: Screenreader-Ansagen gedrosselt, Statuszeilen auf der Einladungsseite ---------------------------------

def announce(steps):
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/livecam_announce_check.js"), str(LIB)], input=json.dumps(steps),
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def test_announce_only_stable_hints_throttled():
    """Alle 0,5 s ein Hinweis: angesagt wird erst nach ~1 s Gleichstand, keine Wiederholung, höchstens alle 2,5 s."""
    near, ok = "Näher herangehen.", "Gesicht erkannt – passt, jetzt auslösen."
    seq = [(near, 0), (near, 500), (near, 1000), (near, 1500), (near, 2000),   # stabil -> einmal ansagen
           (ok, 2500), (ok, 3000), (ok, 3500), (ok, 4000),                      # neu: 1 s stabil + 2,5 s Abstand
           (near, 4500), (ok, 5000), (near, 5500), (ok, 6000), ("", 6500), ("", 8000)]  # Flackern, leer -> still
    said = announce(seq)
    assert said[:5] == [None, None, near, None, None]
    assert said[5:9] == [None, None, ok, None]
    assert all(s is None for s in said[9:])


def test_capture_status_is_announced():
    js = (ROOT / "portrait_studio/static/livecam.js").read_text()
    assert "aria-live', 'polite'" in js and "'role', 'alert'" in js and "aria-label', tr('lc.video', 'Kamerabild" in js
    page = (ROOT / "portrait_studio/static/invite.html").read_text()
    for el in ('id="pre-hints" role="status"', 'id="busy-text" role="status"', 'id="checks" role="status"',
               'id="rejected" role="alert"', 'id="msg" role="alert"', ".sr-only"):
        assert el in page, el


# --- SP-92: Kamera-Freigabe, SP-94: schräg gehaltenes Handy -------------------------------------------------------

def camera(**case):
    if not shutil.which("node"):
        pytest.skip("node nicht installiert")
    out = subprocess.run(["node", str(ROOT / "tests/js/livecam_camera_check.js"), str(LIB)], input=json.dumps(case),
                         capture_output=True, text=True, timeout=30, check=True).stdout
    return json.loads(out)


def test_camera_problem_kinds():
    assert camera(problems=[["NotAllowedError", "Permission denied"], ["NotAllowedError", "Permission denied by system"],
                            ["NotAllowedError", "Permission dismissed"], ["NotReadableError", ""], ["NotFoundError", ""],
                            ["OverconstrainedError", ""], ["TypeError", "x"], [None, None]])["problems"] == [
        "denied", "system", "dismissed", "busy", "missing", "missing", "other", "other"]


def test_permission_place_by_device():
    iphone = "Mozilla/5.0 (iPhone; CPU iPhone OS 19_0 like Mac OS X) Version/19.0 Mobile/15E148 Safari/604.1"
    mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) Version/19.0 Safari/605.1.15"
    assert camera(places=[[iphone, 5], [iphone.replace("Version/19.0", "CriOS/140.0"), 5], [mac, 5], [mac, 0],
                          ["Mozilla/5.0 (Linux; Android 16; Pixel 9) Chrome/140 Mobile", 5], ["", 0]])["places"] == [
        "ios", "ios_app", "ios", "desktop", "android", "desktop"]


def test_every_problem_has_a_helpful_text():
    texts = camera()["texts"]
    assert len(texts) == 24 and all(len(t) > 25 and "undefined" not in t and "{" not in t for t in texts)
    assert len({*texts[:4]}) == 4                            # abgelehnt: je Gerät ein eigener Weg
    assert all("TestError" in t for t in texts[-4:])         # unbekannter Fehler nennt den Namen


def test_tilt_only_on_quick_alternation():
    # zweimal gewechselt in 2 s -> schräg, hält 3 s, danach wieder normal
    assert camera(tilt=[["near", 0], ["far", 1000], ["near", 2000], ["", 4500], ["near", 5100]])["tilt"] == [
        False, False, True, True, False]
    # „passt“ zwischendurch zählt nicht als Unterbrechung; langsames Wechseln und ein einzelner Wechsel zählen nicht
    assert camera(tilt=[["near", 0], ["", 500], ["far", 1000], ["", 1500], ["near", 2000]])["tilt"][-1] is True
    assert not any(camera(tilt=[["near", 0], ["far", 5000], ["near", 12000], ["far", 20000]])["tilt"])
    assert not any(camera(tilt=[["near", t * 500] for t in range(20)] + [["far", 10000]])["tilt"])


def test_size_matches_framing_hints():
    cases = [box(0.5, 0.38, 0.12), box(0.5, 0.4, 0.6), box(0.5, 0.38, 0.32)]
    assert camera(sizes=[[c["box"], c["h"]] for c in cases] + [[None, 240]])["sizes"] == ["near", "far", "", ""]
    first = [h[0] if h else "" for h in hints(*cases)]
    assert "Näher" in first[0] and "weiter weg" in first[1]  # Größenhinweis steht vorn (wird bei „schräg“ ersetzt)


def test_hidden_attribute_wins_over_button_css():
    """button{display:block} überstimmte [hidden]: ausgeblendete Knöpfe (Live-Kamera, Admin-Aktionen) blieben sichtbar."""
    static = ROOT / "portrait_studio/static"
    rule = "[hidden] { display:none !important; }"
    assert rule in (static / "app.css").read_text()
    for page in static.glob("*.html"):
        html = page.read_text()
        assert "/app.css" in html or rule in html, page.name
