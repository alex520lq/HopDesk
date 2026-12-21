/* Internal header shared by HopDesk's modular CUI translation units (src/ui/*.c).
 * Public platform-host contract lives in hopdesk_ui.h. */
#ifndef HOPDESK_UI_INTERNAL_H
#define HOPDESK_UI_INTERNAL_H

#include "hopdesk_ui.h"
#include "../core/config_schema.h"
#include "../core/i18n.h"

#define T(id) hop_tr(HOP_STR_##id)

typedef struct {
    hop_config cfg;
    double port, data_port, audio_port, switch_delay, cooldown, margin, wake_sec;
    double wake_delay_ms, wake_settle_ms, wake_timeout_ms;
    double ddc_retries, verify_timeout_ms, poll_ms, monitor_index;
    double audio_keepalive_ms, audio_peer_timeout_ms, audio_send_limit_ms;
    double chunk_kb, rate_limit, mouse_scale, wheel_scale;
    char disp_win[16], disp_mac[16];
    int role, server_edge, client_edge, ui_theme, ui_lang, log_level, update_channel;
    int win_input_preset, mac_input_preset, audio_dir;
    int audio_last_nonzero_vol;
    int tab;
    bool mac_cmd_open, audio_adv_open, shared_display, sleep_fallback;
    bool provide_mouse, provide_keyboard;
    bool wheel_invert, clip_text, clip_image, clip_file;
    int loaded, dirty, saving;
    char note[256];
} hopdesk_ui_settings;

typedef struct {
    const hopdesk_ui_ops *ops;
    hopdesk_ui_model model;
    cui_ctx *ctx;
    int page;
    hop_xfer_task_id selected_task;
    int selected_file;
    hop_xfer_task_id cancel_confirm_task;
    uint32_t file_offset;
    int scroll_reset_pending;
    hopdesk_ui_settings settings;
} hopdesk_ui_state;

/* Single UI state owner: defined in src/ui/hopdesk_ui.c. */
extern hopdesk_ui_state g_ui;

/* Shared UI helpers & primitives (src/ui/ui_common.c) */
void ui_draw_help_hint(cui_ctx *ui, const char *id, const char *tip);
void ui_draw_heading_with_help(cui_ctx *ui, const char *title, int level,
                               const char *help_id, const char *tip);
void ui_draw_stat_card(cui_ctx *ui, const char *title, const char *value,
                       const char *detail, cui_tone tone);
void ui_toast(const char *title, const char *detail, cui_tone tone);
void ui_format_bytes(uint64_t bytes, char *out, size_t cap);

int ui_audio_mode_to_dir(unsigned mode);
unsigned ui_audio_dir_to_mode(int dir);
const char *ui_audio_direction_summary(void);
cui_tone ui_audio_direction_tone(void);

const char *ui_link_status_text(void);
cui_tone ui_link_status_tone(void);
const char *ui_capability_owner_text(unsigned bit);
cui_tone ui_capability_owner_tone(unsigned bit);
const char *ui_input_summary_text(void);
cui_tone ui_input_summary_tone(void);
void ui_draw_capability_badges(cui_ctx *ui, unsigned input_mode,
                               unsigned audio_mode, int show_empty);

const char *ui_current_channel_label(void);
void ui_open_settings_tab(int tab);

void ui_apply_input_mode(unsigned next_mode, const char *detail_on,
                         const char *detail_off, int enabled);
void ui_apply_audio_direction(int dir);
void ui_apply_theme(cui_ctx *ui, int ui_theme, int persist);
void ui_apply_lang(int ui_lang, int persist);
void ui_action_disconnect(void);
void ui_action_reconnect(void);

void ui_trigger_permission_action(int action);
void ui_draw_permissions_card(cui_ctx *ui);
void ui_draw_permission_row(cui_ctx *ui, const char *title, const char *desc, int known, int ok,
                            const char *button, const char *icon, int action);
void ui_draw_capture_row(cui_ctx *ui);
void ui_draw_permission_tools(cui_ctx *ui);

/* Top-level pages */
void ui_draw_overview(cui_ctx *ui);
void ui_draw_device(cui_ctx *ui);
void ui_draw_transfer(cui_ctx *ui);

/* Settings state machine & tab shell (src/ui/ui_settings_state.c) */
void ui_settings_load(void);
void ui_settings_mark_dirty(void);
void ui_settings_reset(void);
void ui_settings_save(void);
void ui_draw_settings_bar(cui_ctx *ui);
void ui_draw_settings(cui_ctx *ui);

/* Settings tab renderers */
void ui_draw_settings_connection(cui_ctx *ui);
void ui_draw_settings_audio(cui_ctx *ui);
void ui_draw_settings_input_and_display(cui_ctx *ui);
void ui_draw_settings_transfer(cui_ctx *ui);
void ui_draw_settings_maintenance(cui_ctx *ui);

#endif /* HOPDESK_UI_INTERNAL_H */
