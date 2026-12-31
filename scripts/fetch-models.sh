#!/usr/bin/env bash
# Lädt lokale Modelle und frei lizenzierte Testbilder (idempotent).
# - YuNet Gesichtsdetektor (OpenCV Zoo, MIT-Lizenz)
# - rembg-Modell (wird beim ersten Aufruf von rembg nach ~/.u2net geladen; hier vorab)
# - MODNet (SP-113, Apache-2.0) nur wenn als Freistellungsmodell eingestellt; sonst beim ersten Gebrauch
# - ADNet 98 Landmarken (SP-53, aus dem OFIQ-Modellpaket von eu-LISA, MIT) – nur diese Datei wird behalten
# - Testbild "astronaut" (NASA, Public Domain; via scikit-image-Repo)
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p models tests/fixtures

fetch() {  # fetch <url> <ziel> <sha256|->
    [ -s "$2" ] && return 0
    echo "Lade $2 ..."
    curl -fsSL "$1" -o "$2.tmp" && mv "$2.tmp" "$2"
}

fetch https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx \
      models/face_detection_yunet_2023mar.onnx
fetch https://raw.githubusercontent.com/scikit-image/scikit-image/v0.24.0/skimage/data/astronaut.png \
      tests/fixtures/astronaut.png

# SP-53: ADNet liegt nur im OFIQ-Gesamtpaket (~420 MB). Auf die Platte laden (nicht /tmp: RAM-Laufwerk),
# nur ADNet.onnx + Lizenz entnehmen, Paket löschen. Prüfsumme der Datei vom 2026-12-22.
if [ ! -s models/ADNet.onnx ]; then
    echo "Lade OFIQ-Modellpaket für ADNet ..."
    mkdir -p data/cache
    curl -fsSL https://resources.eulisa.europa.eu/research/OFIQ-Models.zip -o data/cache/OFIQ-Models.zip
    .venv/bin/python -I - <<'PY'
import zipfile
z = zipfile.ZipFile("data/cache/OFIQ-Models.zip")
open("models/ADNet.onnx", "wb").write(z.read("models/face_landmark_estimation/ADNet.onnx"))
open("models/ADNet.LICENSE.md", "wb").write(z.read("models/face_landmark_estimation/LICENSE.md"))
PY
    rm -f data/cache/OFIQ-Models.zip
    echo "5aed3eb5b6ecd3504e5216078a3db064f6c93f2a420f12d0e82f2184c64c9654  models/ADNet.onnx" | sha256sum -c -
fi

# rembg-Modelle vorab laden (verhindert lange erste Anfrage). Nur herunterladen, NICHT in den Speicher laden:
# BiRefNet bräuchte dafür ~6.7 GB RAM (SP-96: Installation auch auf kleinen Maschinen). Ablageort: $REMBG_HOME
# (Installer: models/rembg), sonst ~/.rembg. Geladen werden Standardmodell + Modell für die KI-Freistellung.
. .venv/bin/activate
python - <<'EOF'
from rembg.sessions import sessions_class

from portrait_studio.config import settings
from portrait_studio.pipeline import segment

want = {settings.seg_model, settings.cutout_seg_model}
for name in want & set(segment.LOCAL_MODELS):  # SP-113: eigene Modelle (MODNet) mit SHA-256-Prüfung
    print("Modell bereit:", segment.local_model_path(name))
for cls in sessions_class:
    if cls.name() in want:
        cls.download_models()
        print("rembg-Modell bereit:", cls.name())
EOF
