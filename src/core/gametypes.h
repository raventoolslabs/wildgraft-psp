/* gametypes.h — Enumeraciones y constantes del juego (C99 puro, sin PSPSDK).
 *
 * El ORDEN de los tipos es canónico y DEBE coincidir con:
 *   - la cabecera de data/tipos.csv
 *   - la tabla TYPE_NAMES de tools/convert_data.py
 * El conversor verifica esta coincidencia al generar los .bin.
 */
#ifndef WG_GAMETYPES_H
#define WG_GAMETYPES_H

#include <stdint.h>

#define WG_NUM_TIPOS 15

/* Índice canónico de tipos (col/fila de la matriz de efectividad). */
typedef enum {
    TIPO_MARINO = 0,
    TIPO_AEREO,
    TIPO_SUBTERRANEO,
    TIPO_GLACIAR,
    TIPO_DESERTICO,
    TIPO_PANTANO,
    TIPO_DEPREDADOR,
    TIPO_CORAZA,
    TIPO_VENENO,
    TIPO_SIGILO,
    TIPO_VELOCIDAD,
    TIPO_COLOSO,
    TIPO_ENJAMBRE,
    TIPO_INGENIO,
    TIPO_SENSORIAL,
    TIPO_NINGUNO = 255   /* tipo2 ausente ("—") */
} TipoID;

typedef enum {
    CAT_FISICO = 0,
    CAT_ESPECIAL = 1,
    CAT_ESTADO = 2
} Categoria;

typedef enum {
    PARTE_CABEZA = 0,
    PARTE_TORSO,
    PARTE_PATAS,
    PARTE_COLA,
    PARTE_EXTRA
} Parte;

typedef enum {
    TAM_S = 0,
    TAM_M,
    TAM_L,
    TAM_XL
} Tamano;

typedef enum {
    LOC_2_PATAS = 0,
    LOC_4_PATAS,
    LOC_6_PATAS,
    LOC_8_PATAS,
    LOC_ALETAS,
    LOC_SIN_PATAS,
    LOC_TENTACULOS
} Locomocion;

#define WG_NUM_ESTADOS 10
typedef enum {
    EST_ENVENENADO = 0,
    EST_ENVENENADO_GRAVE,
    EST_PARALIZADO,
    EST_CONGELADO,
    EST_DESHIDRATADO,
    EST_CONFUNDIDO,
    EST_ATURDIDO,
    EST_SANGRADO,
    EST_ATRAPADO,
    EST_ASUSTADO
} EstadoID;

/* Nombres ASCII de los tipos (para depuración / overlay). Indexado por TipoID. */
extern const char *const WG_TIPO_NOMBRE[WG_NUM_TIPOS];

#endif /* WG_GAMETYPES_H */
