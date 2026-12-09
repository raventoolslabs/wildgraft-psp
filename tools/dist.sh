#!/usr/bin/env bash
# dist.sh — Compila WildGraft, regenera los assets y monta la carpeta del juego
# en dist/wildgraft/ (lista para copiar a ms0:/PSP/GAME/ de la memory stick).
#
# Flags:
#   --sin-compilar   No recompila ni regenera assets; solo vuelve a montar dist/.
set -euo pipefail

GAME="wildgraft"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BUILD_DIR="build"
EBOOT="$BUILD_DIR/EBOOT.PBP"
DEST="dist/$GAME"

COMPILAR=1
for a in "$@"; do
    case "$a" in
        --sin-compilar) COMPILAR=0 ;;
        *) echo "Argumento desconocido: $a"; exit 2 ;;
    esac
done

# --- 1. Compilar y regenerar assets ---
if [ "$COMPILAR" -eq 1 ]; then
    if [ ! -f "$BUILD_DIR/CMakeCache.txt" ]; then
        echo ">> Configurando (psp-cmake)"
        psp-cmake -S . -B "$BUILD_DIR"
    fi
    echo ">> Compilando EBOOT"
    cmake --build "$BUILD_DIR" -j
    echo ">> Generando assets"
    python3 tools/convert_data.py
    python3 tools/build_model.py
    python3 tools/build_font.py
fi

if [ ! -f "$EBOOT" ]; then
    echo "ERROR: no existe $EBOOT (¿compilación fallida?)"
    exit 1
fi

# --- 2. Montar la carpeta del juego ---
echo ">> Montando $DEST"
rm -rf "$DEST"
mkdir -p "$DEST/assets"
cp -f "$EBOOT" "$DEST/EBOOT.PBP"
cp -rf assets/. "$DEST/assets/"

echo ">> Listo: $DEST ($(du -sh "$DEST" | cut -f1))"
echo "   Cópiala a PSP/GAME/ de la memory stick."
