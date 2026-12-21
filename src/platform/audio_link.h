#ifndef HOP_AUDIO_LINK_H
#define HOP_AUDIO_LINK_H

#include "audio_protocol.h"

typedef struct hop_native_audio hop_native_audio;

/* Platform audio is owned by the audio worker for one authenticated connection. */
hop_native_audio *hop_native_audio_open(unsigned *directions);
int hop_native_audio_capture(hop_native_audio *audio, int16_t *pcm, uint32_t *rate);
int hop_native_audio_play(hop_native_audio *audio, const int16_t *pcm,
                          unsigned frames, uint32_t rate);
void hop_native_audio_close(hop_native_audio *audio);

typedef struct {
    int supported;  /* 1 if default output device supports system volume */
    int volume_pct; /* 0..100 */
    int muted;      /* 0 or 1 */
} hop_sys_volume_state;

hop_sys_volume_state hop_native_sys_volume_get(void);
int hop_native_sys_volume_set(int volume_pct, int set_mute, int muted);

typedef struct {
    unsigned requested;
    unsigned active;
    unsigned unavailable;
} hop_audio_status;

/* Set from the Windows tray or owning macOS agent. No UI-process audio state. */
int hop_audio_set_mode(const hop_config *cfg, unsigned mode);
void hop_audio_set_volume(int volume_pct); /* hot-applied 0..200, 0=mute */
int hop_audio_get_volume(void);
hop_audio_status hop_audio_get_status(void);
void hop_audio_shutdown(void);

#endif
