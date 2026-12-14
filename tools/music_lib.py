"""music_lib.py — Sintesis y formato comunes a las pistas de tools/build_music.py.

Filtros de fase cero en frecuencia, osciladores sin aliasing, sala por convolucion
y el codificador IMA ADPCM del formato del juego (src/core/adpcm.h).
"""
import os
import struct
import wave
import zlib

import numpy as np
from scipy.fft import irfft, next_fast_len, rfft, rfftfreq

FS = 44100
MAGIC = 0x4D414757               # "WGAM"
BLOCK = 1536                     # muestras por bloque: la longitud del bucle debe ser multiplo


def rng(*key):
    return np.random.default_rng(zlib.crc32(repr(key).encode()))

def hz(note):
    return 440.0 * 2.0 ** ((np.asarray(note, float) - 69) / 12)

def times(seconds):
    return np.arange(int(seconds * FS)) / FS

def saw(freq, n, phase):
    """Diente de sierra con polyBLEP (sin aliasing audible)."""
    dt = np.broadcast_to(np.asarray(freq, float) / FS, (n,))
    p = (phase + np.cumsum(dt)) % 1.0
    v = 2 * p - 1
    a, b = p < dt, p > 1 - dt
    x = p[a] / dt[a]
    v[a] -= 2 * x - x * x - 1
    x = (p[b] - 1) / dt[b]
    v[b] -= x * x + 2 * x + 1
    return v

def spectral(x, curve):
    """Filtro de fase cero: multiplica el espectro por curve(frecuencias)."""
    n = len(x)
    m = next_fast_len(n + 4096, real=True)
    return irfft(rfft(x, m) * curve(rfftfreq(m, 1 / FS)), m)[:n]

def lowpass(c, order=2):
    return lambda f: 1 / np.sqrt(1 + (f / c) ** (2 * order))

def highpass(c, order=2):
    return lambda f: 1 - 1 / np.sqrt(1 + (f / c) ** (2 * order))

def peaks(*bands, base=1.0):
    """Suma de resonancias (hz, ganancia, ancho en octavas) sobre una base."""
    def curve(f):
        o = np.log2(np.maximum(f, 1))
        return base + sum(g * np.exp(-.5 * ((o - np.log2(c)) / w) ** 2) for c, g, w in bands)
    return curve

def band(lo, hi):
    return lambda f: highpass(lo)(f) * lowpass(hi)(f)

def sweep(x, cut, order=2):
    """Paso bajo con corte variable: funde versiones con cortes fijos (en fase, sin cancelar)."""
    n, lc = len(x), np.log2(np.clip(cut, 40, 18000))
    k = max(2, int(np.ceil((lc.max() - lc.min()) * 2)) + 1)
    grid = np.linspace(lc.min(), lc.max() + 1e-6, k)
    m = next_fast_len(n + 4096, real=True)
    spec, f = rfft(x, m), rfftfreq(m, 1 / FS)
    pos, out = (lc - grid[0]) / (grid[1] - grid[0]), np.zeros(n)
    for i, g in enumerate(grid):
        w = np.clip(1 - np.abs(pos - i), 0, 1)
        out += w * irfft(spec * lowpass(2 ** g, order)(f), m)[:n]
    return out

def pan(mono, p):
    a = (np.clip(p, -1, 1) + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)])

def sustain(t, length, attack, release):
    env = 1 - np.exp(-t / attack)
    return env * np.where(t > length, np.exp(-(t - length) / release), 1)

def hall():
    """Respuesta de sala: reflexiones tempranas y cola que pierde antes los agudos."""
    t, out = times(2.6), []
    for ch in range(2):
        r = rng("hall", ch)
        ir = sum(spectral(r.normal(0, 1, len(t)), band(lo, hi)) * 10 ** (-3 * t / rt) for lo, hi, rt in ((160, 700, 2.1), (700, 3000, 1.8), (3000, 9000, 1.0)))
        ir *= np.clip(t / .03, 0, 1)
        for _ in range(9):
            ir[int(r.uniform(.004, .06) * FS)] += r.choice((-1, 1)) * r.uniform(4, 9)
        out.append(np.concatenate([np.zeros(int(.018 * FS)), ir / np.sqrt((ir ** 2).sum())]))
    return np.stack(out)

def rms_db(x):
    return 10 * np.log10((x ** 2).mean() + 1e-12)

IMA_STEP = np.array([
    7, 8, 9, 10, 11, 12, 13, 14, 16, 17, 19, 21, 23, 25, 28, 31, 34, 37, 41, 45, 50, 55, 60, 66, 73, 80, 88, 97,
    107, 118, 130, 143, 157, 173, 190, 209, 230, 253, 279, 307, 337, 371, 408, 449, 494, 544, 598, 658, 724, 796,
    876, 963, 1060, 1166, 1282, 1411, 1552, 1707, 1878, 2066, 2272, 2499, 2749, 3024, 3327, 3660, 4026, 4428, 4871,
    5358, 5894, 6484, 7132, 7845, 8630, 9493, 10442, 11487, 12635, 13899, 15289, 16818, 18500, 20350, 22385, 24623,
    27086, 29794, 32767])

IMA_INDEX = np.array([-1, -1, -1, -1, 2, 4, 6, 8])

def ima_encode(x, index):
    """x: (bloques, canales, BLOCK). Codifica todos los bloques a la vez."""
    pred, first = x[:, :, 0].copy(), index.copy()
    codes = np.zeros(x.shape, np.uint8)
    for i in range(x.shape[2]):
        step = IMA_STEP[index]
        diff = x[:, :, i] - pred
        mag = np.minimum(np.abs(diff) * 4 // step, 7)
        delta = (step >> 3) + ((mag & 4) > 0) * step + ((mag & 2) > 0) * (step >> 1) + ((mag & 1) > 0) * (step >> 2)
        pred = np.clip(pred + np.where(diff < 0, -delta, delta), -32768, 32767)
        index = np.clip(index + IMA_INDEX[mag], 0, 88)
        codes[:, :, i] = mag | (diff < 0) * 8
    return codes, first, index


def write_bin(pcm, path, loop_samples):
    """pcm: (muestras, 2) int16. El bucle son las ultimas loop_samples muestras."""
    assert loop_samples % BLOCK == 0, "el bucle debe ser multiplo del bloque"
    count = len(pcm) // BLOCK
    start = count - loop_samples // BLOCK
    x = pcm[:count * BLOCK].astype(np.int64).reshape(count, BLOCK, 2).transpose(0, 2, 1)
    index = np.full((count, 2), 40)
    for _ in range(3):                          # el paso inicial, del bloque anterior
        codes, first, last = ima_encode(x, index)
        index = np.vstack([first[:1], last[:-1]])
    codes, first, _ = ima_encode(x, index)
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHHHIII40x", MAGIC, 1, 2, BLOCK, 0, FS, count, start))
        for b in range(count):
            for c in range(2):
                f.write(struct.pack("<hBB", int(x[b, c, 0]), int(first[b, c]), 0))
            f.write((codes[b, 0] | codes[b, 1] << 4).tobytes())
    print(f"{path}: {count} bloques, bucle desde el {start}, {os.path.getsize(path) / 1e6:.1f} MB")


def to_pcm(x):
    """Estereo float (2, n) -> int16 (n, 2) con dither triangular."""
    return np.clip(np.round(x.T * 32767 + rng("dither").triangular(-1, 0, 1, x.T.shape)), -32768, 32767).astype("<i2")


def write_wav(pcm, path):
    with wave.open(path, "wb") as w:
        w.setnchannels(2), w.setsampwidth(2), w.setframerate(FS)
        w.writeframes(pcm.tobytes())
