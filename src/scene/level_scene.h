/* level_scene.h — Explorar la reserva por casillas, según
 * input/mock/Nivel Reserva.html: los rivales que te ven te retan. */
#ifndef WG_LEVEL_SCENE_H
#define WG_LEVEL_SCENE_H

#include "app.h"
#include "../psp/input.h"

typedef enum { LEVEL_WALK = 0, LEVEL_ALERT, LEVEL_DIALOG, LEVEL_MENU } LevelPhase;
typedef enum { DLG_CHALLENGE = 0, DLG_WON, DLG_TALK, DLG_CLEAR } LevelDialog;

typedef struct {
    AppContext *app;
    LevelPhase  phase;
    LevelDialog dialog;
    int   rival;          /* protagonista del aviso o del diálogo */
    int   menu_sel;
    float alert_t;

    /* Paso en curso: de (from_x,from_y) a la casilla de Progress. */
    int   moving;
    int   from_x, from_y;
    float move_t;         /* 0..1 */
    int   steps;          /* alterna el pie */
    int   want_dir;       /* última dirección pulsada */
} LevelScene;

void    level_scene_init(LevelScene *s, AppContext *app);
SceneId level_scene_update(LevelScene *s, const WgInput *in, float dt);
void    level_scene_render(LevelScene *s, float fps);

#endif /* WG_LEVEL_SCENE_H */
