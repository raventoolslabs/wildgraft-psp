#!/usr/bin/env bash
# visor.sh — Hoja de contactos de modelos en PC (sin PSP), con el mismo montaje
# y una imitación del render de la PSP (luz, textura T8, culling, contorno).
#
#   tools/visor.sh [-o salida.png] [-c columnas] [-r giro_rad] [-t pose_s] [-g celda_px] [-z zoom] [-p] criatura...
#   criatura = id (animal completo) o "cab,tor,pat,col,ext" (ids por ranura, 0 = vacía)
#
# Ejemplos:
#   tools/visor.sh 1 2 7 8 13 14 20 21 26 27          # las 10 bestias modeladas
#   tools/visor.sh -r -0.9 27,1,26,1,1 2,20,7,26,27     # fusiones
#   tools/visor.sh -g 480 -c 2 45@0 45@-0.7              # perfil + 3/4 en una hoja
# Giros: 0 = perfil, -0.7 = 3/4 delantero, -1.57 = de frente, 1.57 = por detrás.
# -p = primer plano de la cabeza (para revisar caras; el león, p. ej., -p 1@0 1@-0.75 1@-1.57).
# Requiere: cc (gcc del host) y ffmpeg.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

OUT="build/visor.png"
COLS=5
ROT=0.75
TPOSE=0
while getopts "o:c:r:t:g:z:p" opt; do
    case "$opt" in
        o) OUT="$OPTARG" ;;
        c) COLS="$OPTARG" ;;
        r) ROT="$OPTARG" ;;
        t) TPOSE="$OPTARG" ;;
        g) export VISOR_CELDA="$OPTARG" ;;
        z) export VISOR_ZOOM="$OPTARG" ;;
        p) export VISOR_CABEZA=1 ;;
        *) exit 1 ;;
    esac
done
shift $((OPTIND - 1))
[ $# -gt 0 ] || { echo "uso: $0 [-o salida.png] [-c cols] [-r giro] criatura..."; exit 1; }

mkdir -p build
cc -std=c99 -O2 -Wall -Wextra -Isrc/core tools/visor.c src/core/mesh.c src/core/montaje.c \
   -lm -o build/visor
[ -f assets/models/1.bin ] || python3 tools/build_model.py
./build/visor build/visor.ppm "$COLS" "$ROT" "$TPOSE" "$@"
ffmpeg -y -loglevel error -i build/visor.ppm "$OUT"
echo "-> $OUT"
