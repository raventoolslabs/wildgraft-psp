# WildGraft

Juego 3D *homebrew* para la **Sony PSP** (PSP-1000), en **C99**, con el toolchain
abierto **PSPDEV** (sin SDK oficial de Sony). Render con **sceGu/sceGum** (pipeline
fijo, sin shaders), entrada por **sceCtrl**. Es un *creature-battler* por turnos:
el dataset de criaturas, ataques, tipos y estados vive en `data/*.csv` y se convierte
a blobs binarios compactos que el juego carga en la PSP.

Se desarrolla en **WSL2 (Ubuntu/Debian)** y se prueba en el PC con **PPSSPP**.

---

## Los 3 comandos del día a día

Desde la raíz del proyecto, con el toolchain en el PATH (ver *Instalación*):

```bash
# 1) Compilar el EBOOT.PBP
psp-cmake -S . -B build && cmake --build build

# 2) Ejecutar en PPSSPP (compila, despliega en la memstick y lanza)
cmake --build build --target run

# 3) Pasar los tests de lógica (gcc nativo del PC, sin PSPSDK)
cmake --build build --target test
```

> `cmake --build build --target data` regenera `assets/` desde `data/*.csv`
> (lo hacen también `run` y los tests si faltan los `.bin`).

---

## Instalación del toolchain (WSL)

El toolchain **PSPDEV** se instala **dentro de WSL**, nunca en Windows. El proyecto
debe vivir en el **sistema de archivos de Linux** (p. ej. `~/Entorno/wildgraft`), no
en `/mnt/c` (compilar desde `/mnt/c` es mucho más lento).

1. **Dependencias de Ubuntu/Debian + herramientas del host** (requiere `sudo`):

   ```bash
   sudo apt update && sudo apt install -y \
     build-essential cmake git wget python3
   ```

   - `build-essential` → `gcc` nativo para los tests de lógica.
   - `cmake` → lo usa `psp-cmake` (que es un envoltorio sobre el `cmake` del host).

2. **PSPDEV** (toolchain preempaquetado, evita compilarlo):

   ```bash
   curl -fL -o /tmp/pspdev.tar.gz \
     https://github.com/pspdev/pspdev/releases/latest/download/pspdev-debian-latest.tar.gz
   tar xzf /tmp/pspdev.tar.gz -C "$HOME"      # -> ~/pspdev
   ```

   > En Ubuntu usa `pspdev-ubuntu-latest-x86_64.tar.gz`. Alternativa: compilarlo con
   > `git clone https://github.com/pspdev/pspdev && cd pspdev && ./build-all.sh`.

3. **Variables de entorno** (en `~/.bashrc`):

   ```bash
   export PSPDEV="$HOME/pspdev"
   export PATH="$PSPDEV/bin:$PATH"
   ```

4. **Comprobar**:

   ```bash
   psp-gcc --version    # GCC para MIPS Allegrex
   psp-cmake --version  # usa el cmake del host
   ```

---

## Estructura

```
CMakeLists.txt     Build con psp-cmake; targets run / test / data
src/
  main.c           Entry PSP: kernel, callbacks, 333 MHz, bucle principal
  core/            LÓGICA C99 PURA (sin PSPSDK) -> compila en el PC para tests
    gametypes.h    Enums de tipos (15), categorías, estados (10), tamaños...
    dataset.*      Formato de los blobs binarios + lectores
    typechart.*    Matriz de efectividad de tipos (×10)
    combat.*       VIDA máxima y cálculo de daño (determinista)
    mesh.*         Formato de malla (vértices int16 para la GPU)
  psp/             SOLO PSP (sceGu/sceGum, sceCtrl, sceIo, log)
    gfx.*  input.*  io.*  log.*
  scene/
    battle_scene.* Escena mínima: una criatura + cámara orbital + overlay
tools/
  convert_data.py  CSV -> assets/data/*.bin
  build_model.py   Modelos placeholder -> assets/models/<id>.bin
  run.sh  log.sh  test.sh
assets/            Generado (no editar a mano)
data/              Dataset fuente en CSV
tests/             Tests de lógica (gcc nativo)
```

La separación **core (lógica) ↔ psp (plataforma)** es deliberada: todo lo de
`src/core/` es portable y se prueba en el PC sin emulador ni PSPSDK.

---

## Probar en PPSSPP

`cmake --build build --target run` (o `bash tools/run.sh`) compila, copia el
`EBOOT.PBP` y los `assets/` a la *memstick* del emulador y lo lanza.

- **Windows (por defecto, desde WSL):** usa el PPSSPP de Windows. La ruta se lee de
  `PPSSPP_EXE` (por defecto `"/mnt/c/Program Files/PPSSPP/PPSSPPWindows64.exe"`), y el
  EBOOT se pasa convertido con `wslpath -w`. La *memstick* es
  `Documentos/PPSSPP/memstick`, así que el juego queda en
  `Documentos/PPSSPP/memstick/PSP/GAME/wildgraft/`.

  ```bash
  PPSSPP_EXE="/mnt/c/Program Files/PPSSPP/PPSSPPWindows64.exe" bash tools/run.sh
  ```

- **Linux (WSLg, Windows 11):** `bash tools/run.sh --linux` abre PPSSPP de Linux en una
  ventana del escritorio de Windows (vía WSLg). Detecta `PPSSPPSDL` nativo o, si no, el
  **Flatpak** (Debian no trae paquete apt):

  ```bash
  sudo apt install -y flatpak
  flatpak remote-add --if-not-exists --user flathub https://flathub.org/repo/flathub.flatpakrepo
  flatpak install --user -y flathub org.ppsspp.PPSSPP
  ```

  La *memstick* es `~/.config/ppsspp/PSP` (nativo) o
  `~/.var/app/org.ppsspp.PPSSPP/config/ppsspp/PSP` (Flatpak).

  Para que `cmake --build build --target run` use esta ruta, configura el emulador una vez:

  ```bash
  psp-cmake -S . -B build -DEMU=linux
  ```

Si no encuentra ningún PPSSPP, el script explica cómo instalarlo y se detiene.

**Controles:** stick = orbitar cámara · cruceta = zoom/giro · ✕ = reset cámara · START = salir.

> PPSSPP **no** sirve para medir rendimiento real: los 60 fps (o 30 estables) se
> validan en una PSP física.

---

## Logs de depuración

En compilación **DEBUG** el juego escribe en `ms0:/PSP/GAME/wildgraft/log.txt`:

```bash
psp-cmake -S . -B build -DDEBUG=ON && cmake --build build
cmake --build build --target run      # ejecuta la build DEBUG
bash tools/log.sh                     # tail -f del log (resuelve la ruta con wslpath)
# bash tools/log.sh --linux           # si usas PPSSPPSDL
```

---

## Copiar a una PSP real (CFW)

1. Conecta la PSP por USB y activa **USB Connection** (aparece como unidad en Windows).
2. Esa unidad es accesible desde WSL en `/mnt/<letra>` (p. ej. `/mnt/e`).
3. Copia el juego a `PSP/GAME/` de la memory stick:

   ```bash
   DEST=/mnt/e/PSP/GAME/wildgraft          # ajusta la letra de unidad
   mkdir -p "$DEST/assets"
   cp build/EBOOT.PBP "$DEST/"
   cp -r assets/. "$DEST/assets/"
   ```

4. Expulsa con seguridad y abre el juego desde el menú **Game** de la PSP.

> Requiere *custom firmware* (CFW) para ejecutar homebrew sin firmar.

---

## Límites del hardware (PSP-1000) que respeta el proyecto

- CPU a **333 MHz** (`scePowerSetClockFrequency(333, 333, 166)`).
- **24 MB** de RAM útil (heap de 20 MB; no se asume la RAM extra de PSP-2000/3000).
- **2 MB** de VRAM: doble framebuffer 480×272 + depth caben de sobra.
- Vértices compactos **int16**, memoria **alineada a 16 B** y
  `sceKernelDcacheWritebackRange` antes de que la GPU lea los datos.
- Sin `malloc` en el bucle: toda la memoria se reserva al arrancar.
