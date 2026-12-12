---
name: interfaz-psp
description: Diseña, crea o retoca pantallas y elementos de interfaz 2D de WildGraft (PSP) — menús, paneles, cabeceras, listas, fichas, barras de ayuda de botones, textos y su maquetación a 480x272 — con el tema visual del juego (paleta, paneles, pasadas 2D/3D) y las reglas de texto que funcionan en hardware real. Úsala siempre que el usuario pida una pantalla o escena nueva (combate, guardado, opciones, inventario...), cambiar el aspecto, colores o distribución de una existente, añadir o arreglar textos, ayudas de controles o iconos de botones, o cuando algo de la UI "se corta", "se ve mal en la PSP" o no coincide con lo que se ve en PPSSPP.
---

# Interfaz de WildGraft (PSP)

**Pantalla nueva o rediseño:** antes de escribir C hace falta un mockup aprobado en
Claude Design (skill `disenar-mockup`). Esta skill cubre el paso siguiente, programarlo,
y los arreglos menores.

La UI se dibuja entera con el GU en modo 2D (`GU_TRANSFORM_2D`): sprites de
fuente (`src/psp/text.c`) y rellenos de color (`src/psp/ui.c`). No hay motor
de UI ni fuentes TTF: todo son primitivas a coordenadas de pantalla
**480×272** y color `0xAABBGGRR`.

Escenas de referencia (cópiales el estilo): `src/scene/title_scene.c` (menú),
`src/scene/lab_scene.c` (paneles + 3D en cajas + barra de ayuda),
`src/scene/result_scene.c` (ficha con columnas).

## 1. La regla de oro del texto: escalas ENTERAS

El GU muestrea la fuente con NEAREST y la PSP pinta a 480×272 nativos.
**Una escala no entera se come filas o columnas del glifo**: a 0,7 / 0,85 el
trazo horizontal de 1 px desaparece (la T sale como I, la R como K, el texto
parece "cortado por arriba/abajo"). **PPSSPP no lo enseña** porque renderiza a
resolución interna 2×+; por eso hay que verificar a 1× (sección 6).

`wg_text_draw_scaled` ya cuantiza la escala que le pases:

| escala pedida | qué dibuja | mayúsculas (desde la `y` dada) | avance aprox. |
|---|---|---|---|
| `< 0.95` (usa `0.7f`) | fuente pequeña 5×7 nativa (`assets/font_small.raw`) a 1:1 | filas y+2 … y+8 (7 px), descendentes hasta y+10 | 6 px (proporcional) |
| `1.0f` | fuente grande (`assets/font.raw`) ×1 | y+3 … y+11 (9 px) | 10 px mayús., 8 minús. |
| `2.0f` | fuente grande ×2 | y+6 … y+23 (18 px) | 20 px |

Escribe el valor que quieras de verdad (`0.7f`, `1.0f`, `2.0f`), no 0,85 o 1,2:
el código debe decir lo que sale en pantalla.

- **Que quepa:** `wg_text_fit(str, ancho, maxsc)` devuelve la mayor escala nítida
  (2 → 1 → pequeña) con la que cabe. Patrón para nombres de longitud variable.
  Mide siempre con `wg_text_width(str, escala)` (la misma cuantización).
- **Compactar sin deformar:** `wg_text_draw_track(x, y, c, s, 1.0f, -1)` quita 1 px
  entre letras (la grande deja ~3 px entre mayúsculas). Así cabe el menú del título.
- **Centrar en vertical:** usa las filas de mayúsculas de la tabla, no el alto de
  la celda. Ej.: texto grande centrado en una barra de 22 px que empieza en `by`
  → `y = by + 11 - 4 - 3` (centro − media altura − desfase).
- **Alinear texto pequeño con grande** en la misma línea: misma línea base →
  `y_pequeña = y_grande + 3` (base grande y+11, base pequeña y+8).
- **Columnas:** las dos fuentes son proporcionales; nunca alinees con espacios
  (`%-6s`). Dibuja cada columna en su x.
- **Acentos y ñ:** las fuentes son ASCII. Pasa los textos de datos por
  `wg_ascii_fold()` antes de dibujar. Un carácter fuera de rango sale como un
  recuadro (glifo 0).
- **Glifos nuevos en la pequeña:** se diseñan a mano en `tools/build_font.py`
  (diccionario `G`, 7 filas hasta la base + 2 de descendente). Regenera con
  `python3 tools/build_font.py --ver "TEXTO"` (vista ASCII) y comprueba.

## 2. Botones y ayuda de controles

- Usa **`wg_ui_pista(&x, y, WG_BOTON_*, "Texto", color, escala)`** para cada pista:
  dibuja el icono centrado en la altura de las mayúsculas y avanza `x`.
  Iconos: `CRUZ` ✕ azul, `CIRCULO` ○ rojo, `TRIANGULO` △ verde, `CUADRADO` □ rosa,
  `CRUCETA` (gris), `CRUCETA_V` (resalta ↑↓), `CRUCETA_H` (resalta ←→),
  `START`/`SELECT` (pastilla con texto). Si arriba/abajo y izquierda/derecha
  hacen cosas distintas, usa una pista para cada eje (`CRUCETA_V` "Navegar",
  `CRUCETA_H` "Cambiar"), no una cruceta genérica.
- Los iconos son **pixel art 9×9 dentro de la fuente pequeña** (códigos 1–7,
  `WG_GLIFO_*` en `text.h`, diseñados en `ICONOS` de `tools/build_font.py`).
  No los dibujes con líneas ni polígonos: a 9 px rasterizados no se reconocen.
  Nunca escribas "X", "O", "T" o "+" como sustituto de un botón.
- **La ayuda debe decir exactamente lo que hace `*_update()`** de esa escena.
  Al cambiar un control, cambia su pista en el mismo commit. No anuncies
  funciones que no existen.
- Convenciones del juego: ✕ confirmar/entrar (menús), ○ volver, START acción
  principal de la pantalla (Fusionar), cruceta ↑↓ navegar y ←→ cambiar el valor
  de la fila. No dupliques en ✕ lo que ya hace ←→ (en el lab ✕ no hace nada). △ y □ quedan libres para
  funciones nuevas (no los uses como "volver" de reserva).
- Barra de ayuda estándar: franja inferior `y = 246..272`, fondo `0xf0060b0f`,
  línea superior `0x333cf0c8`, texto grande a `y = 252` en `WG_COL_APAGADO`,
  empezando en x≈10, 12 px entre pistas (lo pone `wg_ui_pista`).

## 3. Paleta y estilo

Colores en `src/psp/ui_palette.h` (añade ahí los nuevos, con su hex de
referencia en comentario; no metas literales sueltos si se repiten):

- Fondo: `WG_COL_FONDO` / `WG_COL_FONDO2` + rejilla sutil cada 16 px (`0x0dc4d45f`).
- Acento/selección: `WG_COL_LIMA` (barra de selección, borde del foco, títulos).
  Texto sobre lima: `WG_COL_FONDO`.
- Cabeceras de sección: `WG_COL_TEAL`, en fuente pequeña y MAYÚSCULAS.
- Texto: `WG_COL_TEXTO` (principal) > `WG_COL_APAGADO` (secundario) > `WG_COL_TENUE` (metadatos, ids).
- Donante A `WG_COL_CIAN`, donante B `WG_COL_NARANJA`; `WG_COL_CALIDO` tipos/habilidad; `WG_COL_SALMON` ataques.
- Paneles: relleno opaco `0xff0c1218`, borde 1 px `0x40b4b89f`; con foco, tinte
  `0x1a3cf0c8` + borde 2 px lima (`panel()` en `lab_scene.c`).
- Cabecera de pantalla: franja `y = 0..22` (`0xf0060b0f`), rombo lima + título en
  fuente grande lima a `y = 3`; dato auxiliar a la derecha en pequeña teal a `y = 6`.
- Jerarquía de tamaños: título de pantalla ×1 con aire o ×2 si es el
  protagonista (nombre de la criatura), etiquetas ×1, metadatos en pequeña.
  No más de tres tamaños por pantalla.

## 4. Composición con 3D

Orden por frame (ver `lab_scene_render`):
1. **Pase 2D de fondo** (`wg_text_begin()`): fondo, rejilla, interiores de las cajas 3D.
2. **Pase 3D** (`wg_gfx_resume_3d()`, cámara por caja con `wg_gfx_camera_caja`),
   luego `wg_gfx_scissor_full()`.
3. **Pase 2D de UI opaca** encima (`wg_text_begin()` otra vez): paneles con
   marco opaco alrededor del hueco 3D (`marco_hueco`) para tapar desbordes.

`wg_text_begin()` desactiva profundidad, luz y culling: llámalo siempre antes
de 2D tras haber dibujado 3D. El texto de `ui.c` reactiva la textura solo.

## 5. Maquetación a 480×272

- Márgenes de pantalla ≥ 6 px; deja ≥ 3 px entre texto y borde de su caja.
- Rejilla mental de 16 px; alturas de fila de lista: 13 px (pequeña), 18–20 px (grande).
- Calcula el ancho del texto más largo posible (nombres de 100 animales, tipos
  como "Subterraneo/Depredador") y decide antes: `wg_text_fit`, partir en dos
  líneas o abreviar. Nada se sale de su caja.
- Recursos: sin `malloc` en el bucle; texturas nuevas potencia de 2, ≤ 512, y
  cuidado con los 2 MB de VRAM (ver `CLAUDE.md`).

## 6. Verificación (obligatoria antes de dar por buena una pantalla)

1. `cmake --build build` sin avisos y `cmake --build build --target test`.
2. Captura a **resolución 1×** (lo que ve la PSP):
   ```bash
   .claude/skills/interfaz-psp/scripts/captura_ui.sh /ruta/salida.png 'scene_enter(SCENE_LAB);'
   ```
   El bloque C es el mismo que en `modelar-bestia/scripts/captura_ppsspp.sh`
   (simula pulsaciones con `f.pressed = PSP_CTRL_...; scene_update(&f, 0);`).
   Para inspeccionar de cerca, recorta y amplía con ffmpeg:
   `ffmpeg -i in.png -vf "crop=iw*0.5:ih*0.15:0:ih*0.85,scale=iw*2:ih*2:flags=neighbor" zoom.png`.
   Avisa al usuario de que no toque la ventana del emulador durante la captura.
3. Repasa en la captura:
   - [ ] Ninguna letra con filas o columnas perdidas (T, E, R, B, = son los chivatos).
   - [ ] Ningún texto se sale de su caja ni pisa bordes.
   - [ ] Las pistas muestran iconos reales y coinciden con el código de `update`.
   - [ ] Selección/foco visible en lima; jerarquía de colores respetada.
   - [ ] Probados los casos largos (nombre y tipos más largos del bestiario).
4. Si el usuario tiene la PSP real a mano, `tools/dist.sh` monta la carpeta para copiarla.
