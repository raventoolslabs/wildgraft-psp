/* lab_scene.c — Laboratorio de ADN: elegir dos donantes, repartir las 5 partes
 * entre ellos y fusionar. La lógica de la fusión vive en core/creature.c. */
#include "lab_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include <pspctrl.h>
#include <math.h>
#include <stdio.h>

#define PI 3.14159265358979f

/* Colores (0xAABBGGRR) de cada donante, usados en paneles y reparto. */
static const unsigned int COL_DONANTE[2] = { 0xffffc040, 0xff40a0ff };
#define COL_CURSOR 0xff40ffff
#define COL_GRIS   0xff909090

static void reload(LabScene *s, int slot) {
    const Criatura *c = app_criatura(s->app, s->sel[slot]);
    s->mesh_ok[slot] = app_montar_animal(slot, c->id, &s->mesh[slot], &s->mont[slot]);
}

static void donantes_actuales(const LabScene *s, const Criatura *d[WG_NUM_PARTES]) {
    for (int p = 0; p < WG_NUM_PARTES; p++)
        d[p] = app_criatura(s->app, s->sel[s->asign[p]]);
}

static void recalcular_previa(LabScene *s) {
    const Criatura *d[WG_NUM_PARTES];
    donantes_actuales(s, d);
    s->previa_ok = (fusionar(d, &s->previa) == 0);
}

void lab_scene_init(LabScene *s, AppContext *app) {
    /* Al volver desde el resultado se conservan donantes y reparto. */
    if (s->app != app) {
        s->app = app;
        s->sel[0] = 0;   /* Delfín */
        s->sel[1] = 1;   /* Orca */
        /* Reparto inicial: A aporta el cuerpo, B la cabeza y el extra. */
        s->asign[PARTE_TORSO]  = 0;
        s->asign[PARTE_PATAS]  = 0;
        s->asign[PARTE_COLA]   = 0;
        s->asign[PARTE_CABEZA] = 1;
        s->asign[PARTE_EXTRA]  = 1;
        s->fila = LAB_FILA_DONANTE_A;
    }
    s->rot = 0.0f;
    s->t = 0.0f;
    reload(s, 0);
    reload(s, 1);
    recalcular_previa(s);
}

/* Ejecuta la fusión con el reparto actual y la deja en el contexto global. */
static int ejecutar_fusion(LabScene *s) {
    AppContext *app = s->app;
    const Criatura *d[WG_NUM_PARTES];
    donantes_actuales(s, d);
    if (fusionar(d, &app->fusion) != 0) return 0;
    fusion_aprender(&app->fusion, d, &app->aprendizaje, &app->ataques);
    for (int p = 0; p < WG_NUM_PARTES; p++)
        app->fusion_donantes[p] = fusion_parte_disponible(d[p], p) ? d[p] : 0;
    return 1;
}

SceneId lab_scene_update(LabScene *s, const WgInput *in, float dt) {
    int n = s->app->bestiario.count;

    if (in->pressed & PSP_CTRL_UP)
        s->fila = (s->fila + LAB_NUM_FILAS - 1) % LAB_NUM_FILAS;
    if (in->pressed & PSP_CTRL_DOWN)
        s->fila = (s->fila + 1) % LAB_NUM_FILAS;

    int dir = 0;
    if (in->pressed & PSP_CTRL_LEFT)  dir = -1;
    if (in->pressed & PSP_CTRL_RIGHT) dir = +1;

    if (s->fila <= LAB_FILA_DONANTE_B) {
        if (dir) {
            int slot = s->fila - LAB_FILA_DONANTE_A;
            s->sel[slot] = (s->sel[slot] + n + dir) % n;
            reload(s, slot);
            recalcular_previa(s);
        }
    } else if (s->fila < LAB_FILA_FUSIONAR) {
        int p = s->fila - LAB_FILA_PARTE0;
        if (dir || (in->pressed & PSP_CTRL_CROSS)) {
            s->asign[p] ^= 1;                           /* A <-> B */
            recalcular_previa(s);
        }
    }

    if ((in->pressed & PSP_CTRL_START) ||
        (s->fila == LAB_FILA_FUSIONAR && (in->pressed & PSP_CTRL_CROSS))) {
        if (ejecutar_fusion(s))
            return SCENE_RESULTADO;
    }

    if (in->pressed & (PSP_CTRL_CIRCLE | PSP_CTRL_TRIANGLE))
        return SCENE_TITLE;

    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

static void panel(LabScene *s, int slot, int x, const char *titulo) {
    const Criatura *c = app_criatura(s->app, s->sel[slot]);
    char nombre[32], linea[48];
    wg_ascii_fold(c->nombre, nombre, sizeof(nombre));

    int activo = (s->fila == LAB_FILA_DONANTE_A + slot);
    if (activo) wg_text_draw(x - 14, 30, COL_CURSOR, ">");
    wg_text_draw(x, 30, activo ? COL_CURSOR : COL_DONANTE[slot], titulo);
    if (activo) wg_text_draw(x + wg_text_width(titulo, 1.0f) + 8, 30, COL_GRIS, "< >");

    snprintf(linea, sizeof(linea), "#%03d %s", c->id, nombre);
    wg_text_draw(x, 47, 0xffffffff, linea);
    snprintf(linea, sizeof(linea), "%s/%s", wg_tipo_nombre(c->tipo1), wg_tipo_nombre(c->tipo2));
    wg_text_draw(x, 64, 0xffb0e0ff, linea);
}

/* Columna central con el reparto de las 5 ranuras. */
static void reparto(LabScene *s) {
    static const char *const LETRA[2] = { "A", "B" };
    const int x_lab = 170, x_val = 246, y0 = 92, dy = 18;
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        int y = y0 + p * dy;
        int activo = (s->fila == LAB_FILA_PARTE0 + p);
        int quien = s->asign[p];
        const Criatura *d = app_criatura(s->app, s->sel[quien]);
        int disp = fusion_parte_disponible(d, p);

        if (activo) wg_text_draw(x_lab - 14, y, COL_CURSOR, ">");
        wg_text_draw(x_lab, y, activo ? COL_CURSOR : 0xffd0d0d0, WG_PARTE_NOMBRE[p]);

        char v[24];
        if (disp) snprintf(v, sizeof(v), activo ? "< %s >" : "  %s", LETRA[quien]);
        else      snprintf(v, sizeof(v), activo ? "< %s > -" : "  %s -", LETRA[quien]);
        wg_text_draw(x_val, y, disp ? COL_DONANTE[quien] : COL_GRIS, v);
    }
}

void lab_scene_render(LabScene *s, float fps) {
    (void)fps;
    /* Cámara frontal: cada donante queda bajo su panel, a un lado de la
     * columna de reparto. Sin suelo: a esta separación los cubos se saldrían
     * de él (y uno más grande cruzaría el near-plane). */
    const float eye[3]    = { 0.0f, 1.3f, 4.6f };
    const float center[3] = { 0.0f, 0.95f, 0.0f };

    wg_gfx_begin();
    wg_gfx_camera(eye, center);

    /* Tamaño de preview uniforme (mayor dimensión) para comparar donantes. */
    const float LADO = 1.9f, XD = 3.1f;
    for (int i = 0; i < 2; i++) {
        if (!s->mesh_ok[i]) continue;
        float pos[3] = { i ? XD : -XD, 0.1f, 0.0f };
        wg_gfx_draw_montaje(&s->mont[i], pos, s->rot, montaje_escala_lado(&s->mont[i], LADO),
                            s->t + 1.3f * (float)i, WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    }

    /* --- Interfaz 2D --- */
    wg_text_begin();

    const char *h = "LABORATORIO DE ADN";
    wg_text_draw_scaled((480 - wg_text_width(h, 1.4f)) / 2, 4, 0xff80ffd0, h, 1.4f);

    panel(s, 0, 20, "DONANTE A");
    panel(s, 1, 262, "DONANTE B");
    reparto(s);

    /* Vista previa: nombre y tipos de la fusión con el reparto actual. */
    if (s->previa_ok) {
        char nombre[32], linea[64];
        wg_ascii_fold(s->previa.nombre, nombre, sizeof(nombre));
        snprintf(linea, sizeof(linea), "= %s  %s/%s", nombre,
                 wg_tipo_nombre(s->previa.tipo1), wg_tipo_nombre(s->previa.tipo2));
        wg_text_draw((480 - wg_text_width(linea, 1.0f)) / 2, 188, 0xffffffff, linea);
    }

    /* Botón FUSIONAR. */
    int act = (s->fila == LAB_FILA_FUSIONAR);
    const char *f = act ? "> [ X ] FUSIONAR <" : "[ X ] FUSIONAR";
    wg_text_draw((480 - wg_text_width(f, 1.0f)) / 2, 216, act ? COL_CURSOR : 0xffd0ffd0, f);

    const char *ayuda = (s->fila <= LAB_FILA_DONANTE_B) ? "L/R: animal" :
                        (s->fila <  LAB_FILA_FUSIONAR)  ? "L/R/X: A/B" : "X: fusionar";
    char linea[80];
    snprintf(linea, sizeof(linea), "U/D: mover  %s  START: fusionar  O: volver", ayuda);
    wg_text_draw_scaled((480 - wg_text_width(linea, 0.85f)) / 2, 254, COL_GRIS, linea, 0.85f);

    wg_gfx_finish();
    wg_gfx_present();
}
