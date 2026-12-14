/* main.c — Punto de entrada: kernel, recursos y máquina de estados de escenas. */
#include <pspkernel.h>
#include <pspdisplay.h>
#include <pspdebug.h>
#include <pspctrl.h>
#include <psppower.h>
#include <psprtc.h>
#include <stdio.h>

#include "core/dataset.h"
#include "psp/audio.h"
#include "psp/gfx.h"
#include "psp/input.h"
#include "psp/io.h"
#include "psp/log.h"
#include "psp/watchdog.h"
#include "psp/text.h"
#include "scene/app.h"
#include "scene/title_scene.h"
#include "scene/lab_scene.h"
#include "scene/battle_scene.h"
#include "scene/result_scene.h"
#include "scene/combat_scene.h"
#include "scene/first_fusion_scene.h"
#include "scene/hero_select_scene.h"
#include "scene/level_scene.h"
#include "scene/town_scene.h"

PSP_MODULE_INFO("WildGraft", 0, 1, 0);
PSP_MAIN_THREAD_ATTR(THREAD_ATTR_USER | THREAD_ATTR_VFPU);
PSP_HEAP_SIZE_KB(20480);

static volatile int s_done = 0;

static int exit_callback(int a, int b, void *c) { (void)a; (void)b; (void)c; s_done = 1; return 0; }
static int callback_thread(SceSize a, void *p) {
    (void)a; (void)p;
    int cbid = sceKernelCreateCallback("Exit Callback", exit_callback, NULL);
    sceKernelRegisterExitCallback(cbid);
    sceKernelSleepThreadCB();
    return 0;
}
static void setup_callbacks(void) {
    int t = sceKernelCreateThread("update_thread", callback_thread, 0x11, 0xFA0, 0, 0);
    if (t >= 0) sceKernelStartThread(t, 0, 0);
}

/* --- Estado de escenas --- */
static AppContext  app;
static TitleScene  sc_title;
static LabScene    sc_lab;
static BattleScene sc_best;
static ResultScene sc_res;
static TownScene   sc_town;
static FirstFusionScene sc_first;
static CombatScene sc_combat;
static HeroSelectScene sc_hero;
static LevelScene  sc_level;
static SceneId     current;

static void scene_enter(SceneId id) {
    switch (id) {
        case SCENE_TITLE:     title_scene_init(&sc_title, &app); break;
        case SCENE_LAB:       lab_scene_init(&sc_lab, &app);     break;
        case SCENE_BESTIARIO: battle_scene_init(&sc_best, &app); break;
        case SCENE_RESULTADO: result_scene_init(&sc_res, &app);  break;
        case SCENE_TOWN:      town_scene_init(&sc_town, &app);   break;
        case SCENE_FIRST_FUSION: first_fusion_scene_init(&sc_first, &app); break;
        case SCENE_BATTLE:    combat_scene_init(&sc_combat, &app); break;
        case SCENE_HERO_SELECT: hero_select_scene_init(&sc_hero, &app); break;
        case SCENE_LEVEL:     level_scene_init(&sc_level, &app); break;
        default: break;
    }
    current = id;
    wg_log("escena -> %d", (int)id);
    /* Tras el init: lo que cargue la escena no retrasa el arranque de su pista. */
    switch (id) {
        case SCENE_TOWN: case SCENE_FIRST_FUSION: case SCENE_LEVEL: wg_music_play(WG_MUSIC_EXPLORE); break;
        case SCENE_BATTLE: wg_music_play(WG_MUSIC_BATTLE); break;
        case SCENE_RESULTADO: wg_music_play(app.fusion_first ? WG_MUSIC_EXPLORE : WG_MUSIC_TITLE); break;
        default: wg_music_play(WG_MUSIC_TITLE); break;   /* el título y sus menús */
    }
}

static SceneId scene_update(const WgInput *in, float dt) {
    switch (current) {
        case SCENE_TITLE:     return title_scene_update(&sc_title, in, dt);
        case SCENE_LAB:       return lab_scene_update(&sc_lab, in, dt);
        case SCENE_BESTIARIO: return battle_scene_update(&sc_best, in, dt);
        case SCENE_RESULTADO: return result_scene_update(&sc_res, in, dt);
        case SCENE_TOWN:      return town_scene_update(&sc_town, in, dt);
        case SCENE_FIRST_FUSION: return first_fusion_scene_update(&sc_first, in, dt);
        case SCENE_BATTLE:    return combat_scene_update(&sc_combat, in, dt);
        case SCENE_HERO_SELECT: return hero_select_scene_update(&sc_hero, in, dt);
        case SCENE_LEVEL:     return level_scene_update(&sc_level, in, dt);
        default: return SCENE_STAY;
    }
}

static void scene_render(float fps) {
    switch (current) {
        case SCENE_TITLE:     title_scene_render(&sc_title, fps); break;
        case SCENE_LAB:       lab_scene_render(&sc_lab, fps);     break;
        case SCENE_BESTIARIO: battle_scene_render(&sc_best, fps); break;
        case SCENE_RESULTADO: result_scene_render(&sc_res, fps);  break;
        case SCENE_TOWN:      town_scene_render(&sc_town, fps);  break;
        case SCENE_FIRST_FUSION: first_fusion_scene_render(&sc_first, fps); break;
        case SCENE_BATTLE:    combat_scene_render(&sc_combat, fps); break;
        case SCENE_HERO_SELECT: hero_select_scene_render(&sc_hero, fps); break;
        case SCENE_LEVEL:     level_scene_render(&sc_level, fps); break;
        default: break;
    }
}

int main(void) {
    setup_callbacks();
    scePowerSetClockFrequency(333, 333, 166);
    pspDebugScreenInit();
    wg_log_init();

    wg_input_init();
    wg_gfx_init();
    wg_audio_init();

    /* --- Recursos globales (una vez) --- */
    size_t sz = 0;
    void *best_buf = wg_io_load(WG_BASE "/assets/data/bestiario.bin", &sz);
    if (!best_buf ||
        dataset_open(&app.bestiario, best_buf, sz, WG_MAGIC_BESTIARIO, sizeof(Criatura)) != 0) {
        pspDebugScreenSetXY(0, 2);
        pspDebugScreenPrintf("ERROR: no se pudo cargar bestiario.bin");
        wg_log("fatal: bestiario.bin");
        sceKernelSleepThread();
        return 1;
    }
    /* Ataques y learnset: sin ellos la fusión funciona pero sin lista de ataques. */
    void *atq_buf = wg_io_load(WG_BASE "/assets/data/ataques.bin", &sz);
    if (!atq_buf ||
        dataset_open(&app.ataques, atq_buf, sz, WG_MAGIC_ATAQUES, sizeof(Ataque)) != 0) {
        app.ataques.count = 0;
        wg_log("aviso: ataques.bin no cargado");
    }
    void *apr_buf = wg_io_load(WG_BASE "/assets/data/aprendizaje.bin", &sz);
    if (!apr_buf ||
        dataset_open(&app.aprendizaje, apr_buf, sz, WG_MAGIC_APRENDIZAJE, sizeof(Aprendizaje)) != 0) {
        app.aprendizaje.count = 0;
        wg_log("aviso: aprendizaje.bin no cargado");
    }

    /* Estados y tabla de tipos: sin ellos el combate va sin estados y a ×1. */
    void *est_buf = wg_io_load(WG_BASE "/assets/data/estados.bin", &sz);
    if (!est_buf ||
        dataset_open(&app.estados, est_buf, sz, WG_MAGIC_ESTADOS, sizeof(Estado)) != 0) {
        app.estados.count = 0;
        wg_log("aviso: estados.bin no cargado");
    }
    void *tip_buf = wg_io_load(WG_BASE "/assets/data/tipos.bin", &sz);
    if (!tip_buf || tipos_open(&app.tipos, tip_buf, sz) != 0) {
        for (int i = 0; i < WG_NUM_TIPOS; i++)
            for (int j = 0; j < WG_NUM_TIPOS; j++) app.tipos.m[i][j] = 10;
        wg_log("aviso: tipos.bin no cargado");
    }

    app.font = wg_io_load(WG_BASE "/assets/font.raw", NULL);
    wg_text_set_font(app.font);
    app.font_small = wg_io_load(WG_BASE "/assets/font_small.raw", NULL);
    wg_text_set_font_small(app.font_small);
    app.title_tex = wg_io_load(WG_BASE "/assets/title.raw", NULL);
    app.logo_tex  = wg_io_load(WG_BASE "/assets/logo.raw", NULL);
    app_guardados_cargar(&app);   /* creaciones guardadas (ms0:) */
    app_level_load(&app);

    wg_log("recursos ok: %d criaturas", app.bestiario.count);
    scene_enter(SCENE_TITLE);
#ifdef DEBUG
    int list_size;
    const void *list = wg_gfx_list(&list_size);
    wg_watchdog_start((const int *)&current, list, list_size);
#endif

    /* --- Bucle principal --- */
    WgInput in;
    float fps = 0.0f;
    u32 res = sceRtcGetTickResolution();
    u64 last; sceRtcGetCurrentTick(&last);

    while (!s_done) {
        u64 now; sceRtcGetCurrentTick(&now);
        float dt = (float)(now - last) / (float)res;
        last = now;
        if (dt > 0.1f) dt = 0.1f;
        if (dt > 0.0f) fps = fps * 0.9f + (1.0f / dt) * 0.1f;

        wg_watchdog_step(WG_STEP_INPUT);
        wg_input_poll(&in);

        wg_watchdog_step(WG_STEP_UPDATE);

        SceneId next = scene_update(&in, dt);
        if (next == SCENE_QUIT) { s_done = 1; }
        else if (next != SCENE_STAY && next != current) {
            wg_watchdog_step(WG_STEP_ENTER);
            scene_enter(next);
        }

        wg_watchdog_step(WG_STEP_RENDER);
        scene_render(fps);
    }

    wg_audio_term();
    wg_log("saliendo");
    wg_log_close();
    wg_gfx_term();
    sceKernelExitGame();
    return 0;
}
