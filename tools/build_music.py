#!/usr/bin/env python3
"""build_music.py — Genera la música del juego: assets/music/<pista>.bin.

Uso: python3 tools/build_music.py [pista ...] [--wav carpeta]
Sin pistas, las genera todas. Necesita numpy y scipy (sudo apt install python3-numpy
python3-scipy) y tarda ~1 min; los .bin van en el repo, así que solo hace falta al
cambiar la música. --wav guarda también un WAV de cada pista para escucharla en el PC.

Cada pista es un módulo con render() -> (pcm, muestras del bucle): el bucle son las
últimas muestras del fichero y su longitud debe ser múltiplo del bloque (1536).
Formato: src/core/adpcm.h. Para componer, skill .claude/skills/componer-musica/.
"""
import argparse
import os

import music_battle
import music_explore
from music_lib import write_bin, write_wav

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKS = {"battle": music_battle, "explore": music_explore}   # mismo orden que WgMusic (src/psp/audio.h)


def main():
    ap = argparse.ArgumentParser(description="Genera assets/music/<pista>.bin")
    ap.add_argument("tracks", nargs="*", choices=[[]] + list(TRACKS), help="pistas (todas si no se indica)")
    ap.add_argument("--wav", help="carpeta donde guardar también un WAV de cada pista")
    args = ap.parse_args()
    os.makedirs(os.path.join(ROOT, "assets", "music"), exist_ok=True)
    for name in args.tracks or TRACKS:
        print(f"== {name}")
        pcm, loop = TRACKS[name].render()
        write_bin(pcm, os.path.join(ROOT, "assets", "music", name + ".bin"), loop)
        if args.wav:
            os.makedirs(args.wav, exist_ok=True)
            write_wav(pcm, os.path.join(args.wav, name + ".wav"))


if __name__ == "__main__":
    main()
