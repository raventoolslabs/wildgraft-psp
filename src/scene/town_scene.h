/* town_scene.h — Isla Coral, el interior del Telar y la taquilla de la reserva.
 * La posición es la de app_place. */
#ifndef WG_TOWN_SCENE_H
#define WG_TOWN_SCENE_H

#include "walker.h"

typedef enum {
    TOWN_WALK = 0, TOWN_TALK, TOWN_MENU,
    TOWN_ALERT,         /* el rival te ha visto */
    TOWN_HEALER,        /* diálogo de la cápsula de curación */
    TOWN_GLOW,          /* la cápsula en marcha */
    TOWN_LEAVE          /* el rival vencido se va por el torno */
} TownPhase;
typedef enum { HEALER_ASK = 0, HEALER_DONE, HEALER_FULL } HealerStep;

typedef struct {
    AppContext *app;
    TownPhase   phase;
    HealerStep  healer;
    int    dialog, page;
    int    menu_sel;
    int    rival;       /* índice de su personaje cuando hay encuentro */
    float  timer;
    Walker walker;
} TownScene;

void    town_scene_init(TownScene *s, AppContext *app);
SceneId town_scene_update(TownScene *s, const WgInput *in, float dt);
void    town_scene_render(TownScene *s, float fps);

#endif /* WG_TOWN_SCENE_H */
