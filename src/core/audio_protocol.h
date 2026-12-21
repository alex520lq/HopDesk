#ifndef HOP_AUDIO_PROTOCOL_H
#define HOP_AUDIO_PROTOCOL_H

#include "hop.h"

#define HOP_AUDIO_PORT 24819
#define HOP_AUDIO_HELLO_SIZE (6 + HOP_SESSION_BYTES + HOP_TOKEN_MAX)
#define HOP_AUDIO_HEADER_SIZE 8u
#define HOP_AUDIO_FRAMES 480u
#define HOP_AUDIO_FRAME_BYTES 4u /* stereo, signed 16-bit little-endian PCM */

void hop_audio_hello(uint8_t out[HOP_AUDIO_HELLO_SIZE], unsigned mode,
                     const char *token, const hop_session_id *session);
unsigned hop_audio_peer_mode(const uint8_t hello[HOP_AUDIO_HELLO_SIZE],
                             const char *token, const hop_session_id *session);
unsigned hop_audio_directions(unsigned local, unsigned peer);
void hop_audio_header(uint8_t out[HOP_AUDIO_HEADER_SIZE], uint32_t rate, unsigned frames);
int hop_audio_read_header(const uint8_t in[HOP_AUDIO_HEADER_SIZE],
                          uint32_t *rate, unsigned *frames);

/* Scale signed 16-bit PCM samples in-place by volume_pct (0..200, 0=mute). */
void hop_audio_scale_pcm(int16_t *pcm, unsigned samples, int volume_pct);

/* Control-channel system volume sync payload (HOP_MSG_AUDIO_VOLUME). */
#define HOP_SYS_VOL_PAYLOAD_SIZE 4u
#define HOP_SYS_VOL_OP_REPORT    0u
#define HOP_SYS_VOL_OP_SET       1u
#define HOP_SYS_VOL_OP_QUERY     2u

#define HOP_SYS_VOL_SUPPORTED    1u
#define HOP_SYS_VOL_MUTED        2u
#define HOP_SYS_VOL_SET_MUTE     4u

typedef struct {
    unsigned op;
    int      volume_pct; /* 0..100 */
    unsigned flags;      /* HOP_SYS_VOL_* bitmask */
} hop_sys_volume_msg;

void hop_sys_volume_encode(uint8_t out[HOP_SYS_VOL_PAYLOAD_SIZE], const hop_sys_volume_msg *msg);
int  hop_sys_volume_decode(const uint8_t *payload, uint32_t len, hop_sys_volume_msg *out);

#endif
