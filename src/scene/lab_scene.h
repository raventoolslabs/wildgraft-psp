/* lab_scene.h — Laboratorio de ADN: dos donantes y reparto de partes. */
#ifndef WG_LAB_SCENE_H
#define WG_LAB_SCENE_H

#include "app.h"
#include "../core/mesh.h"
#include "../core/creature.h"
#include "../core/montaje.h"
#include "../psp/input.h"

/* Filas navegables con U/D (en orden de foco del mock): los dos donantes y las
 * 5 partes. FUSIONAR ya no es una fila: se fusiona con START desde cualquiera. */
enum {
    LAB_FILA_DONANTE_A = 0,
    LAB_FILA_DONANTE_B,
    LAB_FILA_PARTE0,                                  /* 5 ranuras, en orden Parte */
    LAB_NUM_FILAS = LAB_FILA_PARTE0 + WG_NUM_PARTES   /* = 7 */
};

/* Modales (overlay sobre el lab). */
enum {
    WG_MODAL_NONE = 0,
    WG_MODAL_NOMBRAR,     /* nombrar la fusión (teclado) antes de guardar */
    WG_MODAL_SOBRESCRIBIR,/* esa fusión ya está guardada: ¿sobrescribirla? */
    WG_MODAL_GUARDADOS    /* lista de creaciones guardadas (cargar/borrar) */
};

typedef struct {
    AppContext *app;
    int   fila;                  /* fila con el cursor (LAB_FILA_*) */
    int   sel[2];                /* índice de registro de criatura por donante */
    int   asign[WG_NUM_PARTES];  /* donante preferido (0 = A, 1 = B) de cada ranura */
    int   part_off[WG_NUM_PARTES]; /* 1 = ranura con un solo donante posible, desmarcada */
    Mesh  mesh[2];
    Montaje mont[2];             /* previews 3D de A y B */
    int   mesh_ok[2];
    Montaje mont_fusion;         /* preview 3D de la fusión con el reparto actual */
    int    mont_fusion_ok;
    float rot;
    float t;          /* tiempo de la animación idle (s) */
    Fusion previa;               /* vista previa (stats, tipos, ataques) */
    int    previa_ok;

    /* Modales. */
    int  modal;                  /* WG_MODAL_* */
    char nombre_buf[WG_GUARDADO_NOMBRE_CAP];  /* nombre en edición (NOMBRAR) */
    int  nombre_len;
    int  picker;                 /* celda del teclado (NOMBRAR) */
    int  guard_sel;              /* fila seleccionada (GUARDADOS) */
    int  sobrescribir;           /* guardado que se reemplazará al guardar; -1 = nuevo */
} LabScene;

void    lab_scene_init(LabScene *s, AppContext *app);
SceneId lab_scene_update(LabScene *s, const WgInput *in, float dt);
void    lab_scene_render(LabScene *s, float fps);

#endif /* WG_LAB_SCENE_H */
