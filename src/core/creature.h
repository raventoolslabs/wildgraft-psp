/* creature.h — Fusión parte a parte de dos (o más) donantes (C99 puro).
 *
 * Una fusión tiene 5 ranuras indexadas por `Parte` (CABEZA, TORSO, PATAS, COLA,
 * EXTRA). Cada ranura recibe un donante (o ninguno). Reglas (ver CLAUDE.md):
 *   - Tipos de rasgo: Marino lo da la COLA (donante Marino con aletas) y Aéreo
 *     las ALAS (EXTRA "Alas" de un donante Aéreo).
 *   - tipo1 = primer tipo del TORSO que no sea un rasgo cuya parte aporta otro;
 *     tipo2 = rasgo de las alas heredadas, si no el de la cola, si no un tipo de
 *     la CABEZA. Sin duplicados.
 *   - stats = media ponderada por ranura (TORSO 40, CABEZA 20, PATAS 20,
 *     COLA 10, EXTRA 10); las ranuras vacías ceden su peso al TORSO.
 *   - ataques = los que enseña cada donante con la parte que aporta (máx. 10);
 *     comodín "Embestida" si no hay ningún ataque de daño a nivel 1.
 */
#ifndef WG_CREATURE_H
#define WG_CREATURE_H

#include "dataset.h"

#define WG_NUM_PARTES          5
#define WG_FUSION_MAX_ATAQUES 10
#define WG_FOURTH_MOVE_LEVEL 5    /* nivel al que toda fusión consigue su 4.º ataque */
#define WG_FUSION_NOMBRE_CAP  24

/* Peso (%) de cada ranura, indexado por Parte. Suma 100. */
extern const uint8_t WG_PESO_PARTE[WG_NUM_PARTES];

/* Nombre ASCII de cada ranura (para UI/depuración), indexado por Parte. */
extern const char *const WG_PARTE_NOMBRE[WG_NUM_PARTES];

typedef struct {
    char     nombre[WG_FUSION_NOMBRE_CAP]; /* UTF-8 */
    uint8_t  tipo1, tipo2;                 /* tipo2 puede ser TIPO_NINGUNO */
    uint8_t  tamano;                       /* del donante del torso */
    uint8_t  vida, atq, def, vel, esp;
    uint16_t donante_id[WG_NUM_PARTES];    /* id de bestiario; 0 = ranura vacía */
    uint8_t  num_ataques;
    uint16_t ataque_id[WG_FUSION_MAX_ATAQUES];
    uint8_t  ataque_nivel[WG_FUSION_MAX_ATAQUES];
} Fusion;

/* ¿Puede el donante `d` aportar la parte `p`? COLA exige que tenga cola y EXTRA
 * que tenga alas o pinzas (`extra` distinto de "—"). El resto, sí. */
int fusion_parte_disponible(const Criatura *d, int p);

/* Reparto entre dos donantes A (0) y B (1). WG_PICK_NONE = ranura vacía. */
#define WG_PICK_NONE 2

/* Máscara de quién puede aportar la parte `p`: bit 0 = A, bit 1 = B. */
int fusion_slot_options(const Criatura *a, const Criatura *b, int p);

/* Donante efectivo de la ranura `p`: `pref` si ambos tienen la parte; el único
 * que la tiene salvo que `off` la desmarque; WG_PICK_NONE si ninguno. */
int fusion_slot_pick(const Criatura *a, const Criatura *b, int p, int pref, int off);

/* Las primeras criaturas del bestiario son las iniciales, las del Telar de Isla Coral. */
#define WG_NUM_STARTERS 5

/* ¿Usa el reparto `pick` (0, 1 o WG_PICK_NONE por ranura) al menos una parte de
 * cada donante? Es lo que exige la primera fusión. */
int fusion_uses_both(const uint8_t pick[WG_NUM_PARTES]);

/* Parte que da un tipo de rasgo: COLA para Marino, EXTRA para Aéreo; -1 si no lo es. */
int trait_part(uint8_t type);

/* Calcula nombre, tipos y stats. `donantes` se indexa por Parte; NULL (o un
 * donante que no tenga esa parte) = ranura vacía. TORSO y CABEZA son
 * obligatorios. No toca la lista de ataques (num_ataques = 0).
 * Devuelve 0 en éxito, <0 si falta torso o cabeza. */
int fusionar(const Criatura *const donantes[WG_NUM_PARTES], Fusion *out);

/* Rellena la lista de ataques de `f` a partir del learnset (aprendizaje.bin) y
 * los ataques (ataques.bin): de cada ranura ocupada, los ataques que su donante
 * aprende y cuya `parte` es esa ranura. Orden por nivel (empate: orden de
 * ranura), sin repetidos, máx. WG_FUSION_MAX_ATAQUES. Si no queda ningún ataque
 * de daño a nivel 1, antepone "Embestida" (que debe existir en ataques.csv).
 * Los niveles se ajustan para que el 4.º llegue a WG_FOURTH_MOVE_LEVEL: los tres
 * primeros, como tarde a 1, 3 y 4; los siguientes, después.
 * Devuelve el número de ataques. */
int fusion_aprender(Fusion *f, const Criatura *const donantes[WG_NUM_PARTES],
                    const Dataset *aprendizaje, const Dataset *ataques);

/* Busca un ataque por id. NULL si no existe. */
const Ataque *ataque_por_id(const Dataset *ataques, uint16_t id);

#endif /* WG_CREATURE_H */
