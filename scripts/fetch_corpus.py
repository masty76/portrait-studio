"""SP-08: Testkorpus laden (frei lizenzierte Portraits von Wikimedia Commons).

Hauptkorpus (manifest.json): nur CC0/Public Domain. Satz „Augen geschlossen“ (eyes_manifest.json, SP-53): CC BY /
CC BY-SA – Autor und Lizenz je Bild im Manifest (Namensnennung, siehe THIRD_PARTY.md).

Eingabe:  tests/corpus/manifest.json  (Datei, Quelle, Lizenz, Autor, URL, sha256, Hautton-Gruppe, Tags)
Ausgabe:  data/corpus/<datei>         (nicht im Git: hochauflösend, zusammen ~60 MB)
Grenzen:  Lädt nur, was fehlt oder dessen Prüfsumme nicht stimmt; bricht bei falscher Prüfsumme ab
          (Commons kann Dateien überschreiben – dann Manifest bewusst neu bestätigen mit --update-hashes).
Aufruf:   .venv/bin/python -m scripts.fetch_corpus [--update-hashes]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from portrait_studio.config import settings

MANIFEST = Path(__file__).resolve().parent.parent / "tests" / "corpus" / "manifest.json"
# SP-53: Zusatzsatz „Augen geschlossen“ (Dateien unter data/corpus/eyes/; Lizenzen auch CC BY/CC BY-SA mit Autor)
EYES_MANIFEST = MANIFEST.with_name("eyes_manifest.json")
CORPUS_DIR = settings.data_dir / "corpus"
# Neutraler Client-Name (Wikimedia verlangt einen aussagekräftigen User-Agent, keine Kontaktdaten nötig)
UA = {"User-Agent": "portrait-studio-testcorpus/1.0 (test fixture download)"}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def download(url: str, dest: Path) -> None:
    # Commons drosselt schnelle Folgeanfragen (HTTP 429) -> wachsende Wartezeit
    for wait in (0, 10, 30, 90):
        time.sleep(wait)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                dest.write_bytes(r.read())
            return
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise RuntimeError(f"Download gedrosselt: {url}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--update-hashes", action="store_true", help="Prüfsummen im Manifest neu setzen")
    args = ap.parse_args()
    bad = total = 0
    for manifest in (MANIFEST, EYES_MANIFEST):
        if manifest.exists():
            n, b = fetch(manifest, args.update_hashes)
            total, bad = total + n, bad + b
    print(f"{total - bad}/{total} Bilder ok in {CORPUS_DIR}")
    return 1 if bad else 0


def fetch(manifest: Path, update_hashes: bool) -> tuple[int, int]:
    """Lädt fehlende Bilder eines Manifests und prüft die Prüfsummen. Gibt (Anzahl, Fehler) zurück."""
    items = json.loads(manifest.read_text())
    bad = 0
    for it in items:
        dest = CORPUS_DIR / it["file"]
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not (dest.exists() and (update_hashes or sha256(dest) == it.get("sha256"))):
            print("lade", it["file"], flush=True)
            download(it["url"], dest)
            time.sleep(2)
        digest = sha256(dest)
        if update_hashes:
            it["sha256"] = digest
        elif digest != it.get("sha256"):
            print(f"FEHLER Prüfsumme {it['file']}: {digest}", file=sys.stderr)
            bad += 1
    if update_hashes:
        manifest.write_text(json.dumps(items, indent=1, ensure_ascii=False) + "\n")
    return len(items), bad


if __name__ == "__main__":
    sys.exit(main())
