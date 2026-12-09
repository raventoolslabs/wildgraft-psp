#!/usr/bin/env python3
"""referencia.py — Lee un modelo 3D de referencia (OBJ o glTF/GLB + texturas) y lo
MIDE para reconstruirlo en el DSL del proyecto (NO lo importa: ver PLAN.md §5).
Saca las proporciones/secciones del cuerpo y la paleta de color de la textura, en
las mismas magnitudes que `.claude/skills/modelar-bestia/scripts/perfil.py` imprime
para nuestros modelos, de modo que referencia y modelo del juego se comparen
columna a columna. Python puro + ffmpeg, sin dependencias nuevas.

Uso (desde la raíz del repo):
  referencia.py <carpeta-o-fichero> [opciones]
      <carpeta-o-fichero>: una carpeta tipo `input/3d/<nombre>/` (busca dentro, por
      orden, .glb/.gltf/.obj y las texturas) o la ruta directa a un .glb/.gltf/.obj.
      En GLB la BaseColor embebida se extrae sola; en OBJ se busca `*BaseColor*.png`.

Opciones:
  --ejes a,b,c   Mapea los ejes de la referencia a los nuestros (+X delante,
                 +Y arriba, +Z costado). Cada uno ∈ {x,y,z,-x,-y,-z}: a=nuestro X
                 (longitud), b=nuestro Y (arriba), c=nuestro Z (costado). Para la
                 cobra: `--ejes z,y,x`. Por defecto se deduce por extensión
                 (el eje más largo = longitud; de los otros dos, el mayor = arriba).
  --n N          Número de estaciones de la sección (por defecto 16).
  --eje x|y      Eje que se barre para las secciones (por defecto x = longitud).
  --colores K    Nº de colores dominantes a extraer de la BaseColor (por defecto 6).
  --sin-ojos     No excluye el grupo de ojos del cuerpo (por defecto se excluye).
  --silueta OUT  Escribe un PNG con la silueta de perfil (plano X-Y), para
                 superponer con el visor a `-r 0`.

Las medidas van en unidades de LONGITUD TOTAL del cuerpo (= 1.0), igual que los
comentarios de nuestras bestias ("radio ≈ 1/35 del largo", "cabeza ≈ 1/13").
"""
import sys
import math
import json
import struct
import base64
import tempfile
import subprocess
from pathlib import Path

# El repo es el directorio actual si lo parece; si no, el de la skill.
raiz = Path.cwd() if (Path.cwd() / "tools" / "modelado.py").exists() else Path(__file__).resolve().parent.parent
sys.path.insert(0, str(raiz / "tools"))
import modelado as M            # noqa: E402  (cuantizar, color, longitud...)


# --------------------------------------------------------------------------
# Parseo del OBJ
# --------------------------------------------------------------------------

def leer_obj(path):
    """Devuelve (vertices, uvs, caras_cuerpo, caras_ojos, uv_cuerpo). Las caras son
    triples de índices 0-based a `vertices` (quads/ngons triangulados en abanico);
    `uv_cuerpo` son los triples de índices a `uvs` paralelos a `caras_cuerpo`. El
    grupo/material cuyo nombre contiene 'eye'/'Eyes' va a caras_ojos."""
    verts, uvs = [], []
    cuerpo, ojos, uv_cuerpo = [], [], []
    es_ojo = False
    with open(path) as f:
        for ln in f:
            if ln.startswith("v "):
                _, x, y, z = ln.split()[:4]
                verts.append((float(x), float(y), float(z)))
            elif ln.startswith("vt "):
                p = ln.split()
                uvs.append((float(p[1]), float(p[2])))
            elif ln.startswith(("g ", "o ", "usemtl ")):
                nombre = ln.split(None, 1)[1].strip().lower() if " " in ln else ""
                if "eye" in nombre or "ojo" in nombre:
                    es_ojo = True
                elif ln.startswith(("g ", "o ")):
                    es_ojo = False            # un grupo nuevo no-ojo reinicia
            elif ln.startswith("f "):
                vi, ti = [], []
                for tok in ln.split()[1:]:
                    campos = tok.split("/")
                    v = int(campos[0])
                    vi.append(v - 1 if v > 0 else len(verts) + v)
                    if len(campos) > 1 and campos[1]:
                        t = int(campos[1])
                        ti.append(t - 1 if t > 0 else len(uvs) + t)
                    else:
                        ti.append(None)
                for i in range(1, len(vi) - 1):          # abanico
                    if es_ojo:
                        ojos.append((vi[0], vi[i], vi[i + 1]))
                    else:
                        cuerpo.append((vi[0], vi[i], vi[i + 1]))
                        uv_cuerpo.append((ti[0], ti[i], ti[i + 1]))
    return verts, uvs, cuerpo, ojos, uv_cuerpo


# --------------------------------------------------------------------------
# Parseo de glTF 2.0 (.glb binario o .gltf de texto), Python puro
# --------------------------------------------------------------------------

_GLTF_FMT = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}
_GLTF_SZ = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
_GLTF_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
_NORM = {5121: 255.0, 5123: 65535.0, 5120: 127.0, 5122: 32767.0}


def _ident():
    return [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1]


def _mat_mul(a, b):                                   # 4×4 fila-mayor
    return [sum(a[r * 4 + k] * b[k * 4 + c] for k in range(4))
            for r in range(4) for c in range(4)]


def _mat_nodo(node):
    if "matrix" in node:                              # glTF da columna-mayor
        m = node["matrix"]
        return [m[c * 4 + r] for r in range(4) for c in range(4)]
    t = node.get("translation", [0, 0, 0])
    q = node.get("rotation", [0, 0, 0, 1])
    s = node.get("scale", [1, 1, 1])
    x, y, z, w = q
    rot = [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w), 0,
           2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w), 0,
           2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y), 0,
           0, 0, 0, 1]
    esc = [s[0], 0, 0, 0, 0, s[1], 0, 0, 0, 0, s[2], 0, 0, 0, 0, 1]
    tras = [1, 0, 0, t[0], 0, 1, 0, t[1], 0, 0, 1, t[2], 0, 0, 0, 1]
    return _mat_mul(tras, _mat_mul(rot, esc))


def _xform(m, p):
    x, y, z = p
    return (m[0] * x + m[1] * y + m[2] * z + m[3],
            m[4] * x + m[5] * y + m[6] * z + m[7],
            m[8] * x + m[9] * y + m[10] * z + m[11])


def _gltf_binario(path):
    """Devuelve (json, bin). .glb trae un chunk JSON y uno BIN; .gltf es JSON
    suelto (buffers por uri)."""
    data = path.read_bytes()
    if data[:4] == b"glTF":                           # .glb
        _, _, total = struct.unpack_from("<III", data, 0)
        off, js, binario = 12, None, b""
        while off < total:
            clen, ctype = struct.unpack_from("<II", data, off)
            off += 8
            trozo = data[off:off + clen]
            off += clen
            if ctype == 0x4E4F534A:
                js = json.loads(trozo.decode("utf-8"))
            elif ctype == 0x004E4942:
                binario = trozo
        return js, binario
    return json.loads(data.decode("utf-8")), b""      # .gltf


def _buffers(g, glb_bin, carpeta):
    out = []
    for b in g.get("buffers", []):
        uri = b.get("uri")
        if uri is None:
            out.append(glb_bin)
        elif uri.startswith("data:"):
            out.append(base64.b64decode(uri.split(",", 1)[1]))
        else:
            out.append((carpeta / uri).read_bytes())
    return out


def _accesor(g, bufs, idx):
    acc = g["accessors"][idx]
    bv = g["bufferViews"][acc["bufferView"]]
    buf = bufs[bv["buffer"]]
    comp, tipo = acc["componentType"], acc["type"]
    nc, sz = _GLTF_NC[tipo], _GLTF_SZ[comp]
    fmt = _GLTF_FMT[comp]
    base = bv.get("byteOffset", 0) + acc.get("byteOffset", 0)
    stride = bv.get("byteStride") or (nc * sz)
    norm = _NORM.get(comp) if acc.get("normalized") else None
    out = []
    for i in range(acc["count"]):
        v = struct.unpack_from("<" + fmt * nc, buf, base + i * stride)
        if norm:
            v = tuple(c / norm for c in v)
        out.append(v if nc > 1 else v[0])
    return out


def _imagen_base(g, bufs, mat_idx, carpeta):
    """Extrae la BaseColor del material a un PNG/JPG temporal (o la ruta externa);
    ffmpeg lee ambos. None si el material no tiene baseColorTexture."""
    if mat_idx is None or mat_idx < 0:
        return None
    mat = g.get("materials", [])[mat_idx] if mat_idx < len(g.get("materials", [])) else {}
    tex = mat.get("pbrMetallicRoughness", {}).get("baseColorTexture")
    if not tex:
        return None
    img = g["images"][g["textures"][tex["index"]]["source"]]
    if "uri" in img and not img["uri"].startswith("data:"):
        return str(carpeta / img["uri"])
    if "uri" in img:
        datos = base64.b64decode(img["uri"].split(",", 1)[1])
        ext = ".png"
    else:
        bv = g["bufferViews"][img["bufferView"]]
        off = bv.get("byteOffset", 0)
        datos = bufs[bv["buffer"]][off:off + bv["byteLength"]]
        ext = ".jpg" if "jpeg" in img.get("mimeType", "") else ".png"
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=ext)
    tmp.write(datos)
    tmp.close()
    return tmp.name


def leer_glb(path):
    """Mismo contrato que leer_obj + la ruta de la BaseColor del cuerpo:
    (vertices, uvs, caras_cuerpo, caras_ojos, uv_cuerpo, base_png). Aplica las
    transformaciones de nodos y separa por material cuyo nombre lleva 'eye'/'ojo'."""
    from collections import Counter
    carpeta = path.parent
    g, glb_bin = _gltf_binario(path)
    bufs = _buffers(g, glb_bin, carpeta)
    nodes = g.get("nodes", [])
    mats = g.get("materials", [])

    # Matriz de mundo por nodo (recorriendo la escena); identidad si no hay escena.
    mundo = {}

    def visita(i, m):
        wm = _mat_mul(m, _mat_nodo(nodes[i]))
        mundo[i] = wm
        for ch in nodes[i].get("children", []):
            visita(ch, wm)

    escenas = g.get("scenes", [])
    if escenas:
        for raiz in escenas[g.get("scene", 0)].get("nodes", []):
            visita(raiz, _ident())
    else:
        for i in range(len(nodes)):
            mundo[i] = _ident()

    verts, uvs, cuerpo, ojos, uv_cuerpo = [], [], [], [], []
    caras_por_mat = Counter()
    for i, wm in mundo.items():
        node = nodes[i]
        if "mesh" not in node:
            continue
        for prim in g["meshes"][node["mesh"]].get("primitives", []):
            attr = prim.get("attributes", {})
            if "POSITION" not in attr:
                continue
            pos = _accesor(g, bufs, attr["POSITION"])
            uv = _accesor(g, bufs, attr["TEXCOORD_0"]) if "TEXCOORD_0" in attr else [(0.0, 0.0)] * len(pos)
            bv = len(verts)
            for p in pos:
                verts.append(_xform(wm, p))
            for t in uv:
                uvs.append((t[0], t[1]))
            idx = _accesor(g, bufs, prim["indices"]) if "indices" in prim else list(range(len(pos)))
            mat_idx = prim.get("material", -1)
            nombre = (mats[mat_idx]["name"] if 0 <= mat_idx < len(mats) and "name" in mats[mat_idx] else "").lower()
            es_ojo = "eye" in nombre or "ojo" in nombre
            for k in range(0, len(idx) - 2, 3):
                a, b, c = bv + idx[k], bv + idx[k + 1], bv + idx[k + 2]
                if es_ojo:
                    ojos.append((a, b, c))
                else:
                    cuerpo.append((a, b, c))
                    uv_cuerpo.append((a, b, c))     # en glTF el índice de UV == el de posición
                    caras_por_mat[mat_idx] += 1

    # Material del cuerpo con más caras -> su BaseColor para la paleta.
    base = None
    if caras_por_mat:
        base = _imagen_base(g, bufs, caras_por_mat.most_common(1)[0][0], carpeta)
    return verts, uvs, cuerpo, ojos, uv_cuerpo, base


# --------------------------------------------------------------------------
# Normalización de ejes y escala
# --------------------------------------------------------------------------

EJE_IDX = {"x": 0, "y": 1, "z": 2}


def rango_robusto(vals):
    """(min, max) descartando el 1% de cada extremo: evita que un vértice suelto
    descoloque la escala."""
    s = sorted(vals)
    n = len(s)
    return s[max(0, int(0.01 * n))], s[min(n - 1, int(0.99 * n))]


def deducir_ejes(verts):
    """Deduce el mapeo por extensión robusta: el eje más largo -> longitud (X);
    de los otros dos, el mayor -> arriba (Y), el menor -> costado (Z)."""
    rangos = []
    for k in range(3):
        lo, hi = rango_robusto([v[k] for v in verts])
        rangos.append((hi - lo, k))
    rangos.sort(reverse=True)
    largo, arriba, costado = rangos[0][1], rangos[1][1], rangos[2][1]
    return ["xyz"[largo], "xyz"[arriba], "xyz"[costado]]


def aplicar_ejes(verts, ejes):
    """Remapea a nuestra convención. `ejes` = [a, b, c] con posible signo, donde
    a->X(longitud), b->Y(arriba), c->Z(costado)."""
    def comp(v, spec):
        s = -1.0 if spec.startswith("-") else 1.0
        return s * v[EJE_IDX[spec.lstrip("-")]]
    return [(comp(v, ejes[0]), comp(v, ejes[1]), comp(v, ejes[2])) for v in verts]


def normalizar(verts):
    """Centra en X/Z (mediana), apoya min Y en 0 y escala para que la longitud
    (extensión en X) = 1.0. Devuelve (verts_norm, escala, info)."""
    xlo, xhi = min(v[0] for v in verts), max(v[0] for v in verts)
    largo = xhi - xlo
    s = 1.0 / largo if largo > 1e-9 else 1.0
    cx = (xlo + xhi) / 2
    zs = sorted(v[2] for v in verts)
    cz = zs[len(zs) // 2]
    ylo = min(v[1] for v in verts)
    out = [((v[0] - cx) * s, (v[1] - ylo) * s, (v[2] - cz) * s) for v in verts]
    return out, s


# --------------------------------------------------------------------------
# Secciones (misma salida que perfil.py: min/max en el eje transversal + semiancho)
# --------------------------------------------------------------------------

def secciones(verts, caras, eje, n):
    """Barre `eje` (0=x long., 1=y) en n estaciones y, por cada losa fina, mide
    el otro eje del plano (min..max) y el semiancho en Z, más la deriva del
    centroide (revela un cuerpo curvado: el centro se desplaza)."""
    usados = sorted({i for c in caras for i in c})
    pts = [verts[i] for i in usados]
    k = eje
    otro = 1 if eje == 0 else 0
    lo = min(p[k] for p in pts)
    hi = max(p[k] for p in pts)
    media_losa = (hi - lo) / n * 0.75
    filas = []
    for s in range(n):
        v = lo + (hi - lo) * (s + 0.5) / n
        losa = [p for p in pts if abs(p[k] - v) <= media_losa]
        if len(losa) < 3:
            filas.append((v, None))
            continue
        omin = min(p[otro] for p in losa)
        omax = max(p[otro] for p in losa)
        lado = max(abs(p[2]) for p in losa)
        c_o = sum(p[otro] for p in losa) / len(losa)
        c_z = sum(p[2] for p in losa) / len(losa)
        filas.append((v, (omin, omax, lado, c_o, c_z)))
    return filas, ("x" if eje == 0 else "y")


def imprime_secciones(filas, eje_nom):
    otro = "y" if eje_nom == "x" else "x"
    print(f"\n== Secciones del cuerpo (unidades: longitud total = 1.0; eje {eje_nom}) ==")
    print(f"  {eje_nom:>7}   {otro}_min   {otro}_max    alto    lado(z)   c_{otro}     c_z")
    for v, s in filas:
        if s is None:
            print(f"  {v:7.3f}   (vacío)")
            continue
        omin, omax, lado, co, cz = s
        print(f"  {v:7.3f}  {omin:6.3f}  {omax:6.3f}  {omax - omin:6.3f}   {lado:6.3f}  "
              f"{co:6.3f}  {cz:6.3f}")


def bbox(verts, caras=None):
    pts = verts if caras is None else [verts[i] for c in caras for i in c]
    lo = [min(p[k] for p in pts) for k in range(3)]
    hi = [max(p[k] for p in pts) for k in range(3)]
    return lo, hi


# --------------------------------------------------------------------------
# Paleta desde la BaseColor (vía ffmpeg -> raw rgb24)
# --------------------------------------------------------------------------

def leer_png_rgb(path, lado=512):
    """Decodifica un PNG a (pixeles, lado): lista plana de (r,g,b) de lado×lado,
    con ffmpeg (ya es dependencia del proyecto; robusto para cualquier PNG)."""
    cmd = ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"scale={lado}:{lado}",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    raw = subprocess.run(cmd, capture_output=True).stdout
    return [(raw[i], raw[i + 1], raw[i + 2]) for i in range(0, len(raw), 3)], lado


def paleta(path, uvs, uv_caras, k):
    """Paleta de los colores REALES de la piel: muestrea la BaseColor solo en las
    UV que usan las caras del cuerpo (así no entra el fondo negro del atlas)."""
    px, lado = leer_png_rgb(path)

    def muestra(t):
        u, v = uvs[t]
        u -= math.floor(u)
        v -= math.floor(v)
        c = min(lado - 1, int(u * lado))
        r = min(lado - 1, int((1.0 - v) * lado))     # OBJ V abajo; imagen fila 0 arriba
        return px[r * lado + c]

    usados = sorted({t for tri in uv_caras for t in tri if t is not None})
    cols = [muestra(t) for t in usados]
    if not cols:
        print("\n(sin UV en el cuerpo: no se puede muestrear la paleta)")
        return
    pal, idx = M.cuantizar(cols, k)
    cuenta = [0] * len(pal)
    for i in idx:
        cuenta[i] += 1
    orden = sorted(range(len(pal)), key=lambda i: -cuenta[i])
    print(f"\n== Paleta de la piel de {Path(path).name} ({k} colores, muestreada por UV) ==")
    print("  hex       rgb              peso   luminancia")
    for i in orden:
        r, g, b = pal[i]
        lum = 0.299 * r + 0.587 * g + 0.114 * b
        pct = 100.0 * cuenta[i] / len(idx)
        print(f"  {r:02x}{g:02x}{b:02x}    ({r:3d},{g:3d},{b:3d})   {pct:5.1f}%   {lum:5.1f}")


# --------------------------------------------------------------------------
# Silueta de perfil (plano X-Y) como PNG, para superponer con el visor a -r 0
# --------------------------------------------------------------------------

def silueta(verts, caras, out, px=256):
    lo, hi = bbox(verts, caras)
    w = hi[0] - lo[0]
    h = hi[1] - lo[1]
    esc = (px - 8) / max(w, h)
    W = max(1, int(w * esc) + 8)
    H = max(1, int(h * esc) + 8)
    buf = bytearray([24] * (W * H))                 # fondo gris oscuro

    def proj(v):
        return (int((v[0] - lo[0]) * esc) + 4, H - 1 - (int((v[1] - lo[1]) * esc) + 4))

    for a, b, c in caras:                            # rasterizado de triángulos
        p = [proj(verts[i]) for i in (a, b, c)]
        ys = [q[1] for q in p]
        y0, y1 = max(0, min(ys)), min(H - 1, max(ys))
        for y in range(y0, y1 + 1):
            xs = []
            for i in range(3):
                (xa, ya), (xb, yb) = p[i], p[(i + 1) % 3]
                if (ya <= y < yb) or (yb <= y < ya):
                    xs.append(xa + (xb - xa) * (y - ya) / (yb - ya))
            xs.sort()
            for j in range(0, len(xs) - 1, 2):
                for x in range(max(0, int(xs[j])), min(W - 1, int(xs[j + 1])) + 1):
                    buf[y * W + x] = 210
    ppm = f"P5\n{W} {H}\n255\n".encode() + bytes(buf)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe",
                    "-i", "-", str(out)], input=ppm)
    print(f"\nSilueta de perfil -> {out}  ({W}×{H})")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    entrada = Path(args.pop(0))

    def opt(nombre, defecto=None):
        if nombre in args:
            i = args.index(nombre)
            val = args[i + 1]
            del args[i:i + 2]
            return val
        return defecto

    ejes_arg = opt("--ejes")
    n = int(opt("--n", "16"))
    eje = 0 if opt("--eje", "x") == "x" else 1
    ncol = int(opt("--colores", "6"))
    sin_ojos = "--sin-ojos" in args
    out_sil = opt("--silueta")

    # Localiza el modelo (prioridad .glb, .gltf, .obj) y la BaseColor del cuerpo
    if entrada.is_dir():
        modelo = None
        for ext in (".glb", ".gltf", ".obj"):
            hit = sorted(entrada.rglob("*" + ext))
            if hit:
                modelo = hit[0]
                break
        if modelo is None:
            sys.exit(f"no hay .glb/.gltf/.obj bajo {entrada}")
    else:
        modelo = entrada

    if modelo.suffix.lower() in (".glb", ".gltf"):
        verts, uvs, cuerpo, ojos, uv_cuerpo, base = leer_glb(modelo)
    else:
        verts, uvs, cuerpo, ojos, uv_cuerpo = leer_obj(modelo)
        carpeta = modelo.parent if not entrada.is_dir() else entrada
        bases = sorted(carpeta.rglob("*BaseColor*.png")) or sorted(carpeta.rglob("*.png"))
        base = next((b for b in bases if "eye" not in b.name.lower()), bases[0] if bases else None)

    caras_cuerpo = cuerpo + (ojos if sin_ojos else [])
    print(f"Modelo: {modelo}")
    print(f"  {len(verts)} vértices, {len(cuerpo)} tris cuerpo, {len(ojos)} tris ojos")

    # Ejes y aviso de vértices sueltos
    for k, nom in enumerate("XYZ"):
        vals = [v[k] for v in verts]
        full = max(vals) - min(vals)
        rlo, rhi = rango_robusto(vals)
        rob = rhi - rlo
        aviso = "  <- ¡vértices sueltos! (rango total >> robusto)" if full > 1.3 * rob else ""
        print(f"  ref {nom}: rango total {full:10.1f}  robusto {rob:10.1f}{aviso}")

    ejes = ejes_arg.split(",") if ejes_arg else deducir_ejes(verts)
    print(f"  mapeo de ejes (ref -> nuestro X,Y,Z): {ejes}"
          + ("" if ejes_arg else "  (deducido por extensión; usa --ejes para fijarlo)"))

    verts = aplicar_ejes(verts, ejes)
    verts, _ = normalizar(verts)

    lo, hi = bbox(verts, cuerpo)
    print(f"\n== Proporciones del cuerpo (longitud = 1.0) ==")
    print(f"  largo (X) {hi[0] - lo[0]:.3f}   alto (Y) {hi[1] - lo[1]:.3f}   "
          f"ancho (Z) {hi[2] - lo[2]:.3f}")
    if ojos:
        eo = [verts[i] for c in ojos for i in c]
        clo = [min(p[k] for p in eo) for k in range(3)]
        chi = [max(p[k] for p in eo) for k in range(3)]
        print(f"  ojos: centro ({(clo[0] + chi[0]) / 2:.3f}, {(clo[1] + chi[1]) / 2:.3f}, "
              f"{(clo[2] + chi[2]) / 2:.3f})  diámetro ~{max(chi[k] - clo[k] for k in range(3)):.3f}")

    filas, eje_nom = secciones(verts, caras_cuerpo if sin_ojos else cuerpo, eje, n)
    imprime_secciones(filas, eje_nom)

    if base:
        paleta(base, uvs, uv_cuerpo, ncol)
    else:
        print("\n(sin BaseColor: pasa una carpeta con texturas o añade el PNG)")

    if out_sil:
        silueta(verts, caras_cuerpo if sin_ojos else cuerpo, out_sil)


if __name__ == "__main__":
    main()
