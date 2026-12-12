/* app.h — Contexto compartido entre escenas y máquina de estados. */
#ifndef WG_APP_H
#define WG_APP_H

#include "../core/dataset.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../core/creature.h"
#include "../core/saves.h"
#include "../core/level_map.h"
#include "../core/progress.h"

/* Identificador de escena. SCENE_STAY = permanecer en la actual. */
typedef enum {
    SCENE_STAY = 0,
    SCENE_TITLE,
    SCENE_LAB,
    SCENE_BESTIARIO,
    SCENE_RESULTADO,
    SCENE_HERO_SELECT,     /* partida nueva: elegir protagonista */
    SCENE_BATTLE_SELECT,   /* partida nueva: elegir creación */
    SCENE_LEVEL,           /* explorar la reserva */
    SCENE_BATTLE,          /* combate contra el rival `battle_rival` */
    SCENE_QUIT
} SceneId;

#define WG_MODEL_SLOTS 5   /* buffers de modelo preasignados (una fusión usa hasta 5 donantes) */

/* Resultado de guardar la última fusión (AppContext.fusion_guardada). */
enum { WG_GUARDADA_NO = 0, WG_GUARDADA_NUEVA, WG_GUARDADA_SOBRESCRITA };

/* Recursos globales cargados una vez al arrancar. */
typedef struct {
    Dataset     bestiario;   /* 100 criaturas */
    Dataset     ataques;     /* 120 ataques + comodín (count 0 si no cargó) */
    Dataset     aprendizaje; /* learnset (count 0 si no cargó) */
    Dataset     estados;     /* estados alterados (count 0 si no cargó) */
    TablaTipos  tipos;       /* efectividad; neutra (×1) si no cargó */
    const void *font;        /* assets/font.raw  (256x128 RGBA8888) */
    const void *font_small;  /* assets/font_small.raw (256x128 RGBA8888, 5x7) */
    const void *title_tex;   /* assets/title.raw (256x256 RGBA8888) */
    const void *logo_tex;    /* assets/logo.raw  (512x256 RGBA8888, quimera) */

    /* Última fusión creada en el lab (la muestra SCENE_RESULTADO). */
    Fusion          fusion;
    const Criatura *fusion_donantes[WG_NUM_PARTES];  /* por Parte; NULL = vacía */
    const Criatura *fusion_ab[2];      /* donantes A y B elegidos en el lab */
    int             fusion_guardada;   /* WG_GUARDADA_*: cómo acabó el guardado */

    /* Creaciones guardadas (persisten en ms0:). */
    Guardados       guardados;

    /* Nivel: datos y texturas (tools/build_level.py). */
    LevelMap        level;
    int             level_ok;
    const void     *level_tex;         /* para wg_sprite_map */
    const void     *sprites;           /* CLUT + CLUT apagada + atlas 256x256 */
    const void     *portraits;         /* lo mismo, una vez por protagonista */

    /* Partida en curso (o la guardada, si `progress_ok`). */
    Progress        progress;
    int             progress_ok;
    int             hero;              /* elegido para la partida nueva */

    /* Combate: fusión del jugador [0] y del rival [1]. */
    Fusion          battle_fusion[2];
    uint32_t        battle_seed;
    int             battle_rival;
    int             battle_won;        /* el nivel muestra el diálogo de victoria */

} AppContext;

/* Ruta del fichero de guardado en la memstick. */
#define WG_SAVES_PATH WG_BASE "/saves.bin"

#define WG_PROGRESS_PATH WG_BASE "/progress.bin"

/* Nombre de cada protagonista, por HERO_*. */
extern const char *const WG_HERO_NAME[WG_NUM_HEROES];

/* Criatura por índice de registro (0..count-1), con clamp. */
const Criatura *app_criatura(const AppContext *app, int i);

/* Carga el modelo de `creature_id` en el slot (0..WG_MODEL_SLOTS-1) sin malloc.
 * Rellena `out`. Devuelve 1 en éxito, 0 si falla. */
int app_load_model(int slot, int creature_id, Mesh *out);

/* Carga el modelo de `creature_id` en el slot y lo monta como animal completo.
 * Devuelve 1 en éxito, 0 si falla. */
int app_montar_animal(int slot, int creature_id, Mesh *mesh, Montaje *out);

/* Carga los modelos de los donantes de `f` (uno por donante distinto, desde el
 * slot `first_slot`, en `meshes[slot]`) y monta la fusión. `*slots_used` = nº
 * de slots ocupados. Devuelve 1 si el montaje salió bien. */
int app_montar_fusion(int first_slot, const Fusion *f, Mesh meshes[WG_MODEL_SLOTS],
                      Montaje *out, int *slots_used);

/* Reconstruye la fusión de un guardado (tipos, stats y ataques). Si el
 * guardado tiene nombre, la fusión lo toma. Devuelve 1 si salió bien. */
int app_fusion_from_save(const AppContext *app, const Guardado *g, Fusion *out);

/* --- Utilidades de texto compartidas --- */

/* Pliega acentos del español a ASCII (la fuente del overlay es ASCII). */
void wg_ascii_fold(const char *src, char *dst, int cap);

/* Nombre ASCII de un tipo (o "-" si TIPO_NINGUNO). */
const char *wg_tipo_nombre(unsigned char t);

/* --- Guardado de creaciones (ms0:) --- */

/* Carga `app->guardados` desde WG_SAVES_PATH; si no existe o es inválido, lo
 * deja vacío. Llamar una vez al arrancar. */
void app_guardados_cargar(AppContext *app);

/* Escribe `app->guardados` en WG_SAVES_PATH. Devuelve 0 en éxito. */
int  app_guardados_guardar(const AppContext *app);

/* --- Partida --- */

/* Carga los datos y texturas del nivel (una vez, al arrancar) y la partida. */
void app_level_load(AppContext *app);

/* Empieza una partida con `creation` y el protagonista `app->hero`, y la guarda
 * sobre la anterior. Devuelve 1 si la creación es utilizable. */
int  app_progress_new(AppContext *app, const Guardado *creation);
int  app_progress_save(AppContext *app);

/* Prepara el combate contra `rival` con una fusión al azar, distinta en cada
 * llamada. Devuelve 1 si salió bien. */
int  app_prepare_battle(AppContext *app, int rival);

/* Dibuja un personaje (frame 0 = quieto, 1-2 = andando) en una celda de
 * 40x52 px ampliada `k` veces; `faded` = colores apagados. */
#define WG_SPR_W 40
#define WG_SPR_H 52
void app_draw_hero(const AppContext *app, int hero, int dir, int frame,
                   int x, int y, int k, int faded);

/* Dibuja el retrato del protagonista a tamaño nativo. */
#define WG_PORTRAIT_W 168
#define WG_PORTRAIT_H 204
void app_draw_portrait(const AppContext *app, int hero, int x, int y, int faded);

#endif /* WG_APP_H */
