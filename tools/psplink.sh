#!/usr/bin/env bash
# psplink.sh — Depuración en la PSP real con PSPLink por USB desde WSL.
#
# El juego se carga desde el PC (host0: = build-psplink/host), sin copiarlo a la
# Memory Stick. Lee los assets y escribe saves.bin y log.txt en esa carpeta.
#
#   tools/psplink.sh install   Copia PSPLink a la Memory Stick (PSP en modo USB). Una vez.
#   tools/psplink.sh attach    Pasa la PSP (con PSPLink abierto) a WSL y la reconecta sola tras cada reinicio.
#   tools/psplink.sh host      Sincroniza el juego y lanza usbhostfs_pc.
#   tools/psplink.sh shell     Sincroniza el juego y abre pspsh (en otra terminal, con host corriendo).
#   tools/psplink.sh sync      Compila la build PRX y la copia con los assets a host0:, sin cerrar nada.
#   tools/psplink.sh gdb       Abre psp-gdb contra el juego lanzado con `debug`.
#
# Variables: PSPLINK_VERSION (por defecto v3.2.1), PSP_DRIVE (unidad de la Memory Stick).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BUILD_DIR="build-psplink"
HOST_DIR="$BUILD_DIR/host"
PSPLINK_VERSION="${PSPLINK_VERSION:-v3.2.1}"
PSP_VID="054c"
PSP_PID="01c9"   # identificador USB de la PSP con PSPLink (distinto del modo USB)

usage() { sed -n '2,14p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

cmd_install() {
    source "$ROOT/tools/psp_lib.sh"
    local drive dl="$BUILD_DIR/dl"
    drive="$(wg_psp_drive)"
    rm -rf "$dl" && mkdir -p "$dl/zip"
    echo ">> Descargando PSPLink $PSPLINK_VERSION"
    curl -fsSL -o "$dl/psplink.zip" \
        "https://github.com/pspdev/psplinkusb/releases/download/$PSPLINK_VERSION/psplink.zip"
    python3 -I -m zipfile -e "$dl/psplink.zip" "$dl/zip/"
    echo ">> Copiando a $drive\\PSP\\GAME\\psplink"
    wg_psp_copy_dir "$dl/zip/psplink" "$drive\\PSP\\GAME\\psplink"
    echo ">> Listo. En la PSP: sal del modo USB y abre Juego > Memory Stick > PSPLink."
    echo "   Necesita un CFW (ARK-4, PRO, LME...) porque PSPLink carga módulos de kernel."
    echo "   Siguiente paso: tools/psplink.sh attach"
}

# usbipd.exe puede no estar en el PATH de WSL si se instaló con la sesión abierta.
usbipd() {
    if command -v usbipd.exe >/dev/null 2>&1; then
        usbipd.exe "$@"
    elif [ -x "/mnt/c/Program Files/usbipd-win/usbipd.exe" ]; then
        "/mnt/c/Program Files/usbipd-win/usbipd.exe" "$@"
    else
        echo "ERROR: falta usbipd-win en Windows (pasa dispositivos USB a WSL)." >&2
        echo "  Instálalo en PowerShell:  winget install --exact dorssel.usbipd-win" >&2
        echo "  y abre una terminal de WSL nueva." >&2
        exit 1
    fi
}

cmd_attach() {
    local line busid
    line="$(usbipd list | tr -d '\r' | grep -i "$PSP_VID:$PSP_PID" | head -n1 || true)"
    if [ -z "$line" ]; then
        echo "ERROR: Windows no ve la PSP con PSPLink ($PSP_VID:$PSP_PID)." >&2
        echo "  Abre PSPLink en la PSP con el cable conectado (no el modo USB de Ajustes)." >&2
        exit 1
    fi
    busid="$(awk '{print $1}' <<<"$line")"
    if grep -q "Not shared" <<<"$line"; then
        # Compartirla requiere administrador: abre el aviso de UAC una sola vez.
        echo ">> Compartiendo $busid con usbipd (acepta el aviso de administrador)"
        powershell.exe -NoProfile -Command \
            "Start-Process usbipd -ArgumentList 'bind','--busid','$busid' -Verb RunAs -Wait"
    fi
    # PSPLink se reinicia al salir del juego y la PSP se reconecta por USB:
    # --auto-attach la devuelve a WSL cada vez. Se queda en segundo plano.
    if pgrep -f "usbipd.exe attach.*--auto-attach" >/dev/null; then
        echo ">> Ya hay un auto-attach en marcha (la PSP se reconecta sola a WSL)."
    else
        echo ">> Conectando $busid a WSL (auto-attach en segundo plano, log en $BUILD_DIR/attach.log)"
        mkdir -p "$BUILD_DIR"
        nohup bash -c "$(declare -f usbipd); usbipd attach --wsl --busid '$busid' --auto-attach" \
            >"$BUILD_DIR/attach.log" 2>&1 &
    fi
    local i
    for i in $(seq 20); do
        [ -n "$(psp_usb_node)" ] && break
        sleep 0.5
    done
    if [ -z "$(psp_usb_node)" ]; then
        echo "ERROR: WSL sigue sin ver la PSP; mira $BUILD_DIR/attach.log" >&2
        exit 1
    fi
    echo "   Siguiente paso: tools/psplink.sh host (si no está ya abierto)"
}

# Nodo /dev/bus/usb/... de la PSP, o vacío si WSL no la ve.
psp_usb_node() {
    local d
    for d in /sys/bus/usb/devices/*; do
        [ -f "$d/idVendor" ] || continue
        if [ "$(cat "$d/idVendor")" = "$PSP_VID" ] && [ "$(cat "$d/idProduct")" = "$PSP_PID" ]; then
            printf '/dev/bus/usb/%03d/%03d\n' "$(cat "$d/busnum")" "$(cat "$d/devnum")"
            return 0
        fi
    done
}

cmd_sync() {
    if [ ! -f "$BUILD_DIR/CMakeCache.txt" ]; then
        echo ">> Configurando la build de PSPLink (PRX + DEBUG, datos en host0:)"
        psp-cmake -S . -B "$BUILD_DIR" -DBUILD_PRX=ON -DDEBUG=ON -DWG_BASE_DIR=host0:
    fi
    echo ">> Compilando"
    cmake --build "$BUILD_DIR" -j
    [ -f assets/data/bestiario.bin ] || cmake --build build --target data
    mkdir -p "$HOST_DIR/assets"
    # Sin -u: al cambiar de rama, la versión buena puede tener fecha anterior.
    cp "$BUILD_DIR/WildGraft.prx" "$HOST_DIR/"
    cp -r assets/. "$HOST_DIR/assets/"
    echo ">> Sincronizado con $HOST_DIR (rama $(git branch --show-current))"
}

cmd_host() {
    cmd_sync
    local node
    node="$(psp_usb_node)"
    if [ -z "$node" ]; then
        echo "ERROR: WSL no ve la PSP. Abre PSPLink en la PSP y ejecuta: tools/psplink.sh attach" >&2
        exit 1
    fi
    echo ">> host0: = $HOST_DIR"
    echo "   En otra terminal:  tools/psplink.sh shell   y dentro:  ./WildGraft.prx"
    echo "   (log en vivo en pspsh y en $HOST_DIR/log.txt; 'reset' vuelve a PSPLink)"
    # Sin regla udev (WSL no suele tener udev), el nodo USB es solo de root.
    if [ -w "$node" ]; then
        exec usbhostfs_pc "$HOST_DIR"
    else
        echo "   ($node no es escribible: se usa sudo. Para evitarlo, instala la regla:"
        echo "    sudo cp ~/pspdev/share/psplinkusb/50-psplink.rules /etc/udev/rules.d/)"
        exec sudo "$(command -v usbhostfs_pc)" "$HOST_DIR"
    fi
}

cmd_shell() {
    # Sin la PSP en WSL, pspsh se queda esperando sin mostrar el prompt.
    if [ -z "$(psp_usb_node)" ]; then
        echo "ERROR: WSL no ve la PSP (¿se reinició PSPLink?). Ejecuta: tools/psplink.sh attach" >&2
        exit 1
    fi
    if ! pgrep -x usbhostfs_pc >/dev/null; then
        echo "ERROR: usbhostfs_pc no está corriendo. Ábrelo en otra terminal: tools/psplink.sh host" >&2
        exit 1
    fi
    cmd_sync
    echo ">> pspsh: './WildGraft.prx' lanza el juego; 'debug ./WildGraft.prx' lo deja"
    echo "   esperando a gdb (tools/psplink.sh gdb); 'reset' reinicia PSPLink; 'exit' sale."
    echo "   Si cambias el código con pspsh abierto: tools/psplink.sh sync (otra terminal) y relanza."
    exec pspsh
}

cmd_gdb() {
    exec psp-gdb "$BUILD_DIR/WildGraft" -ex "target remote :10001"
}

case "${1:-}" in
    install) cmd_install ;;
    attach)  cmd_attach ;;
    host)    cmd_host ;;
    sync)    cmd_sync ;;
    shell)   cmd_shell ;;
    gdb)     cmd_gdb ;;
    *) usage; exit 2 ;;
esac
