#!/usr/bin/env bash
# Llama a la API de Cracoa Proyects. Uso: proyects.sh METHOD /path [json]
set -euo pipefail

command -v jq >/dev/null || { echo "Falta jq: instálalo (apt install jq)." >&2; exit 1; }
: "${CRACOA_PROYECT_URL:?Falta CRACOA_PROYECT_URL (ver SKILL.md)}"
: "${CRACOA_PROYECT_TOKEN:?Falta CRACOA_PROYECT_TOKEN (ver SKILL.md)}"
[ $# -ge 2 ] || { echo "Uso: proyects.sh METHOD /path [json]" >&2; exit 1; }

method=$1 path=$2 body=${3:-}

# Un alta sin assigneeId va a CRACOA_PROYECT_USER (el correo de un miembro del proyecto).
if [[ $method == POST && $path =~ ^/projects/([^/]+)/issues$ && -n ${CRACOA_PROYECT_USER:-} ]] &&
    ! jq -e 'has("assigneeId")' <<<"${body:-null}" >/dev/null; then
    assignee=$("$0" GET "/projects/${BASH_REMATCH[1]}" | jq -r --arg email "$CRACOA_PROYECT_USER" \
        '.members[] | select((.email | ascii_downcase) == ($email | ascii_downcase)) | .userId')
    [ -n "$assignee" ] || { echo "CRACOA_PROYECT_USER ($CRACOA_PROYECT_USER) no es miembro del proyecto." >&2; exit 1; }
    body=$(jq -c --arg id "$assignee" '.assigneeId = $id' <<<"${body:-null}")
fi

args=(-sS -X "$method" -H "Authorization: Bearer $CRACOA_PROYECT_TOKEN" -w $'\n%{http_code}')
[ -n "$body" ] && args+=(-H 'Content-Type: application/json' --data "$body")

out=$(curl "${args[@]}" "${CRACOA_PROYECT_URL%/}/api/proyects$path")
code=${out##*$'\n'}
out=${out%"$code"}

if [ "$code" = 401 ]; then
    echo "401: token caducado o revocado. Renueva CRACOA_PROYECT_TOKEN (ver SKILL.md)." >&2
    exit 2
fi

# Las respuestas sin cuerpo (204) o que no son JSON se imprimen tal cual.
if [ -n "${out//[$'\n ']/}" ]; then jq . <<<"$out" 2>/dev/null || printf '%s\n' "$out"; fi
[ "$code" -lt 400 ] || { echo "HTTP $code" >&2; exit 1; }
