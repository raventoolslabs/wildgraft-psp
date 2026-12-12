---
name: modelar-bestia
description: Modela, rehace o mejora el modelo 3D de una bestia de WildGraft (PSP) con el generador procedural del proyecto — formas SDF orgánicas, tubos, láminas, capas de pintura y ojos texturizados en tools/build_model.py — y lo verifica en el visor de PC y en PPSSPP. Úsala siempre que el usuario pida modelar, crear, rehacer, retocar o "mejorar el aspecto" de un animal, criatura o bestia (por nombre o id del bestiario), sustituir un maniquí procedural por un modelo a mano, hacer una tanda de bestias (p. ej. "las dos primeras de cada tipo"), ajustar proporciones, manchas, colores, ojos, orejas, alas, aletas o patas de un modelo, o cuando una fusión se ve mal por culpa de las piezas o anclajes de un donante. También para dudas sobre cómo describir un animal en el DSL de modelado.
---

# Modelar una bestia (WildGraft)

Las bestias se generan con código Python, no con un editor 3D: cada animal es una
función en `tools/build_model.py` que devuelve sus piezas por ranura, y
`tools/modelado.py` las convierte en mallas low-poly con textura. El resultado
(`assets/models/<id>.bin`, formato WGM3) lo monta `src/core/montaje.c`, pieza a
pieza, también para las **fusiones**: la cabeza de un animal puede acabar sobre
el torso de otro. Por eso un modelo no solo tiene que verse bien solo; sus
piezas y anclajes tienen que encajar con los de cualquier otro donante.

Lee `CLAUDE.md` (sección "Modelos 3D") si no lo tienes fresco. Referencias de
esta skill (léelas antes de escribir el primer modelo de la sesión):
- `references/dsl.md` — API de modelado (formas SDF, `Lamina`, `cadena`, pintura,
  moteado, ojos), anclajes, `extra_modo`, presupuestos.
- `references/realismo.md` — cómo pasar de "juguete" a animal creíble:
  proporciones, volumen por masas, color natural. Es lo que más se nota.
- `references/planes_corporales.md` — puntos de partida por tipo de cuerpo
  (cuadrúpedo, ave, cetáceo/pez, bípedo erguido, excavador, serpiente,
  insecto/arácnido, cefalópodo) con coordenadas y anclajes que funcionan.
- `references/referencias.md` — **si el usuario aporta un modelo 3D o fotos**:
  cómo medirlos con `tools/referencia.py` (proporciones, secciones, paleta) y
  reconstruir con el DSL (no se importa la malla). Léela solo en ese caso.

## Ritmo: calidad sin perder tiempo

Cada vuelta cuesta lo que tarda en generarse el modelo (5–30 s) más lo que tardas
en mirar. Lo que más alarga el trabajo es dar vueltas a ciegas, así que:
- **De barato a caro en cada vuelta**: generar (`build_model.py <id>`) →
  `perfil.py <id> --junta` (0,1 s, detecta escalones antes de mirar) → **una**
  hoja del visor con 4 ángulos (`-g 360 -c 4 <id>@0 <id>@-0.7 <id>@-1.57 <id>@1.57`).
  Las fusiones, los tests y PPSSPP, **una vez al final**, no en cada vuelta.
- **Apunta a ~3 vueltas**: 1) proporciones y masas, 2) juntas y rasgos firma,
  3) color. Para cuando pase la "prueba de silueta" y el repaso de color de
  `references/realismo.md`; no persigas detalles que no se ven a 150 px (mira a
  `-g 360`, no a 1000).
- **No escribas tus propios scripts de medida**: `scripts/perfil.py` mide
  secciones (`--eje x|y`), juntas (`--junta`) y la superficie para los ojos
  (`--ojo x,y`).
- **Copia la bestia más parecida** (tabla de `references/planes_corporales.md`):
  hereda masas, anclas y pintura que ya funcionan.
- Evita `Lamina` dentro del torso: afina la rejilla de toda la pieza (~30 s por
  generación). Pon las láminas en piezas pequeñas (patas, cola, extra).

## Flujo de trabajo

**Bestia diseñada de cero** (sin animal real ni referencia que seguir): antes, su ficha de
concepto aprobada en Claude Design (skill `disenar-mockup`). Con referencia, o para
retocar una que existe, se empieza aquí.

### 0. ¿Hay referencia 3D o fotos? (opcional)
Si el usuario aporta un modelo 3D (`input/3d/<nombre>/`, OBJ + texturas) o fotos,
mídelo antes de diseñar: `python3 tools/referencia.py input/3d/<nombre> --silueta
/ruta/ref.png` da proporciones, secciones (mismas columnas que `perfil.py`), ojos y
la paleta real de la piel. Se **reconstruye en el DSL, no se importa la malla**
(las piezas tienen que intercambiarse en las fusiones). Toma solo lo que se lea a
150 px; la pose y la paleta final son decisiones de diseño. Detalle y límites en
`references/referencias.md`. Sin referencia, sigue con el plan corporal más
parecido de `references/planes_corporales.md`.

### 1. Datos del animal
Busca su fila en `data/bestiario.csv`: `id`, `tipo1/tipo2`, `tamano`,
`locomocion`, `cola` (sí/no), `extra`. Son la fuente de verdad y condicionan el
modelo:
- `locomocion` decide **cuántas copias** de la pata replica el montaje (2, 4, 6,
  8, 2 aletas, 0, 8 tentáculos) y por tanto su presupuesto por copia.
- `cola = no` → la ranura cola queda vacía en las fusiones: no modeles cola.
- `extra` solo puede ser `Alas` (`extra_modo="lado+par"`), `Pinzas`
  (`"pecho+par"`) o "—" (`extra=[]`).
- `rasgo` nombra lo que el animal tiene de propio en **otra** ranura, y se
  modela allí: aleta dorsal, joroba, caparazón, capucha, espinas o aguijón de
  abeja en `torso`; cuernos, orejas, colmillos, melena o trompa en `cabeza` (las
  dos orejas/cuernos explícitos: la cabeza no se refleja); garras o espolón en
  `pata`; colas especiales en `cola`. Así viajan con su ranura en las fusiones.
No cambies el CSV para que encaje un modelo; si de verdad falta un dato, coméntalo
con el usuario (CLAUDE.md: el CSV es la fuente de verdad).

### 2. Diseñar antes de escribir
Sigue `references/realismo.md`: apunta las **proporciones reales** del animal
(largo vs. alto, tamaño de cabeza, largo de patas/cola), las **masas** con las
que construirás el cuerpo y el **patrón de color** (contrasombreado, marcas,
extremos oscuros). A 480×272 y ~150 px de alto lo que se lee es silueta,
proporción y 3 valores de color; aun así, el moteado, la oclusión y las
transiciones suaves son lo que separa "realista" de "juguete".

Diseños originales: es un animal real estilizado, nada de personajes ni estilos
reconocibles de otras franquicias.

### 3. Escribir la función
En `tools/build_model.py`, junto a las demás bestias a mano:
1. Escribe `def <nombre>():` devolviendo el dict (ver `references/dsl.md`).
   Copia la bestia ya modelada más parecida (tabla al principio de
   `references/planes_corporales.md`) y adáptala: es mucho más rápido que
   empezar de cero y hereda anclajes que ya funcionan.
2. Regístrala en `MODELOS = {"Nombre del CSV": funcion, ...}` (por nombre, no por id).
3. Los auxiliares que solo use este animal, defínelos **dentro** de su función:
   así su caché es independiente. Si creas una plantilla compartida (como
   `ave()`), añádela a la lista `aux` de `_clave()`; una función nueva en el nivel
   superior del fichero cambia el "código común" y obliga a regenerar todos los
   modelos (1–2 min; no es grave, pero evítalo si no hace falta). Registrar el
   animal en `MODELOS` no invalida a los demás.

### 4. Generar
```bash
python3 tools/build_model.py <id> [<id>...]
```
Imprime los triángulos por pieza: `cabeza 300+104` = malla principal + casco del
contorno; en `patas` la cifra es **por copia** (el total es × nº de patas). Compáralo con el presupuesto (torso 500, cabeza 300, patas 400 en total
entre copias, cola 180, extra 150 o 100 por lado si es par). Las formas SDF se
mallan con una densidad uniforme según su área (las piezas pequeñas y lisas
quedan baratas) y nunca pasan del presupuesto; las mallas explícitas (tubos,
`L`, `E`, `B`, ojos) cuentan tal cual y restan de lo que queda para lo SDF. Excepciones de Python
aquí suelen ser una región de `Capa` mal construida o una lista de puntos vacía.

### 5. Medir y mirar (cada vuelta)
```bash
python3 .claude/skills/modelar-bestia/scripts/perfil.py <id> --junta
tools/visor.sh -o /ruta/scratchpad/v<N>.png -g 360 -c 4 <id>@0 <id>@-0.7 <id>@-1.57 <id>@1.57
```
`--junta` compara torso con cabeza y con cola en sus anclajes: si una pieza que
continúa el cuerpo sobresale, hay escalón (con cuellos que suben puede ser
normal). La hoja da perfil, 3/4, frente y detrás en una sola imagen: lo que oculta
un ángulo lo enseña otro (orejas que atraviesan la cabeza, patas que salen del
vientre, aletas al revés). Usa `Read` sobre el PNG. Una pose animada (`-t 1.3`)
basta en la última vuelta. **La cara se revisa siempre aparte**, con `-p` (primer plano de
la cabeza): `tools/visor.sh -p -g 400 -c 3 <id>@0 <id>@-0.75 <id>@-1.45`. Para otros detalles
acerca con `-z 2` (o 3) en vez de recortar imágenes. Ver "Ritmo" arriba: ~3 vueltas.
Si tienes referencia, el visor a `-r 0` (perfil) se superpone con la silueta que
da `tools/referencia.py --silueta` para cotejar proporciones.

Si una mancha o color no sale donde esperas, vuelca el atlas de textura:
```bash
python3 .claude/skills/modelar-bestia/scripts/ver_atlas.py <id> /ruta/atlas.png
```

### 6. Probarlo como donante de fusiones (una vez, al final)
Las piezas se reutilizan en otros cuerpos. Renderiza fusiones con donantes de
**otro tipo de cuerpo** (formato `cab,tor,pat,col,ext` = ids por ranura, 0 = vacía):
```bash
tools/visor.sh -o /ruta/fus.png -g 360 -c 4 -r -0.6 \
  <id>,20,<id>,<id>,<id>   20,<id>,20,20,20   <id>,19,2,<id>,<id>   3,<id>,13,4,<id>
```
Comprueba que su cabeza queda bien sobre otro torso (el cuello arranca en
`ANCLA_CABEZA`), que su torso acepta patas ajenas (caderas razonables) y que su
extra cae en un sitio creíble. Si algo flota o se hunde, el problema suele estar
en las `anclas` (ver `references/dsl.md`).

### 7. Tests (una vez, al final)
```bash
bash tools/test.sh          # (= cmake --build build --target test, sin necesitar build/)
```
`test_montaje` valida todos los modelos del bestiario: tamaño ≤ 128 KB, secciones alineadas,
triángulos orientados hacia fuera, cola presente sólo si el CSV la tiene, y el
**presupuesto global** (2 animales ≤ 5.000 tris, peor fusión posible ≤ 3.000). Si
falla el presupuesto, recorta la pieza más cara (menos mallas explícitas, menos
`seg/anillos`, menos detalles explícitos).

### 8. Verificar en PPSSPP
El visor imita la PSP pero no es la PSP. Antes de dar por bueno el modelo:
```bash
cmake --build build
.claude/skills/modelar-bestia/scripts/captura_ppsspp.sh /ruta/bestia_psp.png \
  'scene_enter(SCENE_BESTIARIO); f.pressed = PSP_CTRL_RIGHT; for (int i = 0; i < ID_MENOS_1; i++) scene_update(&f, 0);'
```
El segundo argumento es C que sustituye temporalmente al arranque en el título
(la variable `WgInput f` ya existe); el script restaura `src/main.c` y vuelve a
desplegar el EBOOT normal al terminar, pase lo que pase. Para el bestiario, pulsa
DERECHA `id - 1` veces; los animales pequeños (`tamano` S) salen diminutos, así
que acerca la cámara manteniendo ARRIBA: añade
`f.pressed = 0; f.buttons = PSP_CTRL_UP; for (int i = 0; i < 60; i++) scene_update(&f, 0.02f);`. Para una fusión, entra en `SCENE_LAB`, mueve los donantes
y envía `PSP_CTRL_START` (ver el ejemplo en el propio script). Lee el PNG.

### 9. Cerrar
- Actualiza la lista de bestias modeladas a mano en `PLAN.md` y en la sección
  "Modelos 3D" de `CLAUDE.md` (ids).
- Resume al usuario qué bestias quedaron, cuántos triángulos usan y dónde están
  las capturas (rutas completas). No hagas commit salvo que lo pida.

## Lo que más falla (y por qué)
- **La cara no convence**: casi siempre es la forma del hocico o falta de triángulos, no
  la pintura. Ver "La cara" en `references/realismo.md` y `foco` en `references/dsl.md` §9.
- **Parches de bordes rectos o un color que no toca**: cartas de textura compartidas; ver
  "Cartas compartidas" en `references/dsl.md` §6.
- **La pata no va en coordenadas absolutas.** `pata` es UNA pata en local
  (origen = cadera, +Z hacia fuera, -Y hacia el suelo); el montaje la replica y la
  refleja. Si la modelas en su sitio del cuerpo, aparece desplazada.
- **El extra de par se modela sólo en +Z**, relativo a su anclaje real; el
  reflejo lo pone el montaje (`extra_modo="lado+par"`, `"cabeza+par"`...).
- **La primera forma SDF de una pieza va con `suave=0`**; las siguientes, con un
  `suave` de 0,05-0,25 para fundirse. Un `suave` grande engorda la unión.
- **La pintura actúa sobre la pieza en la que se declara**: superficies SDF y
  mallas explícitas de tamaño ≥ 0,06 (aletas, patas, colas, orejas); los
  detalles más pequeños (dientes, uñas, narices) se quedan con su color plano.
  La pieza `patas` se pinta en sus coordenadas locales.
- **Cabeza y torso son piezas separadas** (para poder intercambiarlas): haz que
  el cuello/cabeza se solape con el torso alrededor de `ANCLA_CABEZA`. En
  animales sin cuello (peces, cetáceos, topos) la base de la cabeza debe tener
  **la misma sección** que el torso en ese punto o se ve un escalón: mídela con
  `python3 .claude/skills/modelar-bestia/scripts/perfil.py <id> --junta`.
- **Animación**: la cola se mueve de lado (bien para peces y cuadrúpedos; los
  cetáceos la moverían arriba y abajo: está en `src/core/montaje.c`, fuera del
  alcance del modelado). La misma pata se replica delante y detrás.
- **Tiempo de generación**: una pieza con `Lamina` fina junto a formas grandes
  (p. ej. aletas pélvicas dentro del torso) afina la rejilla de toda la pieza y
  puede tardar ~30 s por modelo; pon las láminas en piezas pequeñas cuando puedas.
- **Ojos**: `ojos(c, r, iris, pupila, dir)` con `c` en el lado +Z y casi en la
  superficie de la cabeza (medio hundidos); `dir` orienta la mirada (por defecto
  al costado). Fuera de la superficie flotan; muy dentro desaparecen.
- **Nada que delate polígonos**: aletas, orejas, alas y membranas con `Lamina`
  (SDF, contorno curvo, canto redondeado), no con `L`; patas, colas, cuellos,
  dedos y segmentos con `cadena(...)` (conos SDF fundidos), no con `tubo`/`C`;
  pezuñas, uñas y garras con `Elip`/`Cono` SDF, no con `B`. Dientes, narinas,
  boca, branquias: **pintados**. Las mallas explícitas quedan para lo muy fino
  y numeroso (8 patas de 40 tris, antenas) o casi invisible. Ver
  `references/realismo.md`, §6.
- **Uniones con el cuerpo** (cola de cetáceo, cuello): si la cadena empieza
  más gruesa que el cuerpo en ese punto, aparece un "collar". Empiézala dentro
  del cuerpo y con un radio algo menor.
- **Láminas**: puntos en orden alrededor del contorno; el polígono debe verse
  "en estrella" desde su centroide (se triangula en abanico desde ahí).
