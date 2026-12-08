/* lab_scene.h — Laboratorio de ADN: dos donantes y reparto de partes. */
#ifndef WG_LAB_SCENE_H
#define WG_LAB_SCENE_H

#include "app.h"
#include "../core/mesh.h"
#include "../core/creature.h"
#include "../core/montaje.h"
#include "../psp/input.h"

/* Filas navegables con U/D (en orden de pantalla). */
enum {
    LAB_FILA_DONANTE_A = 0,
    LAB_FILA_DONANTE_B,
    LAB_FILA_PARTE0,                                  /* 5 ranuras, en orden Parte */
    LAB_FILA_FUSIONAR = LAB_FILA_PARTE0 + WG_NUM_PARTES,
    LAB_NUM_FILAS
};

typedef struct {
    AppContext *app;
    int   fila;                  /* fila con el cursor (LAB_FILA_*) */
    int   sel[2];                /* índice de registro de criatura por donante */
    int   asign[WG_NUM_PARTES];  /* donante (0 = A, 1 = B) de cada ranura */
    Mesh  mesh[2];
    Montaje mont[2];
    int   mesh_ok[2];
    float rot;
    float t;          /* tiempo de la animación idle (s) */
    Fusion previa;               /* vista previa de la fusión con el reparto actual */
    int    previa_ok;
} LabScene;

void    lab_scene_init(LabScene *s, AppContext *app);
SceneId lab_scene_update(LabScene *s, const WgInput *in, float dt);
void    lab_scene_render(LabScene *s, float fps);

#endif /* WG_LAB_SCENE_H */
