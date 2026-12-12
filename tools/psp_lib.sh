# psp_lib.sh — Funciones comunes para la PSP real conectada por USB a Windows (WSL).
# Se carga con `source`. WSL no monta las unidades extraíbles, así que se trabaja
# con herramientas de Windows (robocopy, cmd) sobre la letra de unidad.

# Letra de la Memory Stick (p. ej. "D:"). Se puede forzar con PSP_DRIVE=E:.
wg_psp_drive() {
    if [ -n "${PSP_DRIVE:-}" ]; then
        echo "${PSP_DRIVE%:}:"
        return 0
    fi
    local letter
    letter="$(powershell.exe -NoProfile -Command \
        "Get-Volume | Where-Object { \$_.DriveType -eq 'Removable' -and \$_.DriveLetter -and (Test-Path (\"\$(\$_.DriveLetter):\\PSP\")) } | Select-Object -First 1 -ExpandProperty DriveLetter" \
        2>/dev/null | tr -d '\r\n')"
    if [ -z "$letter" ]; then
        echo "ERROR: no encuentro la Memory Stick de la PSP." >&2
        echo "  - En la PSP: Ajustes > Conexión USB (y deja la pantalla en ese modo)." >&2
        echo "  - O indica la unidad: PSP_DRIVE=E: $0 ..." >&2
        return 1
    fi
    echo "$letter:"
}

# Copia el contenido de un directorio de Linux a una ruta de Windows. Solo copia lo cambiado.
wg_psp_copy_dir() {
    local src_win
    src_win="$(wslpath -w "$1")"
    local rc=0
    robocopy.exe "$src_win" "$2" /E /NFL /NDL /NJH /NJS /NP >/dev/null || rc=$?
    # robocopy devuelve < 8 cuando todo fue bien (1 = copió ficheros).
    if [ "$rc" -ge 8 ]; then
        echo "ERROR: robocopy falló ($rc) copiando $1 -> $2" >&2
        return 1
    fi
}

# Copia un único fichero de Linux a un directorio de Windows.
wg_psp_copy_file() {
    local dir_win name rc=0
    dir_win="$(wslpath -w "$(dirname "$1")")"
    name="$(basename "$1")"
    robocopy.exe "$dir_win" "$2" "$name" /IS /NFL /NDL /NJH /NJS /NP >/dev/null || rc=$?
    if [ "$rc" -ge 8 ]; then
        echo "ERROR: robocopy falló ($rc) copiando $1 -> $2" >&2
        return 1
    fi
}
