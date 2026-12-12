---
name: write-code
description: Convenciones obligatorias al escribir o modificar código en wildgraft — identificadores nuevos en inglés, comentarios en español y breves, sin tocar los nombres existentes — junto al flujo de git que envuelve la tarea (pull de development, rama de trabajo, compilar y pasar tests, push y PR) y su incidencia WGPSP-n en Cracoa Proyects (skill cracoa-proyects). Usar SIEMPRE antes de crear o editar cualquier fichero de código C, test, script de tools/, CMake o CSV, y al terminar la tarea.
---

# Escribir código en wildgraft

Dos partes, ambas obligatorias: el **flujo de git** que envuelve la tarea y las
**convenciones de escritura** de cada fichero que se toca. Lo técnico (stack,
límites de la PSP, gotchas de render) está en `CLAUDE.md` y manda sobre esto.

## 1. Antes de escribir: preparar la rama

Si la tarea crea o rediseña algo visual (pantalla, nivel, mapa, personaje), primero va
la skill `disenar-mockup`: sin mockup aprobado no se escribe código.

**Por defecto, toda rama nace de `development` actualizado.** Nunca de `main`.

```bash
git fetch origin
git rev-parse --abbrev-ref HEAD          # en qué rama estamos
```

**Si se está en una rama de trabajo** (cualquiera que no sea `development` ni
`main`), antes de crear la nueva **se pregunta siempre** si debe salir de la rama
actual o de `development`. No se decide por defecto: la rama actual puede tener
cambios sin fusionar (un formato de `.bin`, un modelo, una columna de CSV) de los
que depende lo que ya se ha probado. Si la nueva sale de `development`, se avisa
de que `assets/` y `build/` pueden ir por delante de ese código: se regeneran con
`cmake --build build --target data`.

Si no hay desarrollo empezado, o se ha elegido `development`:

```bash
git checkout development
git pull --ff-only origin development
git checkout -b <tipo>/<descripcion-en-kebab-case>
```

Si la tarea continúa una rama abierta, se sigue en ella y se pone al día con
`git pull --ff-only origin development` (o `git rebase origin/development`). Con
cambios sin confirmar: `git stash push -u`, actualizar, `git stash pop`. No se
descarta trabajo ajeno sin preguntar.

Prefijos de rama: `feat/`, `fix/`, `refactor/`, `chore/`, `docs/`, `test/`, `ci/`.

La tarea se registra en Cracoa Proyects con la skill `cracoa-proyects`, no en
GitHub Issues: se busca o se crea su incidencia `WGPSP-n` y se abre tramo con
`tramo.sh start WGPSP-n`, que la pasa a En curso.

## 2. Mientras se escribe

### Identificadores nuevos, en inglés

Lo que se **crea** va en inglés: variables, funciones, structs, enums, macros,
ficheros nuevos, funciones de `tools/*.py`, logs y mensajes de error internos.
Se mantiene el prefijo `wg_` de las funciones públicas de `src/psp/`.

**Lo que ya existe no se renombra** (`montaje_pose`, `wg_ui_boton`, `ANCLA_CABEZA`,
`creature.c`…), salvo que se pida: un renombrado masivo ensucia el diff y rompe
ramas abiertas. Al ampliar un módulo existente, lo nuevo va en inglés aunque el
resto del fichero esté en español.

Excepciones que siguen en español:
- Las **columnas de los CSV** de `data/` y las claves de su conversor: cambiarlas
  exige tocar `tools/convert_data.py` (ver CLAUDE.md).
- El **DSL de modelado** de `tools/build_model.py`/`modelado.py` (`Elip`, `cadena`,
  `Capa`, ranuras `torso`/`cabeza`…): es el vocabulario de la skill `modelar-bestia`.

### El texto de cara al jugador, en español

Menús, ayudas de botones, nombres y descripciones van en español. Los datos de
animales, ataques y tipos salen de los CSV, nunca literales en C. La maquetación y
las reglas de texto en pantalla las marca la skill `interfaz-psp`.

### Los comentarios, en español y breves

Se comenta el **porqué**, nunca el **qué**.

- Una o dos líneas.
- Nada de historia ("antes fallaba porque…"): eso es `git log`.
- Sin bloques decorativos, sin Doxygen que repita la firma, sin comentarios obvios.
- Sí se explica lo que el hardware impone y no se deduce del código: alineación a
  16 bytes, stride de vértice, normalización de `GU_VERTEX_16BIT`…
- Lo incompleto se marca con `TODO:` y una línea de lo que falta.

Al editar un fichero se aplica también hacia atrás: el comentario redundante se recorta.

### Markdown, skills, commits y PR, en español

README, `CLAUDE.md`, `PLAN.md`, skills bajo `.claude/skills/`, mensajes de commit y
PR en español; los identificadores que citan, tal cual están en el código. Los
commits llevan el prefijo `tipo(ámbito):` (`feat(battle): calcular STAB`,
`fix(gfx): stride del casco de contorno`).

## 3. Al terminar: comprobar, subir y abrir PR

No hay CI: lo que se sube lo comprueba esto.

```bash
cmake --build build                 # EBOOT.PBP sin errores ni warnings nuevos
cmake --build build --target test   # tests de lógica de src/core en PC
tools/screenshot.sh                 # si cambió algo visible: captura y se mira
git add -A && git commit
git push -u origin <rama>
```

Si se tocó `data/*.csv` o `tools/build_model.py`, antes `cmake --build build --target data`.

PR **siempre contra `development`**:

```bash
gh pr list --head <rama> --state open        # comprobar si ya existe
gh pr create --base development --title "..." --body "..."
```

Si la PR ya existe, el push la actualiza. Los títulos son las notas de la release;
el cuerpo explica qué cambia y por qué, sin enumerar ficheros. El título termina en
`(WGPSP-n)` y la rama se enlaza a la incidencia, como indica `cracoa-proyects`. La
release es una PR `development` → `main`.

Tras cada push se cierra el tramo con `tramo.sh log WGPSP-n "nota" [tipo]`. Si se
sigue trabajando, se abre otro con `tramo.sh start`.
