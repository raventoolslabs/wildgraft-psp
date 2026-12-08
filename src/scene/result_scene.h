/* result_scene.h — Muestra la criatura resultante de la última fusión. */
#ifndef WG_RESULT_SCENE_H
#define WG_RESULT_SCENE_H

#include "app.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../psp/input.h"

typedef struct {
    AppContext *app;
    Mesh    mesh[WG_MODEL_SLOTS];  /* un modelo por donante distinto */
    Montaje mont;                  /* la criatura fusionada, pieza a pieza */
    int     mont_ok;
    float rot;
    float t;          /* tiempo de la animación idle (s) */
} ResultScene;

void    result_scene_init(ResultScene *s, AppContext *app);
SceneId result_scene_update(ResultScene *s, const WgInput *in, float dt);
void    result_scene_render(ResultScene *s, float fps);

#endif /* WG_RESULT_SCENE_H */
