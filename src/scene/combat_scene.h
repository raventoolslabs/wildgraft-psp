/* combat_scene.h — Combate por turnos (prueba): tu creación contra una fusión
 * aleatoria, a nivel 1. Maquetado según input/mock/combate.html. */
#ifndef WG_COMBAT_SCENE_H
#define WG_COMBAT_SCENE_H

#include "app.h"
#include "../core/battle.h"
#include "../psp/input.h"

typedef enum { COMBAT_MENU = 0, COMBAT_EVENTS, COMBAT_END } CombatPhase;
typedef enum { COMBAT_WIN = 0, COMBAT_LOSE, COMBAT_FLED } CombatOutcome;

typedef struct {
    AppContext *app;
    Battle      battle;
    CombatPhase phase;
    CombatOutcome outcome;
    int         sel;                       /* ataque resaltado (0..3, rejilla 2×2) */

    BattleEvent ev[WG_BATTLE_EVENTS];      /* eventos del turno en curso */
    int         ev_n, ev_i;
    float       ev_t;                      /* tiempo mostrando el evento actual */

    float       hp_shown[2];               /* VIDA que pintan las barras (animada) */
    int         hp_target[2];
    float       hit_t[2];                  /* parpadeo del modelo al recibir daño */

    Mesh        mesh[WG_MODEL_SLOTS];
    Montaje     mont[2];
    int         mont_ok[2];
    float       t;
} CombatScene;

void    combat_scene_init(CombatScene *s, AppContext *app);
SceneId combat_scene_update(CombatScene *s, const WgInput *in, float dt);
void    combat_scene_render(CombatScene *s, float fps);

#endif /* WG_COMBAT_SCENE_H */
