#!/usr/bin/env python3
"""build_music.py — Tema de combate: partitura y sintesis -> assets/music/battle.bin.

Uso: python3 tools/build_music.py [--wav escucha.wav]
Necesita numpy y scipy (sudo apt install python3-numpy python3-scipy). Tarda ~1 min;
el .bin va en el repo, asi que solo hace falta al cambiar la musica.

Linea de tiempo: intro (2 compases) + bucle (48) + los 4 primeros compases otra vez.
El reproductor vuelve del final al compas 5 del bucle: ahi ya no queda cola de la
intro y las dos vueltas son identicas, asi que el empalme no se oye.

Formato (src/core/adpcm.h): cabecera MusicHeader y bloques IMA ADPCM estereo, cada
uno con su estado inicial, para poder saltar a cualquiera.
"""
import argparse
import functools
import os
import struct
import wave
import zlib

import numpy as np
from scipy import ndimage, signal
from scipy.fft import irfft, next_fast_len, rfft, rfftfreq

FS = 44100
STEP = 4410                      # semicorchea a 150 BPM: exacta en muestras
BAR = 16 * STEP
INTRO, LOOP, OVERLAP = 2, 48, 4  # compases
LOOP_START, LOOP_END = (INTRO + OVERLAP) * BAR, (INTRO + LOOP + OVERLAP) * BAR
DEST = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "music", "battle.bin")
TOTAL = LOOP_END + 2 * BAR     # margen: los filtros no ven el borde; se recorta al guardar

# pista: (ganancia, envio a la reverberacion)
MIX = {
    "ostinato": (1.35, .20), "bajo": (1.05, .08), "trompas": (1.20, .30), "trompetas": (1.05, .28),
    "cuerdas": (.62, .36), "coro": (1.10, .45), "guitarra": (.070, .06), "taikos": (.42, .24),
    "caja": (.46, .20), "platos": (.75, .16), "efectos": (.55, .40),
}


# --- Utilidades -------------------------------------------------------------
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


# --- Instrumentos: devuelven estereo (2, n) y se guardan en cache ---------------
@functools.lru_cache(None)
def spiccato(note, decay, bright, level, take):
    """Cuerda corta: 8 interpretes desafinados y desfasados, con ruido de arco."""
    r, t = rng("spic", note, take), times(decay * 7 + .03)
    n, f0 = len(t), hz(note)
    sides = [np.zeros(n), np.zeros(n)]
    for p in range(8):
        late = r.uniform(0, .006)
        tt = np.maximum(t - late, 0)
        env = np.clip(tt / .005, 0, 1) * np.exp(-np.maximum(tt - .022, 0) / (decay * r.uniform(.85, 1.15)))
        v = saw(f0 * 2 ** (r.normal(0, 6) / 1200), n, r.random()) * env
        v += r.normal(0, .45, n) * np.exp(-tt / .014) * (tt > 0)
        sides[p % 2] += v
        sides[1 - p % 2] += v * .35
    cut = f0 * 1.6 + bright * (.3 + .7 * level) * np.exp(-t / (decay * 1.3))
    body = peaks((290, .5, .35), (560, .5, .3), (2600, .7, .5))
    return np.stack([spectral(sweep(s, cut), lambda f: highpass(f0 * .7)(f) * body(f)) for s in sides]) * .07


@functools.lru_cache(None)
def brass(note, steps, level, bright, take):
    """Metales: el brillo sigue a la intensidad; ataque desde abajo y vibrato tardio."""
    r, length = rng("brass", note, steps, bright, take), steps * STEP / FS - .03
    t = times(length + .55)
    n, f0, out = len(t), hz(note), np.zeros((2, len(t)))
    env = sustain(t, length, .020, .09) * (.76 + .24 * np.exp(-t / .18))
    for p in range(5):
        vib = np.clip((t - .25) / .4, 0, 1) * .12 * np.sin(2 * np.pi * r.uniform(4.8, 5.6) * t + r.uniform(0, 6))
        scoop = -r.uniform(.25, .6) * np.exp(-t / .025)
        v = saw(hz(note + r.normal(0, .045) + vib + scoop), n, r.random())
        out += pan(v, (p - 2) * .22)
    cut = f0 * 1.2 + bright * (env * (.4 + .6 * level)) ** 1.6
    body = peaks((480, .55, .35), (1250, .7, .35), (2500, .45, .4)) if bright < 4500 else peaks((1150, .6, .4), (2700, .9, .5))
    out = np.stack([spectral(sweep(c, cut), body) for c in out]) * .16
    return np.tanh(out * 1.3) * env * .40


@functools.lru_cache(None)
def choir(note, steps, vowel, take):
    """Coro: 10 voces con vibrato propio por un banco de formantes (0 = "oh", 1 = "ah")."""
    r, length = rng("choir", note, steps, take), steps * STEP / FS - .03
    t = times(length + 1.1)
    n, out = len(t), np.zeros((2, len(t)))
    for p in range(10):
        vib = .20 * np.sin(2 * np.pi * r.uniform(4.6, 6.2) * t + r.uniform(0, 6)) * np.clip(t / .3, .2, 1)
        drift = np.interp(t, np.linspace(0, t[-1], 6), r.normal(0, .05, 6))
        v = saw(hz(note + r.normal(0, .08) + vib + drift - .35 * np.exp(-t / .05)), n, r.random())
        out += pan(v + r.normal(0, .10, n), (p - 4.5) / 4.5)
    oh, ah = (420, 800, 2550, 3300), (760, 1180, 2800, 3600)
    forms = [(o + (a - o) * vowel, g, w) for o, a, g, w in zip(oh, ah, (1, .75, .42, .30), (.22, .20, .13, .13))]
    shape = peaks(*forms, base=.05)
    out = np.stack([spectral(c, lambda f: shape(f) * lowpass(5200, 1)(f) * highpass(150)(f)) for c in out])
    return out * sustain(t, length, .075, .20) * .085


@functools.lru_cache(None)
def strings(note, steps, trem, take):
    """Violines mantenidos; trem = arco rapido en fusas."""
    r, length = rng("str", note, steps, take), steps * STEP / FS - .02
    t = times(length + .6)
    n, out = len(t), np.zeros((2, len(t)))
    for p in range(8):
        vib = .13 * np.sin(2 * np.pi * r.uniform(5, 6.3) * t + r.uniform(0, 6))
        v = saw(hz(note + r.normal(0, .06) + vib), n, r.random()) + r.normal(0, .16, n)
        if trem:
            k = ((t + r.uniform(0, .012)) * FS % (STEP / 2)) / (STEP / 2)
            v = v * (.35 + .65 * np.sin(np.pi * k))
        out += pan(v, (p - 3.5) / 4)
    body = peaks((620, .4, .4), (2700, .7, .5))
    out = np.stack([spectral(c, lambda f: body(f) * lowpass(6500)(f) * highpass(300)(f)) for c in out])
    return out * sustain(t, length, .045, .12) * .07


@functools.lru_cache(None)
def pluck(note, steps, mute, take):
    """Cuerda pulsada (Karplus-Strong) en limpio, mono; la distorsion va en la pista."""
    r, length = rng("pluck", note, steps, mute, take), steps * STEP / FS
    n, period = int((length + .03) * FS), FS / hz(note) - .5
    d, fr, fb = int(period), period % 1, .962 if mute else .995
    x = np.zeros(n)
    x[:d] = spectral(r.uniform(-1, 1, d), lowpass(3800, 1))
    a = np.zeros(d + 3)
    a[0], a[d], a[d + 1], a[d + 2] = 1, -fb * .5 * (1 - fr), -fb * .5, -fb * .5 * fr
    t = np.arange(n) / FS
    return signal.lfilter([1.0], a, x) * np.where(t > length, np.exp(-(t - length) / .004), 1)


@functools.lru_cache(None)
def taiko(f0, decay, take):
    """Tres interpretes casi a la vez, con cuerpo medio para que se oiga en la PSP."""
    r, t = rng("taiko", f0, take), times(decay * 6)
    out = np.zeros((2, len(t)))
    for p in range(3):
        f = f0 * r.uniform(.95, 1.05) * (1 + 1.0 * np.exp(-t / .020))
        ph = 2 * np.pi * np.cumsum(f) / FS
        x = np.sin(ph) * np.exp(-t / decay) + .65 * np.sin(1.59 * ph) * np.exp(-t / (decay * .5)) \
            + .45 * np.sin(2.92 * ph) * np.exp(-t / (decay * .25)) + .25 * np.sin(4.1 * ph) * np.exp(-t / (decay * .12))
        x += spectral(r.normal(0, 1, len(t)), band(120, 1100)) * np.exp(-t / .028) * 1.1
        x += spectral(r.normal(0, 1, len(t)), band(1800, 5500)) * np.exp(-t / .006) * 1.4
        x = np.tanh(x * 1.5) * np.clip(t / .0007, 0, 1)
        out += pan(np.roll(x, int(r.uniform(0, .008) * FS) if p else 0), (p - 1) * .4)
    return out * .35


@functools.lru_cache(None)
def snare(take):
    r, t = rng("snare", take), times(.9)
    ph = np.cumsum(1 + .5 * np.exp(-t / .010)) / FS * 2 * np.pi
    body = (np.sin(186 * ph) + .6 * np.sin(331 * ph)) * np.exp(-t / .055)
    wires = .75 * np.exp(-t / .065) + .25 * np.exp(-t / .17)
    return np.stack([np.tanh(1.5 * (.7 * body + .55 * wires * spectral(r.normal(0, 1, len(t)), band(1100, 9500)))) for _ in "LR"]) * .42


@functools.lru_cache(None)
def kick(take):
    r, t = rng("kick", take), times(.5)
    x = np.sin(2 * np.pi * np.cumsum(54 + 140 * np.exp(-t / .017)) / FS) * np.exp(-t / .08)
    x += spectral(r.normal(0, 1, len(t)), band(2000, 6000)) * np.exp(-t / .005)
    return pan(np.tanh(x * 1.8) * .6, 0)


@functools.lru_cache(None)
def hat(decay, take):
    r, t = rng("hat", decay, take), times(decay * 7)
    return pan(spectral(r.normal(0, 1, len(t)), band(6500, 15000)) * np.exp(-t / decay) * .35, .3)


@functools.lru_cache(None)
def crash(decay, take):
    t, out = times(decay * 5), []
    for ch in range(2):
        r = rng("crash", take, ch)
        metal = sum(np.sin(2 * np.pi * r.uniform(2500, 11000) * t + 3 * np.sin(2 * np.pi * r.uniform(300, 1900) * t)) for _ in range(9))
        x = spectral(r.normal(0, 1, len(t)) + metal * .14, highpass(2600))
        out.append(sweep(x, 4500 + 11000 * np.exp(-t / (decay * .5))) * (np.exp(-t / decay) + .6 * np.exp(-t / .05)) * np.clip(t / .0015, 0, 1))
    return np.stack(out) * .30


@functools.lru_cache(None)
def riser(steps):
    """Subida de ruido que muere en el golpe siguiente."""
    r, n = rng("riser", steps), steps * STEP
    u = np.arange(n) / n
    e = u ** 2.6 * np.clip((1 - u) * 60, 0, 1)
    return np.stack([spectral(sweep(r.normal(0, 1, n), 500 + 10000 * u * u), highpass(450)) * e for _ in "LR"]) * .30


@functools.lru_cache(None)
def braam(root, steps):
    """Golpe grave de metales saturados."""
    r, length = rng("braam", root), steps * STEP / FS
    t = times(length + 1)
    env = sustain(t, length, .014, .2) * (.3 + .7 * np.exp(-t / (length * .45)))
    out = []
    for ch in range(2):
        x = sum(saw(hz(root + i + r.normal(0, .07)), len(t), r.random()) * g for i, g in ((0, .8), (12, 1), (12, 1), (19, .7), (24, .9), (24, .9), (31, .6)))
        out.append(spectral(np.tanh(sweep(x, 200 + 3200 * env ** 2) * .55), highpass(50)) * env)
    return np.stack(out) * .40


# --- Partitura --------------------------------------------------------------
PC = dict(C=0, Db=1, D=2, Eb=3, E=4, F=5, Gb=6, G=7, Ab=8, A=9, Bb=10, B=11)
CHORDS = (
    "Dm Dm Bb Dm Eb Dm Gm A "                                           # 1-8   acecho
    "Dm Bb F C Dm Bb Gm A  Dm Bb F C Gm Bb Eb A "                       # 9-24  tema
    "Dm Eb Eo F Bb Bo C C "                                             # 25-32 cerco: el bajo sube
    "Fm Db Ab Eb Fm Db Bbm C  Db Eb Fm Fm Gm Bb Eb A"                   # 33-48 climax y vuelta
).split()

# compas: [(nota MIDI, semicorcheas)...]
THEME = {
    9: [(62, 6), (69, 6), (67, 2), (69, 2)], 10: [(70, 6), (69, 2), (65, 8)],
    11: [(69, 6), (72, 6), (70, 2), (69, 2)], 12: [(67, 10), (64, 2), (65, 2), (67, 2)],
    13: [(69, 6), (74, 6), (72, 2), (74, 2)], 14: [(74, 6), (72, 2), (70, 8)],
    15: [(70, 6), (69, 2), (67, 4), (70, 4)], 16: [(69, 8), (73, 4), (76, 4)],
    17: [(74, 6), (69, 6), (67, 2), (69, 2)], 18: [(70, 6), (74, 2), (77, 8)],
    19: [(77, 4), (76, 2), (72, 2), (69, 4), (72, 4)], 20: [(76, 6), (74, 2), (72, 4), (67, 4)],
    21: [(70, 4), (74, 4), (79, 6), (77, 2)], 22: [(77, 6), (74, 2), (70, 4), (74, 4)],
    23: [(75, 6), (74, 2), (70, 4), (67, 4)], 24: [(69, 4), (73, 4), (76, 8)],
    33: [(65, 6), (72, 6), (70, 2), (72, 2)], 34: [(73, 6), (72, 2), (68, 8)],
    35: [(72, 6), (75, 6), (73, 2), (72, 2)], 36: [(70, 10), (67, 2), (68, 2), (70, 2)],
    37: [(72, 6), (77, 6), (75, 2), (77, 2)], 38: [(77, 6), (75, 2), (73, 8)],
    39: [(73, 6), (72, 2), (70, 4), (73, 4)], 40: [(72, 8), (76, 4), (79, 4)],
    41: [(77, 6), (80, 2), (77, 4), (73, 4)], 42: [(79, 6), (77, 2), (75, 4), (70, 4)],
    43: [(72, 6), (77, 6), (79, 2), (80, 2)], 44: [(80, 4), (79, 4), (77, 8)],
    45: [(79, 6), (77, 2), (74, 4), (70, 4)], 46: [(77, 6), (74, 2), (70, 8)],
    47: [(75, 6), (74, 2), (70, 4), (67, 4)], 48: [(76, 4), (73, 4), (69, 4), (76, 4)],
}
# Trompas graves: motivo de semitono en el acecho, subida cromatica en el cerco
CALL = {
    3: [(62, 6), (63, 2), (62, 8)], 4: [(57, 16)], 5: [(63, 6), (65, 2), (63, 8)], 6: [(62, 6), (57, 10)],
    7: [(62, 6), (63, 2), (62, 4), (58, 4)], 8: [(61, 8), (64, 8)],
    25: [(62, 16)], 26: [(63, 16)], 27: [(64, 16)], 28: [(65, 16)], 29: [(65, 8), (70, 8)],
    30: [(71, 8), (74, 8)], 31: [(72, 8), (76, 8)], 32: [(79, 16)],
}
ACCENTS = (0, 3, 6, 8, 11, 14)          # 3+3+2
ARP = (0, 2, 3, 0, 2, 3, 4, 3, 0, 2, 3, 0, 2, 3, 4, 2)


def chord(name):
    q = name[-1]
    root = PC[name.rstrip("mo")]
    return root, (4 if q not in "mo" else 3), (6 if q == "o" else 7)


def fit(pc, low):
    """Nota de esa clase de altura dentro de la octava que empieza en low."""
    return low + (pc - low) % 12


class Score:
    def __init__(self, length):
        self.n = length
        self.tracks = {k: np.zeros((2, length)) for k in MIX}

    def put(self, track, at, sound, gain=1.0, p=None):
        if p is not None:                       # balance suave sobre un sonido ya estereo
            sound = sound * np.array([[min(1, 1 - p)], [min(1, 1 + p)]])
        e = min(at + sound.shape[1], self.n)
        if e > at:
            self.tracks[track][:, at:e] += sound[:, :e - at] * gain

    def power(self, at, root, steps, gain, mute, take):
        for ch in range(2):                     # dos tomas: una por canal
            for iv, g in ((0, 1), (7, .85)) + (() if mute else ((12, .6),)):
                s, o = pluck(root + iv, steps, mute, take % 4 + 4 * ch), at + 90 * ch + 3 * iv
                e = min(o + len(s), self.n)
                self.tracks["guitarra"][ch, o:e] += s[:e - o] * g * gain


def write_loop(sc):
    for b, name in enumerate(CHORDS, 1):
        t0, (root, third, fifth) = (b - 1) * BAR, chord(name)
        sec, pos = next((s, b - f) for s, f in (("D", 33), ("C", 25), ("B", 9), ("A", 1)) if b >= f)
        full, grow, late_b = sec in "BD", pos / 7 if sec == "C" else 0, sec == "B" and pos >= 8
        at = lambda step: t0 + step * STEP

        # Ostinato de cuerdas
        r = fit(root, 57)
        tone = (r, r + third, r + fifth, r + 12, r + 12 + third)
        level = {"A": .50 + .04 * pos, "B": .72, "C": .30 + .62 * grow, "D": .85}[sec]
        for i in range(16):
            acc = i in ACCENTS
            if sec == "C" and pos < 4 and not acc and i % 2:
                continue
            v, note, take = level * (1 if acc else .52), tone[ARP[i]], (b * 5 + i) % 4
            q = round(v, 1)
            sc.put("ostinato", at(i), spiccato(note, .075, 6500, q, take), v, -.4)
            sc.put("ostinato", at(i), spiccato(note - 12, .085, 4300, q, take), v * .85, .4)
            if sec == "D" or late_b:
                sc.put("ostinato", at(i), spiccato(note + 12, .06, 8000, q, take), v * .55, -.6)
        low = fit(root, 33)
        for i, s in enumerate(ACCENTS):
            v = {"A": .70, "B": .95, "C": .50 + .45 * grow, "D": 1}[sec] * (1 if i == 0 else .78)
            sc.put("bajo", at(s), spiccato(low, .15, 1900, 1, i % 4), v)
            sc.put("bajo", at(s), spiccato(low + 12, .13, 3000, 1, i % 4), v * .9)

        if full:
            g = fit(root, 36)
            for i, s in enumerate((0, 2, 3, 4, 6, 8, 10, 11, 12, 14)):
                is_open = s in (0, 6) or (s == 12 and sec == "D")
                sc.power(at(s), g, 1.9 if is_open else .8, .95 if is_open else .7, not is_open, b + i)

        # Coro y acordes de metal
        if sec in "CD" or late_b:
            v = {"B": .50, "C": .32 + .58 * grow, "D": .95}[sec]
            vowel = {"B": .6, "C": round(.2 + .6 * grow, 1), "D": 1.0}[sec]
            q = fit(root, 53)
            for i, n in enumerate((q - 12, q, q + third, q + fifth)):
                sc.put("coro", t0, choir(n, 16, vowel, i), v * (1 if i else .7), (i - 1.5) * .25)
            if sec == "D":
                sc.put("coro", t0, choir(fit(root + fifth, 65), 16, vowel, 5), v * .8)
        if sec == "D" or late_b:
            q = fit(root, 50)
            for s in ((0, 6, 12) if sec == "D" else (0, 6)):
                for n, p in ((q, -.4), (q + third, 0), (q + fifth, .4)):
                    sc.put("trompas", at(s), brass(n, 2.6, .7, 2900, s % 4), .40, p)

        # Violines agudos
        if sec == "A":
            sc.put("cuerdas", t0, strings(81, 16, True, b % 3), .34 + .02 * pos, .4)
            if b in (5, 7, 8):
                sc.put("cuerdas", t0, strings(82, 16, True, b % 3), .40, -.4)
        elif sec == "C":
            q = fit(root, 74)
            for n, p in ((q, .4), (q + third, -.4)):
                sc.put("cuerdas", t0, strings(n, 16, True, b % 3), .30 + .6 * grow, p)
        elif sec == "D":
            sc.put("cuerdas", t0, strings(fit(root + fifth, 79), 16, True, b % 3), .40, .4)

        write_drums(sc, b, sec, pos, at)

    for part, is_theme in ((THEME, True), (CALL, False)):
        for b, notes in part.items():
            pos = (b - 1) * BAR
            for k, (n, ln) in enumerate(notes):
                if is_theme:
                    top = b >= 33
                    sc.put("trompas", pos, brass(n, ln, 1.0, 3900, k % 3), .92, -.2)
                    sc.put("trompas", pos, brass(n - 12, ln, .8, 2700, k % 3), .58, .25)
                    if b >= 17:
                        sc.put("trompetas", pos, brass(n, ln, .9, 6500, k % 3), .95 if top else .65, .3)
                    if top:
                        sc.put("cuerdas", pos, strings(n + 12, ln, False, k % 3), .85, -.2)
                else:
                    v = .62 if b < 9 else .42 + .07 * (b - 25)
                    sc.put("trompas", pos, brass(n, ln, .8, 2900, k % 3), v, -.3)
                    sc.put("trompas", pos, brass(n - 12, ln, .7, 2500, k % 3), v * .85, .3)
                pos += ln * STEP


def write_drums(sc, b, sec, pos, at):
    hit = lambda s, f, d, v, p=0.0: sc.put("taikos", at(s), taiko(f, d, (b + s) % 4), v, p)
    if sec != "C":
        for i, s in enumerate(ACCENTS):
            big, v = i == 0 or (i == 3 and sec != "A"), .72 if sec == "A" else .95
            hit(s, 66 if big else 104 if i % 2 else 88, .28 if big else .16, v * (1 if big else .6), 0 if big else (-.4, .4)[i % 2])
    elif pos < 6:                               # latido a medio tiempo que se va llenando
        hit(0, 60, .36, .95), hit(3, 60, .28, .55)
        if pos >= 2:
            hit(8, 70, .25, .65, -.3), hit(11, 88, .2, .5, .3)
        if pos >= 4:
            for i in range(4):
                hit(12 + i, 104, .13, .35 + .08 * i, .4)
    else:                                       # redoble de dos compases hacia el climax
        for i in range(16):
            u = ((pos - 6) * 16 + i) / 31
            hit(i, round(72 + 34 * u), .16, .35 + .6 * u, (-.4, .4)[i % 2])
            if u > .25:
                sc.put("caja", at(i), snare(i % 4), .10 + .62 * u)
    if sec in "BD":
        for s, v in ((4, .88), (12, .95), (7, .20), (9, .22)):
            sc.put("caja", at(s), snare(s % 4), v)
        for s in (0, 3, 6, 8, 10) + ((13, 14, 15) if sec == "D" and pos % 2 else ()):
            sc.put("caja", at(s), kick(s % 3), 1 if s == 0 else .72)
        for s in range(0, 16, 2):
            sc.put("platos", at(s), hat(.09 if s % 8 == 6 else .035, s % 5), .55 if s % 4 else .85)
    if sec == "A":
        for s in range(16):
            sc.put("platos", at(s), hat(.022, s % 5), .55 if s in ACCENTS else .22, -.5)
    if b % 8 == 0 and sec != "C":
        for i in range(6):
            sc.put("caja", at(10 + i), snare(i % 4), .35 + .1 * i)
            hit(10 + i, 120 - 8 * i, .17, .8, (i - 2.5) * .2)
    hits = {1: .6, 9: 1, 17: .9, 33: 1.1, 37: .6, 41: .9, 45: .65}
    if b in hits:
        sc.put("platos", at(0), crash(1.0, b % 3), hits[b])
    if pos == 0:
        root = chord(CHORDS[b - 1])[0]
        sc.put("efectos", at(0), braam(fit(root, 26), 24 if sec == "C" else 16), {"A": .55, "B": .85, "C": .75, "D": 1}[sec])
    if b == 48:
        sc.put("efectos", at(0), braam(fit(9, 26), 12), .6)
    for end, ln, v in ((8, 32, .45), (32, 64, .9), (48, 16, .45)):
        if b == end:
            sc.put("efectos", at(16) - ln * STEP, riser(ln), v)


def write_intro(sc):
    sc.put("efectos", 0, braam(26, 16), 1)
    sc.put("platos", 0, crash(.9, 1), .9)
    for s, f, v in ((0, 60, 1), (6, 66, .9), (12, 66, .9), (14, 88, .7)):
        sc.put("taikos", s * STEP, taiko(f, .3, s % 4), v)
    for i in range(16):
        u, t = i / 15, BAR + i * STEP
        sc.put("taikos", t, taiko(round(78 + 30 * u), .16, i % 4), .3 + .6 * u, (-.4, .4)[i % 2])
        sc.put("caja", t, snare(i % 4), .08 + .55 * u)
        for n, p in ((57, -.4), (45, .4)):
            sc.put("ostinato", t, spiccato(n + i % 2, .08, 5000, .7, i % 4), .4 + .4 * u, p)
    for n, p in ((81, .4), (82, -.4)):
        s = strings(n, 32, True, 0)
        sc.put("cuerdas", 0, s * np.linspace(.1, .75, s.shape[1]), 1, p)
    sc.put("efectos", 0, riser(32), .8)


# --- Mezcla y masterizacion --------------------------------------------------
def amp(track):
    """Amplificador: saturacion sobremuestreada x4 y respuesta de la caja."""
    out = []
    for x in track:
        x = signal.resample_poly(spectral(x, highpass(110)), 4, 1)
        x = signal.resample_poly(np.tanh(x * 14) * .8 + np.tanh(x * 3) * .2, 1, 4)[:track.shape[1]]
        out.append(spectral(x, lambda f: highpass(85)(f) * lowpass(4800, 3)(f) * peaks((130, .35, .4), (600, -.35, .5), (2600, .6, .5))(f)))
    return np.stack(out)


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


def master(x):
    x = np.stack([spectral(c, lambda f: highpass(36, 3)(f) * peaks((75, -.22, .7), (330, -.12, .5), (3200, .25, .9), (9500, .45, .9))(f)) for c in x])
    hop = 64                                    # compresor del bus, por tramos
    rms = np.sqrt((x ** 2).mean(0).reshape(-1, hop).mean(1))
    env, e = np.empty_like(rms), 0.0
    up, down = 1 - np.exp(-hop / FS / .012), 1 - np.exp(-hop / FS / .16)
    for i, v in enumerate(rms):
        e += (v - e) * (up if v > e else down)
        env[i] = e
    db = 20 * np.log10(env + 1e-6)
    gain = np.interp(np.arange(x.shape[1]), np.arange(len(db)) * hop + hop, -np.maximum(db + 15, 0) * .38)
    x = x * 10 ** ((gain + MAKEUP) / 20)
    win, ceil = 265, 10 ** (-2.2 / 20)          # limitador con anticipacion de 3 ms
    need = np.minimum(1, ceil / np.maximum(np.abs(x).max(0), 1e-9))
    need = ndimage.minimum_filter1d(need, 2 * win + 1)
    return x * ndimage.uniform_filter1d(need, win), need


MAKEUP = 0.0


# --- Formato del juego ---------------------------------------------------------
MAGIC = 0x4D414757               # "WGAM"
BLOCK = 1536                     # muestras por bloque; LOOP * BAR es multiplo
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


def write_bin(pcm, path):
    """pcm: (muestras, 2) int16."""
    loop_blocks = LOOP * BAR // BLOCK
    count = len(pcm) // BLOCK
    start = count - loop_blocks
    assert LOOP * BAR % BLOCK == 0 and start * BLOCK >= LOOP_START - BAR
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
SECTIONS = (("intro", 0, 2), ("A acecho", 2, 10), ("B tema", 10, 26), ("C cerco", 26, 34), ("D climax", 34, 50))


def rms_db(x):
    return 10 * np.log10((x ** 2).mean() + 1e-12)


def main(wav):
    intro, loop, full = Score((INTRO + 4) * BAR), Score((LOOP + 3) * BAR), Score(TOTAL)
    write_intro(intro)
    write_loop(loop)
    for k, track in full.tracks.items():        # intro + vuelta 1 + arranque de la vuelta 2
        track[:, :intro.n] += intro.tracks[k]
        for start in (INTRO * BAR, (INTRO + LOOP) * BAR):
            n = min(loop.n, TOTAL - start)
            track[:, start:start + n] += loop.tracks[k][:, :n]
    full.tracks["guitarra"] = amp(full.tracks["guitarra"])

    dry, send = np.zeros((2, TOTAL)), np.zeros((2, TOTAL))
    print(f"{'pista':10}" + "".join(f"{s[0]:>10}" for s in SECTIONS) + "   (dB RMS)")
    for k, (gain, wet) in MIX.items():
        x = full.tracks[k] * gain
        print(f"{k:10}" + "".join(f"{rms_db(x[:, a * BAR:b * BAR]):10.1f}" for _, a, b in SECTIONS))
        dry += x
        send += x * wet
    wet = np.stack([signal.fftconvolve(s, ir)[:TOTAL] for s, ir in zip(send, hall())])
    mix, need = master(dry + wet * .9)
    print(f"{'mezcla':10}" + "".join(f"{rms_db(mix[:, a * BAR:b * BAR]):10.1f}" for _, a, b in SECTIONS))
    print(f"limitador: {100 * (need < .99).mean():.1f} % del tiempo, maximo {-20 * np.log10(need.min()):.1f} dB")

    a, b = mix[:, LOOP_START - 2205:LOOP_START], mix[:, LOOP_END - 2205:LOOP_END]
    print(f"bucle: {LOOP_END / FS:.3f} s -> {LOOP_START / FS:.3f} s, diferencia {rms_db(a - b) - rms_db(a):.1f} dB")
    mix = mix[:, :LOOP_END]
    pcm = np.clip(np.round(mix.T * 32767 + rng("dither").triangular(-1, 0, 1, (LOOP_END, 2))), -32768, 32767).astype("<i2")
    if wav:
        with wave.open(wav, "wb") as w:
            w.setnchannels(2), w.setsampwidth(2), w.setframerate(FS)
            w.writeframes(pcm.tobytes())
    os.makedirs(os.path.dirname(DEST), exist_ok=True)
    write_bin(pcm, DEST)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Genera assets/music/battle.bin")
    ap.add_argument("--wav", help="guarda tambien un WAV para escucharlo en el PC")
    main(ap.parse_args().wav)
