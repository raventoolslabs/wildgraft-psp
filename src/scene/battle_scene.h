/* battle_scene.h — Bestiario: visor navegable de criaturas (placeholder 3D). */
#ifndef WG_BATTLE_SCENE_H
#define WG_BATTLE_SCENE_H

#include "app.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../psp/input.h"

typedef struct {
    AppContext *app;
    int   sel;        /* índice de registro de la criatura mostrada */
    Mesh  mesh;
    Montaje mont;
    int   mesh_ok;
    float rot;        /* rotación propia */
    float t;          /* tiempo de la animación idle (s) */
    float dist;       /* distancia de cámara (zoom) */
} BattleScene;

void    battle_scene_init(BattleScene *s, AppContext *app);
SceneId battle_scene_update(BattleScene *s, const WgInput *in, float dt);
void    battle_scene_render(BattleScene *s, float fps);

#endif /* WG_BATTLE_SCENE_H */
