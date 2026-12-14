/* test_montaje.c — Modelos por partes (WGM2) y ensamblado de criaturas. */
#include "wg_test.h"
#include <math.h>
#include <stdint.h>
#include "../src/core/dataset.h"
#include "../src/core/montaje.h"

#define N_ANIMALES 20
static unsigned char *s_buf[N_ANIMALES + 1];
static Mesh s_mesh[N_ANIMALES + 1];
static long s_tam[N_ANIMALES + 1];

static const Mesh *modelo(int id) {
    if (!s_buf[id]) {
        char path[64];
        long n = 0;
        snprintf(path, sizeof(path), "models/%d.bin", id);
        s_buf[id] = wg_read_file(path, &n);
        s_tam[id] = n;
        if (!s_buf[id] || mesh_open(&s_mesh[id], s_buf[id], (uint32_t)n) != 0) return NULL;
    }
    return &s_mesh[id];
}

static int contar(const Montaje *m, int parte) {
    int c = 0;
    for (int i = 0; i < m->n; i++) c += (m->pieza[i].parte == parte);
    return c;
}

static const PiezaMontada *buscar(const Montaje *m, int parte, int espejo) {
    for (int i = 0; i < m->n; i++)
        if (m->pieza[i].parte == parte && m->pieza[i].espejo == espejo) return &m->pieza[i];
    return NULL;
}

static int tris(const Mesh *m, int parte) {
    return (m->hdr->parte[parte].index_count + m->hdr->parte[parte].casco_count) / 3;
}

/* Volumen con signo de una pieza (teorema de la divergencia): > 0 si los
 * triángulos son antihorarios vistos desde fuera, como espera el culling. */
static double volumen(const Mesh *m, int parte) {
    const MeshParte *pt = &m->hdr->parte[parte];
    double v = 0.0;
    for (int i = 0; i < pt->index_count; i += 3) {
        const MeshVertex *a = &m->vertices[m->indices[pt->index_start + i]];
        const MeshVertex *b = &m->vertices[m->indices[pt->index_start + i + 1]];
        const MeshVertex *c = &m->vertices[m->indices[pt->index_start + i + 2]];
        v += (double)a->x * ((double)b->y * c->z - (double)b->z * c->y)
           - (double)a->y * ((double)b->x * c->z - (double)b->z * c->x)
           + (double)a->z * ((double)b->x * c->y - (double)b->y * c->x);
    }
    return v / 6.0;
}

static int num_patas(int loc) {
    switch (loc) {
        case LOC_2_PATAS: case LOC_ALETAS: return 2;
        case LOC_4_PATAS: return 4;
        case LOC_6_PATAS: return 6;
        case LOC_8_PATAS: case LOC_TENTACULOS: return 8;
        default: return 0;
    }
}

#define CERCA(a, b) (fabsf((a) - (b)) < 1e-4f)

int main(void) {
    long n = 0;
    unsigned char *bbuf = wg_read_file("data/bestiario.bin", &n);
    Dataset best;
    CHECK(bbuf && dataset_open(&best, bbuf, (size_t)n, WG_MAGIC_BESTIARIO, sizeof(Criatura)) == 0);
    if (!bbuf) WG_TEST_REPORT("montaje");

    /* --- Todos los modelos cargan, son coherentes con el CSV y caben --- */
    int peor_animal = 0, max_torso = 0, max_cabeza = 0, max_patas = 0, max_cola = 0, max_extra = 0;
    for (uint16_t i = 0; i < best.count; i++) {
        const Criatura *c = (const Criatura *)dataset_record(&best, i);
        const Mesh *m = modelo(c->id);
        CHECK(m != NULL);
        if (!m) continue;
        CHECK(s_tam[c->id] <= 131072);                       /* MODEL_BUF_SZ de app.c */
        CHECK(((uintptr_t)m->textura & 15) == 0);            /* secciones para la GPU */
        CHECK(((uintptr_t)m->clut & 15) == 0);
        CHECK(((uintptr_t)m->vertices & 15) == 0);
        CHECK(m->hdr->parte[PARTE_TORSO].casco_count > 0);   /* hay contorno */
        for (int p = 0; p < WG_MESH_PARTES; p++)
            if (m->hdr->parte[p].index_count) CHECK(volumen(m, p) > 0.0);
        CHECK(tris(m, PARTE_TORSO) > 0);
        CHECK(tris(m, PARTE_CABEZA) > 0);
        CHECK_EQ_INT(m->hdr->locomocion, c->locomocion);
        CHECK_EQ_INT(tris(m, PARTE_COLA) > 0, c->cola != 0); /* sin cola -> pieza vacía */

        Montaje mo;
        CHECK_EQ_INT(montar_animal(m, &mo), 0);
        CHECK(CERCA(mo.min[1], 0.0f));                       /* apoya en el suelo */
        CHECK(CERCA(mo.min[0], -mo.max[0]));                 /* centrado en X */
        CHECK(CERCA(mo.min[2], -mo.max[2]));                 /* centrado en Z */
        int t = montaje_triangulos(&mo) + montaje_triangulos_casco(&mo);
        if (t > peor_animal) peor_animal = t;

        if (tris(m, PARTE_TORSO) > max_torso) max_torso = tris(m, PARTE_TORSO);
        if (tris(m, PARTE_CABEZA) > max_cabeza) max_cabeza = tris(m, PARTE_CABEZA);
        int tp = tris(m, PARTE_PATAS) * num_patas(m->hdr->locomocion);
        if (tp > max_patas) max_patas = tp;
        if (tris(m, PARTE_COLA) > max_cola) max_cola = tris(m, PARTE_COLA);
        int te = tris(m, PARTE_EXTRA) * ((m->hdr->extra_modo & EXTRA_PAR) ? 2 : 1);
        /* (todas las cuentas incluyen el casco del contorno) */
        if (te > max_extra) max_extra = te;
    }
    /* Presupuesto: el lab dibuja 2 animales (5.000 tris/frame); la peor
     * fusión posible (cada pieza la más cara) cabe en 3.000. */
    int peor_fusion = max_torso + max_cabeza + max_patas + max_cola + max_extra;
    printf("  peor animal: %d tris; peor fusion (cota): %d tris\n", peor_animal, peor_fusion);
    CHECK(2 * peor_animal <= 5000);
    CHECK(peor_fusion <= 3000);

    /* Ids de data/bestiario.csv. */
    const Mesh *delfin = modelo(4), *lobo = modelo(20), *aguila = modelo(2);
    const Mesh *fenec = modelo(13);
    CHECK(delfin && lobo && aguila && fenec);
    if (!delfin || !lobo || !aguila || !fenec) WG_TEST_REPORT("montaje");

    /* --- Delfín: torso (con la dorsal), cabeza, 2 aletas (una reflejada) y cola --- */
    Montaje m;
    CHECK_EQ_INT(montar_animal(delfin, &m), 0);
    CHECK_EQ_INT(m.n, 5);
    CHECK_EQ_INT(contar(&m, PARTE_PATAS), 2);
    CHECK(buscar(&m, PARTE_PATAS, 0) && buscar(&m, PARTE_PATAS, 1));
    CHECK_EQ_INT(contar(&m, PARTE_EXTRA), 0);              /* EXTRA solo alas o pinzas */
    const PiezaMontada *a0 = buscar(&m, PARTE_PATAS, 0), *a1 = buscar(&m, PARTE_PATAS, 1);
    if (a0 && a1) {
        CHECK(CERCA(a0->off[0], a1->off[0]));
        CHECK(CERCA(a0->off[2], -a1->off[2]));             /* simétricas en Z */
    }

    /* --- Torso de delfín con patas de lobo: 4 patas, 2 reflejadas --- */
    const Mesh *f[WG_MESH_PARTES] = { delfin, delfin, lobo, delfin, delfin };
    CHECK_EQ_INT(montar(f, &m), 0);
    CHECK_EQ_INT(contar(&m, PARTE_PATAS), 4);
    int refl = 0;
    for (int i = 0; i < m.n; i++) refl += (m.pieza[i].parte == PARTE_PATAS && m.pieza[i].espejo);
    CHECK_EQ_INT(refl, 2);
    CHECK(CERCA(m.min[1], 0.0f));
    /* Las patas del lobo levantan el cuerpo: más alto que el delfín solo. */
    Montaje solo;
    montar_animal(delfin, &solo);
    CHECK(m.max[1] > solo.max[1] + 0.2f);

    /* --- Torso de lobo con aletas de delfín: 2 piezas de patas --- */
    const Mesh *g[WG_MESH_PARTES] = { lobo, lobo, delfin, lobo, lobo };
    CHECK_EQ_INT(montar(g, &m), 0);
    CHECK_EQ_INT(contar(&m, PARTE_PATAS), 2);

    /* --- Alas de águila sobre torso de delfín: van al costado del delfín --- */
    const Mesh *h[WG_MESH_PARTES] = { lobo, delfin, delfin, delfin, aguila };
    CHECK_EQ_INT(montar(h, &m), 0);
    CHECK_EQ_INT(contar(&m, PARTE_EXTRA), 2);              /* par */
    const PiezaMontada *tor = buscar(&m, PARTE_TORSO, 0), *ala = buscar(&m, PARTE_EXTRA, 0);
    CHECK(tor && ala && tor->mesh == delfin && ala->mesh == aguila);
    if (tor && ala) {
        const float *lado = delfin->hdr->ancla[ANCLA_LADO];
        CHECK(CERCA(ala->off[0] - tor->off[0], lado[0]));
        CHECK(CERCA(ala->off[1] - tor->off[1], lado[1]));
    }

    /* --- Ranuras vacías: sin cola ni extra no se dibujan --- */
    const Mesh *v[WG_MESH_PARTES] = { lobo, delfin, delfin, NULL, NULL };
    CHECK_EQ_INT(montar(v, &m), 0);
    CHECK_EQ_INT(contar(&m, PARTE_COLA), 0);
    CHECK_EQ_INT(contar(&m, PARTE_EXTRA), 0);

    /* --- Pose idle --- */
    {
        const Mesh *ff[WG_MESH_PARTES] = { fenec, delfin, lobo, delfin, aguila };
        Montaje mp;
        CHECK_EQ_INT(montar(ff, &mp), 0);
        int cab = -1;
        for (int i = 0; i < mp.n; i++) if (mp.pieza[i].parte == PARTE_CABEZA) cab = i;
        CHECK(cab > 0);
        for (int i = 0; i < mp.n; i++) {
            const PiezaMontada *p = &mp.pieza[i];
            int esperado = (p->parte == PARTE_TORSO || p->parte == PARTE_PATAS) ? -1 : 0;
            CHECK_EQ_INT(p->padre, esperado);
        }

        PoseMat P[WG_MONTAJE_MAX];
        /* t = 0: reposo = T(off)·S(escala)·Espejo */
        montaje_pose(&mp, 0.0f, P);
        for (int i = 0; i < mp.n; i++) {
            const PiezaMontada *p = &mp.pieza[i];
            for (int r = 0; r < 3; r++) {
                for (int c = 0; c < 3; c++) {
                    float id = (r == c) ? ((r == 2 && p->espejo) ? -p->scale : p->scale) : 0.0f;
                    CHECK(CERCA(P[i].m[r][c], id));
                }
                CHECK(CERCA(P[i].m[r][3], p->off[r]));
            }
        }
        /* Varios instantes: rotaciones ortogonales con la escala de la pieza,
         * ángulos acotados, y los hijos colocados según la pose de su padre. */
        float tiempos[4] = { 0.37f, 1.1f, 2.9f, 7.25f };
        for (int k = 0; k < 4; k++) {
            montaje_pose(&mp, tiempos[k], P);
            for (int i = 0; i < mp.n; i++) {
                const PiezaMontada *p = &mp.pieza[i];
                float e2 = p->scale * p->scale;
                for (int a = 0; a < 3; a++)
                    for (int b = 0; b < 3; b++) {
                        float d = 0.0f;
                        for (int c = 0; c < 3; c++) d += P[i].m[a][c] * P[i].m[b][c];
                        CHECK(fabsf(d - (a == b ? e2 : 0.0f)) < 1e-4f);
                    }
                /* ángulo de giro (sin el reflejo) <= 0,5 rad sumando el del padre */
                float tr = (P[i].m[0][0] + P[i].m[1][1] + (p->espejo ? -1.0f : 1.0f) * P[i].m[2][2]) / p->scale;
                CHECK(tr >= 1.0f + 2.0f * cosf(0.5f) - 1e-4f);
                if (p->padre >= 0) {
                    const PoseMat *pp = &P[p->padre];
                    const PiezaMontada *q = &mp.pieza[p->padre];
                    float iq = 1.0f / q->scale;
                    float d[3] = { (p->off[0] - q->off[0]) * iq, (p->off[1] - q->off[1]) * iq,
                                   (p->off[2] - q->off[2]) * iq };
                    for (int r = 0; r < 3; r++) {
                        float o = pp->m[r][0] * d[0] + pp->m[r][1] * d[1] + pp->m[r][2] * d[2] + pp->m[r][3];
                        CHECK(CERCA(P[i].m[r][3], o));
                    }
                }
            }
        }
    }

    /* --- Escala de la cabeza ajena --- */
    {
        const Mesh *cobra = modelo(3);
        CHECK(cobra != NULL);
        for (int t = 1; t <= N_ANIMALES; t++) {
            const Mesh *mt = modelo(t);
            if (!mt) continue;
            CHECK(mt->hdr->neck_radius > 0.0f && mt->hdr->head_base_radius > 0.0f);
            /* el animal completo no se toca */
            CHECK(montaje_head_scale(mt, mt) == 1.0f);
            Montaje ma;
            CHECK_EQ_INT(montar_animal(mt, &ma), 0);
            for (int i = 0; i < ma.n; i++) CHECK(ma.pieza[i].scale == 1.0f);
            for (int h = 1; h <= N_ANIMALES; h++) {
                const Mesh *mh = modelo(h);
                if (!mh) continue;
                float e = montaje_head_scale(mt, mh);
                CHECK(e >= WG_HEAD_SCALE_MIN && e <= 1.0f);
            }
        }
        /* Cobfin: la cabeza del delfín sobre el cuello fino de la cobra encoge,
         * y la caja envolvente la cuenta ya encogida. */
        if (cobra && delfin) {
            const Mesh *cf[WG_MESH_PARTES] = { delfin, cobra, cobra, cobra, cobra };
            Montaje mc;
            CHECK_EQ_INT(montar(cf, &mc), 0);
            const PiezaMontada *cab = buscar(&mc, PARTE_CABEZA, 0);
            CHECK(cab && cab->scale < 1.0f && cab->scale >= WG_HEAD_SCALE_MIN);
            if (cab) {
                const MeshParte *b = &delfin->hdr->parte[PARTE_CABEZA];
                CHECK(mc.max[0] >= cab->off[0] + cab->scale * b->max[0] - 1e-4f);
                CHECK(mc.max[1] >= cab->off[1] + cab->scale * b->max[1] - 1e-4f);
                CHECK(mc.min[1] == 0.0f);
            }
        }
        /* Un extra de cabeza (orejas, cuernos) va en su coronilla escalada y
         * hereda la escala. Ningún modelo lo usa aún: se fuerza en una copia. */
        if (cobra && delfin && aguila) {
            long tam = s_tam[2];
            unsigned char *copia = (unsigned char *)malloc((size_t)tam);
            memcpy(copia, s_buf[2], (size_t)tam);
            ((MeshHeader *)copia)->extra_modo = EXTRA_CABEZA | EXTRA_PAR;
            Mesh orejas;
            CHECK_EQ_INT(mesh_open(&orejas, copia, (uint32_t)tam), 0);
            CHECK(orejas.hdr->parte[PARTE_EXTRA].index_count > 0);
            {
                const Mesh *ce[WG_MESH_PARTES] = { delfin, cobra, cobra, cobra, &orejas };
                Montaje mc;
                CHECK_EQ_INT(montar(ce, &mc), 0);
                const PiezaMontada *cab = buscar(&mc, PARTE_CABEZA, 0);
                const PiezaMontada *ex = buscar(&mc, PARTE_EXTRA, 0);
                CHECK(cab && ex);
                if (cab && ex) {
                    const float *top = delfin->hdr->ancla[ANCLA_CABEZA_TOP];
                    CHECK(CERCA(ex->scale, cab->scale));
                    for (int k = 0; k < 2; k++)
                        CHECK(CERCA(ex->off[k] - cab->off[k], cab->scale * top[k]));
                    PoseMat P[WG_MONTAJE_MAX];
                    montaje_pose(&mc, 1.3f, P);
                    int ie = (int)(ex - mc.pieza);
                    float e2 = 0.0f;
                    for (int r = 0; r < 3; r++) e2 += P[ie].m[r][0] * P[ie].m[r][0];
                    CHECK(fabsf(e2 - ex->scale * ex->scale) < 1e-4f);
                }
            }
            free(copia);
        }
    }

    /* Sin torso -> error. */
    const Mesh *sin_torso[WG_MESH_PARTES] = { lobo, NULL, delfin, delfin, delfin };
    CHECK(montar(sin_torso, &m) < 0);

    /* Buffer corrupto -> rechazado. */
    unsigned char basura[300] = {0};
    Mesh mm;
    CHECK(mesh_open(&mm, basura, sizeof(basura)) < 0);

    for (int i = 0; i <= N_ANIMALES; i++) free(s_buf[i]);
    free(bbuf);
    WG_TEST_REPORT("montaje");
}
