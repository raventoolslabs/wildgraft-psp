# DSL de modelado de bestias (tools/modelado.py + tools/build_model.py)

## Índice
1. Estructura de la descripción
2. Ejes, unidades y normalización
3. Formas SDF (orgánicas)
4. Mallas explícitas
5. Ojos
6. Pintura (capas)
7. Anclajes y cómo los usa el montaje
8. `extra_modo`
9. Presupuestos y casco del contorno
10. Ejemplo comentado (fénec)

---

## 1. Estructura de la descripción

Una función sin argumentos que devuelve un dict:

```python
def fenec():
    return dict(
        torso=[...],         # elementos (formas SDF y/o mallas explícitas)
        cabeza=[...],
        pata=[...],          # UNA pata, en coordenadas LOCALES (ver §7)
        cola=[...],          # [] si el CSV dice cola = no
        extra=[...],         # solo alas o pinzas; [] si el CSV dice extra = "—"
        pintura=dict(torso=[Capa...], cabeza=[...], cola=[...], extra=[...]),
        anclas=dict(cabeza=(x, y, z), cola=..., ...),   # ver §7
        extra_modo="cabeza+par",                         # ver §8
    )
```
Se registra en `MODELOS = {"Fénec": fenec, ...}` (por el nombre de la columna `animal`, no por id). La función se ejecuta dos veces
(modelo y versión simplificada para el contorno), así que debe ser pura: nada de
aleatoriedad sin semilla fija ni estado global.

Imports disponibles en `build_model.py`: `math`, `E, C, B, L, tubo, ojos, Elip,
Cono, Caja, Lamina, cadena, elip_entre, Capa, Plano, Moteado, Pelaje, Escamas, Plumas, add, sub, mul, dot, cross, norm, aclarar,
oscurecer, mezclar`, y los helpers `vientre(y, col, borde)` /
`lomo(y, col, borde, fuerza)`. El resto de `tools/modelado.py`, vía `M.`.

Colores: `"rrggbb"` o tupla `(r, g, b)`. `aclarar(col, f)` / `oscurecer(col, f)`.

## 2. Ejes, unidades y normalización

- **+X delante** (hacia donde mira), **+Y arriba**, **+Z costado** (simétrico en Z).
- Coordenadas **absolutas del animal** para torso, cabeza, cola y extra; el
  generador resta luego el anclaje de cada pieza.
- Unidades libres: las de las bestias existentes miden ~2 de largo de torso
  (de x=-1 a x=1). Al final todo se normaliza para que la **mayor dimensión del
  torso = 1**, así que lo que importa es la proporción entre piezas, no la escala.
- `suave`, `borde` y radios van en las mismas unidades de autor.
- El tamaño en pantalla lo da `tamano` del CSV (bestiario) o un tamaño fijo
  (lab/resultado); no hay que modelar más grande a los animales grandes.

## 3. Formas SDF (orgánicas)

Se mallan **juntas** dentro de cada pieza (Surface Nets + simplificación QEM
hasta el presupuesto) y se funden con unión suave. Su color base se mezcla en
las uniones y luego se aplica la pintura. Úsalas para torsos, cabezas, hocicos,
jorobas, colas gruesas/peludas, orejas gruesas pequeñas.

| Forma | Firma | Uso |
|---|---|---|
| `Elip` | `Elip(c, r, col="808080", rot=(0,0,0), suave=0.08)` | elipsoide de centro `c`, semiejes `r`; `rot` en grados (x, y, z) |
| `Cono` | `Cono(a, b, ra, rb, col, suave=0.06)` | cono redondeado de `a` (radio `ra`) a `b` (radio `rb`): cuellos, hocicos, colas |
| `Caja` | `Caja(c, h, col, rot=(0,0,0), radio=0.03, suave=0.05)` | caja de bordes redondeados (caparazones, cabezas cuadradas) |
| `Lamina` | `Lamina(pts, grosor, col, agudos=(), curva=0.0, borde=0.45, suave=0.04)` | **aletas, orejas, alas, membranas**: contorno `pts` (3D, casi coplanar, en orden) suavizado salvo los índices de `agudos` (puntas, muescas); sección en lente (`grosor` en el centro, `borde`·grosor en el canto) con canto redondeado; `curva` abomba |
| `elip_entre` | `elip_entre(a, b, ancho, alto, col, suave=0.06)` | elipsoide con el eje largo de `a` a `b`: segmentos de artrópodo, falanges, manos, picos (sin calcular giros) |
| `cadena` | `cadena(puntos, radios, col, suave=0.05)` → lista de `Cono` | **patas, colas, cuellos, dedos, tentáculos, segmentos**: conos SDF fundidos por las juntas; usa `*cadena(...)` dentro de la lista |

- `Lamina`: cada cara tiene su propia zona de textura, así que el envés se puede
  pintar distinto del haz (con un `Plano` que pase por la lámina) aunque la
  lámina esté casi vertical. Se simplifica bien a cualquier inclinación.
- `Lamina`: `grosor` ≥ 0,04 (más fino abre agujeros o encarece el mallado);
  marca como `agudos` las puntas de aletas/orejas y las muescas (horquilla de la
  caudal). Puede ir sola en su pieza (pectoral, dorsal, oreja) o con otras formas
  de la misma pieza, y entonces se **funde** con ellas (aleta caudal con el
  pedúnculo de la cola, sin junta).
- `cadena` sustituye a `tubo`: misma forma de llamarla, sin facetas, con juntas
  suaves y extremos redondeados. Para segmentos marcados (escorpión, insectos)
  usa `suave` pequeño (0,01–0,02) y pinta bandas oscuras en las juntas.
- Densidad: las formas SDF se mallan con ~1 triángulo por `0,00075·L²` de área
  (L = largo del torso), sin pasar del presupuesto de la pieza: una aleta sale
  por 50–90 tris, una cola por 120–180.

- `rot=(rx, ry, rz)` en grados, aplicado en ese orden (X, luego Y, luego Z) al
  elipsoide/caja local; el eje largo de `Elip` es X. Para orientar entre dos
  puntos, usa `elip_entre`.
- La **primera** forma de la pieza con `suave=0`; las demás 0,05–0,25 (más =
  transición más blanda y más "engordada"). Pon primero la forma principal.
- Formas pequeñas (< ~0,03 de radio) se pierden en la rejilla (~30 celdas a lo
  largo de la pieza): para detalles finos usa mallas explícitas.
- Una pieza con formas SDF necesita ≥ 60 triángulos libres tras restar las
  explícitas; si no, se ve facetada.

## 4. Mallas explícitas

Úsalas solo para lo muy fino y numeroso (8 patas de arácnido con 40 tris cada
una, antenas, bigotes) o para detalles diminutos; para todo lo demás, las formas
SDF de §3 (`Lamina`, `cadena`) se ven orgánicas. Triángulos exactos. Para patas, colas finas, aletas, alas, orejas finas, picos,
dientes, uñas, pezuñas. Las de tamaño ≥ 0,06 (`TAM_DETALLE`) van al atlas: su
color de partida es el del elemento y encima se aplica la `pintura` de su pieza
(puntas oscuras, envés claro...). Las más pequeñas quedan de color plano.

| Elemento | Firma | Notas |
|---|---|---|
| `tubo` | `tubo(puntos, radios, col, lados=6, tapas=True, aplanar=1.0)` | polilínea con radio por punto (rodillas, colas que se afinan, tentáculos). Tris ≈ `(n-1)·lados·2 + tapas`. `aplanar<1` = sección elíptica |
| `C` | `C(p0, p1, r0, r1, col, lados=6, tapas=True)` | tubo de 2 puntos (cono/cilindro): picos, cuernos, colmillos |
| `L` | `L(pts, grosor, col, curva=0.0)` | lámina: polígono extruido. `curva` abomba el centro (aletas/orejas menos planas). Puntos en orden alrededor; debe ser "estrellado" desde el centroide |
| `E` | `E(c, r, col, rot, seg=8, anillos=6)` | elipsoide explícito (pezuñas, garras, cola de oso, ojos de rata). Tris ≈ `seg·(2·anillos-2)` |
| `B` | `B(c, h, col, rot)` | caja de 12 tris: dientes, narices, pezuñas planas |

Coste exacto: `tubo` de n puntos y `lados` l = `(n-1)·l·2` + `l` por cada tapa
(con `tapas=True` y radio > 0 en ese extremo); p. ej. 3 puntos, 6 lados, 2 tapas
= 24 + 12 = 36. `L` de m puntos = `4·m` tris. `E` = `seg·(2·anillos-2)`.
`build_model.py` imprime el total por pieza: compruébalo tras cada cambio.

## 5. Ojos

```python
*ojos((x, y, z), r, iris="4a2c16", pupila="redonda", dir=(0, 0, 1))
# pupila: "redonda" | "vertical" | "horizontal"; dir = mirada del ojo +Z
```
Crea dos cúpulas (en +z y -z) con textura de ojo: borde oscuro, iris con
degradado, pupila y brillos. `c` es el ojo del lado +Z: colócalo **casi en la
superficie** de la cabeza (calcula el radio de la elipse a esa altura; medio
hundido queda natural). `r` típico 0,02–0,035. Iris: depredadores/aves
`"e0a020"`, la mayoría `"4a2c16"`–`"6a4020"`, ojos negros `"2a1a1a"`. La tesela
de ojo es una por modelo (la del primer ojo). Cuesta ~80 tris el par.

## 6. Pintura (capas)

`pintura={"torso": [...], "cabeza": [...], "patas": [...]}` — lista de capas
aplicadas en orden sobre la pieza: superficies SDF y mallas explícitas grandes
(ver §4). La de `patas` va en coordenadas locales de la pata.

```python
Capa(region, col, borde=0.04, fuerza=1.0)
```
- `region`: cualquier forma SDF (`Elip`, `Cono`, `Caja`: dentro = negativo) o
  `Plano(punto, normal)` (dentro = lado contrario a `normal`).
- `borde` = ancho del difuminado; `fuerza` = opacidad máxima (0–1).
- Helpers: `vientre(y, col)` pinta todo lo que queda por debajo de `y`
  (contrasombreado); `lomo(y, col)` todo lo que queda por encima.
- La textura de ±Z es **compartida** (los animales son simétricos): haz las
  regiones simétricas en Z (centradas en z=0 o con radio z grande, p. ej.
  `Elip((x, y, 0), (rx, ry, 0.6))` para una mancha que cruza ambos costados).
- Manchas de la orca, máscara del halcón, arrugas de la rata topo y punta de la
  cola del fénec son ejemplos ya hechos en `build_model.py`.
- `Moteado(escala=0.08, fuerza=0.15, col=None, region=None)`: ruido 3D que rompe
  el color plano (aclara/oscurece; con `col`, tiende hacia ese color). Ponlo al
  final de la lista. Fuerzas de 0,06 (piel lisa) a 0,18 (pelaje, quitina).
- **Pelo, escamas y plumas** (sustituyen al `Moteado` final; admiten `region`):
  - `Pelaje(dir, largo=0.16, ancho=0.035, fuerza=0.2, centro=None)`: mechones hacia
    `dir`. Con `centro` salen radiales desde ese punto (melena, tórax de abeja); usa
    entonces `largo` de 0,5–0,9 o quedan manchas. En `patas`, `dir=(0, -1, 0)`.
  - `Escamas(tam=0.06, fuerza=0.5, junta=None, irregular=0.5)`: placas con junta
    oscura. `irregular=0.9` da piel verrugosa (pez piedra).
  - `Plumas(dir, tam=(largo, ancho), fuerza, borde, centro, radio)` en cuerpos; con
    `lat=` (eje transversal) en alas y colas planas. Un `largo` de 0,5 da plumas de
    vuelo. `borde` algo más claro que el plumaje si este es oscuro. En `ave()`, las
    alas ya tienen receta: `g["plumas_ala"](borde, fuerza)`.
  - Fuerzas: pelo 0,14–0,2 en tonos claros y 0,24–0,36 en oscuros; escamas 0,25
    (quitina)–0,5; plumas 0,28 en blanco y 0,6–0,8 en oscuro. En la cara, menos que en el cuerpo
    y con `region` para dejar limpio el hocico.
  - Detalle mínimo ~0,035: más fino parpadea al girar (no hay mipmaps).
  - Van **después** de las `Capa` de color, pero **antes** de bandas o juntas que
    deban quedar nítidas. Si tapan una marca, sube la fuerza de la marca.
- **Dibujo propio de una especie**: vale cualquier objeto con `aplicar(p, rgb)`, definido
  dentro de la función de la bestia (p. ej. `Estrias` en `tortuga_caiman()`: estrías y
  anillos por escudo; `Pliegues` en `rata_topo()`: arrugas de piel suelta). Los que sirven para
  varias están a nivel de módulo en `build_model.py`: `Barras` (plumaje barrado), `Placas` (escudos
  ventrales, bandas de coraza), `Radios` (aletas en abanico) y `Pecas`.
  Dos superficies de una pieza SDF que miran al mismo eje (maxilar y mandíbula) comparten carta y se
  manchan: haz una de ellas malla explícita (`tubo`), como en `delfin()`. Un animal negro se pierde sobre los fondos
  oscuros: base gris pizarra y brillo pintado por zonas, como en `escorpion()`. Usa `abs(p[2])` para que sea simétrico.
- `borde_ojo(c, r, col, alto, fuerza)`: contorno oscuro con los mismos `c` y `r` que
  `ojos()`. Ponlo antes del pelaje.
- El atlas es de 256×256 para todo el modelo: resuelve marcas de ~0,02 de ancho
  (branquias, boca, bandas finas).
- **Cartas compartidas**: las superficies SDF de una pieza que miran hacia el mismo
  eje comparten carta aunque estén a distinta profundidad, y pinta la primera. Si
  asoma un color que no toca (la garganta del león en el mentón), pinta esa franja a
  cualquier profundidad: una `Capa` muy larga en ese eje. Por lo mismo, un ruido
  nuevo debe ser simétrico en Z (`_simetrico()`), o deja parches en los costados.
- **Envés de una lámina inclinada** (aleta pectoral, ala): `vientre()` no sirve,
  porque el plano horizontal corta también la cara de arriba. Pinta con un
  `Plano` que pase por la propia lámina y cuya normal sea la de su cara
  superior: `Capa(Plano(punto_de_la_aleta, normal_cara_superior), "f0f0f0", 0.005)`
  colorea solo la cara de abajo (el grosor de la lámina queda a cada lado).
- **Alas en diagonal**: modélalas casi verticales (inclinadas, la rejilla las escalona y
  no se simplifican) y añade `giro_extra=(abre, atras)` en grados: se giran en torno a
  `lado` después de mallar y pintar. `ave()` ya pone (30, 20).
- La **oclusión ambiental** se calcula sola con el SDF de todo el animal y va en
  el color de vértice: no hace falta pintar sombras en pliegues.

## 7. Anclajes y cómo los usa el montaje

`anclas` en coordenadas absolutas (salvo que se diga otra cosa). Si falta alguno
se calcula a partir de la caja del torso, pero es mejor darlos todos.

| Ancla | Qué es | Lo usa |
|---|---|---|
| `cabeza` | cuello: **origen de la pieza cabeza** | cabeza de cualquier donante se coloca aquí |
| `cola` | base de la cola: origen de la pieza cola | cola de cualquier donante |
| `dorso` | lomo | extra `dorso` (hoy sin uso: aleta dorsal, joroba y caparazón van en el torso) |
| `lado` | costado, lado +Z | extra `lado` (alas, aletas-ala) |
| `pecho` | delante-abajo, lado +Z | extra `pecho` (garras, pinzas) |
| `cadera` | cadera **delantera**, lado +Z, para 2+ pares | patas de 4/6/8: pares repartidos de `cadera.x` a su simétrico respecto al centro X del torso |
| `cadera2` | cadera para **un solo par**, lado +Z | bípedos y aletas; también el radio de la corona de tentáculos (`|z|`) |
| `cabeza_top` | coronilla (absoluta; se guarda relativa a `cabeza`) | extra `cabeza` (hoy sin uso: orejas y cuernos van en la cabeza) |

Consejos:
- Define **las dos caderas** aunque tu animal use una: si su torso recibe patas
  de otro donante con otra locomoción, se usará la otra.
- `cadera.y`/`cadera2.y` deben quedar **dentro** del cuerpo (la parte alta de la
  pata se esconde en él). El montaje apoya el punto más bajo del conjunto en y=0.
- La **pata** se modela en local: origen = cadera, cae hacia -Y, el lado
  exterior es +Z (patas de araña/insecto abiertas hacia +Z). El montaje la refleja
  para el lado -Z.
- La cabeza se modela en su sitio absoluto y su origen pasa a ser `cabeza`;
  solápala un poco con el torso para que no se vea hueco en la junta.
- El ancla `cabeza` va donde el cuello del torso **ya apunta hacia delante**: las
  cabezas ajenas están hechas para un cuerpo horizontal que les tapa la nuca. Si
  el cuerpo se yergue (cobra), la curva del cuello va en el torso y el ancla en su
  punta. El generador mide la sección del torso en el ancla y la de la base de la
  cabeza: una cabeza ajena más gruesa que ese cuello se encoge en el montaje
  (hasta ×0,6), así que no engordes el cuello para que quepa.

## 8. `extra_modo`

`"<ubicación>[+par]"` con ubicación `dorso`, `lado`, `pecho` o `cabeza`. Como
EXTRA solo admite `Alas` (`lado+par`) o `Pinzas` (`pecho+par`), los otros modos
siguen en el montaje pero ningún animal los usa.
- `+par`: modela sólo el lado +Z; se dibuja también reflejado (alas, orejas,
  cuernos dobles, garras).
- `cabeza`: el extra se engancha a la coronilla de la cabeza que haya en la
  fusión (aunque sea de otro animal) y se anima con ella. Modélalo en absoluto
  alrededor de tu `cabeza_top`.
- Sin extra (`extra=[]`): deja `extra_modo="dorso"`.

## 9. Presupuestos y casco del contorno

Montaje: las patas de 6 y 8 se abren en abanico automáticamente (delanteras
hacia delante, traseras hacia atrás); modela la pata saliendo recta hacia +Z.


Malla principal por pieza (tope): torso 500, cabeza 300, cola 180, extra 150
(100 si es par), patas 400 **en total**: 200/copia (2 patas o aletas), 100 (4
patas), 66 (6), 50 (8 o tentáculos). Las formas SDF se reducen al hueco que dejan las
explícitas; las explícitas no se recortan solas.

El **casco del contorno** (~35 % del presupuesto) se genera solo: la SDF se
simplifica más, y las explícitas se regeneran con menos segmentos, omitiendo
detalles diminutos (`E` con radio mínimo < 0,045, `tubo/C` < 0,03, `B` < 0,05,
ojos). Es normal que un detalle pequeño no tenga contorno.

El test global: 2 animales ≤ 5.000 tris y la peor fusión posible ≤ 3.000
(incluido el contorno).

### Más detalle donde importa (opcional)

Claves del dict de la bestia, ejemplo completo en `leon()`:

- `foco=dict(cabeza=(Elip(...), 10.0))`: reparte los triángulos de la pieza a favor de
  esa región (peso 8–12) y afina su rejilla. Es lo primero que hay que probar si una
  melena u otra masa grande deja la cara deformada: no gasta triángulos. La región
  debe abarcar también las orejas.
- `presupuesto=dict(cabeza=(400, 220))`: tope propio (malla, casco), o solo la malla.
  Úsalo si el foco no basta. El casco con pocos triángulos asoma como astillas negras
  en orejas y pliegues. `test_montaje` vigila los topes globales.

## 10. Ejemplo comentado (fénec)

(El fénec aún usa `tubo` y `L`. Para el estilo actual —`Lamina` y `cadena`,
sin detalles poligonales— mira `delfin()` en `tools/build_model.py` y `orca()` en `tools/descartados/modelos.py`.)

```python
def fenec():
    crema, blanco, rosa, negro = "ebcd96", "f8f0e0", "e8a896", NEGRO
    return dict(
        # cuerpo: elipsoide principal + pecho fundido
        torso=[Elip((0, 0, 0), (0.55, 0.26, 0.24), crema, suave=0),
               Elip((0.3, 0.02, 0), (0.28, 0.25, 0.23), crema, suave=0.1)],
        # cabeza: cráneo + frente + hocico (Cono) + nariz (detalle) + ojos
        cabeza=[Elip((0.6, 0.27, 0), (0.17, 0.17, 0.16), crema, suave=0),
                Elip((0.68, 0.31, 0), (0.18, 0.16, 0.17), crema, suave=0.08),
                Cono((0.8, 0.27, 0), (1.0, 0.22, 0), 0.085, 0.03, crema, suave=0.06),
                B((1.0, 0.225, 0), (0.025, 0.025, 0.03), negro),
                *ojos((0.8, 0.35, 0.1), 0.028, iris="6a4020", pupila="vertical")],
        # UNA pata en local: tubo fino con rodilla + pie
        pata=[tubo([(0, 0, 0), (0.0, -0.26, 0), (0.01, -0.5, 0)], [0.055, 0.04, 0.034],
                   crema, lados=5, tapas=False),
              E((0.04, -0.51, 0), (0.06, 0.025, 0.045), blanco, seg=6, anillos=4)],
        # cola peluda con formas SDF (la pintura le pone la punta negra)
        cola=[Cono((-0.5, 0.05, 0), (-0.72, -0.04, 0), 0.06, 0.1, crema, suave=0),
              Elip((-0.92, -0.12, 0), (0.24, 0.11, 0.11), crema, rot=(0, 0, 15), suave=0.08),
              Elip((-1.12, -0.18, 0), (0.08, 0.075, 0.075), crema, suave=0.05)],
        # orejas (lado +Z, se reflejan): exterior crema + interior rosa algo delante
        extra=[L([(0.58, 0.42, 0.06), (0.7, 0.44, 0.12), (0.68, 0.7, 0.24), (0.64, 0.98, 0.34),
                  (0.56, 0.7, 0.3), (0.54, 0.46, 0.2)], 0.04, crema, curva=0.02),
               L([(0.6, 0.48, 0.12), (0.66, 0.49, 0.145), (0.645, 0.7, 0.245), (0.63, 0.88, 0.31),
                  (0.58, 0.7, 0.27), (0.58, 0.5, 0.185)], 0.045, rosa, curva=0.02)],
        pintura=dict(torso=[vientre(-0.08, blanco, 0.1)],
                     cabeza=[vientre(0.24, blanco, 0.06),
                             Capa(Elip((0.62, 0.34, 0), (0.05, 0.1, 0.3)), "c8a070", 0.06, 0.5)],
                     cola=[Capa(Elip((-1.14, -0.19, 0), (0.12, 0.12, 0.12)), negro, 0.05)]),
        anclas=dict(cabeza=(0.5, 0.18, 0), cola=(-0.5, 0.05, 0), dorso=(0, 0.26, 0),
                    cadera=(0.36, -0.1, 0.14), cadera2=(0.0, -0.1, 0.14), pecho=(0.4, -0.15, 0.14),
                    lado=(0, 0.05, 0.24), cabeza_top=(0.63, 0.44, 0)),
        extra_modo="cabeza+par",
    )
```
