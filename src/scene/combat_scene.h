/* combat_scene.h — Combate por turnos contra `battle_foe`: un doctor de la reserva o
 * el rival. Se entra con la VIDA y los PP que queden. Al ganar da experiencia y la
 * creación puede aprender ataques; al perder se despierta en el Telar. */
#ifndef WG_COMBAT_SCENE_H
#define WG_COMBAT_SCENE_H

#include "app.h"
#include "../core/battle.h"
#include "../psp/input.h"

typedef enum { COMBAT_MENU = 0, COMBAT_EVENTS, COMBAT_END,
               COMBAT_LEARN,     /* elegir qué ataque olvidar */
               COMBAT_LEARNED    /* aviso de ataque aprendido */
} CombatPhase;
typedef enum { COMBAT_WIN = 0, COMBAT_LOSE } CombatOutcome;

typedef struct {
    AppContext *app;
    Battle      battle;
    CombatPhase phase;
    CombatOutcome outcome;
    int         sel;                       /* ataque resaltado (0..3, rejilla 2×2) */

    BattleEvent ev[WG_BATTLE_EVENTS];      /* eventos del turno en curso */
    int         ev_n, ev_i;
    float       ev_t;                      /* tiempo mostrando el evento actual */

    int         gained, hp_gained;         /* experiencia y VIDA ganadas al vencer */
    int         level_before;

    uint16_t    learn_id, forgot_id;       /* ataque nuevo y el que deja su hueco (0 = ninguno) */
    int         warn;                      /* no puede olvidar su único ataque de daño */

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
