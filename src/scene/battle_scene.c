/* battle_scene.c — Bestiario con la maqueta de «Fusión completada»: cabecera,
 * caja 3D con el animal a la izquierda, datos (nombre, tipos,
 * habilidad, stats, ataques) a la derecha. ←→ cambia de animal. */
#include "battle_scene.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <stdio.h>
#include <string.h>

#define PI 3.14159265358979f

#define HDR_H   22
#define BAR_Y   246
#define COL_BOX    0xff05090bu   /* interior de la caja 3D */
#define COL_PANELO 0xff0c1218u   /* panel opaco */
#define COL_BORDE  0x40b4b89fu   /* borde fino de panel */
#define COL_SEP    0x14ffffffu   /* separadores y fondo de barra */

/* Caja del modelo (izquierda): el hueco 3D la ocupa entera. */
#define MX 6
#define MY 26
#define MW 238
#define MH 216
#define M3X (MX + 1)
#define M3Y (MY + 1)
#define M3W (MW - 2)
#define M3H (MH - 2)

/* Ficha (derecha). */
#define RX 250
#define RY 26
#define RW 224
#define RH 216
#define X0 (RX + 8)
#define X1 (RX + RW - 8)

/* Lista de ataques. */
#define AT_Y    (RY + 144)
#define AT_PASO 10
#define AT_VIS  7

#define STAT_MAX 120   /* escala de las barras (igual que en el resultado) */

static void load_sel(BattleScene *s) {
    const AppContext *app = s->app;
    const Criatura *c = app_criatura(app, s->sel);
    s->mesh_ok = app_montar_animal(0, c->id, &s->mesh, &s->mont);

    /* El animal entero = fusión consigo mismo: mismos ataques que enseñaría. */
    const Criatura *d[WG_NUM_PARTES];
    for (int p = 0; p < WG_NUM_PARTES; p++) d[p] = c;
    memset(&s->sheet, 0, sizeof s->sheet);
    if (fusionar(d, &s->sheet) == 0)
        fusion_aprender(&s->sheet, d, &app->aprendizaje, &app->ataques);
    s->scroll = 0;
}

void battle_scene_init(BattleScene *s, AppContext *app) {
    s->app = app;
    s->sel = 0;
    s->rot = 0.0f;
    s->t = 0.0f;
    load_sel(s);
}

SceneId battle_scene_update(BattleScene *s, const WgInput *in, float dt) {
    int n = s->app->bestiario.count;

    if (in->pressed & PSP_CTRL_CIRCLE)
        return SCENE_TITLE;
    int old = s->sel;
    if (in->pressed & PSP_CTRL_LEFT)  { s->sel = (s->sel + n - 1) % n; load_sel(s); }
    if (in->pressed & PSP_CTRL_RIGHT) { s->sel = (s->sel + 1) % n;     load_sel(s); }
    if (s->sel != old) wg_sfx_play(WG_SFX_CURSOR);

    int max_scroll = s->sheet.num_ataques - AT_VIS;
    if (max_scroll < 0) max_scroll = 0;
    if ((in->pressed & PSP_CTRL_UP)   && s->scroll > 0)          s->scroll--;
    if ((in->pressed & PSP_CTRL_DOWN) && s->scroll < max_scroll) s->scroll++;

    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

/* Flechas ◀ ▶ a media altura del hueco 3D: ←→ cambia de animal. */
static void flechas_caja(void) {
    const int cy = M3Y + M3H / 2, xl = MX + 6, xr = MX + MW - 6;
    wg_ui_quad(xl, cy, xl + 6, cy - 6, xl + 6, cy + 6, xl + 6, cy + 6, WG_COL_LIMA);
    wg_ui_quad(xr, cy, xr - 6, cy + 6, xr - 6, cy - 6, xr - 6, cy - 6, WG_COL_LIMA);
}

/* Ficha derecha: nombre, tipos, habilidad, estadísticas y ataques. */
static void panel_ficha(const BattleScene *s, const Criatura *c) {
    const AppContext *app = s->app;
    const Fusion *f = &s->sheet;
    char buf[64], nombre[40];

    wg_ui_rect(RX, RY, RW, RH, COL_PANELO);
    wg_ui_border(RX, RY, RW, RH, 1, COL_BORDE);

    /* Nombre: ×2 si cabe (mayúsculas en RY+10..RY+27); si no, ×1 o pequeña. */
    wg_ascii_fold(c->nombre, nombre, sizeof nombre);
    float sn = wg_text_fit(nombre, X1 - X0, 2.0f);
    int yn = sn > 1.5f ? RY + 4 : (sn > 0.95f ? RY + 12 : RY + 14);
    wg_text_draw_scaled(X0, yn, 0xffffffffu, nombre, sn);

    if (c->tipo2 != TIPO_NINGUNO)
        snprintf(buf, sizeof buf, "%s / %s", wg_tipo_nombre(c->tipo1), wg_tipo_nombre(c->tipo2));
    else
        snprintf(buf, sizeof buf, "%s", wg_tipo_nombre(c->tipo1));
    const int yt = RY + 32;
    float st = wg_text_fit(buf, X1 - X0, 1.0f);
    wg_text_draw_scaled(X0, st < 0.95f ? yt + 3 : yt, WG_COL_LIMA, buf, st);

    /* --- Habilidad --- */
    wg_ui_rect(X0, RY + 49, X1 - X0, 1, COL_SEP);
    wg_text_draw_scaled(X0, RY + 52, WG_COL_TEAL, "HABILIDAD", 0.7f);
    wg_ascii_fold(c->habilidad, nombre, sizeof nombre);
    wg_text_draw_scaled(X1 - wg_text_width(nombre, 0.7f), RY + 52, WG_COL_CALIDO, nombre, 0.7f);

    /* --- Estadísticas --- */
    wg_ui_rect(X0, RY + 63, X1 - X0, 1, COL_SEP);
    const int vida = c->vida, atq = c->atq, def = c->def, vel = c->vel, esp = c->esp;
    snprintf(buf, sizeof buf, "TOTAL %d", vida + atq + def + vel + esp);
    wg_text_draw_scaled(X0, RY + 66, WG_COL_TEAL, "ESTADISTICAS", 0.7f);
    wg_text_draw_scaled(X1 - wg_text_width(buf, 0.7f), RY + 66, WG_COL_TENUE, buf, 0.7f);
    static const char *const ETQ[5] = { "VIDA", "ATQ", "DEF", "VEL", "ESP" };
    const int val[5] = { vida, atq, def, vel, esp };
    const int bx = X0 + 30, bw = (X1 - 28) - bx;
    for (int i = 0; i < 5; i++) {
        int y = RY + 78 + i * 10;                 /* pequeña: mayúsculas y+2..y+8 */
        wg_text_draw_scaled(X0, y, WG_COL_APAGADO, ETQ[i], 0.7f);
        wg_ui_rect(bx, y + 3, bw, 4, COL_SEP);
        int fw = val[i] * bw / STAT_MAX;
        if (fw > bw) fw = bw;
        wg_ui_rect(bx, y + 3, fw, 4, WG_COL_LIMA);
        snprintf(buf, sizeof buf, "%d", val[i]);
        /* ×1 con la misma línea base que la etiqueta pequeña (y+8 -> y-3+11). */
        wg_text_draw(X1 - wg_text_width(buf, 1.0f), y - 3, 0xffffffffu, buf);
    }

    /* --- Ataques --- */
    wg_ui_rect(X0, RY + 129, X1 - X0, 1, COL_SEP);
    const int yh = RY + 132;
    wg_text_draw_scaled(X0, yh, WG_COL_TEAL, "NV", 0.7f);
    wg_text_draw_scaled(X0 + 27, yh, WG_COL_TEAL, "ATAQUES", 0.7f);
    wg_text_draw_scaled(X1 - wg_text_width("POT", 0.7f), yh, WG_COL_TEAL, "POT", 0.7f);
    int n = f->num_ataques;
    if (n > AT_VIS) {                              /* indicadores de desplazamiento */
        int ax = X0 + 27 + wg_text_width("ATAQUES", 0.7f) + 8;
        unsigned int cu = s->scroll > 0 ? WG_COL_LIMA : WG_COL_DESACTIVADO;
        unsigned int cd = s->scroll + AT_VIS < n ? WG_COL_LIMA : WG_COL_DESACTIVADO;
        wg_ui_quad(ax + 3, yh + 2, ax + 6, yh + 7, ax, yh + 7, ax, yh + 7, cu);           /* ▲ */
        wg_ui_quad(ax + 10, yh + 3, ax + 16, yh + 3, ax + 13, yh + 8, ax + 13, yh + 8, cd); /* ▼ */
    }
    if (n == 0)
        wg_text_draw_scaled(X0, AT_Y, WG_COL_TENUE, "(sin datos de ataques)", 0.7f);
    for (int r = 0; r < AT_VIS && s->scroll + r < n; r++) {
        int i = s->scroll + r;
        const Ataque *a = ataque_por_id(&app->ataques, f->ataque_id[i]);
        if (!a) continue;
        int y = AT_Y + r * AT_PASO;
        snprintf(buf, sizeof buf, "%d", f->ataque_nivel[i]);
        wg_text_draw_scaled(X0, y, WG_COL_TENUE, buf, 0.7f);
        wg_ui_rombo(X0 + 21, y + 5, 3, WG_COL_TEAL);
        wg_ascii_fold(a->nombre, nombre, sizeof nombre);
        wg_text_draw_scaled(X0 + 27, y, WG_COL_SALMON, nombre, 0.7f);
        if (a->potencia) {
            snprintf(buf, sizeof buf, "%d", a->potencia);
            wg_text_draw_scaled(X1 - wg_text_width(buf, 0.7f), y, 0xffffffffu, buf, 0.7f);
        }
    }
}

void battle_scene_render(BattleScene *s, float fps) {
    (void)fps;
    const AppContext *app = s->app;
    const Criatura *c = app_criatura(app, s->sel);

    wg_gfx_begin();

    /* ===== PASE A (2D): fondo, rejilla e interior de la caja 3D ===== */
    wg_text_begin();
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO2);
    for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
    for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);
    wg_ui_rect(MX + 1, MY + 1, MW - 2, MH - 2, COL_BOX);

    /* ===== PASE B (3D): el animal, confinado al hueco ===== */
    wg_gfx_resume_3d();
    if (s->mesh_ok)
        wg_gfx_draw_montaje_en_caja(&s->mont, M3X, M3Y, M3W, M3H, s->rot, s->t,
                                    WG_DIBUJO_SUELO | WG_DIBUJO_SOMBRA | WG_DIBUJO_CONTORNO);
    wg_gfx_scissor_full();

    /* ===== PASE C (2D): UI opaca encima ===== */
    wg_text_begin();
    wg_ui_border(MX, MY, MW, MH, 1, 0x403cf0c8);
    flechas_caja();

    /* Cabecera con la posición en el bestiario. */
    char aux[24];
    wg_ui_rect(0, 0, 480, HDR_H, 0xf0060b0f);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8);
    wg_ui_rombo(10, HDR_H / 2, 5, WG_COL_LIMA);
    wg_text_draw_scaled(22, 3, WG_COL_LIMA, "BESTIARIO", 1.0f);
    snprintf(aux, sizeof aux, "%03d / %03d", s->sel + 1, app->bestiario.count);
    wg_text_draw_scaled(474 - wg_text_width(aux, 0.7f), 6, WG_COL_TEAL, aux, 0.7f);

    panel_ficha(s, c);

    /* Barra de ayuda: controles reales de battle_scene_update(), a la derecha. */
    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0f);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8);
    const int scrolls = s->sheet.num_ataques > AT_VIS;
    int w = wg_ui_pista_ancho(WG_BOTON_CRUCETA_H, "Animal", 1.0f) + 12
          + wg_ui_pista_ancho(WG_BOTON_CIRCULO, "Volver", 1.0f);
    if (scrolls) w += wg_ui_pista_ancho(WG_BOTON_CRUCETA_V, "Ataques", 1.0f) + 12;
    int hx = 472 - w;
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_H, "Animal", WG_COL_APAGADO, 1.0f);
    if (scrolls)
        wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_V, "Ataques", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CIRCULO, "Volver", WG_COL_TEXTO, 1.0f);

    wg_gfx_finish();
    wg_gfx_present();
}
