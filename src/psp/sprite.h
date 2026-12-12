/* sprite.h — Texturas T8 con paleta (swizzle) para personajes y mapas 2D.
 * Las genera tools/build_level.py. Usar dentro del bloque 2D (wg_text_begin). */
#ifndef WG_SPRITE_H
#define WG_SPRITE_H

#define WG_CLUT_BYTES 1024

/* Recorte (sx,sy,w,h) de una textura T8 de tw x th en (dx,dy), ampliado `k`
 * veces (entero: NEAREST sin perder píxeles). Recorta contra la pantalla. */
void wg_sprite_t8(const void *clut, const void *pixels, int tw, int th,
                  int sx, int sy, int w, int h, int dx, int dy, int k);

/* Mapa de 960x544 (CLUT + dos franjas de 512x544) con la esquina superior
 * izquierda de la pantalla en (cam_x,cam_y), que deben caer dentro del mapa. */
void wg_sprite_map(const void *raw, int cam_x, int cam_y);

#endif /* WG_SPRITE_H */
