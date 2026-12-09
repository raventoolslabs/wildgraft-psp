# Referencias externas (modelos 3D o fotos)

Cuando el usuario aporta un **modelo 3D** o **fotos** de un animal, se usan para
**medir** (proporciones, secciones, silueta) y **sacar colores**, y luego se
reconstruye con el DSL del proyecto. **No se importa la malla**: una malla entera
no se puede trocear en las 5 piezas intercambiables que necesitan las fusiones
(cabeza de uno sobre torso de otro), chocaría de estilo con el resto del
bestiario y no respetaría los presupuestos. La referencia es una regla, no un
molde (ver PLAN.md §5).

> **Qué sobrevive a la PSP.** El render es 480×272, la criatura ~150 px de alto,
> con 2 luces Gouraud y textura T8 de 256 colores, **sin normal mapping**. Casi
> todo el detalle de un asset de sobremesa (escamas de un normal map, 3.000+
> polígonos, texturas 2K) se pierde. De una referencia solo aprovechas lo que se
> lee a ese tamaño: **silueta, proporciones, pose, 3 valores de color y los
> rasgos-firma**. No persigas lo demás.

## Modo híbrido (lo normal)

No hace falta un modelo 3D por bestia. Para la mayoría de animales, **unas buenas
fotos ortográficas** (lado, arriba, frente) + la bestia a copiar de
`planes_corporales.md` bastan: así se hicieron las 14 a mano. Reserva el modelo 3D
para cuando de verdad aporte:
- cuerpos raros o poco familiares que no aciertas a ojo (insectos exóticos,
  fauna abisal, reptiles extraños);
- animales cuya identidad es la silueta/proporción y es fácil equivocarse;
- recortar iteración (menos vueltas de "pruebo → miro → corrijo").

## Preparar un modelo 3D de referencia

- **Formato:** OBJ (+ texturas PNG) **o glTF 2.0 (`.glb`/`.gltf`)**. `tools/referencia.py`
  lee ambos con Python puro + ffmpeg: en GLB aplica las transformaciones de nodos
  y extrae la BaseColor embebida solo. Evita FBX/`.blend` (necesitan Blender/assimp).
- **Dónde:** `input/3d/<nombre>/` (ignorado por git; son pesados). Un `.glb`
  autocontenido vale solo; en OBJ pon al lado las texturas (al menos
  `*BaseColor*.png`); en `.gltf` deja el `.bin` y las imágenes en la misma carpeta.
- **Pose/preparación:** da igual que venga en cualquier pose; la herramienta mide
  proporciones y paleta igualmente. Licencia propia o CC0/CC-BY, nada de
  franquicias.

## `tools/referencia.py`

```bash
python3 tools/referencia.py input/3d/<nombre> [--ejes a,b,c] [--n 16] \
        [--eje x|y] [--colores 8] [--silueta salida.png]
```

Imprime, **en unidades de longitud total del cuerpo = 1.0** (como los comentarios
de nuestras bestias: "radio ≈ 1/35 del largo", "cabeza ≈ 1/13"):
- **Mapeo de ejes**: lo deduce por extensión (eje más largo → longitud X; de los
  otros, el mayor → arriba Y). Si lo acierta, perfecto; si no, fíjalo con
  `--ejes` (p. ej. la cobra sale bien con el deducido `z,y,x`). Cada componente ∈
  `{x,y,z,-x,-y,-z}`: `a`→nuestro X (longitud), `b`→Y (arriba), `c`→Z (costado).
- **Proporciones** del cuerpo (largo/alto/ancho) y **centro/diámetro de los
  ojos** (el grupo "eyes" se separa solo).
- **Secciones** por estación: mismo formato que `scripts/perfil.py` para nuestros
  modelos (min/max del eje transversal, semiancho en Z, y la deriva del
  centroide), así se comparan columna a columna.
- **Paleta de la piel**: muestrea la BaseColor **solo en las UV del cuerpo** (no
  el fondo del atlas) y la reduce con el `cuantizar()` del proyecto. Da hex
  listos para pegar, con peso y luminancia.
- `--silueta`: PNG de la silueta de perfil (plano X-Y), para superponer con el
  visor a `-r 0`.

### Cómo leer la salida (y sus límites)

- Un aviso **"¡vértices sueltos!"** en un eje = hay geometría dispersa (un vértice
  perdido, un hueso); la escala usa min/max robustos pero confírmalo.
- **Cuerpos curvados/enroscados** (serpientes, colas en espiral): las secciones
  por eje global **solo son fiables en tramos rectos**. Si el centroide en Z
  (`c_z`) va de un lado a otro y el `lado` se infla, la losa está cortando el
  cuerpo en varios sitios: fíate entonces de las **proporciones globales**, la
  **paleta**, los **ojos** y la **silueta**, no de los radios por estación.
- La "longitud = 1.0" es la **huella** (caja envolvente), no el largo real del
  cuerpo estirado. En un animal enroscado no es comparable 1:1 con el "largo
  total" de nuestros comentarios; úsala para proporciones relativas, no absolutas.
- La paleta sale de un albedo PBR pensado para iluminarse: puede ser **más oscura
  o más saturada** de lo que conviene a 150 px. Es una medida, no un mandato:
  ajústala al leerse en el visor.

## Flujo con referencia (encaja en el paso 2 de SKILL.md)

1. `python3 tools/referencia.py input/3d/<nombre> --silueta /ruta/ref.png`.
2. Si ya existe nuestro modelo, compara con `perfil.py <id> --eje x` (mismas
   columnas) y nuestra paleta; si es nuevo, usa las proporciones/paleta como
   punto de partida y copia el plan corporal más cercano.
3. Diseña y escribe la función (pasos 2-3 de SKILL.md). Toma de la referencia
   **solo lo que mejore y se lea** a 150 px; la pose y la paleta final son
   decisiones de diseño (una referencia demasiado oscura o en pose relajada no
   obliga a nada).
4. Superpón la silueta de la referencia con el visor a `-r 0` para cotejar
   proporciones.

## Ejemplo: cobra (piloto)

`input/3d/cobra` (asset OBJ + PBR). La herramienta confirmó: cuerpo muy fino,
tercio delantero que se alza ~0,30 de la longitud, ojo ≈ 0,026 de la longitud
sobre el frente de la cabeza. **Lecciones**: (1) su detalle de escamas vive en un
normal map que la PSP no muestra; (2) su BaseColor es muy oscura (serpiente
melánica), peor a 150 px que nuestro oliva/crema de `cobra_real`; (3) está casi
tendida, no en la pose de amenaza que elegimos. Resultado: `cobra_real` (id 54) ya
estaba en su techo de PSP y **no se cambió**; la referencia sirvió para validar la
herramienta y calibrar expectativas. El valor de este flujo está sobre todo en las
bestias que aún son maniquí procedural.
