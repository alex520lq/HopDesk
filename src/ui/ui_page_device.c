/* Device & capability inspection page. */
#include "ui_internal.h"

#include <stdio.h>

void ui_draw_device(cui_ctx *ui) {
    char ports[128], dimensions[96], mouse_badge[64], kbd_badge[64];
    snprintf(ports, sizeof(ports), T(VER_PROTO_LINE),
        (int)g_ui.model.config.port, (int)g_ui.model.config.data_port);
    snprintf(dimensions, sizeof(dimensions), "%d × %d",
        g_ui.model.config.screen_w, g_ui.model.config.screen_h);
    snprintf(mouse_badge, sizeof(mouse_badge), T(DEVICE_MOUSE_BADGE), ui_capability_owner_text(HOP_INPUT_MOUSE));
    snprintf(kbd_badge, sizeof(kbd_badge), T(DEVICE_KBD_BADGE), ui_capability_owner_text(HOP_INPUT_KEYBOARD));

    cui_column(ui, .width = CUI_FILL, .gap = 16) {
        cui_row(ui, .width = CUI_FILL, .gap = 12, .wrap = true, .align = CUI_ALIGN_STRETCH) {
            cui_card(ui, .width = CUI_GROW(1), .min_width = 260, .pad = 18, .gap = 8) {
                cui_muted(ui, T(DEVICE_LOCAL));
                cui_heading(ui, g_ui.model.config.device_name[0] ? g_ui.model.config.device_name : "HopDesk", 3);
                cui_secondary(ui, g_ui.model.config.role == HOP_ROLE_SERVER
                    ? T(CONNECT_MODE_SERVER) : T(CONNECT_MODE_CLIENT));
                cui_text(ui, g_ui.model.local_addresses[0] ? g_ui.model.local_addresses : T(STATUS_NO_LAN_IP));
                cui_secondary(ui, dimensions);
                ui_draw_capability_badges(ui, g_ui.model.config.input_mode, g_ui.model.audio_requested, 1);
            }
            cui_card(ui, .width = CUI_GROW(1), .min_width = 260, .pad = 18, .gap = 8) {
                cui_muted(ui, T(DEVICE_PEER));
                cui_heading(ui, g_ui.model.peer_label[0] ? g_ui.model.peer_label : T(STATUS_DISCONNECTED), 3);
                cui_secondary(ui, ui_link_status_text());
                cui_text(ui, ports);
                if (g_ui.model.config.role == HOP_ROLE_CLIENT)
                    cui_text(ui, g_ui.model.config.peer_host[0] ? g_ui.model.config.peer_host : T(STATUS_PEER_HOST_UNSET));
                if (g_ui.model.connected && g_ui.model.peer_capabilities_known)
                    ui_draw_capability_badges(ui, g_ui.model.peer_input_mode, g_ui.model.peer_audio_mode, 1);
            }
        }
        cui_card(ui, .width = CUI_FILL, .pad = 18, .gap = 10) {
            ui_draw_heading_with_help(ui, T(DEVICE_CARD_CONTROL), 3, "help-device-ctrl", T(DEVICE_CARD_CONTROL_TIP));
            cui_row(ui, .width = CUI_FILL, .gap = 10, .wrap = true) {
                cui_badge_ex(ui, ui_link_status_text(), &(cui_badge_opts){.tone = ui_link_status_tone(), .dot = true});
                cui_badge_ex(ui, g_ui.model.data_connected ? T(STATUS_DATA_READY) : T(STATUS_DATA_IDLE),
                    &(cui_badge_opts){.tone = g_ui.model.data_connected ? CUI_TONE_SUCCESS : CUI_TONE_NEUTRAL, .dot = true});
                cui_badge_ex(ui, mouse_badge, &(cui_badge_opts){.tone = ui_capability_owner_tone(HOP_INPUT_MOUSE)});
                cui_badge_ex(ui, kbd_badge, &(cui_badge_opts){.tone = ui_capability_owner_tone(HOP_INPUT_KEYBOARD)});
            }
            cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                if (cui_button_ex(ui, g_ui.model.manually_disconnected ? T(BTN_RESUME_CONNECT) : T(BTN_RECONNECT), &(cui_button_opts){
                        .variant = CUI_BUTTON_PRIMARY,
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
                if (cui_button(ui, T(DEVICE_BTN_CFG_INPUT), .variant = CUI_BUTTON_SECONDARY))
                    ui_open_settings_tab(1);
            }
        }
        cui_card(ui, .width = CUI_FILL, .pad = 18, .gap = 8) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                ui_draw_heading_with_help(ui, T(DEVICE_CARD_AUDIO), 3, "help-device-audio", T(DEVICE_CARD_AUDIO_TIP));
                cui_badge_ex(ui, ui_audio_direction_summary(),
                    &(cui_badge_opts){.tone = ui_audio_direction_tone(), .dot = true});
            }
            if (cui_button(ui, T(DEVICE_BTN_CFG_AUDIO), .variant = CUI_BUTTON_SECONDARY))
                ui_open_settings_tab(2);
        }
    }
}
