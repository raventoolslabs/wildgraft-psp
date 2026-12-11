/* log.h — Log de depuración a WG_BASE/log.txt (y a stdout, que PSPLink muestra en pspsh).
 * Solo activo en compilación DEBUG (-DDEBUG). En release, todo es no-op. */
#ifndef WG_LOG_H
#define WG_LOG_H

#ifdef DEBUG
void wg_log_init(void);
void wg_log(const char *fmt, ...) __attribute__((format(printf, 1, 2)));
void wg_log_close(void);
#else
#define wg_log_init()   ((void)0)
#define wg_log(...)     ((void)0)
#define wg_log_close()  ((void)0)
#endif

#endif /* WG_LOG_H */
