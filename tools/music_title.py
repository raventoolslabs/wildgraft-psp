"""music_title.py — Tema del título «El Telar»: fa lidio, 70 BPM, 4/4, bucle de 16 compases.

Caja de música en bucle sobre un colchón, con la flauta encima; en la segunda mitad entran
el coro y el glockenspiel. Sin intro: como music_explore, se renderizan tres vueltas y se
guarda la del medio.
"""
import functools

import numpy as np
from scipy import signal

import music_explore as mx
from music_battle import choir
from music_lib import FS, band, hall, highpass, hz, lowpass, pan, peaks, rms_db, rng, saw, spectral, sustain, times, to_pcm

STEP = 9450                       # semicorchea a 70 negras por minuto
BAR = 16 * STEP
LOOP = 16                         # compases; LOOP * BAR es múltiplo del bloque
GAIN_DB = 0.6
S = lambda secs: round(secs * 10, 3)          # segundos -> pasos de 0,1 s de music_battle

MIX = {"caja": (1.3, .40), "flauta": (.75, .40), "colchon": (1.1, .45), "coro": (.6, .55), "graves": (.8, .15),
       "glock": (1.5, .45)}


# --- Instrumentos -----------------------------------------------------------------
@functools.lru_cache(None)
def flute(note, secs, level, take):
    r, t = rng("flute", note, secs, take), times(secs + .5)
    f0, n = hz(note), len(t)
    vib = 1 + .006 * np.sin(2 * np.pi * r.uniform(4.8, 5.4) * t + r.uniform(0, 6)) * np.clip((t - .18) / .3, 0, 1)
    ph = 2 * np.pi * np.cumsum(f0 * vib * (1 - .008 * np.exp(-t / .03))) / FS
    x = np.sin(ph) + .22 * np.sin(2 * ph + .4) + .07 * np.sin(3 * ph + 1.1) + .03 * np.sin(4 * ph)
    air = spectral(r.normal(0, 1, n), band(f0 * 1.2, f0 * 4))
    env = sustain(t, secs, .06, .15) * (.85 + .15 * np.exp(-t / .25))
    return pan((x + air * (.06 + .5 * np.exp(-t / .03))) * env * (.55 + .45 * level) * .30, .12)


@functools.lru_cache(None)
def low_strings(note, secs, take):
    """Chelos y contrabajos mantenidos, con cuerpo medio para los altavoces pequeños."""
    r, t = rng("low", note, secs, take), times(secs + .7)
    out = np.zeros((2, len(t)))
    for p in range(6):
        vib = .09 * np.sin(2 * np.pi * r.uniform(4.6, 5.6) * t + r.uniform(0, 6))
        out += pan(saw(hz(note + r.normal(0, .06) + vib), len(t), r.random()), (p - 2.5) / 4)
    out = np.stack([spectral(c, lambda f: lowpass(1400, 2)(f) * highpass(45)(f) * peaks((250, .6, .5), (700, .3, .5))(f)) for c in out])
    return out * sustain(t, secs, .09, .25) * .05


@functools.lru_cache(None)
def music_box(note, take):
    """Caja de música: lámina con un parcial agudo que muere pronto."""
    r, t = rng("box", note, take), times(2.2)
    f0 = hz(note)
    x = np.zeros(len(t))
    for d in (-.0012, .0012):
        x += np.sin(2 * np.pi * f0 * (1 + d) * t) * np.exp(-t / 1.1)
        x += .30 * np.sin(2 * np.pi * f0 * 5.43 * (1 + d) * t) * np.exp(-t / .09)
        x += .12 * np.sin(2 * np.pi * f0 * 2.0 * t) * np.exp(-t / .4)
    x += spectral(r.normal(0, 1, len(t)), band(3000, 9000)) * np.exp(-t / .002) * .3
    return pan(x * np.clip(t / .001, 0, 1) * .07, r.uniform(-.4, .4))


# --- Partitura --------------------------------------------------------------------
PC = dict(C=0, Db=1, D=2, Eb=3, E=4, F=5, Fs=6, G=7, Ab=8, A=9, Bb=10, B=11)
fit = mx.fit

# (bajo, notas del acorde): el si natural sobre fa es el color lidio
CHORDS = [("F", "F A C E"), ("F", "G B D"), ("F", "F A C E"), ("F", "G B D"), ("A", "A C E G"), ("E", "E G B D"),
          ("F", "F A C E"), ("G", "G B D"), ("D", "D F A C"), ("A", "A C E"), ("Bb", "Bb D F A"), ("C", "C E G B"),
          ("F", "F A C E"), ("F", "G B D"), ("F", "F A C E"), ("C", "C E G")]
MELODY = {1: [(81, 8), (84, 8)], 2: [(83, 12), (81, 4)], 3: [(79, 8), (81, 4), (84, 4)], 4: [(86, 16)],
          5: [(88, 8), (84, 8)], 6: [(83, 8), (79, 8)], 7: [(81, 8), (77, 8)], 8: [(79, 16)],
          9: [(77, 8), (81, 8)], 10: [(76, 8), (81, 8)], 11: [(86, 8), (89, 8)], 12: [(88, 16)],
          13: [(84, 8), (81, 8)], 14: [(83, 8), (86, 8)], 15: [(84, 12), (81, 4)], 16: [(79, 16)]}


def write_loop(sc, off):
    at = lambda b, s: off + (b - 1) * BAR + s * STEP
    st, bar_s = STEP / FS, BAR / FS
    for b, (bass_pc, chord_s) in enumerate(CHORDS, 1):
        pcs = [PC[c] for c in chord_s.split()]
        ladder = sorted({fit(p, 72) for p in pcs})
        ladder = ladder + [n + 12 for n in ladder]
        for k, i in enumerate((0, 1, 2, 3, 4, 3, 2, 1) * 2):            # la caja sube y baja por el acorde
            sc.put("caja", at(b, k), music_box(ladder[min(i, len(ladder) - 1)], (b + k) % 4), .9 if k % 4 == 0 else .6)
        for i, p in enumerate(pcs[:3]):
            sc.put("colchon", at(b, 0), mx.pad(fit(p, 57), bar_s * 1.02, i), .9)
        sc.put("graves", at(b, 0), low_strings(fit(PC[bass_pc], 36), bar_s * 1.0, b % 2), .7)
        if b > 8:
            for i, p in enumerate(pcs[:3]):
                sc.put("coro", at(b, 0), choir(fit(p, 55), S(bar_s * .99), 0.0, i), .45)
    mx.place_melody(sc, at, MELODY, 16, lambda b, s, n, ln: (
        sc.put("flauta", at(b, s), flute(n - 12, ln * st * .96, .8, s % 3)),
        b > 8 and sc.put("glock", at(b, s), mx.glock(n, s % 3), .6)))


SECTIONS = (("A", 0, 8), ("B", 8, 16))


def render():
    """Devuelve (pcm int16 (n, 2), muestras del bucle): el fichero entero es el bucle."""
    L = LOOP * BAR
    sc = mx.Score(3 * L, MIX)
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
    m, _ = mx.master(dry + wet * .9, GAIN_DB)
    print(f"{'mezcla':10}" + "".join(f"{rms_db(m[:, L + a * BAR:L + b * BAR]):9.1f}" for _, a, b in SECTIONS))
    a, b = m[:, L:L + 4410], m[:, 2 * L:2 * L + 4410]
    print(f"bucle de {L / FS:.2f} s, diferencia entre vueltas {rms_db(a - b) - rms_db(a):.1f} dB")
    return to_pcm(m[:, L:2 * L]), L
