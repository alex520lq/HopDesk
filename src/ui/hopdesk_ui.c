/* HopDesk unified CUI shell: single state owner, lifecycle, navigation & frame loop. */
#include "ui_internal.h"

#include <stdio.h>
#include <string.h>

hopdesk_ui_state g_ui = {
    .page = HOPDESK_UI_OVERVIEW,
    .selected_file = -1
};

static const char *page_title(int page) {
    switch (page) {
        case HOPDESK_UI_DEVICE:   return T(NAV_DEVICE);
        case HOPDESK_UI_TRANSFER: return T(NAV_TRANSFER);
        case HOPDESK_UI_SETTINGS: return T(NAV_SETTINGS);
        default:                  return T(NAV_OVERVIEW);
    }
}

static const char *page_tip(int page) {
    switch (page) {
        case HOPDESK_UI_DEVICE:   return T(PAGE_DEVICE_TIP);
        case HOPDESK_UI_TRANSFER: return T(PAGE_TRANSFER_TIP);
        case HOPDESK_UI_SETTINGS: return T(PAGE_SETTINGS_TIP);
        default:                  return T(PAGE_OVERVIEW_TIP);
    }
}

void hopdesk_ui_set_ops(const hopdesk_ui_ops *ops) {
    g_ui.ops = ops;
}

void hopdesk_ui_init(cui_ctx *ui) {
    g_ui.ctx = ui;
    g_ui.selected_file = -1;
    if (!g_ui.settings.dirty && !g_ui.settings.saving) g_ui.settings.loaded = 0;
    if (g_ui.ops && g_ui.ops->load_cjk_font) {
        cui_font font = g_ui.ops->load_cjk_font(ui);
        if (font >= 0) {
            cui_font_add_fallback(ui, CUI_FONT_BODY, font);
            cui_font_add_fallback(ui, CUI_FONT_MEDIUM, font);
            cui_font_add_fallback(ui, CUI_FONT_DISPLAY, font);
            cui_font_add_fallback(ui, CUI_FONT_MONO, font);
        }
    }
}

static float next_refresh_interval(void) {
    if (g_ui.model.display_inventory.probing)
        return 0.5f;
    if (g_ui.model.update.phase == HOP_UPDATE_CHECKING ||
        g_ui.model.update.phase == HOP_UPDATE_DOWNLOADING ||
        g_ui.model.update.phase == HOP_UPDATE_APPLYING)
        return 0.5f;
    if (g_ui.model.transfer.send.active || g_ui.model.transfer.receive.active)
        return 0.5f;
    for (int i = 0; i < g_ui.model.task_count; ++i) {
        switch (g_ui.model.tasks[i].state) {
            case HOP_XFER_TASK_CREATED:
            case HOP_XFER_TASK_SCANNING:
            case HOP_XFER_TASK_QUEUED:
            case HOP_XFER_TASK_ACTIVE:
                return 0.5f;
            default:
                break;
        }
    }
    if (g_ui.model.permissions_known &&
        (!g_ui.model.permission_post || !g_ui.model.permission_listen ||
         !g_ui.model.permission_accessibility ||
         (g_ui.model.capture_known && !g_ui.model.capture_active)))
        return 1.0f; /* reflect a grant in System Settings within a second */
    if (g_ui.model.autostart_state == HOPDESK_UI_AUTOSTART_NEEDS_APPROVAL)
        return 1.0f;
    return 2.0f;
}

void hopdesk_ui_frame(cui_ctx *ui) {
    int found = 0;
    if (!ui) return;
    if (g_ui.ops && g_ui.ops->snapshot)
        g_ui.ops->snapshot(&g_ui.model, g_ui.selected_task, g_ui.file_offset);
    if (g_ui.settings.loaded && !g_ui.settings.saving &&
        g_ui.model.config.input_mode != g_ui.settings.cfg.input_mode) {
        g_ui.settings.cfg.input_mode = g_ui.model.config.input_mode & HOP_INPUT_MODES;
        g_ui.settings.provide_mouse = (g_ui.settings.cfg.input_mode & HOP_INPUT_MOUSE) != 0;
        g_ui.settings.provide_keyboard = (g_ui.settings.cfg.input_mode & HOP_INPUT_KEYBOARD) != 0;
    }
    if (g_ui.settings.loaded && !g_ui.settings.saving &&
        g_ui.model.config.audio_mode != g_ui.settings.cfg.audio_mode) {
        g_ui.settings.cfg.audio_mode = g_ui.model.config.audio_mode & HOP_AUDIO_MODES;
        g_ui.settings.audio_dir = ui_audio_mode_to_dir(g_ui.settings.cfg.audio_mode);
    }
    for (int i = 0; i < g_ui.model.task_count; ++i)
        if (g_ui.model.tasks[i].id == g_ui.selected_task) { found = 1; break; }
    if (g_ui.selected_task && !found) g_ui.selected_task = 0;
    if (!g_ui.selected_task && g_ui.model.task_count > 0) {
        g_ui.selected_task = g_ui.model.tasks[0].id;
        g_ui.file_offset = 0;
        if (g_ui.ops && g_ui.ops->snapshot)
            g_ui.ops->snapshot(&g_ui.model, g_ui.selected_task, g_ui.file_offset);
    }

    cui_row(ui, .width = CUI_FILL, .height = CUI_FILL, .gap = 0) {
        cui_column(ui, .width = CUI_PX(218), .height = CUI_FILL, .pad = 18, .gap = 12) {
            cui_heading(ui, "HopDesk", 2);
            cui_secondary(ui, T(APP_SUBTITLE));
            cui_separator(ui);
            cui_nav_section(ui, T(NAV_SECTION_WORKSPACE));
            if (cui_nav_item_ex(ui, T(NAV_OVERVIEW), &(cui_nav_opts){.icon = CUI_ICON_LAYOUT_DASHBOARD, .selected = g_ui.page == HOPDESK_UI_OVERVIEW}))
                hopdesk_ui_show_page(HOPDESK_UI_OVERVIEW);
            if (cui_nav_item_ex(ui, T(NAV_DEVICE), &(cui_nav_opts){.icon = CUI_ICON_MONITOR, .selected = g_ui.page == HOPDESK_UI_DEVICE}))
                hopdesk_ui_show_page(HOPDESK_UI_DEVICE);
            if (cui_nav_item_ex(ui, T(NAV_TRANSFER), &(cui_nav_opts){.icon = CUI_ICON_REPEAT, .selected = g_ui.page == HOPDESK_UI_TRANSFER,
                .badge = g_ui.model.task_total > 0 ? "●" : NULL}))
                hopdesk_ui_show_page(HOPDESK_UI_TRANSFER);
            cui_nav_section(ui, T(NAV_SECTION_PREFS));
            if (cui_nav_item_ex(ui, T(NAV_SETTINGS), &(cui_nav_opts){.icon = CUI_ICON_SETTINGS, .selected = g_ui.page == HOPDESK_UI_SETTINGS,
                .badge = (g_ui.settings.dirty ||
                          g_ui.model.update.phase == HOP_UPDATE_AVAILABLE ||
                          g_ui.model.update.phase == HOP_UPDATE_READY) ? "●" : NULL}))
                hopdesk_ui_show_page(HOPDESK_UI_SETTINGS);
            cui_spacer(ui);
            cui_separator(ui);
            {
                char ver_line[96], proto_line[96];
                snprintf(ver_line, sizeof(ver_line), "v%s (%s)", HOP_VERSION, ui_current_channel_label());
                snprintf(proto_line, sizeof(proto_line), T(VER_PROTO_LINE),
                         HOP_CTRL_PROTO_VER, HOP_XFER_PROTO_VER);
                cui_secondary(ui, ver_line);
                cui_muted(ui, proto_line);
            }
            cui_muted(ui, T(APP_TAGLINE));
        }

        cui_column(ui, .width = CUI_FILL, .height = CUI_FILL, .pad = 22, .gap = 14) {
            cui_row(ui, .width = CUI_FILL, .align = CUI_ALIGN_CENTER, .gap = 8) {
                bool is_dark = cui_get_theme_mode(ui) == CUI_THEME_DARK;
                const char *theme_tip = g_ui.model.config.ui_theme == HOP_THEME_SYSTEM
                    ? (is_dark ? T(THEME_TIP_SYSTEM_DARK) : T(THEME_TIP_SYSTEM_LIGHT))
                    : (is_dark ? T(THEME_TIP_DARK) : T(THEME_TIP_LIGHT));
                cui_row(ui, .width = CUI_GROW(1), .align = CUI_ALIGN_CENTER, .gap = 6) {
                    cui_heading(ui, page_title(g_ui.page), 2);
                    ui_draw_help_hint(ui, "help-page-header", page_tip(g_ui.page));
                }
                cui_push_id(ui, "##hopdesk-lang-toggle");
                if (cui_icon_button_ex(ui, CUI_ICON_GLOBE, &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .size = CUI_SIZE_SM,
                        .tooltip = hop_i18n_active_lang() == HOP_LANG_EN ? "Switch to 简体中文" : "Switch to English"
                    })) {
                    ui_apply_lang(hop_i18n_active_lang() == HOP_LANG_EN ? HOP_LANG_ZH_CN : HOP_LANG_EN, 1);
                }
                cui_pop_id(ui);
                cui_push_id(ui, "##hopdesk-theme-toggle");
                if (cui_icon_button_ex(ui, is_dark ? CUI_ICON_MOON : CUI_ICON_SUN, &(cui_button_opts){
                        .variant = CUI_BUTTON_OUTLINE,
                        .size = CUI_SIZE_SM,
                        .tooltip = theme_tip
                    })) {
                    ui_apply_theme(ui, is_dark ? HOP_THEME_LIGHT : HOP_THEME_DARK, 1);
                }
                cui_pop_id(ui);
                cui_badge_ex(ui, ui_link_status_text(),
                    &(cui_badge_opts){.tone = ui_link_status_tone(), .dot = true});
            }
            cui_separator(ui);
            if (g_ui.page == HOPDESK_UI_SETTINGS) {
                ui_draw_settings_bar(ui);
            }
            if (g_ui.scroll_reset_pending) {
                cui_scroll_to(ui, "hopdesk-page-scroll", 0.0f);
                g_ui.scroll_reset_pending = 0;
            }
            cui_scroll(ui, .id = "hopdesk-page-scroll", .width = CUI_FILL, .height = CUI_FILL, .gap = 14) {
                switch (g_ui.page) {
                    case HOPDESK_UI_DEVICE:   ui_draw_device(ui); break;
                    case HOPDESK_UI_TRANSFER: ui_draw_transfer(ui); break;
                    case HOPDESK_UI_SETTINGS: ui_draw_settings(ui); break;
                    default:                  ui_draw_overview(ui); break;
                }
            }
        }
    }
    cui_request_wakeup(ui, next_refresh_interval());
}

void hopdesk_ui_shutdown(void) {
    g_ui.ctx = NULL;
    if (g_ui.ops && g_ui.ops->release_cjk_font)
        g_ui.ops->release_cjk_font();
    memset(&g_ui.model, 0, sizeof(g_ui.model));
    memset(&g_ui.settings, 0, sizeof(g_ui.settings));
    g_ui.selected_task = 0;
    g_ui.selected_file = -1;
    g_ui.cancel_confirm_task = 0;
    g_ui.file_offset = 0;
}

void hopdesk_ui_refresh(void) {
    if (g_ui.ctx) cui_request_redraw(g_ui.ctx);
}

void hopdesk_ui_show_page(int page) {
    if (page < 0 || page >= HOPDESK_UI_PAGE_COUNT) page = HOPDESK_UI_OVERVIEW;
    if (page != g_ui.page) g_ui.scroll_reset_pending = 1;
    g_ui.page = page;
    if (g_ui.ctx) cui_request_redraw(g_ui.ctx);
}

void hopdesk_ui_save_complete(int ok, const char *message) {
    g_ui.settings.saving = 0;
    if (ok) {
        g_ui.settings.dirty = 0;
        g_ui.model.config = g_ui.settings.cfg;
        snprintf(g_ui.settings.note, sizeof(g_ui.settings.note), "%s", message ? message : T(TOAST_SAVED_TITLE));
        ui_toast(T(TOAST_SAVED_TITLE), g_ui.settings.note, CUI_TONE_SUCCESS);
    } else {
        snprintf(g_ui.settings.note, sizeof(g_ui.settings.note), "%s", message ? message : T(TOAST_SAVE_FAILED_TITLE));
        ui_toast(T(TOAST_SAVE_FAILED_TITLE), g_ui.settings.note, CUI_TONE_DANGER);
    }
    if (g_ui.ctx) cui_request_redraw(g_ui.ctx);
}

int hopdesk_ui_settings_dirty(void) {
    return g_ui.settings.dirty;
}
