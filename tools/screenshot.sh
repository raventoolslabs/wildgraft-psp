#!/usr/bin/env bash
# screenshot.sh — Lanza WildGraft en PPSSPP (Linux/WSLg vía X11), captura un
# frame con ffmpeg y cierra el emulador. Pensado para verificación automática
# del render (no para jugar).
#
#   tools/screenshot.sh [segundos_espera] [fichero_salida.png]
#
# Requiere: flatpak org.ppsspp.PPSSPP, ffmpeg, entorno gráfico (WSLg).
set -uo pipefail

GAME="wildgraft"
WAIT="${1:-10}"
OUT="${2:-/tmp/claude-1000/-home-asilva-Entorno-wildgraft/782ed727-7825-42d2-ba0f-16cbce6defc8/scratchpad/wg_shot.png}"
TMP="$(dirname "$OUT")"
DEST="$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/GAME/$GAME"
export DISPLAY="${DISPLAY:-:0}"

if [ ! -f "$DEST/EBOOT.PBP" ]; then
    echo "ERROR: no está desplegado $DEST/EBOOT.PBP (ejecuta: bash tools/run.sh --linux --no-launch)"
    exit 1
fi

echo ">> Lanzando PPSSPP (SDL/X11) con el EBOOT…"
flatpak run --env=SDL_VIDEODRIVER=x11 --command=PPSSPPSDL org.ppsspp.PPSSPP \
    --windowed --xres 960 --yres 544 --escape-exit \
    "$DEST/EBOOT.PBP" >"$TMP/ppsspp_out.txt" 2>&1 &
PID=$!

echo ">> Esperando ${WAIT}s a que renderice…"
sleep "$WAIT"

echo ">> Capturando frame -> $OUT"
ffmpeg -y -loglevel error -f x11grab -i :0 -frames:v 1 "$OUT" 2>"$TMP/ffmpeg_out.txt" || {
    echo "AVISO: fallo en la captura; ver $TMP/ffmpeg_out.txt"
}

echo ">> Cerrando emulador"
kill "$PID" 2>/dev/null
flatpak kill org.ppsspp.PPSSPP 2>/dev/null
pkill -f PPSSPPSDL 2>/dev/null

[ -f "$OUT" ] && echo "OK: $OUT ($(stat -c%s "$OUT" 2>/dev/null) bytes)" || echo "sin captura"
