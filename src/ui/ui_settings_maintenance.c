/* Settings tab: Dual-channel updates, logging level, and runtime log viewer. */
#include "ui_internal.h"

#include <stdio.h>

static const char *update_channel_label(int ch) {
    return ch == HOP_UPDATE_CHANNEL_DEV ? T(VER_CHANNEL_DEV) : T(VER_CHANNEL_STABLE);
}

static const char *update_phase_text(int phase) {
    switch (phase) {
        case HOP_UPDATE_CHECKING:    return T(UPD_PHASE_CHECKING);
        case HOP_UPDATE_UP_TO_DATE:  return T(UPD_PHASE_UPTODATE);
        case HOP_UPDATE_AVAILABLE:   return T(UPD_PHASE_AVAILABLE);
        case HOP_UPDATE_DOWNLOADING: return T(UPD_PHASE_DOWNLOADING);
        case HOP_UPDATE_READY:       return T(UPD_PHASE_READY);
        case HOP_UPDATE_APPLYING:    return T(UPD_PHASE_APPLYING);
        case HOP_UPDATE_ERROR:       return T(UPD_PHASE_ERROR);
        default:                     return T(UPD_PHASE_IDLE);
    }
}

static cui_tone update_phase_tone(int phase) {
    switch (phase) {
        case HOP_UPDATE_UP_TO_DATE:  return CUI_TONE_SUCCESS;
        case HOP_UPDATE_AVAILABLE:   return CUI_TONE_INFO;
        case HOP_UPDATE_DOWNLOADING: return CUI_TONE_INFO;
        case HOP_UPDATE_READY:       return CUI_TONE_SUCCESS;
        case HOP_UPDATE_APPLYING:    return CUI_TONE_WARNING;
        case HOP_UPDATE_ERROR:       return CUI_TONE_DANGER;
        default:                     return CUI_TONE_NEUTRAL;
    }
}

void ui_draw_settings_maintenance(cui_ctx *ui) {
    const hop_update_snapshot *up = &g_ui.model.update;
    const char *channels[2] = { T(CHANNEL_STABLE_OPT), T(CHANNEL_DEV_OPT) };
    const char *log_levels[4] = { T(LOG_INFO), T(LOG_WARN), T(LOG_ERROR), T(LOG_OFF) };
    int busy = up->phase == HOP_UPDATE_CHECKING ||
               up->phase == HOP_UPDATE_DOWNLOADING ||
               up->phase == HOP_UPDATE_APPLYING;
    int can_download = !busy && up->target_version[0] &&
                       (up->phase == HOP_UPDATE_AVAILABLE ||
                        (up->phase == HOP_UPDATE_ERROR && up->target_tag[0]));
    int can_apply = up->phase == HOP_UPDATE_READY;
    char current_info[192], target_info[224], dl_detail[128];

    snprintf(current_info, sizeof(current_info), T(UPD_CURRENT_LINE),
        HOP_VERSION, ui_current_channel_label(), HOP_CTRL_PROTO_VER, HOP_XFER_PROTO_VER);

    cui_column(ui, .width = CUI_FILL, .gap = 14) {
        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 12) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN, .align = CUI_ALIGN_CENTER) {
                ui_draw_heading_with_help(ui, T(UPD_CARD_TITLE), 3, "help-upd-card", T(UPD_CARD_TIP));
                cui_badge_ex(ui, update_phase_text(up->phase),
                    &(cui_badge_opts){.tone = update_phase_tone(up->phase), .dot = true});
            }
            cui_text(ui, current_info);
            if (cui_segmented_ex(ui, "setting-update-channel", channels, 2,
                    &g_ui.settings.update_channel, &(cui_segmented_opts){.full_width = true})) {
                ui_settings_mark_dirty();
            }

            if (up->target_version[0]) {
                if (up->target_ctrl_proto > 0 && up->target_xfer_proto > 0) {
                    snprintf(target_info, sizeof(target_info), T(UPD_TARGET_LINE_PROTO),
                        up->target_version, update_channel_label(up->target_channel),
                        up->target_ctrl_proto, up->target_xfer_proto);
                } else {
                    snprintf(target_info, sizeof(target_info), T(UPD_TARGET_LINE),
                        up->target_version, update_channel_label(up->target_channel));
                }
                cui_separator(ui);
                cui_text(ui, target_info);
                cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                    if (up->is_channel_switch)
                        cui_badge_ex(ui, T(UPD_BADGE_CROSS_CHANNEL), &(cui_badge_opts){.tone = CUI_TONE_INFO});
                    if (up->protocol_changed)
                        cui_badge_ex(ui, T(UPD_BADGE_PROTO_CHANGED), &(cui_badge_opts){.tone = CUI_TONE_WARNING});
                }
                if (up->summary[0]) cui_secondary(ui, up->summary);
            }

            if (up->message[0]) cui_text(ui, up->message);

            if (up->phase == HOP_UPDATE_DOWNLOADING || up->phase == HOP_UPDATE_READY) {
                float ratio = up->bytes_total > 0
                    ? (float)((double)up->bytes_done / (double)up->bytes_total)
                    : (up->phase == HOP_UPDATE_READY ? 1.0f : 0.0f);
                char done_str[48], total_str[48];
                ui_format_bytes(up->bytes_done, done_str, sizeof(done_str));
                if (up->bytes_total > 0) {
                    ui_format_bytes(up->bytes_total, total_str, sizeof(total_str));
                    snprintf(dl_detail, sizeof(dl_detail), T(UPD_DL_KNOWN), done_str, total_str);
                } else {
                    snprintf(dl_detail, sizeof(dl_detail), T(UPD_DL_UNKNOWN), done_str);
                }
                cui_progress_ex(ui, ratio, &(cui_progress_opts){.width = CUI_FILL, .height = 7, .show_value = true});
                cui_muted(ui, dl_detail);
            }

            cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                if (cui_button_ex(ui, up->phase == HOP_UPDATE_CHECKING ? T(UPD_BTN_CHECKING) : T(UPD_BTN_CHECK), &(cui_button_opts){
                        .variant = CUI_BUTTON_SECONDARY,
                        .icon = CUI_ICON_REFRESH_CW,
                        .loading = up->phase == HOP_UPDATE_CHECKING,
                        .disabled = busy || !g_ui.ops || !g_ui.ops->update_action
                    })) {
                    if (g_ui.ops && g_ui.ops->update_action)
                        g_ui.ops->update_action(HOP_UPDATE_ACTION_CHECK, g_ui.settings.update_channel);
                }
                if (cui_button_ex(ui, up->phase == HOP_UPDATE_DOWNLOADING ? T(UPD_BTN_DOWNLOADING) : T(UPD_BTN_DOWNLOAD), &(cui_button_opts){
                        .variant = can_download ? CUI_BUTTON_PRIMARY : CUI_BUTTON_SECONDARY,
                        .loading = up->phase == HOP_UPDATE_DOWNLOADING,
                        .disabled = !can_download || !g_ui.ops || !g_ui.ops->update_action
                    })) {
                    if (g_ui.ops && g_ui.ops->update_action)
                        g_ui.ops->update_action(HOP_UPDATE_ACTION_DOWNLOAD, up->target_channel);
                }
                if (cui_button_ex(ui, up->phase == HOP_UPDATE_APPLYING ? T(UPD_PHASE_APPLYING) : T(UPD_BTN_APPLY), &(cui_button_opts){
                        .variant = CUI_BUTTON_PRIMARY,
                        .loading = up->phase == HOP_UPDATE_APPLYING,
                        .disabled = !can_apply || !g_ui.ops || !g_ui.ops->update_action
                    })) {
                    if (g_ui.ops && g_ui.ops->update_action)
                        g_ui.ops->update_action(HOP_UPDATE_ACTION_APPLY, up->target_channel);
                }
                if (up->notes_url[0]) {
                    if (cui_button_ex(ui, T(UPD_BTN_COPY_NOTES), &(cui_button_opts){
                            .variant = CUI_BUTTON_OUTLINE,
                            .icon = CUI_ICON_COPY,
                            .disabled = !g_ui.ops || !g_ui.ops->copy_text
                        }) && g_ui.ops && g_ui.ops->copy_text) {
                        if (g_ui.ops->copy_text(up->notes_url))
                            ui_toast(T(TOAST_COPIED_LINK), T(TOAST_COPIED_LINK_BODY), CUI_TONE_SUCCESS);
                    }
                }
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            cui_heading(ui, T(LOGS_CARD_TITLE), 3);
            if (cui_select_ex(ui, "setting-log-level", log_levels, 4, &g_ui.settings.log_level,
                &(cui_select_opts){.label = T(LOGS_FIELD_LEVEL), .width = CUI_FILL}))
                ui_settings_mark_dirty();
            cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                if (cui_button_ex(ui, T(LOGS_BTN_GO_PERM), &(cui_button_opts){
                        .variant = CUI_BUTTON_SECONDARY,
                        .icon = CUI_ICON_SHIELD
                    }))
                    g_ui.settings.tab = 0;
#ifndef _WIN32
                if (cui_button_ex(ui, T(PERM_BTN_CHECK), &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .icon = CUI_ICON_SHIELD,
                        .disabled = !g_ui.ops || !g_ui.ops->request_permissions
                    }))
                    if (g_ui.ops && g_ui.ops->request_permissions) g_ui.ops->request_permissions();
#endif
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN) {
                cui_heading(ui, T(LOGS_VIEW_TITLE), 3);
                cui_row(ui, .gap = 8) {
                    if (cui_button_ex(ui, T(BTN_REFRESH_LOGS), &(cui_button_opts){
                            .variant = CUI_BUTTON_SECONDARY,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_REFRESH_CW
                        }) && g_ui.ops && g_ui.ops->load_logs) {
                        if (g_ui.ops->load_logs(g_ui.model.logs, sizeof(g_ui.model.logs)))
                            snprintf(g_ui.model.log_note, sizeof(g_ui.model.log_note), "%s", T(LOGS_VIEW_UPDATED));
                        else
                            snprintf(g_ui.model.log_note, sizeof(g_ui.model.log_note), "%s", T(LOGS_VIEW_FAILED));
                        cui_request_redraw(ui);
                    }
                    if (cui_button_ex(ui, T(BTN_COPY_LOGS), &(cui_button_opts){
                            .variant = CUI_BUTTON_SECONDARY,
                            .size = CUI_SIZE_SM,
                            .icon = CUI_ICON_COPY,
                            .disabled = !g_ui.model.logs[0]
                        }) && g_ui.ops && g_ui.ops->copy_text && g_ui.model.logs[0]) {
                        if (g_ui.ops->copy_text(g_ui.model.logs))
                            ui_toast(T(TOAST_COPIED_LOGS), T(TOAST_COPIED_LOGS_BODY), CUI_TONE_SUCCESS);
                        else
                            ui_toast(T(TOAST_COPY_FAILED), T(TOAST_COPY_FAILED_BODY), CUI_TONE_WARNING);
                    }
                }
            }
            if (g_ui.model.log_note[0]) cui_muted(ui, g_ui.model.log_note);
            if (g_ui.model.logs[0]) {
                cui_textarea(ui, "hopdesk-log-view", g_ui.model.logs, sizeof(g_ui.model.logs),
                    .read_only = true, .height = 360, .width = CUI_FILL);
            } else {
                cui_secondary(ui, T(LOGS_VIEW_EMPTY));
            }
        }
    }
}
