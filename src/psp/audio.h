/* audio.h — Música en streaming desde la carpeta del juego, en un hilo propio. */
#ifndef WG_AUDIO_H
#define WG_AUDIO_H

typedef enum { WG_MUSIC_NONE = 0, WG_MUSIC_BATTLE, WG_MUSIC_COUNT } WgMusic;

/* Reserva el canal y arranca el hilo. Si falla, el juego sigue sin sonido. */
void wg_audio_init(void);

/* Pide una pista (NONE = silencio); la actual se funde antes. No bloquea, y repetir
 * la que ya suena no la reinicia. */
void wg_music_play(WgMusic id);

/* Para el hilo y libera el canal. */
void wg_audio_term(void);

#endif /* WG_AUDIO_H */
