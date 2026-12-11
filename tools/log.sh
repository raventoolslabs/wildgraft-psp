#!/usr/bin/env bash
# log.sh — Muestra en vivo el log de depuración del juego (tail -f).
#
# El juego (compilado con -DDEBUG) escribe en
#   ms0:/PSP/GAME/wildgraft/log.txt
# que en el PPSSPP de Windows cae bajo Documentos/PPSSPP/memstick.
#
#   --linux   Lee el log del PPSSPPSDL de Linux (~/.config/ppsspp/PSP).
#   --psp     Muestra el log de la PSP real conectada en modo USB (no lo sigue:
#             mientras está en modo USB el juego no corre).
set -euo pipefail

GAME="wildgraft"
USE_LINUX=0
[ "${1:-}" = "--linux" ] && USE_LINUX=1

if [ "${1:-}" = "--psp" ]; then
    source "$(dirname "${BASH_SOURCE[0]}")/psp_lib.sh"
    drive="$(wg_psp_drive)"
    LOG_WIN="$drive\\PSP\\GAME\\$GAME\\log.txt"
    echo ">> $LOG_WIN"
    # cmd.exe se queja de que el directorio actual es UNC: se lanza desde C:.
    (cd /mnt/c && cmd.exe /c type "$LOG_WIN" 2>/dev/null) || {
        echo "   (no hay log; ¿has jugado con una build DEBUG? -> psp-cmake -S . -B build -DDEBUG=ON)"
        exit 1
    }
    exit 0
fi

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
