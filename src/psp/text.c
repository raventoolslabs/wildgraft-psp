/* text.c — Texto y sprites 2D con el GU. Basado en el sample gu/text del
 * PSPSDK (McZonk, licencia BSD). */
#include "text.h"
#include <pspgu.h>
#include <pspgum.h>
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

static const void *s_font = 0;

typedef struct {
    float s, t;
    unsigned int c;
    float x, y, z;
} TextVtx;

void wg_text_set_font(const void *font_rgba) {
    s_font = font_rgba;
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

int wg_text_width(const char *str, float scale) {
    int w = 0;
    for (const char *p = str; p && *p; ++p) {
        unsigned char c = (unsigned char)*p;
        if (c < 32 || c >= 128) c = 0;
        w += s_fontwidth[c];
    }
    return (int)(w * scale);
}

static void draw_str(int x, int y, unsigned int color, const char *str, float scale) {
    if (!s_font || !str) return;
    int len = (int)strlen(str);
    if (!len) return;

    /* Textura de fuente (crisp con NEAREST). */
    sceGuTexImage(0, 256, 128, 256, s_font);
    sceGuTexScale(1.0f / 256.0f, 1.0f / 128.0f);
    sceGuTexFilter(GU_NEAREST, GU_NEAREST);

    TextVtx *v = (TextVtx *)sceGuGetMemory(sizeof(TextVtx) * 2 * len);
    float fx = (float)x;
    float h = 16.0f * scale;

    for (int i = 0; i < len; i++) {
        unsigned char c = (unsigned char)str[i];
        if (c < 32 || c >= 128) c = 0;
        int tx = (c & 0x0F) << 4;
        int ty = (c & 0xF0);
        int fw = s_fontwidth[c];
        int pad = (16 - fw) >> 1;

        TextVtx *v0 = &v[i * 2 + 0];
        TextVtx *v1 = &v[i * 2 + 1];
        v0->s = (float)(tx + pad);  v0->t = (float)ty;
        v0->c = color;              v0->x = fx;  v0->y = (float)y;  v0->z = 0.0f;
        v1->s = (float)(tx + 16 - pad); v1->t = (float)(ty + 16);
        v1->c = color;              v1->x = fx + fw * scale; v1->y = y + h; v1->z = 0.0f;

        fx += fw * scale;
    }
    sceGumDrawArray(GU_SPRITES,
                    GU_TEXTURE_32BITF | GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_2D,
                    len * 2, 0, v);
}

void wg_text_draw(int x, int y, unsigned int color, const char *str) {
    draw_str(x, y, color, str, 1.0f);
}

void wg_text_draw_scaled(int x, int y, unsigned int color, const char *str, float scale) {
    draw_str(x, y, color, str, scale);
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
