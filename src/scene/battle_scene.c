/* battle_scene.c — Bestiario: visor de criaturas con overlay de datos. */
#include "battle_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include <pspctrl.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#define PI 3.14159265358979f

static void load_sel(BattleScene *s) {
    const Criatura *c = app_criatura(s->app, s->sel);
    s->mesh_ok = app_montar_animal(0, c->id, &s->mesh, &s->mont);
}

void battle_scene_init(BattleScene *s, AppContext *app) {
    s->app = app;
    s->sel = 0;
    s->rot = 0.0f;
    s->t = 0.0f;
    s->dist = 6.0f;
    load_sel(s);
}

SceneId battle_scene_update(BattleScene *s, const WgInput *in, float dt) {
    int n = s->app->bestiario.count;

    if (in->pressed & PSP_CTRL_LEFT)  { s->sel = (s->sel + n - 1) % n; load_sel(s); }
    if (in->pressed & PSP_CTRL_RIGHT) { s->sel = (s->sel + 1) % n;     load_sel(s); }

    if (in->buttons & PSP_CTRL_UP)   s->dist -= 4.0f * dt;   /* zoom */
    if (in->buttons & PSP_CTRL_DOWN) s->dist += 4.0f * dt;
    if (s->dist < 3.5f)  s->dist = 3.5f;
    if (s->dist > 12.0f) s->dist = 12.0f;

    /* El stick también orbita si está mapeado (extra, no imprescindible). */
    if (in->pressed & (PSP_CTRL_CIRCLE | PSP_CTRL_TRIANGLE))
        return SCENE_TITLE;

    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

void battle_scene_render(BattleScene *s, float fps) {
    const Criatura *c = app_criatura(s->app, s->sel);
    const float center[3] = { 0.0f, 1.0f, 0.0f };
    float eye[3] = { center[0] + s->dist * 0.5f, center[1] + 1.1f, center[2] + s->dist * 0.8f };

    wg_gfx_begin();
    wg_gfx_camera(eye, center);
    wg_gfx_draw_floor(2.0f);
    if (s->mesh_ok) {
        /* Tamaño en mundo según `tamano` (mayor dimensión del animal). */
        static const float LADO_TAM[4] = { 1.5f, 2.2f, 3.0f, 3.8f };
        float pos[3] = { 0.0f, 0.0f, 0.0f };
        wg_gfx_draw_montaje(&s->mont, pos, s->rot,
                            montaje_escala_lado(&s->mont, LADO_TAM[c->tamano & 3]),
                            s->t, WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    }

    /* --- Overlay de datos (texto por GU) --- */
    char nombre[32], habil[32], linea[64];
    wg_ascii_fold(c->nombre, nombre, sizeof(nombre));
    wg_ascii_fold(c->habilidad, habil, sizeof(habil));

    wg_text_begin();
    snprintf(linea, sizeof(linea), "Bestiario  #%03d/%03d  %s",
             c->id, s->app->bestiario.count, nombre);
    wg_text_draw(8, 6, 0xffffffff, linea);
    snprintf(linea, sizeof(linea), "Tipos: %s / %s",
             wg_tipo_nombre(c->tipo1), wg_tipo_nombre(c->tipo2));
    wg_text_draw(8, 24, 0xff80e0ff, linea);
    snprintf(linea, sizeof(linea), "VIDA %d  ATQ %d  DEF %d  VEL %d  ESP %d",
             c->vida, c->atq, c->def, c->vel, c->esp);
    wg_text_draw(8, 42, 0xffd0d0d0, linea);
    snprintf(linea, sizeof(linea), "Habilidad: %s", habil);
    wg_text_draw(8, 60, 0xffa0ffa0, linea);

    /* Partes propias: EXTRA (alas/pinzas) y el rasgo que vive en otra ranura. */
    static const char guion[] = "\xE2\x80\x94";   /* "—" en UTF-8 */
    char extra[24], rasgo[24];
    wg_ascii_fold(c->extra, extra, sizeof(extra));
    wg_ascii_fold(c->rasgo, rasgo, sizeof(rasgo));
    int has_extra = strcmp(c->extra, guion) != 0;
    int has_trait = strcmp(c->rasgo, guion) != 0;
    if (has_extra || has_trait) {
        snprintf(linea, sizeof(linea), "%s%s%s%s",
                 has_extra ? "Extra: " : "", has_extra ? extra : "",
                 has_trait ? (has_extra ? "   Rasgo: " : "Rasgo: ") : "", has_trait ? rasgo : "");
        wg_text_draw(8, 78, 0xffa0ffa0, linea);
    }

    snprintf(linea, sizeof(linea), "L/R: criatura   U/D: zoom   O: volver   %.0f fps", fps);
    wg_text_draw(8, 256, 0xffc0c0c0, linea);

    wg_gfx_finish();
    wg_gfx_present();
}
