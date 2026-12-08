/* result_scene.c — Resultado de la fusión: modelo, nombre, tipos, stats y ataques. */
#include "result_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../core/creature.h"
#include <pspctrl.h>
#include <math.h>
#include <stdio.h>

#define PI 3.14159265358979f

void result_scene_init(ResultScene *s, AppContext *app) {
    s->app = app;
    s->rot = 0.0f;
    s->t = 0.0f;
    s->mont_ok = 0;

    /* Un slot de modelo por donante distinto; cada ranura apunta al suyo. */
    const Fusion *f = &app->fusion;
    int ids[WG_MODEL_SLOTS], ok[WG_MODEL_SLOTS], n = 0;
    const Mesh *fuente[WG_NUM_PARTES];
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        fuente[p] = 0;
        int id = f->donante_id[p];
        if (!id) continue;                       /* ranura vacía */
        int k = 0;
        while (k < n && ids[k] != id) k++;
        if (k == n) {
            ids[n] = id;
            ok[n] = app_load_model(n, id, &s->mesh[n]);
            n++;
        }
        if (ok[k]) fuente[p] = &s->mesh[k];
    }
    s->mont_ok = (montar(fuente, &s->mont) == 0);
}

SceneId result_scene_update(ResultScene *s, const WgInput *in, float dt) {
    if (in->pressed & (PSP_CTRL_CIRCLE | PSP_CTRL_TRIANGLE | PSP_CTRL_CROSS))
        return SCENE_LAB;
    if (in->pressed & PSP_CTRL_START)
        return SCENE_TITLE;

    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

static unsigned int color_categoria(int cat) {
    switch (cat) {
        case CAT_FISICO:   return 0xff8080ff;  /* rojizo */
        case CAT_ESPECIAL: return 0xffffb080;  /* azulado */
        default:           return 0xffb0b0b0;  /* estado: gris */
    }
}

void result_scene_render(ResultScene *s, float fps) {
    (void)fps;
    const AppContext *app = s->app;
    const Fusion *f = &app->fusion;

    /* La criatura está en el origen (sobre el suelo); la cámara se desplaza a
     * la derecha para que quede en la mitad izquierda y el texto en la derecha. */
    const float eye[3]    = { 2.3f, 1.8f, 4.4f };
    const float center[3] = { 2.3f, 0.95f, 0.0f };
    const float X0 = 0.0f;

    wg_gfx_begin();
    wg_gfx_camera(eye, center);
    wg_gfx_draw_floor(1.5f);

    if (s->mont_ok) {
        float pos[3] = { X0, 0.0f, 0.0f };
        wg_gfx_draw_montaje(&s->mont, pos, s->rot, montaje_escala_lado(&s->mont, 2.6f),
                            s->t, WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    }

    /* --- Interfaz 2D --- */
    wg_text_begin();
    char buf[64], nombre[40];

    const char *h = "FUSION COMPLETADA";
    wg_text_draw_scaled((480 - wg_text_width(h, 1.2f)) / 2, 4, 0xff80ffd0, h, 1.2f);

    /* Columna derecha: ficha. */
    const int xr = 236;
    wg_ascii_fold(f->nombre, nombre, sizeof(nombre));
    wg_text_draw_scaled(xr, 28, 0xffffffff, nombre, 1.4f);
    snprintf(buf, sizeof(buf), "%s / %s", wg_tipo_nombre(f->tipo1), wg_tipo_nombre(f->tipo2));
    wg_text_draw(xr, 54, 0xff80e0ff, buf);
    snprintf(buf, sizeof(buf), "VIDA %d  ATQ %d  DEF %d", f->vida, f->atq, f->def);
    wg_text_draw(xr, 72, 0xffd0d0d0, buf);
    snprintf(buf, sizeof(buf), "VEL %d  ESP %d", f->vel, f->esp);
    wg_text_draw(xr, 88, 0xffd0d0d0, buf);

    wg_text_draw(xr, 108, 0xffa0ffa0, "ATAQUES (Nv)");
    const float SC = 0.8f;
    for (int i = 0; i < f->num_ataques; i++) {
        const Ataque *a = ataque_por_id(&app->ataques, f->ataque_id[i]);
        if (!a) continue;
        int y = 126 + i * 13;
        wg_ascii_fold(a->nombre, nombre, sizeof(nombre));
        snprintf(buf, sizeof(buf), "%2d %s", f->ataque_nivel[i], nombre);
        wg_text_draw_scaled(xr, y, color_categoria(a->categoria), buf, SC);
        if (a->potencia) {
            snprintf(buf, sizeof(buf), "%d", a->potencia);
            wg_text_draw_scaled(472 - wg_text_width(buf, SC), y, 0xff909090, buf, SC);
        }
    }
    if (f->num_ataques == 0)
        wg_text_draw_scaled(xr, 126, 0xff909090, "(sin datos de ataques)", SC);

    /* Columna izquierda, bajo el modelo: qué donante aporta cada parte. */
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        const Criatura *d = app->fusion_donantes[p];
        int y = 180 + p * 13;
        if (d) {
            wg_ascii_fold(d->nombre, nombre, sizeof(nombre));
            snprintf(buf, sizeof(buf), "%-6s %s", WG_PARTE_NOMBRE[p], nombre);
        } else {
            snprintf(buf, sizeof(buf), "%-6s (vacia)", WG_PARTE_NOMBRE[p]);
        }
        wg_text_draw_scaled(8, y, d ? 0xffc0c0c0 : 0xff707070, buf, SC);
    }

    wg_text_draw(8, 252, 0xff909090, "O/X: volver al lab   START: titulo");

    wg_gfx_finish();
    wg_gfx_present();
}
