"""sound_effects.py — Efectos de sonido del juego, sintetizados: assets/sfx/<efecto>.bin.

Cada efecto es una función que devuelve la onda mono; SFX dice su volumen (sonoridad
aproximada con el filtro K, sobre la parte que suena) y va en el orden de WgSfx
(src/psp/audio.h). Formato: src/core/sfx.h (PCM de 16 bits, mono, 44,1 kHz).
"""
import struct

import numpy as np
from music_lib import FS, highpass, lowpass, saw, spectral, times

MAGIC = 0x46534757                 # "WGSF"


def at(x, secs, n):
    """Coloca x a partir de secs en un buffer de n muestras."""
    out = np.zeros(n)
    i = int(secs * FS)
    out[i:i + len(x)] += x[:n - i]
    return out


# --- Cursor: dos pitidos cuadrados (la 5 y mi 6) -----------------------------------
def cursor():
    t = times(.09)
    f = np.where(t < .035, 880.0, 1318.5)
    ph = 2 * np.pi * np.cumsum(f) / FS
    x = sum(np.sin(k * ph) / k for k in range(1, 12, 2) if k * 1318.5 < 15000)   # cuadrada sin aliasing
    env = np.clip(t / .001, 0, 1) * np.where(t < .035, 1, np.exp(-(t - .035) / .02))
    return x * env * .8


# --- Puerta: pestillo y «chss», al estilo de las consolas portátiles de 8 bits ---------
def pulse(freq, n, duty=.5):
    """Onda de pulso sin aliasing: diferencia de dos sierras desfasadas."""
    return (saw(freq, n, 0) - saw(freq, n, duty)) * .5


def lfsr_noise(clock, n):
    """Ruido de registro de desplazamiento de 15 bits, con su reloj en Hz."""
    steps = np.floor(np.cumsum(np.full(n, clock / FS))).astype(int)
    reg, out = 0x7FFF, np.empty(steps[-1] + 1)
    for i in range(len(out)):
        out[i] = 1 - 2 * (reg & 1)
        reg = (reg >> 1) | (((reg ^ (reg >> 1)) & 1) << 14)
    return out[steps]


def steps_env(n, levels, step_secs):
    """Envolvente a escalones, como un volumen de 4 bits (0..15)."""
    idx = np.minimum(np.arange(n) // int(step_secs * FS), len(levels) - 1)
    return np.asarray(levels, float)[idx] / 15


def door():
    n = int(.34 * FS)
    x = np.zeros(n)
    for s, f in ((0, 196.0), (.045, 147.0)):                                    # clac-clac del pestillo
        m = int(.035 * FS)
        x += at(pulse(f, m, .25) * steps_env(m, (13, 10, 6, 3), .008), s, n) * .8
    m = int(.24 * FS)
    x += at(lfsr_noise(9000, m) * steps_env(m, (11, 9, 8, 6, 5, 4, 3, 2, 1, 0), .024), .09, n) * .55
    return spectral(x, lowpass(12000, 2))


# --- Volumen y formato ------------------------------------------------------------
def kweighted_db(x):
    """Sonoridad aproximada (filtro K) sobre la parte que suena, en ventanas de 50 ms."""
    y = spectral(x, lambda f: highpass(60, 1)(f) * (1 + .58 * (1 - 1 / np.sqrt(1 + (f / 1500) ** 4))))
    win = int(.05 * FS)
    m = np.convolve(y ** 2, np.ones(win) / win, "same")
    return 10 * np.log10(m[m > m.max() * .01].mean())


def render(name):
    """Onda normalizada a su volumen, en int16; falla si el pico pasa de -1 dBFS."""
    fn, target = SFX[name]
    x = fn()
    x[-int(.005 * FS):] *= np.linspace(1, 0, int(.005 * FS))      # acaba en cero: cortar ahí no chasquea
    x = x / np.abs(x).max()
    x *= 10 ** ((target - kweighted_db(x)) / 20)
    assert np.abs(x).max() < 10 ** (-1 / 20), f"{name}: el pico pasa de -1 dBFS"
    return np.round(x * 32767).astype("<i2")


def write_bin(pcm, path):
    with open(path, "wb") as f:
        f.write(struct.pack("<IHHII16x", MAGIC, 1, 1, FS, len(pcm)))
        f.write(pcm.tobytes())


SFX = {"cursor": (cursor, -22.0), "door": (door, -21.0)}     # mismo orden que WgSfx
