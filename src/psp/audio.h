/* audio.h — Música en streaming desde la carpeta del juego y efectos de sonido en RAM,
 * cada uno en su canal y su hilo. */
#ifndef WG_AUDIO_H
#define WG_AUDIO_H

/* Mismo orden que TRACKS en tools/build_music.py. */
typedef enum { WG_MUSIC_NONE = 0, WG_MUSIC_BATTLE, WG_MUSIC_EXPLORE, WG_MUSIC_TITLE, WG_MUSIC_COUNT } WgMusic;

/* Mismo orden que SFX en tools/sound_effects.py. */
typedef enum { WG_SFX_CURSOR = 0, WG_SFX_DOOR, WG_SFX_HEAL, WG_SFX_COUNT } WgSfx;

/* Carga los efectos, reserva los canales y arranca los hilos. Si algo falla, el juego
 * sigue sin esa parte del sonido. */
void wg_audio_init(void);

/* Pide una pista (NONE = silencio). La actual se funde: en ~1 s si se pide silencio,
 * en ~0,15 s si se cambia de pista. No bloquea, y repetir la que ya suena no la reinicia. */
void wg_music_play(WgMusic id);

/* Toca un efecto. Uno nuevo corta el que suene: al recorrer un menú deprisa, cada
 * pulsación se oye entera desde el principio. Mientras suena la curación, la música
 * baja. No bloquea. */
void wg_sfx_play(WgSfx id);

/* Para los hilos y libera los canales. */
void wg_audio_term(void);

#endif /* WG_AUDIO_H */
