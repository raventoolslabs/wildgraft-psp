/* lab_scene.c — Laboratorio de ADN (estética del mock): cabecera, dos donantes
 * A/B con preview 3D, columna central con la fusión (preview 3D en vivo + reparto
 * de las 5 partes en botones A/B) y panel derecho de stats/habilidad/ataques.
 * La lógica de fusión vive en core/creature.c; esto es presentación + navegación. */
#include "lab_scene.h"
#include "../psp/gfx.h"
#include "../psp/text.h"
#include "../psp/ui.h"
#include "../psp/ui_palette.h"
#include <pspctrl.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

#define PI 3.14159265358979f

static const unsigned int COL_DON[2] = { WG_COL_CIAN, WG_COL_NARANJA };

/* Teclado del modal NOMBRAR: 37 caracteres + DEL + OK = 39 celdas (3 filas × 13). */
static const char PICKER[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 ";
#define PICKER_N     37
#define PICKER_COLS  13
#define PICKER_DEL   37
#define PICKER_OK    38
#define PICKER_CELLS 39
#define NOMBRE_MAX   12

/* Opacos para TAPAR cualquier desborde de los modelos 3D (la UI se dibuja DESPUÉS
 * del 3D, así no depende de que PPSSPP recorte bien a resolución interna alta). */
#define COL_BOX    0xff05090bu   /* interior de la caja 3D (fondo del modelo) */
#define COL_PANELO 0xff0c1218u   /* panel OPACO que enmascara el desborde del 3D */

/* --- Cajas de pantalla --- */
#define HDR_H  22
#define BAR_Y  246
#define LX     6
#define LW     104
#define AX     LX
#define AY     26
#define AH     104
#define BY     132
#define CX     116
#define CW     206
#define FBOX_Y 26
#define FBOX_H 172            /* caja de fusión grande (el reparto se fue a la dcha) */
#define RX     328
#define RW     146
#define RY     26
#define RH     214

/* Cajas donde va cada preview 3D (se dibujan en el pase 3D). */
#define A3D_X (AX + 4)
#define A3D_Y (AY + 15)
#define A3D_W (LW - 8)
#define A3D_H 52
#define B3D_X (AX + 4)
#define B3D_Y (BY + 15)
#define B3D_W (LW - 8)
#define B3D_H 52
#define F3D_X (CX + 2)
#define F3D_Y (FBOX_Y + 2)
#define F3D_W (CW - 4)
#define F3D_H (FBOX_H - 4)

/* ------------------------------------------------------------------ lógica -- */

static void reload(LabScene *s, int slot) {
    const Criatura *c = app_criatura(s->app, s->sel[slot]);
    s->mesh_ok[slot] = app_montar_animal(slot, c->id, &s->mesh[slot], &s->mont[slot]);
}

static int slot_options(const LabScene *s, int p) {
    return fusion_slot_options(app_criatura(s->app, s->sel[0]), app_criatura(s->app, s->sel[1]), p);
}

/* Donante efectivo de la ranura (0, 1 o WG_PICK_NONE). */
static int slot_pick(const LabScene *s, int p) {
    return fusion_slot_pick(app_criatura(s->app, s->sel[0]), app_criatura(s->app, s->sel[1]),
                            p, s->asign[p], s->part_off[p]);
}

static int fila_activa(const LabScene *s, int fila) {
    return fila < LAB_FILA_PARTE0 || slot_options(s, fila - LAB_FILA_PARTE0) != 0;
}

/* Mueve el cursor en `dir` (+1/-1) saltando las filas que no tiene ningún donante. */
static void mover_fila(LabScene *s, int dir) {
    int f = s->fila;
    do f = (f + LAB_NUM_FILAS + dir) % LAB_NUM_FILAS; while (!fila_activa(s, f));
    s->fila = f;
}

static void donantes_actuales(const LabScene *s, const Criatura *d[WG_NUM_PARTES]) {
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        int k = slot_pick(s, p);
        d[p] = (k == WG_PICK_NONE) ? 0 : app_criatura(s->app, s->sel[k]);
    }
}

static void rebuild_fusion(LabScene *s) {
    const Mesh *fuente[WG_NUM_PARTES];
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        int k = slot_pick(s, p);
        fuente[p] = (k != WG_PICK_NONE && s->mesh_ok[k]) ? &s->mesh[k] : 0;
    }
    s->mont_fusion_ok = (montar(fuente, &s->mont_fusion) == 0);
}

static void recalcular_previa(LabScene *s) {
    const Criatura *d[WG_NUM_PARTES];
    donantes_actuales(s, d);
    s->previa_ok = (fusionar(d, &s->previa) == 0);
    if (s->previa_ok)
        fusion_aprender(&s->previa, d, &s->app->aprendizaje, &s->app->ataques);
    rebuild_fusion(s);
}

void lab_scene_init(LabScene *s, AppContext *app) {
    if (s->app != app) {
        s->app = app;
        s->sel[0] = 0;   /* León */
        s->sel[1] = 1;   /* Águila real */
        s->asign[PARTE_TORSO]  = 0;
        s->asign[PARTE_PATAS]  = 0;
        s->asign[PARTE_COLA]   = 0;
        s->asign[PARTE_CABEZA] = 1;
        s->asign[PARTE_EXTRA]  = 1;
        memset(s->part_off, 0, sizeof(s->part_off));
        s->fila = LAB_FILA_DONANTE_A;
    }
    s->rot = 0.0f;
    s->t = 0.0f;
    s->modal = WG_MODAL_NONE;
    s->sobrescribir = -1;
    reload(s, 0);
    reload(s, 1);
    recalcular_previa(s);
}

static int ejecutar_fusion(LabScene *s) {
    AppContext *app = s->app;
    const Criatura *d[WG_NUM_PARTES];
    donantes_actuales(s, d);
    if (fusionar(d, &app->fusion) != 0) return 0;
    fusion_aprender(&app->fusion, d, &app->aprendizaje, &app->ataques);
    for (int p = 0; p < WG_NUM_PARTES; p++)
        app->fusion_donantes[p] = fusion_parte_disponible(d[p], p) ? d[p] : 0;
    app->fusion_ab[0] = app_criatura(app, s->sel[0]);
    app->fusion_ab[1] = app_criatura(app, s->sel[1]);
    return 1;
}

/* ------------------------------------------------------------------ modales -- */

/* Guardado que describe el estado actual del lab (sin nombre). */
static void clave_actual(const LabScene *s, Guardado *g) {
    memset(g, 0, sizeof *g);
    g->donante_a = (uint16_t)s->sel[0];
    g->donante_b = (uint16_t)s->sel[1];
    for (int p = 0; p < WG_NUM_PARTES; p++) g->pick[p] = (uint8_t)slot_pick(s, p);
}

/* Teclado de nombre. Si se va a sobrescribir un guardado, arranca con SU nombre;
 * si no, con el nombre sugerido por la fusión. */
static void abrir_nombrar(LabScene *s) {
    if (s->sobrescribir >= 0)
        strncpy(s->nombre_buf, s->app->guardados.items[s->sobrescribir].nombre,
                sizeof(s->nombre_buf) - 1);
    else
        wg_ascii_fold(s->previa.nombre, s->nombre_buf, sizeof(s->nombre_buf));
    s->nombre_buf[NOMBRE_MAX] = '\0';          /* recorta al máximo visible */
    s->nombre_len = (int)strlen(s->nombre_buf);
    s->picker = PICKER_OK;                      /* arranca sobre OK: X acepta el sugerido */
    s->modal = WG_MODAL_NOMBRAR;
}

static void nombre_borrar(LabScene *s) {
    if (s->nombre_len > 0) s->nombre_buf[--s->nombre_len] = '\0';
}

/* Ejecuta la fusión, la añade a guardados en ms0: y pasa a SCENE_RESULTADO. */
static SceneId guardar_actual(LabScene *s) {
    ejecutar_fusion(s);
    Guardado g;
    clave_actual(s, &g);
    const char *nm = s->nombre_len ? s->nombre_buf : "Sin nombre";
    strncpy(g.nombre, nm, WG_GUARDADO_NOMBRE_CAP - 1);
    Guardados *G = &s->app->guardados;
    if (s->sobrescribir >= 0 && s->sobrescribir < (int)G->count) {
        G->items[s->sobrescribir] = g;          /* misma fusión: se reemplaza */
        s->app->fusion_guardada = WG_GUARDADA_SOBRESCRITA;
    } else {
        /* Si la lista está llena no se guarda; el resultado lo indica. */
        s->app->fusion_guardada = guardados_add(G, &g) >= 0 ? WG_GUARDADA_NUEVA
                                                            : WG_GUARDADA_NO;
    }
    if (s->app->fusion_guardada != WG_GUARDADA_NO) app_guardados_guardar(s->app);
    s->sobrescribir = -1;
    /* El nombre elegido también en la fusión que verá el resultado. */
    strncpy(s->app->fusion.nombre, g.nombre, WG_FUSION_NOMBRE_CAP - 1);
    s->app->fusion.nombre[WG_FUSION_NOMBRE_CAP - 1] = '\0';
    s->modal = WG_MODAL_NONE;
    return SCENE_RESULTADO;
}

static void cargar_guardado(LabScene *s, int i) {
    const Guardado *g = &s->app->guardados.items[i];
    s->sel[0] = g->donante_a;
    s->sel[1] = g->donante_b;
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        s->asign[p] = (g->pick[p] == 1);
        s->part_off[p] = (g->pick[p] == WG_PICK_NONE);
    }
    reload(s, 0); reload(s, 1);
    if (!fila_activa(s, s->fila)) mover_fila(s, +1);
    recalcular_previa(s);
    s->modal = WG_MODAL_NONE;
}

/* Input mientras hay un modal abierto. Devuelve la escena (guardar -> resultado). */
static SceneId modal_update(LabScene *s, const WgInput *in) {
    unsigned p = in->pressed;
    if (s->modal == WG_MODAL_NOMBRAR) {
        if (p & PSP_CTRL_LEFT)  s->picker = (s->picker + PICKER_CELLS - 1) % PICKER_CELLS;
        if (p & PSP_CTRL_RIGHT) s->picker = (s->picker + 1) % PICKER_CELLS;
        if (p & PSP_CTRL_UP)    s->picker = (s->picker + PICKER_CELLS - PICKER_COLS) % PICKER_CELLS;
        if (p & PSP_CTRL_DOWN)  s->picker = (s->picker + PICKER_COLS) % PICKER_CELLS;
        if (p & PSP_CTRL_CROSS) {
            if (s->picker < PICKER_N) {
                if (s->nombre_len < NOMBRE_MAX) {
                    s->nombre_buf[s->nombre_len++] = PICKER[s->picker];
                    s->nombre_buf[s->nombre_len] = '\0';
                }
            } else if (s->picker == PICKER_DEL) nombre_borrar(s);
            else return guardar_actual(s);      /* OK */
        }
        if (p & PSP_CTRL_SQUARE) nombre_borrar(s);
        if (p & PSP_CTRL_START)  return guardar_actual(s);
        if (p & PSP_CTRL_CIRCLE) s->modal = WG_MODAL_NONE;   /* cancelar */
        return SCENE_STAY;
    }
    if (s->modal == WG_MODAL_SOBRESCRIBIR) {
        if (p & PSP_CTRL_CROSS)  abrir_nombrar(s);                  /* confirmar */
        if (p & PSP_CTRL_CIRCLE) { s->sobrescribir = -1; s->modal = WG_MODAL_NONE; }
        return SCENE_STAY;
    }
    /* GUARDADOS */
    Guardados *G = &s->app->guardados;
    if (G->count > 0) {
        if (p & PSP_CTRL_UP)   s->guard_sel = (s->guard_sel + G->count - 1) % G->count;
        if (p & PSP_CTRL_DOWN) s->guard_sel = (s->guard_sel + 1) % G->count;
        if ((p & PSP_CTRL_CROSS) && s->guard_sel < (int)G->count) cargar_guardado(s, s->guard_sel);
        if ((p & PSP_CTRL_SQUARE) && s->guard_sel < (int)G->count) {
            guardados_remove(G, s->guard_sel);
            app_guardados_guardar(s->app);
            if (s->guard_sel > 0 && s->guard_sel >= (int)G->count) s->guard_sel--;
        }
    }
    if (p & PSP_CTRL_CIRCLE) s->modal = WG_MODAL_NONE;
    return SCENE_STAY;
}

SceneId lab_scene_update(LabScene *s, const WgInput *in, float dt) {
    if (s->modal != WG_MODAL_NONE) {
        s->t += dt;
        s->rot += dt * 0.8f;
        if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
        return modal_update(s, in);
    }
    int n = s->app->bestiario.count;

    if (in->pressed & PSP_CTRL_UP)   mover_fila(s, -1);
    if (in->pressed & PSP_CTRL_DOWN) mover_fila(s, +1);

    int dir = 0;
    if (in->pressed & PSP_CTRL_LEFT)  dir = -1;
    if (in->pressed & PSP_CTRL_RIGHT) dir = +1;

    if (s->fila <= LAB_FILA_DONANTE_B) {
        if (dir) {
            int slot = s->fila - LAB_FILA_DONANTE_A;
            s->sel[slot] = (s->sel[slot] + n + dir) % n;
            memset(s->part_off, 0, sizeof(s->part_off));   /* lo disponible entra por defecto */
            reload(s, slot);
            recalcular_previa(s);
        }
    } else {
        int p = s->fila - LAB_FILA_PARTE0;
        int opts = slot_options(s, p);
        if (dir && opts == 3) {
            s->asign[p] ^= 1;                           /* A <-> B */
            recalcular_previa(s);
        } else if (dir && opts) {
            s->part_off[p] ^= 1;                        /* único donante: con o sin la parte */
            recalcular_previa(s);
        }
    }

    if ((in->pressed & PSP_CTRL_CROSS) && s->previa_ok) {
        /* Fusionar = nombrar + guardar. Si esta misma fusión ya está guardada
         * (p. ej. al volver del resultado o tras cargarla), se pide confirmar
         * y se sobrescribe ese guardado en vez de crear otro. */
        Guardado k;
        clave_actual(s, &k);
        s->sobrescribir = guardados_buscar(&s->app->guardados, &k);
        if (s->sobrescribir >= 0) s->modal = WG_MODAL_SOBRESCRIBIR;
        else                      abrir_nombrar(s);
    }
    if (in->pressed & PSP_CTRL_TRIANGLE) {
        s->guard_sel = 0;
        s->modal = WG_MODAL_GUARDADOS;          /* ver creaciones guardadas */
    }
    if (in->pressed & PSP_CTRL_CIRCLE)
        return SCENE_TITLE;

    s->t += dt;
    s->rot += dt * 0.8f;
    if (s->rot > 2.0f * PI) s->rot -= 2.0f * PI;
    return SCENE_STAY;
}

/* ------------------------------------------------------------------ dibujo -- */

static void panel(int x, int y, int w, int h, int foco) {
    wg_ui_rect(x, y, w, h, COL_PANELO);                  /* opaco: tapa desbordes */
    if (foco) wg_ui_rect(x, y, w, h, 0x1a3cf0c8);        /* tinte lima del foco */
    wg_ui_border(x, y, w, h, foco ? 2 : 1, foco ? WG_COL_LIMA : 0x40b4b89f);
}

static void centrado(int x, int w, int y, unsigned int c, const char *s, float sc) {
    wg_text_draw_scaled(x + (w - wg_text_width(s, sc)) / 2, y, c, s, sc);
}

/* Mayor escala nítida con la que `s` cabe en `w` px con 3 px de margen. */
static float escala_que_cabe(const char *s, int w, float maxsc) {
    return wg_text_fit(s, w - 6, maxsc);
}

/* Centrado que se AUTOENCOGE para caber en el ancho `w` (nombres largos no se
 * salen de su caja). `maxsc` = escala preferida; baja si no cabe. */
static void centrado_fit(int x, int w, int y, unsigned int c, const char *s, float maxsc) {
    float sc = escala_que_cabe(s, w, maxsc);
    wg_text_draw_scaled(x + (w - wg_text_width(s, sc)) / 2, y, c, s, sc);
}

/* Panel de un donante, dibujado DESPUÉS del modelo: marco opaco alrededor del
 * hueco 3D (y+15, A3D_W×A3D_H) + borde + textos. El hueco ya tiene el modelo. */
static void panel_donante(LabScene *s, int slot, int y) {
    const Criatura *c = app_criatura(s->app, s->sel[slot]);
    int foco = (s->fila == LAB_FILA_DONANTE_A + slot);
    char nombre[32], buf[48];

    wg_ui_marco_hueco(AX, y, LW, AH, A3D_X, y + 15, A3D_W, A3D_H, COL_PANELO);
    wg_ui_border(AX, y, LW, AH, foco ? 2 : 1, foco ? WG_COL_LIMA : 0x40b4b89f);

    /* Cabecera (fuente pequeña: mayúsculas en y+5..y+11, sobre el hueco 3D). */
    snprintf(buf, sizeof(buf), "DONANTE %c", 'A' + slot);
    wg_text_draw_scaled(AX + 5, y + 3, COL_DON[slot], buf, 0.7f);
    snprintf(buf, sizeof(buf), "#%03d", c->id);
    wg_text_draw_scaled(AX + LW - 5 - wg_text_width(buf, 0.7f), y + 3, WG_COL_TENUE, buf, 0.7f);

    /* Nombre bajo el hueco (y+15+52): grande si cabe, si no pequeño, centrado
     * en la misma línea; flechas < > a los lados. */
    const int yn = y + 70;                                  /* mayúsculas y+73..y+81 */
    unsigned int fle = foco ? WG_COL_LIMA : WG_COL_DESACTIVADO;
    wg_text_draw(AX + 1, yn, fle, "<");
    wg_text_draw(AX + LW - 11, yn, fle, ">");
    wg_ascii_fold(c->nombre, nombre, sizeof(nombre));
    float sn = escala_que_cabe(nombre, LW - 20, 1.0f);      /* deja sitio a < > */
    wg_text_draw_scaled(AX + 10 + (LW - 20 - wg_text_width(nombre, sn)) / 2,
                        sn < 0.95f ? yn + 2 : yn, WG_COL_TEXTO, nombre, sn);

    /* Tipos (fuente pequeña): en una línea si caben, si no uno por línea. */
    snprintf(buf, sizeof(buf), "%s/%s", wg_tipo_nombre(c->tipo1), wg_tipo_nombre(c->tipo2));
    if (wg_text_width(buf, 0.7f) <= LW - 6) {
        centrado(AX, LW, y + 86, WG_COL_CALIDO, buf, 0.7f);
    } else {
        centrado(AX, LW, y + 83, WG_COL_CALIDO, wg_tipo_nombre(c->tipo1), 0.7f);
        centrado(AX, LW, y + 92, WG_COL_CALIDO, wg_tipo_nombre(c->tipo2), 0.7f);
    }
}

/* Columna DERECHA: reparto de las 5 partes entre A y B (botones por fila). */
static void panel_reparto(LabScene *s) {
    panel(RX, RY, RW, RH, 0);
    wg_text_draw_scaled(RX + 8, RY + 6, WG_COL_TEAL, "REPARTO", 0.7f);
    wg_text_draw_scaled(RX + RW - 8 - wg_text_width("A / B", 0.7f), RY + 6, WG_COL_TENUE, "A / B", 0.7f);

    for (int p = 0; p < WG_NUM_PARTES; p++) {
        int foco = (s->fila == LAB_FILA_PARTE0 + p);
        int opts = slot_options(s, p), pick = slot_pick(s, p);
        int y = RY + 26 + p * 36;
        if (foco) wg_ui_rect(RX + 3, y - 2, RW - 6, 32, 0x2a3cf0c8);
        /* Fuente grande a escala 1: mayúsculas en y+10..y+18, centradas con
         * los botones (y+4..y+24). */
        unsigned int cn = !opts ? WG_COL_DESACTIVADO : foco ? WG_COL_TEXTO : WG_COL_APAGADO;
        wg_text_draw(RX + 6, y + 7, foco ? WG_COL_LIMA : opts ? WG_COL_TENUE : WG_COL_DESACTIVADO, ">");
        wg_text_draw(RX + 18, y + 7, cn, WG_PARTE_NOMBRE[p]);

        /* Relleno = elegido; borde de color = disponible sin elegir; gris = ese
         * donante no tiene la parte. */
        const int bw = 28, bh = 20, by = y + 4, bx[2] = { RX + 78, RX + 110 };
        for (int k = 0; k < 2; k++) {
            int avail = (opts >> k) & 1, on = (pick == k);
            unsigned int col = avail ? COL_DON[k] : WG_COL_DESACTIVADO;
            if (on) wg_ui_rect(bx[k], by, bw, bh, col);
            else    wg_ui_border(bx[k], by, bw, bh, 1, col);
            char L[2] = { (char)('A' + k), 0 };
            centrado(bx[k], bw, by + 3, on ? WG_COL_FONDO : col, L, 1.0f);
        }
    }
}

/* ------------------------------------------------------------------ modales 2D -- */

static void modal_render(LabScene *s) {
    wg_ui_rect(0, 0, 480, 272, WG_COL_OVERLAY);     /* oscurece el lab de fondo */
    char buf[48], nombre[32];

    if (s->modal == WG_MODAL_NOMBRAR) {
        const int pw = 300, ph = 176, px = (480 - pw) / 2, py = (272 - ph) / 2;
        wg_ui_rect(px, py, pw, ph, 0xff0b1a1d);
        wg_ui_border(px, py, pw, ph, 2, WG_COL_LIMA);
        centrado_fit(px, pw, py + 8, WG_COL_TEAL, "NOMBRA TU CREACION", 0.7f);

        snprintf(buf, sizeof buf, "%s_", s->nombre_buf);        /* nombre + caret */
        float sn = escala_que_cabe(buf, pw - 24, 2.0f);
        wg_text_draw_scaled(px + (pw - wg_text_width(buf, sn)) / 2, py + 24, WG_COL_TEXTO, buf, sn);

        const int cw = 20, ch = 20, kw = PICKER_COLS * cw;     /* teclado 3×13 */
        int kx = px + (pw - kw) / 2, ky = py + 56;
        for (int c = 0; c < PICKER_CELLS; c++) {
            int cx = kx + (c % PICKER_COLS) * cw, cy = ky + (c / PICKER_COLS) * ch;
            int on = (c == s->picker);
            if (on) wg_ui_rect(cx, cy, cw - 2, ch - 2, WG_COL_LIMA);
            else    wg_ui_border(cx, cy, cw - 2, ch - 2, 1, 0x40b4b89f);
            char lab[4];
            if (c < PICKER_N)         { lab[0] = (PICKER[c] == ' ') ? '_' : PICKER[c]; lab[1] = 0; }
            else if (c == PICKER_DEL) strcpy(lab, "DEL");
            else                      strcpy(lab, "OK");
            wg_text_draw_scaled(cx + (cw - 2 - wg_text_width(lab, 0.7f)) / 2, cy + 6,
                                on ? WG_COL_FONDO : WG_COL_TEXTO, lab, 0.7f);
        }

        int hx = px + 10, hy = py + ph - 12;
        wg_ui_pista(&hx, hy, WG_BOTON_CRUZ,     "Elegir",   WG_COL_APAGADO, 0.7f);
        wg_ui_pista(&hx, hy, WG_BOTON_CUADRADO, "Borrar",   WG_COL_APAGADO, 0.7f);
        wg_ui_pista(&hx, hy, WG_BOTON_START,    "Guardar",  WG_COL_APAGADO, 0.7f);
        wg_ui_pista(&hx, hy, WG_BOTON_CIRCULO,  "Cancelar", WG_COL_APAGADO, 0.7f);
        return;
    }

    if (s->modal == WG_MODAL_SOBRESCRIBIR) {
        const int pw = 300, ph = 116, px = (480 - pw) / 2, py = (272 - ph) / 2;
        wg_ui_rect(px, py, pw, ph, 0xff0b1a1d);
        wg_ui_border(px, py, pw, ph, 2, WG_COL_NARANJA);
        centrado_fit(px, pw, py + 10, WG_COL_NARANJA, "ESTA FUSION YA ESTA GUARDADA", 0.7f);
        const Guardado *g = &s->app->guardados.items[s->sobrescribir];
        float sn = escala_que_cabe(g->nombre, pw - 24, 2.0f);
        wg_text_draw_scaled(px + (pw - wg_text_width(g->nombre, sn)) / 2, py + 26,
                            WG_COL_TEXTO, g->nombre, sn);
        centrado_fit(px, pw, py + 60, WG_COL_APAGADO, "Si continuas, se sobrescribira", 0.7f);
        centrado_fit(px, pw, py + 71, WG_COL_APAGADO, "en vez de crear otra.", 0.7f);
        int hy = py + ph - 14;
        int hx = px + pw - 10 - wg_ui_pista_ancho(WG_BOTON_CRUZ, "Sobrescribir", 0.7f)
                 - 12 - wg_ui_pista_ancho(WG_BOTON_CIRCULO, "Cancelar", 0.7f);
        wg_ui_pista(&hx, hy, WG_BOTON_CRUZ,    "Sobrescribir", WG_COL_APAGADO, 0.7f);
        wg_ui_pista(&hx, hy, WG_BOTON_CIRCULO, "Cancelar",     WG_COL_APAGADO, 0.7f);
        return;
    }

    /* GUARDADOS */
    Guardados *G = &s->app->guardados;
    const int pw = 340, ph = 200, px = (480 - pw) / 2, py = (272 - ph) / 2;
    wg_ui_rect(px, py, pw, ph, 0xff0b1a1d);
    wg_ui_border(px, py, pw, ph, 2, WG_COL_TEAL);
    wg_text_draw_scaled(px + 10, py + 8, WG_COL_TEAL, "CREACIONES GUARDADAS", 0.7f);
    snprintf(buf, sizeof buf, "%d/%d", G->count, WG_GUARDADOS_MAX);
    wg_text_draw_scaled(px + pw - 10 - wg_text_width(buf, 0.7f), py + 8, WG_COL_TENUE, buf, 0.7f);

    if (G->count == 0) {
        centrado_fit(px, pw, py + ph / 2 - 4, WG_COL_APAGADO, "Aun no has guardado ninguna fusion.", 0.7f);
    } else {
        const int vis = 8;
        int top = s->guard_sel - vis / 2;
        if (top > (int)G->count - vis) top = (int)G->count - vis;
        if (top < 0) top = 0;
        for (int r = 0; r < vis && top + r < (int)G->count; r++) {
            int i = top + r, y = py + 28 + r * 19;
            int on = (i == s->guard_sel);
            if (on) wg_ui_rect(px + 4, y - 2, pw - 8, 18, 0x2a3cf0c8);
            if (on) wg_text_draw(px + 8, y, WG_COL_LIMA, ">");
            const Guardado *g = &G->items[i];
            wg_ascii_fold(g->nombre, nombre, sizeof nombre);
            wg_text_draw_scaled(px + 20, y, WG_COL_TEXTO, nombre, 1.0f);
            const Criatura *cgA = app_criatura(s->app, g->donante_a);
            const Criatura *cgB = app_criatura(s->app, g->donante_b);
            char na[20], nb[20];
            wg_ascii_fold(cgA->nombre, na, sizeof na);
            wg_ascii_fold(cgB->nombre, nb, sizeof nb);
            snprintf(buf, sizeof buf, "%s x %s", na, nb);
            wg_text_draw_scaled(px + pw - 10 - wg_text_width(buf, 0.7f), y + 3, WG_COL_APAGADO, buf, 0.7f);
        }
    }
    int hx = px + 10, hy = py + ph - 12;
    wg_ui_pista(&hx, hy, WG_BOTON_CRUZ,     "Cargar", WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, hy, WG_BOTON_CUADRADO, "Borrar", WG_COL_APAGADO, 0.7f);
    wg_ui_pista(&hx, hy, WG_BOTON_CIRCULO,  "Cerrar", WG_COL_APAGADO, 0.7f);
}

void lab_scene_render(LabScene *s, float fps) {
    (void)fps;
    const Criatura *cA = app_criatura(s->app, s->sel[0]);
    const Criatura *cB = app_criatura(s->app, s->sel[1]);
    char buf[48], nombre[32];

    wg_gfx_begin();

    /* ===== PASE A (2D): fondo + rejilla + huecos oscuros de las 3 cajas 3D ===== */
    wg_text_begin();
    wg_ui_rect(0, 0, 480, 272, WG_COL_FONDO2);
    for (int gx = 0; gx < 480; gx += 16) wg_ui_rect(gx, 0, 1, 272, 0x0dc4d45f);
    for (int gy = 0; gy < 272; gy += 16) wg_ui_rect(0, gy, 480, 1, 0x0dc4d45f);
    wg_ui_rect(A3D_X, A3D_Y, A3D_W, A3D_H, COL_BOX);
    wg_ui_rect(B3D_X, B3D_Y, B3D_W, B3D_H, COL_BOX);
    wg_ui_rect(F3D_X, F3D_Y, F3D_W, F3D_H, COL_BOX);

    /* ===== PASE B (3D): los tres modelos, confinados a su caja ===== */
    wg_gfx_resume_3d();
    if (s->mesh_ok[0])     wg_gfx_draw_montaje_en_caja(&s->mont[0], A3D_X, A3D_Y, A3D_W, A3D_H, s->rot, s->t, WG_DIBUJO_CONTORNO);
    if (s->mesh_ok[1])     wg_gfx_draw_montaje_en_caja(&s->mont[1], B3D_X, B3D_Y, B3D_W, B3D_H, s->rot, s->t + 1.3f, WG_DIBUJO_CONTORNO);
    if (s->mont_fusion_ok) wg_gfx_draw_montaje_en_caja(&s->mont_fusion, F3D_X, F3D_Y, F3D_W, F3D_H, s->rot, s->t, WG_DIBUJO_CONTORNO);
    wg_gfx_scissor_full();

    /* ===== PASE C (2D): UI OPACA encima -> tapa cualquier desborde del 3D ===== */
    wg_text_begin();
    /* Cabecera. */
    wg_ui_rect(0, 0, 480, HDR_H, 0xf0060b0f);
    wg_ui_rect(0, HDR_H, 480, 1, 0x333cf0c8);
    wg_ui_rombo(10, HDR_H / 2, 5, WG_COL_LIMA);
    wg_text_draw_scaled(22, 3, WG_COL_LIMA, "LABORATORIO DE ADN", 1.0f);
    snprintf(buf, sizeof(buf), "SECUENCIA %03dx%03d", cA->id, cB->id);
    /* Fuente pequeña con la misma línea base que el título (y=14). */
    wg_text_draw_scaled(474 - wg_text_width(buf, 0.7f), 6, WG_COL_TEAL, buf, 0.7f);

    panel_donante(s, 0, AY);
    panel_donante(s, 1, BY);

    /* Centro: caja de fusión GRANDE + banda opaca debajo con nombre y tipos. */
    wg_ui_border(CX, FBOX_Y, CW, FBOX_H, 1, 0x40b4b89f);
    /* Banda opaca bajo la caja, ALINEADA con ella (no invade los paneles vecinos). */
    wg_ui_rect(CX, F3D_Y + F3D_H + 1, CW, BAR_Y - (F3D_Y + F3D_H) - 1, COL_PANELO);
    if (s->previa_ok) {
        wg_ascii_fold(s->previa.nombre, nombre, sizeof(nombre));
        /* Nombre a doble tamaño si cabe; mayúsculas centradas en y=211. */
        float sn = escala_que_cabe(nombre, CW, 2.0f);
        int yn = sn > 1.5f ? 196 : (sn > 0.95f ? 204 : 206);
        wg_text_draw_scaled(CX + (CW - wg_text_width(nombre, sn)) / 2, yn, WG_COL_TEXTO, nombre, sn);
        snprintf(buf, sizeof(buf), "%s / %s", wg_tipo_nombre(s->previa.tipo1), wg_tipo_nombre(s->previa.tipo2));
        centrado_fit(CX, CW, 226, WG_COL_LIMA, buf, 1.0f);
    }

    /* Derecha: reparto de las 5 partes (A/B). */
    panel_reparto(s);

    wg_ui_rect(0, BAR_Y, 480, 272 - BAR_Y, 0xf0060b0f);
    wg_ui_rect(0, BAR_Y, 480, 1, 0x333cf0c8);
    /* Controles reales de lab_scene_update(). Fuente grande, mayúsculas en
     * 255..263 (centro de la barra 246..272). */
    int hx = 8;
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_V, "Navegar",  WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUCETA_H, "Cambiar",  WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CRUZ,      "Fusionar", WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_TRIANGULO, "Guardados",WG_COL_APAGADO, 1.0f);
    wg_ui_pista(&hx, BAR_Y + 6, WG_BOTON_CIRCULO,   "Volver",   WG_COL_APAGADO, 1.0f);

    /* Modal encima de todo (si lo hay). */
    if (s->modal != WG_MODAL_NONE)
        modal_render(s);

    wg_gfx_finish();
    wg_gfx_present();
}
