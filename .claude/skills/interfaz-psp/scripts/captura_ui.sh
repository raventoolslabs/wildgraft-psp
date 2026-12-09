#!/usr/bin/env bash
# captura_ui.sh — Captura una pantalla de WildGraft en PPSSPP a resolución
# interna 1x (480x272, como el hardware real), para revisar la interfaz.
#
#   captura_ui.sh <salida.png> '<bloque C>' [segundo=4]
#
# A resolución interna 2x+ PPSSPP OCULTA los fallos de texto (escalas no
# enteras que en la PSP se comen filas). Envuelve el script de captura de la
# skill modelar-bestia (mismo bloque C: sustituye a scene_enter(SCENE_TITLE)
# con un `WgInput f` a cero) y deja InternalResolution como estaba.
# Ejemplos de bloque:
#   'scene_enter(SCENE_TITLE);'
#   'scene_enter(SCENE_LAB);'
#   'scene_enter(SCENE_LAB); f.pressed = PSP_CTRL_START; scene_enter(scene_update(&f, 0));'
# No toques la ventana del emulador mientras captura: tus pulsaciones llegan al juego.
set -uo pipefail
SALIDA="${1:?uso: $0 salida.png 'bloque C' [segundo]}"
BLOQUE="${2:?falta el bloque C}"
SEG="${3:-4}"
ROOT="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
INI="$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/SYSTEM/ppsspp.ini"
PREV="$(grep -m1 '^InternalResolution = ' "$INI" | sed 's/.*= //')"
restaurar() { sed -i "s/^InternalResolution = .*/InternalResolution = ${PREV:-2}/" "$INI"; }
trap restaurar EXIT
sed -i 's/^InternalResolution = .*/InternalResolution = 1/' "$INI"
bash "$ROOT/.claude/skills/modelar-bestia/scripts/captura_ppsspp.sh" "$SALIDA" "$BLOQUE" "$SEG"
