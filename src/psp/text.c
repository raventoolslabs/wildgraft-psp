/* text.c — Texto y sprites 2D con el GU. Basado en el sample gu/text del
 * PSPSDK (McZonk, licencia BSD). */
#include "text.h"
#include <pspgu.h>
#include <pspgum.h>
#include <stdio.h>
#include <string.h>

/* Anchura por carácter (fuente de ancho variable del sample gu/text). */
static const int s_fontwidth[128] = {
    10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10,
    10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10,
    10,  6,  8, 10, 10, 10, 10,  6, 10, 10, 10, 10,  6, 10,  6, 10,
    10, 10, 10, 10, 10, 10, 10, 10, 10, 10,  6,  6, 10, 10, 10, 10,
    16, 10, 10, 10, 10, 10, 10, 10, 10,  6,  8, 10,  8, 10, 10, 10,
    10, 10, 10, 10, 10, 10, 10, 12, 10, 10, 10, 10, 10, 10,  8, 10,
     6,  8,  8,  8,  8,  8,  6,  8,  8,  6,  6,  8,  6, 10,  8,  8,
     8,  8,  8,  8,  8,  8,  8, 12,  8,  8,  8,  8,  8, 10,  8, 12
};

static const void *s_font = 0;        /* grande: 16 px, ancho s_fontwidth */
static const void *s_font_small = 0;  /* pequeña nativa: 5x7, ancho medido */
static unsigned char s_small_w[128];

/* Geometría de la fuente pequeña (tools/build_font.py): el glifo empieza en la
 * fila 2 de su celda 16x16; se dibujan SMALL_H filas (mayúsculas + descendentes). */
#define SMALL_H 12

typedef struct {
    float s, t;
    unsigned int c;
    float x, y, z;
} TextVtx;

void wg_text_set_font(const void *font_rgba) {
    s_font = font_rgba;
}

void wg_text_set_font_small(const void *font_rgba) {
    s_font_small = font_rgba;
    if (!font_rgba) return;
    /* Anchura proporcional = última columna con alfa + 1 px de separación. */
    const unsigned int *px = (const unsigned int *)font_rgba;
    for (int c = 0; c < 128; c++) {
        int tx = (c & 0x0F) << 4, ty = (c & 0xF0), w = 0;
        for (int y = 0; y < 16; y++)
            for (int x = 0; x < 16; x++)
                if ((px[(ty + y) * 256 + tx + x] >> 24) && x + 1 > w) w = x + 1;
        s_small_w[c] = (unsigned char)(w + 1);
    }
    s_small_w[' '] = 4;
}

/* Cuantiza la escala pedida a algo que el muestreo NEAREST pinte SIN perder
 * píxeles en la pantalla nativa 480x272:
 *   escala < 0,95 (y hay fuente pequeña) -> fuente pequeña 1:1 (devuelve 0);
 *   si no -> fuente grande al entero más cercano (1, 2, 3...).
 * Escalar a 0,7 la fuente grande se salta filas (la T se ve como I) y a 1,4 las
 * duplica de forma irregular; en PPSSPP no se nota por su resolución interna. */
static int escala_entera(float scale) {
    if (scale < 0.95f && s_font_small) return 0;
    int k = (int)(scale + 0.5f);
    return k < 1 ? 1 : k;
}

/* Código de glifo válido: ascii imprimible; en la fuente pequeña también los
 * iconos 1..31 (WG_GLIFO_*). El resto -> 0 (glifo "desconocido"). */
static unsigned char glifo(unsigned char c, int k) {
    if (c >= 128 || (c < 32 && k != 0)) return 0;
    return c;
}

static int ancho_glifo(unsigned char c, int k) {
    c = glifo(c, k);
    return k == 0 ? s_small_w[c] : s_fontwidth[c] * k;
}

void wg_text_begin(void) {
    sceGuDisable(GU_DEPTH_TEST);     /* el 2D va por encima del 3D */
    sceGuDisable(GU_LIGHTING);
    sceGuDisable(GU_CULL_FACE);
    sceGuEnable(GU_BLEND);
    sceGuBlendFunc(GU_ADD, GU_SRC_ALPHA, GU_ONE_MINUS_SRC_ALPHA, 0, 0);
    sceGuEnable(GU_TEXTURE_2D);
    sceGuTexMode(GU_PSM_8888, 0, 0, 0);
    sceGuTexFunc(GU_TFX_MODULATE, GU_TCC_RGBA);
    sceGuTexEnvColor(0);
    sceGuTexOffset(0.0f, 0.0f);
    sceGuTexWrap(GU_REPEAT, GU_REPEAT);
}

int wg_text_width_track(const char *str, float scale, int track) {
    int k = escala_entera(scale), w = 0;
    for (const char *p = str; p && *p; ++p)
        w += ancho_glifo((unsigned char)*p, k) + track;
    return w;
}

int wg_text_width(const char *str, float scale) {
    return wg_text_width_track(str, scale, 0);
}

float wg_text_fit(const char *str, int w, float maxsc) {
    static const float ESC[3] = { 2.0f, 1.0f, 0.7f };
    for (int i = 0; i < 3; i++)
        if (ESC[i] <= maxsc + 0.01f && wg_text_width(str, ESC[i]) <= w) return ESC[i];
    return 0.7f;
}

static void draw_str(int x, int y, unsigned int color, const char *str, float scale, int track) {
    int k = escala_entera(scale);
    const void *font = k == 0 ? s_font_small : s_font;
    if (!font || !str) return;
    int len = (int)strlen(str);
    if (!len) return;

    /* Textura de fuente, siempre a escala entera con NEAREST: nítida. */
    sceGuTexImage(0, 256, 128, 256, font);
    sceGuTexScale(1.0f / 256.0f, 1.0f / 128.0f);
    sceGuTexFilter(GU_NEAREST, GU_NEAREST);

    TextVtx *v = (TextVtx *)sceGuGetMemory(sizeof(TextVtx) * 2 * len);
    float fx = (float)x;

    for (int i = 0; i < len; i++) {
        unsigned char c = (unsigned char)str[i];
        c = glifo(c, k);
        int tx = (c & 0x0F) << 4;
        int ty = (c & 0xF0);
        int s0, s1, t0, t1, dw, dh;
        if (k == 0) {                     /* pequeña: glifo desde x=0, 1:1 */
            dw = s_small_w[c];
            s0 = tx; s1 = tx + dw; t0 = ty; t1 = ty + SMALL_H; dh = SMALL_H;
        } else {                          /* grande: centrada en su celda, xk */
            int fw = s_fontwidth[c];
            int pad = (16 - fw) >> 1;
            s0 = tx + pad; s1 = tx + 16 - pad; t0 = ty; t1 = ty + 16;
            dw = fw * k; dh = 16 * k;
        }

        TextVtx *v0 = &v[i * 2 + 0];
        TextVtx *v1 = &v[i * 2 + 1];
        v0->s = (float)s0;  v0->t = (float)t0;
        v0->c = color;      v0->x = fx;  v0->y = (float)y;  v0->z = 0.0f;
        v1->s = (float)s1;  v1->t = (float)t1;
        v1->c = color;      v1->x = fx + dw; v1->y = (float)(y + dh); v1->z = 0.0f;

        fx += dw + track;
    }
    sceGumDrawArray(GU_SPRITES,
                    GU_TEXTURE_32BITF | GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_2D,
                    len * 2, 0, v);
}

void wg_text_draw(int x, int y, unsigned int color, const char *str) {
    draw_str(x, y, color, str, 1.0f, 0);
}

void wg_text_draw_scaled(int x, int y, unsigned int color, const char *str, float scale) {
    draw_str(x, y, color, str, scale, 0);
}

void wg_text_draw_track(int x, int y, unsigned int color, const char *str, float scale, int track) {
    draw_str(x, y, color, str, scale, track);
}

void wg_text_draw_wrapped(int x, int y, int w, int max_lines, int line_h,
                          unsigned int color, const char *str, float scale) {
    char line[96];
    int n = 0, lines = 0;
    const char *p = str;
    while (*p && lines < max_lines) {
        const char *q = p;
        while (*q && *q != ' ') q++;
        char probe[96];
        snprintf(probe, sizeof probe, "%.*s%s%.*s", n, line, n ? " " : "", (int)(q - p), p);
        if (n && wg_text_width(probe, scale) > w) {
            line[n] = '\0';
            draw_str(x, y + lines * line_h, color, line, scale, 0);
            lines++;
            n = 0;
            continue;
        }
        strcpy(line, probe);
        n = (int)strlen(line);
        p = *q ? q + 1 : q;
    }
    if (n && lines < max_lines) draw_str(x, y + lines * line_h, color, line, scale, 0);
}

void wg_text_sprite(const void *tex, int tw, int th,
                    int dx, int dy, int dw, int dh, unsigned int color) {
    if (!tex) return;
    sceGuTexImage(0, tw, th, tw, tex);
    sceGuTexScale(1.0f / (float)tw, 1.0f / (float)th);
    sceGuTexFilter(GU_LINEAR, GU_LINEAR);

    TextVtx *v = (TextVtx *)sceGuGetMemory(sizeof(TextVtx) * 2);
    v[0].s = 0.0f;        v[0].t = 0.0f;        v[0].c = color;
    v[0].x = (float)dx;   v[0].y = (float)dy;   v[0].z = 0.0f;
    v[1].s = (float)tw;   v[1].t = (float)th;   v[1].c = color;
    v[1].x = (float)(dx + dw); v[1].y = (float)(dy + dh); v[1].z = 0.0f;

    sceGumDrawArray(GU_SPRITES,
                    GU_TEXTURE_32BITF | GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_2D,
                    2, 0, v);
}
