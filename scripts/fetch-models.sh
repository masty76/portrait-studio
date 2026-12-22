#!/usr/bin/env bash
# Lädt lokale Modelle und frei lizenzierte Testbilder (idempotent).
# - YuNet Gesichtsdetektor (OpenCV Zoo, MIT-Lizenz)
# - rembg-Modell (wird beim ersten Aufruf von rembg nach ~/.u2net geladen; hier vorab)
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

# rembg-Modell vorab laden (verhindert lange erste Anfrage)
. .venv/bin/activate
python - <<'EOF'
from portrait_studio.config import settings
from portrait_studio.pipeline.segment import _session
_session(settings.seg_model)
print("rembg-Modell bereit:", settings.seg_model)
EOF
