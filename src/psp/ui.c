/* ui.c — Primitivas 2D de relleno por GU (ver ui.h). Mismo patrón que text.c
 * (sceGuGetMemory + sceGumDrawArray en GU_TRANSFORM_2D), pero SIN textura: se
 * desactiva GU_TEXTURE_2D para el relleno y se reactiva al salir, de modo que el
 * texto dibujado después (que sí texturiza) siga funcionando. */
#include "ui.h"
#include "text.h"
#include <pspgu.h>
#include <pspgum.h>

/* Vértice solo color+posición: GU_COLOR_8888 | GU_VERTEX_32BITF. */
typedef struct {
    unsigned int c;
    float x, y, z;
} UiVtx;

static void quad_cols(float x0, float y0, unsigned int c0,
                      float x1, float y1, unsigned int c1,
                      float x2, float y2, unsigned int c2,
                      float x3, float y3, unsigned int c3) {
    /* Cuadrilátero (0,1,2,3) en orden -> 2 triángulos (0,1,2)+(0,2,3). */
    sceGuDisable(GU_TEXTURE_2D);
    UiVtx *v = (UiVtx *)sceGuGetMemory(sizeof(UiVtx) * 6);
    const float X[4] = { x0, x1, x2, x3 };
    const float Y[4] = { y0, y1, y2, y3 };
    const unsigned int C[4] = { c0, c1, c2, c3 };
    const int idx[6] = { 0, 1, 2, 0, 2, 3 };
    for (int i = 0; i < 6; i++) {
        int k = idx[i];
        v[i].c = C[k]; v[i].x = X[k]; v[i].y = Y[k]; v[i].z = 0.0f;
    }
    sceGumDrawArray(GU_TRIANGLES,
                    GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_2D, 6, 0, v);
    sceGuEnable(GU_TEXTURE_2D);
}

void wg_ui_rect(int x, int y, int w, int h, unsigned int color) {
    float x0 = (float)x, y0 = (float)y, x1 = (float)(x + w), y1 = (float)(y + h);
    quad_cols(x0, y0, color, x1, y0, color, x1, y1, color, x0, y1, color);
}

void wg_ui_border(int x, int y, int w, int h, int t, unsigned int color) {
    if (t <= 0) return;
    wg_ui_rect(x, y, w, t, color);                 /* arriba */
    wg_ui_rect(x, y + h - t, w, t, color);         /* abajo */
    wg_ui_rect(x, y + t, t, h - 2 * t, color);     /* izquierda */
    wg_ui_rect(x + w - t, y + t, t, h - 2 * t, color); /* derecha */
}

void wg_ui_vgrad(int x, int y, int w, int h, unsigned int c0, unsigned int c1) {
    float x0 = (float)x, y0 = (float)y, x1 = (float)(x + w), y1 = (float)(y + h);
    quad_cols(x0, y0, c0, x1, y0, c0, x1, y1, c1, x0, y1, c1);
}

void wg_ui_rombo(int cx, int cy, int r, unsigned int color) {
    wg_ui_quad(cx, cy - r, cx + r, cy, cx, cy + r, cx - r, cy, color);
}

void wg_ui_marco_hueco(int px, int py, int pw, int ph,
                       int hx, int hy, int hw, int hh, unsigned int color) {
    wg_ui_rect(px, py, pw, hy - py, color);                     /* arriba */
    wg_ui_rect(px, hy + hh, pw, (py + ph) - (hy + hh), color);  /* abajo */
    wg_ui_rect(px, hy, hx - px, hh, color);                     /* izquierda */
    wg_ui_rect(hx + hw, hy, (px + pw) - (hx + hw), hh, color);  /* derecha */
}

void wg_ui_quad(int x0, int y0, int x1, int y1, int x2, int y2, int x3, int y3,
                unsigned int color) {
    quad_cols((float)x0, (float)y0, color, (float)x1, (float)y1, color,
              (float)x2, (float)y2, color, (float)x3, (float)y3, color);
}

/* Colores de los botones (0xAABBGGRR). */
#define COL_CRUZ      0xffeeb08au   /* #8ab0ee azul */
#define COL_CIRCULO   0xff6a6af0u   /* #f06a6a rojo */
#define COL_TRIANGULO 0xffa0d65au   /* #5ad6a0 verde */
#define COL_CUADRADO  0xffc88ae8u   /* #e88ac8 rosa */
#define COL_CRUCETA   0xffd0d4ccu   /* gris claro */
#define COL_PASTILLA  0xff4a4f45u   /* fondo de START/SELECT */
#define COL_CRUCETA_OFF 0xff4a4f45u /* brazos no usados de la cruceta */

int wg_ui_boton(int x, int y, WgBoton b) {
    /* El glifo empieza 2 filas por debajo de la y del texto (FILA_SUP). */
    switch (b) {
    case WG_BOTON_CRUZ:      wg_text_draw_scaled(x, y - 2, COL_CRUZ,      WG_GLIFO_CRUZ,      0.7f); return 9;
    case WG_BOTON_CIRCULO:   wg_text_draw_scaled(x, y - 2, COL_CIRCULO,   WG_GLIFO_CIRCULO,   0.7f); return 9;
    case WG_BOTON_TRIANGULO: wg_text_draw_scaled(x, y - 2, COL_TRIANGULO, WG_GLIFO_TRIANGULO, 0.7f); return 9;
    case WG_BOTON_CUADRADO:  wg_text_draw_scaled(x, y - 2, COL_CUADRADO,  WG_GLIFO_CUADRADO,  0.7f); return 9;
    case WG_BOTON_CRUCETA:   wg_text_draw_scaled(x, y - 2, COL_CRUCETA,   WG_GLIFO_CRUCETA,   0.7f); return 9;
    case WG_BOTON_CRUCETA_V:
    case WG_BOTON_CRUCETA_H:                    /* cruceta apagada + brazos resaltados */
        wg_text_draw_scaled(x, y - 2, COL_CRUCETA_OFF, WG_GLIFO_CRUCETA, 0.7f);
        wg_text_draw_scaled(x, y - 2, COL_CRUCETA,
                            b == WG_BOTON_CRUCETA_V ? WG_GLIFO_CRUCETA_V : WG_GLIFO_CRUCETA_H, 0.7f);
        return 9;
    case WG_BOTON_START:
    case WG_BOTON_SELECT: {
        const char *t = (b == WG_BOTON_START) ? "START" : "SELECT";
        int w = wg_text_width(t, 0.7f) + 4;     /* fuente pequeña */
        wg_ui_rect(x, y - 1, w, 11, COL_PASTILLA);
        wg_text_draw_scaled(x + 3, y - 1, COL_CRUCETA, t, 0.7f);
        return w;
    }
    }
    return 0;
}

int wg_ui_pista_ancho(WgBoton b, const char *txt, float escala) {
    int wb = 9;
    if (b == WG_BOTON_START)  wb = wg_text_width("START", 0.7f) + 4;
    if (b == WG_BOTON_SELECT) wb = wg_text_width("SELECT", 0.7f) + 4;
    return wb + 4 + wg_text_width(txt, escala);
}

void wg_ui_pista(int *x, int y, WgBoton b, const char *txt, unsigned int color, float escala) {
    /* Mayúsculas: fuente pequeña de y+2 a y+8; grande de y+3 a y+11 (x entero). */
    int k = (escala < 0.95f) ? 0 : (int)(escala + 0.5f);
    int centro = (k == 0) ? y + 5 : y + 3 + (9 * k) / 2;
    *x += wg_ui_boton(*x, centro - 4, b) + 4;
    wg_text_draw_scaled(*x, y, color, txt, escala);
    *x += wg_text_width(txt, escala) + 12;
}
