/* sprite.c — Sprites y mapas T8 con el GU (ver sprite.h). */
#include "sprite.h"
#include "gfx.h"
#include <pspgu.h>
#include <pspgum.h>

#define STRIP_W 512
#define STRIP_H 544
#define HALF_H  (STRIP_H / 2)   /* el GU no admite texturas de más de 512 de alto */
#define SLICE_W 64              /* tiras estrechas: aprovechan la caché de texturas */

typedef struct {
    unsigned short u, v;
    short x, y, z;
} SpriteVtx;
typedef char assert_sprite_vtx[(sizeof(SpriteVtx) == 10) ? 1 : -1];

static void begin_t8(const void *clut) {
    sceGuClutMode(GU_PSM_8888, 0, 0xff, 0);
    sceGuClutLoad(256 / 8, clut);
    sceGuTexMode(GU_PSM_T8, 0, 0, 1);
    sceGuTexFunc(GU_TFX_REPLACE, GU_TCC_RGBA);
    sceGuTexFilter(GU_NEAREST, GU_NEAREST);
}

/* Estado que esperan text.c y ui.c (el de wg_text_begin). */
static void end_t8(void) {
    sceGuTexMode(GU_PSM_8888, 0, 0, 0);
    sceGuTexFunc(GU_TFX_MODULATE, GU_TCC_RGBA);
}

static void draw_slices(int sx, int sy, int w, int h, int dx, int dy, int k) {
    if (dx < 0) { int c = (-dx + k - 1) / k; sx += c; w -= c; dx += c * k; }
    if (dy < 0) { int c = (-dy + k - 1) / k; sy += c; h -= c; dy += c * k; }
    if (dx + w * k > WG_SCR_W) w = (WG_SCR_W - dx + k - 1) / k;
    if (dy + h * k > WG_SCR_H) h = (WG_SCR_H - dy + k - 1) / k;
    if (w <= 0 || h <= 0) return;

    int n = (w + SLICE_W - 1) / SLICE_W;
    SpriteVtx *v = (SpriteVtx *)sceGuGetMemory((int)sizeof(SpriteVtx) * 2 * n);
    for (int i = 0; i < n; i++) {
        int x0 = i * SLICE_W, x1 = x0 + SLICE_W < w ? x0 + SLICE_W : w;
        SpriteVtx *a = &v[i * 2], *b = a + 1;
        a->u = (unsigned short)(sx + x0); a->v = (unsigned short)sy;
        a->x = (short)(dx + x0 * k);      a->y = (short)dy;           a->z = 0;
        b->u = (unsigned short)(sx + x1); b->v = (unsigned short)(sy + h);
        b->x = (short)(dx + x1 * k);      b->y = (short)(dy + h * k); b->z = 0;
    }
    sceGumDrawArray(GU_SPRITES, GU_TEXTURE_16BIT | GU_VERTEX_16BIT | GU_TRANSFORM_2D,
                    n * 2, 0, v);
}

void wg_sprite_t8(const void *clut, const void *pixels, int tw, int th,
                  int sx, int sy, int w, int h, int dx, int dy, int k) {
    if (!clut || !pixels) return;
    begin_t8(clut);
    sceGuTexImage(0, tw, th, tw, pixels);
    draw_slices(sx, sy, w, h, dx, dy, k);
    end_t8();
}

void wg_sprite_map(const void *raw, int cam_x, int cam_y) {
    if (!raw) return;
    const unsigned char *pixels = (const unsigned char *)raw + WG_CLUT_BYTES;
    begin_t8(raw);
    for (int s = 0; s < 2; s++) {
        int x0 = cam_x > s * STRIP_W ? cam_x : s * STRIP_W;
        int x1 = cam_x + WG_SCR_W < (s + 1) * STRIP_W ? cam_x + WG_SCR_W : (s + 1) * STRIP_W;
        if (x0 >= x1) continue;
        for (int half = 0; half < 2; half++) {
            int y0 = cam_y > half * HALF_H ? cam_y : half * HALF_H;
            int y1 = cam_y + WG_SCR_H < (half + 1) * HALF_H ? cam_y + WG_SCR_H : (half + 1) * HALF_H;
            if (y0 >= y1) continue;
            /* HALF_H es múltiplo de 8: cae en un límite de bloque del swizzle. */
            sceGuTexImage(0, STRIP_W, 512, STRIP_W,
                          pixels + STRIP_W * (STRIP_H * s + HALF_H * half));
            draw_slices(x0 - s * STRIP_W, y0 - half * HALF_H, x1 - x0, y1 - y0,
                        x0 - cam_x, y0 - cam_y, 1);
        }
    }
    end_t8();
}
