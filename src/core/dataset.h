/* dataset.h — Formato de blobs binarios y structs de datos (C99 puro).
 *
 * Los .bin los genera tools/convert_data.py en little-endian empaquetado.
 * La PSP (MIPS Allegrex) y el PC de tests (x86) son little-endian, así que
 * los bytes son idénticos en ambos. Los structs se mapean DIRECTAMENTE sobre
 * el buffer cargado; por eso su layout debe ser estable (ver asserts abajo).
 *
 * Cada blob = BlobHeader (16 bytes) seguido de `count` registros contiguos.
 */
#ifndef WG_DATASET_H
#define WG_DATASET_H

#include <stdint.h>
#include <stddef.h>
#include "gametypes.h"

/* Magias por fichero (4 bytes ASCII, little-endian). */
#define WG_MAGIC_BESTIARIO   0x31534257u /* "WBS1" */
#define WG_MAGIC_ATAQUES     0x31514257u /* "WBQ1" */
#define WG_MAGIC_ESTADOS     0x31534557u /* "WES1" */
#define WG_MAGIC_TIPOS       0x31505957u /* "WYP1" */
#define WG_MAGIC_APRENDIZAJE 0x31504157u /* "WAP1" */

typedef struct {
    uint32_t magic;
    uint16_t version;
    uint16_t count;
    uint16_t record_size;
    uint16_t reserved0;
    uint32_t reserved1;
} BlobHeader;                 /* 16 bytes */

/* --- Criatura (bestiario) --- */
typedef struct {
    uint16_t id;
    char     nombre[24];
    uint8_t  tipo1;
    uint8_t  tipo2;           /* TIPO_NINGUNO (255) si no tiene segundo tipo */
    uint8_t  tamano;          /* Tamano */
    uint8_t  locomocion;      /* Locomocion */
    uint8_t  cola;            /* 0 = no, 1 = sí */
    uint8_t  vida;
    uint8_t  atq;
    uint8_t  def;
    uint8_t  vel;
    uint8_t  esp;
    char     habilidad[28];
    char     extra[20];       /* "Alas", "Pinzas" o "—" */
    char     rasgo[20];       /* rasgo propio de otra ranura (texto libre) o "—" */
} Criatura;                   /* 104 bytes */

/* --- Ataque --- */
#define WG_NO_STATUS 0xFF
typedef struct {
    uint16_t id;
    char     nombre[24];
    uint8_t  tipo;            /* TipoID */
    uint8_t  categoria;       /* Categoria */
    uint8_t  parte;           /* Parte */
    uint8_t  potencia;
    uint8_t  precision;       /* 0..100 (0 en ataques de Estado) */
    uint8_t  pp;
    uint8_t  nivel_min;
    uint8_t  status;          /* EstadoID que aplica, o WG_NO_STATUS */
    uint8_t  status_chance;   /* % de aplicarlo (derivado de `efecto` por el conversor) */
    char     efecto[57];
} Ataque;                     /* 92 bytes */

/* --- Estado --- */
typedef struct {
    uint8_t  id;              /* EstadoID */
    uint8_t  inmune_tipo;     /* TipoID inmune a este estado */
    char     nombre[22];
    char     duracion[40];
    char     efecto[96];
} Estado;                     /* 160 bytes */

/* --- Entrada de aprendizaje (learnset) --- */
typedef struct {
    uint16_t animal_id;
    uint16_t ataque_id;
    uint8_t  nivel;
    uint8_t  reserved;
} Aprendizaje;                /* 6 bytes */

/* Vista sobre un dataset ya cargado en memoria (el buffer lo posee el llamante). */
typedef struct {
    const BlobHeader *hdr;
    const void       *records;   /* apunta a hdr+1 */
    uint16_t          count;
} Dataset;

/* Interpreta un buffer crudo como dataset. Valida magic/version/record_size.
 * Devuelve 0 en éxito, <0 si el buffer no es válido. */
int dataset_open(Dataset *ds, const void *buffer, size_t size,
                 uint32_t expect_magic, uint16_t expect_record_size);

/* Acceso a registros (sin comprobación de rango en release; usar count). */
static inline const void *dataset_record(const Dataset *ds, uint16_t i) {
    return (const uint8_t *)ds->records + (size_t)i * ds->hdr->record_size;
}

/* Matriz de efectividad: 15x15 de uint8, multiplicador ×10 (5, 10, 20). */
typedef struct {
    uint8_t m[WG_NUM_TIPOS][WG_NUM_TIPOS]; /* [atacante][defensor] */
} TablaTipos;

int tipos_open(TablaTipos *out, const void *buffer, size_t size);

/* Comprobaciones de layout (fallan en compilación si cambia el empaquetado). */
#define WG_STATIC_ASSERT(c, name) typedef char wg_sa_##name[(c) ? 1 : -1]
WG_STATIC_ASSERT(sizeof(BlobHeader) == 16, blobheader);
WG_STATIC_ASSERT(sizeof(Criatura) == 104, criatura);
WG_STATIC_ASSERT(sizeof(Ataque) == 92, ataque);
WG_STATIC_ASSERT(sizeof(Estado) == 160, estado);
WG_STATIC_ASSERT(sizeof(Aprendizaje) == 6, aprendizaje);

#endif /* WG_DATASET_H */
