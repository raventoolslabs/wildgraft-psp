# PLAN.md — WildGraft (hoja de ruta para continuar)

Juego 3D homebrew para **PSP** (C99, toolchain PSPDEV, sceGu/sceGum). RPG de
criaturas por turnos donde se **fusionan dos animales parte a parte**.
Doc de referencia completa del proyecto: **`CLAUDE.md`** (se carga solo en cada
sesión; incluye stack, límites de hardware, reglas de diseño, *gotchas* de render
y la sección "Modelos 3D"). Para modelar bestias: **skill `modelar-bestia`**
(`.claude/skills/modelar-bestia/`).

> Este PLAN.md es para retomar el trabajo desde otra sesión o máquina. Léelo
> junto con `CLAUDE.md`. Lo marcado con `[ ]` está pendiente.
> **Ojo: a fecha de este documento NADA está commiteado** (ver §9).

---

## 1. Estado actual (hecho y verificado en PPSSPP)

- [x] Toolchain PSPDEV en `~/pspdev` (WSL), `PSPDEV`/`PATH` en `~/.bashrc`. `cmake`/`gcc` del host instalados. PPSSPP por Flatpak (`org.ppsspp.PPSSPP`) vía WSLg.
- [x] **Datos**: `data/*.csv` → `assets/data/*.bin` (100 criaturas, 121 ataques = 120 + comodín "Embestida", matriz 15×15, 10 estados, 800 learnset). Conversor `tools/convert_data.py`.
- [x] **Core C99 puro** (`src/core/`): tipos/efectividad, daño, lectores de blobs, **fusión** (`creature.c`), **modelo por partes WGM3** (`mesh.c`), **montaje + pose idle** (`montaje.c`). Tests nativos en verde (`tools/test.sh`: typechart, dataset, combat, fusion, montaje).
- [x] **Capa PSP** (`src/psp/`): `gfx` (luz real, culling, contorno, sombra, texturas T8), `input`, `io`, `log` (DEBUG), `text` (texto + sprites por GU).
- [x] **Escenas** (`src/scene/`): máquina de estados en `main.c` + `app` (contexto, 5 buffers de modelo de 128 KB).
  - [x] **Título**: logo + menú (Laboratorio de ADN / Bestiario / Salir).
  - [x] **Laboratorio de ADN**: donantes A/B, reparto de las 5 partes (cada ranura A o B), vista previa (nombre + tipos), FUSIONAR (X en la fila o START).
  - [x] **Resultado de la fusión** (`result_scene`): la criatura **montada pieza a pieza** con los modelos de cada donante, nombre, tipos, stats, ataques y qué donante aporta cada parte.
  - [x] **Bestiario**: visor de las 100 criaturas (tamaño según `tamano`, zoom con U/D).
- [x] **Fusión** (`src/core/creature.{h,c}`): tipos, stats ponderadas, nombre, learnset por partes + comodín. Verificada contra una referencia Python en las 10.000 parejas.
- [x] **Modelos 3D por partes** (ver §4): **14 bestias modeladas a mano** (ids 1 delfín, 2 orca, 7 águila, 8 halcón, 13 topo, 14 rata topo, 20 oso polar, 21 pingüino, 26 camello, 27 fénec, 38 lobo, 45 tiburón blanco, 54 cobra real, 57 escorpión) y **maniquí procedural** para las otras 86.
- [x] **Render**: luz principal + relleno + ambiente del GU, back-face culling, contorno cel-shading fino (casco invertido, gris muy oscuro), sombra difusa, texturas T8 256×256 con swizzle + CLUT, animación idle.
- [x] **Herramientas**: visor de PC (`tools/visor.sh`), captura en PPSSPP con entrada simulada y medición de modelos (scripts de la skill `modelar-bestia`).

**Controles (teclado-friendly, sin stick):** cruceta + X (seleccionar) + O/△ (volver). START también selecciona en el título y fusiona en el lab. En el bestiario, U/D = zoom.

---

## 2. Cómo trabajar (día a día)

```bash
cd ~/Entorno/wildgraft
psp-cmake -S . -B build && cmake --build build          # EBOOT release
psp-cmake -S . -B build-debug -DDEBUG=ON && cmake --build build-debug   # log en ms0:.../log.txt
bash tools/test.sh                                      # tests nativos (= --target test)
cmake --build build --target data                       # CSV -> .bin y modelos
python3 tools/build_model.py [ids...] [--sin-cache]     # modelos (caché: ~0,1 s; en frío ~90 s)
bash tools/build_images.sh                              # logo.png -> ICON0.PNG + title.raw
bash tools/run.sh --linux                               # desplegar a la memstick del Flatpak y abrir PPSSPP
bash tools/run.sh --linux --no-launch                   # solo compilar + desplegar
bash tools/log.sh --linux                               # log del build DEBUG
```

**Ver modelos sin PSP (visor de PC, imita luz/textura/culling/contorno):**
```bash
tools/visor.sh -o salida.png -g 360 -c 4 45@0 45@-0.7 45@-1.57 45@1.57   # perfil, 3/4, frente, detrás
tools/visor.sh -g 360 -c 4 -r -0.6 27,1,26,1,1 2,20,7,26,27               # fusiones (cab,tor,pat,col,ext)
#  -t <s> pose animada, -z <n> zoom, VISOR_CELDA / -g tamaño de celda
```

**Medir modelos (para juntas sin escalón y colocar ojos):**
```bash
python3 .claude/skills/modelar-bestia/scripts/perfil.py <id> --junta     # torso-cabeza y torso-cola
python3 .claude/skills/modelar-bestia/scripts/perfil.py <id> torso --eje y --en 0.5,0.6
python3 .claude/skills/modelar-bestia/scripts/perfil.py <id> --ojo x,y
python3 .claude/skills/modelar-bestia/scripts/ver_atlas.py <id> atlas.png
```

**Captura en PPSSPP sin interacción** (sustituye temporalmente el arranque en
`main.c` por un bloque C con `WgInput f`, captura el frame con DumpFrames+ffmpeg y
**restaura `main.c` y el EBOOT normal al salir**):
```bash
.claude/skills/modelar-bestia/scripts/captura_ppsspp.sh salida.png \
  'scene_enter(SCENE_BESTIARIO); f.pressed = PSP_CTRL_RIGHT; for (int i = 0; i < 44; i++) scene_update(&f, 0);'
```
(El grab X11 directo no sirve: XWayland rootless. `tools/screenshot.sh` usa x11grab
y no funciona; el método bueno es el script anterior.)

> **Despliegue:** `run.sh` copia `assets/.` → memstick. Los assets nuevos deben ir en `assets/`.

---

## 3. Hito FUSIÓN — HECHO

Decisiones tomadas:
- **Reparto por ranura:** en el lab cada una de las 5 partes se asigna a A o B (por
  defecto A = TORSO/PATAS/COLA, B = CABEZA/EXTRA). El core acepta `donantes[Parte]`
  (sirve para >2 donantes en el futuro).
- **Ranura vacía:** COLA si el donante no tiene cola; EXTRA si su `extra` es "—".
  Su peso pasa al TORSO. TORSO y CABEZA son obligatorios.
- **Nombre:** primera mitad (redondeo arriba, en caracteres UTF-8) de la primera
  palabra del torso + segunda mitad de la de la cabeza (Delfín+Orca → "Delca").
- **Ataques:** de cada ranura, los que el donante aprende cuya `parte` (en
  `ataques.csv`) es esa ranura. Orden por nivel, sin repetidos, máx. 10.
- **Comodín "Embestida"** en `ataques.csv` (id 121, Coloso, Físico, 40). ⚠ Tipo Coloso provisional.

Pendiente:
- [ ] La columna `parte` de `aprendizaje.csv` (Aletas, Alas, Púas…) se ignora.
- [ ] Guardar la fusión (equipo) y nivel/PP: entra con el combate y el guardado.

---

## 4. Hito MODELOS Y RENDER — HECHO

**Formato WGM3** (`src/core/mesh.h`): 5 piezas por modelo (cabeza, torso, UNA
pata, cola, extra), cada una en su espacio local, + 8 anclajes del torso
(cabeza, cola, dorso, lado, pecho, cadera, cadera2, cabeza_top) + `extra_modo`
(dorso/lado/pecho/cabeza, con o sin par). Vértice 20 B (UV16, color, normal8,
pos16), casco del contorno aparte (6 B/vértice), textura T8 256×256 swizzle +
CLUT 256. Unidades normalizadas al torso de cada animal → las piezas de donantes
distintos encajan en proporción.

**Montaje** (`src/core/montaje.c`): cabeza en `ANCLA_CABEZA`, cola en `ANCLA_COLA`,
patas replicadas según la locomoción del donante de PATAS (pares desde `cadera`,
1 par en `cadera2`, corona de 8 tentáculos; 6/8 patas en abanico), extra según
`extra_modo`. Apoya en y=0 y centra. Jerarquía: cabeza/cola/extra cuelgan del
torso; extra de cabeza, de la cabeza. `montaje_pose(t)`: animación idle pura.

**Render** (`src/psp/gfx.c`): escala de mundo en la matriz de VISTA (normales
rígidas), culling `GU_CCW` (reflejadas `GU_CW`), contorno = casco por caras
traseras, sombra = abanico con alfa, luces fijadas antes de cada criatura.

**Generador** (`tools/build_model.py` = descripciones + empaquetado; `tools/modelado.py` = biblioteca):
- Formas SDF (`Elip`, `Cono`, `Caja`, `Lamina` para aletas/orejas/alas, `cadena()`
  para patas/colas/cuellos, `elip_entre()`), unión suave, mallado **Surface Nets en
  banda estrecha** + simplificación **QEM** con densidad uniforme por área y el
  presupuesto como tope (reintento sin reproyección si se atasca).
- Pintura por pieza (`Capa`, `Plano`, `Moteado`, `vientre()`, `lomo()`), oclusión
  ambiental horneada, atlas con cartas UV por eje dominante (±Z compartida en
  cuerpos, una por cara en láminas), dilatación por carta, ojos orientables con
  tesela propia, paleta por median cut.
- Presupuesto (malla principal, tope): torso 500, cabeza 300, patas 400 en total,
  cola 180, extra 150 (100 por lado si es par); contorno ~35 %. Test: 2 animales
  ≤ 5.000 tris, peor fusión ≤ 3.000. Hoy el peor animal y la peor fusión: 2128.
- Caché en `build/modelos_cache/` por hash (código común + descripción + fila CSV)
  y multiproceso.

**Skill `modelar-bestia`** (`.claude/skills/modelar-bestia/`): flujo completo para
modelar o retocar una bestia (ritmo de ~3 vueltas, de barato a caro), referencias
`dsl.md` (API), `realismo.md` (proporciones, masas, color, límites del mallado),
`planes_corporales.md` (**tabla de qué bestia copiar por tipo de cuerpo**),
scripts `perfil.py`, `ver_atlas.py`, `captura_ppsspp.sh`. Casos de prueba en
`evals/` (tiburón, escorpión, lobo, cobra). Resultados de las evaluaciones en
`.claude/skills/modelar-bestia-workspace/` (iteraciones 1-4, páginas
`revision-iteracion-N.html`, `calificar.py`): con skill ≈ misma calidad que sin
ella pero más directa; una bestia nueva cuesta ~6-10 min de agente y ~150-190k
tokens, 3-4 vueltas.

**Límites conocidos (no resueltos):**
- Línea fina de contorno en las juntas entre piezas de ranuras distintas (no se
  funden para poder intercambiarse en fusiones).
- La cola se anima de lado; los cetáceos la moverían arriba/abajo (`montaje_pose`).
- La misma pata se replica delante y detrás.
- Formas < ~0,03 se pierden al mallar (se pintan); los ojos cuestan ~80 tris de la cabeza.
- `perfil.py --junta` es fiable en piezas que continúan el cuerpo; con cuellos que
  suben o cuerpos en S puede dar "sobresale" sin que haya escalón.

---

## 5. Siguiente paso propuesto: modelos 3D de referencia

El usuario puede aportar animales en 3D para basarse en ellos.
- **Formato:** OBJ + MTL + textura PNG/JPG (preferido, se lee con Python puro),
  o glTF 2.0 (`.glb`). STL solo forma. Evitar FBX/.blend/.max (necesitarían Blender/assimp).
- **Preparación:** pose neutra de pie, simétrico, boca cerrada, ≤ ~100k tris,
  licencia propia o CC0/CC-BY, nada de juegos/franquicias. Carpeta sugerida
  `data/referencias/<id>_<nombre>.obj`.
- **Vía recomendada — referencia:** medir proporciones/secciones/silueta y sacar
  colores de la textura; reconstruir con el DSL actual (mantiene presupuestos,
  estilo y compatibilidad de fusiones). Falta: [ ] script en la skill que lea
  OBJ/glTF y compare secciones/silueta con nuestro modelo.
- **Vía alternativa — importación directa:** [ ] conversor OBJ → WGM3 (decimar con
  la QEM existente, hornear textura a T8). Requiere el modelo troceado en las 5
  piezas (una sola pata) y anclajes compatibles; riesgo de choque de estilo.
- Probar primero con 1 bestia ya hecha (para comparar) y 1 nueva.

---

## 6. Roadmap posterior

- [ ] **Modelos**: las 86 bestias restantes por tandas con la skill (cada tipo de
  cuerpo ya tiene una referencia que copiar; ver tabla en `planes_corporales.md`).
- [ ] **Combate por turnos** (`src/core/battle.c`): 4 ataques activos, PP, orden por
  VEL, daño (ya existe `combat.c`), STAB ×1.5, 10 estados con inmunidades, nivel máx 50.
- [ ] **Escena de combate** 3D (dos criaturas montadas, menú de ataques, barras de vida).
- [ ] **Audio** (`sceAudio`): música de título y SFX.
- [ ] **Guardado** en `ms0:/PSP/GAME/wildgraft/` (equipo de criaturas, progreso).
- [ ] **Rendimiento en PSP física** (PPSSPP no mide): objetivo 60 fps / 30 mínimo;
  si hace falta, atlas a VRAM (~600 KB libres) y menos contorno.
- [ ] Animación de cola vertical para cetáceos; patas traseras distintas (corvejón).

---

## 7. Punteros rápidos a ficheros

| Quiero tocar… | Fichero |
|---|---|
| Datos del juego (fuente de verdad) | `data/*.csv` → `tools/convert_data.py` |
| Structs/binarios de datos | `src/core/dataset.{h,c}` |
| Efectividad de tipos / daño | `src/core/typechart.{h,c}`, `src/core/combat.{h,c}` |
| Fusión (lógica) | `src/core/creature.{h,c}` + `tests/test_fusion.c` |
| Formato de modelo | `src/core/mesh.{h,c}` |
| Montaje de piezas y pose idle | `src/core/montaje.{h,c}` + `tests/test_montaje.c` |
| Render 3D / luces / contorno / sombra | `src/psp/gfx.{h,c}` |
| Texto y sprites 2D | `src/psp/text.{h,c}` (fuente `assets/font.raw`) |
| Carga de modelos / helpers / plegado de acentos | `src/scene/app.{h,c}` |
| Escenas | `src/scene/{title,lab,battle,result}_scene.{h,c}` (`battle_scene` = bestiario) |
| Máquina de estados | `src/main.c` |
| Descripción de cada bestia | `tools/build_model.py` (`MODELOS`, `maniqui()`) |
| Mallado, pintura, atlas | `tools/modelado.py` |
| Visor de PC | `tools/visor.{c,sh}` |
| Skill de modelado | `.claude/skills/modelar-bestia/` |

## 8. Recordatorios importantes (ver CLAUDE.md para el detalle)
- Lógica del juego en `src/core` = **C99 puro, sin `sce*`** → testeable en PC.
- GPU: datos **alineados a 16 B** + `dcache writeback`; **sin `malloc` en el bucle**.
- `GU_VERTEX_16BIT` se normaliza (valor/32768); el GE deduce el stride del formato
  (vértice solo-posición = 6 B); `aligned(16)` va en la variable, no en el tipo.
- Escala de mundo en la VISTA; luces con `GU_AMBIENT_AND_DIFFUSE` fijadas antes de
  cada criatura; `sceGuTexScale(1,1)` antes de cada modelo; apagar luz/culling para 2D.
- Overlay/UI: texto por GU (`text.c`), nunca `pspDebugScreen`.
- Nada de nombres/criaturas de otras franquicias: **todo original**.

---

## 9. Estado del repositorio y traspaso

- Repo: `origin = https://github.com/raventoolslabs/wildgraft-psp`, rama `main`, un
  único commit inicial. **Todo el trabajo descrito está sin commitear** (ficheros
  sin seguimiento: `src/`, `tools/`, `tests/`, `data/`, `assets/`, `CMakeLists.txt`,
  `CLAUDE.md`, `PLAN.md`, `.claude/`…; `README.md` modificado).
- Para seguir en otra máquina/sesión hay que **commitear y hacer push** primero.
- `.gitignore` está vacío: conviene ignorar `build/` (80 MB), `build-debug/` y,
  según se quiera, `.claude/skills/modelar-bestia-workspace/` (15 MB de
  resultados de evaluación). `assets/` (9 MB, generado) puede regenerarse con
  `cmake --build build --target data`, pero versionarlo evita depender del
  generador (~90 s en frío).
- Lo que vive en `/tmp` (copias de evaluación, capturas) **no persiste**.
- En una sesión nueva: `psp-cmake -S . -B build` (configurar), y para PPSSPP por
  Flatpak `-DEMU=linux` o `tools/run.sh --linux`.
