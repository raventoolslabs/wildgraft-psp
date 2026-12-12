"""modelado.py — Biblioteca de modelado procedural para tools/build_model.py.

Python puro (sin numpy). Dos tipos de elementos para describir una pieza:

1) FORMAS SDF (Elip, Cono, Caja): se funden entre sí con unión suave y se
   mallan juntas -> superficies orgánicas sin costuras (torso, cabeza...).
   Mallado: Surface Nets sobre una rejilla + proyección a la superficie, luego
   simplificación por error cuadrático (QEM) hasta el presupuesto de triángulos.
   Normales exactas por gradiente del SDF.
2) MALLAS EXPLÍCITAS (E, C, B, L, tubo, ojos): detalles pequeños, láminas
   (aletas, alas, orejas) y tubos (patas, colas, cuellos) con nº de triángulos
   exacto.

El color base de las formas SDF se mezcla suavemente en las uniones, y luego se
aplican CAPAS de pintura (manchas, vientre...) definidas como regiones 3D.

Convenciones: +X delante, +Y arriba, +Z costado. Colores (r, g, b) o "rrggbb".
Cada malla es (vertices, triangulos) con vertices = [(pos, normal, rgb)].
"""
import heapq
import math

# --------------------------------------------------------------------------
# Álgebra mínima
# --------------------------------------------------------------------------

def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def longitud(a): return math.sqrt(dot(a, a))
def norm(a):
    l = longitud(a)
    return (a[0] / l, a[1] / l, a[2] / l) if l > 1e-12 else (0.0, 1.0, 0.0)
def lerp(a, b, t): return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t)


def rotar(p, rot):
    """Rota p por (rx, ry, rz) grados, en ese orden."""
    if rot == (0, 0, 0):
        return p
    rx, ry, rz = (math.radians(r) for r in rot)
    x, y, z = p
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    return (x, y, z)


def rotar_inv(p, rot):
    """Inversa de rotar(p, rot)."""
    if rot == (0, 0, 0):
        return p
    rx, ry, rz = (math.radians(-r) for r in rot)
    x, y, z = p
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    return (x, y, z)


def color(c):
    if isinstance(c, str):
        c = c.lstrip("#")
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    return tuple(c)


def aclarar(rgb, f): return tuple(min(255, int(c + (255 - c) * f)) for c in color(rgb))
def oscurecer(rgb, f): return tuple(int(c * f) for c in color(rgb))
def mezclar(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

# --------------------------------------------------------------------------
# Formas SDF
# --------------------------------------------------------------------------

class Forma:
    """Base: `suave` = radio de la unión suave con las formas anteriores."""
    def __init__(self, col, suave):
        self.col = color(col)
        self.suave = suave


class Elip(Forma):
    """Elipsoide de centro c y semiejes r (rotado `rot` grados)."""
    def __init__(self, c, r, col="808080", rot=(0, 0, 0), suave=0.08):
        super().__init__(col, suave)
        self.c, self.r, self.rot = c, r, rot

    def d(self, p):
        q = rotar_inv(sub(p, self.c), self.rot)
        r = self.r
        k0 = math.sqrt((q[0] / r[0]) ** 2 + (q[1] / r[1]) ** 2 + (q[2] / r[2]) ** 2)
        k1 = math.sqrt((q[0] / (r[0] * r[0])) ** 2 + (q[1] / (r[1] * r[1])) ** 2 + (q[2] / (r[2] * r[2])) ** 2)
        if k1 < 1e-12:
            return -min(r)
        return k0 * (k0 - 1.0) / k1

    def caja(self):
        m = max(self.r)
        return sub(self.c, (m, m, m)), add(self.c, (m, m, m))


class Cono(Forma):
    """Cono redondeado de a (radio ra) a b (radio rb): cuellos, hocicos, patas."""
    def __init__(self, a, b, ra, rb, col, suave=0.06):
        super().__init__(col, suave)
        self.a, self.b, self.ra, self.rb = a, b, ra, rb
        ba = sub(b, a)
        self.ba = ba
        self.l2 = dot(ba, ba)
        self.rr = ra - rb
        self.a2 = self.l2 - self.rr * self.rr
        self.il2 = 1.0 / self.l2

    def d(self, p):
        # Inigo Quilez, sdRoundCone (dos puntos)
        pa = sub(p, self.a)
        y = dot(pa, self.ba)
        z = y - self.l2
        w = sub(mul(pa, self.l2), mul(self.ba, y))
        x2 = dot(w, w)
        y2 = y * y * self.l2
        z2 = z * z * self.l2
        rr, a2, il2 = self.rr, self.a2, self.il2
        k = math.copysign(1.0, rr) * rr * rr * x2
        if math.copysign(1.0, z) * a2 * z2 > k:
            return math.sqrt(x2 + z2) * il2 - self.rb
        if math.copysign(1.0, y) * a2 * y2 < k:
            return math.sqrt(x2 + y2) * il2 - self.ra
        return (math.sqrt(x2 * a2 * il2) + y * rr) * il2 - self.ra

    def caja(self):
        m = max(self.ra, self.rb)
        lo = tuple(min(self.a[i], self.b[i]) - m for i in range(3))
        hi = tuple(max(self.a[i], self.b[i]) + m for i in range(3))
        return lo, hi


class Caja(Forma):
    """Caja redondeada de centro c, semiejes h y radio de borde `radio`."""
    def __init__(self, c, h, col, rot=(0, 0, 0), radio=0.03, suave=0.05):
        super().__init__(col, suave)
        self.c, self.h, self.rot, self.radio = c, h, rot, radio

    def d(self, p):
        q = rotar_inv(sub(p, self.c), self.rot)
        r = self.radio
        qq = (abs(q[0]) - self.h[0] + r, abs(q[1]) - self.h[1] + r, abs(q[2]) - self.h[2] + r)
        fuera = math.sqrt(sum(max(v, 0.0) ** 2 for v in qq))
        return fuera + min(max(qq), 0.0) - r

    def caja(self):
        m = math.sqrt(sum(v * v for v in self.h))
        return sub(self.c, (m, m, m)), add(self.c, (m, m, m))


def _chaikin(pts, agudos, iteraciones=2):
    """Suaviza un polígono cerrado 2D (corte de esquinas) manteniendo las
    esquinas marcadas como agudas."""
    for _ in range(iteraciones):
        n = len(pts)
        out, ag = [], []
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if agudos[i]:
                out.append(a); ag.append(True)
            out.append((a[0] * 0.75 + b[0] * 0.25, a[1] * 0.75 + b[1] * 0.25)); ag.append(False)
            out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75)); ag.append(False)
        pts, agudos = out, ag
    return pts


class Lamina(Forma):
    """Lámina orgánica (aletas, orejas, alas, membranas): contorno = polígono
    `pts` (3D, aproximadamente coplanar, en orden) SUAVIZADO, salvo los índices
    de `agudos` (puntas). Sección en lente: `grosor` en el centro, más fina
    hacia el borde (`borde` = fracción del grosor en el canto), canto
    redondeado. `curva` abomba el centro a lo largo de la normal. Es SDF: se
    funde con las demás formas de su pieza (`suave`) y se simplifica igual."""
    def __init__(self, pts, grosor, col, agudos=(), curva=0.0, borde=0.45, suave=0.04):
        super().__init__(col, suave)
        m = len(pts)
        n = (0.0, 0.0, 0.0)
        for i in range(m):
            p, q = pts[i], pts[(i + 1) % m]
            n = add(n, ((p[1] - q[1]) * (p[2] + q[2]), (p[2] - q[2]) * (p[0] + q[0]), (p[0] - q[0]) * (p[1] + q[1])))
        self.n = norm(n)
        self.o = mul(sum_pts(pts), 1.0 / m)
        ref = (1.0, 0.0, 0.0) if abs(self.n[0]) < 0.9 else (0.0, 1.0, 0.0)
        self.u = norm(sub(ref, mul(self.n, dot(ref, self.n))))
        self.v = cross(self.n, self.u)
        p2 = [(dot(sub(p, self.o), self.u), dot(sub(p, self.o), self.v)) for p in pts]
        ag = [i in agudos for i in range(m)]
        self.poli = _chaikin(p2, ag)
        self.r_ext = max(math.hypot(x, y) for x, y in self.poli) or 1.0
        self.h = grosor / 2.0
        self.r = max(1e-4, self.h * borde)              # radio del canto
        self.ancho = 0.35 * self.r_ext                  # transición canto -> centro
        self.curva = curva
        self.pts3 = pts

    def _d2(self, x, y):
        """Distancia con signo al polígono 2D (negativa dentro)."""
        poli = self.poli
        n = len(poli)
        dmin = 1e30
        dentro = False
        for i in range(n):
            ax, ay = poli[i]
            bx, by = poli[(i + 1) % n]
            ex, ey = bx - ax, by - ay
            wx, wy = x - ax, y - ay
            l2 = ex * ex + ey * ey
            t = 0.0 if l2 < 1e-18 else max(0.0, min(1.0, (wx * ex + wy * ey) / l2))
            dx, dy = wx - ex * t, wy - ey * t
            d = dx * dx + dy * dy
            if d < dmin:
                dmin = d
            if (ay > y) != (by > y) and x < ax + (y - ay) * ex / (ey if ey else 1e-18):
                dentro = not dentro
        d = math.sqrt(dmin)
        return -d if dentro else d

    def d(self, p):
        q = sub(p, self.o)
        x, y, z = dot(q, self.u), dot(q, self.v), dot(q, self.n)
        if self.curva:
            z -= self.curva * max(0.0, 1.0 - (x * x + y * y) / (self.r_ext * self.r_ext))
        s = self._d2(x, y)
        t = 0.0 if s >= 0 else min(1.0, -s / self.ancho)
        t = t * t * (3 - 2 * t)
        h = self.r + (self.h - self.r) * t                # semigrosor local (lente)
        r = self.r
        wx, wy = s + r, abs(z) - h + r
        return min(max(wx, wy), 0.0) + math.hypot(max(wx, 0.0), max(wy, 0.0)) - r

    def caja(self):
        lo = [min(p[k] for p in self.pts3) - self.h - abs(self.curva) for k in range(3)]
        hi = [max(p[k] for p in self.pts3) + self.h + abs(self.curva) for k in range(3)]
        return tuple(lo), tuple(hi)

    def celda_max(self):
        """La rejilla debe ser más fina que el canto para no abrir agujeros."""
        return 0.7 * self.r   # < grosor del canto también en diagonal (lámina inclinada)


def elip_entre(a, b, ancho, alto, col, suave=0.06):
    """Elipsoide SDF cuyo eje largo va de `a` a `b` (segmentos de artrópodo,
    falanges, manos, picos): semiejes = (|ab|/2, alto, ancho)."""
    d = sub(b, a)
    l = longitud(d)
    d = mul(d, 1.0 / l)
    ry = math.degrees(math.asin(max(-1.0, min(1.0, -d[2]))))
    rz = math.degrees(math.atan2(d[1], d[0]))
    return Elip(mul(add(a, b), 0.5), (l / 2, alto, ancho), col, rot=(0, ry, rz), suave=suave)


def cadena(puntos, radios, col, suave=0.05):
    """Cadena de conos SDF fundidos a lo largo de `puntos` (radio por punto):
    patas, colas, cuellos, tentáculos, segmentos. Sin facetas ni juntas duras:
    se malla junto al resto de formas SDF de la pieza."""
    out = []
    for i in range(len(puntos) - 1):
        out.append(Cono(puntos[i], puntos[i + 1], radios[i], radios[i + 1], col,
                        suave=suave if i else 0.0))
    return out


def smin(a, b, k):
    if k <= 0:
        return min(a, b)
    h = max(k - abs(a - b), 0.0) / k
    return min(a, b) - h * h * k * 0.25


def sdf(formas, p):
    d = formas[0].d(p)
    for f in formas[1:]:
        d = smin(d, f.d(p), f.suave)
    return d


def gradiente(formas, p, e=1e-3):
    return norm((sdf(formas, (p[0] + e, p[1], p[2])) - sdf(formas, (p[0] - e, p[1], p[2])),
                 sdf(formas, (p[0], p[1] + e, p[2])) - sdf(formas, (p[0], p[1] - e, p[2])),
                 sdf(formas, (p[0], p[1], p[2] + e)) - sdf(formas, (p[0], p[1], p[2] - e))))


def proyectar(formas, p, pasos=3):
    """Lleva p a la superficie (Newton sobre el SDF)."""
    for _ in range(pasos):
        d = sdf(formas, p)
        if abs(d) < 1e-5:
            break
        p = sub(p, mul(gradiente(formas, p), d))
    return p


def color_formas(formas, p, ancho=0.04):
    """Color base: mezcla de las formas según su cercanía (suave en las uniones)."""
    pesos, acc = 0.0, [0.0, 0.0, 0.0]
    for f in formas:
        w = math.exp(-max(f.d(p), 0.0) / ancho)
        pesos += w
        for i in range(3):
            acc[i] += f.col[i] * w
    return tuple(int(v / pesos) for v in acc)

# --------------------------------------------------------------------------
# Pintura: capas de color sobre regiones 3D
# --------------------------------------------------------------------------

class Capa:
    """Pinta `col` dentro de `region` (una Forma SDF: negativa dentro), con un
    borde difuminado de ancho `borde`. `fuerza` = opacidad máxima."""
    def __init__(self, region, col, borde=0.04, fuerza=1.0):
        self.region, self.col, self.borde, self.fuerza = region, color(col), borde, fuerza

    def aplicar(self, p, rgb):
        d = self.region.d(p)
        t = min(1.0, max(0.0, 0.5 - d / max(self.borde, 1e-6))) * self.fuerza
        return mezclar(rgb, self.col, t) if t > 0 else rgb


class Plano:
    """Región semiespacio: dentro si dot(p - punto, normal) < 0 (p. ej. vientre)."""
    def __init__(self, punto, normal):
        self.p0, self.n = punto, norm(normal)

    def d(self, p):
        return dot(sub(p, self.p0), self.n)


def _hash3(i, j, k):
    h = (i * 73856093) ^ (j * 19349663) ^ (k * 83492791)
    h = (h ^ (h >> 13)) * 1274126177
    return ((h ^ (h >> 16)) & 0xFFFF) / 65535.0


def ruido(p, escala):
    """Ruido de valor 3D suave (0..1), determinista."""
    x, y, z = p[0] / escala, p[1] / escala, p[2] / escala
    i, j, k = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - i, y - j, z - k
    fx, fy, fz = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy), fz * fz * (3 - 2 * fz)
    def c(a, b, cc): return _hash3(i + a, j + b, k + cc)
    x00 = c(0, 0, 0) + (c(1, 0, 0) - c(0, 0, 0)) * fx
    x10 = c(0, 1, 0) + (c(1, 1, 0) - c(0, 1, 0)) * fx
    x01 = c(0, 0, 1) + (c(1, 0, 1) - c(0, 0, 1)) * fx
    x11 = c(0, 1, 1) + (c(1, 1, 1) - c(0, 1, 1)) * fx
    y0 = x00 + (x10 - x00) * fy
    y1 = x01 + (x11 - x01) * fy
    return y0 + (y1 - y0) * fz


def _simetrico(p):
    """Los costados ±Z comparten carta: un ruido distinto en cada uno deja parches."""
    return (p[0], p[1], abs(p[2]))


class Moteado:
    """Variación de color con ruido 3D (piel, pelaje, escamas): rompe el color
    plano. `col` = color hacia el que tiende en las zonas "altas" del ruido;
    `escala` = tamaño de las manchas (unidades de autor); `fuerza` = 0..1.
    Con `abs_ruido=False` (defecto) aclara/oscurece alrededor del color actual
    si `col` es None. `region` opcional limita dónde actúa."""
    def __init__(self, escala=0.08, fuerza=0.15, col=None, region=None, octavas=2):
        self.escala, self.fuerza, self.col, self.region, self.octavas = escala, fuerza, col and color(col), region, octavas

    def aplicar(self, p, rgb):
        if self.region is not None and self.region.d(p) > 0:
            return rgb
        p = _simetrico(p)
        n, amp, tot, esc = 0.0, 1.0, 0.0, self.escala
        for _ in range(self.octavas):
            n += ruido(p, esc) * amp
            tot += amp
            amp *= 0.5
            esc *= 0.5
        n = n / tot                                  # 0..1
        if self.col is None:
            f = 1.0 + (n - 0.5) * 2 * self.fuerza    # aclara/oscurece
            return tuple(max(0, min(255, int(c * f))) for c in rgb)
        return mezclar(rgb, self.col, max(0.0, n - 0.35) / 0.65 * self.fuerza)


def _tono(rgb, f):
    """Aclara (f > 0) u oscurece (f < 0) en proporción al color."""
    return tuple(max(0, min(255, int(c * (1.0 + f)))) for c in rgb)


def _base_perp(d):
    """Dos ejes unitarios perpendiculares a `d`."""
    u = norm(cross(d, (0, 0, 1) if abs(d[2]) < 0.9 else (1, 0, 0)))
    return u, cross(d, u)


class Pelaje:
    """Mechones claros y oscuros alargados según `dir` (hacia donde cae el pelo).
    Con `centro`, el pelo sale radial desde ese punto (melenas) y `dir` se ignora.
    `ancho` por debajo de ~0,03 parpadea: el atlas no tiene mipmaps."""
    def __init__(self, dir=(-1, 0, 0), largo=0.16, ancho=0.035, fuerza=0.2, centro=None, region=None):
        self.dir, self.largo, self.ancho, self.fuerza = norm(dir), largo, ancho, fuerza
        self.centro, self.region = centro, region

    def aplicar(self, p, rgb):
        if self.region is not None and self.region.d(p) > 0:
            return rgb
        p = _simetrico(p)
        # ondula los mechones para que no queden como rayas rectas
        w = (ruido(p, self.largo) - 0.5) * self.ancho * 2.5
        p = (p[0] + w, p[1] + w, p[2])
        if self.centro is not None:
            v = sub(p, self.centro)
            r = longitud(v)
            q = add(mul(norm(v), 0.3 / self.ancho), mul((1, 1, 1), r / self.largo))
        else:
            a = dot(p, self.dir)
            q = add(mul(sub(p, mul(self.dir, a)), 1.0 / self.ancho), mul(self.dir, a / self.largo))
        n = 0.7 * ruido(q, 1.0) + 0.3 * ruido(q, 2.3)
        return _tono(rgb, max(-1.0, min(1.0, (n - 0.5) * 3.2)) * self.fuerza)


class Escamas:
    """Placas celulares: junta oscura (`junta`, o el color oscurecido) y centro
    algo más claro. `tam` = tamaño de placa, número o (x, y, z)."""
    def __init__(self, tam=0.06, fuerza=0.5, junta=None, region=None, irregular=0.5):
        self.tam = tam if isinstance(tam, tuple) else (tam, tam, tam)
        self.fuerza, self.junta, self.region, self.irregular = fuerza, junta and color(junta), region, irregular

    def aplicar(self, p, rgb):
        if self.region is not None and self.region.d(p) > 0:
            return rgb
        p = _simetrico(p)
        q = tuple(p[k] / self.tam[k] for k in range(3))
        i0 = tuple(math.floor(c) for c in q)
        f1 = f2 = 9.0
        cel = None
        for i in range(i0[0] - 1, i0[0] + 2):
            for j in range(i0[1] - 1, i0[1] + 2):
                for k in range(i0[2] - 1, i0[2] + 2):
                    m = self.irregular
                    # filas alternas desplazadas: empaquetado de escama, no rejilla
                    dx = i + 0.5 + 0.5 * (j & 1) + (_hash3(i, j, k) - 0.5) * m - q[0]
                    dy = j + 0.5 + (_hash3(i + 57, j, k) - 0.5) * m - q[1]
                    dz = k + 0.5 + (_hash3(i, j + 91, k) - 0.5) * m - q[2]
                    d = math.sqrt(dx * dx + dy * dy + dz * dz)
                    if d < f1:
                        f1, f2, cel = d, f1, (i, j, k)
                    elif d < f2:
                        f2 = d
        borde = max(0.0, 1.0 - (f2 - f1) / 0.32)
        variacion = (_hash3(cel[0] + 13, cel[1], cel[2]) - 0.5) * 0.5
        rgb = _tono(rgb, (0.35 * (1.0 - borde) * max(0.0, 1.0 - f1) + variacion * 0.5) * self.fuerza)
        return mezclar(rgb, self.junta or oscurecer(rgb, 0.45), borde * self.fuerza)


class Plumas:
    """Filas solapadas de plumas que apuntan hacia `dir`, con la punta marcada en
    `borde`. `tam` = (largo, ancho). En cuerpos, las filas rodean el eje que pasa
    por `centro` (`radio` = radio medio); en alas y colas planas, `lat` es el eje
    transversal de la lámina."""
    def __init__(self, dir=(-1, 0, 0), tam=(0.09, 0.07), fuerza=0.4, borde=None, centro=(0, 0, 0),
                 radio=0.25, lat=None, region=None):
        self.dir, self.tam, self.fuerza, self.borde = norm(dir), tam, fuerza, borde and color(borde)
        self.centro, self.radio, self.lat, self.region = centro, radio, lat and norm(lat), region
        self.u, self.v = _base_perp(self.dir)

    def aplicar(self, p, rgb):
        if self.region is not None and self.region.d(p) > 0:
            return rgb
        p = _simetrico(p)
        v = sub(p, self.centro)
        if self.lat:
            b = dot(v, self.lat)
        else:
            b = math.atan2(dot(v, self.u), abs(dot(v, self.v))) * self.radio
        a, b = dot(v, self.dir) / self.tam[0], b / self.tam[1]

        def punta(c):
            return 0.5 * (1.0 - (2.0 * c - 1.0) ** 2)      # perfil redondeado de la punta

        # fila más externa cuya punta todavía cubre este punto
        fila = math.floor(a) + 1
        for f in (fila - 2, fila - 1, fila):
            bb = b + 0.5 * (f & 1)
            c = bb - math.floor(bb)
            if a < f + punta(c):
                fila = f
                break
        bb = b + 0.5 * (fila & 1)
        j = math.floor(bb)
        c = bb - j
        resto = fila + punta(c) - a                        # 0 = en la punta
        t = max(0.0, 1.0 - resto / 0.4)
        rgb = _tono(rgb, ((_hash3(fila, j, 7) - 0.5) * 0.5 - 0.3 * min(1.0, max(0.0, resto - 0.5))) * self.fuerza)
        return mezclar(rgb, self.borde or oscurecer(rgb, 0.45), t * self.fuerza)


def pintar(capas, p, rgb):
    for c in capas:
        rgb = c.aplicar(p, rgb)
    return rgb

# --------------------------------------------------------------------------
# Mallas explícitas
# --------------------------------------------------------------------------

# Al generar el casco del contorno, las mallas explícitas usan menos segmentos y
# se omiten los detalles diminutos (ojos, dientes, uñas).
CASCO = False
VACIA = ([], [])


def E(c, r, col, rot=(0, 0, 0), seg=8, anillos=6):
    """Elipsoide explícito (eje polar en X)."""
    col = color(col)
    if CASCO:
        if min(r) < 0.045:
            return VACIA
        seg, anillos = max(5, seg - 3), max(3, anillos - 2)
    vs, ts = [], []
    for i in range(anillos + 1):
        u = math.pi * i / anillos
        for j in range(seg):
            v = 2 * math.pi * j / seg
            lp = (math.cos(u) * r[0], math.sin(u) * math.cos(v) * r[1], math.sin(u) * math.sin(v) * r[2])
            ln = norm((math.cos(u) / r[0], math.sin(u) * math.cos(v) / r[1], math.sin(u) * math.sin(v) / r[2]))
            vs.append((add(c, rotar(lp, rot)), rotar(ln, rot), col))
    for i in range(anillos):
        for j in range(seg):
            a = i * seg + j
            b = i * seg + (j + 1) % seg
            if i > 0:
                ts.append((a, a + seg, b))
            if i < anillos - 1:
                ts.append((b, a + seg, b + seg))
    return vs, ts


def C(p0, p1, r0, r1, col, lados=6, tapas=True):
    """Cono/cilindro explícito de p0 (radio r0) a p1 (radio r1)."""
    return tubo([p0, p1], [r0, r1], col, lados=lados, tapas=tapas)


def tubo(puntos, radios, col, lados=6, tapas=True, aplanar=1.0):
    """Tubo a lo largo de una polilínea (patas, colas, cuellos, tentáculos), con
    un radio por punto. `aplanar` < 1 lo hace elíptico (más ancho que alto en
    el plano de la sección). Normales suaves; nº de triángulos exacto."""
    col = color(col)
    if CASCO:
        if max(radios) < 0.03:
            return VACIA
        lados = max(4, lados - 2)
    n = len(puntos)
    vs, ts = [], []
    # Marcos de sección (transporte paralelo para que no se retuerza).
    tang = []
    for i in range(n):
        a = puntos[max(i - 1, 0)]
        b = puntos[min(i + 1, n - 1)]
        tang.append(norm(sub(b, a)))
    ref = (0.0, 1.0, 0.0) if abs(tang[0][1]) < 0.9 else (1.0, 0.0, 0.0)
    u = norm(cross(tang[0], ref))
    marcos = []
    for i in range(n):
        u = norm(sub(u, mul(tang[i], dot(u, tang[i]))))
        v = cross(tang[i], u)
        marcos.append((u, v))
    for i in range(n):
        u, v = marcos[i]
        for k in range(lados):
            t = 2 * math.pi * k / lados
            d = add(mul(u, math.cos(t)), mul(v, math.sin(t) * aplanar))
            vs.append((add(puntos[i], mul(d, radios[i])), norm(add(mul(u, math.cos(t) * aplanar), mul(v, math.sin(t)))), col))
    for i in range(n - 1):
        for k in range(lados):
            a = i * lados + k
            b = i * lados + (k + 1) % lados
            ts += [(a, b, a + lados), (b, b + lados, a + lados)]
    if tapas:
        for (i, sgn) in ((0, -1.0), (n - 1, 1.0)):
            if radios[i] <= 1e-4:
                continue
            base = len(vs)
            nn = mul(tang[i], sgn)
            vs.append((add(puntos[i], mul(nn, radios[i] * 0.5)), nn, col))   # tapa abombada
            for k in range(lados):
                ts.append((base, i * lados + k, i * lados + (k + 1) % lados))
    return vs, ts


def B(c, h, col, rot=(0, 0, 0)):
    """Caja explícita de semiejes h."""
    col = color(col)
    if CASCO and max(h) < 0.05:
        return VACIA
    vs, ts = [], []
    caras = [((1, 0, 0), (0, 1, 0), (0, 0, 1)), ((-1, 0, 0), (0, 1, 0), (0, 0, -1)),
             ((0, 1, 0), (0, 0, 1), (1, 0, 0)), ((0, -1, 0), (0, 0, -1), (1, 0, 0)),
             ((0, 0, 1), (1, 0, 0), (0, 1, 0)), ((0, 0, -1), (-1, 0, 0), (0, 1, 0))]
    for n, u, v in caras:
        base = len(vs)
        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lp = tuple(h[k] * (n[k] + su * u[k] + sv * v[k]) for k in range(3))
            vs.append((add(c, rotar(lp, rot)), rotar(n, rot), col))
        ts += [(base, base + 1, base + 2), (base, base + 2, base + 3)]
    return vs, ts


def L(pts, grosor, col, curva=0.0):
    """Lámina: polígono (los puntos en orden alrededor) extruido `grosor`.
    `curva` abomba el centro a lo largo de la normal (aletas/orejas menos planas)."""
    col = color(col)
    n = (0.0, 0.0, 0.0)
    for i in range(len(pts)):
        p, q = pts[i], pts[(i + 1) % len(pts)]
        n = add(n, ((p[1] - q[1]) * (p[2] + q[2]), (p[2] - q[2]) * (p[0] + q[0]), (p[0] - q[0]) * (p[1] + q[1])))
    n = norm(n)
    h = mul(n, grosor / 2)
    m = len(pts)
    cen = mul(sum_pts(pts), 1.0 / m)
    cen_top = add(add(cen, h), mul(n, curva))
    cen_bot = sub(add(cen, mul(n, curva)), h)
    vs, ts = [], []
    # caras: abanico desde el centro (admite polígonos no convexos "en estrella")
    vs.append((cen_top, n, col))
    for p in pts:
        vs.append((add(p, h), n, col))
    for i in range(m):
        ts.append((0, 1 + i, 1 + (i + 1) % m))
    base = len(vs)
    vs.append((cen_bot, mul(n, -1), col))
    for p in pts:
        vs.append((sub(p, h), mul(n, -1), col))
    for i in range(m):
        ts.append((base, base + 1 + (i + 1) % m, base + 1 + i))
    for i in range(m):
        j = (i + 1) % m
        sn = norm(cross(sub(pts[j], pts[i]), n))   # exterior (orden antihorario respecto a n)
        b = len(vs)
        vs += [(add(pts[i], h), sn, col), (add(pts[j], h), sn, col),
               (sub(pts[j], h), sn, col), (sub(pts[i], h), sn, col)]
        ts += [(b, b + 1, b + 2), (b, b + 2, b + 3)]
    return vs, ts


def sum_pts(pts):
    s = (0.0, 0.0, 0.0)
    for p in pts:
        s = add(s, p)
    return s


class Ojo:
    """Ojo: cúpula (media esfera) que mira en la dirección `dir`, con UV a la
    tesela de ojo del atlas. `iris` = color del iris; `pupila` = redonda |
    vertical | horizontal."""
    def __init__(self, c, r, iris, pupila, dir=(0, 0, 1), seg=8, anillos=3):
        self.c, self.r, self.iris, self.pupila = c, r, color(iris), pupila
        d = norm(dir)
        # Marco del ojo: `a` = "delante" en la tesela, `b` = "arriba".
        a = sub((1.0, 0.0, 0.0), mul(d, d[0]))
        if longitud(a) < 1e-3:
            a = sub((0.0, 0.0, 1.0), mul(d, d[2]))
        a = norm(a)
        b = sub(sub((0.0, 1.0, 0.0), mul(d, d[1])), mul(a, a[1]))
        b = norm(b) if longitud(b) > 1e-3 else norm(cross(d, a))
        self.d, self.a, self.b = d, a, b
        vs, ts = [], []
        for i in range(anillos + 1):
            u = (math.pi / 2) * i / anillos          # 0 = polo exterior, pi/2 = ecuador
            for j in range(seg):
                v = 2 * math.pi * j / seg
                n = add(add(mul(a, math.sin(u) * math.cos(v)), mul(b, math.sin(u) * math.sin(v))),
                        mul(d, math.cos(u)))
                vs.append((add(c, mul(n, r)), n, (255, 255, 255)))
        for i in range(anillos):
            for j in range(seg):
                i0 = i * seg + j
                i1 = i * seg + (j + 1) % seg
                if i > 0:
                    ts.append((i0, i0 + seg, i1))
                ts.append((i1, i0 + seg, i1 + seg))
        self.malla = (vs, ts)

    def uv(self, n):
        """Coordenadas (0..1) en la tesela de ojo para la normal `n`."""
        return 0.5 + dot(n, self.a) * 0.46, 0.5 - dot(n, self.b) * 0.46


def ojos(c, r, iris="4a2c16", pupila="redonda", dir=(0, 0, 1)):
    """Par de ojos simétricos en (x, y, ±z). `dir` = hacia dónde mira el ojo del
    lado +Z (por defecto, al costado; p. ej. (0.3, 0.9, 0.3) mira hacia arriba,
    (0.6, 0.2, 0.75) algo hacia delante). En el casco no cuentan."""
    if CASCO:
        return []
    d2 = (dir[0], dir[1], -dir[2])
    return [Ojo((c[0], c[1], c[2]), r, iris, pupila, dir),
            Ojo((c[0], c[1], -c[2]), r, iris, pupila, d2)]


# --------------------------------------------------------------------------
# Mallado SDF: Surface Nets
# --------------------------------------------------------------------------

def surface_nets(formas, celda):
    """Surface Nets en banda estrecha: una pasada gruesa (bloques de 4 celdas)
    localiza la superficie y solo se evalúa la rejilla fina cerca de ella, así
    se pueden usar celdas muy finas (láminas) sin que el tiempo se dispare."""
    lo = [min(f.caja()[0][i] for f in formas) - 2 * celda for i in range(3)]
    hi = [max(f.caja()[1][i] for f in formas) + 2 * celda for i in range(3)]
    nx, ny, nz = (int(math.ceil((hi[i] - lo[i]) / celda)) + 1 for i in range(3))
    BL = 4
    cache = {}

    def V(i, j, k):
        key = (i, j, k)
        v = cache.get(key)
        if v is None:
            v = sdf(formas, (lo[0] + i * celda, lo[1] + j * celda, lo[2] + k * celda))
            cache[key] = v
        return v

    # Bloques gruesos cerca de la superficie (|d| en el centro < media diagonal)
    rad = BL * celda * 0.9
    cerca = set()
    for K in range(0, nz - 1, BL):
        for J in range(0, ny - 1, BL):
            for I in range(0, nx - 1, BL):
                c = (lo[0] + (I + BL / 2) * celda, lo[1] + (J + BL / 2) * celda, lo[2] + (K + BL / 2) * celda)
                if abs(sdf(formas, c)) < rad * 1.2:
                    cerca.add((I // BL, J // BL, K // BL))
    # celdas finas de esos bloques (más un anillo de seguridad)
    celdas = set()
    for (I, J, K) in cerca:
        for k in range(K * BL - 1, K * BL + BL + 1):
            for j in range(J * BL - 1, J * BL + BL + 1):
                for i in range(I * BL - 1, I * BL + BL + 1):
                    if 0 <= i < nx - 1 and 0 <= j < ny - 1 and 0 <= k < nz - 1:
                        celdas.add((i, j, k))

    vid = {}
    verts = []
    aristas = ((0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7))
    for (i, j, k) in sorted(celdas):
        c = [V(i + (q & 1), j + ((q >> 1) & 1), k + ((q >> 2) & 1)) for q in range(8)]
        neg = sum(1 for v in c if v < 0)
        if neg == 0 or neg == 8:
            continue
        acc = [0.0, 0.0, 0.0]
        cnt = 0
        for a_, b_ in aristas:
            if (c[a_] < 0) != (c[b_] < 0):
                t = c[a_] / (c[a_] - c[b_])
                pa = (a_ & 1, (a_ >> 1) & 1, (a_ >> 2) & 1)
                pb = (b_ & 1, (b_ >> 1) & 1, (b_ >> 2) & 1)
                for q in range(3):
                    acc[q] += pa[q] + (pb[q] - pa[q]) * t
                cnt += 1
        p = (lo[0] + (i + acc[0] / cnt) * celda,
             lo[1] + (j + acc[1] / cnt) * celda,
             lo[2] + (k + acc[2] / cnt) * celda)
        vid[(i, j, k)] = len(verts)
        verts.append(proyectar(formas, p, 2))

    tris = []

    def quad(a_, b_, c_, d_, invertir):
        if None in (a_, b_, c_, d_):
            return
        if invertir:
            a_, b_, c_, d_ = d_, c_, b_, a_
        tris.append((a_, b_, c_))
        tris.append((a_, c_, d_))

    g = vid.get
    for (i, j, k) in sorted(vid):
        a_ = V(i, j, k)
        # arista en X desde (i,j,k): la comparten las celdas (i, j-1..j, k-1..k)
        if j > 0 and k > 0:
            b_ = V(i + 1, j, k)
            if (a_ < 0) != (b_ < 0):
                quad(g((i, j - 1, k - 1)), g((i, j, k - 1)), g((i, j, k)), g((i, j - 1, k)), a_ < 0)
        if i > 0 and k > 0:
            b_ = V(i, j + 1, k)
            if (a_ < 0) != (b_ < 0):
                quad(g((i - 1, j, k - 1)), g((i - 1, j, k)), g((i, j, k)), g((i, j, k - 1)), a_ < 0)
        if i > 0 and j > 0:
            b_ = V(i, j, k + 1)
            if (a_ < 0) != (b_ < 0):
                quad(g((i - 1, j - 1, k)), g((i, j - 1, k)), g((i, j, k)), g((i - 1, j, k)), a_ < 0)
    return verts, tris

# --------------------------------------------------------------------------
# Simplificación QEM (colapso de aristas)
# --------------------------------------------------------------------------

def _plano(p0, p1, p2):
    n = cross(sub(p1, p0), sub(p2, p0))
    l = longitud(n)
    if l < 1e-14:
        return None
    n = mul(n, 1.0 / l)
    return (n[0], n[1], n[2], -dot(n, p0)), l


def _q_mas(q, r):
    return [q[i] + r[i] for i in range(10)]


def _q_plano(pl, w):
    a, b, c, d = pl
    return [w * a * a, w * a * b, w * a * c, w * a * d, w * b * b, w * b * c, w * b * d,
            w * c * c, w * c * d, w * d * d]


def _q_error(q, p):
    x, y, z = p
    return (q[0] * x * x + 2 * q[1] * x * y + 2 * q[2] * x * z + 2 * q[3] * x
            + q[4] * y * y + 2 * q[5] * y * z + 2 * q[6] * y + q[7] * z * z + 2 * q[8] * z + q[9])


class Simplificador:
    """Malla cerrada que se simplifica por colapsos; cada vértice nuevo se
    reproyecta a la superficie SDF (si se da `formas`). `foco` = (región, peso):
    dentro, el error pesa más y quedan más triángulos."""

    def __init__(self, verts, tris, formas=None, umbral_volteo=0.3, foco=None):
        self.umbral = umbral_volteo
        self.foco = foco
        self.p = list(verts)
        self.formas = formas
        self.f = [list(t) for t in tris]
        self.vivo_f = [True] * len(self.f)
        self.vf = [set() for _ in self.p]
        for fi, t in enumerate(self.f):
            for v in t:
                self.vf[v].add(fi)
        self.vivo_v = [True] * len(self.p)
        self.ver = [0] * len(self.p)
        self.q = [[0.0] * 10 for _ in self.p]
        for fi, t in enumerate(self.f):
            r = _plano(self.p[t[0]], self.p[t[1]], self.p[t[2]])
            if r:
                qq = _q_plano(r[0], r[1] * self._peso(self.p[t[0]]))
                for v in t:
                    self.q[v] = _q_mas(self.q[v], qq)
        self.nf = len(self.f)
        self.heap = []
        aristas = set()
        for t in self.f:
            for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                aristas.add((min(a, b), max(a, b)))
        for a, b in aristas:
            self._empujar(a, b)

    def _peso(self, p):
        return self.foco[1] if self.foco and self.foco[0].d(p) < 0 else 1.0

    def _vecinos(self, v):
        s = set()
        for fi in self.vf[v]:
            s.update(self.f[fi])
        s.discard(v)
        return s

    def _empujar(self, a, b):
        q = _q_mas(self.q[a], self.q[b])
        mejor = None
        for cand in (self.p[a], self.p[b], lerp(self.p[a], self.p[b], 0.5)):
            e = _q_error(q, cand)
            if mejor is None or e < mejor[0]:
                mejor = (e, cand)
        # penaliza aristas largas un poco: ayuda a repartir triángulos
        l2 = dot(sub(self.p[a], self.p[b]), sub(self.p[a], self.p[b]))
        heapq.heappush(self.heap, (mejor[0] + 1e-4 * l2 * self._peso(mejor[1]), a, b, self.ver[a], self.ver[b], mejor[1]))

    def _volteo(self, v, otro, nueva):
        """¿Colapsar `v` a `nueva` voltea algún triángulo que no comparte `otro`?"""
        for fi in self.vf[v]:
            t = self.f[fi]
            if otro in t:
                continue
            pts = [nueva if x == v else self.p[x] for x in t]
            pts0 = [self.p[x] for x in t]
            n0 = cross(sub(pts0[1], pts0[0]), sub(pts0[2], pts0[0]))
            n1 = cross(sub(pts[1], pts[0]), sub(pts[2], pts[0]))
            l1 = longitud(n1)
            if l1 < 1e-14 or dot(n0, n1) < self.umbral * longitud(n0) * l1:
                return True
        return False

    def reducir(self, objetivo):
        while self.nf > objetivo and self.heap:
            _, a, b, va, vb, nueva = heapq.heappop(self.heap)
            if not (self.vivo_v[a] and self.vivo_v[b]) or self.ver[a] != va or self.ver[b] != vb:
                continue
            comunes = self.vf[a] & self.vf[b]
            if len(comunes) != 2:
                continue
            # condición de enlace: los vecinos comunes son solo los opuestos
            opuestos = set()
            for fi in comunes:
                opuestos.update(x for x in self.f[fi] if x not in (a, b))
            if self._vecinos(a) & self._vecinos(b) != opuestos:
                continue
            if self.formas:
                nueva = proyectar(self.formas, nueva, 2)
            if self._volteo(a, b, nueva) or self._volteo(b, a, nueva):
                continue
            # colapsar b -> a
            for fi in comunes:
                self.vivo_f[fi] = False
                for x in self.f[fi]:
                    self.vf[x].discard(fi)
                self.nf -= 1
            for fi in list(self.vf[b]):
                t = self.f[fi]
                t[t.index(b)] = a
                self.vf[a].add(fi)
            self.vf[b] = set()
            self.vivo_v[b] = False
            self.p[a] = nueva
            self.q[a] = _q_mas(self.q[a], self.q[b])
            self.ver[a] += 1
            for x in self._vecinos(a):
                self._empujar(min(a, x), max(a, x))

    def malla(self):
        """(vértices, triángulos) compactados."""
        mapa, verts = {}, []
        for i, vivo in enumerate(self.vivo_v):
            if vivo and self.vf[i]:
                mapa[i] = len(verts)
                verts.append(self.p[i])
        tris = [tuple(mapa[x] for x in self.f[fi]) for fi in range(len(self.f)) if self.vivo_f[fi]]
        return verts, tris

# --------------------------------------------------------------------------
# Construcción de una pieza
# --------------------------------------------------------------------------

def contar(mallas):
    return sum(len(t) for _, t in mallas)


DENSIDAD = 0.00075   # área por triángulo, en (largo del torso)^2: densidad de malla uniforme


def mallar_formas(formas, presupuesto, presupuesto_casco, celdas=30, area_tri=None, fraccion_casco=0.35,
                  foco=None):
    """Malla SDF de una pieza: (malla principal, malla del casco), ambas como
    listas de posiciones + triángulos. La del casco sale de seguir simplificando.
    Con `area_tri`, el nº de triángulos se adapta al área (densidad uniforme en
    todo el animal) sin pasar de `presupuesto`: las piezas pequeñas y lisas
    (aletas, orejas) quedan baratas."""
    lo = [min(f.caja()[0][i] for f in formas) for i in range(3)]
    hi = [max(f.caja()[1][i] for f in formas) for i in range(3)]
    ext = max(hi[i] - lo[i] for i in range(3))
    celda = ext / celdas
    for f in formas:                      # láminas finas: rejilla más fina...
        if hasattr(f, "celda_max"):
            celda = min(celda, f.celda_max())
    if foco:                              # rasgos pequeños (cara): rejilla más fina
        celda = min(celda, ext / 60)
    celda = max(celda, ext / 160)         # ...con tope (banda estrecha: el coste crece con el área)
    verts, tris = surface_nets(formas, celda)
    if area_tri:
        area = sum(longitud(cross(sub(verts[b], verts[a]), sub(verts[c], verts[a]))) / 2 for a, b, c in tris)
        objetivo = max(min(48, presupuesto), int(area / area_tri))
        presupuesto = min(presupuesto, objetivo)
        presupuesto_casco = min(presupuesto_casco, max(24, int(objetivo * fraccion_casco)))
    s = Simplificador(verts, tris, formas, foco=foco)
    s.reducir(presupuesto)
    if s.nf > presupuesto * 1.05:
        # Láminas finas e inclinadas: los colapsos con reproyección voltean la
        # cara opuesta y se atasca. Segundo intento sin reproyectar y con una
        # tolerancia de volteo más laxa; al final se reproyecta todo.
        v2, t2 = s.malla()
        s = Simplificador(v2, t2, None, umbral_volteo=-0.2, foco=foco)
        s.reducir(presupuesto)
        s.p = [proyectar(formas, p, 3) for p in s.p]
        s.formas = formas
    principal = s.malla()
    s.reducir(presupuesto_casco)
    casco = s.malla()
    return principal, casco


TAM_DETALLE = 0.06      # mallas explícitas más pequeñas: color plano (no van al atlas)


def oclusion(sdfs, p, n, paso=0.04, fuerza=3.0):
    """Oclusión ambiental (0 = muy ocluido, 1 = libre) muestreando el SDF a lo
    largo de la normal: oscurece pliegues, cuellos, axilas y bajo el cuerpo."""
    if not sdfs:
        return 1.0
    occ = 0.0
    for i in range(1, 6):
        h = paso * i
        q = add(p, mul(n, h))
        d = min(f(q) for f in sdfs)
        occ += (h - max(d, 0.0)) / (2 ** i)
    return max(0.0, min(1.0, 1.0 - fuerza * occ))


def _extension(malla):
    ps = [v[0] for v in malla[0]]
    if not ps:
        return 0.0
    return max(max(p[k] for p in ps) - min(p[k] for p in ps) for k in range(3))


def pieza(elementos, pintura, presupuesto, presupuesto_casco, elementos_casco, ocluyentes=(),
          area_tri=None, foco=None):
    """Une las formas SDF (malladas juntas), los ojos y las mallas explícitas de
    una pieza. `ocluyentes` = funciones SDF (p -> d) del resto del animal, en
    las mismas coordenadas, para la oclusión ambiental. Devuelve un dict con:
      vs    = [(pos, normal, rgb, tipo)]; tipo "s" = superficie SDF, "x" =
              malla explícita pintada en el atlas, "e" = detalle explícito
              pequeño (color de vértice), o un Ojo (UV a la tesela de ojo).
              rgb = color de vértice (gris de oclusión, o color x oclusión)
      ts    = triángulos
      casco = (vértices [(pos, normal)], triángulos) sin inflar
      color = función (p, base) -> rgb para pintar la textura; base = color
              interpolado de los vértices (None en superficies SDF)
      ojos  = lista de Ojo
    """
    formas = [e for e in elementos if isinstance(e, Forma)]
    ojos_ = [e for e in elementos if isinstance(e, Ojo)]
    explicitas = [e for e in elementos if not isinstance(e, (Forma, Ojo))]
    explicitas_casco = [e for e in elementos_casco if not isinstance(e, (Forma, Ojo))]
    vs, ts, cvs, cts = [], [], [], []
    sdfs = list(ocluyentes) + ([lambda q: sdf(formas, q)] if formas else [])

    def anadir(dst_v, dst_t, v, t):
        base = len(dst_v)
        dst_v += v
        dst_t += [(a + base, b + base, c + base) for (a, b, c) in t]

    def gris(p, n):
        g = int(255 * (0.5 + 0.5 * oclusion(sdfs, p, n)))
        return (g, g, g)

    gastado = contar(explicitas) + contar([o.malla for o in ojos_])
    if formas:
        # nunca por encima del presupuesto de la pieza (mínimo práctico 24)
        pres = max(min(24, presupuesto), presupuesto - gastado)
        pres_c = max(min(16, presupuesto_casco), presupuesto_casco - contar(explicitas_casco))
        (mv, mt), (hv, ht) = mallar_formas(formas, pres, pres_c, area_tri=area_tri, foco=foco)
        v = []
        for p in mv:
            n = gradiente(formas, p)
            cerca = min(formas, key=lambda f: abs(f.d(p)))
            v.append((p, n, gris(p, n), "s2" if isinstance(cerca, Lamina) else "s"))
        anadir(vs, ts, v, mt)
        anadir(cvs, cts, [(p, gradiente(formas, p)) for p in hv], ht)
    for o in ojos_:
        anadir(vs, ts, [(p, n, c, o) for (p, n, c) in o.malla[0]], o.malla[1])
    for ie, m in enumerate(explicitas):
        grande = _extension(m) >= TAM_DETALLE
        v = []
        for (p, n, c) in m[0]:
            if grande:
                v.append((p, n, gris(p, n), ("x", c, ie)))   # color al atlas
            else:
                g = gris(p, n)[0] / 255.0
                v.append((p, n, tuple(int(ch * g) for ch in c), "e"))
        anadir(vs, ts, v, m[1])
    for (v, t) in explicitas_casco:
        anadir(cvs, cts, [(p, n) for (p, n, _) in v], t)

    def color_sup(p, base=None):
        if base is None:
            base = color_formas(formas, p) if formas else (255, 255, 255)
        return pintar(pintura, p, base)

    return dict(vs=vs, ts=ts, casco=(cvs, cts), color=color_sup, ojos=ojos_,
                sdf=(lambda q: sdf(formas, q)) if formas else None)


# --------------------------------------------------------------------------
# Textura: atlas con cartas UV, pintado desde el color 3D, ojos y paleta
# --------------------------------------------------------------------------

TESELA_OJO = 32
MARGEN = 2                     # texels de margen alrededor de cada carta


def tesela_ojo(iris, pupila, n=TESELA_OJO):
    """Imagen n x n (filas de rgb) de un ojo visto de frente: borde oscuro,
    iris con degradado, pupila y dos brillos (arriba-delante)."""
    img = []
    oscuro = oscurecer(iris, 0.35)
    for y in range(n):
        fila = []
        for x in range(n):
            u = (x + 0.5) / n * 2 - 1          # -1..1, +u = delante
            v = 1 - (y + 0.5) / n * 2          # -1..1, +v = arriba
            r = math.sqrt(u * u + v * v)
            if r > 0.86:
                c = (12, 12, 14)
            else:
                c = mezclar(aclarar(iris, 0.25), oscuro, min(1.0, r / 0.86) ** 1.5)
                if pupila == "vertical":
                    dentro = (u / 0.16) ** 2 + (v / 0.62) ** 2 < 1
                elif pupila == "horizontal":
                    dentro = (u / 0.55) ** 2 + (v / 0.2) ** 2 < 1
                else:
                    dentro = r < 0.42
                if dentro:
                    c = (8, 8, 10)
            if (u - 0.3) ** 2 + (v - 0.34) ** 2 < 0.2 ** 2:
                c = (250, 250, 250)
            elif (u + 0.25) ** 2 + (v + 0.3) ** 2 < 0.08 ** 2:
                c = (200, 200, 205)
            fila.append(c)
        img.append(fila)
    return img


_PROY = {
    "z": lambda p: (p[0], -p[1]),      # costados (±Z comparten carta: simetría)
    "+z": lambda p: (p[0], -p[1]),     # caras de láminas, cada una la suya
    "-z": lambda p: (-p[0], -p[1]),
    "+y": lambda p: (p[0], p[2]),
    "-y": lambda p: (p[0], -p[2]),
    "+x": lambda p: (-p[2], -p[1]),
    "-x": lambda p: (p[2], -p[1]),
}


def _clase(n):
    ax = max(range(3), key=lambda i: abs(n[i]))
    if ax == 2:
        return "z"
    return ("+" if n[ax] > 0 else "-") + ("x" if ax == 0 else "y")


def _empaquetar(tams, ancho):
    """Estantes: tams = [(w, h)] enteros -> posiciones [(x, y)] o None si no cabe."""
    orden = sorted(range(len(tams)), key=lambda i: -tams[i][1])
    pos = [None] * len(tams)
    x = y = alto_fila = 0
    for i in orden:
        w, h = tams[i]
        if w > ancho:
            return None
        if x + w > ancho:
            y += alto_fila
            x = alto_fila = 0
        if y + h > ancho:
            return None
        pos[i] = (x, y)
        x += w
        alto_fila = max(alto_fila, h)
    return pos


def texturizar(partes, tam=128):
    """partes = [dict(nombre, ps, ns, cs, tags, ts, color)] con posiciones
    locales; `color(p_local, base)` da el albedo (base = color interpolado de
    los vértices en mallas explícitas, None en superficies SDF).

    Reparte UV (duplicando vértices en los bordes de carta), pinta el atlas y
    devuelve (partes_nuevas, imagen) con partes_nuevas[nombre] =
    (ps, ns, cs, uvs, ts) y imagen = lista tam*tam de rgb."""
    g = MARGEN
    # 1) Cartas: (parte, clase, origen) -> triángulos. Origen "s" = superficie
    #    SDF de la pieza; o el índice de una malla explícita (cada una en sus
    #    propias cartas, para que una aleta no pise al cuerpo al proyectar).
    def origen_de(tag):
        if tag in ("s", "s2"):
            return tag
        if isinstance(tag, tuple) and tag[0] == "x":
            return "x%03d" % tag[2]
        return None

    cartas = {}
    for k, pt in enumerate(partes):
        ps = pt["ps"]
        for ti, (a, b, c) in enumerate(pt["ts"]):
            org = origen_de(pt["tags"][a])
            if org is None:
                continue
            n = cross(sub(ps[b], ps[a]), sub(ps[c], ps[a]))
            if longitud(n) < 1e-12:
                n = pt["ns"][a]
            cl = _clase(n)
            if cl == "z" and org != "s":
                # láminas: cada cara su carta (envés de otro color); los
                # cuerpos SDF comparten ±Z por simetría y ahorran atlas
                cl = "+z" if n[2] >= 0 else "-z"
            cartas.setdefault((k, cl, org), []).append(ti)
    claves = sorted(cartas)
    cajas = {}
    for key in claves:
        k, cl, _ = key
        pt = partes[k]
        us = [_PROY[cl](pt["ps"][i]) for ti in cartas[key] for i in pt["ts"][ti]]
        cajas[key] = (min(u for u, _ in us), min(v for _, v in us),
                      max(u for u, _ in us), max(v for _, v in us))

    # 2) Densidad máxima (texels por unidad) con la que cabe todo.
    fijos = [(TESELA_OJO + 2 * g, TESELA_OJO + 2 * g), (4, 4)]   # ojo, bloque blanco

    def tams(d):
        return fijos + [(int(math.ceil((cajas[c][2] - cajas[c][0]) * d)) + 2 * g + 1,
                         int(math.ceil((cajas[c][3] - cajas[c][1]) * d)) + 2 * g + 1) for c in claves]

    lo_d, hi_d = 1.0, 2000.0
    for _ in range(24):
        mid = (lo_d + hi_d) / 2
        if _empaquetar(tams(mid), tam):
            lo_d = mid
        else:
            hi_d = mid
    d = lo_d
    lista_tams = tams(d)
    pos = _empaquetar(lista_tams, tam)
    ojo_xy, blanco_xy = pos[0], pos[1]
    origen = {c: pos[2 + i] for i, c in enumerate(claves)}

    img = [None] * (tam * tam)
    # Dueño de cada texel (rectángulo de carta, con su margen): al dilatar, cada
    # carta solo toma color de sí misma (evita motas del vecino en los bordes).
    dueno = [-1] * (tam * tam)
    for i, ((x0, y0), (w, h)) in enumerate(zip(pos, lista_tams)):
        for yy in range(y0, min(tam, y0 + h)):
            for xx in range(x0, min(tam, x0 + w)):
                dueno[yy * tam + xx] = i

    def texel_uv(tx, ty):
        return (tx / tam, ty / tam)

    # 3) Ojo y bloque blanco
    ojo = next((o for pt in partes for o in pt.get("ojos", [])), None)
    if ojo is not None:
        t = tesela_ojo(ojo.iris, ojo.pupila)
        for y in range(TESELA_OJO + 2 * g):
            for x in range(TESELA_OJO + 2 * g):
                sx = min(TESELA_OJO - 1, max(0, x - g))
                sy = min(TESELA_OJO - 1, max(0, y - g))
                img[(ojo_xy[1] + y) * tam + ojo_xy[0] + x] = t[sy][sx]
    for y in range(4):
        for x in range(4):
            img[(blanco_xy[1] + y) * tam + blanco_xy[0] + x] = (255, 255, 255)
    uv_blanco = texel_uv(blanco_xy[0] + 2, blanco_xy[1] + 2)

    # 4) Vértices nuevos con UV, y pintado de cada triángulo de carta
    salida = {}
    for k, pt in enumerate(partes):
        ps, ns, cs, tags = pt["ps"], pt["ns"], pt["cs"], pt["tags"]
        clase_de = {}
        for key in claves:
            if key[0] == k:
                for ti in cartas[key]:
                    clase_de[ti] = key
        nps, nns, ncs, nuv, nts = [], [], [], [], []
        mapa = {}

        def vertice(i, key):
            if (i, key) in mapa:
                return mapa[(i, key)]
            tag = tags[i]
            if key is not None:
                cl = key[1]
                u, v = _PROY[cl](ps[i])
                x0, y0 = origen[key]
                c0 = cajas[key]
                uv = texel_uv(x0 + g + 0.5 + (u - c0[0]) * d, y0 + g + 0.5 + (v - c0[1]) * d)
            elif isinstance(tag, Ojo) and ojo is not None:
                eu, ev = tag.uv(ns[i])
                uv = texel_uv(ojo_xy[0] + g + eu * TESELA_OJO, ojo_xy[1] + g + ev * TESELA_OJO)
            else:
                uv = uv_blanco
            mapa[(i, key)] = len(nps)
            nps.append(ps[i]); nns.append(ns[i]); ncs.append(cs[i]); nuv.append(uv)
            return mapa[(i, key)]

        for ti, tri in enumerate(pt["ts"]):
            key = clase_de.get(ti)
            nts.append(tuple(vertice(i, key) for i in tri))
            if key is None:
                continue
            # pintar el triángulo en espacio de texels
            A, B_, C_ = (nuv[j] for j in nts[-1])
            ax, ay = A[0] * tam, A[1] * tam
            bx, by = B_[0] * tam, B_[1] * tam
            cx, cy = C_[0] * tam, C_[1] * tam
            den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
            if abs(den) < 1e-9:
                continue
            P = [ps[i] for i in tri]
            tg = [tags[i] for i in tri]
            base3 = [t[1] for t in tg] if isinstance(tg[0], tuple) else None
            for ty in range(int(min(ay, by, cy)), int(max(ay, by, cy)) + 1):
                for tx in range(int(min(ax, bx, cx)), int(max(ax, bx, cx)) + 1):
                    qx, qy = tx + 0.5, ty + 0.5
                    w0 = ((by - cy) * (qx - cx) + (cx - bx) * (qy - cy)) / den
                    w1 = ((cy - ay) * (qx - cx) + (ax - cx) * (qy - cy)) / den
                    w2 = 1 - w0 - w1
                    if min(w0, w1, w2) < -0.02 or not (0 <= tx < tam and 0 <= ty < tam):
                        continue
                    if img[ty * tam + tx] is not None:
                        continue
                    w0, w1, w2 = max(w0, 0), max(w1, 0), max(w2, 0)
                    sw = w0 + w1 + w2
                    p = add(add(mul(P[0], w0 / sw), mul(P[1], w1 / sw)), mul(P[2], w2 / sw))
                    base = None
                    if base3:
                        base = tuple(int((base3[0][q] * w0 + base3[1][q] * w1 + base3[2][q] * w2) / sw)
                                     for q in range(3))
                    img[ty * tam + tx] = pt["color"](p, base)
        salida[pt["nombre"]] = (nps, nns, ncs, nuv, nts)

    # 5) Dilatar los márgenes (evita sangrado con filtrado lineal) y rellenar
    #    cualquier texel sin pintar con el color vecino (nunca blanco suelto)
    for _ in range(64):
        if all(c is not None for c in img):
            break
        nuevos = {}
        for y in range(tam):
            for x in range(tam):
                if img[y * tam + x] is not None:
                    continue
                yo = dueno[y * tam + x]
                vec = [img[yy * tam + xx] for xx, yy in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))
                       if 0 <= xx < tam and 0 <= yy < tam and img[yy * tam + xx] is not None
                       and (yo < 0 or dueno[yy * tam + xx] == yo)]
                if vec:
                    nuevos[y * tam + x] = tuple(sum(c[i] for c in vec) // len(vec) for i in range(3))
        for i, c in nuevos.items():
            img[i] = c
    img = [c if c is not None else (255, 255, 255) for c in img]
    return salida, img


def cuantizar(img, n=256):
    """Median cut: (paleta de <= n colores, índices por píxel)."""
    from collections import Counter
    cuenta = Counter(img)
    cajas = [list(cuenta.items())]
    while len(cajas) < n:
        # partir la caja con más rango * población
        mejor, puntos, eje = None, -1, 0
        for i, cj in enumerate(cajas):
            if len(cj) < 2:
                continue
            rangos = [max(c[0][k] for c in cj) - min(c[0][k] for c in cj) for k in range(3)]
            e = max(range(3), key=lambda k: rangos[k])
            pts = rangos[e] * sum(c[1] for c in cj)
            if pts > puntos:
                mejor, puntos, eje = i, pts, e
        if mejor is None or puntos <= 0:
            break
        cj = sorted(cajas.pop(mejor), key=lambda c: c[0][eje])
        total = sum(c[1] for c in cj)
        acc, corte = 0, 1
        for j, c in enumerate(cj):
            acc += c[1]
            if acc >= total / 2:
                corte = max(1, min(len(cj) - 1, j + 1))
                break
        cajas += [cj[:corte], cj[corte:]]
    paleta = []
    for cj in cajas:
        t = sum(c[1] for c in cj)
        paleta.append(tuple(int(round(sum(c[0][k] * c[1] for c in cj) / t)) for k in range(3)))
    cerca = {}
    for col in cuenta:
        cerca[col] = min(range(len(paleta)),
                         key=lambda i: (paleta[i][0] - col[0]) ** 2 + (paleta[i][1] - col[1]) ** 2
                         + (paleta[i][2] - col[2]) ** 2)
    return paleta, [cerca[c] for c in img]
