/* input.h — Entrada por sceCtrl (cruceta, botones, stick analógico). */
#ifndef WG_INPUT_H
#define WG_INPUT_H

typedef struct {
    unsigned int buttons;  /* máscara PSP_CTRL_* del frame actual */
    unsigned int pressed;  /* botones que pasaron a pulsado este frame */
    float stick_x;         /* -1.0 (izq) .. +1.0 (der) */
    float stick_y;         /* -1.0 (arriba) .. +1.0 (abajo) */
} WgInput;

void wg_input_init(void);
void wg_input_poll(WgInput *in);

#endif /* WG_INPUT_H */
