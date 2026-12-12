# Realismo: de "juguete" a animal creíble

El hardware limita (≈ 1.000–1.500 tris por animal, textura 256×256 de 256
colores, luz por vértice), pero dentro de eso la diferencia entre un modelo que
parece de plastilina y uno creíble está casi toda en **proporciones, volumen y
color**. Repasa esta lista al diseñar y otra vez al mirar el visor.

## 1. Proporciones medidas, no intuidas
Antes de escribir coordenadas, apunta las proporciones reales del animal (de
memoria anatómica) en unidades de torso. Ejemplos:
- Tiburón blanco: cuerpo fusiforme, máxima altura ≈ 1/5 del largo y a ~1/3
  desde el morro; morro cónico corto; dorsal alta (≈ altura del cuerpo) sobre
  las pectorales; pedúnculo caudal estrecho; caudal en media luna casi simétrica.
- Escorpión: prosoma (cabeza-tórax) ≈ 1/3 del cuerpo, mesosoma de 7 segmentos más
  ancho; cola (metasoma) de 5 segmentos ≈ tan larga como el cuerpo, arqueada
  sobre el lomo; pinzas (pedipalpos) largas, con la mano gruesa y dedos finos.
- Cuadrúpedos: altura a la cruz vs largo del cuerpo, cabeza ≈ 1/4–1/3 del torso,
  patas más finas abajo que arriba.
El error típico es la **cabeza y los ojos demasiado grandes** y las patas
cilíndricas: eso lo hace infantil.

## 2. Volumen construido por masas
Un solo elipsoide = salchicha. Construye el cuerpo como lo haría un escultor:
- Torso con 3-5 formas SDF fundidas: caja torácica, vientre, hombros/escápulas,
  ancas/pelvis (o, en peces, cabeza-tronco-pedúnculo con `Cono`).
- **Perfil asimétrico**: el lomo y el vientre no son la misma curva (lomo recto
  o arqueado, vientre que cuelga o se recoge). Desplaza en Y las formas
  secundarias.
- Transiciones: `suave` 0,1–0,25 entre masas grandes; 0,03–0,08 para rasgos
  marcados (cejas, quillas, mandíbula).
- Cabezas con planos: cráneo + hocico + mandíbula/mejilla + frente; no una bola
  con un cono.
- Patas: `cadena` con **rodilla/corvejón** (3-4 puntos) y radios que se afinan; en
  ungulados, pata trasera con el corvejón hacia atrás. Pies/pezuñas con volumen.
- Aletas, orejas y alas con `Lamina`: contorno de 5-8 puntos que den bordes
  curvos (borde de ataque convexo, borde de salida cóncavo...), `agudos` en las
  puntas, `curva` > 0.

## 3. Color como en la naturaleza
- **Paleta desaturada y natural**: grises, pardos, ocres. Evita colores puros y
  saturados salvo marcas reales (vesícula rojiza, ojos dorados).
- **Contrasombreado** casi siempre: lomo más oscuro, vientre más claro
  (`lomo()` / `vientre()` con bordes de 0,05–0,15). En el tiburón blanco el límite
  es neto e irregular: usa un `Plano` inclinado más un par de `Elip` para
  dentarlo.
- **Moteado** sutil para romper el color plano:
  `Moteado(escala=0.06..0.15, fuerza=0.08..0.18)` al final de la lista de capas.
  Es para pieles lisas (cetáceos, anfibios; fuerza ~0,06) o como complemento.
- **Textura de la piel**: `Pelaje`, `Escamas` o `Plumas` según el animal (`dsl.md` §6).
  Es lo que más acerca al animal real a tamaño de PSP. El pelo corto debe ser sutil.
- **Extremos más oscuros**: puntas de aletas, de orejas, de dedos y de cola, y
  articulaciones de artrópodos (bandas oscuras en las juntas de segmentos).
- **Envés distinto**: aletas, patas y colas se pintan en el atlas igual que el
  cuerpo, así que puedes darles envés claro o puntas negras con `pintura` de su
  propia pieza (la pieza `patas`, en coordenadas locales de la pata). Para una
  aleta inclinada, usa un `Plano` que pase por la aleta (receta en `dsl.md` §6),
  no `vientre()`.
- La **oclusión ambiental** se hornea sola (pliegues, cuello, bajo el vientre,
  raíz de aletas); no la pintes a mano.

## 4. Ojos y detalles faciales
- Ojos pequeños y oscuros en casi todas las especies reales; iris de color solo
  si es llamativo (rapaces, felinos). `r` ≈ 0,02–0,03 en cabezas normales.
- Orienta los ojos con `dir` (arácnidos e insectos miran hacia arriba; rapaces y
  depredadores algo hacia delante).
- Narinas, boca, branquias, dientes: mejor **pintados** (capas finas oscuras,
  ahora el atlas resuelve ~0,02 de ancho) que como geometría diminuta.

### La cara
Es lo primero que se mira y lo que más delata: si no convence, **suele fallar la forma,
no la textura**. Compruébala con `tools/visor.sh -p -g 400 -c 3 <id>@0 <id>@-0.75 <id>@-1.45`.
- **Hocico con la sección del animal**, no un cono en punta: los felinos lo tienen ancho,
  corto y cuadrado (caña + dos belfos + mentón); los cánidos, largo y estrecho.
- **Trufa** oscura y con forma (en felinos, ancha arriba y en punta abajo), más la línea
  que baja a la boca. Labios y mentón claros si la especie los tiene.
- **Ojos con contorno oscuro** (`borde_ojo`) y una zona clara encima o debajo: sin eso la
  mirada desaparece a tamaño de PSP.
- **Orejas** por delante de la melena o la nuca, gruesas (≥ 0,05) y fundidas con
  `suave` ~0,05: finas y con unión seca, el contorno las rompe.
- **Boca abierta**: mandíbula inferior como `Lamina` inclinada, separada del maxilar
  (`suave` ≤ 0,02, hueco ≥ 0,1 en la punta). Al ser lámina tiene carta propia y se puede
  pintar el interior (fauces oscuras, lengua) sin manchar la coronilla. Ver `tortuga_caiman()`.
- Si la malla sale torcida o asimétrica, faltan triángulos en la cara: `foco` (`dsl.md` §9).

## 5. Realismo sin perder la lectura
Los **rasgos firma** (los que hacen decir "es un escorpión": aguijón, pinzas;
"es un tiburón": dorsal, morro) deben seguir leyéndose a 150 px: dales forma
nítida y **contraste** (aguijón oscuro y afilado, `agudos` en la punta de la
dorsal), aunque el resto del cuerpo sea suave y desaturado. Si al suavizar una
pieza se pierde su forma característica, baja el `suave` de esa unión o vuelve a
marcarla con color.

## 6. Sin detalles poligonales
Lo que delata un modelo "de polígonos" y cómo evitarlo:
| Delator | Sustituir por |
|---|---|
| Aletas/orejas/alas como placas planas de bordes rectos (`L`) | `Lamina` con contorno de 5-8 puntos, `agudos` solo en las puntas reales, `grosor` 0,04–0,07 |
| Patas, colas, cuellos o dedos facetados (`tubo`, `C`) | `cadena` (conos SDF fundidos), con rodillas y afinado |
| Cajas (`B`) como dientes, narices, pezuñas | pintar dientes/narinas/boca; pezuñas y uñas con `Elip`/`Cono` SDF |
| Juntas duras entre piezas de la misma ranura | ponerlas en la misma lista para que se fundan (`suave` 0,04–0,1) |
| Siluetas con esquinas | más masas SDF redondas en el perfil; evita formas de pocos triángulos aisladas |
| Contraste de color en escalón | bordes de `Capa` de 0,03–0,1 y moteado suave |
Excepción: con 8 patas a 50 tris cada una, un `tubo` de 5 lados puede rendir
más que una `cadena`; compáralo en el visor.

## 7. Límites del mallado que conviene conocer
- Formas de menos de ~0,03 (en unidades de un torso de ~2 de largo) se pierden
  en la rejilla: **píntalas** (narinas, uñas, comisuras, dientes pequeños).
- Una forma fina pegada a otra **toma el color de su vecina** al mezclarse los
  colores en la unión: repíntala con una `Capa` encima (dientes, garras).
- Los **ojos cuestan ~80 tris** del presupuesto de la cabeza (300): en cabezas
  con cuello largo (camello) queda poco para el resto; no añadas cejas ni
  detalles SDF diminutos ahí.
- Las piezas de ranuras distintas no se funden (para poder intercambiarlas):
  queda una línea fina de contorno en cada junta. Disimúlala con uniones en
  ángulo rasante, no la persigas.
- La misma pata se replica delante y detrás: diséñala para que valga en ambas.
- **Orejas** (también las grandes del `rasgo`, p. ej. el fénec): van dentro de la pieza
  `cabeza` (`Lamina` por lado, o `Elip` SDF si son pequeñas) y gastan de sus 300
  tris; una oreja `Lamina` sale por ~50–80. Modela las dos (±Z): la cabeza no
  se refleja (ver `fenec()`).

## 8. Comprobación final ("prueba de silueta")
Mira el visor de perfil (`-r 0`), de frente (`-r -1.57`) y a 3/4: si tapando el
color la silueta ya dice qué animal es, vas bien. Después, ¿el color tiene al
menos 3 valores (oscuro, medio, claro) bien repartidos? ¿Algo brilla demasiado o
es demasiado uniforme? Compara con otra bestia ya modelada: ¿encaja en el mismo
estilo?
