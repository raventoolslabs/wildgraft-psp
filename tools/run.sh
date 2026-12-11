#!/usr/bin/env bash
# run.sh — Compila WildGraft, lo despliega en la memstick y lo lanza en PPSSPP.
#
# Por defecto usa el PPSSPP de Windows (WSL). Con --linux usa PPSSPPSDL nativo.
# Flags:
#   --launch-only   No recompila (asume EBOOT ya construido); solo despliega y lanza.
#   --linux         Fuerza PPSSPPSDL de Linux (requiere entorno gráfico / WSLg).
#   --no-launch     Compila y despliega, pero no lanza el emulador.
#   --psp           Copia el juego a la PSP real conectada en modo USB (no lanza nada).
#
# Variables:
#   PPSSPP_EXE   Ruta al PPSSPP de Windows
#                (por defecto "/mnt/c/Program Files/PPSSPP/PPSSPPWindows64.exe")
#   PSP_DRIVE    Unidad de la Memory Stick con --psp (por defecto, la detecta)
set -euo pipefail

GAME="wildgraft"
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BUILD_DIR="build"
EBOOT="$BUILD_DIR/EBOOT.PBP"

LAUNCH_ONLY=0
USE_LINUX=0
USE_PSP=0
DO_LAUNCH=1
for a in "$@"; do
    case "$a" in
        --launch-only) LAUNCH_ONLY=1 ;;
        --linux)       USE_LINUX=1 ;;
        --no-launch)   DO_LAUNCH=0 ;;
        --psp)         USE_PSP=1 ;;
        *) echo "Argumento desconocido: $a"; exit 2 ;;
    esac
done

# --- 1. Compilar ---
if [ "$LAUNCH_ONLY" -eq 0 ]; then
    if ! command -v cmake >/dev/null 2>&1; then
        echo "ERROR: 'cmake' no está instalado en WSL."
        echo "Instálalo con:  sudo apt update && sudo apt install -y cmake build-essential"
        exit 1
    fi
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

# --- 2. Resolver carpeta de la memstick según el emulador ---
deploy() {
    local dest="$1"
    echo ">> Desplegando en $dest"
    mkdir -p "$dest/assets"
    cp -f "$EBOOT" "$dest/EBOOT.PBP"
    cp -rf assets/. "$dest/assets/"
}

launch_windows() {
    local exe="${PPSSPP_EXE:-/mnt/c/Program Files/PPSSPP/PPSSPPWindows64.exe}"
    if [ ! -f "$exe" ]; then
        echo "ERROR: no se encontró el PPSSPP de Windows en:"
        echo "   $exe"
        echo "Opciones:"
        echo " - Instala PPSSPP para Windows desde https://www.ppsspp.org/download/"
        echo " - O define la ruta:  PPSSPP_EXE=\"/mnt/c/ruta/PPSSPPWindows64.exe\" $0"
        echo " - O usa el de Linux:  $0 --linux   (requiere WSLg / entorno gráfico)"
        exit 1
    fi
    # memstick de Windows: Documentos/PPSSPP/memstick
    local docs
    docs="$(powershell.exe -NoProfile -Command '[Environment]::GetFolderPath("MyDocuments")' 2>/dev/null | tr -d '\r' || true)"
    local mem
    if [ -n "$docs" ]; then
        mem="$(wslpath -u "$docs")/PPSSPP/memstick"
    else
        mem="/mnt/c/Users/$USER/Documents/PPSSPP/memstick"
    fi
    local dest="$mem/PSP/GAME/$GAME"
    deploy "$dest"
    if [ "$DO_LAUNCH" -eq 1 ]; then
        local win_eboot
        win_eboot="$(wslpath -w "$dest/EBOOT.PBP")"
        echo ">> Lanzando PPSSPP (Windows): $win_eboot"
        "$exe" "$win_eboot" &
    fi
}

launch_linux() {
    if [ -z "${DISPLAY:-}" ] && [ -z "${WAYLAND_DISPLAY:-}" ]; then
        echo "ERROR: no hay entorno gráfico (DISPLAY/WAYLAND_DISPLAY vacíos)."
        echo "WSLg viene con Windows 11; en Windows 10 usa el PPSSPP de Windows (sin --linux)."
        exit 1
    fi
    # Detecta PPSSPP nativo o, si no, el Flatpak (Debian no tiene paquete apt).
    local -a runner
    local mem
    if command -v PPSSPPSDL >/dev/null 2>&1; then
        runner=(PPSSPPSDL)
        mem="$HOME/.config/ppsspp/PSP"
    elif command -v flatpak >/dev/null 2>&1 && flatpak info org.ppsspp.PPSSPP >/dev/null 2>&1; then
        runner=(flatpak run org.ppsspp.PPSSPP)
        mem="$HOME/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP"
    else
        echo "ERROR: no hay PPSSPP para Linux."
        echo "Debian no trae paquete apt; instálalo por Flatpak (se abrirá vía WSLg):"
        echo "  sudo apt install -y flatpak"
        echo "  flatpak remote-add --if-not-exists --user flathub https://flathub.org/repo/flathub.flatpakrepo"
        echo "  flatpak install --user -y flathub org.ppsspp.PPSSPP"
        echo "O usa el PPSSPP de Windows (por defecto, sin --linux)."
        exit 1
    fi
    local dest="$mem/GAME/$GAME"
    deploy "$dest"
    if [ "$DO_LAUNCH" -eq 1 ]; then
        echo ">> Lanzando ${runner[*]} (Linux/WSLg)"
        "${runner[@]}" "$dest/EBOOT.PBP" &
    fi
}

deploy_psp() {
    source "$ROOT/tools/psp_lib.sh"
    local drive
    drive="$(wg_psp_drive)"
    local dest="$drive\\PSP\\GAME\\$GAME"
    echo ">> Copiando a la PSP ($dest)"
    wg_psp_copy_file "$ROOT/$EBOOT" "$dest"
    wg_psp_copy_dir "$ROOT/assets" "$dest\\assets"
    echo ">> Copiado. Sal del modo USB en la PSP y abre Juego > Memory Stick > WildGraft."
    if grep -q '^DEBUG:BOOL=ON' "$BUILD_DIR/CMakeCache.txt" 2>/dev/null; then
        echo "   Build DEBUG: al volver a conectar, lee el log con  tools/log.sh --psp"
    fi
}

if [ "$USE_PSP" -eq 1 ]; then
    deploy_psp
elif [ "$USE_LINUX" -eq 1 ]; then
    launch_linux
else
    launch_windows
fi

echo ">> Listo."
