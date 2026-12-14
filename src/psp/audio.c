/* audio.c — Música en streaming (ver audio.h): lectura asíncrona por tramos a una
 * cola de ~2 s, para que cargar una escena no la corte. */
#include "audio.h"
#include "io.h"
#include "log.h"
#include "../core/adpcm.h"
#include <pspaudio.h>
#include <pspiofilemgr.h>
#include <pspkernel.h>
#include <string.h>

#define CHUNK_BLOCKS 8                  /* 12352 B: múltiplo de 64, líneas de caché completas */
#define CHUNKS       8
#define PREBUFFER    2                  /* tramos leídos antes de empezar a sonar */
#define FADE_STEP    (32768 / 32 + 1)   /* por bloque de 35 ms: ~1,1 s hasta el silencio */
#define SWITCH_STEP  (32768 / 4 + 1)    /* al cambiar de pista, que la nueva no llegue tarde */
#define RETRY_USEC   500000
#define PRIO_AUDIO   0x12               /* por encima del principal (0x20) y del vigilante */

typedef struct {
    MusicBlock block[CHUNK_BLOCKS];
} Chunk;

typedef char wg_chunk_size[sizeof(Chunk) % 64 == 0 ? 1 : -1];

static const char *const PATH[WG_MUSIC_COUNT] = {
    NULL, WG_BASE "/assets/music/battle.bin", WG_BASE "/assets/music/explore.bin"
};

static Chunk s_chunk[CHUNKS] __attribute__((aligned(64)));
static int   s_count[CHUNKS];           /* bloques válidos de cada tramo */
static short s_pcm[2][2 * WG_MUSIC_SAMPLES] __attribute__((aligned(64)));
static MusicHeader s_head __attribute__((aligned(64)));

static SceUID s_thread = -1;
static int    s_channel = -1;
static volatile int s_want, s_quit;
static volatile int s_error;            /* lo registra el principal: wg_log no admite dos hilos */

/* Estado del hilo. */
static SceUID s_fd = -1;
static int    s_pending;                /* bytes de la lectura en curso, 0 = ninguna */
static int    s_next;                   /* siguiente bloque del fichero */
static int    s_read, s_play, s_filled; /* cola de tramos */

static void close_track(void) {
    if (s_fd < 0) return;
    SceInt64 res;
    if (s_pending) sceIoWaitAsync(s_fd, &res);
    s_pending = 0;
    sceIoClose(s_fd);
    s_fd = -1;
}

static int open_track(int id) {
    s_fd = sceIoOpen(PATH[id], PSP_O_RDONLY, 0);
    if (s_fd < 0) return s_fd;
    if (sceIoRead(s_fd, &s_head, sizeof s_head) == (int)sizeof s_head && music_header_check(&s_head) == 0)
        return 0;
    close_track();
    return -1;
}

/* Recoge la lectura terminada y lanza la siguiente. <0 si la Memory Stick falla. */
static int pump(void) {
    SceInt64 res = 0;
    if (s_pending) {
        int r = sceIoPollAsync(s_fd, &res);
        if (r > 0) return 0;
        int want = s_pending;
        s_pending = 0;
        if (r < 0 || res != want) return -1;
        s_next += s_count[s_read];
        if (s_next >= (int)s_head.blocks) s_next = (int)s_head.loop_start;
        s_read = (s_read + 1) % CHUNKS;
        s_filled++;
    }
    if (s_filled == CHUNKS) return 0;
    int n = (int)s_head.blocks - s_next;
    if (n > CHUNK_BLOCKS) n = CHUNK_BLOCKS;
    s_count[s_read] = n;
    if (sceIoLseek(s_fd, sizeof s_head + (SceOff)s_next * sizeof(MusicBlock), PSP_SEEK_SET) < 0) return -1;
    if (sceIoReadAsync(s_fd, &s_chunk[s_read], n * sizeof(MusicBlock)) < 0) return -1;
    s_pending = n * (int)sizeof(MusicBlock);
    return 0;
}

static int audio_thread(SceSize args, void *argp) {
    (void)args; (void)argp;
    int track = WG_MUSIC_NONE, block = 0, started = 0, gain = 32768, buf = 0;
    while (!s_quit) {
        int want = s_want;
        if (track != want && (!started || gain == 0)) {
            close_track();
            s_next = s_read = s_play = s_filled = block = started = 0;
            gain = 32768;
            track = want;
            int r = track ? open_track(track) : 0;
            if (r < 0) {                /* sin fichero: silencio hasta que se pida otra */
                s_error = r;
                track = WG_MUSIC_NONE;
                if (s_want == want) s_want = track;
            }
        }
        if (track == WG_MUSIC_NONE) {
            sceKernelSleepThread();
            continue;
        }
        /* Tras la suspensión los descriptores dejan de valer: se reabre y se sigue ahí. */
        if (s_fd < 0 ? open_track(track) < 0 : pump() < 0) {
            s_error = -2;
            close_track();
            if (!s_filled) { sceKernelDelayThread(RETRY_USEC); continue; }
        }
        if (!s_filled || (!started && s_filled < PREBUFFER)) {
            sceKernelDelayThread(2000);
            continue;
        }
        started = 1;
        int to = track == s_want ? gain + FADE_STEP : gain - (s_want ? SWITCH_STEP : FADE_STEP);
        to = to < 0 ? 0 : to > 32768 ? 32768 : to;
        music_decode(&s_chunk[s_play].block[block], s_pcm[buf], gain, to);
        gain = to;
        if (++block >= s_count[s_play]) {
            block = 0;
            s_play = (s_play + 1) % CHUNKS;
            s_filled--;
        }
        sceAudioOutputPannedBlocking(s_channel, PSP_AUDIO_VOLUME_MAX, PSP_AUDIO_VOLUME_MAX, s_pcm[buf]);
        buf ^= 1;
    }
    close_track();
    return 0;
}

void wg_audio_init(void) {
    s_channel = sceAudioChReserve(PSP_AUDIO_NEXT_CHANNEL, WG_MUSIC_SAMPLES, PSP_AUDIO_FORMAT_STEREO);
    if (s_channel < 0) { wg_log("audio: sin canal (0x%08X)", (unsigned)s_channel); return; }
    s_thread = sceKernelCreateThread("audio", audio_thread, PRIO_AUDIO, 0x2000, PSP_THREAD_ATTR_USER, NULL);
    if (s_thread >= 0) sceKernelStartThread(s_thread, 0, NULL);
    else wg_log("audio: sin hilo (0x%08X)", (unsigned)s_thread);
}

void wg_music_play(WgMusic id) {
    if (s_error) { wg_log("audio: error %d en la pista anterior", s_error); s_error = 0; }
    if (s_thread < 0 || (int)id == s_want) return;
    s_want = (int)id;
    sceKernelWakeupThread(s_thread);
    wg_log("audio: pista -> %d", (int)id);
}

void wg_audio_term(void) {
    if (s_thread >= 0) {
        s_quit = 1;
        sceKernelWakeupThread(s_thread);
        sceKernelWaitThreadEnd(s_thread, NULL);
        sceKernelDeleteThread(s_thread);
        s_thread = -1;
    }
    if (s_channel >= 0) sceAudioChRelease(s_channel);
    s_channel = -1;
}
