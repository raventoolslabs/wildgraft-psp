#!/usr/bin/env bash
# captura_ppsspp.sh — Captura un frame de WildGraft en PPSSPP (Flatpak, Linux/WSLg)
# arrancando en la escena que se quiera con entrada simulada, sin interacción.
#
#   captura_ppsspp.sh <salida.png> '<bloque C>' [segundo_del_video=6]
#
# El bloque C sustituye TEMPORALMENTE a `scene_enter(SCENE_TITLE);` en src/main.c,
# con una variable `WgInput f` ya declarada (a cero). Ejemplos:
#   bestiario en el id N:
#     'scene_enter(SCENE_BESTIARIO); f.pressed = PSP_CTRL_RIGHT; for (int i = 0; i < N-1; i++) scene_update(&f, 0);'
#   fusión (A = índice a, B = índice b, reparto por defecto) y resultado:
#     'scene_enter(SCENE_LAB); f.pressed = PSP_CTRL_RIGHT; for (int i = 0; i < a; i++) scene_update(&f, 0);
#      f.pressed = PSP_CTRL_DOWN; scene_update(&f, 0);
#      f.pressed = PSP_CTRL_RIGHT; for (int i = 0; i < b-1; i++) scene_update(&f, 0);
#      f.pressed = PSP_CTRL_START; scene_enter(scene_update(&f, 0));'
#   (en el lab: filas Donante A, Donante B, Cabeza, Torso, Patas, Cola, Extra,
#    FUSIONAR; DERECHA en una fila de parte alterna A/B; el lab empieza con
#    A = Delfín (índice 0) y B = Orca (índice 1)).
#
# Pase lo que pase, al salir restaura src/main.c, vuelve a compilar y despliega
# el EBOOT normal, y deja DumpFrames desactivado.
# Requiere: build/ configurado (psp-cmake), flatpak org.ppsspp.PPSSPP, ffmpeg.
set -uo pipefail

SALIDA="${1:?uso: $0 salida.png 'bloque C' [segundo]}"
BLOQUE="${2:?falta el bloque C}"
SEG="${3:-6}"

ROOT="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
cd "$ROOT"
INI="$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
MEM="$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP"
DEST="$MEM/GAME/wildgraft"
TMP="$(mktemp -d)"
export DISPLAY="${DISPLAY:-:0}"

cp src/main.c "$TMP/main.c.orig"
restaurar() {
    cp "$TMP/main.c.orig" src/main.c
    sed -i 's/^DumpFrames = .*/DumpFrames = False/; s/^DumpVideoOutput = .*/DumpVideoOutput = False/' "$INI"
    cmake --build build >/dev/null 2>&1 && bash tools/run.sh --linux --no-launch >/dev/null 2>&1
    rm -rf "$TMP"
}
trap restaurar EXIT

grep -q '    scene_enter(SCENE_TITLE);' src/main.c || { echo "ERROR: no encuentro scene_enter(SCENE_TITLE) en src/main.c"; exit 1; }
BLOQUE="$BLOQUE" python3 - <<'PY'
import os
p = 'src/main.c'
s = open(p, encoding='utf-8').read()
s = s.replace('    scene_enter(SCENE_TITLE);',
              '    /* TEMP captura */ { WgInput f = {0}; (void)f; ' + os.environ['BLOQUE'] + ' }', 1)
open(p, 'w', encoding='utf-8').write(s)
PY

if ! cmake --build build 2>&1 | tee "$TMP/build.txt" | grep -q "Built target WildGraft"; then
    grep -E "error" "$TMP/build.txt"; echo "ERROR: no compila con el bloque C"; exit 1
fi
bash tools/run.sh --linux --no-launch >/dev/null 2>&1

sed -i 's/^DumpFrames = .*/DumpFrames = True/; s/^DumpVideoOutput = .*/DumpVideoOutput = True/' "$INI"
touch "$TMP/t0"
flatpak run --command=PPSSPPSDL org.ppsspp.PPSSPP --escape-exit "$DEST/EBOOT.PBP" >"$TMP/ppsspp.txt" 2>&1 &
PID=$!
sleep $(( SEG + 6 ))
kill "$PID" 2>/dev/null; flatpak kill org.ppsspp.PPSSPP 2>/dev/null; pkill -f PPSSPPSDL 2>/dev/null
sleep 2

VID="$(find "$MEM" -newer "$TMP/t0" -type f -iname '*.avi' 2>/dev/null | head -1)"
[ -n "$VID" ] || { echo "ERROR: PPSSPP no volcó vídeo (¿WSLg/DISPLAY?)"; exit 1; }
ffmpeg -y -loglevel error -ss "$SEG" -i "$VID" -frames:v 1 "$SALIDA"
rm -f "$VID"
[ -f "$SALIDA" ] && echo "-> $SALIDA" || { echo "ERROR: sin frame en el segundo $SEG"; exit 1; }
