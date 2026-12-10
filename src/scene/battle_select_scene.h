/* battle_select_scene.h — Elegir la creación guardada con la que combatir. */
#ifndef WG_BATTLE_SELECT_SCENE_H
#define WG_BATTLE_SELECT_SCENE_H

#include "app.h"
#include "../psp/input.h"

typedef struct {
    AppContext *app;
    int     sel;
    Fusion  preview;            /* fusión de la creación seleccionada */
    int     preview_ok;
    Mesh    mesh[WG_MODEL_SLOTS];
    Montaje mont;
    int     mont_ok;
    float   t, rot;
} BattleSelectScene;

void    battle_select_scene_init(BattleSelectScene *s, AppContext *app);
SceneId battle_select_scene_update(BattleSelectScene *s, const WgInput *in, float dt);
void    battle_select_scene_render(BattleSelectScene *s, float fps);

#endif /* WG_BATTLE_SELECT_SCENE_H */
