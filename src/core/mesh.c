/* mesh.c — Lector de modelos por partes WGM3 (C99 puro, sin PSPSDK). */
#include "mesh.h"

/* Tamaño de elemento de cada sección. */
static uint32_t elem_size(int s, const MeshHeader *h) {
    switch (s) {
        case SEC_VERTICES:       return h->vertex_stride;
        case SEC_CASCO_VERTICES: return sizeof(HullVertex);
        case SEC_INDICES:
        case SEC_CASCO_INDICES:  return sizeof(uint16_t);
        case SEC_TEXTURA:        return 1;
        case SEC_CLUT:           return sizeof(uint32_t);
        default:                 return 0;
    }
}

int mesh_open(Mesh *m, const void *buffer, uint32_t size) {
    if (!m || !buffer || size < sizeof(MeshHeader))
        return -1;
    const MeshHeader *h = (const MeshHeader *)buffer;
    if (h->magic != WG_MESH_MAGIC || h->version != WG_MESH_VERSION)
        return -2;
    if (h->vertex_stride != sizeof(MeshVertex))
        return -3;
    for (int s = 0; s < WG_NUM_SECCIONES; s++) {
        const MeshSeccion *sc = &h->sec[s];
        if (sc->off & 15u) return -4;                         /* alineación GPU */
        if (sc->off < sizeof(MeshHeader) ||
            (uint64_t)sc->off + (uint64_t)sc->count * elem_size(s, h) > size)
            return -5;
    }
    if (h->tex_log2w > 9 || h->tex_log2h > 9 ||
        h->sec[SEC_TEXTURA].count != (1u << h->tex_log2w) * (1u << h->tex_log2h) ||
        h->sec[SEC_CLUT].count != WG_MESH_CLUT_N)
        return -6;
    for (int p = 0; p < WG_MESH_PARTES; p++) {
        const MeshParte *pt = &h->parte[p];
        if ((uint32_t)pt->index_start + pt->index_count > h->sec[SEC_INDICES].count ||
            (uint32_t)pt->casco_start + pt->casco_count > h->sec[SEC_CASCO_INDICES].count)
            return -7;
    }
    const uint8_t *b = (const uint8_t *)buffer;
    m->hdr = h;
    m->vertices      = (const MeshVertex *)(b + h->sec[SEC_VERTICES].off);
    m->indices       = (const uint16_t *)(b + h->sec[SEC_INDICES].off);
    m->casco         = (const HullVertex *)(b + h->sec[SEC_CASCO_VERTICES].off);
    m->casco_indices = (const uint16_t *)(b + h->sec[SEC_CASCO_INDICES].off);
    m->textura       = b + h->sec[SEC_TEXTURA].off;
    m->clut          = (const uint32_t *)(b + h->sec[SEC_CLUT].off);
    return 0;
}
