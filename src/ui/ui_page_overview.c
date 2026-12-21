/* Overview dashboard page. */
#include "ui_internal.h"

#include <stdio.h>

void ui_draw_overview(cui_ctx *ui) {
    char peer[160], data[96], audio[96];
    snprintf(peer, sizeof(peer), "%s",
        g_ui.model.peer_label[0] ? g_ui.model.peer_label : T(STATUS_WAITING_PEER));
    snprintf(data, sizeof(data), "%s",
        g_ui.model.data_connected ? T(STATUS_DATA_READY) : T(STATUS_DATA_IDLE));
    snprintf(audio, sizeof(audio), T(STATUS_AUDIO_META),
        g_ui.model.audio_requested ? T(STATUS_CONFIGURED) : T(STATUS_OFF),
        g_ui.model.audio_active ? T(STATUS_YES) : T(STATUS_NO));

    cui_column(ui, .width = CUI_FILL, .gap = 16) {
        if (g_ui.model.protocol_mismatch) {
            char proto_detail[280];
            snprintf(proto_detail, sizeof(proto_detail), T(OVERVIEW_PROTO_DETAIL),
                HOP_VERSION, ui_current_channel_label(), HOP_CTRL_PROTO_VER, HOP_XFER_PROTO_VER);
            cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 8) {
                cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                    cui_heading(ui, T(OVERVIEW_PROTO_MISMATCH), 3);
                    cui_badge_ex(ui, T(OVERVIEW_PROTO_NEED_SYNC), &(cui_badge_opts){.tone = CUI_TONE_WARNING, .dot = true});
                }
                cui_text(ui, proto_detail);
                if (cui_button(ui, T(BTN_GO_UPDATE), .variant = CUI_BUTTON_SECONDARY))
                    ui_open_settings_tab(4);
            }
        }
        if (g_ui.model.update.phase == HOP_UPDATE_READY) {
            cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 8) {
                cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                    cui_heading(ui, T(OVERVIEW_UPDATE_READY), 3);
                    cui_badge_ex(ui, T(OVERVIEW_UPDATE_PENDING), &(cui_badge_opts){.tone = CUI_TONE_SUCCESS, .dot = true});
                }
                cui_text(ui, g_ui.model.update.message[0] ? g_ui.model.update.message : T(OVERVIEW_UPDATE_READY_FALLBACK));
                cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                    if (cui_button(ui, T(BTN_RESTART_APPLY_UPDATE), .variant = CUI_BUTTON_PRIMARY,
                        .disabled = !g_ui.ops || !g_ui.ops->update_action)) {
                        if (g_ui.ops && g_ui.ops->update_action)
                            g_ui.ops->update_action(HOP_UPDATE_ACTION_APPLY, g_ui.model.update.target_channel);
                    }
                    if (cui_button(ui, T(BTN_VIEW_UPDATE), .variant = CUI_BUTTON_SECONDARY))
                        ui_open_settings_tab(4);
                }
            }
        }

        cui_row(ui, .width = CUI_FILL, .gap = 12, .wrap = true, .align = CUI_ALIGN_STRETCH) {
            ui_draw_stat_card(ui, T(OVERVIEW_CARD_CONTROL), ui_link_status_text(), peer, ui_link_status_tone());
            ui_draw_stat_card(ui, T(OVERVIEW_CARD_DATA),
                g_ui.model.data_connected ? T(STATUS_CONNECTED) : T(STATUS_DISCONNECTED),
                data, g_ui.model.data_connected ? CUI_TONE_SUCCESS : CUI_TONE_NEUTRAL);
            ui_draw_stat_card(ui, T(OVERVIEW_CARD_INPUT), ui_input_summary_text(),
                g_ui.model.sharing ? T(STATUS_SHARING_PEER) : (g_ui.model.connected ? T(STATUS_CAPS_SYNCED) : T(STATUS_WAITING_PEER)),
                ui_input_summary_tone());
            ui_draw_stat_card(ui, T(OVERVIEW_CARD_AUDIO), ui_audio_direction_summary(), audio, ui_audio_direction_tone());
        }

        cui_card(ui, .width = CUI_FILL, .pad = 18, .gap = 12) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                ui_draw_heading_with_help(ui, T(OVERVIEW_CARD_PEERS), 3, "help-overview-peers", T(OVERVIEW_CARD_PEERS_TIP));
                cui_badge_ex(ui, ui_link_status_text(), &(cui_badge_opts){.tone = ui_link_status_tone(), .dot = true});
            }
            cui_row(ui, .width = CUI_FILL, .gap = 18, .wrap = true, .align = CUI_ALIGN_START) {
                cui_column(ui, .width = CUI_GROW(1), .gap = 6) {
                    cui_muted(ui, T(OVERVIEW_LOCAL_DEVICE));
                    cui_label(ui, g_ui.model.config.device_name[0] ? g_ui.model.config.device_name : "HopDesk");
                    cui_text(ui, g_ui.model.local_addresses[0] ? g_ui.model.local_addresses : T(STATUS_NO_LAN_IP));
                    ui_draw_capability_badges(ui, g_ui.model.config.input_mode, g_ui.model.audio_requested, 1);
                }
                cui_column(ui, .width = CUI_GROW(1), .gap = 6) {
                    cui_muted(ui, T(OVERVIEW_PEER_DEVICE));
                    cui_label(ui, peer);
                    cui_text(ui, data);
                    if (g_ui.model.connected && g_ui.model.peer_capabilities_known)
                        ui_draw_capability_badges(ui, g_ui.model.peer_input_mode, g_ui.model.peer_audio_mode, 1);
                    else
                        cui_muted(ui, T(OVERVIEW_PEER_WAITING));
                }
            }
            cui_separator(ui);
            cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                if (cui_button_ex(ui, g_ui.model.manually_disconnected ? T(BTN_RESUME_CONNECT) : T(BTN_RECONNECT), &(cui_button_opts){
                        .variant = g_ui.model.manually_disconnected ? CUI_BUTTON_PRIMARY : CUI_BUTTON_OUTLINE,
                        .icon = g_ui.model.manually_disconnected ? CUI_ICON_LINK : CUI_ICON_REFRESH_CW,
                        .disabled = !g_ui.ops || !g_ui.ops->reconnect
                    }))
                    ui_action_reconnect();
                if (cui_button_ex(ui, T(BTN_DISCONNECT), &(cui_button_opts){
                        .variant = CUI_BUTTON_DANGER,
                        .icon = CUI_ICON_PAUSE,
                        .disabled = g_ui.model.manually_disconnected || !g_ui.ops || !g_ui.ops->disconnect
                    }))
                    ui_action_disconnect();
                if (cui_button_ex(ui, T(OVERVIEW_BTN_DISP_TOGGLE), &(cui_button_opts){
                        .variant = CUI_BUTTON_SECONDARY,
                        .icon = CUI_ICON_MONITOR,
                        .disabled = !g_ui.ops || !g_ui.ops->display_action
                    }))
                    if (g_ui.ops && g_ui.ops->display_action) g_ui.ops->display_action(HOPDESK_UI_DISPLAY_TOGGLE);
                if (cui_button(ui, T(OVERVIEW_BTN_DISP_MAC), .disabled = !g_ui.ops || !g_ui.ops->display_action))
                    if (g_ui.ops && g_ui.ops->display_action) g_ui.ops->display_action(HOPDESK_UI_DISPLAY_TO_MAC);
                if (cui_button(ui, T(OVERVIEW_BTN_DISP_WIN), .disabled = !g_ui.ops || !g_ui.ops->display_action))
                    if (g_ui.ops && g_ui.ops->display_action) g_ui.ops->display_action(HOPDESK_UI_DISPLAY_TO_WINDOWS);
                if (cui_button(ui, T(OVERVIEW_BTN_DISP_WAKE), .disabled = !g_ui.ops || !g_ui.ops->display_action))
                    if (g_ui.ops && g_ui.ops->display_action) g_ui.ops->display_action(HOPDESK_UI_DISPLAY_WAKE);
            }
        }

        if (g_ui.model.display_status[0]) cui_text(ui, g_ui.model.display_status);
        if ((g_ui.model.permissions_known &&
             (!g_ui.model.permission_post || !g_ui.model.permission_listen || !g_ui.model.permission_accessibility)) ||
            (g_ui.model.capture_known && g_ui.model.capture_needs_restart)) {
            cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 8) {
                cui_heading(ui, g_ui.model.capture_needs_restart ? T(OVERVIEW_CARD_PERM_RESTART)
                                                                 : T(OVERVIEW_CARD_PERM_WARN), 3);
                cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                    cui_badge_ex(ui, g_ui.model.permission_post ? T(PERM_BADGE_POST_OK) : T(PERM_BADGE_POST_NO),
                        &(cui_badge_opts){.tone = g_ui.model.permission_post ? CUI_TONE_SUCCESS : CUI_TONE_WARNING});
                    cui_badge_ex(ui, g_ui.model.permission_listen ? T(PERM_BADGE_LISTEN_OK) : T(PERM_BADGE_LISTEN_NO),
                        &(cui_badge_opts){.tone = g_ui.model.permission_listen ? CUI_TONE_SUCCESS : CUI_TONE_WARNING});
                    cui_badge_ex(ui, g_ui.model.permission_accessibility ? T(PERM_BADGE_AX_OK) : T(PERM_BADGE_AX_NO),
                        &(cui_badge_opts){.tone = g_ui.model.permission_accessibility ? CUI_TONE_SUCCESS : CUI_TONE_WARNING});
                }
                cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                    if (cui_button_ex(ui, T(PERM_BTN_AX), &(cui_button_opts){
                            .variant = (!g_ui.model.permission_accessibility || !g_ui.model.permission_post)
                                ? CUI_BUTTON_PRIMARY : CUI_BUTTON_SECONDARY,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_SHIELD,
                            .disabled = !g_ui.ops || !g_ui.ops->permission_action
                        }))
                        ui_trigger_permission_action(HOPDESK_UI_PERM_ACCESSIBILITY);
                    if (cui_button_ex(ui, T(PERM_BTN_LISTEN), &(cui_button_opts){
                            .variant = !g_ui.model.permission_listen ? CUI_BUTTON_PRIMARY : CUI_BUTTON_SECONDARY,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_KEYBOARD,
                            .disabled = !g_ui.ops || !g_ui.ops->permission_action
                        }))
                        ui_trigger_permission_action(HOPDESK_UI_PERM_INPUT_MONITORING);
                    if ((g_ui.model.permission_tools & HOPDESK_UI_TOOL_RESTART_AGENT) &&
                        cui_button_ex(ui, T(PERM_BTN_RESTART_AGENT), &(cui_button_opts){
                            .variant = g_ui.model.capture_needs_restart ? CUI_BUTTON_PRIMARY : CUI_BUTTON_SECONDARY,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_REFRESH_CW,
                            .disabled = !g_ui.ops || !g_ui.ops->permission_action
                        }))
                        ui_trigger_permission_action(HOPDESK_UI_PERM_RESTART_AGENT);
                    if (cui_button_ex(ui, T(OVERVIEW_BTN_PERM_DETAILS), &(cui_button_opts){
                            .variant = CUI_BUTTON_OUTLINE,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_SHIELD
                        })) {
                        ui_open_settings_tab(0);
                    }
                }
            }
        }
    }
}
