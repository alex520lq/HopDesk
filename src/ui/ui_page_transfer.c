/* Transfer tasks, paginated file details, cancel confirmation, retry, and history page. */
#include "ui_internal.h"

#include <stdio.h>

static const char *task_state_text(int state) {
    switch (state) {
        case HOP_XFER_TASK_CREATED:
        case HOP_XFER_TASK_QUEUED:      return T(TRANSFER_STATE_QUEUED);
        case HOP_XFER_TASK_SCANNING:    return T(TRANSFER_STATE_SCANNING);
        case HOP_XFER_TASK_ACTIVE:      return T(TRANSFER_STATE_ACTIVE);
        case HOP_XFER_TASK_COMPLETED:   return T(TRANSFER_STATE_COMPLETED);
        case HOP_XFER_TASK_PARTIAL:     return T(TRANSFER_STATE_PARTIAL);
        case HOP_XFER_TASK_FAILED:      return T(TRANSFER_STATE_FAILED);
        case HOP_XFER_TASK_INTERRUPTED: return T(TRANSFER_STATE_INTERRUPTED);
        case HOP_XFER_TASK_CANCELLED:   return T(TRANSFER_STATE_CANCELLED);
        default:                        return T(TRANSFER_STATE_UNKNOWN);
    }
}

static cui_tone task_tone(int state) {
    switch (state) {
        case HOP_XFER_TASK_COMPLETED:   return CUI_TONE_SUCCESS;
        case HOP_XFER_TASK_PARTIAL:
        case HOP_XFER_TASK_FAILED:
        case HOP_XFER_TASK_INTERRUPTED: return CUI_TONE_DANGER;
        case HOP_XFER_TASK_CANCELLED:   return CUI_TONE_NEUTRAL;
        case HOP_XFER_TASK_ACTIVE:      return CUI_TONE_INFO;
        default:                        return CUI_TONE_WARNING;
    }
}

static const char *file_state_text(int state) {
    switch (state) {
        case HOP_XFER_FILE_SENDING:
        case HOP_XFER_FILE_RECEIVING:
        case HOP_XFER_FILE_VERIFYING: return T(TRANSFER_FILE_ACTIVE);
        case HOP_XFER_FILE_COMPLETED: return T(TRANSFER_FILE_DONE);
        case HOP_XFER_FILE_FAILED:    return T(TRANSFER_FILE_FAILED);
        default:                      return T(TRANSFER_FILE_QUEUED);
    }
}

static float task_progress(const hop_xfer_task_snapshot *task) {
    if (!task) return 0.0f;
    if (task->bytes_total)
        return (float)((double)task->bytes_done / (double)task->bytes_total);
    if (task->files_total)
        return (float)((double)task->files_done / (double)task->files_total);
    return task->state == HOP_XFER_TASK_COMPLETED ? 1.0f : 0.0f;
}

static const hop_xfer_task_snapshot *selected_task(void) {
    int i;
    for (i = 0; i < g_ui.model.task_count; ++i)
        if (g_ui.model.tasks[i].id == g_ui.selected_task) return &g_ui.model.tasks[i];
    if (g_ui.model.task_count > 0) return &g_ui.model.tasks[0];
    return NULL;
}

static const hop_xfer_file_status *selected_file(void) {
    int i;
    for (i = 0; i < g_ui.model.file_count; ++i)
        if ((int)g_ui.model.files[i].index == g_ui.selected_file) return &g_ui.model.files[i];
    return NULL;
}

static void draw_transfer_summary(cui_ctx *ui, const hop_xfer_status *status, const char *title) {
    char bytes[64], counts[96];
    ui_format_bytes(status->bytes_done, bytes, sizeof(bytes));
    snprintf(counts, sizeof(counts), T(TRANSFER_FILES_BYTES),
        status->files_done, status->files_total, bytes);
    cui_card(ui, .width = CUI_GROW(1), .min_width = 250, .pad = 14, .gap = 8) {
        cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN) {
            cui_label(ui, title);
            cui_badge_ex(ui, status->active ? T(STATUS_ACTIVE) : T(STATUS_IDLE),
                &(cui_badge_opts){.tone = status->active ? CUI_TONE_INFO : CUI_TONE_NEUTRAL, .dot = true});
        }
        if (status->name[0]) cui_text(ui, status->name);
        if (status->detail[0]) cui_secondary(ui, status->detail);
        cui_progress_ex(ui, status->bytes_total ?
            (float)((double)status->bytes_done / (double)status->bytes_total) : 0.0f,
            &(cui_progress_opts){.width = CUI_FILL, .height = 7, .show_value = true});
        cui_muted(ui, counts);
    }
}

void ui_draw_transfer(cui_ctx *ui) {
    const cui_table_column task_columns[] = {
        {T(TRANSFER_COL_NAME),     CUI_GROW(2), CUI_TEXT_START, false},
        {T(TRANSFER_COL_DIR),      CUI_PX(72),  CUI_TEXT_START, false},
        {T(TRANSFER_COL_STATE),    CUI_PX(96),  CUI_TEXT_START, false},
        {T(TRANSFER_COL_PROGRESS), CUI_PX(170), CUI_TEXT_START, false}
    };
    const cui_table_column file_columns[] = {
        {T(TRANSFER_COL_FILE),     CUI_GROW(2), CUI_TEXT_START, false},
        {T(TRANSFER_COL_STATE),    CUI_PX(92),  CUI_TEXT_START, false},
        {T(TRANSFER_COL_PROGRESS), CUI_PX(150), CUI_TEXT_START, false}
    };
    const cui_table_column history_columns[] = {
        {T(TRANSFER_COL_NAME),  CUI_GROW(2), CUI_TEXT_START, false},
        {T(TRANSFER_COL_DIR),   CUI_PX(72),  CUI_TEXT_START, false},
        {T(TRANSFER_COL_STATE), CUI_PX(96),  CUI_TEXT_START, false},
        {T(TRANSFER_COL_FILES), CUI_PX(90),  CUI_TEXT_START, false},
        {T(TRANSFER_COL_SIZE),  CUI_PX(100), CUI_TEXT_END,   false}
    };
    int i;
    const hop_xfer_task_snapshot *chosen = selected_task();

    cui_column(ui, .width = CUI_FILL, .gap = 16) {
        cui_row(ui, .width = CUI_FILL, .gap = 12, .wrap = true, .align = CUI_ALIGN_STRETCH) {
            draw_transfer_summary(ui, &g_ui.model.transfer.send, T(TRANSFER_SEND));
            draw_transfer_summary(ui, &g_ui.model.transfer.receive, T(TRANSFER_RECEIVE));
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN) {
                char total_lbl[64];
                cui_heading(ui, T(TRANSFER_CARD_TASKS), 3);
                snprintf(total_lbl, sizeof(total_lbl), T(TRANSFER_CARD_TASKS_TOTAL), g_ui.model.task_total);
                cui_muted(ui, total_lbl);
            }
            if (g_ui.model.task_count == 0) {
                cui_secondary(ui, T(TRANSFER_EMPTY_TASKS));
            } else if (cui_table_begin_ex(ui, "hopdesk-active-tasks", task_columns, 4,
                       &(cui_table_opts){.height = CUI_PX(240), .striped = true, .compact = true, .selectable = true})) {
                for (i = 0; i < g_ui.model.task_count; ++i) {
                    const hop_xfer_task_snapshot *task = &g_ui.model.tasks[i];
                    if (cui_table_row(ui, task->id == g_ui.selected_task)) {
                        g_ui.selected_task = task->id;
                        g_ui.cancel_confirm_task = 0;
                        g_ui.file_offset = 0;
                        g_ui.selected_file = -1;
                    }
                    cui_table_cell_text(ui, task->name[0] ? task->name : T(TRANSFER_DEFAULT_NAME));
                    cui_table_cell_text(ui, task->direction == HOP_XFER_DIR_SEND ? T(TRANSFER_SEND) : T(TRANSFER_RECEIVE));
                    cui_table_cell(ui);
                    cui_badge_ex(ui, task_state_text(task->state),
                        &(cui_badge_opts){.tone = task_tone(task->state), .size = CUI_SIZE_SM});
                    cui_table_cell(ui);
                    cui_progress_ex(ui, task_progress(task),
                        &(cui_progress_opts){.width = CUI_FILL, .height = 5});
                }
                cui_table_end(ui);
            }
            cui_column(ui, .width = CUI_FILL, .gap = 8) {
                cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                    if (cui_button(ui, T(TRANSFER_BTN_CANCEL), .variant = CUI_BUTTON_DANGER,
                        .disabled = !chosen || chosen->state >= HOP_XFER_TASK_COMPLETED ||
                                    chosen->cancel_requested || !g_ui.ops || !g_ui.ops->cancel_task))
                        g_ui.cancel_confirm_task = chosen ? chosen->id : 0;
                    if (chosen)
                        cui_muted(ui, chosen->detail[0] ? chosen->detail : task_state_text(chosen->state));
                }
                if (g_ui.cancel_confirm_task) {
                    if (!chosen || chosen->id != g_ui.cancel_confirm_task ||
                        chosen->state >= HOP_XFER_TASK_COMPLETED || chosen->cancel_requested) {
                        g_ui.cancel_confirm_task = 0;
                    } else {
                        cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                            if (cui_button(ui, T(TRANSFER_BTN_KEEP), .variant = CUI_BUTTON_SECONDARY))
                                g_ui.cancel_confirm_task = 0;
                            if (cui_button(ui, T(TRANSFER_BTN_CONFIRM_CANCEL), .variant = CUI_BUTTON_DANGER)) {
                                if (g_ui.ops && g_ui.ops->cancel_task &&
                                    g_ui.ops->cancel_task(g_ui.cancel_confirm_task))
                                    ui_toast(T(TRANSFER_TOAST_CANCEL_OK), T(TRANSFER_TOAST_CANCEL_OK_BODY), CUI_TONE_INFO);
                                else
                                    ui_toast(T(TRANSFER_TOAST_CANCEL_FAIL), T(TRANSFER_TOAST_CANCEL_FAIL_BODY), CUI_TONE_WARNING);
                                g_ui.cancel_confirm_task = 0;
                            }
                        }
                    }
                }
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN) {
                cui_heading(ui, T(TRANSFER_CARD_FILES), 3);
                if (g_ui.model.file_total > 0) {
                    char page_str[64];
                    unsigned start_n = g_ui.file_offset + 1u;
                    unsigned end_n = g_ui.file_offset + (unsigned)g_ui.model.file_count;
                    snprintf(page_str, sizeof(page_str), T(TRANSFER_FILES_PAGE), start_n, end_n, g_ui.model.file_total);
                    cui_muted(ui, page_str);
                }
            }
            if (g_ui.model.file_total > 0) {
                if (cui_table_begin_ex(ui, "hopdesk-transfer-files", file_columns, 3,
                    &(cui_table_opts){.height = CUI_PX(280), .striped = true, .compact = true, .selectable = true})) {
                    for (i = 0; i < g_ui.model.file_count; ++i) {
                        const hop_xfer_file_status *file = &g_ui.model.files[i];
                        float ratio = file->bytes_total ?
                            (float)((double)file->bytes_done / (double)file->bytes_total) :
                            (file->phase == HOP_XFER_FILE_COMPLETED ? 1.0f : 0.0f);
                        if (cui_table_row(ui, (int)file->index == g_ui.selected_file))
                            g_ui.selected_file = (int)file->index;
                        cui_table_cell_text(ui, file->relative_path[0] ? file->relative_path : "-");
                        cui_table_cell_text(ui, file_state_text(file->phase));
                        cui_table_cell(ui);
                        cui_progress_ex(ui, ratio, &(cui_progress_opts){.width = CUI_FILL, .height = 5});
                    }
                    cui_table_end(ui);
                }
                cui_row(ui, .width = CUI_FILL, .gap = 8, .wrap = true) {
                    if (cui_button(ui, T(TRANSFER_BTN_PREV), .disabled = g_ui.file_offset == 0)) {
                        g_ui.file_offset = g_ui.file_offset >= HOPDESK_UI_FILE_PAGE ?
                            g_ui.file_offset - HOPDESK_UI_FILE_PAGE : 0;
                        g_ui.selected_file = -1;
                    }
                    if (cui_button(ui, T(TRANSFER_BTN_NEXT), .disabled =
                        g_ui.file_offset + HOPDESK_UI_FILE_PAGE >= (uint32_t)g_ui.model.file_total)) {
                        g_ui.file_offset += HOPDESK_UI_FILE_PAGE;
                        g_ui.selected_file = -1;
                    }
                    if (cui_button(ui, T(TRANSFER_BTN_RETRY), .variant = CUI_BUTTON_SECONDARY,
                        .disabled = !selected_file() || selected_file()->phase != HOP_XFER_FILE_FAILED ||
                                    g_ui.model.file_direction != HOP_XFER_DIR_SEND ||
                                    !g_ui.ops || !g_ui.ops->retry_file)) {
                        if (selected_file() && g_ui.ops && g_ui.ops->retry_file &&
                            g_ui.ops->retry_file(g_ui.model.file_batch, g_ui.selected_file))
                            ui_toast(T(TRANSFER_TOAST_RETRY_OK), T(TRANSFER_TOAST_RETRY_OK_BODY), CUI_TONE_INFO);
                        else
                            ui_toast(T(TRANSFER_TOAST_RETRY_FAIL), T(TRANSFER_TOAST_RETRY_FAIL_BODY), CUI_TONE_WARNING);
                    }
                }
            } else {
                cui_secondary(ui, T(TRANSFER_EMPTY_FILES));
            }
        }

        cui_card(ui, .width = CUI_FILL, .pad = 16, .gap = 10) {
            cui_row(ui, .width = CUI_FILL, .justify = CUI_JUSTIFY_BETWEEN) {
                cui_heading(ui, T(TRANSFER_CARD_HISTORY), 3);
                cui_muted(ui, g_ui.model.history_total > g_ui.model.history_count ?
                    T(TRANSFER_HISTORY_RECENT) : T(TRANSFER_HISTORY_ALL));
            }
            if (g_ui.model.history_count == 0) {
                cui_secondary(ui, T(TRANSFER_EMPTY_HISTORY));
            } else if (cui_table_begin_ex(ui, "hopdesk-transfer-history", history_columns, 5,
                       &(cui_table_opts){.height = CUI_PX(220), .striped = true, .compact = true})) {
                for (i = 0; i < g_ui.model.history_count; ++i) {
                    const hop_xfer_task_history_record *entry = &g_ui.model.history[i];
                    char files[48], bytes[64];
                    snprintf(files, sizeof(files), "%u / %u", entry->files_done, entry->files_total);
                    ui_format_bytes(entry->bytes_total, bytes, sizeof(bytes));
                    (void)cui_table_row(ui, false);
                    cui_table_cell_text(ui, entry->name[0] ? entry->name : T(TRANSFER_DEFAULT_NAME));
                    cui_table_cell_text(ui, entry->direction == HOP_XFER_DIR_SEND ? T(TRANSFER_SEND) : T(TRANSFER_RECEIVE));
                    cui_table_cell(ui);
                    cui_badge_ex(ui, task_state_text(entry->state),
                        &(cui_badge_opts){.tone = task_tone(entry->state), .size = CUI_SIZE_SM});
                    cui_table_cell_text(ui, files);
                    cui_table_cell_text(ui, bytes);
                }
                cui_table_end(ui);
            }
        }
    }
}
