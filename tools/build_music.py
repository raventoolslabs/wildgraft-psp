#!/usr/bin/env python3
"""build_music.py — Genera la música y los efectos del juego: assets/music/<pista>.bin y
assets/sfx/<efecto>.bin.

Uso: python3 tools/build_music.py [pista|efecto ...] [--wav carpeta]
Sin nombres, los genera todos. Necesita numpy y scipy (sudo apt install python3-numpy
python3-scipy) y tarda ~1 min; los .bin van en el repo, así que solo hace falta al
cambiar el sonido. --wav guarda también un WAV de cada uno para escucharlo en el PC.

Cada pista es un módulo con render() -> (pcm, muestras del bucle): el bucle son las
últimas muestras del fichero y su longitud debe ser múltiplo del bloque (1536).
Formatos: src/core/adpcm.h (música) y src/core/sfx.h (efectos, de sound_effects.py).
Para componer, skill .claude/skills/componer-musica/.
"""
import argparse
import os

import numpy as np

import music_battle
import music_explore
import music_title
import sound_effects
from music_lib import write_bin, write_wav

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKS = {"battle": music_battle, "explore": music_explore, "title": music_title}   # mismo orden que WgMusic (src/psp/audio.h)


def main():
    ap = argparse.ArgumentParser(description="Genera assets/music/<pista>.bin y assets/sfx/<efecto>.bin")
    ap.add_argument("names", nargs="*", choices=[[]] + list(TRACKS) + list(sound_effects.SFX),
                    help="pistas o efectos (todos si no se indica)")
    ap.add_argument("--wav", help="carpeta donde guardar también un WAV de cada uno")
    args = ap.parse_args()
    names = args.names or list(TRACKS) + list(sound_effects.SFX)
    for d in ("music", "sfx"):
        os.makedirs(os.path.join(ROOT, "assets", d), exist_ok=True)
    if args.wav:
        os.makedirs(args.wav, exist_ok=True)
    for name in names:
        print(f"== {name}")
        if name in TRACKS:
            pcm, loop = TRACKS[name].render()
            write_bin(pcm, os.path.join(ROOT, "assets", "music", name + ".bin"), loop)
        else:
            mono = sound_effects.render(name)
            sound_effects.write_bin(mono, os.path.join(ROOT, "assets", "sfx", name + ".bin"))
            pcm = np.stack([mono, mono], 1)
        if args.wav:
            write_wav(pcm, os.path.join(args.wav, name + ".wav"))


if __name__ == "__main__":
    main()
