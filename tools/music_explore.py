"""music_explore.py — Tema de exploracion «Vals del bosque»: sol mayor, 3/4, bucle de 64 compases.

Sin intro: el fichero es el bucle entero. Se renderizan tres vueltas y se guarda la del
medio, que ya trae las colas de la anterior, asi que el empalme es exacto.
"""
import functools

import numpy as np
from scipy import ndimage, signal

from music_lib import (FS, band, hall, highpass, hz, lowpass, pan, peaks, rms_db, rng, saw, spectral, sustain,
                       times, to_pcm)

STEP = 5250                       # semicorchea a 126 negras por minuto
BAR = 12 * STEP                   # 3/4
LOOP = 64                         # compases; LOOP * BAR es multiplo del bloque
GAIN_DB = 1.5

MIX = {"clarinete": (.75, .30), "glock": (1.7, .35), "guitarra": (2.6, .18), "pizz": (2.4, .25),
         "bajo": (.55, .08), "colchon": (.55, .40), "percusion": (1.4, .12)}


# --- Instrumentos ---------------------------------------------------------------
@functools.lru_cache(None)
def string_pluck(note, secs, bright, take):
    """Cuerda pulsada (Karplus-Strong) con cuerpo de madera."""
    r = rng("pluck", note, secs, bright, take)
    n, period = int((secs + .25) * FS), FS / hz(note) - .5
    d, fr, fb = int(period), period % 1, .997
    x = np.zeros(n)
    x[:d] = spectral(r.uniform(-1, 1, d), lowpass(bright, 1))
    a = np.zeros(d + 3)
    a[0], a[d], a[d + 1], a[d + 2] = 1, -fb * .5 * (1 - fr), -fb * .5, -fb * .5 * fr
    t = np.arange(n) / FS
    y = signal.lfilter([1.0], a, x) * np.where(t > secs, np.exp(-(t - secs) / .05), 1)
    return spectral(y, lambda f: highpass(120)(f) * peaks((230, .8, .35), (480, .4, .4), (2600, .25, .5))(f))

@functools.lru_cache(None)
def bass(note, secs, take):
    """Bajo redondo: pulsada grave con senoidal debajo."""
    t = times(secs + .2)
    s = string_pluck(note, secs, 900, take)[:len(t)]
    sub = np.sin(2 * np.pi * hz(note) * t) * sustain(t, secs, .006, .05) * np.exp(-t / 1.2)
    return pan(np.tanh((s * 1.4 + sub * .5) * 1.2) * .32, 0)

@functools.lru_cache(None)
def pad(note, secs, take):
    """Cuerdas suaves, lejos: colchon armonico."""
    r, t = rng("pad", note, take), times(secs + .8)
    out = np.zeros((2, len(t)))
    for p in range(6):
        vib = .10 * np.sin(2 * np.pi * r.uniform(4.6, 5.6) * t + r.uniform(0, 6))
        out += pan(saw(hz(note + r.normal(0, .07) + vib), len(t), r.random()), (p - 2.5) / 3)
    out = np.stack([spectral(c, lambda f: lowpass(1800, 2)(f) * highpass(180)(f)) for c in out])
    return out * sustain(t, secs, .45, .5) * .035

@functools.lru_cache(None)
def perc(kind, take):
    r = rng("perc", kind, take)
    if kind == "shaker":
        t = times(.12)
        x = spectral(r.normal(0, 1, len(t)), band(5000, 12000)) * (t / .012) * np.exp(-t / .025)
        return pan(x * .10, .35)
    if kind == "conga":
        t = times(.5)
        f = 210 * (1 + .25 * np.exp(-t / .01))
        x = np.sin(2 * np.pi * np.cumsum(f) / FS) * np.exp(-t / .16) + spectral(r.normal(0, 1, len(t)), band(600, 3000)) * np.exp(-t / .006) * .5
        return pan(x * .22, -.3)
    if kind == "kick":
        t = times(.4)
        x = np.sin(2 * np.pi * np.cumsum(60 + 70 * np.exp(-t / .02)) / FS) * np.exp(-t / .12)
        return pan(x * .30, 0)
    t = times(.15)                # golpe de clave
    x = np.sin(2 * np.pi * 2300 * t) * np.exp(-t / .025) + .4 * np.sin(2 * np.pi * 3600 * t) * np.exp(-t / .012)
    return pan(x * .07, .5)



@functools.lru_cache(None)
def clarinet(note, secs, take):
    """Clarinete: armonicos impares, registro grave calido, vibrato discreto."""
    r, t = rng("clar", note, secs, take), times(secs + .4)
    f0 = hz(note)
    vib = 1 + .004 * np.sin(2 * np.pi * r.uniform(4.5, 5.2) * t) * np.clip((t - .25) / .4, 0, 1)
    ph = 2 * np.pi * np.cumsum(f0 * vib) / FS
    env = sustain(t, secs, .045, .10)
    bright = .55 + .45 * (1 - np.exp(-t / .08))
    x = sum(a * np.sin(k * ph) * (bright if k > 1 else 1) for k, a in ((1, 1), (2, .05), (3, .42), (4, .04), (5, .22), (7, .12), (9, .05)))
    x += spectral(r.normal(0, 1, len(t)), band(1500, 4500)) * .025
    x = spectral(x * env, lambda f: lowpass(3800, 2)(f) * peaks((1400, .25, .5))(f))
    return pan(x * .26, -.15)

@functools.lru_cache(None)
def glock(note, take):
    """Glockenspiel: campanita corta y brillante."""
    r, t = rng("glock", note, take), times(1.4)
    f0 = hz(note)
    x = np.sin(2 * np.pi * f0 * t) * np.exp(-t / .55) + .25 * np.sin(2 * np.pi * f0 * 2.76 * t) * np.exp(-t / .12)
    x += .08 * np.sin(2 * np.pi * f0 * 5.4 * t) * np.exp(-t / .05) + spectral(r.normal(0, 1, len(t)), band(4000, 12000)) * np.exp(-t / .002) * .2
    return pan(x * .12, .35)

@functools.lru_cache(None)
def pluck_st(note, secs, bright, gain, p, take):
    s = string_pluck(note, secs, bright, take) * gain
    return pan(s, p)


# --- Partitura --------------------------------------------------------------
PC = dict(C=0, Db=1, D=2, Eb=3, E=4, F=5, G=7, Ab=8, A=9, Bb=10, B=11)

def chord(name):
    root = PC[name[:2]] if name[:2] in PC else PC[name[0]]
    q = name[len(name[:2]) if name[:2] in PC else 1:]
    tones = (0, 3, 7) if q.startswith("m") else (0, 4, 7)
    if "7" in q:
        tones += (10,)
    return root, tones


def fit(pc, low):
    return low + (pc - low) % 12


CHORDS = ("G G C C D D G G Em Em C C A7 A7 D D7 "
        "G G C C D D G G Em Em C D G G G G "
        "Em Em Bm Bm C C G G Am Am D D C C D D7 "
        "G G C Cm G G Em Em Am Am D D G Em Am D7").split()

R = None

MELODY = {
    1: [(71, 4), (74, 4), (79, 4)], 2: [(78, 6), (76, 2), (74, 4)], 3: [(76, 4), (79, 4), (84, 4)], 4: [(83, 8), (81, 4)],
    5: [(81, 4), (78, 4), (74, 4)], 6: [(76, 6), (78, 2), (79, 4)], 7: [(74, 12)], 8: [(R, 8), (74, 2), (76, 2)],
    9: [(79, 4), (78, 4), (76, 4)], 10: [(83, 8), (79, 4)], 11: [(81, 4), (79, 4), (76, 4)], 12: [(72, 8), (76, 4)],
    13: [(73, 4), (76, 4), (81, 4)], 14: [(79, 6), (78, 2), (76, 4)], 15: [(78, 12)], 16: [(R, 4), (69, 4), (72, 4)],
    27: [(76, 4), (79, 4), (84, 4)], 28: [(83, 4), (81, 4), (78, 4)], 29: [(79, 12)], 32: [(R, 8), (71, 2), (74, 2)],
    49: [(71, 4), (74, 4), (79, 4)], 50: [(78, 6), (76, 2), (74, 4)], 51: [(76, 4), (79, 4), (84, 4)], 52: [(79, 8), (75, 4)],
    53: [(74, 4), (79, 4), (83, 4)], 54: [(81, 6), (79, 2), (78, 4)], 55: [(79, 4), (76, 4), (71, 4)], 56: [(76, 12)],
    57: [(72, 4), (76, 4), (81, 4)], 58: [(79, 6), (76, 2), (72, 4)], 59: [(74, 4), (78, 4), (81, 4)], 60: [(78, 12)],
    61: [(79, 4), (83, 4), (86, 4)], 62: [(83, 6), (79, 2), (76, 4)], 63: [(72, 4), (76, 4), (79, 4)], 64: [(78, 8), (R, 4)],
}

for a in range(17, 27):                   # la respuesta empieza como el tema
    MELODY[a] = MELODY[a - 16]
GLOCK_LINE = {
    33: [(76, 6), (78, 2), (79, 4)], 34: [(71, 12)], 35: [(74, 6), (76, 2), (78, 4)], 36: [(71, 12)],
    37: [(72, 4), (76, 4), (79, 4)], 38: [(84, 8), (83, 4)], 39: [(79, 4), (74, 4), (71, 4)], 40: [(74, 12)],
    41: [(72, 6), (74, 2), (76, 4)], 42: [(81, 8), (79, 4)], 43: [(78, 4), (74, 4), (78, 4)], 44: [(81, 12)],
    45: [(79, 6), (78, 2), (76, 4)], 46: [(72, 12)], 47: [(74, 4), (78, 4), (81, 4)], 48: [(84, 8), (R, 4)],
}

class Score:
    def __init__(self, n, mix):
        self.n, self.mix = n, mix
        self.tracks = {k: np.zeros((2, n)) for k in mix}

    def put(self, track, at, sound, gain=1.0):
        e = min(at + sound.shape[1], self.n)
        if e > at:
            self.tracks[track][:, at:e] += sound[:, :e - at] * gain

def place_melody(sc, at, mel, steps_per_bar, play):
    for b, notes in mel.items():
        s = 0
        for n, ln in notes:
            if n is not None:
                play(b, s, n, ln)
            s += ln

def write_loop(sc, off):
    at = lambda b, s: off + (b - 1) * BAR + s * STEP
    six = STEP / FS
    for b, name in enumerate(CHORDS, 1):
        root, tones = chord(name)
        sec = (b - 1) // 16
        # Bajo en la primera parte, con la quinta en compases pares
        n = fit(root + (7 if b % 2 == 0 and sec != 2 else 0), 38)
        sc.put("bajo", at(b, 0), bass(n, 10 * six, b % 2), 1)
        # Guitarra punteada en corcheas: 3a, 5a, 8a, 5a, 3a, 5a
        g = [fit(root + tones[1], 55), fit(root + tones[2], 55), fit(root, 60) + 12 * (fit(root, 60) < 62), 0, 0, 0]
        g[3], g[4], g[5] = g[1], g[0], g[1]
        for k in range(6):
            sc.put("guitarra", at(b, 2 * k), pluck_st(g[k], 4 * six, 3000, .11, -.3 + .1 * (k % 3), (b + k) % 3), 1 if k == 0 else .75)
        # Pizzicato en las partes 2 y 3 (A' y A''), y colchon en el puente
        if sec in (1, 3):
            for s in (4, 8):
                for i, iv in enumerate(tones[:3]):
                    sc.put("pizz", at(b, s), pluck_st(fit(root + iv, 62), .18, 2200, .085, .35 - .2 * i, (b + s + i) % 3), .9 if s == 4 else .75)
        if sec == 2:
            for i, iv in enumerate(tones[:3]):
                sc.put("colchon", at(b, 0), pad(fit(root + iv, 57), BAR / FS * 1.02, i), .9)
        # Maraca muy suave en las partes 2 y 3
        if sec >= 1:
            for s in (4, 8):
                sc.put("percusion", at(b, s), perc("shaker", (b + s) % 4), .5)
    place_melody(sc, at, MELODY, 12, lambda b, s, n, ln: (
        sc.put("clarinete", at(b, s), clarinet(n - 12 if n > 84 else n, ln * six * .94, s % 3)),
        b > 48 and ln >= 4 and sc.put("glock", at(b, s), glock(n + 12, s % 3), .55)))
    place_melody(sc, at, GLOCK_LINE, 12, lambda b, s, n, ln: (
        sc.put("glock", at(b, s), glock(n + 12, s % 3)),
        sc.put("pizz", at(b, s), pluck_st(n, .25, 2600, .10, -.2, s % 3), .8)))


# --- Mezcla -------------------------------------------------------------------
def master(x, gain_db=None):
    """Ecualiza, comprime y limita; gain_db = ganancia final (por defecto, la de esta pista)."""
    x = np.stack([spectral(c, lambda f: highpass(40, 3)(f) * peaks((90, -.15, .6), (3500, .12, .8), (10000, .25, .8))(f)) for c in x])
    hop = 64
    rms = np.sqrt((x ** 2).mean(0).reshape(-1, hop).mean(1))
    env, e = np.empty_like(rms), 0.0
    up, down = 1 - np.exp(-hop / FS / .02), 1 - np.exp(-hop / FS / .25)
    for i, v in enumerate(rms):
        e += (v - e) * (up if v > e else down)
        env[i] = e
    db = 20 * np.log10(env + 1e-6)
    gain = np.interp(np.arange(x.shape[1]), np.arange(len(db)) * hop + hop, -np.maximum(db + 20, 0) * .3)
    x = x * 10 ** ((gain + (GAIN_DB if gain_db is None else gain_db)) / 20)
    win, ceil = 265, 10 ** (-2.0 / 20)
    need = ndimage.minimum_filter1d(np.minimum(1, ceil / np.maximum(np.abs(x).max(0), 1e-9)), 2 * win + 1)
    return x * ndimage.uniform_filter1d(need, win), need


SECTIONS = (("A", 0, 16), ("A'", 16, 32), ("puente", 32, 48), ("A''", 48, 64))


def render():
    """Devuelve (pcm int16 (n, 2), muestras del bucle): el fichero entero es el bucle."""
    L = LOOP * BAR
    sc = Score(3 * L, MIX)
    for lap in range(3):
        write_loop(sc, lap * L)
    dry, send = np.zeros((2, sc.n)), np.zeros((2, sc.n))
    print(f"{'pista':10}" + "".join(f"{s:>9}" for s, _, _ in SECTIONS) + "   (dB RMS)")
    for k, (g, w) in MIX.items():
        x = sc.tracks[k] * g
        print(f"{k:10}" + "".join(f"{rms_db(x[:, L + a * BAR:L + b * BAR]):9.1f}" for _, a, b in SECTIONS))
        dry += x
        send += x * w
    wet = np.stack([signal.fftconvolve(s, ir)[:sc.n] for s, ir in zip(send, hall())])
    m, need = master(dry + wet * .8)
    print(f"{'mezcla':10}" + "".join(f"{rms_db(m[:, L + a * BAR:L + b * BAR]):9.1f}" for _, a, b in SECTIONS))
    a, b = m[:, L:L + 4410], m[:, 2 * L:2 * L + 4410]
    print(f"bucle de {L / FS:.2f} s, diferencia entre vueltas {rms_db(a - b) - rms_db(a):.1f} dB")
    return to_pcm(m[:, L:2 * L]), L
