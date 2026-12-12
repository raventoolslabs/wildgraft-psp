/* creature.c — Fusión parte a parte (C99 puro, sin PSPSDK). */
#include "creature.h"
#include <string.h>

const uint8_t WG_PESO_PARTE[WG_NUM_PARTES] = {
    20,  /* PARTE_CABEZA */
    40,  /* PARTE_TORSO  */
    20,  /* PARTE_PATAS  */
    10,  /* PARTE_COLA   */
    10   /* PARTE_EXTRA  */
};

const char *const WG_PARTE_NOMBRE[WG_NUM_PARTES] = {
    "Cabeza", "Torso", "Patas", "Cola", "Extra"
};

/* Orden de prioridad de las ranuras al desempatar ataques del mismo nivel
 * (de mayor a menor peso). */
static const uint8_t ORDEN_RANURAS[WG_NUM_PARTES] = {
    PARTE_TORSO, PARTE_CABEZA, PARTE_PATAS, PARTE_COLA, PARTE_EXTRA
};

/* Nombre del ataque comodín (debe existir en data/ataques.csv). */
#define WG_COMODIN "Embestida"

static int extra_vacio(const char *s) {
    return s[0] == '\0' ||
           strcmp(s, "-") == 0 ||
           strcmp(s, "\xE2\x80\x94") == 0;   /* "—" en UTF-8 */
}

int fusion_parte_disponible(const Criatura *d, int p) {
    if (!d || p < 0 || p >= WG_NUM_PARTES) return 0;
    if (p == PARTE_COLA)  return d->cola != 0;
    if (p == PARTE_EXTRA) return !extra_vacio(d->extra);
    return 1;
}

int fusion_slot_options(const Criatura *a, const Criatura *b, int p) {
    return (fusion_parte_disponible(a, p) ? 1 : 0) | (fusion_parte_disponible(b, p) ? 2 : 0);
}

int fusion_slot_pick(const Criatura *a, const Criatura *b, int p, int pref, int off) {
    int opts = fusion_slot_options(a, b, p);
    if (opts == 3) return pref ? 1 : 0;
    if (opts == 0 || off) return WG_PICK_NONE;
    return opts == 1 ? 0 : 1;
}

/* --- Nombre: mitad (en caracteres) del torso + mitad del de la cabeza --- */

/* strlen acotado (strnlen no es C99). */
static int len_acotada(const char *s, int cap) {
    int n = 0;
    while (n < cap && s[n]) n++;
    return n;
}

static int es_continuacion(unsigned char c) { return (c & 0xC0) == 0x80; }

/* Longitud en bytes de la primera palabra de `s` (hasta espacio o fin). */
static int primera_palabra(const char *s, int cap) {
    int n = 0;
    while (n < cap && s[n] && s[n] != ' ') n++;
    return n;
}

/* Número de caracteres UTF-8 en s[0..n). */
static int utf8_chars(const char *s, int n) {
    int c = 0;
    for (int i = 0; i < n; i++)
        if (!es_continuacion((unsigned char)s[i])) c++;
    return c;
}

/* Byte en el que empieza el carácter número `k` de s[0..n) (n si k >= total). */
static int utf8_offset(const char *s, int n, int k) {
    int c = 0;
    for (int i = 0; i < n; i++) {
        if (!es_continuacion((unsigned char)s[i])) {
            if (c == k) return i;
            c++;
        }
    }
    return n;
}

/* Copia s[0..n) a dst a partir de `*j`, sin partir caracteres UTF-8 ni
 * superar cap-1 bytes. */
static void append_utf8(char *dst, int cap, int *j, const char *s, int n) {
    int i = 0;
    while (i < n) {
        int len = 1;
        while (i + len < n && es_continuacion((unsigned char)s[i + len])) len++;
        if (*j + len > cap - 1) break;
        memcpy(dst + *j, s + i, (size_t)len);
        *j += len;
        i += len;
    }
    dst[*j] = '\0';
}

static void nombre_fusion(const Criatura *torso, const Criatura *cabeza, char *dst, int cap) {
    int j = 0;
    dst[0] = '\0';
    if (torso == cabeza || torso->id == cabeza->id) {
        append_utf8(dst, cap, &j, torso->nombre,
                    len_acotada(torso->nombre, (int)sizeof(torso->nombre)));
        return;
    }
    int nt = primera_palabra(torso->nombre, (int)sizeof(torso->nombre));
    int nc = primera_palabra(cabeza->nombre, (int)sizeof(cabeza->nombre));
    int ct = utf8_chars(torso->nombre, nt);
    int cc = utf8_chars(cabeza->nombre, nc);

    /* Primera mitad (redondeo arriba) del torso. */
    int fin = utf8_offset(torso->nombre, nt, (ct + 1) / 2);
    append_utf8(dst, cap, &j, torso->nombre, fin);

    /* Segunda mitad (redondeo arriba) de la cabeza. */
    int ini = utf8_offset(cabeza->nombre, nc, cc - (cc + 1) / 2);
    int j0 = j;
    append_utf8(dst, cap, &j, cabeza->nombre + ini, nc - ini);
    if (j > j0 && dst[j0] >= 'A' && dst[j0] <= 'Z')
        dst[j0] = (char)(dst[j0] - 'A' + 'a');
}

/* --- Tipos de rasgo: Marino lo da la cola de aletas y Aéreo las alas --- */

int fusion_uses_both(const uint8_t pick[WG_NUM_PARTES]) {
    int used[2] = { 0, 0 };
    for (int p = 0; p < WG_NUM_PARTES; p++)
        if (pick[p] < 2) used[pick[p]] = 1;
    return used[0] && used[1];
}

int trait_part(uint8_t type) {
    if (type == TIPO_MARINO) return PARTE_COLA;
    if (type == TIPO_AEREO)  return PARTE_EXTRA;
    return -1;
}

static int has_type(const Criatura *d, uint8_t t) {
    return d->tipo1 == t || d->tipo2 == t;
}

/* Tipo que `d` debe a su parte `p`, o TIPO_NINGUNO. El avestruz tiene alas pero
 * no es Aéreo, y la piraña tiene cola de aletas pero no es Marino. */
static uint8_t donor_trait(const Criatura *d, int p) {
    if (!d) return TIPO_NINGUNO;
    if (p == PARTE_COLA && d->cola && d->locomocion == LOC_ALETAS && has_type(d, TIPO_MARINO))
        return TIPO_MARINO;
    if (p == PARTE_EXTRA && strcmp(d->extra, "Alas") == 0 && has_type(d, TIPO_AEREO))
        return TIPO_AEREO;
    return TIPO_NINGUNO;
}

/* Rasgo que la fusión hereda por la ranura `p`. */
static uint8_t inherited_trait(const Criatura *const donantes[WG_NUM_PARTES], int p) {
    const Criatura *d = donantes[p];
    return fusion_parte_disponible(d, p) ? donor_trait(d, p) : TIPO_NINGUNO;
}

/* ¿Conserva `d` su tipo `t` en la fusión? No si lo debe a una parte que no aporta. */
static int keeps_type(const Criatura *const donantes[WG_NUM_PARTES], const Criatura *d, uint8_t t) {
    if (t == TIPO_NINGUNO) return 0;
    int p = trait_part(t);
    if (p < 0 || donor_trait(d, p) != t) return 1;
    return donantes[p] && donantes[p]->id == d->id && fusion_parte_disponible(d, p);
}

/* tipo1: el primero que conserve el torso. tipo2: el rasgo de las alas, si no
 * el de la cola, si no un tipo de la cabeza. Sin duplicados. */
static void fusion_types(const Criatura *const donantes[WG_NUM_PARTES], uint8_t *t1, uint8_t *t2) {
    const Criatura *torso = donantes[PARTE_TORSO], *cabeza = donantes[PARTE_CABEZA];
    uint8_t wings = inherited_trait(donantes, PARTE_EXTRA);
    uint8_t tail  = inherited_trait(donantes, PARTE_COLA);
    uint8_t head1 = keeps_type(donantes, cabeza, cabeza->tipo1) ? cabeza->tipo1 : TIPO_NINGUNO;
    uint8_t head2 = keeps_type(donantes, cabeza, cabeza->tipo2) ? cabeza->tipo2 : TIPO_NINGUNO;

    const uint8_t first[] = {
        keeps_type(donantes, torso, torso->tipo1) ? torso->tipo1 : TIPO_NINGUNO,
        keeps_type(donantes, torso, torso->tipo2) ? torso->tipo2 : TIPO_NINGUNO,
        wings, tail, head1, head2, cabeza->tipo1
    };
    *t1 = TIPO_NINGUNO;
    for (size_t i = 0; i < sizeof(first) && *t1 == TIPO_NINGUNO; i++) *t1 = first[i];

    const uint8_t second[] = { wings, tail, head1, head2 };
    *t2 = TIPO_NINGUNO;
    for (size_t i = 0; i < sizeof(second); i++)
        if (second[i] != TIPO_NINGUNO && second[i] != *t1) { *t2 = second[i]; break; }
}

int fusionar(const Criatura *const donantes[WG_NUM_PARTES], Fusion *out) {
    if (!donantes || !out) return -1;
    const Criatura *torso  = donantes[PARTE_TORSO];
    const Criatura *cabeza = donantes[PARTE_CABEZA];
    if (!torso || !cabeza) return -2;

    memset(out, 0, sizeof(*out));

    fusion_types(donantes, &out->tipo1, &out->tipo2);
    out->tamano = torso->tamano;

    /* Pesos efectivos: las ranuras vacías ceden su peso al torso. */
    int peso[WG_NUM_PARTES];
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        if (fusion_parte_disponible(donantes[p], p)) {
            peso[p] = WG_PESO_PARTE[p];
            out->donante_id[p] = donantes[p]->id;
        } else {
            peso[p] = 0;
            peso[PARTE_TORSO] += WG_PESO_PARTE[p];
        }
    }

    /* Media ponderada (redondeo al más cercano). */
    int vida = 0, atq = 0, def = 0, vel = 0, esp = 0;
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        if (!peso[p]) continue;
        const Criatura *d = donantes[p];
        vida += peso[p] * d->vida;
        atq  += peso[p] * d->atq;
        def  += peso[p] * d->def;
        vel  += peso[p] * d->vel;
        esp  += peso[p] * d->esp;
    }
    out->vida = (uint8_t)((vida + 50) / 100);
    out->atq  = (uint8_t)((atq  + 50) / 100);
    out->def  = (uint8_t)((def  + 50) / 100);
    out->vel  = (uint8_t)((vel  + 50) / 100);
    out->esp  = (uint8_t)((esp  + 50) / 100);

    nombre_fusion(torso, cabeza, out->nombre, WG_FUSION_NOMBRE_CAP);
    return 0;
}

const Ataque *ataque_por_id(const Dataset *ataques, uint16_t id) {
    if (!ataques || !ataques->hdr) return 0;
    /* Los ids son 1..N consecutivos: probar primero el acceso directo. */
    if (id >= 1 && id <= ataques->count) {
        const Ataque *a = (const Ataque *)dataset_record(ataques, (uint16_t)(id - 1));
        if (a->id == id) return a;
    }
    for (uint16_t i = 0; i < ataques->count; i++) {
        const Ataque *a = (const Ataque *)dataset_record(ataques, i);
        if (a->id == id) return a;
    }
    return 0;
}

static const Ataque *ataque_por_nombre(const Dataset *ataques, const char *nombre) {
    for (uint16_t i = 0; i < ataques->count; i++) {
        const Ataque *a = (const Ataque *)dataset_record(ataques, i);
        if (strncmp(a->nombre, nombre, sizeof(a->nombre)) == 0) return a;
    }
    return 0;
}

typedef struct { uint16_t id; uint8_t nivel; uint8_t orden; } Candidato;
#define MAX_CANDIDATOS 64

static int deals_damage(const Dataset *attacks, uint16_t id) {
    const Ataque *a = ataque_por_id(attacks, id);
    return a && a->categoria != CAT_ESTADO && a->potencia > 0;
}

/* El cuarto ataque llega siempre a WG_FOURTH_MOVE_LEVEL, sean cuales sean las partes
 * heredadas: los tres primeros, antes; el resto, después. */
static void pace_moves(Fusion *f, const Dataset *attacks) {
    static const uint8_t LATEST[3] = { 1, WG_FOURTH_MOVE_LEVEL - 2, WG_FOURTH_MOVE_LEVEL - 1 };
    int hit = 0;
    while (hit < f->num_ataques && !deals_damage(attacks, f->ataque_id[hit])) hit++;
    if (hit == 3 && f->num_ataques > 3 && f->ataque_nivel[3] <= 1) {   /* el de daño no puede esperar */
        uint16_t id = f->ataque_id[2];
        f->ataque_id[2] = f->ataque_id[3];
        f->ataque_id[3] = id;
    }
    for (int i = 0; i < f->num_ataques; i++) {
        uint8_t *level = &f->ataque_nivel[i];
        if (i < 3) { if (*level > LATEST[i]) *level = LATEST[i]; }
        else if (i == 3) *level = WG_FOURTH_MOVE_LEVEL;
        else if (*level <= WG_FOURTH_MOVE_LEVEL) *level = WG_FOURTH_MOVE_LEVEL + 1;
    }
}

int fusion_aprender(Fusion *f, const Criatura *const donantes[WG_NUM_PARTES],
                    const Dataset *aprendizaje, const Dataset *ataques) {
    if (!f || !donantes || !aprendizaje || !ataques) return 0;
    Candidato cand[MAX_CANDIDATOS];
    int n = 0;

    /* Recoger: por cada ranura ocupada, los ataques del donante con esa parte. */
    for (int k = 0; k < WG_NUM_PARTES; k++) {
        int p = ORDEN_RANURAS[k];
        const Criatura *d = donantes[p];
        if (!fusion_parte_disponible(d, p)) continue;
        for (uint16_t i = 0; i < aprendizaje->count; i++) {
            const Aprendizaje *l = (const Aprendizaje *)dataset_record(aprendizaje, i);
            if (l->animal_id != d->id) continue;
            const Ataque *a = ataque_por_id(ataques, l->ataque_id);
            if (!a || a->parte != p) continue;

            /* Sin repetidos: si ya está, quedarse con el nivel más bajo. */
            int dup = -1;
            for (int c = 0; c < n; c++)
                if (cand[c].id == a->id) { dup = c; break; }
            if (dup >= 0) {
                if (l->nivel < cand[dup].nivel) cand[dup].nivel = l->nivel;
                continue;
            }
            if (n < MAX_CANDIDATOS) {
                cand[n].id = a->id;
                cand[n].nivel = l->nivel;
                cand[n].orden = (uint8_t)k;
                n++;
            }
        }
    }

    /* Ordenar por (nivel, orden de ranura); inserción, estable. */
    for (int i = 1; i < n; i++) {
        Candidato x = cand[i];
        int j = i - 1;
        while (j >= 0 && (cand[j].nivel > x.nivel ||
                          (cand[j].nivel == x.nivel && cand[j].orden > x.orden))) {
            cand[j + 1] = cand[j];
            j--;
        }
        cand[j + 1] = x;
    }

    /* ¿Hay algún ataque de daño a nivel 1 entre los que caben? */
    int lim = n < WG_FUSION_MAX_ATAQUES ? n : WG_FUSION_MAX_ATAQUES;
    int dano_n1 = 0;
    for (int i = 0; i < lim; i++) {
        const Ataque *a = ataque_por_id(ataques, cand[i].id);
        if (cand[i].nivel <= 1 && a->categoria != CAT_ESTADO && a->potencia > 0) {
            dano_n1 = 1;
            break;
        }
    }

    int m = 0;
    if (!dano_n1) {
        const Ataque *com = ataque_por_nombre(ataques, WG_COMODIN);
        /* TODO: si falta "Embestida" en ataques.csv la fusión queda sin comodín. */
        if (com) {
            f->ataque_id[m] = com->id;
            f->ataque_nivel[m] = 1;
            m++;
        }
    }
    for (int i = 0; i < n && m < WG_FUSION_MAX_ATAQUES; i++) {
        if (m > 0 && f->ataque_id[0] == cand[i].id && !dano_n1) continue;
        f->ataque_id[m] = cand[i].id;
        f->ataque_nivel[m] = cand[i].nivel;
        m++;
    }
    f->num_ataques = (uint8_t)m;
    pace_moves(f, ataques);
    return m;
}
