#!/usr/bin/env bash
# Registra el tiempo de una incidencia por tramos (ver SKILL.md §4). Uso:
#   tramo.sh start WGPSP-n
#   tramo.sh log   WGPSP-n "nota" [tipo=Desarrollo] [minutos] [fecha YYYY-MM-DD]
set -euo pipefail

P="$(dirname "$0")/proyects.sh"
MAX_AUTO_MINUTES=240

[ $# -ge 2 ] || { echo 'Uso: tramo.sh start WGPSP-n | tramo.sh log WGPSP-n "nota" [tipo] [minutos] [fecha]' >&2; exit 1; }
cmd=$1 ref=$2

# Dentro de .git: no se versiona, se comparte entre worktrees y sobrevive a la sesión.
dir="$(git rev-parse --path-format=absolute --git-common-dir)/cracoa-tramos"
mark="$dir/$ref"

case $cmd in
start)
    mkdir -p "$dir"
    [ -f "$mark" ] || date +%s >"$mark"
    status=$("$P" GET "/issues/$ref" | jq -r .issue.status)
    if [[ $status == pending || $status == paused ]]; then
        "$P" PATCH "/issues/$ref" '{"status":"in_progress"}' >/dev/null
    fi
    echo "Tramo de $ref abierto desde $(date -d "@$(cat "$mark")" '+%F %R')."
    ;;

log)
    note=${3:?Falta la nota del tramo} type=${4:-Desarrollo} minutes=${5:-} day=${6:-}
    : "${CRACOA_PROYECT_USER:?Falta CRACOA_PROYECT_USER: hace falta para sumar solo a tus propios apuntes}"

    if [ -z "$minutes" ]; then
        [ -f "$mark" ] || { echo "No hay tramo abierto de $ref: indica los minutos." >&2; exit 1; }
        start=$(cat "$mark")
        elapsed=$(( ($(date +%s) - start + 59) / 60 ))
        # Una sesión olvidada abierta no debe apuntar horas de inactividad.
        if [ "$(date -d "@$start" +%F)" != "$(date +%F)" ] || [ "$elapsed" -gt $MAX_AUTO_MINUTES ]; then
            echo "El tramo de $ref empezó el $(date -d "@$start" '+%F %R') ($elapsed min): indica minutos y fecha reales." >&2
            exit 1
        fi
        minutes=$(( (elapsed + 4) / 5 * 5 ))
        (( minutes >= 5 )) || minutes=5
    fi
    [[ $minutes =~ ^[0-9]+$ ]] || { echo "Minutos no válidos: $minutes" >&2; exit 1; }
    day=${day:-$(date +%F)}

    types=$("$P" GET /work-types)
    match=$(jq -r --arg t "$type" 'first(.[] | select((.name | ascii_downcase) == ($t | ascii_downcase))) | "\(.id)\t\(.name)"' <<<"$types")
    if [ -z "$match" ]; then
        echo "Tipo de trabajo desconocido: $type. Válidos:" >&2
        jq -r '.[].name' <<<"$types" >&2
        exit 1
    fi
    IFS=$'\t' read -r type_id type <<<"$match"

    issue=$("$P" GET "/issues/$ref")
    me=$("$P" GET "/projects/$(jq -r .project.key <<<"$issue")" | jq -r --arg email "$CRACOA_PROYECT_USER" \
        '.members[] | select((.email | ascii_downcase) == ($email | ascii_downcase)) | .userId')
    [ -n "$me" ] || { echo "CRACOA_PROYECT_USER ($CRACOA_PROYECT_USER) no es miembro del proyecto." >&2; exit 1; }

    # Un solo apunte propio por día y tipo: los tramos se le suman.
    existing=$(jq -c --arg me "$me" --arg day "$day" --arg type "$type_id" \
        'first(.worklogs[] | select(.userId == $me and .spentOn == $day and .workTypeId == $type)) // empty' <<<"$issue")

    if [ -n "$existing" ]; then
        if jq -e --arg n "$note" '.note | split("\n") | index($n)' <<<"$existing" >/dev/null; then
            echo "Ese tramo ya está apuntado en $ref ($day, $type): \"$note\". Si es otro, cambia la nota." >&2
            exit 1
        fi
        body=$(jq -c --argjson m "$minutes" --arg n "$note" \
            '{minutes: (.minutes + $m), note: ([.note, $n] | map(select(. != "")) | join("\n"))}' <<<"$existing")
        "$P" PATCH "/issues/$ref/worklogs/$(jq -r .id <<<"$existing")" "$body" >/dev/null
    else
        body=$(jq -n --argjson m "$minutes" --arg d "$day" --arg t "$type_id" --arg n "$note" \
            '{minutes: $m, spentOn: $d, workTypeId: $t, note: $n}')
        "$P" POST "/issues/$ref/worklogs" "$body" >/dev/null
    fi
    rm -f "$mark"

    total=$("$P" GET "/issues/$ref" | jq '[.worklogs[].minutes] | add // 0')
    echo "+$minutes min en $ref ($day, $type). Total trabajado: $total min."
    ;;

*)
    echo "Orden desconocida: $cmd (start | log)" >&2
    exit 1
    ;;
esac
