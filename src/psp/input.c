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
    in->buttons = pad.Buttons;
    in->pressed = pad.Buttons & ~s_prev_buttons; /* flancos de subida */
    s_prev_buttons = pad.Buttons;
    in->stick_x = norm_axis(pad.Lx);
    in->stick_y = norm_axis(pad.Ly);
}
