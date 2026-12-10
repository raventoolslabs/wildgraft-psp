/* app.h — Contexto compartido entre escenas y máquina de estados. */
#ifndef WG_APP_H
#define WG_APP_H

#include "../core/dataset.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../core/creature.h"
#include "../core/saves.h"

/* Identificador de escena. SCENE_STAY = permanecer en la actual. */
typedef enum {
    SCENE_STAY = 0,
    SCENE_TITLE,
    SCENE_LAB,
    SCENE_BESTIARIO,
    SCENE_RESULTADO,
    SCENE_BATTLE_SELECT,   /* elegir la creación con la que combatir */
    SCENE_BATTLE,          /* combate de prueba contra una fusión aleatoria */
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

    /* Combate de prueba: fusión del jugador [0] y del rival [1]. */
    Fusion          battle_fusion[2];
    uint32_t        battle_seed;

} AppContext;

/* Ruta del fichero de guardado en la memstick. */
#define WG_SAVES_PATH "ms0:/PSP/GAME/wildgraft/saves.bin"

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

#endif /* WG_APP_H */
