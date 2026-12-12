/* explore_ui.h — Interfaz común de las zonas explorables: rótulo, verja, caja de
 * diálogo y pausa. Usar dentro del bloque 2D. */
#ifndef WG_EXPLORE_UI_H
#define WG_EXPLORE_UI_H

#include "app.h"

#define EXPLORE_COL_HUD 0xc7100d06u   /* rgba(6,13,16,.78) */

/* Nombre del mapa, arriba a la izquierda. */
void explore_draw_place(const LevelMap *m);

/* Verja cerrada en cada casilla de salida. */
void explore_draw_gate(const LevelMap *m, int cam_x, int cam_y);

typedef struct {
    unsigned int color;       /* borde y antetítulo */
    const char *kicker, *meta, *title, *text, *action;   /* ASCII */
    const char *cancel;       /* segunda opción, con ○; NULL = no hay */
} DialogBox;

#define EXPLORE_ALERT_SECS 0.6f

/* Aviso «!» sobre el personaje cuya casilla está en (x,y) de pantalla. */
void explore_draw_alert(int x, int y);

/* Caja de diálogo, abajo o (top) arriba para no tapar al protagonista. */
void explore_draw_dialog(const DialogBox *d, int top);

/* Menú de pausa de dos opciones: Continuar y `leave`. */
void explore_draw_pause(int sel, const char *leave);

#endif /* WG_EXPLORE_UI_H */
