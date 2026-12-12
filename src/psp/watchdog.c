/* watchdog.c — Vigilante de cuelgues (ver watchdog.h). */
#ifdef DEBUG
#include "watchdog.h"
#include "io.h"
#include <pspge.h>
#include <pspkernel.h>
#include <stdio.h>

#define STALL_SECS 4      /* más que la carga de escena más lenta por USB */
#define BEAT_SECS  5

static volatile unsigned int s_steps;
static volatile WgStep s_step;
static const int *s_scene;
static const void *s_list;
static int s_list_size;
static SceUID s_main;

void wg_watchdog_step(WgStep step) {
    s_step = step;
    s_steps++;
}

/* Fichero propio: wg_log no admite dos hilos, y el principal puede estar parado en él. */
static void report(int stalled) {
    static const char *const STEP[] = { "entrada", "update", "cambio de escena", "render",
                                        "esperando al GE", "esperando el vblank" };
    /* Últimas órdenes que ejecutó el GE. */
    static const struct { const char *name; int cmd; } GE[] = {
        { "VADDR", 0x01 }, { "PRIM", 0x04 }, { "JUMP", 0x08 }, { "FINISH", 0x0f }, { "BASE", 0x10 },
        { "VTYPE", 0x12 }, { "FBP", 0x9c }, { "FBW", 0x9d }, { "TBP0", 0xa0 }, { "TBW0", 0xa8 },
        { "CBP", 0xb0 }, { "CBPH", 0xb1 }, { "TSIZE0", 0xb8 }, { "TMODE", 0xc2 }, { "TPSM", 0xc3 },
        { "CLOAD", 0xc4 }, { "CLUT", 0xc5 }
    };
    char buf[1024];
    int n = snprintf(buf, sizeof buf, "%s: paso=%s escena=%d pasos=%u t=%u s\n",
                     stalled ? "PARADO" : "ok", STEP[s_step], *s_scene, s_steps,
                     sceKernelGetSystemTimeLow() / 1000000u);
    if (stalled) {
        SceKernelThreadInfo t = { .size = sizeof t };
        int r = sceKernelReferThreadStatus(s_main, &t);
        n += snprintf(buf + n, sizeof buf - n,
                      "hilo: r=%08x estado=%d espera=%d id=%08x pila_libre=%d memoria=%d\nGE: cola=%d\n",
                      r, t.status, t.waitType, t.waitId, sceKernelGetThreadStackFreeSize(s_main),
                      (int)sceKernelTotalFreeMemSize(), sceGeDrawSync(1));
        for (unsigned i = 0; i < sizeof GE / sizeof GE[0]; i++)
            n += snprintf(buf + n, sizeof buf - n, "%s=%08x ", GE[i].name, sceGeGetCmd(GE[i].cmd));
        n += snprintf(buf + n, sizeof buf - n, "\nlista en %p\n", s_list);
    }
    wg_io_save(WG_BASE "/hang.txt", buf, (size_t)n);
    if (stalled) wg_io_save(WG_BASE "/hang_list.bin", s_list, (size_t)s_list_size);
}

static int watchdog_thread(SceSize args, void *argp) {
    (void)args; (void)argp;
    unsigned int last = s_steps;
    int idle = 0;
    for (int sec = 1;; sec++) {
        sceKernelDelayThread(1000000);
        idle = s_steps == last ? idle + 1 : 0;
        last = s_steps;
        if (idle == STALL_SECS) report(1);
        else if (!idle && sec % BEAT_SECS == 0) report(0);
    }
    return 0;
}

void wg_watchdog_start(const int *scene, const void *list, int list_size) {
    s_scene = scene;
    /* Sin caché: lo mismo que lee el GE. */
    s_list = (const void *)((unsigned int)list | 0x40000000u);
    s_list_size = list_size;
    s_main = sceKernelGetThreadId();
    /* Más prioritario que el principal: así avisa aunque este se quede en un bucle. */
    SceUID id = sceKernelCreateThread("watchdog", watchdog_thread, 0x18, 0x2000, PSP_THREAD_ATTR_USER, NULL);
    if (id >= 0) sceKernelStartThread(id, 0, NULL);
}
#endif /* DEBUG */
