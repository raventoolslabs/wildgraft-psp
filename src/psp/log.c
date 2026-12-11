/* log.c — Log de depuración (solo DEBUG). Escribe en el directorio del juego. */
#ifdef DEBUG
#include "log.h"
#include "io.h"
#include <pspiofilemgr.h>
#include <psprtc.h>
#include <stdio.h>
#include <stdarg.h>

#define WG_LOG_PATH WG_BASE "/log.txt"

static SceUID s_fd = -1;

void wg_log_init(void) {
    /* Trunca el fichero al arrancar. */
    s_fd = sceIoOpen(WG_LOG_PATH, PSP_O_WRONLY | PSP_O_CREAT | PSP_O_TRUNC, 0777);
    wg_log("== WildGraft log (DEBUG) ==");
}

void wg_log(const char *fmt, ...) {
    if (s_fd < 0)
        return;
    char buf[256];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(buf, sizeof(buf) - 1, fmt, ap);
    va_end(ap);
    if (n < 0) return;
    if (n > (int)sizeof(buf) - 1) n = sizeof(buf) - 1;
    buf[n++] = '\n';
    sceIoWrite(s_fd, buf, n);
    fwrite(buf, 1, n, stdout);
    /* flush a disco para no perder líneas si el juego peta */
    sceIoClose(s_fd);
    s_fd = sceIoOpen(WG_LOG_PATH, PSP_O_WRONLY | PSP_O_APPEND, 0777);
}

void wg_log_close(void) {
    if (s_fd >= 0) {
        sceIoClose(s_fd);
        s_fd = -1;
    }
}
#endif /* DEBUG */
