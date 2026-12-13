#!/usr/bin/env bash
# Lädt lokale Modelle und frei lizenzierte Testbilder (idempotent).
# - YuNet Gesichtsdetektor (OpenCV Zoo, MIT-Lizenz)
# - rembg-Modell (wird beim ersten Aufruf von rembg nach ~/.u2net geladen; hier vorab)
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

# rembg-Modell vorab laden (verhindert lange erste Anfrage)
. .venv/bin/activate
python - <<'EOF'
from portrait_studio.config import settings
from portrait_studio.pipeline.segment import _session
_session(settings.seg_model)
print("rembg-Modell bereit:", settings.seg_model)
EOF
