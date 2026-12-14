/* visor.c — Visor de modelos en PC (sin PSP): rasteriza criaturas montadas con
 * el MISMO código de src/core (mesh.c, montaje.c) y escribe una hoja de
 * contactos en PPM. Imita el render de la PSP: luz direccional + ambiente por
 * vértice (Gouraud), textura T8 con swizzle + CLUT, culling de caras traseras
 * (con las piezas reflejadas) y contorno por casco invertido.
 *
 * Uso (mejor vía tools/visor.sh, que compila y convierte a PNG):
 *   visor <salida.ppm> <columnas> <giro_rad> <t_pose> <criatura>...
 *   criatura = "id" (animal completo) o "cab,tor,pat,col,ext" (ids por ranura,
 *   0 = vacía), con "@giro" opcional para esa celda (p. ej. "45@0 45@-0.7").
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mesh.h"
#include "montaje.h"

static int CW = 240, CH = 200;  /* tamaño de cada celda (VISOR_CELDA=ancho) */
static float s_zoom = 1.0f;     /* VISOR_ZOOM: >1 acerca (recorta lo que no cabe) */
static int s_head_view = 0;     /* VISOR_CABEZA=1: primer plano de la cabeza */
#define MAX_ID 256

static int W, H;
static int s_clip[4];           /* celda actual: nada pinta fuera de ella */
static unsigned char *img;
static float *zb;
static Mesh s_mesh[MAX_ID];
static void *s_buf[MAX_ID];

/* Mismos valores que src/psp/gfx.c (luz principal + relleno, en RGB) */
static const float LUZ[3] = { 0.40f, 0.82f, 0.41f };
static const float RELL[3] = { -0.55f, 0.25f, -0.80f };
static const float DIFUSA[3] = { 0xd4 / 255.0f, 0xdc / 255.0f, 0xe4 / 255.0f };
static const float RELLENO[3] = { 0x44 / 255.0f, 0x54 / 255.0f, 0x6a / 255.0f };
#define AMBIENTE (0x4c / 255.0f)

static const Mesh *cargar(int id) {
    if (id <= 0 || id >= MAX_ID) return NULL;
    if (s_buf[id]) return &s_mesh[id];
    char p[256];
    snprintf(p, sizeof(p), "assets/models/%d.bin", id);
    FILE *f = fopen(p, "rb");
    if (!f) { fprintf(stderr, "no existe %s\n", p); return NULL; }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    s_buf[id] = malloc((size_t)n);
    if (fread(s_buf[id], 1, (size_t)n, f) != (size_t)n) { fclose(f); return NULL; }
    fclose(f);
    if (mesh_open(&s_mesh[id], s_buf[id], (uint32_t)n) != 0) {
        fprintf(stderr, "modelo %d inválido\n", id);
        return NULL;
    }
    return &s_mesh[id];
}

/* Lee un texel de la textura T8 con swizzle (bloques de 16 B x 8 filas). */
static uint32_t texel(const Mesh *m, int x, int y) {
    int tw = 1 << m->hdr->tex_log2w;
    int bx = x >> 4, by = y >> 3;
    int idx = ((by * (tw >> 4) + bx) << 7) + ((y & 7) << 4) + (x & 15);
    return m->clut[m->textura[idx]];
}

typedef struct { float x, y, z; float r, g, b; float u, v; } Vp;  /* vértice proyectado */

static void triangulo(const Vp *p, const Mesh *tex, int negro) {
    float d = (p[1].x - p[0].x) * (p[2].y - p[0].y) - (p[2].x - p[0].x) * (p[1].y - p[0].y);
    if (fabsf(d) < 1e-9f) return;
    int x0 = (int)fmaxf(s_clip[0], floorf(fminf(p[0].x, fminf(p[1].x, p[2].x))));
    int x1 = (int)fminf(s_clip[1], ceilf(fmaxf(p[0].x, fmaxf(p[1].x, p[2].x))));
    int y0 = (int)fmaxf(s_clip[2], floorf(fminf(p[0].y, fminf(p[1].y, p[2].y))));
    int y1 = (int)fminf(s_clip[3], ceilf(fmaxf(p[0].y, fmaxf(p[1].y, p[2].y))));
    int tw = tex ? 1 << tex->hdr->tex_log2w : 1, th = tex ? 1 << tex->hdr->tex_log2h : 1;
    for (int y = y0; y <= y1; y++) {
        for (int x = x0; x <= x1; x++) {
            float px = x + 0.5f, py = y + 0.5f;
            float w1 = ((px - p[0].x) * (p[2].y - p[0].y) - (p[2].x - p[0].x) * (py - p[0].y)) / d;
            float w2 = ((p[1].x - p[0].x) * (py - p[0].y) - (px - p[0].x) * (p[1].y - p[0].y)) / d;
            float w0 = 1.0f - w1 - w2;
            if (w0 < 0 || w1 < 0 || w2 < 0) continue;
            float z = w0 * p[0].z + w1 * p[1].z + w2 * p[2].z;
            if (z >= zb[y * W + x]) continue;
            zb[y * W + x] = z;
            unsigned char *o = &img[(y * W + x) * 3];
            if (negro) { o[0] = 0x18; o[1] = 0x1a; o[2] = 0x1c; continue; }
            float c[3] = { w0 * p[0].r + w1 * p[1].r + w2 * p[2].r,
                           w0 * p[0].g + w1 * p[1].g + w2 * p[2].g,
                           w0 * p[0].b + w1 * p[1].b + w2 * p[2].b };
            if (tex) {
                float u = w0 * p[0].u + w1 * p[1].u + w2 * p[2].u;
                float v = w0 * p[0].v + w1 * p[1].v + w2 * p[2].v;
                /* filtrado bilineal, como GU_LINEAR en la PSP */
                float fx = u * tw - 0.5f, fy = v * th - 0.5f;
                int x0 = (int)floorf(fx), y0 = (int)floorf(fy);
                float ax = fx - x0, ay = fy - y0, acc[3] = { 0, 0, 0 };
                for (int q = 0; q < 4; q++) {
                    int xx = x0 + (q & 1), yy = y0 + (q >> 1);
                    xx = xx < 0 ? 0 : xx >= tw ? tw - 1 : xx;
                    yy = yy < 0 ? 0 : yy >= th ? th - 1 : yy;
                    float w = ((q & 1) ? ax : 1 - ax) * ((q >> 1) ? ay : 1 - ay);
                    uint32_t t = texel(tex, xx, yy);
                    acc[0] += w * (t & 255); acc[1] += w * ((t >> 8) & 255); acc[2] += w * ((t >> 16) & 255);
                }
                for (int q = 0; q < 3; q++) c[q] *= acc[q] / 255.0f;
            }
            for (int k = 0; k < 3; k++) o[k] = (unsigned char)fminf(255.0f, c[k] * 255.0f);
        }
    }
}

/* Cámara: giro `rot` en Y, inclinación fija, proyección ortográfica. */
typedef struct { float cy, sy, cp, sp, esc, cx0, cy0, hc; } Cam;

static void proyectar(const Cam *c, const float w[3], Vp *o) {
    float x = w[0], y = w[1] - c->hc, z = w[2];
    float X = x * c->cy + z * c->sy, Z = -x * c->sy + z * c->cy;
    float Y = y * c->cp - Z * c->sp, Zd = y * c->sp + Z * c->cp;
    o->x = c->cx0 + X * c->esc;
    o->y = c->cy0 - Y * c->esc;
    o->z = -Zd;
}

/* Vértice (int16) -> espacio del montaje, con la pose de la pieza. */
static void pieza_mundo(const PiezaMontada *pz, const PoseMat *P,
                        int16_t x, int16_t y, int16_t z, float out[3]) {
    float q = pz->mesh->hdr->quant / 32768.0f;
    float l[3] = { x * q, y * q, z * q };
    for (int r = 0; r < 3; r++)
        out[r] = P->m[r][0] * l[0] + P->m[r][1] * l[1] + P->m[r][2] * l[2] + P->m[r][3];
}

/* Culling como en la PSP: se dibujan las caras antihorarias vistas desde la
 * cámara (en pantalla, con Y hacia abajo, eso es d < 0). `invertir` = reflejo
 * XOR pasada de contorno. */
static int visible(const Vp *p, int invertir) {
    float d = (p[1].x - p[0].x) * (p[2].y - p[0].y) - (p[2].x - p[0].x) * (p[1].y - p[0].y);
    return invertir ? d > 0 : d < 0;
}

static void dibujar(const Montaje *m, int cx0, int cy0, float rot, float tpose) {
    PoseMat pose[WG_MONTAJE_MAX];
    montaje_pose(m, tpose, pose);
    Cam c = { cosf(rot), sinf(rot), cosf(0.35f), sinf(0.35f),
              montaje_escala_lado(m, 1.0f) * 0.62f * (float)CW * s_zoom, (float)cx0, (float)cy0,
              0.5f * (m->max[1] - m->min[1]) };
    if (s_head_view) {
        for (int i = 0; i < m->n; i++) {
            const PiezaMontada *pz = &m->pieza[i];
            if (pz->parte != 0) continue;               /* PARTE_CABEZA */
            const MeshParte *pt = &pz->mesh->hdr->parte[0];
            float ext = 0.01f, mid[3], w[3];
            for (int k = 0; k < 3; k++) {
                mid[k] = 0.5f * (pt->min[k] + pt->max[k]);
                ext = fmaxf(ext, pz->scale * (pt->max[k] - pt->min[k]));
            }
            for (int r = 0; r < 3; r++)
                w[r] = pose[i].m[r][0] * mid[0] + pose[i].m[r][1] * mid[1] + pose[i].m[r][2] * mid[2] + pose[i].m[r][3];
            c.esc = 0.62f * (float)CW * s_zoom / ext;
            Vp o;
            proyectar(&c, w, &o);
            c.cx0 += (float)cx0 - o.x;
            c.cy0 += (float)cy0 - o.y;
        }
    }
    float L[3], R[3];
    float ln = sqrtf(LUZ[0] * LUZ[0] + LUZ[1] * LUZ[1] + LUZ[2] * LUZ[2]);
    float rn = sqrtf(RELL[0] * RELL[0] + RELL[1] * RELL[1] + RELL[2] * RELL[2]);
    for (int k = 0; k < 3; k++) { L[k] = LUZ[k] / ln; R[k] = RELL[k] / rn; }

    /* Pasada principal */
    for (int i = 0; i < m->n; i++) {
        const PiezaMontada *pz = &m->pieza[i];
        const Mesh *me = pz->mesh;
        const MeshParte *pt = &me->hdr->parte[pz->parte];
        for (int t = 0; t < pt->index_count; t += 3) {
            Vp P[3];
            for (int k = 0; k < 3; k++) {
                const MeshVertex *v = &me->vertices[me->indices[pt->index_start + t + k]];
                float w[3];
                pieza_mundo(pz, &pose[i], v->x, v->y, v->z, w);
                proyectar(&c, w, &P[k]);
                float nl0[3] = { v->nx / 127.0f, v->ny / 127.0f, v->nz / 127.0f }, n[3];
                for (int r = 0; r < 3; r++)
                    n[r] = pose[i].m[r][0] * nl0[0] + pose[i].m[r][1] * nl0[1] + pose[i].m[r][2] * nl0[2];
                float nl = sqrtf(n[0] * n[0] + n[1] * n[1] + n[2] * n[2]);
                float dl = nl > 0 ? (n[0] * L[0] + n[1] * L[1] + n[2] * L[2]) / nl : 0;
                float dr = nl > 0 ? (n[0] * R[0] + n[1] * R[1] + n[2] * R[2]) / nl : 0;
                float f[3];
                for (int q = 0; q < 3; q++)
                    f[q] = AMBIENTE + DIFUSA[q] * fmaxf(0.0f, dl) + RELLENO[q] * fmaxf(0.0f, dr);
                P[k].r = (v->color & 255) / 255.0f * f[0];
                P[k].g = ((v->color >> 8) & 255) / 255.0f * f[1];
                P[k].b = ((v->color >> 16) & 255) / 255.0f * f[2];
                P[k].u = v->u / 32768.0f;
                P[k].v = v->v / 32768.0f;
            }
            if (visible(P, pz->espejo)) triangulo(P, me, 0);
        }
    }
    /* Contorno: caras traseras del casco, en negro */
    for (int i = 0; i < m->n; i++) {
        const PiezaMontada *pz = &m->pieza[i];
        const Mesh *me = pz->mesh;
        const MeshParte *pt = &me->hdr->parte[pz->parte];
        for (int t = 0; t < pt->casco_count; t += 3) {
            Vp P[3];
            for (int k = 0; k < 3; k++) {
                const HullVertex *v = &me->casco[me->casco_indices[pt->casco_start + t + k]];
                float w[3];
                pieza_mundo(pz, &pose[i], v->x, v->y, v->z, w);
                proyectar(&c, w, &P[k]);
            }
            if (visible(P, !pz->espejo)) triangulo(P, NULL, 1);
        }
    }
}

int main(int argc, char **argv) {
    if (argc < 6) {
        fprintf(stderr, "uso: %s salida.ppm columnas giro t_pose criatura...\n", argv[0]);
        return 1;
    }
    const char *zoom = getenv("VISOR_ZOOM");
    if (zoom && atof(zoom) > 0) s_zoom = (float)atof(zoom);
    s_head_view = getenv("VISOR_CABEZA") != NULL;
    const char *celda = getenv("VISOR_CELDA");
    if (celda && atoi(celda) >= 64) { CW = atoi(celda); CH = CW * 5 / 6; }
    const char *salida = argv[1];
    int cols = atoi(argv[2]);
    float rot = (float)atof(argv[3]);
    float tpose = (float)atof(argv[4]);
    argv++;
    int n = argc - 5;
    int filas = (n + cols - 1) / cols;
    W = CW * cols;
    H = CH * filas;
    img = malloc((size_t)W * H * 3);
    zb = malloc((size_t)W * H * sizeof(float));
    for (int i = 0; i < W * H; i++) {
        img[i * 3] = 32; img[i * 3 + 1] = 48; img[i * 3 + 2] = 64;
        zb[i] = 1e9f;
    }
    for (int i = 0; i < n; i++) {
        int id[5];
        int k = sscanf(argv[i + 4], "%d,%d,%d,%d,%d", &id[0], &id[1], &id[2], &id[3], &id[4]);
        const Mesh *f[WG_MESH_PARTES];
        for (int p = 0; p < WG_MESH_PARTES; p++)
            f[p] = (k == 5) ? (id[p] ? cargar(id[p]) : NULL) : cargar(id[0]);
        Montaje m;
        if (montar(f, &m) != 0) { fprintf(stderr, "no se pudo montar %s\n", argv[i + 4]); continue; }
        float head_scale = 1.0f;
        for (int k = 0; k < m.n; k++)
            if (m.pieza[k].parte == PARTE_CABEZA) head_scale = m.pieza[k].scale;
        printf("%-18s %2d piezas, %4d tris + %4d contorno, cabeza x%.2f\n", argv[i + 4], m.n,
               montaje_triangulos(&m), montaje_triangulos_casco(&m), head_scale);
        const char *arroba = strchr(argv[i + 4], '@');
        float giro = arroba ? (float)atof(arroba + 1) : rot;
        s_clip[0] = (i % cols) * CW; s_clip[1] = s_clip[0] + CW - 1;
        s_clip[2] = (i / cols) * CH; s_clip[3] = s_clip[2] + CH - 1;
        dibujar(&m, (i % cols) * CW + CW / 2, (i / cols) * CH + CH / 2, giro, tpose);
    }
    FILE *o = fopen(salida, "wb");
    if (!o) return 1;
    fprintf(o, "P6\n%d %d\n255\n", W, H);
    fwrite(img, 1, (size_t)W * H * 3, o);
    fclose(o);
    return 0;
}
