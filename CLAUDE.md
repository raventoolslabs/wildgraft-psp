# CLAUDE.md

Juego homebrew 3D para **PSP** (Sony PlayStation Portable), escrito en **C99**.
RPG de criaturas por turnos donde se fusionan dos animales reales parte a parte
(cabeza, torso, patas, cola, extra).
Nombre provisional del juego: **`wildgraft`** (se usa en el título del EBOOT y en la
ruta `ms0:/PSP/GAME/wildgraft/`). Si se decide otro, hay que cambiarlo en
`CMakeLists.txt` (TITLE), en `WG_BASE` de `src/psp/io.h` y en `tools/*.sh`.

> **Estado actual:** arranca en PPSSPP con **pantalla de título** (logo + menú:
> Iniciar partida / Telar / Bestiario / Salir), un **Telar** (el laboratorio de ADN) donde se
> eligen dos donantes A/B y se reparte cada una de las 5 partes entre ellos, una
> escena de **resultado de la fusión** (modelo placeholder, tipos, stats, ataques)
> y un **Bestiario** navegable. Todo con texto por GU y controles de teclado
> (cruceta + X/O/START). La lógica de tipos/daño/fusión está en `src/core` y
> testeada en PC. **Comienzo de partida:** «Iniciar partida» elige protagonista
> (Gina/Brian) y lleva a **Isla Coral**, un pueblo explorable; en su Telar, el doctor
> Nakayama deja tejer la primera fusión con las 5 especies iniciales. De ahí se sale al
> **primer nivel, «Reserva Norte»**: se entra por un interior con un guía y hay 10 doctores del Telar, 6 de paso obligado y 4
> esquivables.
> La VIDA no vuelve sola (se cura en la cápsula del Telar), se llega al nivel 5 por
> experiencia (4 si se esquiva a los optativos) y al salir, en la taquilla, espera el rival. Se puede volver atrás en
> cualquier momento. Con autoguardado y «Cargar partida».

## Stack (obligatorio)

- **Toolchain:** PSPDEV (https://github.com/pspdev/pspdev) con psp-gcc y el PSPSDK. Nunca el SDK oficial de Sony.
- **Compilación:** CMake con `psp-cmake`. Salida: `EBOOT.PBP`.
- **Gráficos:** `sceGu` + `sceGum` (pipeline fijo, sin shaders). Prohibido OpenGL, PSPGL, SDL para render o motores externos.
- **Entrada:** `sceCtrl`. **Audio:** `sceAudio`, música en streaming y efectos en RAM (`src/psp/audio.c`). **Ficheros:** `sceIo`/stdio en `ms0:/PSP/GAME/wildgraft/`.
- **Otras libs del PSPSDK:** pspkernel, pspdisplay, psprtc, psppower, pspdebug (solo depuración).
- **Herramientas de PC:** Python 3 en `tools/` (conversores de datos y assets), solo con la biblioteca estándar; el sonido (`build_music.py`, `music_*.py` y `sound_effects.py`) es la excepción (numpy y scipy).
- **Tests:** gcc nativo, sin PSPSDK. La lógica del juego (`src/core/`) vive separada del código específico de PSP (`src/psp/`).

## Entorno: Windows + WSL2 (Debian/Ubuntu)

- Todo se compila dentro de WSL. El proyecto está en el sistema de archivos de Linux, **nunca en /mnt/c** (compila muchísimo más lento). Si detectas /mnt/c, avisa.
- PSPDEV instalado en `~/pspdev`, con `PSPDEV` y `PATH` en `~/.bashrc`. Toolchain preempaquetado desde los *releases* de pspdev (`pspdev-debian-latest.tar.gz`).
- **Pruebas en PPSSPP** vía `tools/run.sh`:
  - Por defecto, **PPSSPP de Windows**: ruta en `PPSSPP_EXE` (defecto `/mnt/c/Program Files/PPSSPP/PPSSPPWindows64.exe`), EBOOT pasado con `wslpath -w`. Memstick en `Documentos/PPSSPP/memstick`.
  - Alternativa `--linux`: **PPSSPPSDL** nativo o el **Flatpak** `org.ppsspp.PPSSPP` (en este entorno se usa el Flatpak, abre vía WSLg). Memstick en `~/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP` (Flatpak) o `~/.config/ppsspp/PSP` (nativo). Config CMake: `-DEMU=linux`.
- **Captura para verificar el render** sin ventana: `tools/screenshot.sh` (activa el volcado de frames de PPSSPP y extrae un frame con ffmpeg). PPSSPP no mide rendimiento real.
- **PSP real** (con CFW), conectada por USB a Windows:
  - **Copiar y probar:** en la PSP, Ajustes > Conexión USB; `tools/run.sh --psp` copia EBOOT y assets a la Memory Stick (la detecta, o `PSP_DRIVE=E:`), y `tools/log.sh --psp` muestra su `log.txt` (build `-DDEBUG=ON`). Es lo único que mide el rendimiento real.
  - **PSPLink** (`tools/psplink.sh`): `install` (una vez, en modo USB), luego abrir PSPLink en la PSP → `attach` (usbipd-win pasa el USB a WSL y, con `--auto-attach` en segundo plano, lo recupera cuando PSPLink se reinicia al salir del juego) → `host` (build PRX en `build-psplink/` con `WG_BASE_DIR=host0:`; los datos, `saves.bin` y `log.txt` van en `build-psplink/host`) → en otra terminal `shell` y `./WildGraft.prx`. `host` y `shell` compilan y sincronizan `host0:` al arrancar; con pspsh ya abierto, `sync` en otra terminal y relanzar. Log en vivo en pspsh (`wg_log` también escribe a stdout); `debug ./WildGraft.prx` + `tools/psplink.sh gdb` para psp-gdb. Si el juego se cuelga ~4 s, el vigilante (`src/psp/watchdog.c`, solo DEBUG) deja dónde en `hang.txt` y la display list en `hang_list.bin`, junto a `log.txt`.

## Comandos del día a día

```bash
psp-cmake -S . -B build               # configurar (una vez)
cmake --build build                   # compilar EBOOT.PBP
cmake --build build --target run      # compilar y abrir en PPSSPP (tools/run.sh)
cmake --build build --target test     # tests de lógica en PC (gcc nativo)
cmake --build build --target data     # regenerar assets desde los CSV
cmake --build build --target music    # regenerar la música y los efectos (~1 min; numpy y scipy)
tools/log.sh                          # ver log.txt del juego (solo builds -DDEBUG=ON)
tools/run.sh --psp                    # copiar el juego a la PSP real (modo USB)
tools/psplink.sh host                 # PSPLink: servir el juego por USB a la PSP
tools/psplink.sh sync                 # PSPLink: recompilar y actualizar el juego sin cerrar nada
```

Build de depuración (log a `ms0:.../log.txt`): `psp-cmake -S . -B build -DDEBUG=ON`.
Después de cada cambio: compila, pasa los tests y, si toca algo visible, lanza `run`
(o `tools/screenshot.sh` para una captura).

## Límites del hardware (respetar siempre)

- CPU MIPS Allegrex, 333 MHz máx.: `scePowerSetClockFrequency(333, 333, 166)`.
- RAM: cuenta con **24 MB libres** (PSP 1000). No asumas los 64 MB de los modelos 2000/3000.
- VRAM: **2 MB** para framebuffer doble 480×272, depth buffer y texturas.
- Texturas en potencias de 2, máx. 512×512, preferiblemente con paleta de 4/8 bits y swizzle.
- Vértices compactos (`int16`/`int8` mejor que `float`). Máx. ~5.000 triángulos por frame; 3.000 en el simulador de fusión.
  - Nota: `GU_VERTEX_16BIT` se **normaliza** a [-1,1) por hardware (valor/32768); la escala a mundo se aplica en la matriz de modelo (ver `src/psp/gfx.c`).
- Todo lo que lea la GPU alineado a **16 bytes**, y `sceKernelDcacheWritebackRange` (o `...All`) antes de enviarlo.
- Sin `malloc` en el bucle principal: reservar al arrancar.
- Objetivo: 60 fps, mínimo 30 estables en hardware real. **PPSSPP no sirve para medir rendimiento.**

## Gotchas de render PSP (ya resueltos, no repetir)

- `GU_VERTEX_16BIT` se **normaliza** a [-1,1) (valor/32768); la escala a mundo va en la matriz de modelo, no dividas tú otra vez.
- `__attribute__((aligned(16)))` sobre un **struct de vértice** infla su `sizeof` (p.ej. 12→16) y descoloca el stride que lee la GPU. Alinea la **variable/array**, no el tipo.
- El GU **descarta triángulos con vértices detrás del near-plane** (no recorta): no uses polígonos enormes (suelo) que crucen la cámara; tesela o acótalos.
- Overlay de texto: usar **GU (sprites texturizados, `src/psp/text.c`)**, no `pspDebugScreen` (escritura por CPU que PPSSPP buffered no compone).
- Texto **solo a escala entera**: con NEAREST a 480×272 nativos, escalar la fuente a 0,7/0,85 se salta filas (la T se ve como I). PPSSPP lo oculta por su resolución interna (para verlo: `InternalResolution = 1`). `wg_text_draw_scaled` cuantiza: < 0,95 → fuente pequeña 5×7 (`assets/font_small.raw`, de `tools/build_font.py`) a 1:1; si no, la grande ×1/×2. Iconos de botones (✕○△□, cruceta, START): pixel art en la fuente pequeña, vía `wg_ui_boton`/`wg_ui_pista` (`src/psp/ui.c`). Reglas completas de UI y verificación a 1×: skill `.claude/skills/interfaz-psp/`.
- Lo que la CPU escribe **sin caché** (la display list) o recibe por DMA va alineado a **64 bytes** y en líneas completas: si comparte línea de caché con otra variable, al volcarse la línea lo pisa. Solo falla en la consola real, de forma intermitente; PPSSPP no emula la caché.
- El GE deduce el **stride del formato**: un vértice solo-posición `GU_VERTEX_16BIT` mide **6 B** (sin relleno). Los structs de vértice deben coincidir exactamente (static asserts en `mesh.h`).
- La escala de mundo va en la **matriz de VISTA** (`V·S(σ)`), no en la de modelo: así las normales no dependen de que el GE las renormalice. La de modelo queda rígida (ver `matrices_pieza` en `gfx.c`).
- Luces: `sceGuLight(..., GU_AMBIENT_AND_DIFFUSE, ...)` + `sceGuEnable(GU_LIGHT0)` + `sceGuColorMaterial(GU_AMBIENT|GU_DIFFUSE)`; se fijan antes de cada criatura porque `sceGuColor` (contorno) pisa el material. Apagar `GU_LIGHTING`/`GU_CULL_FACE` para suelo, sombra y texto.
- Texturas del modelo con UV de 16 bits (normalizadas): poner `sceGuTexScale(1,1)`/`TexOffset(0,0)` antes (el texto los deja cambiados).
- Verificar render sin ventana: `tools/screenshot.sh` o el volcado de frames de PPSSPP (`DumpFrames`), extrayendo un frame con ffmpeg. El grab X11 directo no sirve (XWayland rootless).

## Estructura (real)

```
CMakeLists.txt        targets: (defecto EBOOT), run, test, data
src/
  main.c              entry PSP: kernel, callbacks, 333 MHz, carga datos, bucle
  core/               LÓGICA C99 PURA (sin PSPSDK) -> testeable en PC
    gametypes.h  dataset.{c,h}  typechart.{c,h}  combat.{c,h}  creature.{c,h} (fusión)
    level_map.{c,h} (mapa, visión de rivales)  town.{c,h} (zonas con vecinos y diálogos, pasos entre zonas)  progress.{c,h} (partida: experiencia, VIDA, PP, ataques, vencidos)
    battle.{c,h} (turnos, estados, eventos)  rng.{c,h} (xorshift32)  saves.{c,h} (creaciones)
    adpcm.{c,h} (música: formato y decodificador)  sfx.{c,h} (efectos: formato)
    mesh.{c,h} (modelo por partes WGM2)  montaje.{c,h} (ensambla piezas de varios donantes)
  psp/                SOLO PSP: gfx (sceGu/sceGum + suelo), input (sceCtrl), audio (música y efectos, sceAudio), io, log, text (texto/sprites por GU), sprite (mapas y personajes T8)
  scene/              app (contexto+máquina de estados), title_scene, lab_scene, result_scene, battle_scene (bestiario),
                      hero_select_scene (protagonista), town_scene (Isla Coral, el interior del Telar y la entrada y la taquilla de la reserva),
                      first_fusion_scene (primera fusión), level_scene (mapa explorable), combat_scene (combate y aprender ataques)
                      compartido: walker (andar, cámara, personajes), explore_ui (rótulos, diálogos, pausa),
                      name_input (teclado de nombre)
                      (tema visual y reglas de texto/botones: skill .claude/skills/interfaz-psp/)
tools/
  convert_data.py     CSV -> assets/data/*.bin (bestiario, ataques, tipos, estados, aprendizaje)
  build_model.py      modelos por partes -> assets/models/<id>.bin (a mano en MODELOS + maniquí procedural)
  descartados/        modelos a mano de animales apartados del bestiario (no se generan)
  build_level.py      mapa y sprites PNG -> assets/levels/<nivel>.raw, sprites.raw, portraits.raw, npcs.raw, doctors.raw y starters.raw (T8)
  draw_levels.py      dibuja los PNG de Isla Coral y el Telar, y las 5 especies de las cápsulas
  draw_tickets.py     dibuja los PNG de la entrada y la taquilla de la reserva
  draw_sceneries.py   dibuja los 8 escenarios de combate (data/escenarios/<id>.png)
  draw_doctors.py     sprites de los 10 doctores (5 diseños x 2), la taquillera y el guía
  draw_npcs.py        sprites de los vecinos a partir de los de los protagonistas
  modelado.py         biblioteca: SDF, Surface Nets, QEM, tubos, láminas, atlas de textura
  visor.c  visor.sh   visor de modelos en PC (hoja de contactos PNG)
  build_music.py      genera assets/music/<pista>.bin y assets/sfx/<efecto>.bin; music_lib.py (síntesis y formato),
                      un music_<pista>.py por tema y sound_effects.py (los efectos)
  build_images.sh     logo.png -> ICON0.PNG + title.raw (ffmpeg)
  run.sh  log.sh  test.sh  screenshot.sh  psplink.sh  psp_lib.sh (PSP real por USB)
data/                 CSV de diseño (FUENTE DE VERDAD) + logo.png
  niveles/  sprites/  portraits/  mapa, rejilla y rivales de cada nivel; frames y retratos de los personajes
  escenarios/         fondos de combate (generados por draw_sceneries.py, van en el repo)
assets/data/          *.bin generados (no editar a mano)
assets/models/        modelos .bin generados
assets/music/         música en IMA ADPCM (generada, va en el repo)
assets/sfx/           efectos en PCM mono (generados, van en el repo)
assets/font.raw       textura de fuente 256x128 RGBA8888 (texto por GU)
assets/font_small.raw fuente pequeña 5x7 nativa (generada por tools/build_font.py)
assets/title.raw      logo del título 256x256 RGBA8888 (desde data/logo.png)
assets/scenery/       escenarios de combate: CLUT + T8 512x256 con swizzle (build_level.py)
assets/ICON0.PNG      icono del EBOOT (generado desde data/logo.png)
tests/                tests de lógica (gcc nativo)
```

> Divergencias respecto a un diseño previo: los CSV están en `data/` (no en
> `assets/data/`); el conversor es `convert_data.py` y emite **un .bin por tabla**
> (no un único `data.bin` ni `src/data_ids.h`); el formato de modelo artístico
> (`obj2psp.py`) aún no existe (hay un generador de placeholders). Si se prefiere el
> esquema `data.bin` + `data_ids.h`, es un cambio pendiente.

## Modelos 3D (por partes, formato WGM3)

- **Descripción** (`tools/build_model.py`, biblioteca en `tools/modelado.py`): cada animal por ranuras `torso`, `cabeza`, `pata` (UNA, en local: origen = cadera, hacia +Z), `cola`, `extra`, más `anclas`, `extra_modo` y `pintura`. Ejes: +X delante, +Y arriba, +Z costado; coordenadas absolutas salvo la pata; el extra de par se modela solo en +Z.
  - **Formas SDF** (`Elip`, `Cono`, `Caja`, `Lamina` para aletas/orejas/alas, `cadena()` para patas/colas/cuellos; `suave` = unión suave): se mallan juntas (Surface Nets + simplificación QEM, con densidad uniforme según el área y el presupuesto como tope) → superficies orgánicas sin costuras ni facetas. Es la opción por defecto.
  - **Mallas explícitas**: `tubo`, `L`, `E`/`C`/`B` (solo para lo muy fino/numeroso o diminuto), `ojos(c, r, iris, pupila, dir)` (cúpulas texturizadas).
  - **Pintura**: `Capa(región, color, borde)`, `Moteado` (piel lisa), `Pelaje`, `Escamas` y `Plumas` por pieza (`vientre()`, `lomo()`, manchas con `Elip`/`Plano`) → se pinta en la textura, sobre superficies SDF y mallas explícitas ≥ 0,06 (aletas, patas, colas).
- **Textura**: atlas T8 256×256 + CLUT por modelo: cartas UV por eje dominante y por elemento (±Z comparten carta: los animales son simétricos), pintado desde el color 3D, tesela de ojo 32×32 (ojos orientables con `dir`), paleta por median cut, swizzle offline. Los detalles pequeños usan color de vértice sobre un texel blanco.
- **Oclusión ambiental** horneada en el color de vértice (gris que modula la textura), calculada con el SDF de todo el animal.
- **Presupuesto** (malla principal, tope): torso 500, cabeza 300, patas 400 en total entre sus copias, cola 180, extra 150 (100 por lado si es par); el casco del contorno ~35 %. Una bestia puede concentrar triángulos en una zona (`foco`) o fijar su tope (`presupuesto`); hoy, las bestias rehechas a partir de referencias (`grep presupuesto tools/build_model.py`). `test_montaje` comprueba 2 animales ≤5.000 tris (con contorno), la peor fusión ≤3.000 y cada modelo ≤ `MODEL_BUF_SZ` (128 KB, `src/scene/app.c`).
- **Generación**: multiproceso + caché en `build/modelos_cache/` (por hash del generador + descripción + fila del CSV): ~2 min en frío, ~0,1 s con caché. `python3 tools/build_model.py [ids...] [--sin-cache]`.
- **Visor en PC** sin PSP: `tools/visor.sh [-g celda_px] [-c cols] [-r giro] [-t pose_s] [-p] id | "cab,tor,pat,col,ext" ...` → PNG (mismo montaje y pose; imita luz, textura, culling y contorno). `-p` = primer plano de la cabeza.
- **Montaje** (`src/core/montaje.c`): cabeza en `ANCLA_CABEZA`, cola en `ANCLA_COLA`, patas replicadas según la locomoción del donante de PATAS, extra según `extra_modo`; apoya en y=0 y centra. Jerarquía (`padre`): cabeza/cola/extra cuelgan del torso, extra de cabeza de la cabeza. Una cabeza ajena más gruesa que el cuello que la recibe se encoge (`montaje_head_scale`: holgura ×1,4, mínimo ×0,6) con los radios de la junta que guarda la cabecera (v4, 336 B: `neck_radius` del torso, `head_base_radius` de la cabeza); su escala va en la matriz de vista, como la de mundo. `montaje_pose(t)` = animación idle pura (respiración, cabeza, cola, patas, alas, orejas).
- **Render** (`wg_gfx_draw_montaje(m, pos, rot, escala, t, WG_DIBUJO_SOMBRA|WG_DIBUJO_CONTORNO)`): luz principal + relleno frío + ambiente del GU con el color de vértice como material, back-face culling (`GU_CCW`; las piezas reflejadas usan `GU_CW`), contorno fino = casco inflado dibujado por sus caras traseras en gris muy oscuro, sombra = abanico con alfa. Patas de 6/8 en abanico (en `montaje_pose`).
- **Skill del proyecto**: `.claude/skills/modelar-bestia/` (flujo completo para modelar o retocar una bestia, guía de realismo, captura en PPSSPP con entrada simulada).

## Datos del juego

Los CSV de `data/` son la **fuente de verdad**. Se diseñan en una hoja de cálculo y se exportan aquí.

- `bestiario.csv` (20 animales activos; `extra` ∈ Alas/Pinzas/—, `rasgo` = texto libre), `tipos.csv` (matriz 15×15), `ataques.csv` (120 + comodín "Embestida"), `aprendizaje.csv` (160), `estados.csv` (10).
- **Bestiario activo**: ids 1–5 = iniciales (León, Águila, Cobra real, Delfín, Tortuga caimán), todos con 350 de stats (vida+atq+def+vel+esp; lo comprueba `test_dataset`); ids 6–20 escalonados de menos a más fuertes. Sin tipo Coloso por ahora.
- **Descartados**: los otros 80 animales y su aprendizaje en `data/descartados/` (mismo formato, id original; el conversor no los lee). Sus modelos a mano en `tools/descartados/modelos.py` y sus `.bin` en `assets/models/descartados/<id original>.bin`. Para recuperar uno: mover su fila (y su aprendizaje) al CSV activo y su función a `MODELOS`.
- `tools/convert_data.py` los valida y los convierte a `assets/data/*.bin` (little-endian, empaquetado 1:1 con los structs de `src/core/dataset.h`). Se ejecuta con `--target data` (y desde `run.sh`/`test.sh` si faltan).
- El orden canónico de los 15 tipos está en `src/core/gametypes.h` y DEBE coincidir con la cabecera de `tipos.csv` (el conversor lo verifica).
- **Nunca** escribas datos de animales, ataques o tipos a mano en C. Si falta un dato, añádelo al CSV.
- No cambies los nombres de columna de los CSV sin actualizar el conversor.
- El estado alterado de cada ataque (`Ataque.status`/`status_chance`) lo deduce el conversor del texto `efecto` («30% Envenenado», «Confundido», «Atrapa al rival…»); el resto de efectos aún no tiene lógica.
- Texto con acentos: los `.bin` guardan UTF-8; el overlay de PPSSPP (`pspDebug`) es ASCII, así que la escena pliega acentos para mostrar (`ascii_fold`).

## Niveles y partida

- **Zonas** (`ZONE_*` en `town.h`): Isla Coral, el Telar, la entrada, la reserva y la taquilla. `zone_link` dice a cuál lleva pisar cada casilla y `level_beside` dónde se aparece. Al cruzar se guarda (`app_travel`).
  - La salida norte de la isla está cerrada hasta confirmar la primera fusión, y es entonces cuando se crea la partida: hasta ahí la posición vive en `TownVisit` (no se guarda) y abandonar conserva la anterior.
  - Fuentes: `data/niveles/<mapa>.{txt,png}`, `<mapa>_personajes.csv` (diálogo antes y después de la fusión o, en la taquilla, de vencer al rival) y `data/dialogos.csv` (una fila por página; el conversor comprueba que cabe en 2 líneas). Todo va a `assets/data/town.bin`.
  - **Primera fusión:** dos iniciales distintas con al menos una parte de cada una (`fusion_uses_both`). Rehacerla sustituye la creación guardada en esa visita; si ya existía una idéntica, no se duplica.
- **Escenario de combate:** lo decide la zona, con la clave `escenario` de `<mapa>.txt` (obligatoria): `bosque`, `sabana`, `costa`, `cumbres`, `cueva`, `glaciar`, `desierto` o `pantano`, en el orden de `SCENERY_*` (`level_map.h`). Contra un doctor se usa el de la reserva y contra el rival, el de la taquilla (`app_prepare_battle`). Hoy la reserva, su entrada y la taquilla son `bosque`.
  - Fondo de 480×256 con el suelo pintado desde ~20°: el rival pisa un claro con los pies en y=120, y la tuya, el primer plano en y=204 (sube hasta que asome el 70 % sobre el panel de ataques). La cámara del combate se inclina lo mismo (`wg_gfx_draw_montaje_en_suelo`, `CAM_PITCH`).
  - Nada se dibuja encima del rival: las matas, la nieve o la arena de su claro van pintadas en el fondo, por detrás, y tu panel de estado empieza bajo su caja. Si se mueven las filas de los pies, hay que cambiarlas también en `draw_sceneries.py` (`RIVAL`, `PLAYER`).
- **Rejilla** (`<mapa>.txt`): `T` árbol, `P` palmera, `W` agua, `R` roca, `B` edificio, `O` objeto o mostrador (se habla por encima), `M` máquina, `H` cápsula de curación, `D` puerta, `E` salida, `S` entrada (paso al mapa anterior); suelo `.fg:s=` (`g`, hierba alta, ya no se usa). El PNG va a 32 px por casilla (máx. 960×544, se dibuja 1:1).
- **Doctores** (`<nivel>_rivales.csv`, en orden de combate): sprite, nivel, experiencia y tramo del bestiario (`animal_min`–`animal_max`) del que tejen. Los de `obligatorio` = `si` (6) cortan el paso y abren la verja al vencerlos (`level_exit_open`); los otros 4 están en el camino mirando a lo largo de su fila y se les esquiva por la otra. `test_level` comprueba ambas cosas. Fusión al azar de dos animales distintos (cabeza y torso nunca del mismo, `save_random`); se repite el sorteo si resiste todos tus ataques de daño (`progress_draw_foe`). No se puede huir del combate. Vencidos, siguen en su sitio y no vuelven a combatir.
- **Rival** (el otro protagonista, en la taquilla): nivel 4 y fusión antagónica (`save_counter`, determinista): ya sabe un ataque ×2 contra la tuya, no recibe ninguno ×2 y sus stats son las más parecidas. Al vencerlo se va por el torno, que sigue cerrado.
- **Desgaste:** la VIDA y los PP pasan de un combate a otro; los estados, no. La cápsula del Telar lo cura todo. Al perder se despierta junto a ella, ya curado y sin perder experiencia ni vencidos.
- **Experiencia:** subir del nivel N al N+1 cuesta `20·N`; los 10 doctores suman 200 = nivel 5 exacto; solo los obligatorios, 120 = nivel 4. Al subir, la VIDA aumenta lo mismo que la máxima. Al aprender un ataque con los 4 huecos llenos se elige cuál olvidar; siempre debe quedar uno de daño (`progress_learn`). Los rivales usan sus 4 primeros ataques conocidos.
- **Equilibrio:** `test_reserve` simula 600 partidas (objetivo: 2–4,5 visitas a la cápsula, ≥ 85 % contra el primer doctor y 35–60 % contra el rival; esquivando a los optativos, ≥ 25 % y menos que combatiendo). Se ajusta en los CSV.
- **Protagonista:** Gina o Brian; el rival es el otro.
- **`progress.bin`** (struct `Progress`, una ranura): se guarda al empezar, al cambiar de zona, antes y después de cada combate, al aprender, al curar y desde la pausa. Lleva una copia de la creación. Si cambia el struct o el bestiario, subir `WG_VERSION_PROGRESS`.
- Texto del juego sin tildes ni `¡¿` (la fuente es ASCII): pasar los datos por `wg_ascii_fold`.

## Música y efectos

- **Pedir música o sonidos:** skill `.claude/skills/componer-musica/`. Se proponen **al menos 3 alternativas** en una página para escucharlas, salvo que se pida otra cosa, y se integra la elegida.
- **Fuente de verdad:** `tools/music_<pista>.py`, con la partitura (acordes, melodía, percusión) e instrumentos sintetizados, sin samples. `tools/build_music.py [pista] [--wav carpeta]` genera los `.bin`; con `--wav`, también copias para escuchar en el PC.
  Los efectos están en `tools/sound_effects.py`.
- **Pistas:**
  - `battle`: re menor, 150 BPM, con intro.
  - `explore`: «Vals del bosque», sol mayor, 3/4, 126 BPM, sin intro.
  - `title`: «El Telar», fa lidio, 4/4, 70 BPM, sin intro.
- **Formato** (`src/core/adpcm.h`): IMA ADPCM estéreo a 44,1 kHz en bloques de 1536 muestras con su propio estado, 44 KB/s. El bucle vuelve del último bloque a `loop_start`, no al principio: el fichero repite los 4 primeros compases del bucle para saltar donde ya no queda cola de la intro. La longitud del bucle debe ser múltiplo del bloque.
- **Reproductor** (`src/psp/audio.c`): hilo propio más prioritario que el principal, lectura asíncrona y cola de ~2 s (100 KB estáticos). Desde las escenas solo se llama a `wg_music_play(pista)`, que no bloquea y funde la anterior. El hilo no puede usar `wg_log`.
- **Qué suena dónde:** lo decide `scene_enter` (`src/main.c`).
  - El vals suena en el pueblo, el Telar (primera fusión) y la reserva.
  - El combate suena desde que se entra hasta que se decide; al cambiar de pista, la anterior se funde en ~0,15 s.
  - Al volver del combate, el vals empieza de nuevo.
  - El Telar suena en el título y sus menús (Telar libre, bestiario, elegir protagonista). El resultado de la primera fusión sigue con el vals.
- **Efectos** (`src/core/sfx.h`): PCM mono de 16 bits a 44,1 kHz, cargados en RAM al arrancar (4 s como mucho entre todos, lo comprueba `test_sfx`).
  - Suenan por un segundo canal, que el hardware mezcla con la música, con su propio hilo. Se piden con `wg_sfx_play(efecto)`; uno nuevo corta el anterior. Bajo los largos (`DUCKS` en `audio.c`), la música baja 9 dB y vuelve en ~0,6 s.
  - `cursor` (dos pitidos cuadrados): en **todo** cambio de opción de cualquier menú. Un menú nuevo debe llamarlo también.
  - `door` (pestillo y «chss» de 8 bits): al entrar o salir de un interior (el Telar, la entrada o la taquilla; `zone_indoor`, en `app_travel`), aunque la casilla sea una salida.
  - `heal` (escáner del Telar, 2,8 s): al curar en la cápsula, cuyo brillo dura lo mismo (`GLOW_SECS`), y al despertar junto a ella tras perder.
- **Verificar sin oírla:** `DumpAudio = True` en `ppsspp.ini` vuelca un WAV en `PSP/AUDIO/` para compararlo con el de `--wav`.

## Reglas de diseño ya decididas

- **15 tipos** basados en rasgos reales. Hábitat: Marino, Aéreo, Subterráneo, Glaciar, Desértico, Pantano. Estrategia: Depredador, Coraza, Veneno, Sigilo, Velocidad, Coloso, Enjambre, Ingenio, Sensorial.
- Cada tipo pega ×2 a dos tipos y ×0,5 a otros dos. Si A pega ×2 a B, B pega ×0,5 a A. Contra doble tipo se multiplican. (Matriz en `tipos.csv`; lógica en `src/core/typechart.c`, en punto fijo ×10.)
- **Tipos de rasgo:** Marino lo da la COLA (donante Marino, con cola y locomoción Aletas) y Aéreo las ALAS (EXTRA `Alas` de un donante Aéreo). El avestruz o la piraña tienen la parte, pero no el tipo.
- **Fusión:** tipo1 = primer tipo del donante del TORSO que no sea un tipo de rasgo cuya parte aporte otro donante (o quede vacía); tipo2 = el rasgo de las alas heredadas, si no el de la cola heredada, si no el primer tipo válido de la CABEZA. Sin duplicados. Ej.: lobo con alas de águila → Depredador/Aéreo; delfín con cola de lobo → Ingenio. (`fusion_types`/`trait_part` en `creature.c`.)
- **Estadísticas de la fusión:** media ponderada por ranura (TORSO 40%, CABEZA 20%, PATAS 20%, COLA 10%, EXTRA 10%). Las ranuras vacías ceden su peso al torso.
- **Ataques:** los enseñan las partes (campo `parte` de `ataques.csv`; la columna `parte` de `aprendizaje.csv` hoy se ignora). Una fusión conoce los de las partes que hereda (máx. 10). Comodín "Embestida" (fila propia en `ataques.csv`) si no tiene daño a nivel 1. El 4.º ataque se consigue siempre al nivel 5 (`WG_FOURTH_MOVE_LEVEL`): `fusion_aprender` adelanta los tres primeros a 1, 3 y 4 como tarde y deja el resto para después.
- **Reparto de partes:** en el lab cada ranura se asigna al donante A o B. COLA queda vacía si el donante no tiene cola, EXTRA si su `extra` es "—".
- **EXTRA solo es `Alas` o `Pinzas`** (o "—"; el conversor lo valida). El resto de rasgos (cuernos, capucha, aleta dorsal, joroba, garras, cola prensil…) va en la columna `rasgo` de `bestiario.csv` y se modela en su ranura natural (cabeza, torso, patas o cola); los ataques que enseñan llevan esa `parte`.
- Nivel máx. 50, 4 ataques activos, PP, categorías Físico (ATQ/DEF) y Especial (ESP/ESP), STAB ×1,5, 10 estados alterados con inmunidades.
- Criaturas, nombres y diseños **originales**: nada de personajes, nombres ni términos de otras franquicias.

## Diseño visual

Toda interfaz, nivel, mapa o personaje nuevo, y todo rediseño, se diseña **primero como
mockup HTML en Claude Design** y se programa cuando el usuario lo aprueba: skill
`.claude/skills/disenar-mockup/` (lienzo, reglas para que sea programable, plantilla y
fuentes del juego en TTF). Los arreglos menores van directos al código.

## Estilo de código

- C99. Identificadores **nuevos** en inglés (lo existente no se renombra); comentarios y texto del jugador en **español**. Detalle y flujo git (ramas desde `development`, PR, incidencias `WGPSP-n`): skills `write-code` y `cracoa-proyects`.
- Un módulo por responsabilidad (`creature.c`, `battle.c`, `scene_fusion.c`...), con cabeceras mínimas.
- Funciones de lógica puras y testeables, sin llamadas a `sce*` (todo lo `sce*` vive en `src/psp/`).
- Lo que no se implemente del todo se marca con `TODO:` y una línea explicando qué falta.
- No añadas dependencias nuevas sin preguntar.

## TODO (próximos pasos, aún no implementados)

- Combate (`battle.c`): objetos (WGPSP-6), efectos de ataque que no son estados (subidas/bajadas de stats, prioridad, multigolpe, clima, curación…).
- Niveles: más zonas tras la taquilla de la Reserva Norte (el torno está cerrado) y equipo de varias criaturas.
- Los 20 animales del bestiario activo están modelados a mano en `tools/build_model.py` (`MODELOS` va **por nombre de animal**, no por id). Los que se recuperen de `data/descartados/` sin modelo propio salen como maniquí procedural hasta modelarlos.
- Más efectos de sonido (confirmar, cancelar, golpes del combate), texturas con paleta + swizzle, simulador de fusión (presupuesto 3.000 tris).
- Las **creaciones guardadas** (fusiones nombradas) ya están
  hechas: modelo `src/core/saves.{c,h}`, escritura `wg_io_save` (`src/psp/io.c`),
  carga al arrancar (`app_guardados_cargar`) y los modales NOMBRAR/
  GUARDADOS del Telar (`saves.bin`); guardar lleva a la pantalla
  «Fusión completada» (`result_scene.c`).
