/* first_fusion_scene.h — El Telar en Isla Coral: elegir dos de las 5 especies
 * iniciales y repartir sus partes. El Telar libre del menú es lab_scene. */
#ifndef WG_FIRST_FUSION_SCENE_H
#define WG_FIRST_FUSION_SCENE_H

#include "app.h"
#include "name_input.h"

typedef struct {
    AppContext *app;
    int   visit;                 /* AppContext.visit.id para el que vale lo elegido */
    int   donor[2];              /* especie A y B, o -1 */
    int   on_parts;              /* cursor en el reparto (1) o en las cápsulas (0) */
    int   capsule, row;
    uint8_t pref[WG_NUM_PARTES]; /* donante preferido de cada ranura */
    int   part_off;              /* ranura con un solo donante posible, sin usar */
    Mesh  mesh[2];
    int   mesh_ok[2];
    Montaje mont;
    int   mont_ok;
    Fusion preview;
    int   naming;
    NameInput name;
    float rot, t;
} FirstFusionScene;

void    first_fusion_scene_init(FirstFusionScene *s, AppContext *app);
SceneId first_fusion_scene_update(FirstFusionScene *s, const WgInput *in, float dt);
void    first_fusion_scene_render(FirstFusionScene *s, float fps);

#endif /* WG_FIRST_FUSION_SCENE_H */
