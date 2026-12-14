---
name: cracoa-proyects
description: Consultar y registrar las tareas de wildgraft en Cracoa Proyects (incidencias WGPSP-n en la instancia de CRACOA_PROYECT_URL) en lugar de en GitHub Issues — listar, crear, editar, mover de estado, comentar, registrar y acumular horas por tramos (tramo.sh) y enlazar ramas. Usar SIEMPRE que se pida mirar, crear o actualizar una tarea o incidencia, al empezar o terminar una tarea con su PR, o cuando se mencione una referencia WGPSP-n.
---

# Cracoa Proyects desde Claude Code

Las tareas de wildgraft viven en Cracoa Proyects (proyecto `WGPSP` = `$CRACOA_PROYECT_ID`, referencias `WGPSP-n`). Todo se
hace con [`proyects.sh`](proyects.sh), que llama a la API REST `/api/proyects/*` de la instancia:

```bash
P=.claude/skills/cracoa-proyects/proyects.sh
$P GET /my-work
$P POST /issues/WGPSP-12/comments "$(jq -n --arg body 'Hecho en #7' '{body:$body}')"
```

- Uso: `proyects.sh METHOD /path [json]`. La salida es JSON formateado; se filtra con `| jq`.
- Los cuerpos se construyen **siempre con `jq -n --arg`**: así las comillas y los saltos de línea de un texto
  en Markdown no rompen el JSON.
- Código de salida: `0` si fue bien; `2` si el token no vale (401); `1` para cualquier otro error, con el
  cuerpo y el código HTTP en la salida.

## 1. Configuración

Variables de entorno, **nunca en el repo**. Se ponen en el bloque `env` de
`.claude/settings.local.json`, que está en `.gitignore`:

```json
{
  "env": {
    "CRACOA_PROYECT_URL": "https://cracoa.raventoolslabs.com",
    "CRACOA_PROYECT_TOKEN": "mk_…",
    "CRACOA_PROYECT_ID": "WGPSP",
    "CRACOA_PROYECT_USER": "persona@ejemplo.com"
  }
}
```

| Variable | Uso |
|---|---|
| `CRACOA_PROYECT_URL` | URL base de la instancia, sin `/api` |
| `CRACOA_PROYECT_TOKEN` | Clave API de alcance Proyects (o, en su defecto, un JWT de sesión) |
| `CRACOA_PROYECT_ID` | Clave del proyecto al que van las tareas |
| `CRACOA_PROYECT_USER` | Opcional. Correo de un miembro del proyecto: `proyects.sh` le asigna toda incidencia que se cree sin `assigneeId` |

Claude Code lee `settings.local.json` al arrancar: tras cambiarlo, se abre una sesión nueva.

## 2. Obtener y renovar el token

**Clave API (recomendado).**
1. En la instancia, ve a Perfil → Clave API → Generar nueva clave. Opcionalmente, ponle una fecha de caducidad.
2. Copia la clave `mk_…`: solo se muestra una vez.

La clave actúa con tus permisos, deja de valer en cuanto se revoca o caduca y solo sirve para `/proyects`.
Para renovarla, genera otra y revoca la anterior. Una clave antigua de *Widget de chat (retirado)* no sirve: da 401.

**JWT de sesión (alternativa).** Es el valor de la cookie `session` (DevTools → Application → Cookies),
que empieza por `eyJ`.
- Dura 7 días y se revoca al cambiar la contraseña o el 2FA.
- También se puede sacar con `curl -c - -d '{"email":…,"password":…}' -H 'Content-Type: application/json'
  $CRACOA_PROYECT_URL/api/auth/login`: el token va en la cookie, no en el cuerpo. Con 2FA, el login devuelve
  `temp_token` y la cookie la pone `POST /api/auth/2fa/verify {temp_token, code}`.

**Ante un 401** (salida `2`), no se reintenta: se pide a la persona que renueve `CRACOA_PROYECT_TOKEN`.

## 3. Recetas

`KEY=$CRACOA_PROYECT_ID`. Las rutas de abajo son relativas a `/api/proyects`.

| Para… | Llamada |
|---|---|
| Ver los proyectos | `GET /projects` |
| Ver un proyecto, sus miembros (`members[].userId`, para asignar) y sus sprints (`sprints[]`: `id`, `status`, `startsOn`, `endsOn`) | `GET /projects/$KEY` |
| Meter una incidencia en un sprint o sacarla | `PATCH /issues/WGPSP-12 {"sprintId": "…"}` (o `null`) |
| Listar incidencias | `GET /projects/$KEY/issues?status=pending,in_progress&q=texto` (también `type`, `assignee`, `label`, `sprint`, `client`) |
| Ver mi trabajo (asignado o creado por mí) | `GET /my-work` |
| Ver una incidencia con sus comentarios, horas y ramas o PR (`gitRefs`) | `GET /issues/WGPSP-12` |
| Crear una incidencia | `POST /projects/$KEY/issues` |
| Editarla o moverla de estado | `PATCH /issues/WGPSP-12` con los campos que cambian, p. ej. `{"status":"closed"}` |
| Comentar (Markdown) | `POST /issues/WGPSP-12/comments {body}` |
| Ver los clientes (`own` es la propia organización; `domains`, los de correo que el Helpdesk le atribuye) | `GET /clients` |
| Registrar horas | `tramo.sh` (§4.1). A mano: `GET /work-types` para el `id`, luego `POST /issues/WGPSP-12/worklogs {minutes, spentOn:"YYYY-MM-DD", workTypeId, note?}` |
| Enlazar una rama ya subida | `POST /issues/WGPSP-12/branches {name}` |
| Crear la rama en GitHub desde la de integración | `POST /issues/WGPSP-12/branches {}` |

### Valores fijos

- **Tipos:** `epic`, `story`, `task`, `bug`, `subtask`.
  - Un `subtask` cuelga de una story, task o bug.
  - Una story, task o bug solo puede colgar de un epic.
  - `parentId` es el `id` (UUID) de la incidencia madre, no su `WGPSP-n`.
- **Estados:** `backlog`, `pending`, `reopened`, `in_progress`, `in_review`, `closed`, `paused`, `rejected`.
  - `closed` y `rejected` cuentan como cerradas.
  - `reopened` (Reabierta) solo existe en proyectos con Helpdesk, y solo desde una cerrada o rechazada.
  - Pasar a `in_progress` rellena `startedOn`.
- **Prioridades:** `low`, `medium` (por defecto), `high`, `urgent`, `planned`.

### Crear una incidencia

Solo son obligatorios `type` y `title` (255 caracteres como máximo).

Sin `clientId` (un `id` de `GET /clients`), la incidencia hereda el cliente de su padre o, si no tiene padre, va a la
propia organización.

Con `CRACOA_PROYECT_USER` definida, la incidencia se asigna a esa persona salvo que el cuerpo traiga `assigneeId`. Con `"assigneeId": null` queda sin asignar. Si el correo no es de un miembro, el alta falla antes de crear nada.

**Sprint:** toda incidencia nueva entra en el sprint activo del proyecto, el de `status` `active` cuyas fechas
incluyen hoy. Lo pone `proyects.sh` salvo en estos casos:
- El cuerpo ya trae `sprintId`. Con `"sprintId": null` queda fuera de todo sprint.
- La incidencia es un `epic`, que abarca varios sprints.
- No hay ningún sprint activo.

Si el servidor no aplica el sprint, el script lo avisa; entonces se asigna con `PATCH`. Al registrar una incidencia
que ya existe, se comprueba que esté en el sprint activo, si lo hay.

Ejemplo:

```bash
$P POST /projects/$CRACOA_PROYECT_ID/issues "$(jq -n \
  --arg title 'Pantalla de combate por turnos' \
  --arg description $'Contexto…\n\nGH #198' \
  '{type:"task", title:$title, description:$description, labels:["combate"]}')" | jq '{ref, status}'
```

### Las PR no se enlazan por API

Las enlaza el webhook de GitHub cuando **el título o la rama de la PR contienen `WGPSP-n`**:
- Al abrir la PR contra la rama de integración, la incidencia pasa a `in_review`.
- Al fusionarla, pasa a `closed`.

## 4. Flujo de trabajo

1. **Al empezar una tarea**, se busca su incidencia en `/my-work` o con `?q=`.
   - Si no existe, se crea con la referencia `GH #n` en la descripción, si viene de una issue de GitHub.
   - Se abre tramo con `tramo.sh start WGPSP-n`, que también la pasa a `in_progress`.
2. **Al cerrar cada iteración** se apunta el tramo con `tramo.sh log` (§4.1). Se abre otro al seguir.
3. **Al subir la rama**, se enlaza con `POST /issues/WGPSP-n/branches {name}`.
   - El título de la PR termina en `(WGPSP-n)`.
4. **El avance y las decisiones** van como comentarios en la incidencia, no solo en la PR.
5. **Al terminar**, el webhook la cierra al fusionar.
   - Si no hay PR, se cierra a mano con `PATCH {"status":"closed"}` y un comentario de cierre.

### 4.1. Registrar el tiempo por tramos

```bash
T=.claude/skills/cracoa-proyects/tramo.sh
$T start WGPSP-12                                   # abre el tramo; repetirlo no lo reinicia
$T log   WGPSP-12 "Implementar battle.c"   # cierra y apunta (tipo Desarrollo)
$T log   WGPSP-12 "Revisar la PR #12" "Fase de pruebas" 30 2026-11-06   # minutos y fecha a mano
```

Hace falta `CRACOA_PROYECT_USER`: el tiempo solo se suma a apuntes propios.

- **Cuándo.** El tramo se abre al empezar o retomar la tarea. Se cierra al final de cada iteración: una ronda
  de cambios confirmada, abrir o actualizar la PR, una revisión o antes de una pausa larga. Nunca solo al
  final.
- **Cuánto.** Sin minutos, se mide con el reloj desde `start` y se redondea hacia arriba a múltiplos de 5,
  con un mínimo de 5. Un tramo de menos se junta con el siguiente.
  - Si empezó otro día o dura más de 240 min, `log` no apunta: hay que darle los minutos y la fecha reales.
  - Así una sesión olvidada abierta no apunta horas de inactividad.
- **Fecha.** El día real del trabajo. Una tarea que cruza días lleva un tramo por día.
- **Acumulación.** Hay un único apunte por persona, día y tipo de trabajo.
  - Cada tramo le suma sus minutos y añade su nota en una línea nueva.
  - Si esa nota ya está en el apunte, no se suma nada: es un tramo repetido. Si se trata de otro trabajo,
    hay que cambiar la nota.
- **Nota.** Una línea en español, en infinitivo, con lo hecho en ese tramo: "Implementar tramo.sh",
  "Corregir la revisión de la PR #12".
- **Tipo de trabajo.** Es el nombre de `GET /work-types`, sin distinguir mayúsculas. Si no se indica, se usa
  Desarrollo.

  | Trabajo | Tipo |
  |---|---|
  | Código | Desarrollo |
  | Tests | Desarrollo de pruebas |
  | Bugs | Depuración |
  | Docs y skills | Documentación |
  | Planificar o investigar | Fase de análisis |
  | Diseño | Fase de diseño |
  | Despliegue y operaciones | Configuración y/o instalación |
