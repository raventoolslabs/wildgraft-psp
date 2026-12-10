/* app.c — Contexto compartido: carga de modelos y utilidades de texto. */
#include "app.h"
#include "../psp/io.h"
#include "../core/gametypes.h"
#include <stdio.h>
#include <string.h>

#define WG_BASE "ms0:/PSP/GAME/wildgraft"
#define MODEL_BUF_SZ 131072  /* el mayor modelo ronda 110 KB (build_model.py lo informa) */

/* Buffers de modelo preasignados, alineados a 16 B (la GPU los lee directo). */
static unsigned char __attribute__((aligned(16))) s_model_buf[WG_MODEL_SLOTS][MODEL_BUF_SZ];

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
