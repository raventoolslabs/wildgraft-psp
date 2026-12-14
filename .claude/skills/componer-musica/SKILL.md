---
name: componer-musica
description: Compone música o sonidos para WildGraft (PSP) — temas de combate, exploración, pueblo, menú, jefe o victoria, fanfarrias, jingles, ambientes y efectos de sonido — sintetizados con numpy en tools/music_*.py, y los presenta SIEMPRE como al menos 3 alternativas distintas en una página para escucharlas y elegir, salvo que el usuario pida explícitamente otro número. Úsala siempre que se pida una música, melodía, tema, canción, banda sonora, sonido o efecto de sonido nuevo, o rehacer uno existente; también para retocar una pista ya elegida (entonces basta una versión) y para integrarla en el juego.
---

# Componer música y sonidos

Regla: **cada petición de música o sonido nuevo se responde con al menos 3 alternativas**,
publicadas en una página para escucharlas y compararlas. El usuario elige y solo entonces
se integra en el juego.

Excepciones, solo si el usuario las pide explícitamente:
- Pide un número concreto («dame una», «hazme dos») o dice que no quiere alternativas.
- Retoca una pista ya elegida («más lento», «menos coro»): se hace una versión, y si el
  cambio admite varias lecturas se puede ofrecer más de una.

## 1. Las alternativas deben ser distintas de verdad

Tres mezclas de la misma idea no son alternativas. Varía al menos dos de estos ejes en cada una:
- **Carácter y estilo:** folk, vals, calipso, orquestal, chiptune, ambiental…
- **Instrumento solista:** flauta, clarinete, steel drum (el bidón metálico caribeño), marimba, metales…
- **Compás y tempo:** 4/4 frente a 3/4, tranquilo frente a animado.
- **Tonalidad y modo.** Por coherencia, el combate va en re menor.

Debe haber una **opción prudente** que haga justo lo pedido y otras que se arriesguen más.
En la página, cada propuesta lleva nombre, ficha (tonalidad · BPM · compás) y una línea
sobre qué la distingue.

Todo es **original**: ni melodías reconocibles de otras obras ni samples de terceros.
Los instrumentos se sintetizan en el código.

## 2. Flujo

1. **Prototipo fuera del repo**, en `build/musica/` (git lo ignora).
   - Las herramientas se importan de `tools/music_lib.py`, y las ideas de instrumentos, de `tools/music_battle.py` y `tools/music_explore.py`.
   - Cada propuesta acaba en un WAV estéreo de 44,1 kHz.
2. **Comprobar sin oír** (§4): no puedes escuchar el resultado, así que se mide. Hay que decirle
   al usuario que lo comprobado son mediciones y que el juicio musical es suyo.
3. **Página comparativa**:
   - `python3 .claude/skills/componer-musica/scripts/pagina_opciones.py propuestas.json build/musica/<nombre>/`
     (formato del JSON en la cabecera del script).
   - Se publica con `publish_files` (`index.html` + los MP3) y se da el enlace.
   - La página reproduce en bucle continuo, salta por secciones y tiene «Oír el empalme».
4. **El usuario elige** y entonces se integra (§5), con su rama e incidencia (skill `write-code`).

## 3. Requisitos técnicos

- **Tempo:** la semicorchea debe durar un número entero de muestras (661500 / BPM).
  BPM válidos entre 60 y 180: 60, 63, 70, 75, 84, 90, 98, 100, 105, 108, 125, 126, 135,
  140, 147, 150, 175, 180.
- **Longitud del bucle:** múltiplo de 1536 muestras, el bloque del formato.
  Lo comprueba `write_bin`; para saber cuántos compases hacen falta:
  ```python
  import math; bar = 661500 // bpm * 4 * beats    # beats = 4 (4/4) o 3 (3/4)
  print(1536 // math.gcd(bar, 1536))              # los compases del bucle deben ser múltiplo de esto
  ```
  Ejemplos: 150 BPM en 4/4 → múltiplo de 16; 105 en 4/4 → de 8; 126 en 3/4 → de 64.
- **Bucle exacto**, de una de dos formas:
  - **Sin intro** (`music_explore.py`): se renderizan tres vueltas y se guarda la del medio,
    que ya trae las colas de la anterior. El fichero es el bucle entero.
  - **Con intro** (`music_battle.py`): el fichero es intro + bucle + unos compases del bucle
    repetidos. El salto vuelve a un punto donde ya no queda cola de la intro.
    `render()` devuelve `(pcm, muestras_del_bucle)`, que son las últimas del fichero.
- **Volumen:** combate -13 LUFS; exploración y fondo -15 LUFS; pico real ≤ -1 dBFS.
  Las alternativas que se comparan se igualan a ±0,5 LU, para que ninguna gane solo por sonar más fuerte.
- **Altavoces de la PSP:** apenas dan graves por debajo de 200 Hz. Bombos, bajos y taikos
  necesitan cuerpo en 200–600 Hz o armónicos que los delaten.
- **Tamaño:** IMA ADPCM a 44 KB/s, unos 4 MB por minuto y medio. Bucles de 1 a 1,5 minutos;
  el puente o una parte más suave evita que canse.

## 4. Comprobar sin oír

- **Tabla de RMS por pista y sección** (la imprimen los `render()`): la melodía debe quedar
  por encima del acompañamiento y nada debe quedar a más de ~25 dB del resto sin querer.
- **Volumen:** `ffmpeg -i x.wav -af ebur128=peak=true -f null -` (LUFS integrados, rango y pico).
- **Espectro por octavas** de cada sección: sin huecos ni excesos de graves.
- **Empalme:** diferencia entre vueltas < -60 dB. En pistas sin intro, el salto del final al
  principio no puede ser mayor que los del ataque con el que empieza (`tests/test_adpcm.c`).
- **En el juego:** PPSSPP con `DumpAudio = True` en `ppsspp.ini` (Flatpak:
  `~/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP/SYSTEM/`) vuelca un WAV en `PSP/AUDIO/`.
  - Se usa una **copia aislada**: build con `-DWG_BASE_DIR=ms0:/PSP/GAME/wgtest` y `SDL_AUDIODRIVER=dummy`,
    para no sonar en los altavoces ni tocar las partidas del usuario.
  - Se compara el volcado con el WAV por correlación: desfase constante = sin cortes.
  - Al terminar se borran la carpeta `wgtest` y el volcado, y se deja `DumpAudio = False`.

## 5. Integrar la pista elegida

1. **Composición:** pasa a `tools/music_<pista>.py`, con `render()` devolviendo `(pcm, muestras_del_bucle)`.
   - Se registra en `TRACKS` de `tools/build_music.py`.
   - Al mover código, se comprueba que el audio sale idéntico al aprobado (comparar el PCM).
2. **Juego:**
   - Nueva entrada en `WgMusic` (`src/psp/audio.h`), en el mismo orden que `TRACKS`, y su ruta en `PATH` (`src/psp/audio.c`).
   - Qué suena en cada escena se decide en `scene_enter` (`src/main.c`). Los cambios dentro de una escena se piden con `wg_music_play`.
3. **Test:** una llamada a `check_track` en `tests/test_adpcm.c` con la longitud del bucle.
4. **Generar y documentar:**
   - `cmake --build build --target music` genera `assets/music/<pista>.bin`, que va en el repo.
   - Se actualiza la sección «Música» de `CLAUDE.md`.

## 6. Efectos de sonido

Los efectos suenan por un segundo canal, con sus sonidos cargados en RAM (`src/psp/audio.c`).
- Las 3 alternativas se presentan con el mismo script: la lista `sfx` del JSON da un botón por sonido
  (y, con `repeat`, otro que lo toca varias veces seguidas, para los del cursor). Se pueden tocar
  sobre un tema en marcha. Volumen de referencia: puertas ~-18 LUFS y cursor más bajo, pico ≤ -1 dBFS.
- **Una bisagra o un roce no es un tono.** Un sonido mecánico hecho con una nota que sube y baja
  suena a animal. Se hace con chasquidos irregulares (por debajo de ~100 por segundo) que excitan
  resonancias fijas. Para comprobarlo, la autocorrelación del tramo debe quedar en ~0,5 o menos, no en 0,8.
- **Integrar el elegido:**
  1. Su función pasa a `tools/sound_effects.py`, con su volumen en `SFX`. Se comprueba que sale idéntico al aprobado.
  2. Se añade la entrada en `WgSfx` (`src/psp/audio.h`), en el mismo orden, y su ruta en `SFX_PATH` (`audio.c`).
  3. Se llama a `wg_sfx_play` donde toque, y `test_sfx` lo comprueba (`tests/test_sfx.c`).
  4. Para verificarlo en PPSSPP, se inyectan pulsaciones en el bucle de una copia aislada del juego.
     Se resta la música del volcado y se correlaciona el resto con cada efecto.
