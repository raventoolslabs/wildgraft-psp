/* io.h — Carga de ficheros a buffers alineados a 16 B para la GPU. */
#ifndef WG_IO_H
#define WG_IO_H

#include <stddef.h>

/* Carpeta del juego. La build para PSPLink la cambia a host0: (CMake WG_BASE_DIR). */
#ifndef WG_BASE
#define WG_BASE "ms0:/PSP/GAME/wildgraft"
#endif

/* Carga un fichero completo en un buffer alineado a 16 bytes (memalign).
 * Hace writeback de la dcache del rango para que la GPU vea los datos.
 * Devuelve el buffer (el llamante NO debe liberarlo en el bucle; reservar al
 * arrancar) o NULL si falla. `*out_size` recibe el tamaño en bytes. */
void *wg_io_load(const char *path, size_t *out_size);

/* Carga un fichero en un buffer YA reservado (alineado a 16 B), sin malloc.
 * Útil para recargar modelos al cambiar de selección sin fragmentar el heap.
 * Hace writeback de la dcache del rango. Devuelve 0 en éxito, <0 si falla
 * (incluido si no cabe en `bufsize`). `*out_size` recibe el tamaño leído. */
int wg_io_load_into(const char *path, void *buf, size_t bufsize, size_t *out_size);

/* Escribe `size` bytes de `buf` en `path` (crea/trunca). Devuelve 0 en éxito,
 * <0 si falla. Para el guardado de partidas/creaciones. */
int wg_io_save(const char *path, const void *buf, size_t size);

/* Writeback de la dcache de un rango concreto (datos que leerá la GPU). */
void wg_io_dcache_writeback(const void *ptr, size_t size);

#endif /* WG_IO_H */
