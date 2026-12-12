/* hero_select_scene.h — Partida nueva: elegir protagonista. */
#ifndef WG_HERO_SELECT_SCENE_H
#define WG_HERO_SELECT_SCENE_H

#include "app.h"
#include "../psp/input.h"

typedef struct {
    AppContext *app;
    float t;
} HeroSelectScene;

void    hero_select_scene_init(HeroSelectScene *s, AppContext *app);
SceneId hero_select_scene_update(HeroSelectScene *s, const WgInput *in, float dt);
void    hero_select_scene_render(HeroSelectScene *s, float fps);

#endif /* WG_HERO_SELECT_SCENE_H */
