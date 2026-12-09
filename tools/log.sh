#!/usr/bin/env bash
# log.sh — Muestra en vivo el log de depuración del juego (tail -f).
#
# El juego (compilado con -DDEBUG) escribe en
#   ms0:/PSP/GAME/wildgraft/log.txt
# que en el PPSSPP de Windows cae bajo Documentos/PPSSPP/memstick.
#
#   --linux   Lee el log del PPSSPPSDL de Linux (~/.config/ppsspp/PSP).
set -euo pipefail

GAME="wildgraft"
USE_LINUX=0
[ "${1:-}" = "--linux" ] && USE_LINUX=1

if [ "$USE_LINUX" -eq 1 ]; then
    # Flatpak guarda la memstick en ~/.var/app/...; el PPSSPP nativo en ~/.config.
    if [ -d "$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/GAME/$GAME" ]; then
        LOG="$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/GAME/$GAME/log.txt"
    else
        LOG="$HOME/.config/ppsspp/PSP/GAME/$GAME/log.txt"
    fi
else
    docs="$(powershell.exe -NoProfile -Command '[Environment]::GetFolderPath("MyDocuments")' 2>/dev/null | tr -d '\r' || true)"
    if [ -n "$docs" ]; then
        mem="$(wslpath -u "$docs")/PPSSPP/memstick"
    else
        mem="/mnt/c/Users/$USER/Documents/PPSSPP/memstick"
    fi
    LOG="$mem/PSP/GAME/$GAME/log.txt"
fi

echo ">> Siguiendo: $LOG"
if [ ! -f "$LOG" ]; then
    echo "   (todavía no existe; aparecerá cuando ejecutes una build DEBUG del juego)"
    echo "   Compila en DEBUG:  psp-cmake -S . -B build -DDEBUG=ON && cmake --build build"
    # Espera a que aparezca y entonces lo sigue.
    until [ -f "$LOG" ]; do sleep 1; done
fi
exec tail -f "$LOG"
