/* Settings form state machine, validation, persistence bar, and tab router. */
#include "ui_internal.h"

#include <stdio.h>
#include <stdlib.h>

static const char *const k_settings_tab_icons[] = {
    CUI_ICON_WIFI, CUI_ICON_KEYBOARD, CUI_ICON_VOLUME_2, CUI_ICON_REPEAT, CUI_ICON_TERMINAL
};

static int parse_u16(const char *text, uint16_t *out) {
    char *end = NULL;
    unsigned long value;
    if (!text || !text[0] || !out) return 0;
    value = strtoul(text, &end, 0);
    if (end == text || !end || *end || value > 65535ul) return 0;
    *out = (uint16_t)value;
    return 1;
}

void ui_settings_load(void) {
    hopdesk_ui_settings *s = &g_ui.settings;
    const hop_config *c = &g_ui.model.config;
    s->cfg = *c;
    s->port = c->port;
    s->data_port = c->data_port;
    s->audio_port = c->audio_port ? c->audio_port : 24819;
    s->switch_delay = c->switch_delay_ms;
    s->cooldown = c->switch_cooldown_ms;
    s->margin = c->edge_margin_px;
    s->mouse_scale = c->mouse_scale_pct ? c->mouse_scale_pct : 100;
    s->wheel_scale = c->wheel_scale_pct ? c->wheel_scale_pct : 100;
    s->wheel_invert = c->wheel_invert != 0;
    s->clip_text = c->clip_text != 0;
    s->clip_image = c->clip_image != 0;
    s->clip_file = c->clip_file != 0;
    s->wake_sec = c->disp_wake_sec;
    s->wake_delay_ms = c->disp_wake_delay_ms;
    s->wake_settle_ms = c->disp_wake_settle_ms;
    s->wake_timeout_ms = c->disp_wake_timeout_ms;
    s->ddc_retries = c->disp_ddc_retries ? c->disp_ddc_retries : 3;
    s->verify_timeout_ms = c->disp_verify_timeout_ms ? c->disp_verify_timeout_ms : 8000;
    s->poll_ms = c->disp_poll_ms ? c->disp_poll_ms : 200;
    s->monitor_index = c->disp_monitor_index;
    s->audio_keepalive_ms = c->audio_keepalive_ms ? c->audio_keepalive_ms : 1000;
    s->audio_peer_timeout_ms = c->audio_peer_timeout_ms ? c->audio_peer_timeout_ms : 3000;
    s->audio_send_limit_ms = c->audio_send_limit_ms ? c->audio_send_limit_ms : 120;
    s->shared_display = c->disp_shared != 0;
    s->sleep_fallback = c->disp_sleep_fallback != 0;
    s->chunk_kb = c->xfer_chunk_kb;
    s->rate_limit = c->xfer_rate_limit_mib;
    snprintf(s->disp_win, sizeof(s->disp_win), "0x%02X", (unsigned)c->disp_win_input);
    snprintf(s->disp_mac, sizeof(s->disp_mac), "0x%02X", (unsigned)c->disp_mac_input);
    {
        int pcount = (int)hop_display_input_preset_count();
        int wp = hop_display_input_find_preset(c->disp_win_input);
        int mp = hop_display_input_find_preset(c->disp_mac_input);
        s->win_input_preset = wp >= 0 ? wp : pcount;
        s->mac_input_preset = mp >= 0 ? mp : pcount;
    }
    s->role = (int)c->role;
    s->server_edge = c->server_edge;
    s->client_edge = c->client_edge;
    s->ui_theme = (c->ui_theme >= HOP_THEME_SYSTEM && c->ui_theme <= HOP_THEME_DARK)
        ? c->ui_theme : HOP_THEME_SYSTEM;
    s->ui_lang = (c->ui_lang >= HOP_LANG_AUTO && c->ui_lang <= HOP_LANG_EN)
        ? c->ui_lang : HOP_LANG_AUTO;
    s->log_level = (c->log_level >= HOP_LOG_INFO && c->log_level <= HOP_LOG_OFF)
        ? c->log_level : HOP_LOG_INFO;
    s->update_channel = (c->update_channel == HOP_UPDATE_CHANNEL_DEV)
        ? HOP_UPDATE_CHANNEL_DEV : HOP_UPDATE_CHANNEL_STABLE;
    s->provide_mouse = (c->input_mode & HOP_INPUT_MOUSE) != 0;
    s->provide_keyboard = (c->input_mode & HOP_INPUT_KEYBOARD) != 0;
    s->audio_dir = ui_audio_mode_to_dir(c->audio_mode);
    s->loaded = 1;
}

void ui_settings_mark_dirty(void) {
    g_ui.settings.dirty = 1;
    if (!g_ui.settings.saving)
        snprintf(g_ui.settings.note, sizeof(g_ui.settings.note), "%s", T(SETTINGS_NOTE_UNSAVED));
}

void ui_settings_reset(void) {
    if (g_ui.ops && g_ui.ops->default_config) g_ui.ops->default_config(&g_ui.settings.cfg);
    else hop_config_defaults(&g_ui.settings.cfg);
    g_ui.model.config = g_ui.settings.cfg;
    g_ui.settings.loaded = 0;
    ui_settings_load();
    ui_apply_theme(g_ui.ctx, g_ui.settings.ui_theme, 0);
    ui_apply_lang(g_ui.settings.ui_lang, 0);
    ui_settings_mark_dirty();
}

static int settings_build_config(hop_config *out) {
    hopdesk_ui_settings *s = &g_ui.settings;
    uint16_t win_input, mac_input;
    char err[256] = {0};
    if (!out) return 0;
    *out = s->cfg;
    if (s->port < 1 || s->port > 65535 ||
        s->data_port < 1 || s->data_port > 65535 ||
        s->audio_port < 1 || s->audio_port > 65535) {
        snprintf(s->note, sizeof(s->note), "%s", T(SETTINGS_ERR_PORTS));
        return 0;
    }
    if (!parse_u16(s->disp_win, &win_input) ||
        !parse_u16(s->disp_mac, &mac_input)) {
        snprintf(s->note, sizeof(s->note), "%s", T(SETTINGS_ERR_DISP_INPUT));
        return 0;
    }

    out->role = (hop_role)s->role;
    out->port = (uint16_t)s->port;
    out->data_port = (uint16_t)s->data_port;
    out->audio_port = (uint16_t)s->audio_port;
    out->server_edge = s->server_edge;
    out->client_edge = s->client_edge;
    out->switch_delay_ms = (int)s->switch_delay;
    out->switch_cooldown_ms = (int)s->cooldown;
    out->edge_margin_px = (int)s->margin;
    out->mouse_scale_pct = (int)s->mouse_scale;
    out->wheel_scale_pct = (int)s->wheel_scale;
    out->wheel_invert = s->wheel_invert ? 1 : 0;
    out->clip_text = s->clip_text ? 1 : 0;
    out->clip_image = s->clip_image ? 1 : 0;
    out->clip_file = s->clip_file ? 1 : 0;
    out->disp_win_input = win_input;
    out->disp_mac_input = mac_input;
    out->disp_wake_sec = (int)s->wake_sec;
    out->disp_wake_delay_ms = (int)s->wake_delay_ms;
    out->disp_wake_settle_ms = (int)s->wake_settle_ms;
    out->disp_wake_timeout_ms = (int)s->wake_timeout_ms;
    out->disp_ddc_retries = (int)s->ddc_retries;
    out->disp_verify_timeout_ms = (int)s->verify_timeout_ms;
    out->disp_poll_ms = (int)s->poll_ms;
    out->disp_monitor_index = (int)s->monitor_index;
    out->disp_shared = s->shared_display ? 1 : 0;
    out->disp_sleep_fallback = s->sleep_fallback ? 1 : 0;
    out->xfer_chunk_kb = (int)s->chunk_kb;
    out->xfer_rate_limit_mib = (int)s->rate_limit;
    out->input_mode = (s->provide_mouse ? HOP_INPUT_MOUSE : 0u) |
                      (s->provide_keyboard ? HOP_INPUT_KEYBOARD : 0u);
    out->audio_mode = ui_audio_dir_to_mode(s->audio_dir);
    out->audio_volume_pct = g_ui.model.audio_volume_pct;
    out->audio_keepalive_ms = (int)s->audio_keepalive_ms;
    out->audio_peer_timeout_ms = (int)s->audio_peer_timeout_ms;
    out->audio_send_limit_ms = (int)s->audio_send_limit_ms;
    out->ui_theme = (s->ui_theme >= HOP_THEME_SYSTEM && s->ui_theme <= HOP_THEME_DARK)
        ? s->ui_theme : HOP_THEME_SYSTEM;
    out->ui_lang = (s->ui_lang >= HOP_LANG_AUTO && s->ui_lang <= HOP_LANG_EN)
        ? s->ui_lang : HOP_LANG_AUTO;
    out->log_level = (s->log_level >= HOP_LOG_INFO && s->log_level <= HOP_LOG_OFF)
        ? s->log_level : HOP_LOG_INFO;
    out->update_channel = s->update_channel == HOP_UPDATE_CHANNEL_DEV
        ? HOP_UPDATE_CHANNEL_DEV : HOP_UPDATE_CHANNEL_STABLE;

    if (!hop_config_validate(out, 1, err, sizeof(err))) {
        snprintf(s->note, sizeof(s->note), "%s", err[0] ? err : T(SETTINGS_ERR_VALIDATE));
        return 0;
    }
    return 1;
}

void ui_settings_save(void) {
    hop_config config;
    if (g_ui.settings.saving) return;
    if (!settings_build_config(&config)) {
        ui_toast(T(TOAST_INVALID_TITLE), g_ui.settings.note, CUI_TONE_WARNING);
        return;
    }
    g_ui.settings.cfg = config;
    g_ui.settings.saving = 1;
    snprintf(g_ui.settings.note, sizeof(g_ui.settings.note), "%s", T(SETTINGS_NOTE_SAVING));
    if (g_ui.ops && g_ui.ops->save_config_async) g_ui.ops->save_config_async(&config);
    else hopdesk_ui_save_complete(0, T(SETTINGS_NOTE_NO_SERVICE));
}

void ui_draw_settings_bar(cui_ctx *ui) {
    const char *tabs[5] = {
        T(SETTINGS_TAB_CONN), T(SETTINGS_TAB_INPUT), T(SETTINGS_TAB_AUDIO),
        T(SETTINGS_TAB_TRANSFER), T(SETTINGS_TAB_MAINT)
    };
    if (!g_ui.settings.loaded) ui_settings_load();
    if (cui_shortcut(ui, CUI_MOD_PRIMARY, CUI_KEY_S) && g_ui.settings.dirty && !g_ui.settings.saving)
        ui_settings_save();

    cui_row(ui, .width = CUI_FILL, .align = CUI_ALIGN_CENTER, .gap = 10, .wrap = true) {
        if (cui_tabs_ex(ui, "hopdesk-settings-tabs", tabs, 5, &g_ui.settings.tab,
                &(cui_tabs_opts){.variant = CUI_TABS_PILL, .icons = k_settings_tab_icons})) {
            g_ui.scroll_reset_pending = 1;
        }
        cui_spacer(ui);
        if (g_ui.settings.dirty && !g_ui.settings.saving) {
            cui_badge_ex(ui, T(SETTINGS_UNSAVED), &(cui_badge_opts){.tone = CUI_TONE_WARNING, .dot = true});
        }
        if (cui_button_ex(ui, T(BTN_RESET_DEFAULTS), &(cui_button_opts){
                .variant = CUI_BUTTON_OUTLINE,
                .size = CUI_SIZE_SM,
                .icon = CUI_ICON_ROTATE_CCW,
                .disabled = g_ui.settings.saving
            })) {
            ui_settings_reset();
        }
        if (cui_button_ex(ui, g_ui.settings.saving ? T(BTN_SAVING) : T(BTN_SAVE), &(cui_button_opts){
                .variant = CUI_BUTTON_PRIMARY,
                .size = CUI_SIZE_SM,
                .icon = CUI_ICON_SAVE,
                .loading = g_ui.settings.saving,
                .disabled = !g_ui.settings.dirty || g_ui.settings.saving,
                .shortcut = "Ctrl S"
            })) {
            ui_settings_save();
        }
    }
    if (g_ui.settings.note[0]) cui_muted(ui, g_ui.settings.note);
}

void ui_draw_settings(cui_ctx *ui) {
    if (!g_ui.settings.loaded) ui_settings_load();
    switch (g_ui.settings.tab) {
        case 1: ui_draw_settings_input_and_display(ui); break;
        case 2: ui_draw_settings_audio(ui); break;
        case 3: ui_draw_settings_transfer(ui); break;
        case 4: ui_draw_settings_maintenance(ui); break;
        default: ui_draw_settings_connection(ui); break;
    }
}
