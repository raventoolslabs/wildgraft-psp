#!/usr/bin/env bash
# build_images.sh — Genera imágenes derivadas desde data/logo.png con ffmpeg:
#   assets/ICON0.PNG   icono del EBOOT (144x82)
#   assets/title.raw   logo del título (256x256 RGBA8888 crudo, para GU_PSM_8888)
# La fuente del overlay (assets/font.raw) viene del PSPSDK (sample gu/text).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if ! command -v ffmpeg >/dev/null 2>&1; then
    echo "ERROR: ffmpeg no está instalado (sudo apt install -y ffmpeg)"; exit 1
fi
[ -f data/logo.png ] || { echo "ERROR: falta data/logo.png"; exit 1; }

echo ">> ICON0.PNG (144x82)"
# Fondo blanco opaco: con alfa, el XMB deja ver su fondo y lo atenúa en gris al seleccionar.
ffmpeg -y -loglevel error -f lavfi -i "color=white:s=144x82" -i data/logo.png \
  -filter_complex "[1:v]scale=144:82:force_original_aspect_ratio=decrease[l];[0:v][l]overlay=(W-w)/2:(H-h)/2:shortest=1,format=rgb24" \
  -frames:v 1 assets/ICON0.PNG

echo ">> title.raw (256x256 RGBA8888)"
ffmpeg -y -loglevel error -i data/logo.png \
  -vf "scale=256:256:force_original_aspect_ratio=decrease,pad=256:256:(ow-iw)/2:(oh-ih)/2:color=black@0.0,format=rgba" \
  -f rawvideo -pix_fmt rgba assets/title.raw

# logo.raw: logo de marca (quimera) para la pantalla de título, 512x256 RGBA8888.
if [ -f data/logo_wildgraft.png ]; then
    echo ">> logo.raw (512x256 RGBA8888)"
    ffmpeg -y -loglevel error -i data/logo_wildgraft.png \
      -vf "scale=512:256:force_original_aspect_ratio=decrease,pad=512:256:(ow-iw)/2:(oh-ih)/2:color=black@0.0,format=rgba" \
      -f rawvideo -pix_fmt rgba assets/logo.raw
fi

# font.raw: copiar del PSPSDK si falta (byte-order RGBA = GU_PSM_8888)
if [ ! -f assets/font.raw ] && [ -n "${PSPDEV:-}" ] && [ -f "$PSPDEV/psp/sdk/samples/gu/text/font.raw" ]; then
    echo ">> font.raw (desde PSPSDK)"
    cp "$PSPDEV/psp/sdk/samples/gu/text/font.raw" assets/font.raw
fi

echo "OK"
