/* montaje.c — Ensamblado de piezas de modelo (C99 puro, sin PSPSDK). */
#include "montaje.h"
#include <math.h>
#include <string.h>

#define PI_F 3.14159265358979f

static int pieza_valida(const Mesh *m, int parte) {
    return m && m->hdr && m->hdr->parte[parte].index_count > 0;
}

static void poner(Montaje *o, const Mesh *m, int parte, int espejo,
                   float x, float y, float z) {
    if (!pieza_valida(m, parte) || o->n >= WG_MONTAJE_MAX) return;
    PiezaMontada *p = &o->pieza[o->n++];
    p->mesh = m;
    p->parte = (uint8_t)parte;
    p->espejo = (uint8_t)(espejo ? 1 : 0);
    p->off[0] = x; p->off[1] = y; p->off[2] = z;
    p->padre = -1;
    p->indice = 0;
    p->scale = 1.0f;
}

/* Añade la pieza en (x,y,z) y su reflejo en (x,y,-z). */
static void poner_par(Montaje *o, const Mesh *m, int parte, const float a[3]) {
    poner(o, m, parte, 0, a[0], a[1],  a[2]);
    poner(o, m, parte, 1, a[0], a[1], -a[2]);
}

static void patas(Montaje *o, const Mesh *torso, const Mesh *fuente) {
    if (!pieza_valida(fuente, PARTE_PATAS)) return;
    const MeshHeader *t = torso->hdr;
    const MeshParte *tb = &t->parte[PARTE_TORSO];
    float cx = 0.5f * (tb->min[0] + tb->max[0]);

    int pares = 0;
    switch (fuente->hdr->locomocion) {
        case LOC_2_PATAS: case LOC_ALETAS: pares = 1; break;
        case LOC_4_PATAS: pares = 2; break;
        case LOC_6_PATAS: pares = 3; break;
        case LOC_8_PATAS: pares = 4; break;
        case LOC_TENTACULOS: {
            /* Corona de 8 tentáculos bajo el cuerpo. */
            const float *c = t->ancla[ANCLA_CADERA2];
            float r = fabsf(c[2]);
            if (r < 0.12f) r = 0.12f;
            for (int i = 0; i < 8; i++) {
                float a = ((float)i + 0.5f) * (PI_F / 4.0f);
                float z = r * sinf(a);
                poner(o, fuente, PARTE_PATAS, z < 0.0f, cx + r * cosf(a), c[1], z);
            }
            return;
        }
        default: return;   /* sin patas */
    }

    if (pares == 1) {
        poner_par(o, fuente, PARTE_PATAS, t->ancla[ANCLA_CADERA2]);
        return;
    }
    /* Pares repartidos de la cadera delantera a su simétrica trasera. */
    const float *c = t->ancla[ANCLA_CADERA];
    float x0 = c[0], x1 = 2.0f * cx - c[0];
    for (int i = 0; i < pares; i++) {
        float a[3] = { x0 + (x1 - x0) * (float)i / (float)(pares - 1), c[1], c[2] };
        poner_par(o, fuente, PARTE_PATAS, a);
    }
}

/* Holgura de la junta: una cabeza puede ser algo más gruesa que el cuello que
 * la recibe sin parecer pegada (la base de casi todas ensancha hacia atrás). */
#define HEAD_NECK_SLACK 1.4f

float montaje_head_scale(const Mesh *torso, const Mesh *cabeza) {
    if (!torso || !cabeza || torso == cabeza || torso->hdr == cabeza->hdr) return 1.0f;
    float neck = torso->hdr->neck_radius, base = cabeza->hdr->head_base_radius;
    if (neck <= 0.0f || base <= 0.0f) return 1.0f;
    float e = HEAD_NECK_SLACK * neck / base;
    if (e > 1.0f) return 1.0f;
    return e < WG_HEAD_SCALE_MIN ? WG_HEAD_SCALE_MIN : e;
}

static void extra(Montaje *o, const Mesh *torso, const Mesh *cabeza, const Mesh *fuente,
                  float head_scale) {
    if (!pieza_valida(fuente, PARTE_EXTRA)) return;
    const MeshHeader *t = torso->hdr;
    int modo = fuente->hdr->extra_modo;
    float a[3], e = 1.0f;
    switch (modo & 0x0F) {
        case EXTRA_LADO:  memcpy(a, t->ancla[ANCLA_LADO], sizeof(a));  break;
        case EXTRA_PECHO: memcpy(a, t->ancla[ANCLA_PECHO], sizeof(a)); break;
        case EXTRA_CABEZA:
            memcpy(a, t->ancla[ANCLA_CABEZA], sizeof(a));
            if (pieza_valida(cabeza, PARTE_CABEZA)) {
                const float *top = cabeza->hdr->ancla[ANCLA_CABEZA_TOP];
                e = head_scale;
                for (int k = 0; k < 3; k++) a[k] += e * top[k];
            }
            break;
        default:          memcpy(a, t->ancla[ANCLA_DORSO], sizeof(a)); break;
    }
    int n0 = o->n;
    if (modo & EXTRA_PAR) poner_par(o, fuente, PARTE_EXTRA, a);
    else                  poner(o, fuente, PARTE_EXTRA, 0, a[0], a[1], a[2]);
    for (int i = n0; i < o->n; i++) o->pieza[i].scale = e;
}

int montar(const Mesh *const fuente[WG_MESH_PARTES], Montaje *out) {
    if (!fuente || !out) return -1;
    const Mesh *torso = fuente[PARTE_TORSO];
    if (!pieza_valida(torso, PARTE_TORSO)) return -2;
    memset(out, 0, sizeof(*out));
    const MeshHeader *t = torso->hdr;

    poner(out, torso, PARTE_TORSO, 0, 0.0f, 0.0f, 0.0f);
    const float *ac = t->ancla[ANCLA_CABEZA];
    float head_scale = montaje_head_scale(torso, fuente[PARTE_CABEZA]);
    int n0 = out->n;
    poner(out, fuente[PARTE_CABEZA], PARTE_CABEZA, 0, ac[0], ac[1], ac[2]);
    if (out->n > n0) out->pieza[n0].scale = head_scale;
    const float *az = t->ancla[ANCLA_COLA];
    poner(out, fuente[PARTE_COLA], PARTE_COLA, 0, az[0], az[1], az[2]);
    patas(out, torso, fuente[PARTE_PATAS]);
    extra(out, torso, fuente[PARTE_CABEZA], fuente[PARTE_EXTRA], head_scale);

    /* Jerarquía para la animación (el torso es siempre la pieza 0). */
    int cabeza = -1, npatas = 0;
    for (int i = 0; i < out->n; i++) {
        PiezaMontada *p = &out->pieza[i];
        switch (p->parte) {
            case PARTE_CABEZA: cabeza = i; p->padre = 0; break;
            case PARTE_COLA:   p->padre = 0; break;
            case PARTE_PATAS:  p->indice = (uint8_t)npatas++; break;
            case PARTE_EXTRA:
                p->padre = ((p->mesh->hdr->extra_modo & 0x0F) == EXTRA_CABEZA && cabeza >= 0)
                           ? (int8_t)cabeza : 0;
                break;
            default: break;
        }
    }

    /* Caja envolvente del conjunto. */
    for (int k = 0; k < 3; k++) { out->min[k] = 1e9f; out->max[k] = -1e9f; }
    for (int i = 0; i < out->n; i++) {
        const PiezaMontada *p = &out->pieza[i];
        const MeshParte *b = &p->mesh->hdr->parte[p->parte];
        float e = p->scale;
        float lo[3] = { e * b->min[0], e * b->min[1], e * b->min[2] };
        float hi[3] = { e * b->max[0], e * b->max[1], e * b->max[2] };
        if (p->espejo) { lo[2] = -b->max[2]; hi[2] = -b->min[2]; }
        for (int k = 0; k < 3; k++) {
            if (p->off[k] + lo[k] < out->min[k]) out->min[k] = p->off[k] + lo[k];
            if (p->off[k] + hi[k] > out->max[k]) out->max[k] = p->off[k] + hi[k];
        }
    }

    /* Apoyar en y=0 y centrar en X/Z. */
    float d[3] = {
        -0.5f * (out->min[0] + out->max[0]),
        -out->min[1],
        -0.5f * (out->min[2] + out->max[2])
    };
    for (int i = 0; i < out->n; i++)
        for (int k = 0; k < 3; k++) out->pieza[i].off[k] += d[k];
    for (int k = 0; k < 3; k++) { out->min[k] += d[k]; out->max[k] += d[k]; }
    return 0;
}

int montar_animal(const Mesh *m, Montaje *out) {
    const Mesh *f[WG_MESH_PARTES] = { m, m, m, m, m };
    return montar(f, out);
}

float montaje_escala_alto(const Montaje *m, float alto) {
    float h = m->max[1] - m->min[1];
    return h > 1e-4f ? alto / h : 1.0f;
}

float montaje_escala_lado(const Montaje *m, float lado) {
    float d = 0.0f;
    for (int k = 0; k < 3; k++) {
        float e = m->max[k] - m->min[k];
        if (e > d) d = e;
    }
    return d > 1e-4f ? lado / d : 1.0f;
}

int montaje_triangulos(const Montaje *m) {
    int t = 0;
    for (int i = 0; i < m->n; i++)
        t += m->pieza[i].mesh->hdr->parte[m->pieza[i].parte].index_count / 3;
    return t;
}

int montaje_triangulos_casco(const Montaje *m) {
    int t = 0;
    for (int i = 0; i < m->n; i++)
        t += m->pieza[i].mesh->hdr->parte[m->pieza[i].parte].casco_count / 3;
    return t;
}

/* --- Pose idle --------------------------------------------------------- */

typedef struct { float r[3][3]; } Rot;

static Rot rot_xyz(float rx, float ry, float rz) {
    /* R = Ry · Rz · Rx  (giro, cabeceo, alabeo; +X = delante) */
    float cx = cosf(rx), sx = sinf(rx), cy = cosf(ry), sy = sinf(ry);
    float cz = cosf(rz), sz = sinf(rz);
    Rot o;
    o.r[0][0] = cy * cz;  o.r[0][1] = -cy * sz * cx + sy * sx; o.r[0][2] = cy * sz * sx + sy * cx;
    o.r[1][0] = sz;       o.r[1][1] = cz * cx;                 o.r[1][2] = -cz * sx;
    o.r[2][0] = -sy * cz; o.r[2][1] = sy * sz * cx + cy * sx;  o.r[2][2] = -sy * sz * sx + cy * cx;
    return o;
}

/* out = a · b (afines 3x4) */
static void componer(const PoseMat *a, const PoseMat *b, PoseMat *out) {
    PoseMat r;
    for (int i = 0; i < 3; i++) {
        for (int j = 0; j < 4; j++) {
            float v = a->m[i][0] * b->m[0][j] + a->m[i][1] * b->m[1][j] + a->m[i][2] * b->m[2][j];
            if (j == 3) v += a->m[i][3];
            r.m[i][j] = v;
        }
    }
    *out = r;
}

/* Matriz local de una pieza: T(d)·R·S(e)·Espejo. */
static void local(const float d[3], const Rot *r, float e, int espejo, PoseMat *o) {
    for (int i = 0; i < 3; i++) {
        o->m[i][0] = e * r->r[i][0];
        o->m[i][1] = e * r->r[i][1];
        o->m[i][2] = e * (espejo ? -r->r[i][2] : r->r[i][2]);
        o->m[i][3] = d[i];
    }
}

void montaje_pose(const Montaje *m, float t, PoseMat out[WG_MONTAJE_MAX]) {
    const float W = 2.0f * PI_F;
    /* Respiración: el torso (y lo que cuelga de él) sube y baja un poco. */
    float bote = 0.012f * sinf(W * t / 2.6f);

    for (int i = 0; i < m->n; i++) {
        const PiezaMontada *p = &m->pieza[i];
        float rx = 0.0f, ry = 0.0f, rz = 0.0f;
        float fase = (float)p->indice;
        switch (p->parte) {
            case PARTE_TORSO:
                break;
            case PARTE_CABEZA:              /* mira a los lados y cabecea */
                ry = 0.20f * sinf(W * t / 5.3f);
                rz = 0.06f * sinf(W * t / 3.1f);
                break;
            case PARTE_COLA:                /* meneo */
                ry = (m->pieza[0].mesh->hdr->locomocion == LOC_ALETAS ? 0.30f : 0.22f)
                     * sinf(W * t / 1.7f);
                break;
            case PARTE_PATAS:
                switch (p->mesh->hdr->locomocion) {
                    case LOC_ALETAS:        /* aletas: aleteo (simétrico) */
                        rx = 0.25f * sinf(W * t / 1.9f);
                        break;
                    case LOC_TENTACULOS:    /* ondulación desfasada */
                        rx = 0.15f * sinf(W * t / 2.2f + fase * 0.8f);
                        rz = 0.10f * sinf(W * t / 2.9f + fase * 1.3f);
                        break;
                    case LOC_SIN_PATAS:
                        break;
                    case LOC_6_PATAS:
                    case LOC_8_PATAS: {     /* abanico: delanteras hacia delante, traseras atrás */
                        int pares = p->mesh->hdr->locomocion == LOC_6_PATAS ? 3 : 4;
                        int par = p->indice / 2;
                        ry = 0.5f * (1.0f - 2.0f * (float)par / (float)(pares - 1));
                        rz = 0.06f * sinf(W * t / 1.4f + fase * 1.7f);
                        break;
                    }
                    default:                /* patas: cambio de peso alterno */
                        rz = 0.05f * sinf(W * t / 2.6f + fase * PI_F);
                        break;
                }
                break;
            case PARTE_EXTRA:
                switch (p->mesh->hdr->extra_modo & 0x0F) {
                    case EXTRA_LADO:   rx = 0.12f * sinf(W * t / 2.3f); break;  /* alas */
                    case EXTRA_CABEZA: rx = 0.07f * sinf(W * t / 1.3f); break;  /* orejas */
                    default: break;
                }
                break;
        }

        Rot r = rot_xyz(rx, ry, rz);
        if (p->padre >= 0 && p->padre < i) {
            /* Hija: relativa a su padre (que nunca va reflejado), en su espacio
             * local: la escala del padre ya la aplica `componer`. */
            const PiezaMontada *pp = &m->pieza[p->padre];
            float ip = 1.0f / pp->scale;
            float d[3] = { (p->off[0] - pp->off[0]) * ip, (p->off[1] - pp->off[1]) * ip,
                           (p->off[2] - pp->off[2]) * ip };
            PoseMat l;
            local(d, &r, p->scale * ip, p->espejo, &l);
            componer(&out[p->padre], &l, &out[i]);
        } else {
            float d[3] = { p->off[0], p->off[1], p->off[2] };
            if (p->parte == PARTE_TORSO) d[1] += bote;
            local(d, &r, p->scale, p->espejo, &out[i]);
        }
    }
}
