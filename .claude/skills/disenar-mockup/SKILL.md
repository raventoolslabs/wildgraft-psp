---
name: disenar-mockup
description: Diseña en Claude Design, como mockup HTML, cualquier cosa visual de WildGraft antes de programarla — pantallas, menús, HUD, diálogos, niveles y mapas, personajes y sprites, fichas de concepto de bestias — y solo pasa a desarrollo cuando el usuario aprueba el mockup. Usar SIEMPRE que el usuario pida diseñar, crear o rediseñar una interfaz, una escena, un nivel, un mapa, un personaje o cualquier elemento visual nuevo, aunque pida directamente «hazlo» o «impleméntalo» y no mencione mockups ni Claude Design; también al retomar o corregir un mockup existente. No hace falta para arreglos menores de algo que ya existe (un texto, unos píxeles, un bug de render).
---

# Diseñar antes de programar

Regla: **primero el mockup en Claude Design; el código, cuando esté aprobado.**
Corregir un mockup cuesta minutos; corregir una escena en C con sus datos,
texturas y tests, horas.

## Cuándo

| Petición | Qué se hace |
|---|---|
| Pantalla, menú, HUD, diálogo, nivel, mapa o personaje nuevo | Mockup completo |
| Rediseño de algo que existe | Mockup, partiendo de una captura de lo actual |
| Bestia diseñada de cero | Ficha de concepto (silueta, paleta, rasgos, pose) y después `modelar-bestia` |
| Bestia con referencia, o retoque de una | Directo a `modelar-bestia` |
| Arreglo menor: un texto, unos píxeles, un bug | Directo al código |

Si el usuario pide saltarse el mockup, se salta.

## Flujo

1. **Contexto.** Leer la escena parecida en `src/scene/`, `interfaz-psp`,
   `src/psp/ui_palette.h` y los datos reales de `data/`. Para historia y
   personajes, el doc «Historia y modo historia» del usuario (`list_artifacts`).
2. **Decisiones.** Preguntar solo lo que cambia el diseño y no está escrito, en
   una única tanda.
3. **Mockup** en el lienzo del proyecto (abajo). Si hay una duda de diseño real,
   dos variantes; no más de tres.
4. **Enseñar**: enlace a la página, qué mirar y qué se ha supuesto.
5. **Iterar** hasta que el usuario lo apruebe **de forma explícita**. Un «me gusta»
   sobre una parte no aprueba el resto. Sin aprobación no se toca `src/`, `data/`
   ni `assets/`.
6. **Entregar a desarrollo** (abajo) y seguir con `write-code` e `interfaz-psp`.
7. **Comparar** la captura a 1× (`interfaz-psp/scripts/captura_ui.sh`) con el
   mockup. Si el hardware obliga a desviarse, se dice; no se cambia en silencio.

La incidencia `WGPSP-n` se abre al empezar el mockup; su tiempo se apunta como
«Fase de diseño».

## El lienzo

**[WildGraft · Diseño](https://claude.ai/artifact/FHicqyED1ha2i8CzzGEMxp)**, slug
`73b57d54-407d-4b90-8fa3-94457c0670cd`. Es uno para todo el proyecto, con **una
página por funcionalidad**. No se crea otro. Es privado: lo comparte el usuario.

Los mocks anteriores (título, laboratorio, fusión, combate, Reserva Norte) están en
«Pantalla de inicio PSP», slug `e789766b-6e60-4c57-abeb-22c17d861fc6`: solo consulta.

Herramientas `mcp__claude-artifacts__*` (si no aparecen, buscarlas con `ToolSearch`):

- Las instrucciones del formato se leen una vez por sesión: `describe_type` con el
  slug `bcd2878f-a88d-4094-a616-8e39d8a5fd8a`, y otra vez con `file`
  `artifact-type/reference/format.md`. Mandan sobre esta skill en lo que es formato.
- Se trabaja en el scratchpad, con los ficheros en su ruta del lienzo
  (`project/canvas.json`, `project/<Mesa>.dc.html`), y se suben con `publish_files`,
  `mode: "patch"` y la `base_version` del último resultado. Un envío cada vez.
- El lienzo es compartido con el usuario, que puede mover y editar mesas. **Antes
  de cambiar** `project/canvas.json` o una mesa se vuelve a leer (`read_file`) y se
  conserva todo lo que no se esté cambiando, incluidas sus ediciones a mano.
- Imágenes y fuentes: `upload_asset`, y su `url` (`/_blob/…`) tal cual en el HTML.
- `DesignSync` no sirve para esto: solo sincroniza sistemas de diseño.

Nombres de mesa con prefijo de la funcionalidad (`CoralPueblo.dc.html`): todas las
páginas comparten carpeta. Las mesas con controles llevan `"is_interactive": true`.

## Que se pueda programar

Cada mesa es una pantalla de PSP. Partir de [`plantilla.dc.html`](plantilla.dc.html).

- **Escala.** 480×272 px de PSP dibujados a 2×: mesa de 960×544 y **todas las medidas
  pares**. Para programar se dividen entre dos, sin redondear.
- **Texto.** Las dos fuentes reales del juego, calcadas píxel a píxel. Tres tamaños y
  ninguno más:

  | En el juego | `font-family` | `font-size` y `line-height` |
  |---|---|---|
  | `0.7f` (pequeña) | `WildGraft Small` | 32px |
  | `1.0f` (grande) | `WildGraft Big` | 32px |
  | `2.0f` (doble) | `WildGraft Big` | 64px |

  Con `position: absolute`, `top` = 2 × la `y` de `wg_text_draw`. Sin negrita,
  cursiva ni `letter-spacing` (salvo múltiplos de 2px, que son `wg_text_draw_track`).
- **ASCII.** Sin tildes, eñes ni `¡¿`: la fuente no los tiene y el juego los pliega.
- **Botones.** Iconos de la fuente pequeña: `&#xE001;` ✕ `#8ab0ee`, `&#xE002;` ○
  `#f06a6a`, `&#xE003;` △ `#5ad6a0`, `&#xE004;` □ `#e88ac8`, `&#xE005;` cruceta
  `#ccd4d0` (`E006` vertical, `E007` horizontal). Cada ayuda en pantalla debe
  corresponder a un control que existirá.
- **Color.** La paleta de `src/psp/ui_palette.h`. Un color nuevo se señala al entregar.
- **Nada que el GU no haga.** Rectángulos, bordes rectos, cuadriláteros, degradado
  vertical, transparencia y sprites a escala entera. Sin esquinas redondeadas,
  desenfoques, sombras difusas, `filter` ni imágenes a escala fraccionaria
  (`image-rendering: pixelated` siempre).
- **Mapas.** 32 px de PSP por casilla. Un script genera el PNG a partir de la rejilla:
  **el PNG del mockup es el que irá a `data/niveles/`**. Hasta la aprobación, script,
  rejilla y PNG viven en `input/mock/<funcionalidad>/`; después, el script pasa a
  `tools/`. Máximo 960×544 (`wg_sprite_map`).
- **Personajes.** Celda de 40×52 con figura de 50 px de alto, 4 direcciones y 3
  fotogramas (`data/sprites/`).
- **Bestias.** Renders de `tools/visor.sh`, nunca dibujos: así se ve el modelo real.
- **Casos largos.** Diseñar con el nombre y los tipos más largos del bestiario, la
  lista llena y la lista vacía.

Medir un texto sin abrir nada (píxeles de PSP, con el ancho disponible opcional):

```bash
python3 .claude/skills/disenar-mockup/scripts/game_fonts.py measure "Subterraneo / Depredador" 208
```

Las TTF ya están subidas al lienzo y la plantilla las enlaza. Si cambia
`assets/font.raw`, `assets/font_small.raw` o `s_fontwidth`, se regeneran con
`game_fonts.py build <carpeta>`, se suben y se actualizan las direcciones en la
plantilla.

## Mockups jugables

Un mapa se entiende caminándolo, y un menú, navegándolo. Conviene que el mockup
responda a las flechas y a X / Enter (✕), Z / Escape (○):

- El teclado se escucha en el elemento raíz de la mesa (`tabIndex="0"` y `onKeyDown`),
  no en `window`: el lienzo no admite manejadores globales.
- Además, controles que se puedan pulsar con el ratón.
- Un recorrido que comparte estado (elegir aquí, ver allí) va en **una sola mesa**:
  cada mesa tiene su propio estado. Los momentos sueltos son mesas que la importan con
  `<dc-import>` y una prop que fija el punto de partida.
- `onMouseDown` en la raíz con `preventDefault()` y `focus()`: si el foco se queda en un
  botón que desaparece, el teclado deja de responder.

Antes de publicar, probar en node la clase de la mesa con un `DCLogic` mínimo: recorrer
el camino completo y medir los textos variables más largos. Las coordenadas de puertas y
personajes se comprueban contra la rejilla, no a ojo.

## Entrega a desarrollo

Cuando el usuario aprueba:

1. Leer de nuevo las mesas del lienzo: lo aprobado es lo que hay allí, con sus
   ediciones a mano.
2. Copiarlas a `input/mock/<funcionalidad>/` (ignorado por git).
3. Comentar en la incidencia el enlace y lo acordado: medidas, colores nuevos,
   textos, estados de cada pantalla, controles y datos que faltan en `data/`.
