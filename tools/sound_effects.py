"""sound_effects.py — Efectos de sonido del juego, sintetizados: assets/sfx/<efecto>.bin.

Cada efecto es una función que devuelve la onda mono; SFX dice su volumen (sonoridad
aproximada con el filtro K, sobre la parte que suena) y va en el orden de WgSfx
(src/psp/audio.h). Formato: src/core/sfx.h (PCM de 16 bits, mono, 44,1 kHz).
"""
import struct

import numpy as np
from music_lib import FS, band, highpass, hz, lowpass, rng, saw, spectral, times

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


# --- Curación: el escáner del Telar --------------------------------------------------
def bell(f0, decay, r):
    """Campana de cristal: parciales casi armónicos que se apagan antes cuanto más agudos."""
    t = times(decay * 1.6)
    x = sum(a * np.sin(2 * np.pi * f0 * m * t + r.uniform(0, 6)) * np.exp(-t / (decay * d))
            for m, a, d in ((1, 1, 1), (2.01, .45, .5), (3.0, .2, .35), (4.17, .12, .2)))
    return x * np.clip(t / .001, 0, 1) * np.clip((len(t) / FS - t) / .05, 0, 1)


def heal():
    """Dos bips, un barrido que sube ~2,5 octavas mientras la máquina escanea y un acorde de
    sol mayor en campanas que lo confirma."""
    n = int(2.8 * FS)
    r = rng("scanner")
    x = np.zeros(n)
    for s in (0, .12):
        t = times(.07)
        x += at(np.sin(2 * np.pi * 1568 * t) * steps_env(len(t), (10, 10, 8, 4), .018), s, n) * .5
    t = times(.85)
    f = 260 * 2 ** (np.linspace(0, 2.5, len(t)) ** 1.3)
    ph = 2 * np.pi * np.cumsum(f) / FS
    sweep = (np.sin(ph) + .35 * np.sin(2 * ph) + .15 * np.sin(3 * ph)) * (.55 + .45 * np.sin(2 * np.pi * 14 * t) ** 2)
    sweep *= np.clip(t / .1, 0, 1) * np.clip((.85 - t) / .08, 0, 1) * (.5 + .5 * t / .85)
    x += at(sweep, .28, n) * .35
    x += at(spectral(r.normal(0, 1, len(t)), band(2000, 7000)) * np.clip(t / .85, 0, 1) ** 2 * np.clip((.85 - t) / .05, 0, 1), .28, n) * .05
    for k, (note, d) in enumerate(((79, 1.0), (83, .9), (86, .8), (91, .7))):   # sol, si, re, sol, casi a la vez
        x += at(bell(hz(note), d, rng("bell", k)), 1.13 + .03 * k, n) * .35
    return x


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


SFX = {"cursor": (cursor, -22.0), "door": (door, -21.0), "heal": (heal, -20.15)}     # mismo orden que WgSfx
