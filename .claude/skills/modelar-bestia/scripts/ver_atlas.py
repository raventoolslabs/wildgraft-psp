#!/usr/bin/env python3
"""ver_atlas.py — Vuelca el atlas de textura de un modelo WGM3 a PNG (x3, sin
filtrado), deshaciendo el swizzle y aplicando la CLUT. Útil para ver dónde caen
las manchas, el contrasombreado y la tesela de ojo.

Uso: ver_atlas.py <id> <salida.png>        (desde la raíz del repo)
Requiere ffmpeg.
"""
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

cid, salida = int(sys.argv[1]), sys.argv[2]
raiz = Path(__file__).resolve().parents[4]
b = (raiz / "assets" / "models" / f"{cid}.bin").read_bytes()
log2w, log2h = b[10], b[11]
W, H = 1 << log2w, 1 << log2h
secs = struct.unpack_from("<12I", b, 16 + 96)
toff, coff = secs[8], secs[10]
tex = b[toff:toff + W * H]
clut = struct.unpack_from("<256I", b, coff)
px = bytearray(W * H * 3)
for y in range(H):
    for x in range(W):
        i = ((y >> 3) * (W >> 4) + (x >> 4)) * 128 + ((y & 7) << 4) + (x & 15)
        c = clut[tex[i]]
        px[(y * W + x) * 3:(y * W + x) * 3 + 3] = bytes((c & 255, (c >> 8) & 255, (c >> 16) & 255))
with tempfile.NamedTemporaryFile(suffix=".ppm", delete=False) as f:
    f.write(b"P6\n%d %d\n255\n" % (W, H) + bytes(px))
subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f.name,
                "-vf", f"scale={W * 3}:{H * 3}:flags=neighbor", salida], check=True)
Path(f.name).unlink()
print("->", salida)
