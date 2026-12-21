/* Settings tabs: Connection & Appearance, Audio, and Transfer & Clipboard. */
#include "ui_internal.h"
#include <stdio.h>

static const char *const k_theme_icons[] = {
    CUI_ICON_MONITOR, CUI_ICON_SUN, CUI_ICON_MOON
};
static const char *const k_audio_direction_icons[] = {
    CUI_ICON_VOLUME_X, CUI_ICON_SEND, CUI_ICON_VOLUME_2
};

void ui_draw_settings_connection(cui_ctx *ui) {
    const char *connect_modes[2] = { T(CONNECT_MODE_SERVER), T(CONNECT_MODE_CLIENT) };
    const char *themes[3] = { T(THEME_SYSTEM), T(THEME_LIGHT), T(THEME_DARK) };
    const char *langs[3] = { T(LANG_AUTO), T(LANG_ZH_CN), T(LANG_EN) };
    static const char *const k_lang_icons[3] = { CUI_ICON_GLOBE, NULL, NULL };

    cui_row(ui, .width = CUI_FILL, .gap = 14, .wrap = true, .align = CUI_ALIGN_START) {
        cui_card(ui, .width = CUI_GROW(3), .min_width = 360, .pad = 16, .gap = 12) {
            ui_draw_heading_with_help(ui, T(CONN_CARD_TITLE), 3, "help-conn-card", T(CONN_CARD_TIP));
            cui_row(ui, .width = CUI_FILL, .gap = 10, .align = CUI_ALIGN_START) {
                if (cui_input(ui, "setting-device-name", g_ui.settings.cfg.device_name,
                    sizeof(g_ui.settings.cfg.device_name), .label = T(CONN_FIELD_DEVICE_NAME),
                    .placeholder = T(CONN_FIELD_DEVICE_PH), .width = CUI_GROW(1)) & CUI_CHANGED)
                    ui_settings_mark_dirty();
                if (cui_select_ex(ui, "setting-connect-mode", connect_modes, 2, &g_ui.settings.role,
                    &(cui_select_opts){.label = T(CONN_FIELD_ROLE), .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            if (cui_input(ui, "setting-peer-host", g_ui.settings.cfg.peer_host,
                sizeof(g_ui.settings.cfg.peer_host), .label = T(CONN_FIELD_PEER_HOST),
                .placeholder = T(CONN_FIELD_PEER_HOST_PH),
                .disabled = g_ui.settings.role != HOP_ROLE_CLIENT, .width = CUI_FILL) & CUI_CHANGED)
                ui_settings_mark_dirty();
            cui_row(ui, .width = CUI_FILL, .gap = 10, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-control-port", &g_ui.settings.port, 1, 65535,
                    &(cui_number_opts){.label = T(CONN_FIELD_PORT), .step = 1, .decimals = 0, .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-data-port", &g_ui.settings.data_port, 1, 65535,
                    &(cui_number_opts){.label = T(CONN_FIELD_DATA_PORT), .step = 1, .decimals = 0, .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-audio-port", &g_ui.settings.audio_port, 1, 65535,
                    &(cui_number_opts){.label = T(CONN_FIELD_AUDIO_PORT), .step = 1, .decimals = 0, .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            if (cui_input(ui, "setting-token", g_ui.settings.cfg.token,
                sizeof(g_ui.settings.cfg.token), .label = T(CONN_FIELD_TOKEN), .password = true,
                .placeholder = T(CONN_FIELD_TOKEN_PH), .width = CUI_FILL) & CUI_CHANGED)
                ui_settings_mark_dirty();
            cui_separator(ui);
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                cui_row(ui, .align = CUI_ALIGN_CENTER, .gap = 4) {
                    cui_label(ui, T(CONN_SECTION_CONTROL));
                    ui_draw_help_hint(ui, "help-conn-ctrl", T(CONN_SECTION_CONTROL_TIP));
                }
                cui_badge_ex(ui, ui_link_status_text(),
                    &(cui_badge_opts){.tone = ui_link_status_tone(), .dot = true});
            }
            cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                if (g_ui.model.manually_disconnected) {
                    if (cui_button_ex(ui, T(BTN_RESUME_CONNECT), &(cui_button_opts){
                            .variant = CUI_BUTTON_PRIMARY,
                            .icon = CUI_ICON_LINK,
                            .disabled = !g_ui.ops || !g_ui.ops->reconnect
                        }))
                        ui_action_reconnect();
                    (void)cui_button_ex(ui, T(BTN_DISCONNECTED), &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .icon = CUI_ICON_PAUSE,
                        .disabled = true
                    });
                } else {
                    if (cui_button_ex(ui, T(BTN_DISCONNECT), &(cui_button_opts){
                            .variant = CUI_BUTTON_DANGER,
                            .icon = CUI_ICON_PAUSE,
                            .disabled = !g_ui.ops || !g_ui.ops->disconnect
                        }))
                        ui_action_disconnect();
                    if (cui_button_ex(ui, T(BTN_RECONNECT), &(cui_button_opts){
                            .variant = CUI_BUTTON_SECONDARY,
                            .icon = CUI_ICON_REFRESH_CW,
                            .disabled = !g_ui.ops || !g_ui.ops->reconnect
                        }))
                        ui_action_reconnect();
                }
            }
        }

        cui_column(ui, .width = CUI_GROW(2), .min_width = 300, .gap = 14) {
            cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
                ui_draw_heading_with_help(ui, T(APPEARANCE_CARD_TITLE), 3, "help-appearance", T(APPEARANCE_CARD_TIP));
                cui_muted(ui, T(APPEARANCE_LABEL_THEME));
                if (cui_segmented_ex(ui, "setting-ui-theme", themes, 3, &g_ui.settings.ui_theme,
                        &(cui_segmented_opts){.full_width = true, .icons = k_theme_icons})) {
                    ui_apply_theme(ui, g_ui.settings.ui_theme, 1);
                }
                cui_muted(ui, T(APPEARANCE_LABEL_LANG));
                if (cui_segmented_ex(ui, "setting-ui-lang", langs, 3, &g_ui.settings.ui_lang,
                        &(cui_segmented_opts){.full_width = true, .icons = k_lang_icons})) {
                    ui_apply_lang(g_ui.settings.ui_lang, 1);
                }
            }
            if (g_ui.model.autostart_supported) {
                int autostart_state = g_ui.model.autostart_state ? g_ui.model.autostart_state
                    : (g_ui.model.autostart_enabled ? HOPDESK_UI_AUTOSTART_ON : HOPDESK_UI_AUTOSTART_OFF);
                bool autostart_on = autostart_state != HOPDESK_UI_AUTOSTART_OFF;
                const int needs_approval = autostart_state == HOPDESK_UI_AUTOSTART_NEEDS_APPROVAL;
#ifdef _WIN32
                const char *autostart_tip = T(AUTOSTART_TIP_WIN);
#else
                const char *autostart_tip = T(AUTOSTART_TIP_MAC);
#endif
                cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
                    cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                        ui_draw_heading_with_help(ui, T(AUTOSTART_CARD_TITLE), 3, "help-autostart", autostart_tip);
                        cui_badge_ex(ui, needs_approval ? T(AUTOSTART_BADGE_APPROVAL)
                                                        : (autostart_on ? T(STATUS_ON) : T(STATUS_DISABLED)),
                            &(cui_badge_opts){.tone = needs_approval ? CUI_TONE_WARNING
                                                                     : (autostart_on ? CUI_TONE_SUCCESS : CUI_TONE_NEUTRAL),
                                              .dot = true});
                    }
                    if (cui_switch(ui, T(AUTOSTART_SWITCH), &autostart_on)) {
                        if (g_ui.ops && g_ui.ops->set_autostart) {
                            if (g_ui.ops->set_autostart(autostart_on ? 1 : 0)) {
                                g_ui.model.autostart_enabled = autostart_on ? 1 : 0;
                                ui_toast(autostart_on ? T(AUTOSTART_TOAST_ON) : T(AUTOSTART_TOAST_OFF),
                                         autostart_on ? T(AUTOSTART_TOAST_ON_BODY) : T(AUTOSTART_TOAST_OFF_BODY),
                                         CUI_TONE_SUCCESS);
                            } else {
                                ui_toast(T(AUTOSTART_TOAST_FAIL), T(AUTOSTART_TOAST_FAIL_BODY), CUI_TONE_WARNING);
                            }
                        }
                    }
                    if (needs_approval) cui_muted(ui, T(AUTOSTART_APPROVAL_HINT));
                    if ((g_ui.model.permission_tools & HOPDESK_UI_TOOL_LOGIN_ITEMS) &&
                        cui_button_ex(ui, T(AUTOSTART_BTN_LOGIN_ITEMS), &(cui_button_opts){
                            .variant = needs_approval ? CUI_BUTTON_PRIMARY : CUI_BUTTON_OUTLINE,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_EXTERNAL_LINK,
                            .disabled = !g_ui.ops || !g_ui.ops->permission_action
                        })) {
                        ui_trigger_permission_action(HOPDESK_UI_PERM_LOGIN_ITEMS);
                    }
                }
            }
            ui_draw_permissions_card(ui);
        }
    }
}

void ui_draw_settings_audio(cui_ctx *ui) {
    const char *audio_dirs[3] = { T(AUDIO_DIR_OFF), T(AUDIO_DIR_SEND), T(AUDIO_DIR_PLAY) };
    const char *peer_audio_text = T(AUDIO_PEER_UNKNOWN);
    cui_tone peer_audio_tone = CUI_TONE_NEUTRAL;
    if (g_ui.model.connected && g_ui.model.peer_capabilities_known) {
        if (g_ui.model.peer_audio_mode == HOP_AUDIO_SEND) {
            peer_audio_text = T(AUDIO_PEER_SEND);
            peer_audio_tone = CUI_TONE_INFO;
        } else if (g_ui.model.peer_audio_mode == HOP_AUDIO_PLAY) {
            peer_audio_text = T(AUDIO_PEER_PLAY);
            peer_audio_tone = CUI_TONE_INFO;
        } else if (g_ui.model.peer_audio_mode == HOP_AUDIO_MODES) {
            peer_audio_text = T(AUDIO_PEER_DUPLEX);
            peer_audio_tone = CUI_TONE_WARNING;
        } else {
            peer_audio_text = T(AUDIO_PEER_OFF);
        }
    } else if (!g_ui.model.connected) {
        peer_audio_text = T(AUDIO_PEER_DISCONNECTED);
    }

    cui_column(ui, .width = CUI_FILL, .gap = 14) {
        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                ui_draw_heading_with_help(ui, T(AUDIO_CARD_TITLE), 3, "help-audio-dir", T(AUDIO_CARD_TIP));
                cui_badge_ex(ui, ui_audio_direction_summary(),
                    &(cui_badge_opts){.tone = ui_audio_direction_tone(), .dot = true});
            }
            if (cui_segmented_ex(ui, "setting-audio-direction", audio_dirs, 3,
                    &g_ui.settings.audio_dir,
                    &(cui_segmented_opts){.full_width = true, .icons = k_audio_direction_icons})) {
                ui_apply_audio_direction(g_ui.settings.audio_dir);
            }

            cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true, .align = CUI_ALIGN_CENTER) {
                cui_badge_ex(ui,
                    g_ui.settings.audio_dir == 1 ? T(AUDIO_LOCAL_SEND) :
                    (g_ui.settings.audio_dir == 2 ? T(AUDIO_LOCAL_PLAY) : T(AUDIO_LOCAL_OFF)),
                    &(cui_badge_opts){.tone = g_ui.settings.audio_dir ? CUI_TONE_INFO : CUI_TONE_NEUTRAL});
                cui_badge_ex(ui, peer_audio_text, &(cui_badge_opts){.tone = peer_audio_tone});
                cui_badge_ex(ui,
                    g_ui.model.audio_active ? T(AUDIO_CH_ACTIVE) : T(AUDIO_CH_IDLE),
                    &(cui_badge_opts){.tone = g_ui.model.audio_active ? CUI_TONE_SUCCESS : CUI_TONE_NEUTRAL});
                if (g_ui.model.audio_unavailable) {
                    cui_badge_ex(ui, T(AUDIO_SUMMARY_UNAVAIL), &(cui_badge_opts){.tone = CUI_TONE_WARNING});
                }
                cui_spacer(ui);
#ifdef _WIN32
                ui_draw_help_hint(ui, "help-audio-platform", T(AUDIO_TIP_WIN));
#else
                ui_draw_help_hint(ui, "help-audio-platform", T(AUDIO_TIP_MAC));
                if (cui_button_ex(ui, T(PERM_BTN_AUDIO), &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .size = CUI_SIZE_SM,
                        .icon = CUI_ICON_SHIELD,
                        .disabled = !g_ui.ops || !g_ui.ops->permission_action
                    })) {
                    ui_trigger_permission_action(HOPDESK_UI_PERM_SCREEN_AUDIO);
                }
#endif
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
            int stream_vol = g_ui.model.audio_volume_pct;
            if (stream_vol < 0) stream_vol = 0;
            if (stream_vol > 200) stream_vol = 200;
            if (stream_vol > 0) g_ui.settings.audio_last_nonzero_vol = stream_vol;
            else if (g_ui.settings.audio_last_nonzero_vol <= 0) g_ui.settings.audio_last_nonzero_vol = 100;

            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                ui_draw_heading_with_help(ui, T(AUDIO_VOL_CARD_TITLE), 3, "help-audio-vol", T(AUDIO_VOL_CARD_TIP));
                cui_badge_ex(ui, stream_vol == 0 ? T(AUDIO_VOL_MUTED) : T(AUDIO_VOL_ACTIVE),
                    &(cui_badge_opts){.tone = stream_vol == 0 ? CUI_TONE_WARNING : CUI_TONE_SUCCESS, .dot = true});
            }

            /* 1) HopDesk stream volume (0-200%, 0% = mute) */
            cui_column(ui, .width = CUI_FILL, .gap = 6) {
                char stream_val[32];
                float stream_f = (float)stream_vol;
                snprintf(stream_val, sizeof(stream_val), "%d%%", stream_vol);
                cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 8) {
                    cui_text(ui, T(AUDIO_VOL_STREAM_LABEL));
                    cui_row(ui, .gap = 8, .align = CUI_ALIGN_CENTER) {
                        cui_badge_ex(ui, stream_vol == 0 ? T(AUDIO_VOL_MUTED) : stream_val,
                            &(cui_badge_opts){.tone = stream_vol == 0 ? CUI_TONE_WARNING : CUI_TONE_INFO, .size = CUI_SIZE_SM});
                        if (cui_button_ex(ui, stream_vol == 0 ? T(AUDIO_VOL_BTN_UNMUTE) : T(AUDIO_VOL_BTN_MUTE),
                                &(cui_button_opts){
                                    .variant = stream_vol == 0 ? CUI_BUTTON_PRIMARY : CUI_BUTTON_OUTLINE,
                                    .size = CUI_SIZE_SM,
                                    .icon = stream_vol == 0 ? CUI_ICON_VOLUME_2 : CUI_ICON_VOLUME_X,
                                    .disabled = !g_ui.ops || !g_ui.ops->set_audio_volume
                                })) {
                            int target = stream_vol == 0 ? g_ui.settings.audio_last_nonzero_vol : 0;
                            g_ui.model.audio_volume_pct = target;
                            if (g_ui.ops && g_ui.ops->set_audio_volume) g_ui.ops->set_audio_volume(target);
                        }
                    }
                }
                if (cui_slider_ex(ui, "##hopdesk-stream-vol", &stream_f, 0.0f, 200.0f, &(cui_slider_opts){
                        .step = 1.0f,
                        .show_value = true,
                        .format = "%.0f%%",
                        .width = CUI_FILL,
                        .disabled = !g_ui.ops || !g_ui.ops->set_audio_volume
                    })) {
                    int next = (int)(stream_f + 0.5f);
                    if (next < 0) next = 0;
                    if (next > 200) next = 200;
                    if (next != g_ui.model.audio_volume_pct) {
                        g_ui.model.audio_volume_pct = next;
                        if (next > 0) g_ui.settings.audio_last_nonzero_vol = next;
                        if (g_ui.ops && g_ui.ops->set_audio_volume) g_ui.ops->set_audio_volume(next);
                    }
                }
            }

            cui_separator(ui);

            /* 2) Receiver system volume (0-100% + mute, synced over control channel) */
            {
                const int target_remote = g_ui.settings.audio_dir != 2;
                const int connected = g_ui.model.connected != 0;
                const int known = target_remote ? (connected && g_ui.model.peer_sys_vol_known) : 1;
                const int supported = target_remote ? (known && g_ui.model.peer_sys_vol_supported)
                                                    : (g_ui.model.local_sys_vol_supported != 0);
                int sys_pct = target_remote ? g_ui.model.peer_sys_vol_pct : g_ui.model.local_sys_vol_pct;
                int sys_muted = target_remote ? g_ui.model.peer_sys_vol_muted : g_ui.model.local_sys_vol_muted;
                if (sys_pct < 0) sys_pct = 0;
                if (sys_pct > 100) sys_pct = 100;
                float sys_f = (float)sys_pct;
                char sys_title[160];
                char sys_val[32];
                const char *target_name = target_remote
                    ? (g_ui.model.peer_label[0] ? g_ui.model.peer_label : T(AUDIO_VOL_TARGET_PEER))
                    : T(AUDIO_VOL_TARGET_LOCAL);
                snprintf(sys_title, sizeof(sys_title), T(AUDIO_VOL_SYS_LABEL), target_name);
                snprintf(sys_val, sizeof(sys_val), "%d%%", sys_pct);

                cui_column(ui, .width = CUI_FILL, .gap = 6) {
                    cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 8) {
                        cui_text(ui, sys_title);
                        cui_row(ui, .gap = 8, .align = CUI_ALIGN_CENTER) {
                            if (!supported) {
                                const char *reason = target_remote
                                    ? (!connected ? T(AUDIO_VOL_SYS_DISCONNECTED)
                                                  : (!known ? T(AUDIO_VOL_SYS_LEGACY) : T(AUDIO_VOL_SYS_UNSUPPORTED)))
                                    : T(AUDIO_VOL_SYS_UNSUPPORTED);
                                cui_badge_ex(ui, reason, &(cui_badge_opts){.tone = CUI_TONE_NEUTRAL, .size = CUI_SIZE_SM});
                            } else {
                                cui_badge_ex(ui, sys_muted ? T(AUDIO_VOL_MUTED) : sys_val,
                                    &(cui_badge_opts){.tone = sys_muted ? CUI_TONE_WARNING : CUI_TONE_INFO, .size = CUI_SIZE_SM});
                                if (cui_button_ex(ui, sys_muted ? T(AUDIO_VOL_BTN_UNMUTE) : T(AUDIO_VOL_BTN_MUTE),
                                        &(cui_button_opts){
                                            .variant = sys_muted ? CUI_BUTTON_PRIMARY : CUI_BUTTON_OUTLINE,
                                            .size = CUI_SIZE_SM,
                                            .icon = sys_muted ? CUI_ICON_VOLUME_2 : CUI_ICON_VOLUME_X,
                                            .disabled = !g_ui.ops || !g_ui.ops->set_sys_volume
                                        })) {
                                    int next_mute = sys_muted ? 0 : 1;
                                    if (target_remote) g_ui.model.peer_sys_vol_muted = next_mute;
                                    else g_ui.model.local_sys_vol_muted = next_mute;
                                    if (g_ui.ops && g_ui.ops->set_sys_volume)
                                        g_ui.ops->set_sys_volume(target_remote, sys_pct, 1, next_mute);
                                }
                            }
                        }
                    }
                    if (cui_slider_ex(ui, "##hopdesk-sys-vol", &sys_f, 0.0f, 100.0f, &(cui_slider_opts){
                            .step = 1.0f,
                            .show_value = true,
                            .format = "%.0f%%",
                            .width = CUI_FILL,
                            .disabled = !supported || !g_ui.ops || !g_ui.ops->set_sys_volume
                        })) {
                        int next = (int)(sys_f + 0.5f);
                        if (next < 0) next = 0;
                        if (next > 100) next = 100;
                        if (next != sys_pct) {
                            if (target_remote) {
                                g_ui.model.peer_sys_vol_pct = next;
                                if (next > 0) g_ui.model.peer_sys_vol_muted = 0;
                            } else {
                                g_ui.model.local_sys_vol_pct = next;
                                if (next > 0) g_ui.model.local_sys_vol_muted = 0;
                            }
                            if (g_ui.ops && g_ui.ops->set_sys_volume)
                                g_ui.ops->set_sys_volume(target_remote, next, 0, 0);
                        }
                    }
                    if (!supported && known) {
                        cui_muted(ui, T(AUDIO_VOL_SYS_UNSUPPORTED_HINT));
                    }
                }
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            if (cui_accordion_begin(ui, T(AUDIO_ADV_TITLE), &g_ui.settings.audio_adv_open)) {
                cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                    if (cui_number_ex(ui, "setting-audio-keepalive", &g_ui.settings.audio_keepalive_ms, 200, 10000,
                        &(cui_number_opts){.label = T(AUDIO_FIELD_KEEPALIVE), .step = 100, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                        ui_settings_mark_dirty();
                    if (cui_number_ex(ui, "setting-audio-timeout", &g_ui.settings.audio_peer_timeout_ms, 500, 30000,
                        &(cui_number_opts){.label = T(AUDIO_FIELD_TIMEOUT), .step = 200, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                        ui_settings_mark_dirty();
                    if (cui_number_ex(ui, "setting-audio-send-limit", &g_ui.settings.audio_send_limit_ms, 20, 2000,
                        &(cui_number_opts){.label = T(AUDIO_FIELD_SEND_LIMIT), .step = 20, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                        ui_settings_mark_dirty();
                    ui_draw_help_hint(ui, "help-audio-adv", T(AUDIO_ADV_TIP));
                }
                cui_accordion_end(ui);
            }
        }
    }
}

void ui_draw_settings_transfer(cui_ctx *ui) {
    cui_column(ui, .width = CUI_FILL, .gap = 14) {
        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
            ui_draw_heading_with_help(ui, T(XFER_CARD_TITLE), 3, "help-xfer-tuning", T(XFER_CARD_TIP));
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-chunk-kb", &g_ui.settings.chunk_kb, 64, 4096,
                    &(cui_number_opts){.label = T(XFER_FIELD_CHUNK), .step = 64, .decimals = 0, .suffix = "KB", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-rate-limit", &g_ui.settings.rate_limit, 16, 4096,
                    &(cui_number_opts){.label = T(XFER_FIELD_RATE), .step = 16, .decimals = 0, .suffix = "MiB/s", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
        }
        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            ui_draw_heading_with_help(ui, T(CLIP_CARD_TITLE), 3, "help-clip-sync", T(CLIP_CARD_TIP));
            if (cui_switch(ui, T(CLIP_SWITCH_TEXT), &g_ui.settings.clip_text)) ui_settings_mark_dirty();
            if (cui_switch(ui, T(CLIP_SWITCH_IMAGE), &g_ui.settings.clip_image)) ui_settings_mark_dirty();
            if (cui_switch(ui, T(CLIP_SWITCH_FILE), &g_ui.settings.clip_file)) ui_settings_mark_dirty();
        }
    }
}
