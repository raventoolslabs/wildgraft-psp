/* title_scene.h — Pantalla inicial: logo + menú. */
#ifndef WG_TITLE_SCENE_H
#define WG_TITLE_SCENE_H

#include "app.h"
#include "../core/mesh.h"
#include "../core/montaje.h"
#include "../psp/input.h"

typedef struct {
    AppContext *app;
    int   sel;        /* opción de menú seleccionada */
    int   confirm;    /* preguntando si se sobrescribe la partida */
    float t;          /* tiempo (parpadeo del cursor, etc.) */
} TitleScene;

void    title_scene_init(TitleScene *s, AppContext *app);
SceneId title_scene_update(TitleScene *s, const WgInput *in, float dt);
void    title_scene_render(TitleScene *s, float fps);

#endif /* WG_TITLE_SCENE_H */
