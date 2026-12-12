/* town_scene.h — Isla Coral: el pueblo y el interior del Telar, antes de la
 * Reserva Norte. La posición vive en app->visit. */
#ifndef WG_TOWN_SCENE_H
#define WG_TOWN_SCENE_H

#include "walker.h"

typedef enum { TOWN_WALK = 0, TOWN_TALK, TOWN_MENU } TownPhase;

typedef struct {
    AppContext *app;
    TownPhase   phase;
    int    dialog, page;
    int    menu_sel;
    Walker walker;
} TownScene;

void    town_scene_init(TownScene *s, AppContext *app);
SceneId town_scene_update(TownScene *s, const WgInput *in, float dt);
void    town_scene_render(TownScene *s, float fps);

#endif /* WG_TOWN_SCENE_H */
