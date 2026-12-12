# PLAN.md — WildGraft (hoja de ruta para continuar)

Juego 3D homebrew para **PSP** (C99, toolchain PSPDEV, sceGu/sceGum). RPG de
criaturas por turnos donde se **fusionan dos animales parte a parte**.
Doc de referencia completa del proyecto: **`CLAUDE.md`** (se carga solo en cada
sesión; incluye stack, límites de hardware, reglas de diseño, *gotchas* de render
y la sección "Modelos 3D"). Para modelar bestias: **skill `modelar-bestia`**
(`.claude/skills/modelar-bestia/`).

> Este PLAN.md es para retomar el trabajo desde otra sesión o máquina. Léelo
> junto con `CLAUDE.md`. Lo marcado con `[ ]` está pendiente.
> Todo el trabajo está en la rama `claude/fusion-modelos-3d` (ver §9).

---

## 1. Estado actual (hecho y verificado en PPSSPP)

- [x] Toolchain PSPDEV en `~/pspdev` (WSL), `PSPDEV`/`PATH` en `~/.bashrc`. `cmake`/`gcc` del host instalados. PPSSPP por Flatpak (`org.ppsspp.PPSSPP`) vía WSLg.
- [x] **Datos**: `data/*.csv` → `assets/data/*.bin` (100 criaturas, 121 ataques = 120 + comodín "Embestida", matriz 15×15, 10 estados, 800 learnset). Conversor `tools/convert_data.py`.
- [x] **Core C99 puro** (`src/core/`): tipos/efectividad, daño, lectores de blobs, **fusión** (`creature.c`), **modelo por partes WGM3** (`mesh.c`), **montaje + pose idle** (`montaje.c`). Tests nativos en verde (`tools/test.sh`: typechart, dataset, combat, fusion, montaje).
- [x] **Capa PSP** (`src/psp/`): `gfx` (luz real, culling, contorno, sombra, texturas T8), `input`, `io`, `log` (DEBUG), `text` (texto + sprites por GU).
- [x] **Escenas** (`src/scene/`): máquina de estados en `main.c` + `app` (contexto, 5 buffers de modelo de 128 KB).
  - [x] **Título**: logo + menú (Iniciar / Cargar partida / Telar / Bestiario / Salir).
  - [x] **Isla Coral y primera fusión** (`town_scene`, `first_fusion_scene`): pueblo e interior del Telar explorables, vecinos con diálogo y primera creación con las 5 especies iniciales.
  - [x] **Telar** (antes Laboratorio de ADN): donantes A/B, reparto de las 5 partes (cada ranura A o B), vista previa (nombre + tipos), FUSIONAR (X en la fila o START).
  - [x] **Resultado de la fusión** (`result_scene`): la criatura **montada pieza a pieza** con los modelos de cada donante, nombre, tipos, stats, ataques y qué donante aporta cada parte.
  - [x] **Bestiario**: visor de las 100 criaturas (tamaño según `tamano`, zoom con U/D).
- [x] **Fusión** (`src/core/creature.{h,c}`): tipos, stats ponderadas, nombre, learnset por partes + comodín. Verificada contra una referencia Python en las 10.000 parejas.
- [x] **Modelos 3D por partes** (ver §4): los **20 animales del bestiario activo modelados a mano** (1 león, 2 águila real, 3 cobra real, 4 delfín, 5 tortuga caimán, 6 rata topo, 7 ajolote, 8 armadillo, 9 zorro ártico, 10 abeja, 11 halcón, 12 topo, 13 fénec, 14 nutria, 15 cuervo, 16 pez piedra, 17 liebre, 18 escorpión, 19 pingüino, 20 lobo). Orca, oso polar, camello, tigre y tiburón blanco quedan en `tools/descartados/modelos.py`; el **maniquí procedural** sirve para cualquier animal sin modelo. El **tigre (#40)** se reconstruyó en el DSL a partir de su referencia GLB (`input/3d/tigre`) con `tools/referencia.py`: felino copiando `lobo`, rayas negras verticales sobre naranja, vientre crema, cola anillada; 1380 tris.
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
- **EXTRA = Alas o Pinzas** (WGPSP-1); el resto de rasgos va en `rasgo` y en su
  ranura. Marino lo da la cola de aletas y Aéreo las alas: tipo1 = primer tipo del
  torso que no dependa de una parte ajena, tipo2 = rasgo heredado o tipo de la cabeza.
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

## 5. Modelos 3D de referencia — HERRAMIENTA HECHA

El usuario puede aportar animales en 3D (o fotos) para basarse en ellos. **Modo
híbrido**: no hace falta un modelo por bestia; con fotos ortográficas + el plan
corporal a copiar basta para la mayoría (así se hicieron las 14 a mano). Reserva
el modelo 3D para cuerpos raros, siluetas difíciles o para recortar iteración.

- **Formato:** OBJ o **glTF 2.0 (`.glb`/`.gltf`)** + texturas (se leen con Python
  puro + ffmpeg); evitar FBX/.blend. Carpeta `input/3d/<nombre>/` (ignorada por
  git; son pesados — el normal map de la cobra solo son 9,5 MB).
- [x] **`tools/referencia.py`** (vía recomendada — **reconstruir, no importar**):
  lee OBJ y GLB/glTF (en GLB aplica transformaciones de nodos y extrae la BaseColor
  embebida), normaliza ejes/escala, mide proporciones y **secciones en las mismas
  columnas que `perfil.py`** (unidades = longitud total), separa los ojos, y extrae
  la **paleta de la piel muestreando la BaseColor solo por las UV del cuerpo**;
  `--silueta` saca un PNG para superponer con el visor a `-r 0`.
  Documentado en `.claude/skills/modelar-bestia/references/referencias.md` y paso
  0 de `SKILL.md`.
- **Límites (importante):** la PSP descarta casi todo (sin normal mapping; ~3.000
  tris por fusión; T8 256 colores). De una referencia solo aprovechas silueta,
  proporciones, pose, 3 valores de color y rasgos-firma. En cuerpos enroscados las
  secciones por eje global solo valen en tramos rectos (fíate de proporciones +
  paleta + silueta). La paleta de un albedo PBR puede salir demasiado oscura: es
  una medida, no un mandato.
- **Piloto cobra (hecho):** `input/3d/cobra`. La herramienta confirmó cuerpo muy
  fino, tercio delantero alzado ~0,30 de la longitud y ojo ≈0,026. Hallazgos: su
  detalle de escamas vive en un normal map (invisible en PSP), su BaseColor es muy
  oscura (peor a 150 px que nuestro oliva/crema) y está casi tendida, no en pose
  de amenaza. Conclusión: `cobra_real` (id 54) ya está en su techo de PSP y **no
  se cambió**; un retoque de moteado/tono se probó y se revirtió por no leerse a
  150 px. El valor del flujo está en las 86 bestias que siguen siendo maniquí.
- **No objetivo — importación directa OBJ → WGM3:** descartada. Una malla entera no
  se trocea en las 5 piezas intercambiables de las fusiones (núcleo del juego) y
  chocaría de estilo.

---

## 6. Roadmap posterior

- [ ] **Modelos**: las 85 bestias restantes por tandas con la skill (cada tipo de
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
| Medir un modelo/foto de referencia | `tools/referencia.py` (+ `references/referencias.md`) |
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

- Repo: `origin = https://github.com/raventoolslabs/wildgraft-psp`. Todo el trabajo
  está en la rama **`claude/fusion-modelos-3d`** (commit sobre el inicial de
  `main`; `main` no se ha tocado). Para seguir:
  `git clone https://github.com/raventoolslabs/wildgraft-psp && git checkout claude/fusion-modelos-3d`
  (o abrir un PR hacia `main` y fusionarlo).
- `.gitignore`: excluye `build/`, `build-debug/`, los resultados de evaluación de
  la skill (`.claude/skills/modelar-bestia-workspace/`) y ficheros locales de
  Claude Code. `assets/` (generado, ~9 MB) **sí** está versionado para no depender
  del generador (~90 s en frío); se regenera con `cmake --build build --target data`.
- Lo que vivía en `/tmp` (copias de evaluación, capturas) no se ha guardado.
- En una máquina nueva: instalar PSPDEV (ver `CLAUDE.md`), `psp-cmake -S . -B build`,
  `bash tools/test.sh`; para PPSSPP por Flatpak, `tools/run.sh --linux`.
