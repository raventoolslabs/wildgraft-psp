/* input.c — Entrada por sceCtrl. */
#include "input.h"
#include <pspctrl.h>

#define STICK_CENTER 128.0f
#define STICK_DEADZONE 0.2f

static unsigned int s_prev_buttons = 0;

void wg_input_init(void) {
    sceCtrlSetSamplingCycle(0);
    sceCtrlSetSamplingMode(PSP_CTRL_MODE_ANALOG); /* habilita lectura del stick */
    s_prev_buttons = 0;
}

static float norm_axis(unsigned char raw) {
    float v = ((float)raw - STICK_CENTER) / STICK_CENTER; /* ~ -1..1 */
    if (v > -STICK_DEADZONE && v < STICK_DEADZONE)
        v = 0.0f;
    return v;
}

void wg_input_poll(WgInput *in) {
    SceCtrlData pad;
    sceCtrlReadBufferPositive(&pad, 1);
    in->stick_x = norm_axis(pad.Lx);
    in->stick_y = norm_axis(pad.Ly);

    /* El stick analógico cuenta como cruceta (con zona muerta): así la navegación
     * funciona con el nub además de con la cruceta, en todas las escenas. */
    unsigned int b = pad.Buttons;
    if (in->stick_x < -0.5f) b |= PSP_CTRL_LEFT;
    if (in->stick_x >  0.5f) b |= PSP_CTRL_RIGHT;
    if (in->stick_y < -0.5f) b |= PSP_CTRL_UP;
    if (in->stick_y >  0.5f) b |= PSP_CTRL_DOWN;

    in->buttons = b;
    in->pressed = b & ~s_prev_buttons; /* flancos de subida (incluye el stick) */
    s_prev_buttons = b;
}
