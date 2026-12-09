/* dataset.c — Lectores de blobs binarios (C99 puro, sin PSPSDK). */
#include "dataset.h"

const char *const WG_TIPO_NOMBRE[WG_NUM_TIPOS] = {
    "Marino", "Aereo", "Subterraneo", "Glaciar", "Desertico",
    "Pantano", "Depredador", "Coraza", "Veneno", "Sigilo",
    "Velocidad", "Coloso", "Enjambre", "Ingenio", "Sensorial"
};

int dataset_open(Dataset *ds, const void *buffer, size_t size,
                 uint32_t expect_magic, uint16_t expect_record_size) {
    if (!ds || !buffer || size < sizeof(BlobHeader))
        return -1;
    const BlobHeader *h = (const BlobHeader *)buffer;
    if (h->magic != expect_magic)
        return -2;
    if (h->version != 1)
        return -3;
    if (h->record_size != expect_record_size)
        return -4;
    size_t need = sizeof(BlobHeader) + (size_t)h->count * h->record_size;
    if (size < need)
        return -5;
    ds->hdr = h;
    ds->records = (const uint8_t *)buffer + sizeof(BlobHeader);
    ds->count = h->count;
    return 0;
}

int tipos_open(TablaTipos *out, const void *buffer, size_t size) {
    if (!out || !buffer || size < sizeof(BlobHeader))
        return -1;
    const BlobHeader *h = (const BlobHeader *)buffer;
    if (h->magic != WG_MAGIC_TIPOS || h->version != 1)
        return -2;
    /* count = número de filas (15); record_size = bytes por fila (15). */
    if (h->count != WG_NUM_TIPOS || h->record_size != WG_NUM_TIPOS)
        return -3;
    size_t need = sizeof(BlobHeader) + (size_t)WG_NUM_TIPOS * WG_NUM_TIPOS;
    if (size < need)
        return -4;
    const uint8_t *src = (const uint8_t *)buffer + sizeof(BlobHeader);
    for (int a = 0; a < WG_NUM_TIPOS; ++a)
        for (int d = 0; d < WG_NUM_TIPOS; ++d)
            out->m[a][d] = src[a * WG_NUM_TIPOS + d];
    return 0;
}
