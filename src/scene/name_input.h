/* name_input.h — Modal con teclado en pantalla para nombrar una creación. */
#ifndef WG_NAME_INPUT_H
#define WG_NAME_INPUT_H

#include "app.h"
#include "../psp/input.h"

typedef struct {
    char text[WG_GUARDADO_NOMBRE_CAP];
    int  len;
    int  cell;       /* tecla con el cursor */
} NameInput;

typedef enum { NAME_EDITING = 0, NAME_ACCEPTED, NAME_CANCELLED } NameResult;

/* Empieza con `suggested` (UTF-8, se recorta) y el cursor en OK. */
void       name_input_open(NameInput *n, const char *suggested);
NameResult name_input_update(NameInput *n, const WgInput *in);

/* Nombre elegido, o "Sin nombre" si se dejó vacío. */
const char *name_input_value(const NameInput *n);

/* Oscurece la pantalla y dibuja el modal encima. */
void       name_input_render(const NameInput *n, const char *title);

#endif /* WG_NAME_INPUT_H */
