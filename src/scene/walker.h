/* walker.h — Andar por casillas: entrada, paso en curso, cámara y personajes.
 * Lo comparten el nivel y el pueblo. */
#ifndef WG_WALKER_H
#define WG_WALKER_H

#include "app.h"
#include "../psp/input.h"

#define WALKER_TILE 32

typedef struct {
    uint8_t *x, *y, *dir;     /* casilla y dirección: viven en quien las guarda */
    int   moving;
    int   from_x, from_y;
    float move_t;             /* 0..1 */
    int   steps;              /* alterna el pie */
    int   want_dir;           /* última dirección pulsada, o -1 */
} Walker;

typedef int (*WalkerSolid)(const void *ctx, int x, int y);

typedef enum { WALKER_IDLE = 0, WALKER_MOVING, WALKER_ARRIVED } WalkerState;

void walker_init(Walker *w, uint8_t *x, uint8_t *y, uint8_t *dir);

/* Avanza el paso en curso. ARRIVED solo en el frame en que pisa la casilla. */
WalkerState walker_update(Walker *w, const WgInput *in, float dt);

/* Empieza un paso hacia la dirección pulsada: 1 = en marcha, 0 = no se pulsa
 * nada, -1 = choca (se queda mirando hacia el obstáculo). */
int  walker_start(Walker *w, WalkerSolid solid, const void *ctx);

/* Casilla que tiene delante. */
void walker_facing(const Walker *w, int *x, int *y);

/* Posición en el mapa en píxeles, fotograma y fila con la que se ordena. */
void walker_pixel(const Walker *w, int *x, int *y);
int  walker_frame(const Walker *w);
int  walker_row(const Walker *w);

/* Esquina de la cámara que sigue al personaje sin salirse del mapa. */
void walker_camera(const Walker *w, const LevelMap *m, int *cam_x, int *cam_y);

/* Personaje con su sombra; (x,y) = esquina de su casilla en pantalla. */
void walker_draw_hero(const AppContext *app, int hero, int dir, int frame, int x, int y);
void walker_draw_npc(const AppContext *app, int sprite, int dir, int x, int y);
void walker_draw_doctor(const AppContext *app, int sprite, int dir, int x, int y);

#endif /* WG_WALKER_H */
