/* io.c — Carga de ficheros alineada para la GPU (sceIo + memalign). */
#include "io.h"
#include "log.h"
#include <pspiofilemgr.h>
#include <pspkernel.h>
#include <malloc.h>

void wg_io_dcache_writeback(const void *ptr, size_t size) {
    sceKernelDcacheWritebackRange(ptr, (unsigned int)size);
}

int wg_io_load_into(const char *path, void *buf, size_t bufsize, size_t *out_size) {
    SceUID fd = sceIoOpen(path, PSP_O_RDONLY, 0);
    if (fd < 0) {
        wg_log("io: no se pudo abrir %s (0x%08X)", path, (unsigned)fd);
        return -1;
    }
    SceOff size = sceIoLseek(fd, 0, PSP_SEEK_END);
    sceIoLseek(fd, 0, PSP_SEEK_SET);
    if (size <= 0 || (size_t)size > bufsize) {
        sceIoClose(fd);
        wg_log("io: %s no cabe (%ld > %u)", path, (long)size, (unsigned)bufsize);
        return -2;
    }
    int rd = sceIoRead(fd, buf, (unsigned int)size);
    sceIoClose(fd);
    if (rd != (int)size) {
        wg_log("io: lectura corta de %s (%d/%ld)", path, rd, (long)size);
        return -3;
    }
    wg_io_dcache_writeback(buf, (size_t)size);
    if (out_size) *out_size = (size_t)size;
    return 0;
}

int wg_io_save(const char *path, const void *buf, size_t size) {
    SceUID fd = sceIoOpen(path, PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC, 0777);
    if (fd < 0) {
        wg_log("io: no se pudo escribir %s (0x%08X)", path, (unsigned)fd);
        return -1;
    }
    int wr = sceIoWrite(fd, buf, (unsigned int)size);
    sceIoClose(fd);
    if (wr != (int)size) {
        wg_log("io: escritura corta de %s (%d/%u)", path, wr, (unsigned)size);
        return -2;
    }
    return 0;
}

void *wg_io_load(const char *path, size_t *out_size) {
    SceUID fd = sceIoOpen(path, PSP_O_RDONLY, 0);
    if (fd < 0) {
        wg_log("io: no se pudo abrir %s (0x%08X)", path, (unsigned)fd);
        return NULL;
    }
    SceOff size = sceIoLseek(fd, 0, PSP_SEEK_END);
    sceIoLseek(fd, 0, PSP_SEEK_SET);
    if (size <= 0) {
        sceIoClose(fd);
        wg_log("io: %s vacío o tamaño inválido", path);
        return NULL;
    }
    /* Líneas de caché completas (64 B): lo leen la GPU y el DMA, y no debe
     * compartir línea con otro bloque. */
    void *buf = memalign(64, ((size_t)size + 63) & ~(size_t)63);
    if (!buf) {
        sceIoClose(fd);
        wg_log("io: sin memoria para %s (%ld B)", path, (long)size);
        return NULL;
    }
    int rd = sceIoRead(fd, buf, (unsigned int)size);
    sceIoClose(fd);
    if (rd != (int)size) {
        free(buf);
        wg_log("io: lectura corta de %s (%d/%ld)", path, rd, (long)size);
        return NULL;
    }
    wg_io_dcache_writeback(buf, (size_t)size);
    if (out_size) *out_size = (size_t)size;
    wg_log("io: cargado %s (%ld B)", path, (long)size);
    return buf;
}
