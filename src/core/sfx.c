/* sfx.c — Comprobación del formato de los efectos de sonido (ver sfx.h). */
#include "sfx.h"

int sfx_header_check(const SfxHeader *h, long file_size) {
    if (h->magic != WG_MAGIC_SFX || h->version != 1 || h->channels != 1 || h->rate != WG_SFX_RATE) return -1;
    if (h->samples == 0 || file_size != (long)sizeof *h + 2L * (long)h->samples) return -1;
    return 0;
}
