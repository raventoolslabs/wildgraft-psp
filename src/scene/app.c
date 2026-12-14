/* app.c — Contexto compartido: carga de modelos y utilidades de texto. */
#include "app.h"
#include "../psp/audio.h"
#include "../psp/gfx.h"
#include "../psp/io.h"
#include "../psp/sprite.h"
#include "../core/gametypes.h"
#include <psprtc.h>
#include <stdio.h>
#include <string.h>

#define MODEL_BUF_SZ 131072  /* el mayor modelo ronda 110 KB (build_model.py lo informa) */

/* Buffers de modelo preasignados, alineados a 16 B (la GPU los lee directo). */
static unsigned char __attribute__((aligned(64))) s_model_buf[WG_MODEL_SLOTS][MODEL_BUF_SZ];

#define SCENERY_BYTES (2 * WG_CLUT_BYTES + WG_SCENERY_W * WG_SCENERY_H + WG_FRONT_W * WG_FRONT_H)
static unsigned char __attribute__((aligned(64))) s_scenery_buf[SCENERY_BYTES];

/* Por SCENERY_*: nombre del fichero en assets/scenery/. */
static const char *const SCENERY_FILE[WG_NUM_SCENERIES] = {
    "bosque", "sabana", "costa", "cumbres", "cueva", "glaciar", "desierto", "pantano"
};

const Criatura *app_criatura(const AppContext *app, int i) {
    int n = app->bestiario.count;
    if (n <= 0) return 0;
    if (i < 0) i = 0;
    if (i >= n) i = n - 1;
    return (const Criatura *)dataset_record(&app->bestiario, (uint16_t)i);
}

int app_load_model(int slot, int creature_id, Mesh *out) {
    if (slot < 0 || slot >= WG_MODEL_SLOTS) return 0;
    char path[128];
    snprintf(path, sizeof(path), WG_BASE "/assets/models/%d.bin", creature_id);
    size_t sz = 0;
    if (wg_io_load_into(path, s_model_buf[slot], MODEL_BUF_SZ, &sz) != 0)
        return 0;
    return mesh_open(out, s_model_buf[slot], (uint32_t)sz) == 0;
}

int app_montar_animal(int slot, int creature_id, Mesh *mesh, Montaje *out) {
    if (!app_load_model(slot, creature_id, mesh)) return 0;
    return montar_animal(mesh, out) == 0;
}

int app_montar_fusion(int first_slot, const Fusion *f, Mesh meshes[WG_MODEL_SLOTS],
                      Montaje *out, int *slots_used) {
    int ids[WG_MODEL_SLOTS], ok[WG_MODEL_SLOTS], n = 0;
    const Mesh *src[WG_NUM_PARTES];
    for (int p = 0; p < WG_NUM_PARTES; p++) {
        src[p] = 0;
        int id = f->donante_id[p];
        if (!id) continue;                       /* ranura vacía */
        int k = 0;
        while (k < n && ids[k] != id) k++;
        if (k == n) {
            if (first_slot + n >= WG_MODEL_SLOTS) continue;
            ids[n] = id;
            ok[n] = app_load_model(first_slot + n, id, &meshes[first_slot + n]);
            n++;
        }
        if (ok[k]) src[p] = &meshes[first_slot + k];
    }
    if (slots_used) *slots_used = n;
    return montar(src, out) == 0;
}

int app_fusion_from_save(const AppContext *app, const Guardado *g, Fusion *out) {
    const Criatura *d[WG_NUM_PARTES];
    if (save_donors(g, &app->bestiario, d) != 0 || fusionar(d, out) != 0) return 0;
    fusion_aprender(out, d, &app->aprendizaje, &app->ataques);
    if (g->nombre[0]) {
        strncpy(out->nombre, g->nombre, WG_FUSION_NOMBRE_CAP - 1);
        out->nombre[WG_FUSION_NOMBRE_CAP - 1] = '\0';
    }
    return 1;
}

/* Deja `g` como la fusión que muestra el resultado. */
static int show_fusion(AppContext *app, const Guardado *g) {
    const Criatura *d[WG_NUM_PARTES];
    if (!app_fusion_from_save(app, g, &app->fusion)) return 0;
    save_donors(g, &app->bestiario, d);
    for (int p = 0; p < WG_NUM_PARTES; p++)
        app->fusion_donantes[p] = fusion_parte_disponible(d[p], p) ? d[p] : 0;
    app->fusion_ab[0] = app_criatura(app, g->donante_a);
    app->fusion_ab[1] = app_criatura(app, g->donante_b);
    return 1;
}

int app_store_fusion(AppContext *app, const Guardado *g, int slot) {
    if (!show_fusion(app, g)) return -1;
    Guardados *list = &app->guardados;
    if (slot >= 0 && slot < (int)list->count) {
        list->items[slot] = *g;
        app->fusion_guardada = WG_GUARDADA_SOBRESCRITA;
    } else {
        slot = guardados_add(list, g);           /* llena: el resultado lo indica */
        app->fusion_guardada = slot >= 0 ? WG_GUARDADA_NUEVA : WG_GUARDADA_NO;
    }
    if (slot >= 0) app_guardados_guardar(app);
    return slot;
}

void wg_ascii_fold(const char *src, char *dst, int cap) {
    int j = 0;
    for (int i = 0; src && src[i] && j < cap - 1; ) {
        unsigned char c = (unsigned char)src[i];
        if (c < 0x80) { dst[j++] = src[i++]; continue; }
        unsigned char d = (unsigned char)src[i + 1];
        char r = '?';
        if (c == 0xC3) {
            switch (d) {
                case 0xA1: r = 'a'; break; case 0x81: r = 'A'; break; /* á Á */
                case 0xA9: r = 'e'; break; case 0x89: r = 'E'; break; /* é É */
                case 0xAD: r = 'i'; break; case 0x8D: r = 'I'; break; /* í Í */
                case 0xB3: r = 'o'; break; case 0x93: r = 'O'; break; /* ó Ó */
                case 0xBA: r = 'u'; break; case 0x9A: r = 'U'; break; /* ú Ú */
                case 0xB1: r = 'n'; break;            /* ñ */
                case 0x91: r = 'N'; break;            /* Ñ */
                case 0xBC: r = 'u'; break;            /* ü */
            }
            dst[j++] = r; i += 2;
        } else if (c == 0xC2 && (d == 0xA1 || d == 0xBF)) {
            i += 2;                               /* ¡ ¿: no están en la fuente */
        } else {
            dst[j++] = '?'; i += 1;
        }
    }
    dst[j] = '\0';
}

const char *wg_tipo_nombre(unsigned char t) {
    if (t == TIPO_NINGUNO || t >= WG_NUM_TIPOS) return "-";
    return WG_TIPO_NOMBRE[t];
}

/* --- Guardado de creaciones --- */

void app_guardados_cargar(AppContext *app) {
    size_t sz = 0;
    if (wg_io_load_into(WG_SAVES_PATH, &app->guardados, sizeof(Guardados), &sz) != 0 ||
        guardados_validar(&app->guardados, sz) != 0) {
        guardados_init(&app->guardados);   /* no existe o inválido: empezar vacío */
    }
}

int app_guardados_guardar(const AppContext *app) {
    return wg_io_save(WG_SAVES_PATH, &app->guardados, sizeof(Guardados));
}

/* --- Partida --- */

const char *const WG_HERO_NAME[WG_NUM_HEROES] = { "Gina", "Brian" };

static void town_load(AppContext *app) {
    static const char *const MAP_FILE[TOWN_NUM_MAPS] = { "isla_coral", "telar_coral", "taquilla_norte", "entrada_norte" };
    char path[128];
    size_t sz = 0;
    void *buf = wg_io_load(WG_BASE "/assets/data/town.bin", &sz);
    app->town_ok = buf && town_open(&app->town, buf, sz) == 0;
    for (int i = 0; i < TOWN_NUM_MAPS; i++) {
        snprintf(path, sizeof path, WG_BASE "/assets/data/%s.bin", MAP_FILE[i]);
        buf = wg_io_load(path, &sz);
        if (!buf || level_open(&app->town.maps[i], buf, sz) != 0) app->town_ok = 0;
        snprintf(path, sizeof path, WG_BASE "/assets/levels/%s.raw", MAP_FILE[i]);
        app->town_tex[i] = wg_io_load(path, NULL);
    }
    app->npcs = wg_io_load(WG_BASE "/assets/npcs.raw", NULL);
    app->doctors = wg_io_load(WG_BASE "/assets/doctors.raw", NULL);
    app->starters = wg_io_load(WG_BASE "/assets/starters.raw", NULL);
}

void app_level_load(AppContext *app) {
    town_load(app);
    size_t sz = 0;
    void *buf = wg_io_load(WG_BASE "/assets/data/reserva_norte.bin", &sz);
    app->level_ok = buf && level_open(&app->level, buf, sz) == 0;
    app->level_tex = wg_io_load(WG_BASE "/assets/levels/reserva_norte.raw", NULL);
    app->sprites = wg_io_load(WG_BASE "/assets/sprites.raw", NULL);
    app->portraits = wg_io_load(WG_BASE "/assets/portraits.raw", NULL);
    app->progress_ok = app->level_ok && app->town_ok &&
        wg_io_load_into(WG_PROGRESS_PATH, &app->progress, sizeof(Progress), &sz) == 0 &&
        progress_validate(&app->progress, sz, &app->bestiario, &app->ataques,
                          &app->town, &app->level) == 0;
}

int app_progress_save(AppContext *app) {
    return wg_io_save(WG_PROGRESS_PATH, &app->progress, sizeof(Progress));
}

/* Casilla junto a `symbol` en la zona `zone`. */
static Place place_beside(const AppContext *app, int zone, char symbol) {
    const LevelMap *m = zone == ZONE_RESERVE ? &app->level : &app->town.maps[zone];
    int x = m->info->start_x, y = m->info->start_y, dir = m->info->start_dir;
    level_beside(m, symbol, &x, &y, &dir);
    return (Place){ (uint8_t)zone, (uint8_t)x, (uint8_t)y, (uint8_t)dir };
}

/* Delante del doctor Nakayama, mirándolo. */
static Place place_doctor(const AppContext *app) {
    Place at = { ZONE_LAB, 0, 0, 0 };
    for (int i = 0; i < app->town.num_npcs; i++) {
        const TownNpc *n = &app->town.npcs[i];
        if (n->sprite != NPC_NAKAYAMA) continue;
        int dx, dy;
        level_step(n->dir, &dx, &dy);
        at = (Place){ n->map, (uint8_t)(n->x + dx), (uint8_t)(n->y + dy), (uint8_t)level_opposite(n->dir) };
    }
    return at;
}

int app_progress_new(AppContext *app, const Guardado *creation) {
    Fusion f;
    if (!app->level_ok || !app_fusion_from_save(app, creation, &f)) return 0;
    u64 tick;
    sceRtcGetCurrentTick(&tick);
    progress_init(&app->progress, app->hero, creation, &f, &app->ataques, place_doctor(app),
                  (uint32_t)(tick ^ (tick >> 32)));
    app->progress_ok = 1;
    app_progress_save(app);
    return 1;
}

Place *app_place(AppContext *app) {
    return app->visit.fused ? &app->progress.at : &app->visit.at;
}

static SceneId zone_scene(int zone) {
    return zone == ZONE_RESERVE ? SCENE_LEVEL : SCENE_TOWN;
}

SceneId app_resume(AppContext *app) {
    app->hero = app->progress.hero;
    app->visit = (TownVisit){ .id = app->visit.id + 1, .met = 1, .fused = 1, .pending_dialog = -1, .saved = -1 };
    return zone_scene(app->progress.at.zone);
}

SceneId app_travel(AppContext *app, char cell) {
    Place *at = app_place(app);
    char arrive;
    int to = zone_link(at->zone, cell, &arrive);
    if (to < 0) return SCENE_STAY;
    if (zone_indoor(at->zone) || zone_indoor(to)) wg_sfx_play(WG_SFX_DOOR);
    *at = place_beside(app, to, arrive);
    if (app->visit.fused) app_progress_save(app);
    return zone_scene(to);
}

void app_heal(AppContext *app) {
    Fusion f;
    if (!app_fusion_from_save(app, &app->progress.creation, &f)) return;
    progress_heal(&app->progress, &f, &app->ataques);
    app_progress_save(app);
}

void app_defeat(AppContext *app) {
    progress_defeat(&app->progress, &app->battle_fusion[WG_SIDE_PLAYER], &app->ataques,
                    place_beside(app, ZONE_LAB, CELL_HEALER));
    app->visit.pending_dialog = TOWN_DLG_WAKE;
    app_progress_save(app);
}

void app_visit_start(AppContext *app) {
    const LevelInfo *island = app->town.maps[ZONE_ISLAND].info;
    app->visit = (TownVisit){ .id = app->visit.id + 1, 
                              .at = { ZONE_ISLAND, island->start_x, island->start_y, island->start_dir },
                              .pending_dialog = TOWN_DLG_ARRIVAL, .saved = -1 };
}

void app_first_fusion_store(AppContext *app, const Guardado *g) {
    TownVisit *v = &app->visit;
    v->creation = *g;
    app->fusion_first = 1;
    int same = guardados_buscar(&app->guardados, g);
    if (same < 0 || same == v->saved) {
        v->saved = app_store_fusion(app, g, v->saved);
        return;
    }
    /* Ya la tenía de otra partida: se respeta la suya y no se duplica. */
    show_fusion(app, g);
    app->fusion_guardada = WG_GUARDADA_REPETIDA;
    if (v->saved >= 0) {
        guardados_remove(&app->guardados, v->saved);
        app_guardados_guardar(app);
        v->saved = -1;
    }
}

void app_first_fusion_confirm(AppContext *app) {
    TownVisit *v = &app->visit;
    if (!app_progress_new(app, &v->creation)) return;
    v->fused = 1;
    v->pending_dialog = TOWN_DLG_FAREWELL;
}

/* Se combate en el escenario de la zona: la reserva o, contra el rival, la taquilla. */
static void load_scenery(AppContext *app, const LevelMap *zone) {
    char path[96];
    size_t sz = 0;
    app->battle_scenery = NULL;
    if (!zone->info) return;
    snprintf(path, sizeof path, WG_BASE "/assets/scenery/%s.raw", SCENERY_FILE[level_scenery(zone)]);
    if (wg_io_load_into(path, s_scenery_buf, sizeof s_scenery_buf, &sz) == 0 && sz == sizeof s_scenery_buf)
        app->battle_scenery = s_scenery_buf;
}

void app_draw_scenery(const AppContext *app) {
    const unsigned char *raw = (const unsigned char *)app->battle_scenery;
    if (!raw) return;
    wg_sprite_t8(raw, raw + WG_CLUT_BYTES, WG_SCENERY_W, WG_SCENERY_H,
                 0, 0, WG_SCR_W, WG_SCENERY_H, 0, 0, 1);
}

void app_draw_scenery_front(const AppContext *app) {
    const unsigned char *raw = (const unsigned char *)app->battle_scenery;
    if (!raw) return;
    raw += WG_CLUT_BYTES + WG_SCENERY_W * WG_SCENERY_H;
    wg_sprite_t8(raw, raw + WG_CLUT_BYTES, WG_FRONT_W, WG_FRONT_H,
                 0, 0, WG_FRONT_W, WG_FRONT_ROWS, WG_FRONT_X, WG_FRONT_Y, 1);
}

int app_prepare_battle(AppContext *app, int foe) {
    Progress *p = &app->progress;
    if (!app_fusion_from_save(app, &p->creation, &app->battle_fusion[WG_SIDE_PLAYER])) return 0;
    Rng r;
    rng_seed(&r, p->seed);
    Guardado g;
    if (foe == WG_FOE_RIVAL) {
        save_counter(&app->battle_fusion[WG_SIDE_PLAYER], WG_RIVAL_LEVEL, &app->bestiario,
                     &app->aprendizaje, &app->ataques, &app->tipos, &g);
        p->rival = RIVAL_MET;
    } else if (progress_draw_foe(p, &app->level.rivals[foe], &r, &app->bestiario,
                                 &app->ataques, &app->tipos, &g) != 0) {
        return 0;
    }
    load_scenery(app, foe == WG_FOE_RIVAL ? &app->town.maps[ZONE_TICKETS] : &app->level);
    app->battle_seed = rng_next(&r);
    p->seed = rng_next(&r);
    app->battle_foe = foe;
    if (!app_fusion_from_save(app, &g, &app->battle_fusion[WG_SIDE_RIVAL])) return 0;
    app_progress_save(app);
    return 1;
}

#define SPR_ATLAS 256

void app_draw_hero(const AppContext *app, int hero, int dir, int frame,
                   int x, int y, int k, int faded) {
    const unsigned char *raw = (const unsigned char *)app->sprites;
    if (!raw) return;
    wg_sprite_t8(raw + (faded ? WG_CLUT_BYTES : 0), raw + 2 * WG_CLUT_BYTES, SPR_ATLAS, SPR_ATLAS,
                 (hero * 3 + frame) * WG_SPR_W, dir * WG_SPR_H, WG_SPR_W, WG_SPR_H, x, y, k);
}

void app_draw_npc(const AppContext *app, int sprite, int dir, int x, int y) {
    const unsigned char *raw = (const unsigned char *)app->npcs;
    if (!raw) return;
    wg_sprite_t8(raw, raw + WG_CLUT_BYTES, SPR_ATLAS, SPR_ATLAS,
                 sprite * WG_SPR_W, dir * WG_SPR_H, WG_SPR_W, WG_SPR_H, x, y, 1);
}

void app_draw_doctor(const AppContext *app, int sprite, int dir, int x, int y) {
    const unsigned char *raw = (const unsigned char *)app->doctors;
    if (!raw) return;
    wg_sprite_t8(raw, raw + WG_CLUT_BYTES, 2 * SPR_ATLAS, SPR_ATLAS,
                 sprite * WG_SPR_W, dir * WG_SPR_H, WG_SPR_W, WG_SPR_H, x, y, 1);
}

void app_draw_starter(const AppContext *app, int i, int x, int y) {
    const unsigned char *raw = (const unsigned char *)app->starters;
    if (!raw) return;
    wg_sprite_t8(raw, raw + WG_CLUT_BYTES, 512, 64,
                 i * WG_STARTER_W, 0, WG_STARTER_W, WG_STARTER_H, x, y, 1);
}

void app_draw_portrait(const AppContext *app, int hero, int x, int y, int faded) {
    const unsigned char *raw = (const unsigned char *)app->portraits;
    if (!raw) return;
    raw += hero * (2 * WG_CLUT_BYTES + SPR_ATLAS * SPR_ATLAS);
    wg_sprite_t8(raw + (faded ? WG_CLUT_BYTES : 0), raw + 2 * WG_CLUT_BYTES, SPR_ATLAS, SPR_ATLAS,
                 0, 0, WG_PORTRAIT_W, WG_PORTRAIT_H, x, y, 1);
}
