/* battle.h — Combate por turnos 1 contra 1 entre dos fusiones (C99 puro).
 *
 * Cada turno ambos eligen ataque; actúa primero el de más VEL. La lógica no
 * formatea texto: emite una lista de BattleEvent que la escena convierte en
 * mensajes y animaciones. Toda la aleatoriedad sale de `Battle.rng`.
 *
 * Estados (estados.csv): uno PRINCIPAL a la vez (Envenenado, Envenenado grave,
 * Paralizado, Congelado, Deshidratado, Sangrado) más los VOLÁTILES Confundido,
 * Aturdido y Atrapado, que se suman a él. Asustado baja el ATQ un nivel al
 * instante. Cada estado tiene un tipo inmune.
 */
#ifndef WG_BATTLE_H
#define WG_BATTLE_H

#include "dataset.h"
#include "creature.h"
#include "rng.h"

#define WG_BATTLE_MOVES  4
#define WG_BATTLE_EVENTS 32   /* de sobra para un turno */
#define WG_SIDE_PLAYER   0
#define WG_SIDE_RIVAL    1

typedef struct {
    uint16_t attack_id;
    uint8_t  pp, pp_max;
} BattleMove;

typedef struct {
    char     name[WG_FUSION_NOMBRE_CAP];   /* UTF-8 */
    uint8_t  type1, type2;
    int      level;
    int      hp, hp_max;
    int      atq, def, vel, esp;
    BattleMove moves[WG_BATTLE_MOVES];
    int      num_moves;
    uint8_t  status;          /* estado principal (EstadoID) o WG_NO_STATUS */
    uint8_t  status_turns;    /* Envenenado grave: turnos sufridos; Sangrado: restantes */
    uint8_t  confused_turns;  /* 0 = no confundido */
    uint8_t  trapped_turns;   /* 0 = no atrapado */
    uint8_t  stunned;         /* pierde su siguiente acción */
    uint8_t  atk_drops;       /* niveles de ATQ perdidos (Asustado) */
} Fighter;

typedef struct {
    Fighter side[2];          /* WG_SIDE_PLAYER, WG_SIDE_RIVAL */
    Rng     rng;
    const Dataset    *attacks;
    const Dataset    *statuses;
    const TablaTipos *types;
    uint16_t fallback_id;     /* «Embestida»: sin PP en ningún ataque */
} Battle;

typedef enum {
    EV_USE = 0,      /* side usa attack_id */
    EV_MISS,         /* el ataque de side falla */
    EV_DAMAGE,       /* side recibe value de daño; mult10 = eficacia */
    EV_SELF_HIT,     /* side se golpea por la confusión (value) */
    EV_NO_EFFECT,    /* el ataque de estado de side no tiene efecto */
    EV_STATUS,       /* side sufre status */
    EV_STATUS_FAIL,  /* side no puede sufrir status (inmune o ya tiene otro) */
    EV_CANT_ACT,     /* side no actúa por status */
    EV_STATUS_END,   /* side se libra de status */
    EV_RESIDUAL,     /* side pierde value por status al final del turno */
    EV_ATK_DOWN,     /* el ATQ de side baja un nivel */
    EV_FAINT         /* side cae debilitado */
} BattleEventType;

typedef struct {
    uint8_t  type;       /* BattleEventType */
    uint8_t  side;       /* a quién le pasa */
    uint8_t  status;     /* EstadoID, si aplica */
    uint8_t  mult10;     /* eficacia del daño (×10) */
    uint16_t attack_id;
    int16_t  value;
    int16_t  hp_after;   /* VIDA de `side` tras el evento (para animar la barra) */
} BattleEvent;

/* Prepara al luchador desde una fusión: VIDA máx. al nivel dado y los primeros
 * 4 ataques que ya conoce a ese nivel, con sus PP. */
void fighter_init(Fighter *f, const Fusion *fu, int level, const Dataset *attacks);

/* Cambia los ataques por los `ids` (0 = hueco), con los PP al máximo. */
void fighter_set_moves(Fighter *f, const uint16_t ids[WG_BATTLE_MOVES], const Dataset *attacks);

/* Entra al combate con la VIDA y los PP que le quedaban (`pp` por ataque). */
void fighter_restore(Fighter *f, int hp, const uint8_t pp[WG_BATTLE_MOVES]);

/* ¿Le queda PP a algún ataque? */
int  fighter_has_pp(const Fighter *f);

/* Arranca el combate. `statuses` y `types` deben vivir mientras dure. */
void battle_init(Battle *b, const Fusion *player, int player_level,
                 const Fusion *rival, int rival_level,
                 const Dataset *attacks, const Dataset *statuses,
                 const TablaTipos *types, uint32_t seed);

/* Ataque (índice 0..num_moves-1) que elige la IA del rival: uno al azar con PP;
 * -1 si no le queda PP a ninguno (se usará el comodín). */
int  battle_ai_choice(Battle *b);

/* Resuelve un turno completo. `move_*` = índice de ataque, o -1 para el
 * comodín (solo si no queda PP). Devuelve el nº de eventos escritos en `ev`. */
int  battle_turn(Battle *b, int move_player, int move_rival, BattleEvent *ev, int cap);

/* -1 si sigue; si no, el lado que ha GANADO. */
int  battle_winner(const Battle *b);

#endif /* WG_BATTLE_H */
