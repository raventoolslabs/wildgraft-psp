/* ui.h — Primitivas 2D de relleno (paneles, barras, rejilla, gradientes,
 * cuadriláteros) dibujadas por GU, para la interfaz. Complementan a text.c:
 * se usan dentro del mismo bloque 2D (tras wg_text_begin, después del 3D).
 * Coordenadas de pantalla (0..480 / 0..272); color 0xAABBGGRR. */
#ifndef WG_UI_H
#define WG_UI_H

/* Rectángulo de color plano. */
void wg_ui_rect(int x, int y, int w, int h, unsigned int color);

/* Marco de `grosor` px por dentro del rect (x,y,w,h). */
void wg_ui_border(int x, int y, int w, int h, int grosor, unsigned int color);

/* Rectángulo con gradiente vertical (c0 arriba -> c1 abajo). */
void wg_ui_vgrad(int x, int y, int w, int h, unsigned int c0, unsigned int c1);

/* Cuadrilátero de color plano por sus 4 vértices en orden (p. ej. barra de
 * selección diagonal / paralelogramo). */
void wg_ui_quad(int x0, int y0, int x1, int y1, int x2, int y2, int x3, int y3,
                unsigned int color);

/* Rombo de color (semidiagonal `r`) centrado en (cx,cy). */
void wg_ui_rombo(int cx, int cy, int r, unsigned int color);

/* Rellena el rect (px,py,pw,ph) MENOS el hueco (hx,hy,hw,hh): marco opaco que
 * enmascara el desborde de un modelo 3D dibujado en el hueco sin taparlo. */
void wg_ui_marco_hueco(int px, int py, int pw, int ph,
                       int hx, int hy, int hw, int hh, unsigned int color);

/* Iconos de los botones de la PSP: pixel art 9x9 de la fuente pequeña (ver
 * WG_GLIFO_* en text.h) con su esquina superior izquierda en (x,y) y en su color
 * de siempre (✕ azul, ○ rojo, △ verde, □ rosa); la cruceta en gris claro.
 * START/SELECT son una pastilla con el texto en la fuente pequeña. */
typedef enum {
    WG_BOTON_CRUZ, WG_BOTON_CIRCULO, WG_BOTON_TRIANGULO, WG_BOTON_CUADRADO,
    WG_BOTON_CRUCETA,      /* cruceta entera (cualquier dirección) */
    WG_BOTON_CRUCETA_V,    /* resalta arriba/abajo  (p. ej. navegar filas) */
    WG_BOTON_CRUCETA_H,    /* resalta izquierda/derecha (p. ej. cambiar valor) */
    WG_BOTON_START, WG_BOTON_SELECT
} WgBoton;

/* Dibuja el icono y devuelve su ancho en px. */
int wg_ui_boton(int x, int y, WgBoton b);

/* Pista de controles "icono + texto" en la línea de texto que empieza en y
 * (misma y que se pasaría a wg_text_draw_scaled con `escala`); centra el icono
 * en la altura de las mayúsculas y avanza *x hasta después del texto (+12 px). */
void wg_ui_pista(int *x, int y, WgBoton b, const char *txt, unsigned int color, float escala);

/* Ancho que ocupa una pista (icono + 4 + texto, sin los 12 px de separación),
 * para alinear una fila de pistas a la derecha: la x inicial es
 * borde - suma(anchos) - 12 * (n - 1). */
int  wg_ui_pista_ancho(WgBoton b, const char *txt, float escala);

#endif /* WG_UI_H */
