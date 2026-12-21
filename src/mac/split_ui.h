#ifndef HOPDESK_MAC_SPLIT_UI_H
#define HOPDESK_MAC_SPLIT_UI_H

#include "xfer.h"
#include "split_ipc.h"
#include "xfer_task_history.h"
#include "../core/cli.h"
#include "../platform/audio_link.h"

/* Normal UI entry points dispatch to the in-process engine in single-process mode. */
int split_ui_agent_available(void);
int split_ui_run(int start_agent);
int split_ui_is_active(void);
void split_ui_refresh_connection(int *connected, int *sharing);
int split_ui_data_connected(void);
int split_ui_is_disconnected(void);
int split_ui_get_input_permissions(int *post, int *listen, int *accessibility);
int split_ui_get_capture_state(int *active, int *needs_restart); /* 0 when agent state unknown */
int split_ui_restart_agent(void); /* 1 restarting, -1 busy (transfers), 0 unavailable */
void split_ui_get_status_pair(hop_xfer_status_pair *out);
int split_ui_get_transfer_state(split_ipc_transfer_state *out);
int split_ui_get_tasks(hop_xfer_task_snapshot *out, int capacity, int *total, uint64_t *revision);
int split_ui_get_task(hop_xfer_task_id id, hop_xfer_task_snapshot *out);
int split_ui_get_history(hop_xfer_task_history_record *out, int capacity, int direction,
                         hop_xfer_task_state state, int newest, int *total, uint64_t *revision);
int split_ui_get_files(int direction, uint32_t batch, uint32_t offset,
                       hop_xfer_file_status *out, int capacity, int *total, uint64_t *revision);
int split_ui_cancel_task(hop_xfer_task_id id);
int split_ui_retry_file(uint32_t batch, int index);
int split_ui_set_audio_mode(unsigned mode);
void split_ui_get_audio_status(hop_audio_status *out);
int split_ui_set_audio_volume(int volume_pct);
int split_ui_set_sys_volume(int remote, int volume_pct, int set_mute, int muted);
void split_ui_get_volume_state(int *audio_vol_pct,
                               int *local_sup, int *local_pct, int *local_muted,
                               int *peer_known, int *peer_sup, int *peer_pct, int *peer_muted);
int split_ui_set_input_mode(unsigned mode);
void split_ui_get_capabilities(unsigned *local_input, unsigned *peer_input,
                               unsigned *peer_audio, int *peer_known,
                               char *peer_name, size_t peer_name_cap);
void split_ui_reconnect(void);
void split_ui_disconnect(void);
void split_ui_display_status(char *out, size_t cap);
int  split_ui_display_action(int action);
int  split_ui_protocol_mismatch(void);
void split_ui_get_update_snapshot(hop_update_snapshot *out);
int  split_ui_update_action(int action, int channel);
int  split_ui_agent_connected(void);
int  split_ui_save_config(const hop_config *config);
int  mac_cli_agent_get_status(void *ctx, hop_cli_status *out);
int  mac_cli_agent_get_config(void *ctx, hop_config *out);
int  mac_cli_agent_save_config(void *ctx, const hop_config *cfg);
int  mac_cli_agent_action(void *ctx, hop_cli_action action);

#endif
