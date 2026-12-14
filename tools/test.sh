#!/usr/bin/env bash
# test.sh — Compila y ejecuta los tests de lógica con el gcc NATIVO del PC.
# No usa el PSPSDK: la lógica de src/core/ es C99 puro y portable.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CC="${CC:-cc}"
OUT="build/tests"
CORE="src/core/dataset.c src/core/typechart.c src/core/combat.c src/core/mesh.c src/core/creature.c src/core/montaje.c src/core/saves.c src/core/rng.c src/core/battle.c src/core/level_map.c src/core/progress.c src/core/town.c src/core/adpcm.c src/core/sfx.c"
FLAGS="-std=c99 -Wall -Wextra -Isrc/core -g -O1"
LIBS="-lm"

mkdir -p "$OUT"

# Los tests leen los .bin: generarlos si faltan.
if [ ! -f assets/data/bestiario.bin ] || [ ! -f assets/data/town.bin ]; then
    echo ">> Generando assets (faltaban)"
    python3 tools/convert_data.py
fi
if [ ! -f assets/models/1.bin ]; then
    echo ">> Generando modelos (faltaban)"
    python3 tools/build_model.py
fi

fail=0
for t in typechart dataset combat fusion montaje saves battle level progress town reserve adpcm sfx; do
    echo ">> test_$t"
    # shellcheck disable=SC2086
    "$CC" $FLAGS "tests/test_$t.c" $CORE -o "$OUT/test_$t" $LIBS
    if ! "./$OUT/test_$t"; then
        fail=1
    fi
done

if [ "$fail" -ne 0 ]; then
    echo "TESTS: FALLOS"
    exit 1
fi
echo "TESTS: OK"
