/* Shared UI primitives, status/capability helpers, host actions, and permissions card. */
#include "ui_internal.h"

#include <stdio.h>
#include <string.h>

void ui_draw_help_hint(cui_ctx *ui, const char *id, const char *tip) {
    if (!ui || !id || !tip || !tip[0]) return;
    cui_push_id(ui, id);
    (void)cui_icon_button_ex(ui, CUI_ICON_CIRCLE_HELP, &(cui_button_opts){
        .variant = CUI_BUTTON_GHOST,
        .size = CUI_SIZE_SM
    });
    cui_pop_id(ui);
    if (cui_hover_card_begin(ui, id, &(cui_hover_card_opts){
            .placement = CUI_PLACE_BOTTOM,
            .width = 300.0f,
            .delay = 0.2f
        })) {
        cui_secondary(ui, tip);
        cui_hover_card_end(ui);
    }
}

void ui_draw_heading_with_help(cui_ctx *ui, const char *title, int level,
                               const char *help_id, const char *tip) {
    cui_row(ui, .align = CUI_ALIGN_CENTER, .gap = 4) {
        cui_heading(ui, title, level);
        ui_draw_help_hint(ui, help_id, tip);
    }
}

void ui_draw_stat_card(cui_ctx *ui, const char *title, const char *value,
                       const char *detail, cui_tone tone) {
    cui_card(ui, .width = CUI_GROW(1), .min_width = 190, .pad = 16, .gap = 8) {
        cui_secondary(ui, title);
        cui_heading(ui, value, 3);
        cui_badge_ex(ui, detail, &(cui_badge_opts){.tone = tone, .dot = true});
    }
}

void ui_toast(const char *title, const char *detail, cui_tone tone) {
    if (!g_ui.ctx) return;
    cui_toast_ex(g_ui.ctx, title, &(cui_toast_opts){
        .description = detail,
        .tone = tone,
        .duration = 4.0f
    });
}

void ui_format_bytes(uint64_t bytes, char *out, size_t cap) {
    static const char *units[] = {"B", "KB", "MB", "GB", "TB"};
    double value = (double)bytes;
    int unit = 0;
    while (value >= 1024.0 && unit < 4) {
        value /= 1024.0;
        ++unit;
    }
    if (unit == 0) snprintf(out, cap, "%llu B", (unsigned long long)bytes);
    else snprintf(out, cap, "%.1f %s", value, units[unit]);
}

int ui_audio_mode_to_dir(unsigned mode) {
    if ((mode & HOP_AUDIO_SEND) && !(mode & HOP_AUDIO_PLAY)) return 1;
    if ((mode & HOP_AUDIO_PLAY) && !(mode & HOP_AUDIO_SEND)) return 2;
    if (mode & HOP_AUDIO_SEND) return 1;
    return 0;
}

unsigned ui_audio_dir_to_mode(int dir) {
    if (dir == 1) return HOP_AUDIO_SEND;
    if (dir == 2) return HOP_AUDIO_PLAY;
    return 0u;
}

const char *ui_audio_direction_summary(void) {
    unsigned req = g_ui.model.audio_requested & HOP_AUDIO_MODES;
    unsigned act = g_ui.model.audio_active & HOP_AUDIO_MODES;
    unsigned peer = g_ui.model.peer_audio_mode & HOP_AUDIO_MODES;
    if (g_ui.model.audio_unavailable) return T(AUDIO_SUMMARY_UNAVAIL);
    if (act & HOP_AUDIO_SEND) return T(AUDIO_SUMMARY_SENDING);
    if (act & HOP_AUDIO_PLAY) return T(AUDIO_SUMMARY_PLAYING);
    if (req == 0u) return T(AUDIO_SUMMARY_OFF);
    if (!g_ui.model.connected) return req == HOP_AUDIO_SEND ? T(AUDIO_SUMMARY_WAIT_SEND) : T(AUDIO_SUMMARY_WAIT_PLAY);
    if (g_ui.model.peer_capabilities_known && req == HOP_AUDIO_PLAY && peer == HOP_AUDIO_PLAY)
        return T(AUDIO_SUMMARY_CONFLICT_PLAY);
    if (g_ui.model.peer_capabilities_known && req == HOP_AUDIO_SEND && peer == HOP_AUDIO_SEND)
        return T(AUDIO_SUMMARY_CONFLICT_SEND);
    if (req == HOP_AUDIO_SEND) return T(AUDIO_SUMMARY_READY_SEND);
    if (req == HOP_AUDIO_PLAY) return T(AUDIO_SUMMARY_READY_PLAY);
    return T(AUDIO_SUMMARY_STANDBY);
}

cui_tone ui_audio_direction_tone(void) {
    if (g_ui.model.audio_unavailable) return CUI_TONE_WARNING;
    if (g_ui.model.audio_active) return CUI_TONE_SUCCESS;
    if (g_ui.model.connected && g_ui.model.peer_capabilities_known &&
        ((g_ui.model.audio_requested == HOP_AUDIO_PLAY && g_ui.model.peer_audio_mode == HOP_AUDIO_PLAY) ||
         (g_ui.model.audio_requested == HOP_AUDIO_SEND && g_ui.model.peer_audio_mode == HOP_AUDIO_SEND)))
        return CUI_TONE_WARNING;
    if (g_ui.model.audio_requested) return CUI_TONE_INFO;
    return CUI_TONE_NEUTRAL;
}

const char *ui_link_status_text(void) {
    if (g_ui.model.connected) return T(STATUS_CONNECTED);
    if (g_ui.model.manually_disconnected) return T(STATUS_DISCONNECTED_MANUAL);
    return T(STATUS_DISCONNECTED);
}

cui_tone ui_link_status_tone(void) {
    if (g_ui.model.connected) return CUI_TONE_SUCCESS;
    if (g_ui.model.manually_disconnected) return CUI_TONE_WARNING;
    return CUI_TONE_NEUTRAL;
}

const char *ui_capability_owner_text(unsigned bit) {
    if (g_ui.model.config.input_mode & bit) return T(CAP_OWNER_LOCAL);
    if (g_ui.model.connected && (g_ui.model.peer_input_mode & bit)) return T(CAP_OWNER_PEER);
    return T(CAP_OWNER_NONE);
}

cui_tone ui_capability_owner_tone(unsigned bit) {
    if (g_ui.model.config.input_mode & bit) return CUI_TONE_INFO;
    if (g_ui.model.connected && (g_ui.model.peer_input_mode & bit)) return CUI_TONE_SUCCESS;
    return CUI_TONE_NEUTRAL;
}

const char *ui_input_summary_text(void) {
    int lm = (g_ui.model.config.input_mode & HOP_INPUT_MOUSE) != 0;
    int lk = (g_ui.model.config.input_mode & HOP_INPUT_KEYBOARD) != 0;
    int pm = g_ui.model.connected && (g_ui.model.peer_input_mode & HOP_INPUT_MOUSE) != 0;
    int pk = g_ui.model.connected && (g_ui.model.peer_input_mode & HOP_INPUT_KEYBOARD) != 0;
    if (lm && lk) return T(CAP_INPUT_BOTH_LOCAL);
    if (pm && pk) return T(CAP_INPUT_BOTH_PEER);
    if (lm && pk) return T(CAP_INPUT_MOUSE_LOCAL_KBD_PEER);
    if (pm && lk) return T(CAP_INPUT_MOUSE_PEER_KBD_LOCAL);
    if (lm) return T(CAP_INPUT_MOUSE_LOCAL);
    if (lk) return T(CAP_INPUT_KBD_LOCAL);
    if (pm) return T(CAP_INPUT_MOUSE_PEER);
    if (pk) return T(CAP_INPUT_KBD_PEER);
    return T(CAP_INPUT_NONE);
}

cui_tone ui_input_summary_tone(void) {
    if (g_ui.model.sharing) return CUI_TONE_INFO;
    if (g_ui.model.config.input_mode & HOP_INPUT_MODES) return CUI_TONE_INFO;
    if (g_ui.model.connected && (g_ui.model.peer_input_mode & HOP_INPUT_MODES)) return CUI_TONE_SUCCESS;
    return CUI_TONE_NEUTRAL;
}

void ui_draw_capability_badges(cui_ctx *ui, unsigned input_mode,
                               unsigned audio_mode, int show_empty) {
    int any = 0;
    cui_row(ui, .width = CUI_FILL, .gap = 6, .wrap = true) {
        if (input_mode & HOP_INPUT_MOUSE) {
            cui_badge_ex(ui, T(CAP_MOUSE), &(cui_badge_opts){.tone = CUI_TONE_INFO, .size = CUI_SIZE_SM});
            any = 1;
        }
        if (input_mode & HOP_INPUT_KEYBOARD) {
            cui_badge_ex(ui, T(CAP_KEYBOARD), &(cui_badge_opts){.tone = CUI_TONE_INFO, .size = CUI_SIZE_SM});
            any = 1;
        }
        if (audio_mode & HOP_AUDIO_SEND) {
            cui_badge_ex(ui, T(CAP_AUDIO_SEND), &(cui_badge_opts){.tone = CUI_TONE_SUCCESS, .size = CUI_SIZE_SM});
            any = 1;
        }
        if (audio_mode & HOP_AUDIO_PLAY) {
            cui_badge_ex(ui, T(CAP_AUDIO_PLAY), &(cui_badge_opts){.tone = CUI_TONE_SUCCESS, .size = CUI_SIZE_SM});
            any = 1;
        }
        if (!any && show_empty) {
            cui_badge_ex(ui, T(CAP_NONE), &(cui_badge_opts){.tone = CUI_TONE_NEUTRAL, .size = CUI_SIZE_SM});
        }
    }
}

const char *ui_current_channel_label(void) {
    return strcmp(HOP_CHANNEL, "dev") == 0 ? T(VER_CHANNEL_DEV) : T(VER_CHANNEL_STABLE);
}

void ui_open_settings_tab(int tab) {
    g_ui.settings.tab = tab;
    hopdesk_ui_show_page(HOPDESK_UI_SETTINGS);
}

void ui_apply_input_mode(unsigned next_mode, const char *detail_on,
                         const char *detail_off, int enabled) {
    next_mode &= HOP_INPUT_MODES;
    g_ui.model.config.input_mode = next_mode;
    g_ui.settings.cfg.input_mode = next_mode;
    g_ui.settings.provide_mouse = (next_mode & HOP_INPUT_MOUSE) != 0;
    g_ui.settings.provide_keyboard = (next_mode & HOP_INPUT_KEYBOARD) != 0;
    if (enabled) g_ui.model.peer_input_mode &= ~next_mode;
    if (g_ui.ops && g_ui.ops->set_input_mode) {
        g_ui.ops->set_input_mode(next_mode);
        ui_toast(T(TOAST_INPUT_UPDATED), enabled ? detail_on : detail_off,
                 enabled ? CUI_TONE_INFO : CUI_TONE_NEUTRAL);
    }
}

void ui_apply_audio_direction(int dir) {
    unsigned next = ui_audio_dir_to_mode(dir);
    g_ui.settings.audio_dir = dir;
    g_ui.settings.cfg.audio_mode = next;
    g_ui.model.config.audio_mode = next;
    if (g_ui.ops && g_ui.ops->set_audio_mode) {
        g_ui.ops->set_audio_mode(next);
        if (next == HOP_AUDIO_SEND) {
            ui_toast(T(AUDIO_TOAST_SWITCHED),
                g_ui.model.connected ? T(AUDIO_TOAST_SEND_ON) : T(AUDIO_TOAST_SEND_WAIT),
                CUI_TONE_SUCCESS);
        } else if (next == HOP_AUDIO_PLAY) {
            ui_toast(T(AUDIO_TOAST_SWITCHED),
                g_ui.model.connected ? T(AUDIO_TOAST_PLAY_ON) : T(AUDIO_TOAST_PLAY_WAIT),
                CUI_TONE_SUCCESS);
        } else {
            ui_toast(T(AUDIO_TOAST_OFF),
                g_ui.model.connected ? T(AUDIO_TOAST_OFF_BOTH) : T(AUDIO_TOAST_OFF_LOCAL),
                CUI_TONE_INFO);
        }
    } else {
        ui_settings_mark_dirty();
    }
}

void ui_apply_theme(cui_ctx *ui, int ui_theme, int persist) {
    if (ui_theme < HOP_THEME_SYSTEM || ui_theme > HOP_THEME_DARK)
        ui_theme = HOP_THEME_SYSTEM;
    g_ui.model.config.ui_theme = ui_theme;
    g_ui.settings.cfg.ui_theme = ui_theme;
    g_ui.settings.ui_theme = ui_theme;
    if (g_ui.ops && g_ui.ops->apply_theme) {
        g_ui.ops->apply_theme(ui_theme, persist);
    } else if (ui && ui_theme != HOP_THEME_SYSTEM) {
        cui_set_theme(ui, ui_theme == HOP_THEME_DARK ? CUI_THEME_DARK : CUI_THEME_LIGHT);
    }
}

void ui_apply_lang(int ui_lang, int persist) {
    if (ui_lang < HOP_LANG_AUTO || ui_lang > HOP_LANG_EN)
        ui_lang = HOP_LANG_AUTO;
    g_ui.model.config.ui_lang = ui_lang;
    g_ui.settings.cfg.ui_lang = ui_lang;
    g_ui.settings.ui_lang = ui_lang;
    hop_i18n_set_lang(ui_lang);
    if (g_ui.ops && g_ui.ops->apply_lang) {
        g_ui.ops->apply_lang(ui_lang, persist);
    }
    if (g_ui.ctx) cui_request_redraw(g_ui.ctx);
}

void ui_action_disconnect(void) {
    if (!g_ui.ops || !g_ui.ops->disconnect) return;
    g_ui.ops->disconnect();
    ui_toast(T(TOAST_DISCONNECT_TITLE), T(TOAST_DISCONNECT_BODY), CUI_TONE_WARNING);
}

void ui_action_reconnect(void) {
    if (!g_ui.ops || !g_ui.ops->reconnect) return;
    g_ui.ops->reconnect();
    ui_toast(T(TOAST_RECONNECT_TITLE), T(TOAST_RECONNECT_BODY), CUI_TONE_INFO);
}

void ui_trigger_permission_action(int action) {
    int ok = 0;
    if (g_ui.ops && g_ui.ops->permission_action) {
        ok = g_ui.ops->permission_action(action);
    } else if (action == HOPDESK_UI_PERM_DIALOG && g_ui.ops && g_ui.ops->request_permissions) {
        g_ui.ops->request_permissions();
        ok = 1;
    }
    switch (action) {
        case HOPDESK_UI_PERM_ACCESSIBILITY:
            ui_toast(ok ? T(PERM_TOAST_AX_OK) : T(PERM_TOAST_OPEN_FAIL),
                     ok ? T(PERM_TOAST_AX_BODY) : T(PERM_TOAST_OPEN_FAIL_BODY),
                     ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_INPUT_MONITORING:
            ui_toast(ok ? T(PERM_TOAST_LISTEN_OK) : T(PERM_TOAST_OPEN_FAIL),
                     ok ? T(PERM_TOAST_LISTEN_BODY) : T(PERM_TOAST_OPEN_FAIL_BODY),
                     ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_SCREEN_AUDIO:
            ui_toast(ok ? T(PERM_TOAST_AUDIO_OK) : T(PERM_TOAST_OPEN_FAIL),
                     ok ? T(PERM_TOAST_AUDIO_BODY) : T(PERM_TOAST_OPEN_FAIL_BODY),
                     ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_ELEVATE:
            ui_toast(ok ? T(PERM_TOAST_ELEVATE_OK) : T(PERM_TOAST_ELEVATE_FAIL),
                     ok ? T(PERM_TOAST_ELEVATE_OK_BODY) : T(PERM_TOAST_ELEVATE_FAIL_BODY),
                     ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_FIREWALL_ALLOW:
            ui_toast(ok ? T(PERM_TOAST_FW_OK) : T(PERM_TOAST_FW_FAIL),
                     ok ? T(PERM_TOAST_FW_OK_BODY) : T(PERM_TOAST_FW_FAIL_BODY),
                     ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_FIREWALL_OPEN:
            if (!ok) ui_toast(T(PERM_TOAST_FW_OPEN_FAIL), T(PERM_TOAST_FW_OPEN_FAIL_BODY), CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_REVEAL_APP:
            if (!ok) ui_toast(T(PERM_TOAST_OPEN_FAIL), T(PERM_TOAST_OPEN_FAIL_BODY), CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_RESET_TCC:
            ui_toast(ok ? T(PERM_TOAST_RESET_OK) : T(PERM_TOAST_RESET_FAIL),
                     ok ? T(PERM_TOAST_RESET_OK_BODY) : T(PERM_TOAST_RESET_FAIL_BODY),
                     ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_RESTART_AGENT:
            if (ok == HOPDESK_UI_ACTION_BUSY)
                ui_toast(T(PERM_TOAST_RESTART_BUSY), T(PERM_TOAST_RESTART_BUSY_BODY), CUI_TONE_WARNING);
            else
                ui_toast(ok ? T(PERM_TOAST_RESTART_OK) : T(PERM_TOAST_RESTART_FAIL),
                         ok ? T(PERM_TOAST_RESTART_OK_BODY) : T(PERM_TOAST_RESTART_FAIL_BODY),
                         ok ? CUI_TONE_INFO : CUI_TONE_WARNING);
            break;
        case HOPDESK_UI_PERM_LOGIN_ITEMS:
            if (!ok) ui_toast(T(PERM_TOAST_OPEN_FAIL), T(PERM_TOAST_OPEN_FAIL_BODY), CUI_TONE_WARNING);
            break;
        default:
            break;
    }
}

/* One checklist line: title + purpose, live status, and the action that fixes
 * it. known=0 renders an "optional/unknown" neutral badge. */
void ui_draw_permission_row(cui_ctx *ui, const char *title, const char *desc, int known, int ok,
                            const char *button, const char *icon, int action) {
    cui_column(ui, .width = CUI_FILL, .gap = 4) {
        cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 12) {
            cui_text(ui, title);
            cui_row(ui, .gap = 8, .align = CUI_ALIGN_CENTER) {
                cui_badge_ex(ui, !known ? T(PERM_STATE_OPTIONAL) : (ok ? T(PERM_STATE_GRANTED) : T(PERM_STATE_MISSING)),
                    &(cui_badge_opts){.tone = !known ? CUI_TONE_NEUTRAL : (ok ? CUI_TONE_SUCCESS : CUI_TONE_WARNING),
                                      .dot = true, .size = CUI_SIZE_SM});
                if (cui_button_ex(ui, button, &(cui_button_opts){
                        .variant = (known && !ok) ? CUI_BUTTON_PRIMARY : CUI_BUTTON_OUTLINE,
                        .size = CUI_SIZE_SM,
                        .icon = icon,
                        .disabled = !g_ui.ops || !g_ui.ops->permission_action
                    })) {
                    ui_trigger_permission_action(action);
                }
            }
        }
        cui_muted(ui, desc);
    }
}

/* Granted is not the same as working: show whether the background actually
 * installed its event tap, and when only a restart can help. */
void ui_draw_capture_row(cui_ctx *ui) {
    const char *state;
    cui_tone tone;
    if (!g_ui.model.capture_known) return;
    if (g_ui.model.capture_active) {
        state = T(PERM_CAPTURE_ACTIVE); tone = CUI_TONE_SUCCESS;
    } else if (g_ui.model.capture_needs_restart) {
        state = T(PERM_CAPTURE_RESTART); tone = CUI_TONE_DANGER;
    } else {
        state = T(PERM_CAPTURE_WAITING); tone = CUI_TONE_WARNING;
    }
    cui_column(ui, .width = CUI_FILL, .gap = 4) {
        cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 12) {
            cui_text(ui, T(PERM_ROW_CAPTURE_TITLE));
            cui_badge_ex(ui, state, &(cui_badge_opts){.tone = tone, .dot = true, .size = CUI_SIZE_SM});
        }
        cui_muted(ui, g_ui.model.capture_needs_restart ? T(PERM_ROW_CAPTURE_DESC_RESTART)
                                                       : T(PERM_ROW_CAPTURE_DESC));
    }
}

void ui_draw_permission_tools(cui_ctx *ui) {
    const unsigned tools = g_ui.model.permission_tools;
    const int can = g_ui.ops && g_ui.ops->permission_action;
    if (!tools) return;
    cui_separator(ui);
    cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true, .align = CUI_ALIGN_CENTER) {
        if ((tools & HOPDESK_UI_TOOL_RESTART_AGENT) &&
            cui_button_ex(ui, T(PERM_BTN_RESTART_AGENT), &(cui_button_opts){
                .variant = g_ui.model.capture_needs_restart ? CUI_BUTTON_PRIMARY : CUI_BUTTON_SECONDARY,
                .size = CUI_SIZE_SM, .icon = CUI_ICON_REFRESH_CW, .disabled = !can
            })) {
            ui_trigger_permission_action(HOPDESK_UI_PERM_RESTART_AGENT);
        }
        if ((tools & HOPDESK_UI_TOOL_REVEAL_APP) &&
            cui_button_ex(ui, T(PERM_BTN_REVEAL), &(cui_button_opts){
                .variant = CUI_BUTTON_OUTLINE, .size = CUI_SIZE_SM, .icon = CUI_ICON_FOLDER_OPEN, .disabled = !can
            })) {
            ui_trigger_permission_action(HOPDESK_UI_PERM_REVEAL_APP);
        }
        if ((tools & HOPDESK_UI_TOOL_RESET_TCC) && can &&
            cui_confirm_button_ex(ui, T(PERM_BTN_RESET), &(cui_confirm_opts){
                .confirm_label = T(PERM_BTN_RESET_CONFIRM),
                .icon = CUI_ICON_ROTATE_CCW,
                .variant = CUI_BUTTON_OUTLINE,
                .size = CUI_SIZE_SM,
                .timeout = 4.0f
            })) {
            ui_trigger_permission_action(HOPDESK_UI_PERM_RESET_TCC);
        }
        cui_spacer(ui);
        ui_draw_help_hint(ui, "help-perm-repair", T(PERM_TIP_REPAIR));
    }
}

void ui_draw_permissions_card(cui_ctx *ui) {
    cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
        cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
#ifdef _WIN32
            ui_draw_heading_with_help(ui, T(PERM_CARD_TITLE), 3, "help-perm-win", T(PERM_TIP_WIN));
            cui_badge_ex(ui, g_ui.model.permission_elevated ? T(PERM_BADGE_ADMIN) : T(PERM_BADGE_STANDARD),
                &(cui_badge_opts){.tone = g_ui.model.permission_elevated ? CUI_TONE_SUCCESS : CUI_TONE_INFO, .dot = true});
#else
            int all_ok = g_ui.model.permissions_known &&
                         g_ui.model.permission_post &&
                         g_ui.model.permission_listen &&
                         g_ui.model.permission_accessibility &&
                         (!g_ui.model.capture_known || g_ui.model.capture_active);
            ui_draw_heading_with_help(ui, T(PERM_CARD_TITLE), 3, "help-perm-mac", T(PERM_TIP_MAC));
            cui_badge_ex(ui, all_ok ? T(PERM_BADGE_READY) : T(PERM_BADGE_NEEDED),
                &(cui_badge_opts){.tone = all_ok ? CUI_TONE_SUCCESS : CUI_TONE_WARNING, .dot = true});
#endif
        }

#ifdef _WIN32
        cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
            if (cui_button_ex(ui, g_ui.model.permission_elevated ? T(PERM_BTN_IS_ADMIN) : T(PERM_BTN_ELEVATE),
                    &(cui_button_opts){
                        .variant = g_ui.model.permission_elevated ? CUI_BUTTON_OUTLINE : CUI_BUTTON_PRIMARY,
                        .size = CUI_SIZE_SM,
                        .icon = CUI_ICON_SHIELD,
                        .disabled = g_ui.model.permission_elevated || !g_ui.ops || !g_ui.ops->permission_action
                    })) {
                ui_trigger_permission_action(HOPDESK_UI_PERM_ELEVATE);
            }
            if (cui_button_ex(ui, T(PERM_BTN_FW_ALLOW), &(cui_button_opts){
                    .variant = CUI_BUTTON_SECONDARY,
                    .size = CUI_SIZE_SM,
                    .icon = CUI_ICON_WIFI,
                    .disabled = !g_ui.ops || !g_ui.ops->permission_action
                })) {
                ui_trigger_permission_action(HOPDESK_UI_PERM_FIREWALL_ALLOW);
            }
            if (cui_button_ex(ui, T(PERM_BTN_FW_OPEN), &(cui_button_opts){
                    .variant = CUI_BUTTON_OUTLINE,
                    .size = CUI_SIZE_SM,
                    .disabled = !g_ui.ops || !g_ui.ops->permission_action
                })) {
                ui_trigger_permission_action(HOPDESK_UI_PERM_FIREWALL_OPEN);
            }
        }
#else
        {
            const int known = g_ui.model.permissions_known;
            const int ax_ok = known && g_ui.model.permission_accessibility && g_ui.model.permission_post;
            const int listen_ok = known && g_ui.model.permission_listen;
            ui_draw_permission_row(ui, T(PERM_ROW_AX_TITLE), T(PERM_ROW_AX_DESC), known, ax_ok,
                                   T(PERM_BTN_AX), CUI_ICON_SHIELD, HOPDESK_UI_PERM_ACCESSIBILITY);
            ui_draw_permission_row(ui, T(PERM_ROW_LISTEN_TITLE), T(PERM_ROW_LISTEN_DESC), known, listen_ok,
                                   T(PERM_BTN_LISTEN), CUI_ICON_KEYBOARD, HOPDESK_UI_PERM_INPUT_MONITORING);
            ui_draw_capture_row(ui);
            ui_draw_permission_row(ui, T(PERM_ROW_AUDIO_TITLE), T(PERM_ROW_AUDIO_DESC), 0, 0,
                                   T(PERM_BTN_AUDIO), CUI_ICON_VOLUME_2, HOPDESK_UI_PERM_SCREEN_AUDIO);
            ui_draw_permission_tools(ui);
        }
#endif
        if (g_ui.model.app_path[0]) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 8) {
                char path_line[560];
                snprintf(path_line, sizeof(path_line), T(PERM_PATH_LABEL), g_ui.model.app_path);
                cui_muted(ui, path_line);
                if (cui_button_ex(ui, T(BTN_COPY_PATH), &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .size = CUI_SIZE_SM,
                        .icon = CUI_ICON_COPY,
                        .disabled = !g_ui.ops || !g_ui.ops->copy_text
                    }) && g_ui.ops && g_ui.ops->copy_text) {
                    if (g_ui.ops->copy_text(g_ui.model.app_path))
                        ui_toast(T(TOAST_COPIED_PATH), T(TOAST_COPIED_PATH_BODY), CUI_TONE_SUCCESS);
                }
            }
        }
    }
}
