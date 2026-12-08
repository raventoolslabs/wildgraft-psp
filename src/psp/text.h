/* text.h — Texto y sprites 2D dibujados con el GU.
 *
 * A diferencia de pspDebugScreen (escritura por CPU, que PPSSPP no compone en
 * modo buffered), esto son quads texturizados que pasan por la GPU: se ven en
 * PPSSPP, en capturas y en hardware real.
 *
 * La fuente es assets/font.raw (256x128 RGBA8888, rejilla 16x16 de glifos 16x16,
 * del sample gu/text del PSPSDK).
 */
#ifndef WG_TEXT_H
#define WG_TEXT_H

/* Fija la textura de fuente (buffer 256x128 RGBA8888, alineado a 16 B). */
void wg_text_set_font(const void *font_rgba);

/* Prepara el estado del GU para dibujar 2D. Llamar dentro del frame
 * (entre wg_gfx_begin y wg_gfx_finish), después del 3D. */
void wg_text_begin(void);

/* Dibuja `str` en (x,y) con `color` (0xAABBGGRR), tamaño nativo (16 px alto). */
void wg_text_draw(int x, int y, unsigned int color, const char *str);

/* Igual, escalado (scale=2.0 -> doble). Para títulos/cabeceras. */
void wg_text_draw_scaled(int x, int y, unsigned int color, const char *str, float scale);

/* Ancho en píxeles que ocuparía `str` a la escala dada (para centrar). */
int wg_text_width(const char *str, float scale);

/* Dibuja una textura RGBA8888 (tw x th) en el rect destino (dx,dy,dw,dh),
 * modulada por `color` (usa 0xffffffff para color original). */
void wg_text_sprite(const void *tex, int tw, int th,
                    int dx, int dy, int dw, int dh, unsigned int color);

#endif /* WG_TEXT_H */
