/* battle_scene.h — Bestiario: ficha navegable de cada animal (estilo «Fusión completada»). */
#ifndef WG_BATTLE_SCENE_H
#define WG_BATTLE_SCENE_H

#include "app.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../core/creature.h"
#include "../psp/input.h"

typedef struct {
    AppContext *app;
    int     sel;      /* índice de registro de la criatura mostrada */
    Mesh    mesh;
    Montaje mont;
    int     mesh_ok;
    Fusion  sheet;    /* el animal como fusión de sí mismo: su lista de ataques */
    float   rot;      /* rotación propia */
    float   t;        /* tiempo de la animación idle (s) */
    int     scroll;   /* primera fila visible de la lista de ataques */
} BattleScene;

void    battle_scene_init(BattleScene *s, AppContext *app);
SceneId battle_scene_update(BattleScene *s, const WgInput *in, float dt);
void    battle_scene_render(BattleScene *s, float fps);

#endif /* WG_BATTLE_SCENE_H */
