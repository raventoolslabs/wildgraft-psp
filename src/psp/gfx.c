/* gfx.c — Render con sceGu/sceGum. Doble buffer 480x272x32bpp con swap estándar.
 *
 * Presupuesto de VRAM (2 MB): 2 framebuffers 8888 + depth 16-bit a 512 de ancho
 *   2*(512*272*4) + (512*272*2) = 1.11 MB + 0.28 MB = ~1.39 MB  -> cabe de sobra.
 */
#include "gfx.h"
#include "watchdog.h"
#include <pspgu.h>
#include <pspgum.h>
#include <pspdisplay.h>
#include <pspkernel.h>
#include <math.h>

/* Suelo compartido: quad en y=0 (int16 al máximo rango; se escala a mundo). */
typedef struct { unsigned int color; short x, y, z, pad; } FloorVertex;  /* 12 B */
static const FloorVertex s_floor[4] __attribute__((aligned(16))) = {
    {0xff5a4636, -32767, 0, -32767, 0},
    {0xff5a4636,  32767, 0, -32767, 0},
    {0xff6e5a46,  32767, 0,  32767, 0},
    {0xff6e5a46, -32767, 0,  32767, 0},
};
static const unsigned short s_floor_idx[6] __attribute__((aligned(16))) = {
    0, 1, 2, 0, 2, 3
};

#define BUF_W 512
#define FRAME_SIZE (BUF_W * WG_SCR_H * 4)      /* un framebuffer de 32 bpp */

/* Suelo: color 8888 + pos int16 (mismo layout que FloorVertex). */
#define WG_VTYPE (GU_INDEX_16BIT | GU_COLOR_8888 | GU_VERTEX_16BIT | GU_TRANSFORM_3D)

/* Modelos WGM3 (ver core/mesh.h): UV16 + color + normal8 + pos16. */
#define WG_VTYPE_MODELO (GU_TEXTURE_16BIT | GU_COLOR_8888 | GU_NORMAL_8BIT | \
                         GU_VERTEX_16BIT | GU_INDEX_16BIT | GU_TRANSFORM_3D)
/* Casco del contorno: solo posición; el color lo da sceGuColor. */
#define WG_VTYPE_CASCO (GU_VERTEX_16BIT | GU_INDEX_16BIT | GU_TRANSFORM_3D)
/* Sombra: abanico con color (alfa) y posición float, sin índices. */
#define WG_VTYPE_SOMBRA (GU_COLOR_8888 | GU_VERTEX_32BITF | GU_TRANSFORM_3D)

/* Cara frontal de los modelos: build_model.py los orienta antihorarios vistos
 * desde fuera = GU_CCW (comprobado en PPSSPP). Las piezas reflejadas (escala Z
 * negativa) invierten el sentido en pantalla, y el casco del contorno se dibuja
 * por sus caras traseras. */
#define WG_FRONT_BASE GU_CCW
#define WG_FRONT_INV  GU_CW

/* Luces fijas en el mundo (vector HACIA la luz) y colores (0xAABBGGRR):
 * principal cálida desde arriba-delante, relleno frío desde atrás-izquierda. */
#define WG_LUZ_DIFUSA   0xffd4dce4
#define WG_LUZ_RELLENO  0xff6a5444
#define WG_LUZ_AMBIENTE 0xff4c4c4c
#define WG_COLOR_CONTORNO 0xff1c1a18

#define SOMBRA_SEG 16
typedef struct { unsigned int color; float x, y, z; } SombraVertex;
static SombraVertex s_sombra[SOMBRA_SEG + 2] __attribute__((aligned(16)));

/* Suelo circular (pedestal): abanico unitario con degradado lima del centro al
 * borde + aro en el borde. Colores fijos: se rellenan una vez en wg_gfx_init. */
#define DISCO_SEG 40
static SombraVertex s_disco[DISCO_SEG + 2] __attribute__((aligned(16)));
static SombraVertex s_aro[DISCO_SEG + 1]   __attribute__((aligned(16)));

static ScePspFMatrix4 s_view;                 /* vista de la cámara, sin escala */
static float s_aspect = (float)WG_SCR_W / (float)WG_SCR_H;  /* aspecto del viewport */

/* Luz: una direccional fija en el mundo + ambiente; el color de vértice hace de
 * material (ambiente y difuso). Se fija entero antes de cada criatura porque el
 * contorno cambia el material con sceGuColor. */
static void estado_luz(void) {
    ScePspFVector3 dir = { 0.40f, 0.82f, 0.41f };   /* hacia la luz, normalizado */
    ScePspFVector3 rel = { -0.55f, 0.25f, -0.80f };  /* relleno, normalizado */
    sceGuLight(0, GU_DIRECTIONAL, GU_AMBIENT_AND_DIFFUSE, &dir);
    sceGuLightColor(0, GU_DIFFUSE, WG_LUZ_DIFUSA);
    sceGuLightColor(0, GU_AMBIENT, 0xff000000);
    sceGuLightAtt(0, 1.0f, 0.0f, 0.0f);
    sceGuEnable(GU_LIGHT0);
    sceGuLight(1, GU_DIRECTIONAL, GU_AMBIENT_AND_DIFFUSE, &rel);
    sceGuLightColor(1, GU_DIFFUSE, WG_LUZ_RELLENO);
    sceGuLightColor(1, GU_AMBIENT, 0xff000000);
    sceGuLightAtt(1, 1.0f, 0.0f, 0.0f);
    sceGuEnable(GU_LIGHT1);
    sceGuDisable(GU_LIGHT2);
    sceGuDisable(GU_LIGHT3);
    sceGuAmbient(WG_LUZ_AMBIENTE);
    sceGuModelColor(0xff000000, 0xffffffff, 0xffffffff, 0xff000000);
    sceGuColorMaterial(GU_AMBIENT | GU_DIFFUSE);
}

/* Los vértices GU_VERTEX_16BIT los normaliza el hardware a [-1,1) (valor/32768).
 * Por eso la escala a mundo es directamente `scale` (sin volver a dividir). */

/* A 64 bytes (línea de caché) y con su tamaño múltiplo de 64: la CPU la escribe sin
 * caché, y si compartiera línea con otra variable, al volcarse esa línea la pisaría. */
static unsigned int __attribute__((aligned(64))) s_list[262144];
static void *s_draw = (void *)0;              /* offset del buffer de dibujo actual */

void wg_gfx_init(void) {
    s_draw = (void *)0;

    sceGuInit();
    sceGuStart(GU_DIRECT, s_list);
    sceGuDrawBuffer(GU_PSM_8888, (void *)0, BUF_W);
    sceGuDispBuffer(WG_SCR_W, WG_SCR_H, (void *)FRAME_SIZE, BUF_W);
    sceGuDepthBuffer((void *)(FRAME_SIZE * 2), BUF_W);
    sceGuOffset(2048 - (WG_SCR_W / 2), 2048 - (WG_SCR_H / 2));
    sceGuViewport(2048, 2048, WG_SCR_W, WG_SCR_H);
    sceGuDepthRange(65535, 0);
    sceGuScissor(0, 0, WG_SCR_W, WG_SCR_H);
    sceGuEnable(GU_SCISSOR_TEST);
    sceGuDepthFunc(GU_GEQUAL);
    sceGuEnable(GU_DEPTH_TEST);
    sceGuShadeModel(GU_SMOOTH);
    sceGuDisable(GU_CULL_FACE);   /* las piezas reflejadas invierten el winding */
    sceGuDisable(GU_TEXTURE_2D);
    sceGuDisable(GU_LIGHTING);
    sceGuFinish();
    sceGuSync(GU_SYNC_FINISH, GU_SYNC_WHAT_DONE);
    sceDisplayWaitVblankStart();
    sceGuDisplay(GU_TRUE);

    /* Sombra: abanico unitario, opaco (alfa 0x70) en el centro y nulo en el borde. */
    s_sombra[0].color = 0x70000000; s_sombra[0].x = 0.0f; s_sombra[0].y = 0.0f; s_sombra[0].z = 0.0f;
    for (int i = 0; i <= SOMBRA_SEG; i++) {
        float a = (float)i * (2.0f * GU_PI / SOMBRA_SEG);
        SombraVertex *v = &s_sombra[1 + i];
        v->color = 0x00000000;
        v->x = cosf(a); v->y = 0.0f; v->z = -sinf(a);
    }
    sceKernelDcacheWritebackRange(s_sombra, sizeof(s_sombra));

    /* Disco del suelo: lima ~25 % en el centro, ~3 % en el borde; aro ~30 %. */
    s_disco[0].color = 0x403cf0c8; s_disco[0].x = 0.0f; s_disco[0].y = 0.0f; s_disco[0].z = 0.0f;
    for (int i = 0; i <= DISCO_SEG; i++) {
        float a = (float)i * (2.0f * GU_PI / DISCO_SEG);
        SombraVertex *v = &s_disco[1 + i];
        v->color = 0x083cf0c8;
        v->x = cosf(a); v->y = 0.0f; v->z = -sinf(a);
        s_aro[i].color = 0x503cf0c8;
        s_aro[i].x = v->x; s_aro[i].y = 0.0f; s_aro[i].z = v->z;
    }
    sceKernelDcacheWritebackRange(s_disco, sizeof(s_disco));
    sceKernelDcacheWritebackRange(s_aro, sizeof(s_aro));

    /* El suelo es dato estático que lee la GPU: writeback de la dcache una vez. */
    sceKernelDcacheWritebackRange(s_floor, sizeof(s_floor));
    sceKernelDcacheWritebackRange(s_floor_idx, sizeof(s_floor_idx));
}

const void *wg_gfx_list(int *size) {
    *size = (int)sizeof s_list;
    return s_list;
}

void wg_gfx_term(void) {
    sceGuTerm();
}

void wg_gfx_begin(void) {
    sceGuStart(GU_DIRECT, s_list);
    /* Reset del estado que deja el overlay de texto (textura/blend/sin depth). */
    sceGuDisable(GU_TEXTURE_2D);
    sceGuDisable(GU_BLEND);
    sceGuDisable(GU_LIGHTING);
    sceGuDisable(GU_CULL_FACE);
    sceGuEnable(GU_DEPTH_TEST);
    sceGuDepthMask(GU_FALSE);
    sceGuClearColor(0xff403020); /* azul-gris oscuro (ABGR) */
    sceGuClearDepth(0);
    sceGuClear(GU_COLOR_BUFFER_BIT | GU_DEPTH_BUFFER_BIT);
}

/* Cámara que renderiza una criatura DENTRO de una caja de pantalla (x,y,w,h) sin
 * tocar el viewport global (PPSSPP escala mal viewports pequeños a resolución
 * interna alta): mantiene el viewport a pantalla completa y confina el modelo con
 * (1) un scissor a la caja y (2) una proyección DESCENTRADA que mapea el volumen
 * de vista al subrango NDC de la caja. Robusta a cualquier resolución. */
/* Cámara de caja con un campo de visión vertical `fov` (grados). `aim_y` es la fila
 * de pantalla en la que cae el punto al que mira (el centro de la caja, salvo para
 * apoyar los pies en una fila fija). */
static void camera_box_fov(const float eye[3], const float center[3],
                           int x, int y, int w, int h, float fov, float aim_y) {
    sceGuEnable(GU_SCISSOR_TEST);          /* reasegura el recorte a la caja */
    sceGuScissor(x, y, x + w, y + h);

    /* Subrango NDC de la caja (NDC: x derecha, y arriba). */
    float cx = 2.0f * ((float)x + (float)w * 0.5f) / (float)WG_SCR_W - 1.0f;
    float cy = 1.0f - 2.0f * aim_y / (float)WG_SCR_H;
    float hw = (float)w / (float)WG_SCR_W;
    float hh = (float)h / (float)WG_SCR_H;

    /* Matriz que escala el NDC [-1,1] al subrango de la caja y lo traslada a su
     * centro (traslación en la columna w: se multiplica por w de clip). */
    ScePspFMatrix4 sub;
    sub.x.x = hw;  sub.x.y = 0;   sub.x.z = 0; sub.x.w = 0;
    sub.y.x = 0;   sub.y.y = hh;  sub.y.z = 0; sub.y.w = 0;
    sub.z.x = 0;   sub.z.y = 0;   sub.z.z = 1; sub.z.w = 0;
    sub.w.x = cx;  sub.w.y = cy;  sub.w.z = 0; sub.w.w = 1;

    sceGumMatrixMode(GU_PROJECTION);
    sceGumLoadMatrix(&sub);
    sceGumPerspective(fov, (float)w / (float)h, 0.5f, 1000.0f);  /* = sub · P */

    ScePspFVector3 e = {eye[0], eye[1], eye[2]};
    ScePspFVector3 c = {center[0], center[1], center[2]};
    ScePspFVector3 up = {0.0f, 1.0f, 0.0f};
    sceGumMatrixMode(GU_VIEW);
    sceGumLoadIdentity();
    sceGumLookAt(&e, &c, &up);
    sceGumStoreMatrix(&s_view);
}

void wg_gfx_camera_caja(const float eye[3], const float center[3],
                        int x, int y, int w, int h) {
    camera_box_fov(eye, center, x, y, w, h, 70.0f, (float)y + (float)h * 0.5f);
}

/* Restaura el scissor a pantalla completa (tras dibujar en cajas). */
void wg_gfx_scissor_full(void) {
    sceGuScissor(0, 0, WG_SCR_W, WG_SCR_H);
}

/* Restaura el estado de render 3D tras el overlay 2D (sin abrir lista ni
 * limpiar): para intercalar 2D de fondo -> 3D -> presentar. */
void wg_gfx_resume_3d(void) {
    sceGuDisable(GU_TEXTURE_2D);
    sceGuDisable(GU_BLEND);
    sceGuDisable(GU_LIGHTING);
    sceGuDisable(GU_CULL_FACE);
    sceGuEnable(GU_DEPTH_TEST);
    sceGuDepthMask(GU_FALSE);
}

void wg_gfx_camera(const float eye[3], const float center[3]) {
    ScePspFVector3 e = {eye[0], eye[1], eye[2]};
    ScePspFVector3 c = {center[0], center[1], center[2]};
    ScePspFVector3 up = {0.0f, 1.0f, 0.0f};

    sceGumMatrixMode(GU_PROJECTION);
    sceGumLoadIdentity();
    sceGumPerspective(70.0f, s_aspect, 0.5f, 1000.0f);

    sceGumMatrixMode(GU_VIEW);
    sceGumLoadIdentity();
    sceGumLookAt(&e, &c, &up);
    sceGumStoreMatrix(&s_view);
}

/* Matrices de una pieza con su pose `P` (unidades de modelo: p' = e·A·p + b,
 * con e la escala de la pieza). Para que la luz no dependa de que el GE
 * renormalice las normales, toda escala (σ = escala_mundo * quant * e) va en la
 * VISTA y la matriz de MODELO queda rígida (traslación + giros + reflejo):
 *   V·T(pos)·Ry·S(s)·[e·A|b]·S(q)  ==  [V·S(σ)] · [T(pos/σ)·Ry·[A | b/(q·e)]]  */
static void matrices_pieza(const PiezaMontada *p, const PoseMat *P,
                           const float pos[3], float rot_y, float s) {
    float q = p->mesh->hdr->quant;
    float e = p->scale;
    float sg = s * q * e;
    ScePspFVector3 vs = {sg, sg, sg};
    sceGumMatrixMode(GU_VIEW);
    sceGumLoadMatrix(&s_view);
    sceGumScale(&vs);

    ScePspFVector3 t = {pos[0] / sg, pos[1] / sg, pos[2] / sg};
    float ie = 1.0f / e, iqe = 1.0f / (q * e);
    ScePspFMatrix4 a;                      /* columnas x, y, z (base) y w (traslación) */
    a.x.x = P->m[0][0] * ie; a.x.y = P->m[1][0] * ie; a.x.z = P->m[2][0] * ie; a.x.w = 0.0f;
    a.y.x = P->m[0][1] * ie; a.y.y = P->m[1][1] * ie; a.y.z = P->m[2][1] * ie; a.y.w = 0.0f;
    a.z.x = P->m[0][2] * ie; a.z.y = P->m[1][2] * ie; a.z.z = P->m[2][2] * ie; a.z.w = 0.0f;
    a.w.x = P->m[0][3] * iqe; a.w.y = P->m[1][3] * iqe; a.w.z = P->m[2][3] * iqe; a.w.w = 1.0f;
    sceGumMatrixMode(GU_MODEL);
    sceGumLoadIdentity();
    sceGumTranslate(&t);
    sceGumRotateY(rot_y);
    sceGumMultMatrix(&a);
}

static void sombra(const Montaje *m, const float pos[3], float rot_y, float s) {
    ScePspFVector3 t = {pos[0], pos[1] + 0.01f, pos[2]};
    ScePspFVector3 e = {0.55f * (m->max[0] - m->min[0]) * s + 0.1f, 1.0f,
                        0.55f * (m->max[2] - m->min[2]) * s + 0.1f};
    sceGumMatrixMode(GU_VIEW);
    sceGumLoadMatrix(&s_view);
    sceGumMatrixMode(GU_MODEL);
    sceGumLoadIdentity();
    sceGumTranslate(&t);
    sceGumRotateY(rot_y);
    sceGumScale(&e);

    sceGuEnable(GU_BLEND);
    sceGuBlendFunc(GU_ADD, GU_SRC_ALPHA, GU_ONE_MINUS_SRC_ALPHA, 0, 0);
    sceGuDepthMask(GU_TRUE);              /* no escribe profundidad */
    sceGumDrawArray(GU_TRIANGLE_FAN, WG_VTYPE_SOMBRA, SOMBRA_SEG + 2, 0, s_sombra);
    sceGuDepthMask(GU_FALSE);
    sceGuDisable(GU_BLEND);
}

/* Disco de suelo bajo el montaje: radio = media huella horizontal (peor caso al
 * girar) con un poco de margen. No escribe profundidad; la criatura va encima. */
static void suelo_disco(const Montaje *m, const float pos[3], float s) {
    float bw = m->max[0] - m->min[0], bd = m->max[2] - m->min[2];
    float r = 0.42f * sqrtf(bw * bw + bd * bd) * s;
    ScePspFVector3 t = {pos[0], pos[1] + 0.005f, pos[2]};
    ScePspFVector3 e = {r, 1.0f, r};
    sceGumMatrixMode(GU_VIEW);
    sceGumLoadMatrix(&s_view);
    sceGumMatrixMode(GU_MODEL);
    sceGumLoadIdentity();
    sceGumTranslate(&t);
    sceGumScale(&e);

    sceGuDisable(GU_LIGHTING);
    sceGuDisable(GU_TEXTURE_2D);
    sceGuDisable(GU_CULL_FACE);
    sceGuEnable(GU_BLEND);
    sceGuBlendFunc(GU_ADD, GU_SRC_ALPHA, GU_ONE_MINUS_SRC_ALPHA, 0, 0);
    sceGuDepthMask(GU_TRUE);              /* no escribe profundidad */
    sceGumDrawArray(GU_TRIANGLE_FAN, WG_VTYPE_SOMBRA, DISCO_SEG + 2, 0, s_disco);
    sceGumDrawArray(GU_LINE_STRIP,   WG_VTYPE_SOMBRA, DISCO_SEG + 1, 0, s_aro);
    sceGuDepthMask(GU_FALSE);
    sceGuDisable(GU_BLEND);
}

void wg_gfx_draw_montaje(const Montaje *m, const float pos[3], float rot_y, float scale,
                         float t, int flags) {
    PoseMat pose[WG_MONTAJE_MAX];
    montaje_pose(m, t, pose);

    if (flags & WG_DIBUJO_SUELO)
        suelo_disco(m, pos, scale);

    if (flags & WG_DIBUJO_SOMBRA)
        sombra(m, pos, rot_y, scale);

    /* --- Pasada principal: luz + textura (T8 con CLUT), por modelo --- */
    estado_luz();
    sceGuEnable(GU_LIGHTING);
    sceGuEnable(GU_CULL_FACE);
    sceGuEnable(GU_TEXTURE_2D);
    sceGuTexFunc(GU_TFX_MODULATE, GU_TCC_RGB);
    sceGuTexFilter(GU_LINEAR, GU_LINEAR);
    sceGuTexWrap(GU_CLAMP, GU_CLAMP);
    sceGuTexScale(1.0f, 1.0f);            /* UV16 normalizado: [0,1) = toda la textura */
    sceGuTexOffset(0.0f, 0.0f);
    sceGuClutMode(GU_PSM_8888, 0, 0xff, 0);

    unsigned int hecho = 0;               /* bit i = pieza i ya dibujada */
    for (int i = 0; i < m->n; i++) {
        if (hecho & (1u << i)) continue;
        const Mesh *mesh = m->pieza[i].mesh;
        const MeshHeader *h = mesh->hdr;
        int tw = 1 << h->tex_log2w, th = 1 << h->tex_log2h;
        sceGuClutLoad(WG_MESH_CLUT_N / 8, mesh->clut);
        sceGuTexMode(GU_PSM_T8, 0, 0, 1);  /* swizzle */
        sceGuTexImage(0, tw, th, tw, mesh->textura);

        for (int j = i; j < m->n; j++) {
            const PiezaMontada *p = &m->pieza[j];
            if (p->mesh != mesh) continue;
            hecho |= 1u << j;
            const MeshParte *pt = &h->parte[p->parte];
            matrices_pieza(p, &pose[j], pos, rot_y, scale);
            sceGuFrontFace(p->espejo ? WG_FRONT_INV : WG_FRONT_BASE);
            sceGumDrawArray(GU_TRIANGLES, WG_VTYPE_MODELO, pt->index_count,
                            mesh->indices + pt->index_start, mesh->vertices);
        }
    }
    sceGuDisable(GU_TEXTURE_2D);
    sceGuDisable(GU_LIGHTING);

    /* --- Contorno: casco inflado, solo sus caras traseras, casi negro --- */
    if (flags & WG_DIBUJO_CONTORNO) {
        sceGuColor(WG_COLOR_CONTORNO);
        for (int i = 0; i < m->n; i++) {
            const PiezaMontada *p = &m->pieza[i];
            const MeshParte *pt = &p->mesh->hdr->parte[p->parte];
            if (!pt->casco_count) continue;
            matrices_pieza(p, &pose[i], pos, rot_y, scale);
            sceGuFrontFace(p->espejo ? WG_FRONT_BASE : WG_FRONT_INV);
            sceGumDrawArray(GU_TRIANGLES, WG_VTYPE_CASCO, pt->casco_count,
                            p->mesh->casco_indices + pt->casco_start, p->mesh->casco);
        }
    }

    sceGuDisable(GU_CULL_FACE);
    sceGumMatrixMode(GU_VIEW);
    sceGumLoadMatrix(&s_view);
}

void wg_gfx_draw_raw(const void *vertices, const unsigned short *indices,
                     int index_count, float scale) {
    float s = scale;
    ScePspFVector3 t = {0.0f, 0.0f, 0.0f};
    ScePspFVector3 sc = {s, s, s};

    sceGumMatrixMode(GU_MODEL);
    sceGumLoadIdentity();
    sceGumTranslate(&t);
    sceGumScale(&sc);

    sceGumDrawArray(GU_TRIANGLES, WG_VTYPE, index_count, indices, vertices);
}

void wg_gfx_draw_floor(float scale) {
    wg_gfx_draw_raw(s_floor, s_floor_idx, 6, scale);
}

int wg_gfx_finish(void) {
    sceGuFinish();
    wg_watchdog_step(WG_STEP_GE_WAIT);
    sceGuSync(GU_SYNC_FINISH, GU_SYNC_WHAT_DONE);
    return (int)s_draw; /* buffer recién dibujado: aquí va el overlay de texto */
}

void wg_gfx_present(void) {
    wg_watchdog_step(WG_STEP_VBLANK);
    sceDisplayWaitVblankStart();
    s_draw = sceGuSwapBuffers(); /* muestra el buffer dibujado, devuelve el siguiente */
}

#define TAN35 0.7002075f   /* tan(35°): mitad del FOV vertical (70°) */
/* Encuadra la cámara en la caja y dibuja con la escala `s` ya decidida. */
static void draw_in_box(const Montaje *m, int x, int y, int w, int h,
                        float rot_y, float t, int flags, float s, float half_v, float D,
                        float fov) {
    float bh = m->max[1] - m->min[1];
    float cy = bh * s * 0.5f;                /* centro vertical del modelo en mundo */
    float eye[3]    = { 0.0f, cy + 0.10f * half_v, D };
    float center[3] = { 0.0f, cy, 0.0f };
    float pos[3]    = { 0.0f, 0.0f, 0.0f };
    camera_box_fov(eye, center, x, y, w, h, fov, (float)y + (float)h * 0.5f);
    wg_gfx_draw_montaje(m, pos, rot_y, s, t, flags);
}

/* Escala máxima con la que el montaje cabe en la caja al girar. */
static float fit_scale(const Montaje *m, int w, int h, float half_v) {
    float bw = m->max[0] - m->min[0];        /* ancho del modelo */
    float bd = m->max[2] - m->min[2];        /* fondo del modelo */
    float bh = m->max[1] - m->min[1];        /* alto del modelo (min[1]=0) */
    float horiz = sqrtf(bw * bw + bd * bd);  /* huella horizontal peor caso al girar */
    if (bh < 0.01f) bh = 0.01f;
    if (horiz < 0.01f) horiz = 0.01f;
    float ar = (float)w / (float)h;
    float s_alto  = 1.55f * half_v / bh;          /* que quepa en alto */
    float s_ancho = 1.55f * half_v * ar / horiz;  /* que quepa en ancho */
    return (s_alto < s_ancho ? s_alto : s_ancho) * 0.80f;  /* margen para la animación */
}

#define BOX_CAM_D 4.0f                        /* distancia de cámara (poca distorsión) */

void wg_gfx_draw_montaje_en_caja(const Montaje *m, int x, int y, int w, int h,
                                 float rot_y, float t, int flags) {
    float half_v = BOX_CAM_D * TAN35;        /* semialto visible a z=0 */
    draw_in_box(m, x, y, w, h, rot_y, t, flags, fit_scale(m, w, h, half_v), half_v, BOX_CAM_D, 70.0f);
}

/* Escala a tamaño percibido `size` (ver wg_gfx_draw_montaje_en_caja_tam) y
 * cámara alejada `cam_dist` veces: deja su distancia en *D y su campo en *fov. */
static float size_scale(const Montaje *m, int w, int h, float rot_y, float size,
                        float cam_dist, float *D, float *fov) {
    float half_v = BOX_CAM_D * TAN35;
    float bw = m->max[0] - m->min[0];
    float bd = m->max[2] - m->min[2];
    float bh = m->max[1] - m->min[1];
    /* Ancho visible y fondo hacia la cámara con este giro (la cámara mira por -Z). */
    float wx = fabsf(bw * cosf(rot_y)) + fabsf(bd * sinf(rot_y));
    float dz = fabsf(bw * sinf(rot_y)) + fabsf(bd * cosf(rot_y));
    if (bh < 0.01f) bh = 0.01f;
    if (wx < 0.01f) wx = 0.01f;
    if (dz < 0.01f) dz = 0.01f;
    /* Tamaño percibido ~ media geométrica de ancho y alto en pantalla. */
    float s = size * 2.0f * half_v / sqrtf(wx * bh);
    /* Que quepa entero, con margen para la perspectiva y la animación... */
    float fit_h = 0.80f * 2.0f * half_v / bh;
    float fit_w = 0.72f * 2.0f * half_v * ((float)w / (float)h) / wx;
    /* Cámara alejada `k` veces con el campo de visión estrechado lo mismo: igual
     * encuadre a z=0, pero la perspectiva se aplana (lo cercano no se agranda). */
    float k = cam_dist < 1.0f ? 1.0f : cam_dist;
    *D = BOX_CAM_D * k;
    *fov = 2.0f * atanf(TAN35 / k) * (180.0f / 3.14159265f);
    /* ...y que lo más cercano nunca cruce la cámara. */
    float fit_d = 2.0f * *D / dz;
    if (s > fit_h) s = fit_h;
    if (s > fit_w) s = fit_w;
    if (s > fit_d) s = fit_d;
    return s;
}

void wg_gfx_draw_montaje_en_caja_tam(const Montaje *m, int x, int y, int w, int h,
                                     float rot_y, float t, int flags, float size,
                                     float cam_dist) {
    float D, fov;
    float s = size_scale(m, w, h, rot_y, size, cam_dist, &D, &fov);
    draw_in_box(m, x, y, w, h, rot_y, t, flags, s, BOX_CAM_D * TAN35, D, fov);
}

void wg_gfx_draw_montaje_en_suelo(const Montaje *m, int x, int y, int w, int h,
                                  float rot_y, float t, int flags, float size,
                                  float cam_dist, float pitch, int feet_y, int clip_y) {
    float D, fov;
    float s = size_scale(m, w, h, rot_y, size, cam_dist, &D, &fov);
    /* Que quepa entre la fila de los pies y el borde de arriba: lo alto del modelo
     * más su mitad trasera, que la inclinación levanta. */
    float half_v = BOX_CAM_D * TAN35;
    float bh = m->max[1] - m->min[1];
    float bw = m->max[0] - m->min[0], bd = m->max[2] - m->min[2];
    float reach = bh * cosf(pitch) + 0.5f * sqrtf(bw * bw + bd * bd) * sinf(pitch);
    float room = 0.92f * (float)(feet_y - y) * 2.0f * half_v / (float)h;
    if (reach > 0.01f && s > room / reach) s = room / reach;
    /* Si algo opaco la tapa desde `clip_y`, sube lo justo para que asome el 70 %
     * de su alto, y al menos 48 px (o entera, si es más baja). */
    if (clip_y > 0) {
        float tall = bh * cosf(pitch) * s * (float)h / (2.0f * half_v);
        float show = 0.7f * tall;
        if (show < 48.0f) show = tall < 48.0f ? tall : 48.0f;
        float raise = (float)clip_y + tall - show;
        if ((float)feet_y > raise) feet_y = (int)raise;
    }
    /* Mira al suelo bajo el centro del modelo, que cae en la fila de los pies. */
    float eye[3]    = { 0.0f, D * sinf(pitch), D * cosf(pitch) };
    float center[3] = { 0.0f, 0.0f, 0.0f };
    float pos[3]    = { 0.0f, 0.0f, 0.0f };
    camera_box_fov(eye, center, x, y, w, h, fov, (float)feet_y);
    wg_gfx_draw_montaje(m, pos, rot_y, s, t, flags);
}
