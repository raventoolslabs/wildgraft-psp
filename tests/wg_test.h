/* wg_test.h — Micro-framework de aserciones para los tests nativos (PC). */
#ifndef WG_TEST_H
#define WG_TEST_H

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifndef WG_ASSETS_DIR
#define WG_ASSETS_DIR "assets"
#endif

/* Carga un fichero completo en un buffer malloc'd. Devuelve NULL si falla.
 * `*out_size` recibe el tamaño. El llamante hace free(). */
#if defined(__GNUC__)
__attribute__((unused))
#endif
static unsigned char *wg_read_file(const char *relpath, long *out_size) {
    char path[512];
    snprintf(path, sizeof(path), "%s/%s", WG_ASSETS_DIR, relpath);
    FILE *f = fopen(path, "rb");
    if (!f) { printf("  no se pudo abrir %s\n", path); return NULL; }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    unsigned char *buf = (unsigned char *)malloc(n > 0 ? (size_t)n : 1);
    if (buf && n > 0 && fread(buf, 1, (size_t)n, f) != (size_t)n) {
        free(buf); buf = NULL;
    }
    fclose(f);
    if (out_size) *out_size = n;
    return buf;
}

static int wg_tests_run = 0;
static int wg_tests_failed = 0;

#define CHECK(cond) do {                                             \
    wg_tests_run++;                                                  \
    if (!(cond)) {                                                   \
        wg_tests_failed++;                                           \
        printf("  FAIL %s:%d  %s\n", __FILE__, __LINE__, #cond);     \
    }                                                                \
} while (0)

#define CHECK_EQ_INT(a, b) do {                                      \
    wg_tests_run++;                                                  \
    long _a = (long)(a), _b = (long)(b);                             \
    if (_a != _b) {                                                  \
        wg_tests_failed++;                                           \
        printf("  FAIL %s:%d  %s == %s  (%ld != %ld)\n",             \
               __FILE__, __LINE__, #a, #b, _a, _b);                  \
    }                                                                \
} while (0)

#define WG_TEST_REPORT(name) do {                                    \
    printf("[%s] %d checks, %d fallos\n", name,                      \
           wg_tests_run, wg_tests_failed);                           \
    return wg_tests_failed == 0 ? 0 : 1;                             \
} while (0)

#endif /* WG_TEST_H */
