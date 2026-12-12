/* watchdog.h — Vigilante de cuelgues (solo DEBUG). Si el bucle principal se para
 * unos segundos, escribe dónde en WG_BASE/hang.txt y vuelca la display list en
 * WG_BASE/hang_list.bin. */
#ifndef WG_WATCHDOG_H
#define WG_WATCHDOG_H

typedef enum { WG_STEP_INPUT = 0, WG_STEP_UPDATE, WG_STEP_ENTER, WG_STEP_RENDER,
               WG_STEP_GE_WAIT, WG_STEP_VBLANK } WgStep;

#ifdef DEBUG
/* `scene` apunta a la escena actual; `list` es la display list (para volcarla). */
void wg_watchdog_start(const int *scene, const void *list, int list_size);
void wg_watchdog_step(WgStep step);
#else
#define wg_watchdog_start(scene, list, size) ((void)0)
#define wg_watchdog_step(step)               ((void)0)
#endif

#endif /* WG_WATCHDOG_H */
