/* text.h — Texto y sprites 2D dibujados con el GU.
 *
 * A diferencia de pspDebugScreen (escritura por CPU, que PPSSPP no compone en
 * modo buffered), esto son quads texturizados que pasan por la GPU: se ven en
 * PPSSPP, en capturas y en hardware real.
 *
 * Fuentes: assets/font.raw (256x128 RGBA8888, rejilla 16x16 de glifos 16x16,
 * del sample gu/text del PSPSDK; mayúsculas de 9 px desde y+3) y
 * assets/font_small.raw (misma rejilla, píxel 5x7; mayúsculas de 7 px desde y+2).
 */
#ifndef WG_TEXT_H
#define WG_TEXT_H

/* Fija la textura de fuente (buffer 256x128 RGBA8888, alineado a 16 B). */
void wg_text_set_font(const void *font_rgba);

/* Fuente pequeña nativa (assets/font_small.raw, 5x7, de tools/build_font.py),
 * mismo formato. Mide las anchuras de sus glifos al fijarla. */
void wg_text_set_font_small(const void *font_rgba);

/* Prepara el estado del GU para dibujar 2D. Llamar dentro del frame
 * (entre wg_gfx_begin y wg_gfx_finish), después del 3D. */
void wg_text_begin(void);

/* Dibuja `str` en (x,y) con `color` (0xAABBGGRR), tamaño nativo (16 px alto). */
void wg_text_draw(int x, int y, unsigned int color, const char *str);

/* Igual, escalado. La escala se CUANTIZA para que el muestreo NEAREST no pierda
 * píxeles en la pantalla nativa: < 0,95 -> fuente pequeña 5x7 a 1:1 (mayúsculas
 * de 7 px; el glifo empieza ~2 px por debajo de y); >= 0,95 -> fuente grande al
 * entero más cercano (1,4 -> 1; 2,0 -> 2). */
void wg_text_draw_scaled(int x, int y, unsigned int color, const char *str, float scale);

/* Igual, sumando `track` px (negativo = más junto) tras cada carácter. La
 * fuente grande deja ~3 px entre mayúsculas: track -1 compacta sin deformar. */
void wg_text_draw_track(int x, int y, unsigned int color, const char *str, float scale, int track);

/* Ancho en píxeles que ocuparía `str` a la escala dada (para centrar). */
int wg_text_width(const char *str, float scale);
int wg_text_width_track(const char *str, float scale, int track);

/* Mayor escala NÍTIDA (2.0, 1.0 o 0.7 = fuente pequeña) <= maxsc con la que
 * `str` cabe en `w` px. Si ni la pequeña cabe, devuelve 0.7 (recorta el diseño). */
float wg_text_fit(const char *str, int w, float maxsc);

/* Texto partido por palabras en líneas de `w` px, separadas `line_h`; lo que
 * pase de `max_lines` no se dibuja. */
void wg_text_draw_wrapped(int x, int y, int w, int max_lines, int line_h,
                          unsigned int color, const char *str, float scale);

/* Iconos de botones de la PSP dentro de la fuente PEQUEÑA (9x9, pixel art,
 * tools/build_font.py). Se pintan como texto, en el color que se pida:
 *   wg_text_draw_scaled(x, y - 2, color, WG_GLIFO_CRUZ, 0.7f)  -> icono en y..y+8.
 * Mejor usar wg_ui_boton()/wg_ui_pista() (ui.h), que ya ponen color y posición. */
#define WG_GLIFO_CRUZ      "\x01"
#define WG_GLIFO_CIRCULO   "\x02"
#define WG_GLIFO_TRIANGULO "\x03"
#define WG_GLIFO_CUADRADO  "\x04"
#define WG_GLIFO_CRUCETA   "\x05"
#define WG_GLIFO_CRUCETA_V "\x06"   /* solo brazos arriba/abajo */
#define WG_GLIFO_CRUCETA_H "\x07"   /* solo brazos izquierda/derecha */

/* Dibuja una textura RGBA8888 (tw x th) en el rect destino (dx,dy,dw,dh),
 * modulada por `color` (usa 0xffffffff para color original). */
void wg_text_sprite(const void *tex, int tw, int th,
                    int dx, int dy, int dw, int dh, unsigned int color);

#endif /* WG_TEXT_H */
