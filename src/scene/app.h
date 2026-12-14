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
#include "../core/town.h"

/* Identificador de escena. SCENE_STAY = permanecer en la actual. */
typedef enum {
    SCENE_STAY = 0,
    SCENE_TITLE,
    SCENE_LAB,
    SCENE_BESTIARIO,
    SCENE_RESULTADO,
    SCENE_HERO_SELECT,     /* partida nueva: elegir protagonista */
    SCENE_TOWN,            /* Isla Coral, el Telar y la taquilla de la reserva */
    SCENE_FIRST_FUSION,    /* partida nueva: tejer la primera creación */
    SCENE_LEVEL,           /* explorar la reserva */
    SCENE_BATTLE,          /* combate contra `battle_foe` */
    SCENE_QUIT
} SceneId;

#define WG_MODEL_SLOTS 5   /* buffers de modelo preasignados (una fusión usa hasta 5 donantes) */

/* Resultado de guardar la última fusión (AppContext.fusion_guardada). */
enum { WG_GUARDADA_NO = 0, WG_GUARDADA_NUEVA, WG_GUARDADA_SOBRESCRITA, WG_GUARDADA_REPETIDA };

/* Paso por Isla Coral de la partida que empieza. No se guarda: la partida se crea
 * al confirmar la primera fusión, y desde entonces la posición es la de Progress. */
typedef struct {
    int      id;                 /* cambia con cada partida nueva */
    Place    at;
    int      met;                /* ya se ha oído la bienvenida */
    int      fused;              /* primera fusión confirmada: hay partida en marcha */
    int      pending_dialog;     /* al entrar en la escena; -1 = ninguno */
    Guardado creation;           /* primera fusión, aún sin confirmar */
    int      saved;              /* su índice en `guardados`, o -1 */
} TownVisit;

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
    int             fusion_first;      /* viene de SCENE_FIRST_FUSION, no del menú */

    /* Creaciones guardadas (persisten en ms0:). */
    Guardados       guardados;

    /* Nivel: datos y texturas (tools/build_level.py). */
    LevelMap        level;
    int             level_ok;
    const void     *level_tex;         /* para wg_sprite_map */
    const void     *sprites;           /* CLUT + CLUT apagada + atlas 256x256 */
    const void     *doctors;           /* CLUT + atlas 512x256 */
    const void     *portraits;         /* lo mismo, una vez por protagonista */

    /* Isla Coral y taquilla: mapas, personajes y diálogos. */
    Town            town;
    int             town_ok;
    const void     *town_tex[TOWN_NUM_MAPS];
    const void     *npcs;              /* CLUT + atlas 256x256 */
    const void     *starters;          /* CLUT + textura 512x64 */
    TownVisit       visit;

    /* Partida en curso (o la guardada, si `progress_ok`). */
    Progress        progress;
    int             progress_ok;
    int             hero;              /* elegido para la partida nueva */

    /* Combate: fusión del jugador [0] y del rival [1]. */
    Fusion          battle_fusion[2];
    uint32_t        battle_seed;
    int             battle_foe;        /* doctor (0..) o WG_FOE_RIVAL */
    const void     *battle_scenery;    /* escenario de la zona (assets/scenery/), o NULL */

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

/* Deja `g` como última fusión (la que muestra el resultado) y la guarda en la
 * lista: sobre el elemento `slot`, o al final si slot < 0. Devuelve su índice, o
 * -1 si la lista está llena. */
int app_store_fusion(AppContext *app, const Guardado *g, int slot);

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

/* Empieza el paso por Isla Coral. */
void app_visit_start(AppContext *app);

/* Guarda la primera fusión; si se rehace, sustituye a la anterior. */
void app_first_fusion_store(AppContext *app, const Guardado *g);

/* La da por buena: crea la partida (sobre la anterior) y vuelve junto al doctor. */
void app_first_fusion_confirm(AppContext *app);

/* Casilla del protagonista: la de la partida o, sin ella, la del paso por la isla. */
Place *app_place(AppContext *app);

/* Retoma la partida guardada. Devuelve la escena de la zona en la que está. */
SceneId app_resume(AppContext *app);

/* Cruza a la zona a la que lleva `cell` (CELL_*) y guarda. Devuelve su escena, o
 * SCENE_STAY si la casilla no lleva a ninguna. */
SceneId app_travel(AppContext *app, char cell);

/* Cura a la criatura en la cápsula, o tras perder la lleva al Telar; y guarda. */
void app_heal(AppContext *app);
void app_defeat(AppContext *app);

/* Prepara el combate contra `foe`: un doctor, con una fusión al azar distinta en
 * cada llamada, o el rival, con la antagónica. Devuelve 1 si salió bien. */
int  app_prepare_battle(AppContext *app, int foe);

/* Escenario del combate (tools/build_level.py): CLUT + fondo T8 de 512x256 y
 * CLUT + capa delantera T8 de 256x64 (índice 0 transparente), de la que se usan
 * 40 filas en (224,96): tapa la base de las patas del rival. */
#define WG_SCENERY_W     512
#define WG_SCENERY_H     256
#define WG_FRONT_W       256
#define WG_FRONT_H       64
#define WG_FRONT_ROWS    40
#define WG_FRONT_X       224
#define WG_FRONT_Y       96
void app_draw_scenery(const AppContext *app);
void app_draw_scenery_front(const AppContext *app);

/* Dibuja un personaje (frame 0 = quieto, 1-2 = andando) en una celda de
 * 40x52 px ampliada `k` veces; `faded` = colores apagados. */
#define WG_SPR_W 40
#define WG_SPR_H 52
void app_draw_hero(const AppContext *app, int hero, int dir, int frame,
                   int x, int y, int k, int faded);

/* Vecino (NPC_*) o doctor quietos, y especie inicial en su cápsula, a tamaño nativo. */
#define WG_STARTER_W 88
#define WG_STARTER_H 52
void app_draw_npc(const AppContext *app, int sprite, int dir, int x, int y);
void app_draw_doctor(const AppContext *app, int sprite, int dir, int x, int y);
void app_draw_starter(const AppContext *app, int i, int x, int y);

/* Dibuja el retrato del protagonista a tamaño nativo. */
#define WG_PORTRAIT_W 168
#define WG_PORTRAIT_H 204
void app_draw_portrait(const AppContext *app, int hero, int x, int y, int faded);

#endif /* WG_APP_H */
