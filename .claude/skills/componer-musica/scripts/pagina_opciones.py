#!/usr/bin/env python3
"""pagina_opciones.py — Monta la página para comparar propuestas de música a partir de sus WAV.

Uso: python3 pagina_opciones.py propuestas.json carpeta_salida
Deja en la carpeta index.html y un MP3 por propuesta, listos para publish_files.

propuestas.json:
{
  "title": "Temas de exploración",
  "intro": "Tres propuestas para ... Todas suenan al mismo volumen.",
  "search": "Comparador de propuestas de música para WildGraft ... (claude:search)",
  "tracks": [
    {"wav": "build/musica/vals.wav", "id": "vals", "name": "Vals del bosque",
     "meta": "Sol mayor · 126 BPM · 3/4", "desc": "Clarinete sobre guitarra punteada...",
     "bar_samples": 63000, "loop_samples": 4032000,
     "sections": [["Tema", 0, 16, "Qué suena"], ...]}      (compases contados desde el inicio del fichero)
  ],
  "sfx": [                                                  (opcional: efectos de sonido)
    {"title": "Puerta", "desc": "Al cruzar una puerta.",
     "items": [{"wav": "build/musica/sonidos/puerta_madera.wav", "id": "puerta_madera", "name": "Madera",
                "desc": "Crujido y cierre suave.", "repeat": 4}]}  (repeat: botón que lo toca varias veces seguidas)
  ]
}
loop_samples: las últimas muestras del WAV que forman el bucle (el resto es intro); por
defecto, el WAV entero.
"""
import json
import shutil
import os
import subprocess
import sys
import tempfile
import wave

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
FS = 44100


def main(spec_path, out):
    spec = json.load(open(spec_path, encoding="utf-8"))
    os.makedirs(out, exist_ok=True)
    data = []
    for t in spec.get("tracks", []):
        with wave.open(t["wav"]) as w:
            assert w.getframerate() == FS and w.getnchannels() == 2 and w.getsampwidth() == 2, t["wav"]
            x = np.frombuffer(w.readframes(w.getnframes()), "<i2").reshape(-1, 2)
        loop = t.get("loop_samples", len(x))
        intro = len(x) - loop
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            with wave.open(tmp.name, "wb") as w:
                w.setnchannels(2), w.setsampwidth(2), w.setframerate(FS)
                w.writeframes(np.concatenate([x, x[intro:]]).tobytes())
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp.name, "-c:a", "libmp3lame", "-b:a", "160k",
                            os.path.join(out, t["id"] + ".mp3")], check=True)
        m = x.mean(1).astype(float)
        n = len(m) // 300 * 300
        r = np.sqrt((m[:n].reshape(300, -1) ** 2).mean(1))
        data.append(dict(id=t["id"], name=t["name"], meta=t["meta"], desc=t["desc"], file=t["id"] + ".mp3",
                         bar=t["bar_samples"] / FS, len=len(x) / FS, intro=intro / FS, loop=loop / FS,
                         level=[int(v) for v in np.round(r / max(r.max(), 1e-9) * 99)], sections=t["sections"]))
    esc = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")
    html = open(os.path.join(HERE, "..", "plantilla_opciones.html"), encoding="utf-8").read()
    for k in ("title", "intro", "search"):
        html = html.replace(f"__{k.upper()}__", esc(spec[k]))
    data_js = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = html.replace("__DATA__", data_js.replace('"sections"', '"secs"'))
    sfx = []
    for g in spec.get("sfx", []):
        for it in g["items"]:
            shutil.copy(it["wav"], os.path.join(out, it["id"] + ".wav"))
        sfx.append(dict(title=g["title"], desc=g["desc"],
                        items=[{k: it[k] for k in ("id", "name", "desc", "repeat") if k in it} for it in g["items"]]))
    html = html.replace("__SFX__", json.dumps(sfx, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/"))
    open(os.path.join(out, "index.html"), "w", encoding="utf-8").write(html)
    print(f"{out}: index.html, {len(data)} MP3 y {sum(len(g['items']) for g in sfx)} WAV")


if __name__ == "__main__":
    main(*sys.argv[1:3])
