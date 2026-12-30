"""SP-101 Branding: jede Seite hat Favicon/Touch-Icon/Themenfarbe, angemeldete Seiten das Manifest; alle
referenzierten Markendateien existieren und werden ausgeliefert; Markenfarben erfüllen WCAG-AA-Kontrast."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .test_api import anon  # noqa: F401 – Fixture (Client ohne Anmeldung)

STATIC = Path(__file__).resolve().parents[1] / "portrait_studio/static"
PUBLIC_ONLY = {"invite.html", "request.html", "kiosk.html"}   # Eingeladene: kein „App installieren“


def _pages():
    return sorted(STATIC.glob("*.html"))


def test_every_page_has_icons_and_manifest_where_appropriate():
    for f in _pages():
        s = f.read_text()
        assert '/brand/favicon.svg' in s and '/favicon.ico' in s and 'apple-touch-icon' in s, f.name
        assert 'name="theme-color"' in s, f.name
        assert ('rel="manifest"' in s) == (f.name not in PUBLIC_ONLY), f.name


def test_referenced_brand_files_exist():
    refs = set()
    for f in [*_pages(), STATIC / "app.js", STATIC / "manifest.webmanifest"]:
        refs |= set(re.findall(r"/brand/[\w.-]+", f.read_text()))
    assert refs, "keine Markendateien referenziert"
    for r in refs:
        assert (STATIC / r.lstrip("/")).is_file(), r
    assert (STATIC / "favicon.ico").is_file()


def test_manifest_valid_and_icons_sized():
    from PIL import Image
    m = json.loads((STATIC / "manifest.webmanifest").read_text())
    assert m["start_url"] and m["display"] == "standalone"
    for ic in m["icons"]:
        p = STATIC / ic["src"].lstrip("/")
        assert p.is_file(), ic["src"]
        if ic["type"] == "image/png":
            w, h = Image.open(p).size
            assert f"{w}x{h}" == ic["sizes"], ic["src"]


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def _ratio(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_brand_colors_meet_wcag_aa():
    css = (STATIC / "app.css").read_text()
    accent = re.search(r"--accent:(#[0-9A-Fa-f]{6})", css).group(1)
    side, side_on = (re.search(rf"--{k}:(#[0-9A-Fa-f]{{6}})", css).group(1) for k in ("side", "side-on"))
    assert _ratio("#ffffff", accent) >= 4.5            # Schaltflächen: weiße Schrift auf Akzent
    assert _ratio("#ffffff", side_on) >= 4.5           # aktiver Menüpunkt
    assert _ratio("#FF5A36", side) >= 3.0              # Logo (Grafik) auf der Seitenleiste
    for page in ("login.html", "invite.html", "request.html"):   # dunkle Seiten: Tinte auf Koralle
        s = (STATIC / page).read_text()
        bg, acc = re.search(r"--bg:(#[0-9A-Fa-f]{6})", s).group(1), re.search(r"--accent:(#[0-9A-Fa-f]{6})", s).group(1)
        assert _ratio("#181425", acc) >= 4.5 and _ratio(acc, bg) >= 4.5, page


def test_brand_assets_served_without_login(anon):  # noqa: F811
    for u, ctype in (("/brand/favicon.svg", "image/svg+xml"), ("/favicon.ico", "image/"),
                     ("/manifest.webmanifest", "application/manifest+json")):
        r = anon.get(u)
        assert r.status_code == 200 and r.headers["content-type"].startswith(ctype), u
