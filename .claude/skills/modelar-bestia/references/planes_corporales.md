# Planes corporales: puntos de partida

## Qué bestia copiar (estilo actual; en `tools/build_model.py`, salvo las marcadas † que están en `tools/descartados/modelos.py`)
| Plan corporal | Copia | Por qué |
|---|---|---|
| Cetáceo | `delfin`, `orca`† | torso por masas, cabeza que continúa el cuerpo sin escalón, aletas `Lamina`, caudal fundida |
| Pez | `tiburon_blanco`† | caudal vertical, dorsal alta, branquias y boca pintadas, base de cabeza = sección del torso |
| Ave | `aguila`, `halcon` (plantilla `ave(...)`) | pico en `cadena`, garras SDF, alas `Lamina` con primarias, barrado pintado |
| Cuadrúpedo robusto | `oso_polar`† | ancas/hombros, patas columna + pie `Elip`, cola corta visible |
| Cuadrúpedo de patas largas / cuello | `camello`† | cuello en "U" que nace del pecho, rodillas, joroba en el torso |
| Cuadrúpedo pequeño | `fenec` | orejas `Lamina` grandes, cola tupida SDF, cara pintada |
| Cánido / felino (depredador) | `lobo` | patas digitígradas, orejas `Lamina` en la cabeza (sin extra), silla oscura, cola tupida |
| Serpiente | `cobra_real` | cuerpo en S con `cadena`, tercio delantero alzado, capucha de dos `Lamina` en el torso, bandas simétricas en Z |
| Bípedo erguido | `pinguino` | torso vertical, cuello sin escalón (mide con `--eje y`), aletas `Lamina` |
| Excavador | `topo`, `rata_topo` | cuerpo bajo, manos-pala `Lamina`, incisivos SDF + pintura |
| Arácnido / insecto | `escorpion` | 8 patas `cadena` en presupuesto de 50, pinzas `elip_entre`, cola segmentada + aguijón legible |

Cada plan da un esqueleto que ya funciona con el montaje. Copia el más
parecido, ajusta proporciones y añade rasgos. Coordenadas absolutas con torso de
~2 de largo (salvo aves, ~1). Entre paréntesis, la bestia a mano que lo usa en
`tools/build_model.py`: léela entera, es la mejor referencia.

Para ver qué animales siguen con el maniquí procedural, compara `MODELOS` en
`tools/build_model.py` con `data/bestiario.csv` (la mayoría son de 4 patas; hay
también aletas, aves, insectos, arácnidos, serpientes y cefalópodos).

## Cuadrúpedo (fénec, camello, oso polar)
- Torso: `Elip((0,0,0),(0.55..0.85, 0.26..0.45, 0.24..0.42))` + pecho/hombros
  `Elip((+0.3..0.4, ~0, 0), ...)` fundido (`suave` 0,1–0,15); ancas opcionales
  `Elip((-0.45, 0, 0), ...)`.
- Cabeza: cuello `Cono` desde ~`ANCLA_CABEZA` hacia delante/arriba + cráneo
  `Elip` + hocico `Cono` o `Elip`. Orejas pequeñas como `Elip` SDF; grandes como
  `Lamina` en la cabeza, las dos explícitas (ver `fenec`).
- Pata: `cadena` de 3–4 puntos con rodilla + pie/pezuña como `Elip` o `Cono`
  SDF en la misma lista (se funden). Presupuesto 100 tris/pata.
- Anclas: `cadera=(0.36..0.5, -0.1..-0.15, 0.14..0.24)`, `cadera2=(0, igual y, igual z)`.
- Grandes (elefante, rinoceronte, hipopótamo): patas gruesas (radio 0,15–0,2,
  `tapas=False` + `E` de pie), cabeza baja, torso alto.
- Felinos/cánidos: torso más estilizado, cola `cadena` larga de 3–4 puntos.

## Ave (águila, halcón → plantilla `ave(...)`)
- Llama a `ave(plumaje, pecho, cabeza_col, pico_col, pata_col, ala_col,
  punta_col, ...)` y retoca el dict devuelto (`out["pintura"][...]`). Tiene
  parámetros con nombre para variar la especie: `ala` ("ancha" con primarias en
  dedos | "punta"), `calza`, `tarso_plumado`, `pico`, `ceja`, `cola_larga`,
  `cere`, `pico_punta`, `remeras`, `anillo`, `bigotera`, `iris`, `tam` (mira la
  firma completa en `build_model.py`). Ver `aguila()` y `halcon()`.
- Aves no rapaces: sustituye el pico (`C` más largo/recto, pato: `Caja` plana),
  ajusta `tam` y el ángulo del torso (`rot=(0,0,25)`).
- Ave corredora (avestruz, correcaminos): torso más horizontal, cuello `Cono`
  largo, patas `cadena` largas (presupuesto 200/pata), alas `Lamina` pequeñas.

## Cetáceo / pez (delfín, orca)
- Torso: `Elip((0,0,0),(1.0, 0.33..0.4, 0.31..0.36))` + `Cono` hacia la cola
  (`suave` 0,25) para afinar el pedúnculo.
- Cabeza: base `Elip` solapada con el torso + melón/cráneo + rostro `Cono`.
- Pata = aleta pectoral `L` en local (hacia atrás-abajo-fuera, `curva` 0,01).
- Aletas: `Lamina` (pectoral en local, dorsal en el torso) con `agudos` en la punta.
- Cola: `cadena` + aleta caudal `Lamina` en la MISMA lista (se funden): cetáceo
  horizontal (puntos en x-z), pez vertical (x-y); `agudos` en las dos puntas y
  en la muesca. Ver `delfin()` y `orca()`.
  Ojo: el primer radio de la cadena debe ser **menor** que el grosor del torso en
  ese punto (y empezar algo dentro del cuerpo), o se ve un "collar". Afinar el
  pedúnculo con un `Cono` en el torso ayuda.
- Pez: aleta caudal vertical (puntos en x-y), torso más comprimido en Z.
- Rayas (mantarraya, raya torpedo): torso `Elip` muy plano y ancho en Z, alas
  como extra `lado+par` (su `extra` es `Alas`).
- Anclas: `cadera2=(0.38..0.42, -0.16..-0.2, 0.25..0.3)`.

## Bípedo erguido (pingüino)
- Torso vertical: `Elip(..., (0.75, 0.4, 0.36), rot=(0,0,90))` (el eje polar en
  X se gira a vertical: el primer semieje pasa a ser la altura).
- Cabeza encima: `ANCLA_CABEZA` arriba (`(0.02, 0.68, 0)`), cabeza en +Y.
- Pies cortos en `cadera2` en la base. Cola: lámina corta abajo detrás.
- Canguro, primates (si su locomoción es "2 patas"): torso inclinado, patas
  traseras largas como `cadena` con rodilla marcada.

## Excavador (topo, rata topo)
- Torso alargado y bajo, ancas fundidas. Patas muy cortas (cadena de ~0,15 de largo).
- Topo: las garras son la pata (brazo `cadena` + mano `Lamina`, en local); se
  replica también en las traseras.
- Rata topo: sin extra; arrugas con capas `Elip` finas en X (`fuerza` 0,8).

## Serpiente / sin patas (locomoción "Sin patas"; aún sin modelo a mano)
- Torso: cadena de 3–4 `Cono` en zigzag suave en X-Z (sinuosidad), radios de
  0,15 a 0,08; `pata=[]`. `cadera2` igual hay que darla (otros donantes pueden
  poner patas): bajo el centro del cuerpo.
- Cabeza: `Elip` aplanada + mandíbula; lengua `C` fina roja opcional.
- Cobra: capucha en el torso, dos `Lamina` anchas y ahuecadas detrás de la
  cabeza, con su pintura limitada por regiones `Lamina` (ver `cobra_real`).
- Sinuosidad: una S en X-Z hace que los dos costados compartan textura (±Z): pinta
  bandas y escamas como regiones simétricas en Z (planos en X, `Elip` con radio z
  grande), no manchas de un solo lado. En fusiones, patas ajenas en un torso en S
  caen donde el cuerpo está desplazado: mantén la S suave en el tramo de las caderas.
- Cecilia/anguila: cuerpo más uniforme, cabeza roma.

## Insecto / arácnido (6 y 8 patas; aún sin modelo a mano)
- Torso: tórax `Elip` pequeño + abdomen `Elip` mayor detrás (`suave` 0,05–0,06);
  `cadera` en el tórax.
- El montaje abre las 6/8 patas en abanico; modela la pata saliendo recta.
- Las caderas se reparten desde `cadera.x` hasta su simétrico respecto al centro
  X de la caja del torso: si las patas deben agruparse delante (escorpión,
  arañas), pon el abdomen largo como pieza aparte (cola) o acepta la
  estilización.
- Pata local que **sube y sale hacia +Z** y luego baja
  (`[(0,0,0),(0,0.08,0.3),(0,-0.3,0.45)]`). Presupuesto 66 (6 patas) o 50 (8)
  tris por pata: prueba `cadena` (se adapta al presupuesto) frente a `tubo` de
  5 lados y quédate con lo que se vea menos facetado.
- Alas de insecto: extra `lado+par` con `L` fina y clara.
- Escorpión: pinzas en `pecho+par` (brazo `cadena` + mano `Elip` + dedos `cadena`
  finos que acaban en punta); cola = segmentos `Elip`/`cadena` arqueados sobre el
  lomo + vesícula `Elip` + aguijón `cadena` curvo (radios hasta ~0,005)
  (el aguijón va en la cola; el CSV lo da como `rasgo`). Ojos con
  `dir` hacia arriba.

## Cefalópodo (tentáculos; aún sin modelo a mano)
- Torso: manto `Elip` vertical (`rot=(0,0,90)`), cabeza = bulbo con ojos delante.
- Pata = UN tentáculo local `cadena` de 3–4 puntos curvado hacia abajo y fuera,
  ≤ 50 tris. El montaje pone 8 en corona de radio `|cadera2.z|`.
- Medusa (avispa de mar): campana `Elip` achatada + tentáculos finos.
