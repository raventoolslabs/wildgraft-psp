/* app.h — Contexto compartido entre escenas y máquina de estados. */
#ifndef WG_APP_H
#define WG_APP_H

#include "../core/dataset.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../core/creature.h"

/* Identificador de escena. SCENE_STAY = permanecer en la actual. */
typedef enum {
    SCENE_STAY = 0,
    SCENE_TITLE,
    SCENE_LAB,
    SCENE_BESTIARIO,
    SCENE_RESULTADO,
    SCENE_QUIT
} SceneId;

#define WG_MODEL_SLOTS 5   /* buffers de modelo preasignados (una fusión usa hasta 5 donantes) */

/* Recursos globales cargados una vez al arrancar. */
typedef struct {
    Dataset     bestiario;   /* 100 criaturas */
    Dataset     ataques;     /* 120 ataques + comodín (count 0 si no cargó) */
    Dataset     aprendizaje; /* learnset (count 0 si no cargó) */
    const void *font;        /* assets/font.raw  (256x128 RGBA8888) */
    const void *title_tex;   /* assets/title.raw (256x256 RGBA8888) */

    /* Última fusión creada en el lab (la muestra SCENE_RESULTADO). */
    Fusion          fusion;
    const Criatura *fusion_donantes[WG_NUM_PARTES];  /* por Parte; NULL = vacía */
} AppContext;

/* Criatura por índice de registro (0..count-1), con clamp. */
const Criatura *app_criatura(const AppContext *app, int i);

/* Carga el modelo de `creature_id` en el slot (0..WG_MODEL_SLOTS-1) sin malloc.
 * Rellena `out`. Devuelve 1 en éxito, 0 si falla. */
int app_load_model(int slot, int creature_id, Mesh *out);

/* Carga el modelo de `creature_id` en el slot y lo monta como animal completo.
 * Devuelve 1 en éxito, 0 si falla. */
int app_montar_animal(int slot, int creature_id, Mesh *mesh, Montaje *out);

/* --- Utilidades de texto compartidas --- */

/* Pliega acentos del español a ASCII (la fuente del overlay es ASCII). */
void wg_ascii_fold(const char *src, char *dst, int cap);

/* Nombre ASCII de un tipo (o "-" si TIPO_NINGUNO). */
const char *wg_tipo_nombre(unsigned char t);

#endif /* WG_APP_H */
