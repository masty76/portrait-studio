"""Gemeinsame Test-Hilfen.

- ``slow``-Marker: Tests mit echtem rembg-Modell (Sekunden statt Millisekunden).
- ``fake_seg``: Attrappe für die Freistellung (Ellipse im unteren Bildteil, berührt oben nicht den Rand),
  damit Unit-Tests ohne 170-MB-Modell laufen.
- Testbild ``astronaut.png`` (NASA, Public Domain) via scripts/fetch-models.sh.

Speichergrenze (LXC hat seit 2026-12-10 nur **8 GB RAM**, ein pytest mit ~7 GB wurde am 2026-12-13
vom OOM-Killer beendet):
- Standard: Freistellung in Tests mit ``isnet-general-use`` (~1 GB Spitze) statt BiRefNet-lite (~6.7 GB).
  BiRefNet nur mit ``PS_TEST_HEAVY=1`` (``scripts/run-tests.sh --heavy``), allein und nicht parallel.
- Speicherwächter: überschreitet der pytest-Prozess ``PS_TEST_MEM_LIMIT_MB`` (Standard 5500, mit HEAVY 7300),
  bricht er mit klarer Meldung ab (Exit 3) – lieber ein roter Testlauf als der OOM-Killer.
  Am Ende steht die gemessene Spitze (VmHWM) in der Zusammenfassung.
"""
from __future__ import annotations

import os

# VOR allen portrait_studio-Importen: Settings() liest PS_SEG_MODEL beim Import (Umgebung schlägt .env)
HEAVY = os.environ.get("PS_TEST_HEAVY") == "1"
if not HEAVY:
    # PS_TEST_SEG_MODEL=modnet: Korpus-/Fairness-Tests mit einem anderen leichten Modell (SP-113, run-tests.sh --all)
    os.environ["PS_SEG_MODEL"] = os.environ.get("PS_TEST_SEG_MODEL") or "isnet-general-use"
MEM_LIMIT_MB = int(os.environ.get("PS_TEST_MEM_LIMIT_MB") or (7300 if HEAVY else 5500))

import threading  # noqa: E402
import time  # noqa: E402
from pathlib import Path  # noqa: E402

import cv2  # noqa: E402
import numpy as np  # noqa: E402
import pytest  # noqa: E402


def _mem_mb() -> dict[str, int]:
    """Aktueller (VmRSS) und höchster (VmHWM) Speicher dieses Prozesses in MB (Linux /proc, ohne psutil)."""
    out = {}
    with open("/proc/self/status") as f:
        for ln in f:
            if ln.startswith(("VmRSS:", "VmHWM:")):
                k, v = ln.split(":", 1)
                out[k] = int(v.split()[0]) // 1024
    return out


def _mem_guard() -> None:
    while True:
        rss = _mem_mb().get("VmRSS", 0)
        if rss > MEM_LIMIT_MB:
            os.write(2, f"\n\n*** Speicherwächter: pytest belegt {rss} MB > {MEM_LIMIT_MB} MB – Abbruch "
                        "(Testlauf-Speichergrenze, siehe docs/TESTS.md) ***\n".encode())
            os._exit(3)
        time.sleep(0.05)


if os.path.exists("/proc/self/status"):
    threading.Thread(target=_mem_guard, name="mem-guard", daemon=True).start()


def pytest_terminal_summary(terminalreporter):
    m = _mem_mb()
    if m:
        terminalreporter.write_line(f"Speicher pytest: Spitze {m.get('VmHWM')} MB (Grenze {MEM_LIMIT_MB} MB, "
                                    f"Freistellung {os.environ.get('PS_SEG_MODEL', 'Standard')})")


FIX = Path(__file__).parent / "fixtures"


def pytest_configure(config):
    config.addinivalue_line("markers", "slow: echte Modelle, langsam")


@pytest.fixture
def astronaut_bytes() -> bytes:
    p = FIX / "astronaut.png"
    if not p.exists():
        pytest.skip("Testbild fehlt – scripts/fetch-models.sh ausführen")
    return p.read_bytes()


@pytest.fixture
def fake_seg():
    def seg(rgb: np.ndarray, _model: str) -> np.ndarray:
        h, w = rgb.shape[:2]
        m = np.zeros((h, w), np.uint8)
        cv2.ellipse(m, (w // 2, int(h * 0.6)), (w // 3, int(h * 0.4)), 0, 0, 360, 255, -1)  # oben frei
        return m
    return seg


def encode(rgb: np.ndarray, ext: str = ".jpg") -> bytes:
    ok, buf = cv2.imencode(ext, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
    assert ok
    return buf.tobytes()


@pytest.fixture(autouse=True)
def _no_real_openai(monkeypatch):
    """Tests dürfen NIE echte OpenAI-Aufrufe machen (Kosten, Daten nach USA): KI standardmäßig aus (unabhängig
    von .env) und der Client wirft. Tests, die KI brauchen, schalten sie ein und ersetzen enhance_openai.enhance."""
    from portrait_studio.config import settings
    monkeypatch.setattr(settings, "openai_enabled", False)
    monkeypatch.setattr(settings, "openai_api_key", None)
    try:
        import openai
    except ImportError:
        return

    class _Blocked:
        def __init__(self, *a, **k):
            raise RuntimeError("Echter OpenAI-Aufruf in Tests verboten – bitte mocken")
    monkeypatch.setattr(openai, "OpenAI", _Blocked)


# SP-62: Nummer ist Pflicht bei der Erfassung im Verzeichnis -> eindeutige Testnummern
_NR = iter(range(100000, 10**9))


def nr() -> str:
    return f"T{next(_NR)}"


def dir_person(name: str, group: str = "mitarbeitende", **extra) -> int:
    """SP-62: Einladungen brauchen eine Person im Verzeichnis – direkt in der Test-DB anlegen (falls nicht da)."""
    import portrait_studio.api as api
    from portrait_studio import auth, persons
    con = auth.connect(api.AUTH_DB)
    hits = persons.find_by_name(con, name, group)
    return hits[0]["id"] if hits else persons.create(con, name, group, **extra)
