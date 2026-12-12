/* adpcm.h — Música del juego: IMA ADPCM estéreo por bloques independientes.
 * Formato generado por tools/build_music.py. */
#ifndef WG_ADPCM_H
#define WG_ADPCM_H

#include <stdint.h>

#define WG_MAGIC_MUSIC   0x4D414757u    /* "WGAM" */
#define WG_MUSIC_SAMPLES 1536           /* por bloque y canal; múltiplo de 64 (sceAudio) */

typedef struct {
    uint32_t magic;
    uint16_t version, channels;
    uint16_t block_samples, pad;
    uint32_t rate;
    uint32_t blocks;
    uint32_t loop_start;                /* bloque al que se vuelve tras el último */
    uint32_t reserved[10];
} MusicHeader;

/* Un byte por muestra estéreo: izquierda en los 4 bits bajos. */
typedef struct {
    struct { int16_t predictor; uint8_t index, pad; } ch[2];
    uint8_t data[WG_MUSIC_SAMPLES];
} MusicBlock;

typedef char wg_music_header_size[sizeof(MusicHeader) == 64 ? 1 : -1];
typedef char wg_music_block_size[sizeof(MusicBlock) == 1544 ? 1 : -1];

/* 0 si la cabecera es válida y el bucle cae dentro del fichero. */
int music_header_check(const MusicHeader *h);

/* Decodifica un bloque a L,R intercalados (2 * WG_MUSIC_SAMPLES valores). El volumen
 * va de gain0 a gain1 (0..32768) a lo largo del bloque, para fundir sin escalones. */
void music_decode(const MusicBlock *b, int16_t *out, int gain0, int gain1);

#endif /* WG_ADPCM_H */
