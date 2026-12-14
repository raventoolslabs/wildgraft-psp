"""sound_effects.py — Efectos de sonido del juego, sintetizados: assets/sfx/<efecto>.bin.

Cada efecto es una función que devuelve la onda mono; SFX dice su volumen (sonoridad
aproximada con el filtro K, sobre la parte que suena) y va en el orden de WgSfx
(src/psp/audio.h). Formato: src/core/sfx.h (PCM de 16 bits, mono, 44,1 kHz).
"""
import struct

import numpy as np
from scipy.signal import fftconvolve

from music_lib import FS, band, highpass, lowpass, rng, spectral, times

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


# --- Puerta: picaporte de latón y bisagra -----------------------------------------
def metal_tick(r, modes, decay=.03, bright=1.0, secs=.12):
    """Golpe metálico corto: ruido de impacto que excita modos inarmónicos de una pieza de latón."""
    t = times(secs)
    hit = spectral(r.normal(0, 1, len(t)), band(1500, 9000)) * np.exp(-t / .0015) * bright
    ring = sum(a * np.sin(2 * np.pi * f * t + r.uniform(0, 6)) * np.exp(-t / (decay * d)) for f, a, d in modes)
    return (hit * .5 + ring) * np.clip(t / .0003, 0, 1)


def wood_knock(r, f0=240, decay=.035, secs=.15):
    """La hoja que vibra con el golpe: da peso en altavoces pequeños."""
    t = times(secs)
    x = np.sin(2 * np.pi * f0 * t) * np.exp(-t / decay) + .5 * np.sin(2 * np.pi * f0 * 2.3 * t) * np.exp(-t / (decay * .6))
    x += spectral(r.normal(0, 1, len(t)), band(200, 1500)) * np.exp(-t / .006) * .7
    return x * np.clip(t / .0005, 0, 1)


def slide(r, secs, lo, hi):
    """Roce del pestillo al salir del cerradero."""
    t = times(secs)
    return spectral(r.normal(0, 1, len(t)), band(lo, hi)) * np.sin(np.pi * t / secs) ** 2


def resonator(modes, secs=.08):
    """Respuesta de un cuerpo con resonancias fijas (frecuencia, amplitud, caída en s)."""
    t = times(secs)
    return sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t / d) for f, a, d in modes)


# Resonancias fijas: no siguen la velocidad del roce, así que la bisagra no «canta» como un animal.
WOOD_DOOR = ((175, .45, .02), (330, .8, .02), (610, .8, .014), (1040, .6, .01), (1730, .4, .007))
HINGE_PIN = ((2350, .5, .006), (3870, .35, .004), (5600, .2, .003))


def hinge(r, secs, rates, body=WOOD_DOOR, pin=HINGE_PIN, jitter=.3, pin_level=1.0):
    """Crujido por agarre y deslizamiento: chasquidos sueltos e irregulares, unas decenas por
    segundo (por debajo de donde el oído oye un tono), que hacen sonar la madera y el pernio."""
    n = int(secs * FS)
    pulses = np.zeros(n)
    knots = np.linspace(0, 1, len(rates))
    pos = 0.0
    while True:
        u = pos / n
        pos += FS / np.interp(u, knots, rates) * max(.3, 1 + jitter * r.normal())
        if pos >= n:
            break
        if r.random() < .12:                                    # a veces el roce se salta un agarre
            continue
        pulses[int(pos)] += np.sin(np.pi * u) ** .5 * r.uniform(.4, 1) * r.choice((-1, 1))
    x = fftconvolve(pulses, resonator(body), "full")[:n] + pin_level * fftconvolve(pulses, resonator(pin, .02), "full")[:n]
    rasp = spectral(r.normal(0, 1, n), band(1500, 6000)) * np.sin(np.pi * np.arange(n) / n) * .04
    return x + rasp * pin_level


def swing(r, secs):
    """Aire que mueve la hoja al abrirse."""
    t = times(secs)
    return spectral(r.normal(0, 1, len(t)), band(120, 700)) * np.sin(np.pi * t / secs) ** 2


def door():
    r, n = rng("door_latch"), int(.8 * FS)
    brass = ((2150, 1, 1), (3420, .6, .7), (5070, .35, .45), (6630, .2, .3))
    x = at(metal_tick(r, brass, .025) * .7 + wood_knock(r, 260, .02)[:int(.12 * FS)] * .5, 0, n)          # baja la manilla
    x += at(slide(r, .05, 1200, 5000) * .25, .03, n)                                                     # sale el pestillo
    x += at(metal_tick(r, ((1650, 1, 1), (2780, .5, .6), (4300, .3, .4)), .02) * .6, .08, n)          # suelta del cerradero
    x += at(hinge(r, .4, (30, 65, 45, 25)), .14, n) * .9
    x += at(swing(r, .5), .14, n) * .12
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


SFX = {"cursor": (cursor, -22.0), "door": (door, -21.1)}     # mismo orden que WgSfx
