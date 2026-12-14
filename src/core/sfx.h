/* sfx.h — Efectos de sonido: PCM de 16 bits, mono, 44,1 kHz, con cabecera.
 * Formato generado por tools/build_music.py (tools/sound_effects.py). */
#ifndef WG_SFX_H
#define WG_SFX_H

#include <stdint.h>

#define WG_MAGIC_SFX 0x46534757u        /* "WGSF" */
#define WG_SFX_RATE  44100

typedef struct {
    uint32_t magic;
    uint16_t version, channels;
    uint32_t rate;
    uint32_t samples;                   /* tras la cabecera, samples int16 */
    uint32_t reserved[4];
} SfxHeader;

typedef char wg_sfx_header_size[sizeof(SfxHeader) == 32 ? 1 : -1];

/* 0 si la cabecera es válida y cuadra con el tamaño del fichero. */
int sfx_header_check(const SfxHeader *h, long file_size);

#endif /* WG_SFX_H */
