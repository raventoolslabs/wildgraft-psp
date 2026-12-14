/* audio.h — Música en streaming desde la carpeta del juego, en un hilo propio. */
#ifndef WG_AUDIO_H
#define WG_AUDIO_H

/* Mismo orden que TRACKS en tools/build_music.py. */
typedef enum { WG_MUSIC_NONE = 0, WG_MUSIC_BATTLE, WG_MUSIC_EXPLORE, WG_MUSIC_COUNT } WgMusic;

/* Reserva el canal y arranca el hilo. Si falla, el juego sigue sin sonido. */
void wg_audio_init(void);

/* Pide una pista (NONE = silencio). La actual se funde: en ~1 s si se pide silencio,
 * en ~0,15 s si se cambia de pista. No bloquea, y repetir la que ya suena no la reinicia. */
void wg_music_play(WgMusic id);

/* Para el hilo y libera el canal. */
void wg_audio_term(void);

#endif /* WG_AUDIO_H */
