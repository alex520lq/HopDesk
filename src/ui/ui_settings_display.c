/* Settings tab: Input ownership, edge switching, and Display Switching catalog. */
#include "ui_internal.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void apply_detected_input_source(int for_windows, uint16_t code) {
    int pcount = (int)hop_display_input_preset_count();
    int preset = hop_display_input_find_preset(code);
    char label[64];
    hop_display_input_format_label(code, label, sizeof(label));
    if (for_windows) {
        snprintf(g_ui.settings.disp_win, sizeof(g_ui.settings.disp_win), "0x%02X", (unsigned)code);
        g_ui.settings.win_input_preset = preset >= 0 ? preset : pcount;
        ui_toast(T(DISP_TOAST_SET_WIN), label, CUI_TONE_SUCCESS);
    } else {
        snprintf(g_ui.settings.disp_mac, sizeof(g_ui.settings.disp_mac), "0x%02X", (unsigned)code);
        g_ui.settings.mac_input_preset = preset >= 0 ? preset : pcount;
        ui_toast(T(DISP_TOAST_SET_MAC), label, CUI_TONE_SUCCESS);
    }
    ui_settings_mark_dirty();
}

static void draw_display_settings_card(cui_ctx *ui) {
    const hop_display_inventory *inv = &g_ui.model.display_inventory;
    int pcount = (int)hop_display_input_preset_count();
    const char *input_opts[16];
    int opt_count = 0;
    for (int i = 0; i < pcount && opt_count < 15; ++i) {
        const hop_display_input_preset *p = hop_display_input_preset_at((size_t)i);
        if (p) input_opts[opt_count++] = p->label;
    }
    input_opts[opt_count++] = T(DISP_INPUT_CUSTOM_OPT);
    int custom_idx = opt_count - 1;
    if (g_ui.settings.win_input_preset < 0 || g_ui.settings.win_input_preset > custom_idx)
        g_ui.settings.win_input_preset = custom_idx;
    if (g_ui.settings.mac_input_preset < 0 || g_ui.settings.mac_input_preset > custom_idx)
        g_ui.settings.mac_input_preset = custom_idx;

    cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
        cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
            ui_draw_heading_with_help(ui, T(DISP_CARD_TITLE), 3, "help-disp-card", T(DISP_CARD_TIP));
#ifdef _WIN32
            cui_badge_ex(ui, g_ui.settings.shared_display ? T(DISP_BADGE_SHARED_ON) : T(DISP_BADGE_NORMAL),
                &(cui_badge_opts){.tone = g_ui.settings.shared_display ? CUI_TONE_INFO : CUI_TONE_NEUTRAL, .dot = true});
#else
            cui_badge_ex(ui, inv->ddc_tool_ready ? T(DISP_BADGE_M1DDC_OK) : T(DISP_BADGE_M1DDC_NO),
                &(cui_badge_opts){.tone = inv->ddc_tool_ready ? CUI_TONE_SUCCESS : CUI_TONE_WARNING, .dot = true});
#endif
        }

        cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
            if (cui_button_ex(ui, T(DISP_BTN_IDENTIFY), &(cui_button_opts){
                    .variant = CUI_BUTTON_SECONDARY,
                    .size = CUI_SIZE_SM,
                    .icon = CUI_ICON_MONITOR,
                    .disabled = !g_ui.ops || !g_ui.ops->display_action
                })) {
                if (g_ui.ops && g_ui.ops->display_action) {
                    g_ui.ops->display_action(HOPDESK_UI_DISPLAY_IDENTIFY);
                    ui_toast(T(DISP_TOAST_IDENTIFY), T(DISP_TOAST_IDENTIFY_BODY), CUI_TONE_INFO);
                }
            }
            if (cui_button_ex(ui, inv->probing ? T(DISP_BTN_PROBING) : T(DISP_BTN_PROBE), &(cui_button_opts){
                    .variant = CUI_BUTTON_PRIMARY,
                    .size = CUI_SIZE_SM,
                    .icon = CUI_ICON_REFRESH_CW,
                    .loading = inv->probing != 0,
                    .disabled = inv->probing != 0 || !g_ui.ops || !g_ui.ops->display_action
                })) {
                if (g_ui.ops && g_ui.ops->display_action) {
                    g_ui.ops->display_action(HOPDESK_UI_DISPLAY_PROBE);
                    ui_toast(T(DISP_TOAST_PROBE), T(DISP_TOAST_PROBE_BODY), CUI_TONE_INFO);
                }
            }
#ifndef _WIN32
            if (!inv->ddc_tool_ready && g_ui.ops && g_ui.ops->copy_text) {
                if (cui_button_ex(ui, T(DISP_BTN_COPY_M1DDC), &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .size = CUI_SIZE_SM,
                        .icon = CUI_ICON_COPY
                    })) {
                    if (g_ui.ops->copy_text("brew install m1ddc"))
                        ui_toast(T(TOAST_COPIED_CMD), T(TOAST_COPIED_CMD_BODY), CUI_TONE_SUCCESS);
                }
            }
#endif
        }

        if (inv->probe_note[0]) cui_muted(ui, inv->probe_note);

        if (inv->count > 0) {
            cui_column(ui, .width = CUI_FILL, .gap = 6) {
                cui_muted(ui, T(DISP_DETECTED_TITLE));
                for (int i = 0; i < inv->count && i < HOP_DISPLAY_MAX_DEVICES; ++i) {
                    char mon_label[192], row_id[40];
                    hop_display_format_monitor_label(&inv->items[i], mon_label, sizeof(mon_label));
                    snprintf(row_id, sizeof(row_id), "##disp-inv-%d", i);
                    cui_push_id(ui, row_id);
                    cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 8) {
                        cui_text(ui, mon_label);
                        if (inv->items[i].current_input >= 0 && inv->items[i].current_input <= 65535) {
#ifdef _WIN32
                            if (cui_button_ex(ui, T(DISP_BTN_SET_WIN), &(cui_button_opts){
                                    .variant = CUI_BUTTON_OUTLINE, .size = CUI_SIZE_SM })) {
                                apply_detected_input_source(1, (uint16_t)inv->items[i].current_input);
                            }
#else
                            if (cui_button_ex(ui, T(DISP_BTN_SET_MAC), &(cui_button_opts){
                                    .variant = CUI_BUTTON_OUTLINE, .size = CUI_SIZE_SM })) {
                                apply_detected_input_source(0, (uint16_t)inv->items[i].current_input);
                            }
#endif
                        }
                    }
                    cui_pop_id(ui);
                }
            }
        }

        cui_separator(ui);

#ifdef _WIN32
        cui_row(ui, .width = CUI_FILL, .align = CUI_ALIGN_CENTER, .gap = 6) {
            if (cui_switch(ui, T(DISP_SWITCH_SHARED), &g_ui.settings.shared_display))
                ui_settings_mark_dirty();
            ui_draw_help_hint(ui, "help-disp-shared", T(DISP_SWITCH_SHARED_TIP));
        }
        if (g_ui.settings.shared_display) {
            char mon_bufs[HOP_DISPLAY_MAX_DEVICES + 1][192];
            char mon_devs[HOP_DISPLAY_MAX_DEVICES + 1][32];
            const char *mon_ptrs[HOP_DISPLAY_MAX_DEVICES + 1];
            int mon_count = 0, mon_sel = 0, matched_saved = 0;

            for (int i = 0; i < inv->count && i < HOP_DISPLAY_MAX_DEVICES; ++i) {
                if (inv->items[i].is_primary) continue;
                hop_display_format_monitor_label(&inv->items[i], mon_bufs[mon_count], sizeof(mon_bufs[mon_count]));
                snprintf(mon_devs[mon_count], sizeof(mon_devs[mon_count]), "%s", inv->items[i].device_id);
                mon_ptrs[mon_count] = mon_bufs[mon_count];
                if (strcmp(mon_devs[mon_count], g_ui.settings.cfg.disp_device) == 0) {
                    mon_sel = mon_count;
                    matched_saved = 1;
                }
                ++mon_count;
            }
            if (g_ui.settings.cfg.disp_device[0] && !matched_saved) {
                snprintf(mon_bufs[mon_count], sizeof(mon_bufs[mon_count]),
                         T(DISP_SAVED_OFFLINE), g_ui.settings.cfg.disp_device);
                snprintf(mon_devs[mon_count], sizeof(mon_devs[mon_count]), "%s", g_ui.settings.cfg.disp_device);
                mon_ptrs[mon_count] = mon_bufs[mon_count];
                mon_sel = mon_count;
                ++mon_count;
            }
            if (mon_count > 0) {
                if (!g_ui.settings.cfg.disp_device[0]) {
                    snprintf(g_ui.settings.cfg.disp_device, sizeof(g_ui.settings.cfg.disp_device), "%s", mon_devs[0]);
                }
                if (cui_select_ex(ui, "setting-shared-monitor", mon_ptrs, mon_count, &mon_sel,
                    &(cui_select_opts){.label = T(DISP_FIELD_SHARED_MON), .width = CUI_FILL})) {
                    snprintf(g_ui.settings.cfg.disp_device, sizeof(g_ui.settings.cfg.disp_device), "%s", mon_devs[mon_sel]);
                    ui_settings_mark_dirty();
                }
            } else {
                cui_secondary(ui, T(DISP_NO_EXT_HINT));
            }
        }
#else
        {
            char mac_bufs[HOP_DISPLAY_MAX_DEVICES + 2][192];
            int mac_indices[HOP_DISPLAY_MAX_DEVICES + 2];
            const char *mac_ptrs[HOP_DISPLAY_MAX_DEVICES + 2];
            int mac_count = 0;
            int parsed_idx = hop_display_mac_parse_input_cmd_index(g_ui.settings.cfg.mac_input_cmd);
            int mac_sel = -1;

            for (int i = 0; i < inv->count && i < HOP_DISPLAY_MAX_DEVICES; ++i) {
                if (inv->items[i].is_builtin) continue;
                int m1_idx = inv->items[i].device_id[0] ? atoi(inv->items[i].device_id) : 0;
                if (m1_idx < 1 || m1_idx > 16) m1_idx = mac_count + 1;
                hop_display_format_monitor_label(&inv->items[i], mac_bufs[mac_count], sizeof(mac_bufs[mac_count]));
                mac_indices[mac_count] = m1_idx;
                mac_ptrs[mac_count] = mac_bufs[mac_count];
                if (parsed_idx > 0 && mac_indices[mac_count] == parsed_idx) mac_sel = mac_count;
                ++mac_count;
            }
            if (mac_count == 0) {
                for (int n = 1; n <= 4; ++n) {
                    snprintf(mac_bufs[mac_count], sizeof(mac_bufs[mac_count]), T(DISP_MAC_FALLBACK_OPT), n, n);
                    mac_indices[mac_count] = n;
                    mac_ptrs[mac_count] = mac_bufs[mac_count];
                    if (parsed_idx == n) mac_sel = mac_count;
                    ++mac_count;
                }
            }
            snprintf(mac_bufs[mac_count], sizeof(mac_bufs[mac_count]), "%s", T(DISP_MAC_CUSTOM_OPT));
            mac_indices[mac_count] = 0;
            mac_ptrs[mac_count] = mac_bufs[mac_count];
            if (mac_sel < 0) mac_sel = mac_count;
            ++mac_count;

            if (cui_select_ex(ui, "setting-mac-target-display", mac_ptrs, mac_count, &mac_sel,
                &(cui_select_opts){.label = T(DISP_FIELD_MAC_TARGET), .width = CUI_FILL})) {
                if (mac_indices[mac_sel] > 0) {
                    hop_display_mac_build_input_cmd(mac_indices[mac_sel],
                        g_ui.settings.cfg.mac_input_cmd, sizeof(g_ui.settings.cfg.mac_input_cmd));
                    ui_settings_mark_dirty();
                } else {
                    g_ui.settings.mac_cmd_open = true;
                }
            }
        }
#endif

        cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
            if (cui_select_ex(ui, "setting-disp-win-preset", input_opts, opt_count, &g_ui.settings.win_input_preset,
                &(cui_select_opts){.label = T(DISP_FIELD_WIN_INPUT), .width = CUI_GROW(1)})) {
                if (g_ui.settings.win_input_preset < pcount) {
                    const hop_display_input_preset *p = hop_display_input_preset_at((size_t)g_ui.settings.win_input_preset);
                    if (p) snprintf(g_ui.settings.disp_win, sizeof(g_ui.settings.disp_win), "0x%02X", (unsigned)p->code);
                }
                ui_settings_mark_dirty();
            }
            if (cui_select_ex(ui, "setting-disp-mac-preset", input_opts, opt_count, &g_ui.settings.mac_input_preset,
                &(cui_select_opts){.label = T(DISP_FIELD_MAC_INPUT), .width = CUI_GROW(1)})) {
                if (g_ui.settings.mac_input_preset < pcount) {
                    const hop_display_input_preset *p = hop_display_input_preset_at((size_t)g_ui.settings.mac_input_preset);
                    if (p) snprintf(g_ui.settings.disp_mac, sizeof(g_ui.settings.disp_mac), "0x%02X", (unsigned)p->code);
                }
                ui_settings_mark_dirty();
            }
        }
        if (g_ui.settings.win_input_preset == custom_idx || g_ui.settings.mac_input_preset == custom_idx) {
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (g_ui.settings.win_input_preset == custom_idx) {
                    if (cui_input(ui, "setting-disp-win", g_ui.settings.disp_win, sizeof(g_ui.settings.disp_win),
                        .label = T(DISP_FIELD_WIN_CUSTOM), .placeholder = "0x0F", .width = CUI_GROW(1)) & CUI_CHANGED)
                        ui_settings_mark_dirty();
                }
                if (g_ui.settings.mac_input_preset == custom_idx) {
                    if (cui_input(ui, "setting-disp-mac", g_ui.settings.disp_mac, sizeof(g_ui.settings.disp_mac),
                        .label = T(DISP_FIELD_MAC_CUSTOM), .placeholder = "0x11", .width = CUI_GROW(1)) & CUI_CHANGED)
                        ui_settings_mark_dirty();
                }
            }
        }

        if (cui_accordion_begin(ui, T(DISP_ADV_TITLE), &g_ui.settings.mac_cmd_open)) {
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-wake-sec", &g_ui.settings.wake_sec, 1, 3600,
                    &(cui_number_opts){.label = T(DISP_FIELD_WAKE_SEC), .step = 60, .decimals = 0, .suffix = "s", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-ddc-retries", &g_ui.settings.ddc_retries, 1, 10,
                    &(cui_number_opts){.label = T(DISP_FIELD_DDC_RETRIES), .step = 1, .decimals = 0, .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-verify-timeout", &g_ui.settings.verify_timeout_ms, 1000, 30000,
                    &(cui_number_opts){.label = T(DISP_FIELD_VERIFY_TIMEOUT), .step = 500, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-disp-poll", &g_ui.settings.poll_ms, 50, 2000,
                    &(cui_number_opts){.label = T(DISP_FIELD_POLL_MS), .step = 50, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-wake-settle", &g_ui.settings.wake_settle_ms, 0, 10000,
                    &(cui_number_opts){.label = T(DISP_FIELD_WAKE_SETTLE), .step = 50, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-wake-timeout", &g_ui.settings.wake_timeout_ms, 1000, 30000,
                    &(cui_number_opts){.label = T(DISP_FIELD_WAKE_TIMEOUT), .step = 500, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-wake-delay", &g_ui.settings.wake_delay_ms, 0, 10000,
                    &(cui_number_opts){.label = T(DISP_FIELD_WAKE_DELAY), .step = 100, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
#ifdef _WIN32
                if (cui_number_ex(ui, "setting-disp-monitor-index", &g_ui.settings.monitor_index, 0, 15,
                    &(cui_number_opts){.label = T(DISP_FIELD_MON_INDEX), .step = 1, .decimals = 0, .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
#endif
            }
#ifdef _WIN32
            cui_row(ui, .width = CUI_FILL, .align = CUI_ALIGN_CENTER, .gap = 6) {
                if (cui_switch(ui, T(DISP_SWITCH_SLEEP_FB), &g_ui.settings.sleep_fallback))
                    ui_settings_mark_dirty();
                ui_draw_help_hint(ui, "help-disp-sleep-fb", T(DISP_SWITCH_SLEEP_FB_TIP));
            }
            if (cui_input(ui, "setting-shared-device", g_ui.settings.cfg.disp_device,
                sizeof(g_ui.settings.cfg.disp_device), .label = T(DISP_FIELD_MANUAL_DEV),
                .placeholder = "\\\\.\\DISPLAY2", .width = CUI_FILL) & CUI_CHANGED)
                ui_settings_mark_dirty();
#endif
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_input(ui, "setting-mac-input-cmd", g_ui.settings.cfg.mac_input_cmd,
                    sizeof(g_ui.settings.cfg.mac_input_cmd), .label = T(DISP_FIELD_MAC_INPUT_CMD),
                    .placeholder = "m1ddc display 1 set input", .width = CUI_GROW(1)) & CUI_CHANGED)
                    ui_settings_mark_dirty();
                if (cui_input(ui, "setting-mac-sleep-cmd", g_ui.settings.cfg.mac_sleep_cmd,
                    sizeof(g_ui.settings.cfg.mac_sleep_cmd), .label = T(DISP_FIELD_MAC_SLEEP_CMD),
                    .placeholder = "pmset displaysleepnow", .width = CUI_GROW(1)) & CUI_CHANGED)
                    ui_settings_mark_dirty();
            }
            cui_accordion_end(ui);
        }
    }
}

void ui_draw_settings_input_and_display(cui_ctx *ui) {
    const char *edges[4] = { T(EDGE_LEFT), T(EDGE_RIGHT), T(EDGE_TOP), T(EDGE_BOTTOM) };

    cui_column(ui, .width = CUI_FILL, .gap = 14) {
        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                ui_draw_heading_with_help(ui, T(INPUT_CARD_TITLE), 3, "help-input-card", T(INPUT_CARD_TIP));
                cui_badge_ex(ui, ui_input_summary_text(),
                    &(cui_badge_opts){.tone = ui_input_summary_tone(), .dot = true});
            }
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 12) {
                cui_row(ui, .align = CUI_ALIGN_CENTER, .gap = 6) {
                    if (cui_switch(ui, T(INPUT_SWITCH_MOUSE), &g_ui.settings.provide_mouse)) {
                        unsigned next = (g_ui.settings.provide_mouse ? HOP_INPUT_MOUSE : 0u) |
                                        (g_ui.settings.provide_keyboard ? HOP_INPUT_KEYBOARD : 0u);
                        ui_apply_input_mode(next, T(TOAST_INPUT_LOCAL_MOUSE), T(TOAST_INPUT_MOUSE_OFF),
                                            g_ui.settings.provide_mouse);
                    }
                    ui_draw_help_hint(ui, "help-input-mouse", T(INPUT_SWITCH_MOUSE_TIP));
                }
                cui_badge_ex(ui, ui_capability_owner_text(HOP_INPUT_MOUSE),
                    &(cui_badge_opts){.tone = ui_capability_owner_tone(HOP_INPUT_MOUSE), .dot = true});
            }
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER, .gap = 12) {
                cui_row(ui, .align = CUI_ALIGN_CENTER, .gap = 6) {
                    if (cui_switch(ui, T(INPUT_SWITCH_KBD), &g_ui.settings.provide_keyboard)) {
                        unsigned next = (g_ui.settings.provide_mouse ? HOP_INPUT_MOUSE : 0u) |
                                        (g_ui.settings.provide_keyboard ? HOP_INPUT_KEYBOARD : 0u);
                        ui_apply_input_mode(next, T(TOAST_INPUT_LOCAL_KBD), T(TOAST_INPUT_KBD_OFF),
                                            g_ui.settings.provide_keyboard);
                    }
                    ui_draw_help_hint(ui, "help-input-kbd", T(INPUT_SWITCH_KBD_TIP));
                }
                cui_badge_ex(ui, ui_capability_owner_text(HOP_INPUT_KEYBOARD),
                    &(cui_badge_opts){.tone = ui_capability_owner_tone(HOP_INPUT_KEYBOARD), .dot = true});
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
            ui_draw_heading_with_help(ui, T(EDGE_CARD_TITLE), 3, "help-edge-card", T(EDGE_CARD_TIP));
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_select_ex(ui, "setting-server-edge", edges, 4, &g_ui.settings.server_edge,
                    &(cui_select_opts){.label = T(EDGE_FIELD_OUT), .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_select_ex(ui, "setting-client-edge", edges, 4, &g_ui.settings.client_edge,
                    &(cui_select_opts){.label = T(EDGE_FIELD_IN), .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-switch-delay", &g_ui.settings.switch_delay, 0, 5000,
                    &(cui_number_opts){.label = T(EDGE_FIELD_DELAY), .step = 10, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-cooldown", &g_ui.settings.cooldown, 0, 10000,
                    &(cui_number_opts){.label = T(EDGE_FIELD_COOLDOWN), .step = 50, .decimals = 0, .suffix = "ms", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-margin", &g_ui.settings.margin, 0, 1000,
                    &(cui_number_opts){.label = T(EDGE_FIELD_MARGIN), .step = 1, .decimals = 0, .suffix = "px", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            cui_row(ui, .width = CUI_FILL, .gap = 12, .align = CUI_ALIGN_START) {
                if (cui_number_ex(ui, "setting-mouse-scale", &g_ui.settings.mouse_scale, 25, 400,
                    &(cui_number_opts){.label = T(EDGE_FIELD_MOUSE_SCALE), .step = 5, .decimals = 0, .suffix = "%", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
                if (cui_number_ex(ui, "setting-wheel-scale", &g_ui.settings.wheel_scale, 25, 400,
                    &(cui_number_opts){.label = T(EDGE_FIELD_WHEEL_SCALE), .step = 5, .decimals = 0, .suffix = "%", .width = CUI_GROW(1)}))
                    ui_settings_mark_dirty();
            }
            cui_row(ui, .width = CUI_FILL, .align = CUI_ALIGN_CENTER, .gap = 6) {
                if (cui_switch(ui, T(EDGE_SWITCH_INVERT), &g_ui.settings.wheel_invert))
                    ui_settings_mark_dirty();
                ui_draw_help_hint(ui, "help-wheel-invert", T(EDGE_SWITCH_INVERT_TIP));
            }
        }

        draw_display_settings_card(ui);
    }
}
