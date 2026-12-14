/* gfx.h — Capa de render sobre sceGu/sceGum (pipeline fijo, sin shaders). */
#ifndef WG_GFX_H
#define WG_GFX_H

#include "../core/mesh.h"
#include "../core/montaje.h"

#define WG_SCR_W 480
#define WG_SCR_H 272

void wg_gfx_init(void);
void wg_gfx_term(void);

/* Display list, para el vigilante de cuelgues. */
const void *wg_gfx_list(int *size);

/* Inicio de frame: arranca la display list, fija el buffer de dibujo y limpia. */
void wg_gfx_begin(void);

/* Cámara: proyección en perspectiva + vista mirando de `eye` a `center`. */
void wg_gfx_camera(const float eye[3], const float center[3]);

/* Cámara que confina una criatura a una caja de pantalla (x,y,w,h) sin tocar el
 * viewport global (robusta a la resolución interna de PPSSPP): scissor + proyección
 * descentrada. Dibuja después con wg_gfx_draw_montaje; al terminar todas las cajas,
 * wg_gfx_scissor_full. */
void wg_gfx_camera_caja(const float eye[3], const float center[3],
                        int x, int y, int w, int h);
void wg_gfx_scissor_full(void);

/* Restaura el estado 3D tras el overlay 2D (para dibujar 2D de fondo, luego 3D
 * encima, y presentar). No abre lista ni limpia. */
void wg_gfx_resume_3d(void);

/* Opciones de wg_gfx_draw_montaje. */
#define WG_DIBUJO_SOMBRA   1   /* sombra difusa bajo la criatura (sobre y=0) */
#define WG_DIBUJO_CONTORNO 2   /* contorno cel-shading (casco invertido) */
#define WG_DIBUJO_SUELO    4   /* disco de suelo (pedestal lima) bajo la criatura */

/* Dibuja una criatura montada (ver core/montaje.h) con su base en `pos`,
 * girada `rot_y` radianes en Y y escalada `scale` (unidades de modelo -> mundo;
 * usar montaje_escala_alto/lado para elegirla), con luz real del GU y la pose
 * idle del instante `t` (segundos; 0 = reposo). `flags` = WG_DIBUJO_*. */
void wg_gfx_draw_montaje(const Montaje *m, const float pos[3], float rot_y, float scale,
                         float t, int flags);

/* Dibuja un montaje llenando la caja de pantalla (x,y,w,h): lo escala para que
 * quepa de alto y de ancho (girando) y encuadra la cámara en su centro. Usa
 * wg_gfx_camera_caja: al terminar todas las cajas, wg_gfx_scissor_full. */
void wg_gfx_draw_montaje_en_caja(const Montaje *m, int x, int y, int w, int h,
                                 float rot_y, float t, int flags);

/* Como la anterior, pero a tamaño PERCIBIDO fijo: la media geométrica del ancho
 * visible (con ese giro) y el alto mide `size` altos de caja, sin salirse de
 * ella ni acercarse demasiado a la cámara. Varias criaturas con el mismo `size`
 * se sienten del mismo tamaño aunque una sea alta (alas) y otra alargada.
 * `cam_dist` (>= 1) aleja la cámara y cierra el campo de visión en la misma
 * proporción: mismo tamaño, perspectiva más plana (se ve entera aunque un
 * extremo apunte a la cámara). 1 = perspectiva normal. */
void wg_gfx_draw_montaje_en_caja_tam(const Montaje *m, int x, int y, int w, int h,
                                     float rot_y, float t, int flags, float size,
                                     float cam_dist);

/* Como la anterior, pero de pie sobre un fondo pintado: la cámara mira desde
 * `pitch` radianes por encima de la horizontal (la del suelo del fondo) y el suelo
 * bajo el centro del modelo cae en la fila `feet_y` de la pantalla, sea cual sea
 * la bestia. Encoge el modelo si no cabe entre esa fila y el borde de arriba.
 * Si `clip_y` > 0 (fila desde la que algo opaco la tapa), sube los pies lo justo
 * para que se vea el 70 % de su altura (y al menos 48 px). */
void wg_gfx_draw_montaje_en_suelo(const Montaje *m, int x, int y, int w, int h,
                                  float rot_y, float t, int flags, float size,
                                  float cam_dist, float pitch, int feet_y, int clip_y);

/* Dibuja un array de vértices indexado ya en espacio-mundo (int16), para el
 * suelo u otros elementos estáticos. */
void wg_gfx_draw_raw(const void *vertices, const unsigned short *indices,
                     int index_count, float scale);

/* Dibuja un suelo (quad en y=0) de semilado `scale` unidades de mundo.
 * Mantén `scale` <= ~2.5 para que no cruce el near-plane al orbitar. */
void wg_gfx_draw_floor(float scale);

/* Termina el render 3D (finish + sync). Tras esto el buffer de dibujo contiene
 * la escena y se puede superponer texto. Devuelve el offset del buffer de
 * dibujo (para pspDebugScreenSetOffset). */
int wg_gfx_finish(void);

/* Presenta el buffer de dibujo en pantalla (espera vblank y hace swap). */
void wg_gfx_present(void);

#endif /* WG_GFX_H */
