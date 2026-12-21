#!/usr/bin/env python3
"""Exercise shared production state and extracted platform glue, with API doubles.
Hosted CI still builds the full native applications. These focused tests are not
physical-desktop clipboard or two-machine end-to-end tests.
"""
import os, pathlib, re, shutil, subprocess, sys, tempfile
ROOT=pathlib.Path(__file__).resolve().parent.parent

def extract(source,name):
    m=re.search(r'^[^\n;{}]*\b'+name+r'\([^;]*?\)\s*\{',source,re.M)
    if not m: raise AssertionError('Missing production function: '+name)
    start=m.start();i=source.index('{',start);depth=1;j=i+1
    while depth:
        if source[j]=='{':depth+=1
        elif source[j]=='}':depth-=1
        j+=1
    return source[start:j]

with tempfile.TemporaryDirectory(prefix='hopdesk-regression-', ignore_cleanup_errors=(os.name == 'nt')) as directory:
    work=pathlib.Path(directory)
    def run(name,source,extra=(),threads=False,libraries=()):
        path=work/(name+'.c');path.write_text(source,encoding='utf-8')
        exe=work/(name+('.exe' if os.name=='nt' else ''))
        if os.name=='nt' and shutil.which('cl'):
            cmd=['cl','/nologo','/std:c11','/W4','/utf-8','/D_CRT_SECURE_NO_WARNINGS','/I'+str(ROOT/'src/core'),'/I'+str(ROOT/'src/win'),'/Fe:'+str(exe),str(path)]+[str(ROOT/x) for x in extra]+list(libraries)
        else:
            cc=os.environ.get('CC') or shutil.which('clang') or shutil.which('cc')
            cmd=[cc,'-std=c11','-D_POSIX_C_SOURCE=200809L','-Wall','-Wextra','-Werror','-I',str(ROOT/'src/core'),str(path)]+[str(ROOT/x) for x in extra]+['-o',str(exe)]
            if os.environ.get('HOP_TEST_SANITIZERS','1') != '0':
                cmd+=['-fsanitize=address,undefined','-fno-omit-frame-pointer']
            if threads:cmd+=['-pthread']
        subprocess.run(cmd,cwd=work,check=True)
        subprocess.run([str(exe)],cwd=work,check=True,timeout=30)

    run('tracking_config',(ROOT/'tests/regression_tests.c').read_text(encoding='utf-8'),['src/core/config.c','src/core/xfer_tracking.c'])
    run('rx_dispatch',r'''
#include "hop.h"
#include "xfer_rx_core.h"
#include <assert.h>
#include <stdio.h>
typedef struct { int calls; int marker; } test_context;
static void on_file_begin(void *context,const uint8_t *payload,uint32_t length) {
    test_context *state=(test_context *)context;
    assert(state && state->marker==73 && length==2 && payload[0]==4);
    state->calls++;
}
int main(void) {
    hop_xfer_rx_dispatch_handlers handlers={0};
    test_context context={0,73};
    uint8_t payload[2]={4,5};
    assert(!hop_xfer_rx_dispatch_message(HOP_MSG_FILE_BEGIN,payload,2,&handlers,&context));
    handlers.file_begin=on_file_begin;
    assert(hop_xfer_rx_dispatch_message(HOP_MSG_FILE_BEGIN,payload,2,&handlers,&context));
    assert(context.calls==1);
    assert(!hop_xfer_rx_dispatch_message(0xff,payload,2,&handlers,&context));
    assert(context.calls==1);
    puts("PASS: receiver dispatch rejects missing/unknown handlers and forwards context");
    return 0;
}
''',['src/core/xfer_rx_core.c','src/core/xfer_validate.c','src/core/protocol.c','src/core/crc32.c','src/core/session.c'],threads=True)
    # Exercise the real Windows filesystem adapter with the exact staging
    # path shape produced by xfer_receive.c, not a generic "HopDesk" prefix.
    if os.name == 'nt':
        run('win_rx_fs_staging_cleanup',r"""
 #include "xfer_rx_fs.h"
 #include <assert.h>
 #include <stdio.h>
 #include <windows.h>
 int main(void) {
     wchar_t temp[MAX_PATH], root[MAX_PATH], session[MAX_PATH], batch[MAX_PATH], file[MAX_PATH];
     DWORD n=GetTempPathW(MAX_PATH,temp); assert(n>0 && n<MAX_PATH);
     assert(swprintf(root,MAX_PATH,L"%sHopDesk",temp)>0);
     assert(CreateDirectoryW(root,NULL) || GetLastError()==ERROR_ALREADY_EXISTS);
     assert(swprintf(session,MAX_PATH,L"%s\\rx-fs-session",root)>0);
     assert(CreateDirectoryW(session,NULL));
     assert(swprintf(batch,MAX_PATH,L"%s\\batch",session)>0);
     assert(CreateDirectoryW(batch,NULL));
     assert(swprintf(file,MAX_PATH,L"%s\\payload.bin",batch)>0);
     HANDLE h=CreateFileW(file,GENERIC_WRITE,0,NULL,CREATE_NEW,FILE_ATTRIBUTE_NORMAL,NULL);
     assert(h!=INVALID_HANDLE_VALUE); CloseHandle(h);
     assert(hop_xfer_rx_fs_remove_tree(batch,L"\\HopDesk\\")==0);
     assert(GetFileAttributesW(batch)==INVALID_FILE_ATTRIBUTES);
     /* Repeating cleanup for an already absent staging tree is idempotent. */
     assert(hop_xfer_rx_fs_remove_tree(batch,L"\\HopDesk\\")==0);
     /* The previous over-escaped fragment must still be rejected by the guard. */
     assert(hop_xfer_rx_fs_remove_tree(batch,L"\\\\HopDesk\\\\")==-2);
     assert(RemoveDirectoryW(session));
     assert(RemoveDirectoryW(root));
     puts("PASS: Windows staging tree is deleted with the exact production path guard");
     return 0;
 }
        """,['src/win/xfer_rx_fs.c'],libraries=['shell32.lib'])

    assert not list(work.glob('*.tmp.*')), 'failed migration leaked temporary files'
    run('ack_window_checkpoint',r'''
#include "xfer_ack_window.h"
#include <assert.h>
#include <stdio.h>
int main(void) {
    int checkpoint=0;
    assert(!hop_xfer_ack_window_advance_checkpoint(&checkpoint,0,0));
    assert(checkpoint==0);
    assert(!hop_xfer_ack_window_advance_checkpoint(&checkpoint,1,1));
    assert(checkpoint==0);
    assert(hop_xfer_ack_window_advance_checkpoint(&checkpoint,0,1));
    assert(checkpoint==1);
    assert(!hop_xfer_ack_window_advance_checkpoint(&checkpoint,1,0));
    assert(checkpoint==1);
    assert(hop_xfer_ack_window_advance_checkpoint(&checkpoint,1,1));
    assert(checkpoint==2);
    puts("PASS: only contiguous ACK-confirmed entries advance resume checkpoint");
    return 0;
}
''',['src/core/xfer_ack_window.c'])

    run('rx_dispatch',r'''
#include "hop.h"
#include "xfer_rx_core.h"
#include <assert.h>
int main(void) {
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_FILE_BEGIN)==HOP_RX_DISPATCH_FILE_BEGIN);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_IMAGE_BEGIN)==HOP_RX_DISPATCH_IMAGE_BEGIN);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_FILE_CHUNK)==HOP_RX_DISPATCH_FILE_CHUNK);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_FILE_END)==HOP_RX_DISPATCH_FILE_END);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_FILE_ACK)==HOP_RX_DISPATCH_FILE_ACK);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_XFER_ABORT)==HOP_RX_DISPATCH_ABORT);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_XFER_DONE)==HOP_RX_DISPATCH_DONE);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_XFER_DONE_ACK)==HOP_RX_DISPATCH_DONE_ACK);
    assert(hop_xfer_rx_dispatch_classify(HOP_MSG_XFER_HELLO)==HOP_RX_DISPATCH_UNKNOWN);
    assert(hop_xfer_rx_dispatch_classify(255)==HOP_RX_DISPATCH_UNKNOWN);
    return 0;
}
''',['src/core/xfer_rx_core.c','src/core/xfer_validate.c','src/core/protocol.c','src/core/crc32.c','src/core/session.c'],threads=True)

    run('rx_batch_state',r'''
#include "xfer_rx_core.h"
#include <assert.h>
int main(void) {
    hop_xfer_rx_batch_state s;
    hop_xfer_rx_batch_state_init(&s);
    assert(hop_xfer_rx_batch_state_begin(&s,7));
    assert(hop_xfer_rx_batch_state_matches(&s,7));
    assert(!hop_xfer_rx_batch_state_begin(&s,8));
    assert(!hop_xfer_rx_batch_state_end(&s,8));
    assert(hop_xfer_rx_batch_state_end(&s,7));
    assert(!s.active && !s.batch && s.generation==1);
    assert(hop_xfer_rx_batch_state_begin(&s,7));
    assert(s.generation==2);
    hop_xfer_rx_batch_state_reset(&s);
    assert(!s.active && !s.batch && s.generation==2);
    return 0;
}
''',['src/core/xfer_rx_core.c','src/core/xfer_validate.c','src/core/protocol.c','src/core/crc32.c','src/core/session.c'],threads=True)

    # The native hosts share one modular CUI page tree and model (independent
    # translation units under src/ui/*.c, zero .inc concatenation).
    ui_dir = ROOT/'src/ui'
    expected_ui_units = [
        'hopdesk_ui.c', 'ui_common.c', 'ui_page_overview.c', 'ui_page_device.c',
        'ui_page_transfer.c', 'ui_settings_state.c', 'ui_settings_general.c',
        'ui_settings_display.c', 'ui_settings_maintenance.c',
    ]
    for unit in expected_ui_units:
        assert (ui_dir/unit).is_file(), f'Missing modular UI unit: {unit}'
    assert not list(ui_dir.glob('*.inc')), 'src/ui must use independent .c units, not .inc includes'
    ui = '\n'.join((ui_dir/unit).read_text(encoding='utf-8') for unit in expected_ui_units)
    ui_internal = (ui_dir/'ui_internal.h').read_text(encoding='utf-8')
    assert 'extern hopdesk_ui_state g_ui;' in ui_internal
    assert 'find "$ROOT/src/ui" -type f -name \'*.c\'' in (ROOT/'scripts/build-mac.sh').read_text(encoding='utf-8')
    assert "Join-Path $root 'src/ui'" in (ROOT/'scripts/build-win.ps1').read_text(encoding='utf-8')
    ui_header=(ROOT/'src/ui/hopdesk_ui.h').read_text(encoding='utf-8')
    mac_ui=(ROOT/'src/mac/main_ui.m').read_text(encoding='utf-8')
    win_ui=(ROOT/'src/win/main_ui.c').read_text(encoding='utf-8')
    win_split=(ROOT/'src/win/split_ui.c').read_text(encoding='utf-8')
    win_entry=(ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    mac_tray=(ROOT/'src/mac/statusbar.m').read_text(encoding='utf-8')
    win_tray=(ROOT/'src/win/ui.c').read_text(encoding='utf-8')
    migration=(ROOT/'docs/CUI_UI_MIGRATION.md').read_text(encoding='utf-8')

    # Validate locale tables and codegen parity (zero external dependencies).
    subprocess.run([sys.executable, str(ROOT/'scripts/gen-i18n.py'), '--check'], cwd=ROOT, check=True)
    zh_locale=(ROOT/'locales/zh-CN.lang').read_text(encoding='utf-8')
    en_locale=(ROOT/'locales/en.lang').read_text(encoding='utf-8')

    assert 'HOPDESK_UI_OVERVIEW = 0' in ui_header
    assert 'HOPDESK_UI_DEVICE' in ui_header and 'HOPDESK_UI_TRANSFER' in ui_header
    assert 'HOPDESK_UI_SETTINGS' in ui_header and 'HOPDESK_UI_PAGE_COUNT' in ui_header
    for key in ['T(NAV_OVERVIEW)', 'T(NAV_DEVICE)', 'T(NAV_TRANSFER)', 'T(NAV_SETTINGS)']:
        assert key in ui
    for entry in ['nav.overview=概览', 'nav.device=设备', 'nav.transfer=传输', 'nav.settings=设置']:
        assert entry in zh_locale
    for entry in ['nav.overview=Overview', 'nav.device=Devices', 'nav.transfer=Transfers', 'nav.settings=Settings']:
        assert entry in en_locale
    assert 'cui_nav_item_ex' in ui and 'ui_draw_overview(ui)' in ui
    assert 'ui_draw_device(ui)' in ui and 'ui_draw_transfer(ui)' in ui and 'ui_draw_settings(ui)' in ui
    # Hover help cards replace inline prose clutter and live language switcher is wired on both hosts.
    assert 'cui_hover_card_begin' in ui and 'ui_draw_help_hint' in ui and 'ui_draw_heading_with_help' in ui
    assert 'void (*apply_lang)(int ui_lang, int persist);' in ui_header
    assert 'g_ui.ops->apply_lang(' in ui and 'CUI_ICON_GLOBE' in ui
    assert 'IPC_LANG' in win_split and 'win_split_set_lang' in win_ui
    assert 'detect_win_system_lang' in win_ui and 'hop_i18n_get_config_lang' in win_ui
    assert 'windows.h' not in (ROOT/'src/core/i18n.c').read_text(encoding='utf-8')
    assert 'CAP_INPUT_MOUSE_LOCAL_KBD_PEER' in ui and 'CAP_INPUT_MOUSE_PEER_KBD_LOCAL' in ui
    assert 'detect_mac_system_lang' in mac_ui and 'hop_i18n_set_lang' in mac_ui

    # UI data stays bounded: live task/history summaries are capped and file
    # details are read in pages rather than materializing the 8192-entry ledger.
    assert '#define HOPDESK_UI_TASK_CAP 32' in ui_header
    assert '#define HOPDESK_UI_HISTORY_CAP 24' in ui_header
    assert '#define HOPDESK_UI_FILE_PAGE 24' in ui_header
    assert 'hop_xfer_task_snapshot tasks[HOPDESK_UI_TASK_CAP]' in ui_header
    assert 'hop_xfer_task_history_record history[HOPDESK_UI_HISTORY_CAP]' in ui_header
    assert 'hop_xfer_file_status files[HOPDESK_UI_FILE_PAGE]' in ui_header
    assert 'task_snapshot_valid' in ui_header and 'history_snapshot_valid' in ui_header
    assert 'file_revision' in ui_header and 'file_offset' in ui_header
    assert 'task_revision != state.task_revision' in mac_ui
    assert 'history_revision != state.history_revision' in mac_ui
    assert 'task_revision != model->task_revision' in win_split
    assert 'history_revision != model->history_revision' in win_split
    assert 'split_ui_get_files(selected->direction, selected->transfer_id' in mac_ui
    assert 'HOPDESK_UI_FILE_PAGE' in mac_ui and 'file_revision' in mac_ui
    assert 'xfer_get_files_page(selected->direction, selected->transfer_id' in win_split
    assert 'HOPDESK_UI_FILE_PAGE' in win_split and 'file_revision' in win_split
    assert 'int xfer_get_files_page(' in (ROOT/'src/win/xfer.c').read_text(encoding='utf-8')
    assert 'hop_xfer_tracking_files_page' in (ROOT/'src/core/xfer_tracking.c').read_text(encoding='utf-8')
    assert 'hop_xfer_task_list_revisioned' in (ROOT/'src/core/xfer_task.c').read_text(encoding='utf-8')
    assert 'cui_request_wakeup(ui, next_refresh_interval())' in ui
    assert 'return 0.5f;' in ui and 'return 2.0f;' in ui
    assert 's_force_refresh' not in ui

    # Shared task controls remain connected to the native transfer services.
    assert 'g_ui.ops->cancel_task(g_ui.cancel_confirm_task)' in ui
    assert 'g_ui.cancel_confirm_task' in ui and 'T(TRANSFER_BTN_CONFIRM_CANCEL)' in ui
    assert 'g_ui.ops->retry_file(g_ui.model.file_batch, g_ui.selected_file)' in ui
    assert 'T(TRANSFER_BTN_CANCEL)' in ui and 'T(TRANSFER_BTN_RETRY)' in ui
    assert 'T(TRANSFER_BTN_PREV)' in ui and 'T(TRANSFER_BTN_NEXT)' in ui and 'T(TRANSFER_CARD_HISTORY)' in ui
    assert 'transfer.btn.confirm_cancel=确认取消' in zh_locale
    assert 'transfer.btn.prev=上一页' in zh_locale and 'transfer.btn.next=下一页' in zh_locale
    assert 'transfer.card.history=历史记录' in zh_locale

    # Manual disconnect pauses reconnect/listening until explicitly resumed on both platforms.
    assert 'int manually_disconnected;' in ui_header and 'void (*disconnect)(void);' in ui_header
    assert 'g_ui.ops->disconnect()' in ui and 'T(BTN_DISCONNECT)' in ui and 'T(BTN_RESUME_CONNECT)' in ui
    assert 'btn.disconnect=断开连接' in zh_locale and 'btn.resume_connect=恢复连接' in zh_locale
    assert 'status.disconnected_manual=已手动断开' in zh_locale
    assert 'IPC_DISCONNECT' in win_split and 'net_server_set_disconnected' in win_split
    assert 'win_split_disconnect' in win_ui
    assert 'SPLIT_IPC_DISCONNECT' in (ROOT/'src/mac/split_ipc.h').read_text(encoding='utf-8')
    assert 'net_set_disconnected' in (ROOT/'src/mac/split_agent.m').read_text(encoding='utf-8')
    assert 'split_ui_disconnect' in mac_ui and 'split_ui_is_disconnected' in mac_ui

    # Peer-equal capability model: no server/client wording in UI/locales, independent mouse/keyboard providers.
    assert 'HOP_INPUT_MOUSE' in ui and 'HOP_INPUT_KEYBOARD' in ui
    assert 'T(INPUT_SWITCH_MOUSE)' in ui and 'T(INPUT_SWITCH_KBD)' in ui and 'T(CAP_OWNER_PEER)' in ui
    assert 'connect.mode.server=等待对端连接（本机监听）' in zh_locale
    assert 'connect.mode.client=主动连接对端（填写地址）' in zh_locale
    assert '服务器' not in ui and '客户端' not in ui
    assert '服务器' not in zh_locale and '客户端' not in zh_locale
    assert 'IPC_INPUT_MODE' in win_split and 'win_split_set_input_mode' in win_ui
    assert 'SPLIT_IPC_INPUT_MODE_SET' in (ROOT/'src/mac/split_ipc.h').read_text(encoding='utf-8')
    assert 'SPLIT_IPC_INPUT_MODE_SET' in (ROOT/'src/mac/split_agent.m').read_text(encoding='utf-8')
    assert 'split_ui_set_input_mode' in mac_ui and 'split_ui_get_capabilities' in mac_ui

    # Dedicated Audio settings tab exposes a mutually-exclusive 3-way direction
    # selector with immediate hot-apply and peer capability sync on both platforms.
    assert 'HOP_AUDIO_SEND' in ui and 'HOP_AUDIO_PLAY' in ui
    assert 'T(SETTINGS_TAB_AUDIO)' in ui and 'T(AUDIO_DIR_SEND)' in ui and 'T(AUDIO_DIR_PLAY)' in ui
    assert 'audio.dir.send=发送到对端' in zh_locale and 'audio.dir.play=本机播放对端' in zh_locale
    assert 'IPC_AUDIO_MODE' in win_split and 'win_split_set_audio_mode' in win_ui
    assert 'SPLIT_IPC_AUDIO_MODE_SET' in (ROOT/'src/mac/split_agent.m').read_text(encoding='utf-8')
    assert 'split_ui_set_audio_mode' in mac_ui
    assert 'hop_audio_reconcile' in (ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    assert 'hop_audio_reconcile' in (ROOT/'src/mac/net_client_protocol.inc').read_text(encoding='utf-8')
    # Cross-platform HopDesk stream volume (0-200%) and synced receiver system volume (0-100%).
    assert 'HOP_MSG_AUDIO_VOLUME' in (ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    assert 'HOP_MSG_AUDIO_VOLUME' in (ROOT/'src/mac/net_client_protocol.inc').read_text(encoding='utf-8')
    assert 'hop_native_sys_volume_get' in (ROOT/'src/win/audio.c').read_text(encoding='utf-8')
    assert 'hop_native_sys_volume_get' in (ROOT/'src/mac/audio.m').read_text(encoding='utf-8')
    assert 'hop_audio_scale_pcm' in (ROOT/'src/platform/audio_link.c').read_text(encoding='utf-8')
    assert 'g_ui.ops->set_audio_volume' in ui and 'g_ui.ops->set_sys_volume' in ui
    # Cross-platform autostart switch and system permission actions.
    win_sys = (ROOT/'src/win/system_integration.c').read_text(encoding='utf-8')
    mac_sys = (ROOT/'src/mac/system_integration.m').read_text(encoding='utf-8')
    assert 'T(AUTOSTART_SWITCH)' in ui and 'g_ui.ops->set_autostart' in ui and 'g_ui.ops->permission_action' in ui
    assert 'autostart.switch=开机自动启动 HopDesk' in zh_locale
    assert 'IPC_AUTOSTART' in win_split and 'IPC_PERM_ACTION' in win_split
    assert 'win_autostart_set_enabled' in win_sys and 'win_permission_action' in win_sys
    assert 'mac_autostart_set_enabled' in mac_sys and 'mac_permission_action' in mac_sys
    assert 'SMAppService' in mac_sys and 'com.hopdesk.login-agent.plist' in mac_sys
    assert 'mac_permission_reset' in mac_sys and 'HOPDESK_UI_PERM_RESTART_AGENT' in mac_sys
    assert 'com.hopdesk.login-agent.plist' in (ROOT/'scripts/build-mac.sh').read_text(encoding='utf-8')
    assert 'ServiceManagement' in (ROOT/'scripts/build-mac.sh').read_text(encoding='utf-8')
    mac_cap = (ROOT/'src/mac/capture.c').read_text(encoding='utf-8')
    assert 'mac_capture_active' in mac_cap and 'mac_capture_needs_restart' in mac_cap and 'capture_retry' in mac_cap
    assert 'split_ui_save_config' in mac_ui and 'SPLIT_IPC_CONFIG_SAVE' in (ROOT/'src/mac/split_ipc.h').read_text(encoding='utf-8')
    assert 'win_apply_hot_config' in win_split and 'hop_audio_set_mode' in (ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    assert 'hop_config_validate' in ui and 'hop_config_validate' in win_split
    assert 'hop_cli_run' in (ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    assert 'hop_cli_run' in (ROOT/'src/mac/main.c').read_text(encoding='utf-8')
    assert 'WIN_CTRL_PIPE_NAME' in win_split and 'SPLIT_IPC_CONFIG_RELOAD' in (ROOT/'src/mac/split_ipc.h').read_text(encoding='utf-8')
    assert 'mac_request_accessibility_permission' in mac_ui
    assert 'win_ui_display_action' in win_split
    assert 'win_ui_display_action' in (ROOT/'src/win/win_main.c').read_text(encoding='utf-8')

    # Native tray/status integrations remain platform-specific, while both
    # hosts create and tear down the same CUI application.
    assert 'cui_app_run(&desc, draw_frame, NULL)' in mac_ui
    assert 'cui_app_run(&desc, draw_frame, NULL)' in win_ui
    assert 'NSApplicationActivationPolicy previousPolicy' in mac_ui
    assert '[NSApp setActivationPolicy:previousPolicy]' in mac_ui
    assert 'memset(model->tasks, 0, sizeof(model->tasks))' in mac_ui
    assert 'model->task_snapshot_valid = 0' in mac_ui
    assert 'hopdesk_ui_init(ui)' in mac_ui and 'hopdesk_ui_init(ui)' in win_ui
    assert 'hopdesk_ui_shutdown()' in mac_ui and 'hopdesk_ui_shutdown()' in win_ui
    assert 'CUI_RENDERER_GPU' in mac_ui and 'CUI_RENDERER_SOFTWARE' in win_ui
    assert 'CUI_RENDERER_GPU' in win_ui and 'select_renderer()' in win_ui
    assert 'if (split_agent_is_active()) open_main_window();' in mac_tray
    assert 'else main_ui_show_page(2);' in mac_tray
    mac_main=(ROOT/'src/mac/main.c').read_text(encoding='utf-8')
    mac_split_ui=(ROOT/'src/mac/split_ui.m').read_text(encoding='utf-8')
    assert 'if (ui) return split_ui_run(start_agent);' in mac_main
    assert 'if (!split_agent_start())' in mac_main and 'split_agent_run();' in mac_main
    assert 'else app_run();' not in mac_main
    assert '[app run];' not in mac_split_ui
    assert 'if (split_agent_is_active()) return;' in mac_ui
    assert 'while (s_save_pending)' in mac_ui
    assert 'if (split) return;' not in mac_tray
    assert 'win_split_agent_open(HOPDESK_UI_TRANSFER);' in win_tray
    assert 'win_split_agent_open(HOPDESK_UI_OVERVIEW);' in win_tray
    assert 'main_ui_show_page(' not in win_tray
    assert win_entry.index('win_split_client_init(') < win_entry.index('CreateMutexW(')
    assert 'win_split_agent_start(g_app.hwnd)' in win_entry
    assert 'win_split_agent_stop();' in win_entry
    assert 'WM_APP_SPLIT_REQUEST' in win_entry and 'win_split_agent_dispatch();' in win_entry
    assert 'L"--agent"' in win_entry and 'L"HOPDESK_UPDATE_READY"' in win_entry
    assert 'PostMessageW(g_app.hwnd, WM_COMMAND, 1090, 0);' in win_entry
    assert 'PostMessageW(existing, WM_COMMAND, 1090, 0);' in win_entry
    assert 'split_agent_set_open_on_launch(!silent_agent);' in mac_main
    assert '"--agent"' in mac_main and '"HOPDESK_UPDATE_READY"' in mac_main
    assert "'--agent'" in (ROOT/'scripts/supervise-windows.ps1').read_text(encoding='utf-8')
    assert 'PIPE_REJECT_REMOTE_CLIENTS' in win_split
    assert 'GetNamedPipeClientProcessId' in win_split and 'GetNamedPipeServerProcessId' in win_split
    assert 'JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE' in win_split
    assert 'if (!win_split_client_active()) return;' in win_ui
    assert 'win_split_snapshot(model' in win_ui and 'win_split_save(&s_save_config)' in win_ui
    assert 'hop_config_save_atomic' not in win_ui and 'xfer_cancel_task(' not in win_ui
    assert 'xfer_retry_file(' not in win_ui and 'hop_audio_set_mode(' not in win_ui
    assert 'NSStatusItem' in mac_tray and 'Shell_NotifyIconW' in win_tray
    assert 'HOP_XFER_FILE_LIMIT' not in mac_tray
    assert 'xfer_get_files(' not in mac_tray
    assert 'statusbar_show_transfers_legacy' not in mac_tray

    # Font mappings are owned by each host and released after the CUI app dies.
    assert 'cui_font (*load_cjk_font)(cui_ctx *ui)' in ui_header
    assert 'void (*release_cjk_font)(void)' in ui_header
    assert 'g_ui.ops->load_cjk_font(ui)' in ui
    assert 'g_ui.ops->release_cjk_font()' in ui
    assert 'cui_font_load_memory(ui' in mac_ui and 'cui_font_load_memory(ui' in win_ui

    assert 'third_party/cui' in (ROOT/'.gitmodules').read_text(encoding='utf-8')
    assert 'f9597a30d3bba4f7ef3e0f918e31c28bdcd4d2a3' in migration
    assert 'destroys the CUI app' in migration
    assert 'at most 32 live task summaries' in migration
    assert '24 rows at a time' in migration

    # Mac edge entry must keep tracking drag events before sharing starts.
    capture=(ROOT/'src/mac/capture.c').read_text(encoding='utf-8')
    mac_main=(ROOT/'src/mac/main.c').read_text(encoding='utf-8')
    assert 'mac_capture_init();' in mac_main
    assert 'if(g_mac.cfg.role==HOP_ROLE_SERVER)mac_capture_init();' not in mac_main
    assert 'CGEventMaskBit(kCGEventKeyDown)|CGEventMaskBit(kCGEventKeyUp)' in capture
    assert 's_input_mode = g_mac.cfg.input_mode & HOP_INPUT_MODES;' in extract(capture,'mac_capture_init')
    edge_helper=extract(capture,'is_edge_motion_event')
    assert 'is_edge_motion_event(type)' in extract(capture,'capture_event')
    edge_preamble=r'''
#include <assert.h>
#include <stdio.h>
typedef int CGEventType;
enum {kCGEventMouseMoved=1,kCGEventLeftMouseDragged=2,kCGEventRightMouseDragged=3,
      kCGEventOtherMouseDragged=4,kCGEventLeftMouseDown=5};
'''
    edge_main=r'''
int main(void){
    assert(is_edge_motion_event(kCGEventMouseMoved));
    assert(is_edge_motion_event(kCGEventLeftMouseDragged));
    assert(is_edge_motion_event(kCGEventRightMouseDragged));
    assert(is_edge_motion_event(kCGEventOtherMouseDragged));
    assert(!is_edge_motion_event(kCGEventLeftMouseDown));
    puts("PASS: macOS edge entry includes held-button drag events");return 0;
}
'''
    run('mac_edge_motion',edge_preamble+edge_helper+edge_main)

    # Windows server queues ENTER before transferring held keys/buttons, and
    # leaves local input untouched if ENTER could not be queued.
    mouse=(ROOT/'src/win/mouse_capture.c').read_text(encoding='utf-8')
    handoff_preamble=r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
#include "mouse_click.h"
typedef uint8_t BYTE;typedef uint32_t DWORD;typedef struct {int x,y;} POINT;
typedef struct {int server_edge,edge_margin_px,switch_cooldown_ms,screen_w,screen_h;unsigned input_mode;} cfg_t;
typedef struct {cfg_t cfg;int peer_w,peer_h,state;void *net;} app_t;
static app_t g_app;
enum {HOP_EDGE_LEFT=0,HOP_EDGE_RIGHT=1,HOP_EDGE_TOP=2,HOP_EDGE_BOTTOM=3,
      HOP_LINK_LOCAL=1,HOP_LINK_SHARING=2,HOP_BTN_LEFT=0,HOP_BTN_RIGHT=2,
      HOP_INPUT_MOUSE=1,HOP_INPUT_KEYBOARD=2,
      HOP_MSG_MOUSE_BUTTON=11,HOP_MSG_MOUSE_ENTER=14,HOP_MSG_KEY_DOWN=20,
      VK_LBUTTON=0x01,VK_RBUTTON=0x02,VK_MBUTTON=0x04};
enum {SM_CYVIRTUALSCREEN=1,SM_CXVIRTUALSCREEN=2,SM_CYSCREEN=3,SM_CXSCREEN=4};
static int s_sharing,s_have_last,s_physical_buttons[3],s_buttons[3],event_count,fail_enter,local_releases;
static uint8_t async_vk_down[256];
static short GetAsyncKeyState(int vk){return (vk>=0&&vk<256&&async_vk_down[vk])?(short)0x8000:0;}
static hop_mouse_click_tracker s_click_trackers[3];
static BYTE s_button_click_count[3];
static POINT s_anchor,s_last;static DWORD s_cooldown_until;static uint8_t events[16];
static int net_server_send(void *net,uint8_t type,const void *p,uint32_t len){
    (void)net;(void)p;(void)len;events[event_count++]=type;
    return !(fail_enter&&type==HOP_MSG_MOUSE_ENTER);
}
static void hop_put_be16(uint8_t *p,uint16_t v){p[0]=(uint8_t)(v>>8);p[1]=(uint8_t)v;}
static int edge_boundary(int *edge_x,int *is_left){*edge_x=0;*is_left=1;return 1;}
static int GetSystemMetrics(int what){return (what==SM_CYVIRTUALSCREEN||what==SM_CYSCREEN)?1080:1920;}
static DWORD GetTickCount(void){return 100;}
static void kbd_begin_sharing(void){uint8_t p[2]={0};net_server_send(g_app.net,HOP_MSG_KEY_DOWN,p,2);}
static void inject_local_button(int b,int down){(void)b;if(!down)local_releases++;}
static int SetCursorPos(int x,int y){(void)x;(void)y;return 1;}
static void ui_refresh(app_t *app){(void)app;}
#define hop_log(...) ((void)0)
'''
    handoff_main=r'''
int main(void){
    POINT trigger={0,540};
    memset(&g_app,0,sizeof(g_app));g_app.cfg.server_edge=HOP_EDGE_LEFT;
    g_app.cfg.edge_margin_px=40;g_app.cfg.switch_cooldown_ms=300;
    g_app.cfg.screen_w=1920;g_app.cfg.screen_h=1080;g_app.cfg.input_mode=HOP_INPUT_MOUSE|HOP_INPUT_KEYBOARD;
    g_app.peer_w=1440;g_app.peer_h=900;
    g_app.state=HOP_LINK_LOCAL;s_physical_buttons[HOP_BTN_LEFT]=1;s_physical_buttons[HOP_BTN_RIGHT]=1;
    async_vk_down[VK_LBUTTON]=1;async_vk_down[VK_RBUTTON]=0; /* stale right-button cache must be dropped */
    enter_sharing(trigger);
    assert(event_count==3 && events[0]==HOP_MSG_MOUSE_ENTER &&
           events[1]==HOP_MSG_KEY_DOWN && events[2]==HOP_MSG_MOUSE_BUTTON);
    assert(s_sharing && g_app.state==HOP_LINK_SHARING && local_releases==1 && !s_physical_buttons[HOP_BTN_RIGHT]);

    memset(&g_app,0,sizeof(g_app));g_app.cfg.server_edge=HOP_EDGE_LEFT;
    g_app.cfg.edge_margin_px=40;g_app.cfg.screen_w=1920;g_app.cfg.screen_h=1080;
    g_app.cfg.input_mode=HOP_INPUT_MOUSE|HOP_INPUT_KEYBOARD;
    g_app.peer_w=1440;g_app.peer_h=900;g_app.state=HOP_LINK_LOCAL;
    memset(s_physical_buttons,0,sizeof(s_physical_buttons));s_physical_buttons[0]=1;
    s_sharing=0;s_have_last=0;event_count=0;local_releases=0;fail_enter=1;
    enter_sharing(trigger);
    assert(event_count==1 && events[0]==HOP_MSG_MOUSE_ENTER);
    assert(!s_sharing && g_app.state==HOP_LINK_LOCAL && local_releases==0);
    puts("PASS: Windows ENTER ordering and failed-handoff rollback");return 0;
}
'''
    run('win_handoff_order',handoff_preamble+extract(mouse,'send_enter')+'\n'+
        extract(mouse,'send_button')+'\n'+extract(mouse,'enter_sharing')+handoff_main)

    # Both platform clients clear remote key/button state on server return.
    win_inject=(ROOT/'src/win/inject.c').read_text(encoding='utf-8')
    win_leave_preamble=r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <assert.h>
typedef uint8_t BYTE;typedef uint16_t WORD;typedef uint32_t DWORD;typedef int32_t LONG;
typedef struct {int role,client_edge,edge_margin_px,mouse_scale_pct,wheel_scale_pct,wheel_invert;unsigned input_mode;} cfg_t;
typedef struct {cfg_t cfg;int peer_w,peer_h,state;unsigned peer_input_mode;void *net;} app_t;
static app_t g_app;static BYTE held[256],buttons[3],paste_suppressed[256],key_release_pending[256],button_release_pending[3];static double px,py,over;static int sharing,clip_request_result,injected_key_events,fail_key_up;
static int released_keys,released_buttons,refreshes;
enum {HOP_ROLE_CLIENT=1,HOP_EDGE_TOP=2,HOP_LINK_LOCAL=1,HOP_LINK_SHARING=2,
 HOP_INPUT_MOUSE=1,HOP_INPUT_KEYBOARD=2,
 HOP_KEY_NONE=0xffff,HOP_MSG_EDGE_LEAVE=13,HOP_MSG_MOUSE_ENTER=14,HOP_MSG_MOUSE_MOVE=10,
 HOP_MSG_MOUSE_BUTTON=11,HOP_MSG_MOUSE_WHEEL=12,HOP_MSG_KEY_DOWN=20,HOP_MSG_KEY_UP=21,
 SM_CXSCREEN=1,SM_CYSCREEN=2,MOUSEEVENTF_HWHEEL=4,MOUSEEVENTF_WHEEL=8,
 VK_LCONTROL=0xA2,VK_RCONTROL=0xA3,VK_LWIN=0x5B,VK_RWIN=0x5C};
static int key(WORD vk,int down){injected_key_events++;if(!down&&fail_key_up)return 0;held[vk]=(BYTE)down;if(!down)released_keys++;return 1;}
static int button(int b,int down){buttons[b]=(BYTE)down;if(!down)released_buttons++;return 1;}
static int mouse(DWORD flags,LONG dx,LONG dy,DWORD data){(void)flags;(void)dx;(void)dy;(void)data;return 1;}
static void enter(int along){(void)along;sharing=1;}
static double edge_margin(double w,double h){(void)w;(void)h;return 40;}
static int GetSystemMetrics(int what){return what==SM_CYSCREEN?1080:1920;}
static int SetCursorPos(int x,int y){(void)x;(void)y;return 1;}
static uint16_t hop_get_be16(const uint8_t *p){return (uint16_t)(((uint16_t)p[0]<<8)|p[1]);}
static WORD hop_mac_to_vk(uint16_t keycode){return keycode==0x09?'V':(keycode==0x3B?VK_LCONTROL:65);}
static int clip_request_remote_paste(void){return clip_request_result;}
static int net_server_send(void *net,uint8_t type,const void *p,uint32_t len){(void)net;(void)type;(void)p;(void)len;return 1;}
static void ui_refresh(app_t *app){(void)app;refreshes++;}
'''
    win_leave_main=r'''
int main(void){
    g_app.cfg.role=HOP_ROLE_CLIENT;g_app.state=HOP_LINK_SHARING;
    sharing=1;held[65]=1;buttons[0]=1;
    win_inject_message(HOP_MSG_EDGE_LEAVE,NULL,0);
    assert(!sharing && !held[65] && !buttons[0]);
    assert(g_app.state==HOP_LINK_LOCAL && released_keys==1 && released_buttons==1 && refreshes==1);
    /* A remote file Offer consumes the first Ctrl+V and releases the modifier;
       the physical key-up frames must not leak to the foreground application. */
    sharing=1;held[VK_LCONTROL]=1;clip_request_result=1;injected_key_events=0;
    uint8_t paste_key[2]={0,0x09};
    win_inject_message(HOP_MSG_KEY_DOWN,paste_key,sizeof(paste_key));
    assert(!held[VK_LCONTROL] && paste_suppressed['V'] && paste_suppressed[VK_LCONTROL]);
    win_inject_message(HOP_MSG_KEY_UP,paste_key,sizeof(paste_key));
    uint8_t ctrl_key[2]={0,0x3B};
    win_inject_message(HOP_MSG_KEY_UP,ctrl_key,sizeof(ctrl_key));
    assert(!paste_suppressed['V'] && !paste_suppressed[VK_LCONTROL]);
    assert(injected_key_events==1);
    sharing=1;held[VK_LCONTROL]=1;fail_key_up=1;
    win_inject_message(HOP_MSG_KEY_UP,ctrl_key,sizeof(ctrl_key));
    assert(held[VK_LCONTROL] && key_release_pending[VK_LCONTROL]);
    fail_key_up=0;win_inject_retry_pending();
    assert(!held[VK_LCONTROL] && !key_release_pending[VK_LCONTROL]);
    held[VK_LCONTROL]=1;fail_key_up=1;
    win_inject_reset();
    assert(held[VK_LCONTROL] && key_release_pending[VK_LCONTROL]);
    fail_key_up=0;win_inject_retry_pending();
    assert(!held[VK_LCONTROL] && !key_release_pending[VK_LCONTROL]);
    puts("PASS: Windows client releases stuck input, consumes lazy-paste, and retries failed key-up");return 0;
}
'''
    run('win_client_server_return',win_leave_preamble+
        extract(win_inject,'win_inject_reset')+'\n'+extract(win_inject,'win_inject_retry_pending')+'\n'+extract(win_inject,'win_inject_message')+win_leave_main)
    win_main=(ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    assert 'win_inject_retry_pending();' in extract(win_main,'wnd_proc')

    # Server return must follow all remote release frames.
    mac_return=extract(capture,'mac_capture_return')
    assert mac_return.index('send_key(k, 0)') < mac_return.index('net_send(HOP_MSG_EDGE_LEAVE, NULL, 0)')
    assert mac_return.index('send_button(b, 0,') < mac_return.index('net_send(HOP_MSG_EDGE_LEAVE, NULL, 0)')
    win_return=extract(mouse,'enter_local')
    assert win_return.index('kbd_end_sharing()') < win_return.index('net_server_send(g_app.net, HOP_MSG_EDGE_LEAVE, NULL, 0)')
    assert win_return.index('send_button(i, 0,') < win_return.index('net_server_send(g_app.net, HOP_MSG_EDGE_LEAVE, NULL, 0)')


    clip=(ROOT/'src/win/clipboard.c').read_text(encoding='utf-8')+'\n'+(ROOT/'src/win/clipboard_offer.inc').read_text(encoding='utf-8')+'\n'+(ROOT/'src/win/clipboard_paste.inc').read_text(encoding='utf-8')
    clip_preamble=r'''
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <assert.h>
#include "xfer_clipboard_txn.h"
typedef void *HGLOBAL;typedef unsigned UINT;typedef int HWND;typedef unsigned DWORD;
#define IDT_CLIP_RETRY 1
#define CF_HDROP 15
#define hop_log(...) ((void)0)
static struct {HWND hwnd;} g_app={1};
static HGLOBAL s_pending_global;
static UINT s_pending_format;
static DWORD s_pending_sequence,s_remote_sequence,s_last_sequence;
static uint32_t s_queued_paste_request;
static int s_offer_lock; static hop_clipboard_txn s_clip_txn;
#define s_clip_stopping (s_clip_txn.stopping)
static void lock_acquire(int *lock){assert(!*lock);*lock=1;}
static void lock_release(int *lock){assert(*lock);*lock=0;}
#define AcquireSRWLockExclusive(lock) lock_acquire(lock)
#define AcquireSRWLockShared(lock) lock_acquire(lock)
#define ReleaseSRWLockExclusive(lock) lock_release(lock)
#define ReleaseSRWLockShared(lock) lock_release(lock)
static int can_open,fail_set,freed,paste_notices;
static void ui_notify_paste_ready(void){paste_notices++;}
static HGLOBAL clipboard;static DWORD sequence=1;
static int apply_global_expected(UINT,HGLOBAL,DWORD,int,uint32_t);
static int open_retry(HWND h){(void)h;return can_open;}
static int EmptyClipboard(void){clipboard=NULL;sequence++;return 1;}
static HGLOBAL SetClipboardData(UINT f,HGLOBAL h){(void)f;if(fail_set)return NULL;clipboard=h;sequence++;return h;}
static void CloseClipboard(void){}
static DWORD GetClipboardSequenceNumber(void){return sequence;}
static void GlobalFree(HGLOBAL h){(void)h;freed++;}
static void SetTimer(HWND h,int i,int t,void*p){(void)h;(void)i;(void)t;(void)p;}
static void KillTimer(HWND h,int i){(void)h;(void)i;}
'''
    clip_main=r'''
#define VALUE(n) ((void*)(uintptr_t)(n))
static uint32_t stage_paste(DWORD version) {
    uint32_t id=0,origin=0; uint64_t generation=0,expected=0;
    assert(hop_clipboard_remote_offer(&s_clip_txn,11,22,version+10,NULL));
    assert(hop_clipboard_begin_paste(&s_clip_txn,version,version,0x80000000u,&id,&origin,&generation,&expected)==1);
    assert(hop_clipboard_complete_paste(&s_clip_txn,id,version,1,NULL));
    return id;
}
int main(void){
    can_open=0;apply_global(1,VALUE(101));
    can_open=1;assert(apply_global(1,VALUE(202)));
    clip_retry_pending();assert(clipboard==VALUE(202) && !s_pending_global && freed==1);
    can_open=0;apply_global(1,VALUE(303));
    clipboard=VALUE(404);sequence++;can_open=1;
    clip_retry_pending();assert(clipboard==VALUE(404) && !s_pending_global);
    fail_set=1;apply_global(1,VALUE(505));assert(s_pending_global==VALUE(505));
    assert(s_remote_sequence==sequence && s_last_sequence==sequence);
    clip_retry_pending();assert(s_pending_global==VALUE(505));
    assert(s_remote_sequence==sequence && s_last_sequence==sequence);
    fail_set=0;clip_retry_pending();assert(clipboard==VALUE(505) && !s_pending_global);
    /* Completed cross-device paste must not notify until a busy clipboard is
     * successfully written; a subsequent user clipboard change cancels it. */
    can_open=0;DWORD expected=sequence;
    uint32_t old_id=stage_paste(expected);
    clip_on_paste_message(VALUE(606),old_id);
    assert(s_pending_global==VALUE(606) && paste_notices==0);
    can_open=1;clip_retry_pending();
    assert(clipboard==VALUE(606) && !s_pending_global && paste_notices==1);
    expected=sequence;uint32_t current_id=stage_paste(expected);
    clip_on_paste_message(VALUE(707),current_id);
    assert(clipboard==VALUE(707) && paste_notices==2);
    can_open=0;expected=sequence;uint32_t queued_id=stage_paste(expected);
    clip_on_paste_message(VALUE(808),queued_id);
    assert(s_pending_global==VALUE(808));clipboard=VALUE(909);sequence++;
    can_open=1;clip_retry_pending();
    assert(clipboard==VALUE(909) && !s_pending_global && paste_notices==2);
    /* B replaces A's queued paste. Replacing it must cancel A while retaining
     * B's staged transaction and payload. */
    can_open=0;expected=sequence;uint32_t a_id=stage_paste(expected);
    clip_on_paste_message(VALUE(1001),a_id);
    assert(s_pending_global==VALUE(1001));
    hop_clipboard_txn_cancel_pending_paste(&s_clip_txn,a_id);
    uint32_t b_id=stage_paste(sequence);
    can_open=1;clip_on_paste_message(VALUE(1002),b_id);
    assert(clipboard==VALUE(1002) && !s_pending_global);
    assert(!hop_clipboard_txn_get_staged_paste(&s_clip_txn,a_id,NULL));
    assert(!hop_clipboard_txn_get_staged_paste(&s_clip_txn,b_id,NULL));
    /* An ordinary clipboard write also replaces and cancels a queued paste. */
    can_open=0;expected=sequence;uint32_t replaced_id=stage_paste(expected);
    clip_on_paste_message(VALUE(1101),replaced_id);
    assert(s_pending_global==VALUE(1101));
    can_open=1;assert(apply_global(1,VALUE(1102)));
    assert(clipboard==VALUE(1102) && !s_pending_global);
    assert(!hop_clipboard_txn_get_staged_paste(&s_clip_txn,replaced_id,NULL));
    /* A matching staged request whose native clipboard changed before the
     * first message arrives must be canceled and its payload freed. */
    expected=sequence;uint32_t stale_id=stage_paste(expected);
    sequence++;
    int before_free=freed;
    clip_on_paste_message(VALUE(1201),stale_id);
    assert(freed==before_free+1 && !s_pending_global);
    assert(!hop_clipboard_txn_get_staged_paste(&s_clip_txn,stale_id,NULL));
    /* A delayed A completion must not replace a same-version B already queued
     * after A was superseded. */
    can_open=0;expected=sequence;uint32_t late_a=stage_paste(expected);
    hop_clipboard_txn_cancel_pending_paste(&s_clip_txn,late_a);
    uint32_t queued_b=stage_paste(expected);
    clip_on_paste_message(VALUE(1302),queued_b);
    assert(s_pending_global==VALUE(1302));
    before_free=freed;
    clip_on_paste_message(VALUE(1301),late_a);
    assert(freed==before_free+1 && s_pending_global==VALUE(1302));
    assert(hop_clipboard_txn_get_staged_paste(&s_clip_txn,queued_b,NULL));
    puts("PASS: production Windows retry waits for clipboard, notifies only on successful paste apply and preserves newer content");return 0;
}
'''
    run('clipboard',clip_preamble+'\n'.join(extract(clip,n) for n in ['discard_pending','schedule_clip_retry','clip_staged_request_matches','clip_cancel_staged_if_match','discard_pending_replacing','apply_global_expected','apply_global','clip_retry_pending','clip_on_paste_message'])+clip_main,['src/core/xfer_clipboard_txn.c'])
    # A cross-device paste batch must never fall through to the ordinary clipboard writer.
    for platform in ['win','mac']:
        rx=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        receive=rx
        assert 'hop_xfer_rx_dispatch_message(type, gate.body, gate.body_length,' in receive
        assert '&hop_xfer_rx_default_dispatch_handlers, &s_rx' in receive
        assert 'xfer_rx_protocol_adapter' not in receive
        assert receive.count('static hop_xfer_rx_done_receipt s_done_receipt;') == 1
        if platform=='win':
            assert 'clip_complete_remote_paste(batch, (const wchar_t *const *)top_paths, top_count, 1)' in rx
            assert 'clip_complete_remote_paste(batch, NULL, 0, 0)' in rx
            clip=(ROOT/'src/win/clipboard.c').read_text(encoding='utf-8')+'\n'+(ROOT/'src/win/clipboard_offer.inc').read_text(encoding='utf-8')+'\n'+(ROOT/'src/win/clipboard_paste.inc').read_text(encoding='utf-8')
            assert 'GetClipboardSequenceNumber()!=expected' in clip
            paste_message=extract(clip,'clip_on_paste_message')
            assert 'SendInput(' not in paste_message
            assert re.sub(r'\s+', '', 'apply_global_expected(CF_HDROP,h,(DWORD)expected,1,request_id)') in re.sub(r'\s+', '', paste_message)
        else:
            assert 'clipboard_complete_remote_paste(batch, (const char *const *)top_paths, top_count, 1)' in rx
            assert 'clipboard_complete_remote_paste(batch, NULL, 0, 0)' in rx
            clip=(ROOT/'src/mac/clipboard.m').read_text(encoding='utf-8')+'\n'+(ROOT/'src/mac/clipboard_offer.inc').read_text(encoding='utf-8')+'\n'+(ROOT/'src/mac/clipboard_paste.inc').read_text(encoding='utf-8')
            assert '[pb changeCount] != expected_count' in clip
            apply_objects=extract(clip,'apply_objects_retry')
            assert 'inject_paste_shortcut()' not in apply_objects
            assert 'statusbar_notify_paste_ready()' in apply_objects

        core_handlers=(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        begin=extract(core_handlers,'hop_xfer_rx_handle_file_begin')
        end=extract(core_handlers,'hop_xfer_rx_handle_file_end')
        assert 'if (rx->batch_state.active && hop_xfer_task_cancel_requested(rx->task.id))' in begin
        assert 'if (!hop_xfer_task_set_kind(&rx->task, HOP_TASK_KIND_FILES)' in begin
        assert 'hop_xfer_rx_file_state_prepare_entry(&rx->file_state, id, size,' in begin
        begin_reserve=begin.index('hop_xfer_rx_entry_reservations_reserve(')
        begin_commit=begin.index('rx->cur_path = (hop_xfer_rx_path_char *)candidate')
        assert begin_reserve < begin_commit
        for side_effect in ['rx->services.reset_file_error(', 'rx->services.remove_top_path(', 'rx->services.status_add_received_file(', 'rx->services.prepare_file_path(']:
            assert begin.index(side_effect) > begin_reserve
        assert 'rx->services.open_file(' in begin
        assert 'hop_xfer_rx_file_state_evaluate_end' in end
        assert 'rx->services.close_file(' in end and 'rx->services.send_file_ack(' in end
        assert 'rx->services.remove_file(' in end and 'rx->services.is_top_level_path(' in end
        assert 'hop_xfer_rx_default_dispatch_handlers' in core_handlers
        # RX storage/accounting lives in the production writer implementation,
        # not in Receiver protocol code. Windows has completed this extraction;
        # macOS is intentionally checked against its current adapter until parity lands.
        if platform == 'win':
            writer=(ROOT/'src/win/xfer_writer_queue.c').read_text(encoding='utf-8')
            assert 'hop_xfer_buffer_pool_acquire_locked(' in writer and '&queue->pool' in writer
            assert 'hop_xfer_buffer_pool_release_locked(&queue->pool' in writer
            assert 'hop_xfer_rx_queue_can_push(&queue->accounting' in writer
            assert 'hop_xfer_rx_queue_reserve(&queue->accounting' in writer
            assert 'hop_xfer_rx_queue_commit_reserved(&queue->accounting)' in writer
            assert 'hop_xfer_rx_queue_drained(&queue->accounting)' in writer
            assert 'hop_xfer_buffer_pool_acquire_locked' not in rx
            assert 'static int wq_worker_take' not in rx
            assert 'hop_writer_queue_enqueue_write' in rx
        else:
            writer=(ROOT/'src/mac/xfer_writer_queue.c').read_text(encoding='utf-8')
            assert 'hop_xfer_buffer_pool_acquire_locked(' in writer and '&queue->pool' in writer
            assert 'hop_xfer_buffer_pool_release_locked(&queue->pool' in writer
            assert 'hop_xfer_rx_queue_can_push(&queue->accounting' in writer
            assert 'hop_xfer_rx_queue_reserve(&queue->accounting' in writer
            assert 'hop_xfer_rx_queue_commit_reserved(&queue->accounting)' in writer
            assert 'hop_xfer_rx_queue_drained(&queue->accounting)' in writer
            assert 'hop_xfer_buffer_pool_acquire_locked' not in rx
            assert 'static int wq_worker_take' not in rx
            assert 'hop_writer_queue_enqueue_write' in rx
        assert 'rx_buffer_slot' not in rx and 'wq_pool_acquire_locked' not in rx
        assert 'queue->callbacks.task_cancelled' in writer
        assert 'if (!cancelled) run_command(queue, command);' in writer
    shared_rx_handlers=(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
    file_state_tests=(ROOT/'tests/xfer_rx_core_tests.c').read_text(encoding='utf-8')
    assert 'hop_xfer_rx_file_state_prepare_entry' in file_state_tests
    assert 'hop_xfer_rx_file_state_evaluate_end' in file_state_tests
    assert 'HOP_RX_FILE_END_INCOMPLETE' in file_state_tests
    assert 'HOP_FILE_ACK_BADPATH' in file_state_tests
    assert 'if (rx->batch_state.active && hop_xfer_task_cancel_requested(rx->task.id))' in shared_rx_handlers
    assert 'if (!hop_xfer_task_set_kind(&rx->task,HOP_TASK_KIND_IMAGE) || hop_xfer_task_cancel_requested(rx->task.id))' in shared_rx_handlers
    assert 'if (!hop_xfer_decode_image_begin(p, len, &msg))' in shared_rx_handlers
    assert 'if (!rx->batch_state.active) return; /* late data after termination */' in shared_rx_handlers
    assert 'if (hop_xfer_task_cancel_requested(rx->task.id))' in shared_rx_handlers
    assert 'if (!hop_xfer_decode_image_begin(p, len, &msg))' in shared_rx_handlers
    assert 'if (!rx->batch_state.active) return; /* late data after termination */' in shared_rx_handlers
    assert 'if (hop_xfer_task_cancel_requested(rx->task.id))' in shared_rx_handlers
    clip=(ROOT/'src/mac/clipboard.m').read_text(encoding='utf-8')
    win_clip=(ROOT/'src/win/clipboard.c').read_text(encoding='utf-8')
    assert 'send_image_data_async(imageType, cc, previous_change)' in clip
    assert 'budget_deferred = 1' in clip
    assert 's_last_change = previous_change' in clip
    assert 'image budget released; same clipboard version will be retried' in clip
    async_image=extract(clip,'send_image_data_async')
    assert async_image.count('return finished?0:-1;') == 2
    assert 'return cleanup_ok?0:-1;' in async_image
    assert 'int task_finished=image_work_task_finish(owner, success);' in async_image
    assert 'if (budget_deferred && task_finished)' in async_image
    assert 'int scheduled=send_image_data_async(imageType, cc, previous_change);' in clip
    assert 'if (scheduled==0)' in clip
    # Intrinsically oversized decoded images are permanent failures, while
    # contention for a feasible allocation remains retryable.
    image_send=extract(clip,'send_image')
    assert image_send.index('hop_xfer_budget_image_conversion_fits(') < image_send.index('budget_deferred = 1')
    assert 'statusbar_notify_image_limit()' in image_send
    win_worker=extract(win_clip,'image_worker')
    win_dib=extract(win_clip,'send_dib')
    win_admission=extract(win_clip,'image_snapshot_prepare')
    assert 'hop_xfer_budget_image_conversion_fits((uint64_t)bytes,0,&budget.limits)' in win_admission
    assert 'snapshot_ready=0;' in win_worker
    assert 'if (result != -1 && image_snapshot_should_copy(snapshot_ready))' in win_worker
    assert win_worker.index('snapshot_ready=0;') < win_worker.index('if (result != -1 && image_snapshot_should_copy(snapshot_ready))')
    assert 'return retryable?0:-1' in win_dib
    assert 'if(prepared!=1){result=prepared;snapshot_ready=0;}' in win_worker
    assert win_worker.index('image_work_task_finish(image_task_owner, result > 0)') < win_worker.index('image_worker_should_retry(result,task_finished,')
    assert 'image_worker_should_retry(result,task_finished,' in win_worker
    image_limits_preamble=r'''
#include "xfer_budget.h"
#include <assert.h>
#include <stdio.h>
'''
    image_limits_main=r'''
int main(void){
    hop_xfer_budget_limits limits={0};limits.max_image_bytes=100;limits.max_image_temp_bytes=80;
    assert(hop_xfer_budget_image_conversion_fits(20,60,&limits));
    assert(!hop_xfer_budget_image_conversion_fits(20,61,&limits));
    limits.max_image_temp_bytes=200;
    assert(hop_xfer_budget_image_conversion_fits(20,80,&limits));
    assert(!hop_xfer_budget_image_conversion_fits(20,81,&limits));
    assert(!hop_xfer_budget_image_conversion_fits(UINT64_MAX,1,&limits));
    assert(!hop_xfer_budget_image_conversion_fits(1,1,NULL));
    puts("PASS: shared image budget classifier separates permanent oversize from temporary contention");return 0;
}
'''
    run('image_budget_permanent',image_limits_preamble+image_limits_main,['src/core/xfer_budget.c'],threads=True)

    win_image_preamble=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "xfer_task.h"
#include "xfer_budget.h"
typedef struct clip_image_task_owner { struct clip_image_task_owner *next; hop_xfer_task task; } clip_image_task_owner;
static volatile int s_image_task_seq;
static clip_image_task_owner *s_pending_image_tasks;
uint64_t hop_wallclock_ms(void){return 1;}
#define InterlockedIncrement(p) (++(*(p)))
#define hop_log(...) ((void)0)
'''
    win_image_main=r'''
int main(void){
    hop_xfer_budget_snapshot limits;hop_xfer_budget_get_snapshot(&limits);
    hop_xfer_budget_limits configured=limits.limits;
    configured.max_jobs=2;configured.max_image_bytes=64;configured.max_single_image_bytes=64;configured.max_image_temp_bytes=64;
    assert(hop_xfer_budget_set_limits_for_test(&configured));
    hop_xfer_reservation_handle pressure={0};
    assert(hop_xfer_budget_reservation_init(&pressure,9001));
    assert(hop_xfer_budget_reserve_job(&pressure));
    assert(hop_xfer_budget_reserve_image_temp(&pressure,64));
    clip_image_task_owner *owner=NULL;
    int first=image_snapshot_prepare(32,&owner);
    assert(first==0 && owner); /* retryable input pressure, no snapshot allocation */
    assert(!image_snapshot_should_copy(first));
    assert(image_work_task_finish(owner,0)); /* release Task/job/temp before retry */
    hop_xfer_budget_snapshot after_release;hop_xfer_budget_get_snapshot(&after_release);
    assert(after_release.jobs==1 && after_release.image_temp_bytes==64);
    assert(hop_xfer_budget_release_image_temp(&pressure,64));
    assert(hop_xfer_budget_release(&pressure));
    hop_xfer_budget_get_snapshot(&after_release);assert(after_release.jobs==0 && after_release.image_temp_bytes==0);
    int same_sequence=123;
    int second=image_snapshot_prepare(32,&owner);
    assert(second==1 && owner && same_sequence==123);
    assert(image_snapshot_should_copy(second));
    assert(image_work_task_finish(owner,0));
    int permanent=image_snapshot_prepare(65,&owner);
    assert(permanent==-1 && !owner && !image_snapshot_should_copy(permanent));
    assert(!image_worker_should_retry(permanent,1,1,0));
    assert(image_worker_should_retry(0,1,1,0));
    assert(image_worker_should_retry(-1,1,0,0));
    assert(!image_worker_should_retry(1,1,1,0));
    assert(!image_worker_should_retry(0,1,1,1));
    assert(!s_pending_image_tasks);
    puts("PASS: production Windows image admission defers without allocation, releases before same-version retry, and rejects permanent oversize");return 0;
}
'''
    win_image_helpers='\n'.join(extract(win_clip,name) for name in ['image_work_task_begin','image_work_task_finish_attempt','image_work_task_finish','image_snapshot_prepare','image_snapshot_should_copy','image_worker_should_retry'])
    run('win_image_snapshot_admission',win_image_preamble+win_image_helpers+win_image_main,
        ['src/core/xfer_task.c','src/core/xfer_budget.c'],threads=True)

    for platform in ['win','mac']:
        common=r'''
#include "hop.h"
#include "xfer_rx_core.h"
#include "xfer_tracking.h"
#include "xfer_budget.h"
#include "xfer_task.h"
#include <assert.h>
#include <wchar.h>
#include <string.h>
#include <stdlib.h>
static void hop_xfer_rx_terminate_batch(void *context,uint32_t batch,uint8_t reason,int notify_peer){(void)context;(void)batch;(void)reason;(void)notify_peer;}
#define hop_log(...) ((void)0)
#define HOP_MSG_XFER_DONE 54
#define RX_CLOSE 1
uint64_t hop_wallclock_ms(void){return 1700000000000ull;}
#define AcquireSRWLockExclusive(p) ((void)(p))
#define ReleaseSRWLockExclusive(p) ((void)(p))
#define pthread_mutex_lock(p) ((void)(p))
#define pthread_mutex_unlock(p) ((void)(p))
typedef int SOCKET;
typedef struct {uint32_t batch;int is_image,ok,n;} xf_job;
typedef xf_job xfer_job;
static xf_job j={10,1,1,1};
static int applied;static uint8_t wire[20];
static hop_xfer_tracking s_receive_status;
static xfer_rx_context s_rx;
static int send_small(int fd,uint8_t type,const uint8_t*p,uint32_t n,uint32_t batch){(void)batch;(void)fd;(void)type;assert(n==20);memcpy(wire,p,n);return 1;}
static int fixture_send_done(int fd,uint32_t batch,uint32_t ok,uint32_t total){uint8_t payload[20];hop_put_be32(payload,batch);hop_put_be32(payload+4,ok);hop_put_be32(payload+8,total);hop_put_be64(payload+12,0);return send_small(fd,HOP_MSG_XFER_DONE,payload,sizeof(payload),batch);}
static void wq_drain(void){}
static void status_file_phase(int d,uint32_t b,int i,int p,uint32_t a){assert(d==HOP_XFER_DIR_RECEIVE);hop_xfer_tracking_phase(&s_receive_status,b,i,p,a);}
static void status_end(int d,uint32_t b,int p,const char*s){assert(d==HOP_XFER_DIR_RECEIVE);hop_xfer_tracking_end(&s_receive_status,b,p,s);}
static void apply_image(const uint8_t*p,int w,int h,int stride){(void)p;(void)w;(void)h;(void)stride;applied++;}
static void apply_paths(const void*p,int n){(void)p;(void)n;}
static void fixture_close_file(void *context){(void)context;wq_drain();}
static void fixture_status_end(void *context,uint32_t batch,int phase,const char *detail){(void)context;status_end(HOP_XFER_DIR_RECEIVE,batch,phase,detail);}
static void fixture_status_file_phase(void *context,uint32_t batch,int index,int phase,uint32_t attempts){(void)context;status_file_phase(HOP_XFER_DIR_RECEIVE,batch,index,phase,attempts);}
static void fixture_status_total(void *context,uint32_t total){(void)context;(void)total;}
static void clip_complete_remote_paste(uint32_t batch,const wchar_t *const *paths,int n,int success);
static void clipboard_complete_remote_paste(uint32_t batch,const char *const *paths,int n,int success);
static void fixture_finish_clipboard(void *context,uint32_t batch,const void *image_data,uint32_t width,uint32_t height,uint32_t stride,int image_valid,const void *const *paths,int count,int allow_publish){
    (void)context;
    if(allow_publish && image_valid && image_data){apply_image((const uint8_t *)image_data,(int)width,(int)height,(int)stride);return;}
    if(allow_publish && count>0){
        if(batch&HOP_XFER_PASTE_BATCH_FLAG){
#ifdef FIXTURE_WINDOWS
            clip_complete_remote_paste(batch,(const wchar_t *const *)paths,count,1);
#else
            clipboard_complete_remote_paste(batch,(const char *const *)paths,count,1);
#endif
        } else apply_paths(paths,count);
    } else if(batch&HOP_XFER_PASTE_BATCH_FLAG){
#ifdef FIXTURE_WINDOWS
        clip_complete_remote_paste(batch,NULL,0,0);
#else
        clipboard_complete_remote_paste(batch,NULL,0,0);
#endif
    }
}
static int paste_success_calls,paste_failure_calls;
static void clip_complete_remote_paste(uint32_t batch,const wchar_t *const *paths,int n,int success);
static void clipboard_complete_remote_paste(uint32_t batch,const char *const *paths,int n,int success);
static void clip_complete_remote_paste(uint32_t batch,const wchar_t *const *paths,int n,int success){
    (void)batch;(void)paths;(void)n;
    if(success)paste_success_calls++;else paste_failure_calls++;
}
static void clipboard_complete_remote_paste(uint32_t batch,const char *const *paths,int n,int success){
    (void)batch;(void)paths;(void)n;
    if(success)paste_success_calls++;else paste_failure_calls++;
}
#define clip_apply_remote_image apply_image
#define clipboard_apply_image apply_image
#define clip_apply_remote_paths apply_paths
#define clipboard_apply_paths apply_paths
'''
        main=r'''
int main(void){
    s_rx.services.close_file=fixture_close_file;
    s_rx.services.finish_clipboard=fixture_finish_clipboard;
    s_rx.services.status_end=fixture_status_end;
    s_rx.services.status_file_phase=fixture_status_file_phase;
    s_rx.services.status_set_files_total=fixture_status_total;
    /* Both platform callbacks are linked in each host compiler's fixture. */
    (void)&clip_complete_remote_paste;
    (void)&clipboard_complete_remote_paste;
    assert(fixture_send_done(0,10,1,1));
    assert(hop_get_be32(wire+4)==1 && hop_get_be32(wire+8)==1);
    uint8_t *pixel=(uint8_t*)malloc(4);assert(pixel);memset(pixel,0,4);
    assert(hop_xfer_task_init(&s_rx.task,0,0,j.batch));
    assert(hop_xfer_task_reserve_job(&s_rx.task));
    assert(hop_xfer_task_set_state(&s_rx.task,HOP_XFER_TASK_ACTIVE));
    assert(hop_xfer_rx_batch_state_begin(&s_rx.batch_state,j.batch));hop_xfer_rx_file_state_begin(&s_rx.file_state,1);hop_xfer_rx_file_state_set_kind(&s_rx.file_state,1,0);
    s_rx.image_buffer.data=pixel;s_rx.image_buffer.capacity=4;assert(hop_xfer_rx_image_state_begin(&s_rx.image_state,1,1,4,4));s_rx.image_state.received=4;s_rx.image_state.capacity=4;
    hop_xfer_tracking_begin(&s_receive_status,j.batch,HOP_XFER_DIR_RECEIVE,0,0,"Image",HOP_XFER_RECEIVING);
    hop_xfer_tracking_file(&s_receive_status,j.batch,1,"Image",4,0,HOP_XFER_FILE_RECEIVING);
    hop_xfer_rx_finish_batch(&s_rx,j.batch,hop_get_be32(wire+4),hop_get_be32(wire+8));
    assert(applied==1 && !s_receive_status.status.active && s_receive_status.status.phase==HOP_XFER_COMPLETED);
    assert(s_receive_status.status.files_done==1);
    hop_xfer_rx_finish_batch(&s_rx,j.batch,1,1);assert(applied==1);
    assert(hop_xfer_task_init(&s_rx.task,0,0,11));
    assert(hop_xfer_task_reserve_job(&s_rx.task));
    assert(hop_xfer_task_set_state(&s_rx.task,HOP_XFER_TASK_ACTIVE));
    assert(hop_xfer_rx_batch_state_begin(&s_rx.batch_state,11));hop_xfer_rx_file_state_begin(&s_rx.file_state,1);hop_xfer_rx_file_state_set_kind(&s_rx.file_state,1,0);assert(hop_xfer_rx_image_state_begin(&s_rx.image_state,1,1,4,4));s_rx.image_state.received=3;s_rx.image_state.capacity=4;
    hop_xfer_tracking_begin(&s_receive_status,11,HOP_XFER_DIR_RECEIVE,1,4,"Image",HOP_XFER_RECEIVING);
    hop_xfer_rx_finish_batch(&s_rx,11,1,1);assert(applied==1 && s_receive_status.status.phase==HOP_XFER_FAILED);

    /* Requested file paste must use the validated callback, not generic paths. */
#ifdef FIXTURE_WINDOWS
    const wchar_t one_path[]=L"received.txt";
#else
    const char one_path[]="received.txt";
#endif
    s_rx.tops=malloc(sizeof(*s_rx.tops));assert(s_rx.tops);
    s_rx.tops[0]=malloc(sizeof(one_path));assert(s_rx.tops[0]);memcpy(s_rx.tops[0],one_path,sizeof(one_path));s_rx.ntop=1;
    uint32_t paste_batch=HOP_XFER_PASTE_BATCH_FLAG|12u;
    assert(hop_xfer_task_init(&s_rx.task,0,0,paste_batch));
    assert(hop_xfer_task_reserve_job(&s_rx.task));
    assert(hop_xfer_task_set_state(&s_rx.task,HOP_XFER_TASK_ACTIVE));
    assert(hop_xfer_rx_batch_state_begin(&s_rx.batch_state,paste_batch));hop_xfer_rx_file_state_begin(&s_rx.file_state,1);hop_xfer_rx_file_state_set_kind(&s_rx.file_state,0,0);
    hop_xfer_tracking_begin(&s_receive_status,paste_batch,HOP_XFER_DIR_RECEIVE,1,0,"File",HOP_XFER_RECEIVING);
    hop_xfer_rx_finish_batch(&s_rx,paste_batch,1,1);
    assert(paste_success_calls==1 && paste_failure_calls==0);

    paste_batch=HOP_XFER_PASTE_BATCH_FLAG|13u;
    assert(hop_xfer_task_init(&s_rx.task,0,0,paste_batch));
    assert(hop_xfer_task_reserve_job(&s_rx.task));
    assert(hop_xfer_task_set_state(&s_rx.task,HOP_XFER_TASK_ACTIVE));
    assert(hop_xfer_rx_batch_state_begin(&s_rx.batch_state,paste_batch));hop_xfer_rx_file_state_begin(&s_rx.file_state,1);hop_xfer_rx_file_state_set_kind(&s_rx.file_state,0,0);s_rx.tops=malloc(sizeof(*s_rx.tops));assert(s_rx.tops);s_rx.tops[0]=malloc(sizeof(one_path));assert(s_rx.tops[0]);memcpy(s_rx.tops[0],one_path,sizeof(one_path));s_rx.ntop=1;
    hop_xfer_tracking_begin(&s_receive_status,paste_batch,HOP_XFER_DIR_RECEIVE,1,0,"File",HOP_XFER_RECEIVING);
    hop_xfer_rx_finish_batch(&s_rx,paste_batch,0,1);
    assert(paste_success_calls==1 && paste_failure_calls==1);
    puts("PASS: production IMAGE DONE and validated file-paste completion paths");return 0;
}
'''
        if platform=='win': common='#define FIXTURE_WINDOWS 1\n'+common
        sender_source=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        core_finish_source=(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        run('image_'+platform,common+'\n'+extract(core_finish_source,'hop_xfer_rx_reset_batch_state')+'\n'+extract(core_finish_source,'rx_release_terminal_resources')+'\n'+extract(core_finish_source,'hop_xfer_rx_finish_batch')+main,['src/core/protocol.c','src/core/xfer_budget.c','src/core/xfer_task.c','src/core/xfer_tracking.c','src/core/xfer_rx_core.c','src/core/xfer_validate.c','src/core/crc32.c','src/core/session.c'],threads=True)
    # Run the actual per-platform state wrappers, not only a reimplemented model.
    for platform in ['win','mac']:
        source=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        preamble=r'''
#include "hop.h"
#include "xfer_tracking.h"
#include <assert.h>
#include <stdlib.h>
#include <time.h>
#include <stdio.h>
#include <string.h>
#define AcquireSRWLockExclusive(p) ((void)(p))
#define ReleaseSRWLockExclusive(p) ((void)(p))
#define pthread_mutex_lock(p) ((void)(p))
#define pthread_mutex_unlock(p) ((void)(p))
static int s_status_lock, saves;
static uint64_t s_status_revision;
static uint64_t s_test_monotonic_ms=1000;
uint64_t hop_monotonic_ms(void){return ++s_test_monotonic_ms;}
uint64_t hop_wallclock_ms(void){return 1700000000000ull+s_test_monotonic_ms;}
static hop_xfer_tracking s_send_status,s_receive_status;
static void **s_retry_paths;static int s_retry_path_count;
static hop_xfer_history_entry s_history[HOP_XFER_HISTORY_LIMIT];static int s_history_count;
static void history_save(void){saves++;}
void hop_log(hop_log_level lvl,const char *fmt,...){(void)lvl;(void)fmt;}
'''
        main=r'''
int main(void){
    status_begin(1,HOP_XFER_DIR_SEND,1,100,"out",HOP_XFER_SENDING);
    status_begin(1,HOP_XFER_DIR_RECEIVE,0,0,"in",HOP_XFER_RECEIVING);
    status_add_received_file(1,1,"in",4,0);
    status_chunk_timed(HOP_XFER_DIR_RECEIVE,1,1,0,4,0,2,0,3);
    assert(s_receive_status.stage_ns[HOP_XFER_TIME_CRC]==2);
    assert(s_receive_status.stage_ns[HOP_XFER_TIME_RECEIVE]==3);
    assert(s_receive_status.status.bytes_done==4 && s_receive_status.status.bytes_total==4);
    assert(s_send_status.status.active && s_send_status.status.bytes_done==0);
    status_end(HOP_XFER_DIR_SEND,1,HOP_XFER_FAILED,"retries exhausted");
    assert(s_receive_status.status.active && s_history[0].direction==HOP_XFER_DIR_SEND);
    status_end(HOP_XFER_DIR_SEND,1,HOP_XFER_FAILED,"duplicate");assert(saves==1);
    status_file_phase(HOP_XFER_DIR_RECEIVE,1,0,HOP_XFER_FILE_COMPLETED,1);
    status_end(HOP_XFER_DIR_RECEIVE,1,HOP_XFER_COMPLETED,"done");assert(saves==2);
    assert(s_history[0].direction==HOP_XFER_DIR_RECEIVE && s_history[0].files_done==1);
    puts("PASS: production per-direction state wrappers and exactly-once history");return 0;
}
'''
        names=['status_for','retry_paths_clear','status_begin','status_chunk_timed','status_file_phase','status_end','status_add_received_file']
        run('wrappers_'+platform,preamble+'\n'.join(extract(source,n) for n in names)+main,['src/core/xfer_tracking.c'])

    if os.name!='nt':
        source=(ROOT/'src/mac/xfer.c').read_text(encoding='utf-8')
        preamble=r'''
#include <stdio.h>
#include <stdint.h>
#include <string.h>
#include <pthread.h>
#include <unistd.h>
#include <limits.h>
#include <assert.h>
#include <time.h>
#include "xfer_status.h"
static pthread_mutex_t s_status_lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_mutex_t s_history_io_lock=PTHREAD_MUTEX_INITIALIZER;
static hop_xfer_history_entry s_history[HOP_XFER_HISTORY_LIMIT];static int s_history_count;
typedef struct {char magic[8];uint32_t version,record_size,count;} hop_history_disk_header;
static char s_history_path[PATH_MAX]="history.bin";
static int history_prepare_path(void){return 1;}
static pthread_mutex_t gate=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t cond=PTHREAD_COND_INITIALIZER;
static int opened,resume_writer,second_started,second_done;
static _Thread_local int slow_writer;
static FILE* test_open(const char*p,const char*m){
    FILE*f=fopen(p,m);
    if(slow_writer){pthread_mutex_lock(&gate);opened=1;pthread_cond_broadcast(&cond);
        while(!resume_writer)pthread_cond_wait(&cond,&gate);
        pthread_mutex_unlock(&gate);}
    return f;
}
'''
        code=extract(source,'history_save').replace('fopen(temp,"wb")','test_open(temp,"wb")')
        main=r'''
static void* first(void*p){(void)p;slow_writer=1;history_save();return NULL;}
static void* second(void*p){(void)p;pthread_mutex_lock(&gate);second_started=1;pthread_cond_broadcast(&cond);pthread_mutex_unlock(&gate);
    history_save();pthread_mutex_lock(&gate);second_done=1;pthread_mutex_unlock(&gate);return NULL;}
int main(void){
    s_history_count=1;s_history[0].batch=1;
    pthread_t a,b;assert(pthread_create(&a,NULL,first,NULL)==0);
    pthread_mutex_lock(&gate);while(!opened)pthread_cond_wait(&cond,&gate);pthread_mutex_unlock(&gate);
    pthread_mutex_lock(&s_status_lock);s_history_count=2;s_history[1].batch=2;pthread_mutex_unlock(&s_status_lock);
    assert(pthread_create(&b,NULL,second,NULL)==0);
    pthread_mutex_lock(&gate);while(!second_started)pthread_cond_wait(&cond,&gate);pthread_mutex_unlock(&gate);
    struct timespec pause={0,100000000L};nanosleep(&pause,NULL);
    pthread_mutex_lock(&gate);assert(!second_done);resume_writer=1;pthread_cond_broadcast(&cond);pthread_mutex_unlock(&gate);
    pthread_join(a,NULL);pthread_join(b,NULL);
    hop_history_disk_header h;FILE*f=fopen(s_history_path,"rb");assert(f);assert(fread(&h,sizeof(h),1,f)==1);fclose(f);
    assert(h.count==2);assert(access("history.bin.tmp",F_OK)!=0);
    puts("PASS: concurrent production history saves serialize snapshot through rename");return 0;
}
'''
        run('history',preamble+code+main,threads=True)

    for platform in ['win','mac']:
        transport=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        worker=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        submission=(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        assert '#include "xfer_sender_internal.h"' in transport
        assert 'xfer_sender_protocol.inc' not in transport
        assert 'xfer_sender_worker.inc' not in transport
        assert 'xfer_submit.inc' not in transport
        assert '#include "xfer_sender_internal.h"' in worker
        assert '#include "xfer_sender_internal.h"' in submission
        worker_adapter=(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        assert 'send_thread' not in (ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        assert 'send_thread' in worker_adapter and 'hop_xfer_sender_worker_run(&worker)' in worker_adapter
        worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        scheduler=worker_core
        assert 'hop_xfer_sender_queue_take_cancelled' in scheduler and 'hop_xfer_sender_queue_take_head' in scheduler
        assert 'hop_xfer_sender_scheduler_wait_next' in worker_core
        assert 'hop_xfer_sender_worker_run' in worker
        assert 'hop_xfer_sender_scheduler_wait_next' not in worker
        assert 'queue_unlink' not in worker
        protocol=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        rate_core=(ROOT/'src/core/xfer_rate.c').read_text(encoding='utf-8')
        rate_header=(ROOT/'src/core/xfer_rate.h').read_text(encoding='utf-8')
        assert 'hop_xfer_rate_init_from_config' in rate_core and 'hop_xfer_rate_queue_pressure_permille' in rate_core
        assert 'rate_init_from_config' not in protocol and 'rate_queue_pressure_permille' not in protocol
        assert 'XFER_RATE_MIN_MIB' not in (ROOT/f'src/{platform}/xfer_sender_internal.h').read_text(encoding='utf-8')
        assert 'HOP_XFER_RATE_MIB_BYTES' in rate_header
        engine_adapter=(ROOT/'src/core/xfer_sender_engine_adapter.c').read_text(encoding='utf-8')
        ack_wait_core=engine_adapter
        chunk_core=(ROOT/'src/core/xfer_sender_context.c').read_text(encoding='utf-8')
        assert 'adapter_send_entry' in engine_adapter and 'adapter_wait_ack' in engine_adapter
        assert 'hop_xfer_sender_engine_adapter_run(&ops)' in protocol
        assert 'hop_xfer_sender_engine_adapter_run_commit(&ops)' in protocol and 'run_job' in protocol
        assert 'hop_xfer_sender_ack_wait(' in ack_wait_core and 'hop_xfer_sender_ack_wait(' in engine_adapter
        assert 'hop_xfer_sender_send_chunk(' in chunk_core and 'hop_xfer_sender_send_chunk(&ops' in protocol
        assert 'rate_feedback' in protocol and 'rate_feedback' in engine_adapter
        assert 'xfer_submit_paths_impl' in submission and 'xfer_submit_image_impl' in submission

        scanner=(ROOT/f'src/{platform}/xfer_scanner.c').read_text(encoding='utf-8')
        scanner_header=(ROOT/f'src/{platform}/xfer_scanner.h').read_text(encoding='utf-8')
        assert 'hop_xfer_scan_paths' in scanner and 'walk_into' in scanner and 'elist_push' in scanner
        assert 'services->reserve_entry' in scanner and 'services->is_cancelled' in scanner
        assert 'services->watchdog_begin' in scanner and 'services->watchdog_end' in scanner
        assert 'hop_xfer_task_' not in scanner and 'hop_watchdog_' not in scanner and 'hop_log(' not in scanner
        assert 'hop_xfer_scan_error' in scanner_header and 'HOP_XFER_SCAN_OUT_OF_MEMORY' in scanner_header
        assert 'hop_xfer_scan_paths(&l, paths, n, &scan_services)' in submission
        assert 'hop_xfer_task task;' in submission and 'hop_xfer_task_dispose(&task)' in submission
        assert 'HOP_XFER_SCAN_MAX_ENTRIES' in scanner_header
        if platform=='win':
            assert 'FILE_ATTRIBUTE_REPARSE_POINT' in scanner and 'FindFirstFileW' in scanner
        else:
            assert 'S_ISLNK' in scanner and 'lstat(' in scanner and 'S_ISREG' in scanner and 'read_error' in scanner and 'errno = 0' in scanner
        assert 'walk_into' not in transport and 'elist_push' not in transport
        assert 'hop_xfer_scan_paths(&l, paths, n, &scan_services)' in submission

    # Exact production case bodies + lifecycle helpers; only OS I/O is doubled.
    for platform in ['win','mac']:
        sender=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        receiver=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        assert 's_ack' not in receiver
        receiver+='\n'+(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        context_header=(ROOT/'src/core/xfer_rx_core.h').read_text(encoding='utf-8')
        assert 'typedef struct xfer_rx_context' in context_header
        state_contract='#include "xfer_rx_core.h"\n#include "xfer_rx_message_handlers.h"\nstatic xfer_rx_context s_rx;\nstatic void rx_release_terminal_resources(xfer_rx_context *rx, int close_writer, int discard_staging);'
        dispatch_names=[]
        dispatch_handlers='\n'.join(extract(receiver,name) for name in ['rx_reserve_entry_budget','rx_ack_deliver_file','rx_ack_deliver_done','rx_now_ns','hop_xfer_rx_bind_session'])+'\n'+'\n'.join(extract(receiver,name) for name in ['hop_xfer_rx_handle_file_begin','hop_xfer_rx_handle_image_begin','hop_xfer_rx_handle_file_chunk','hop_xfer_rx_handle_file_end','hop_xfer_rx_dispatch_file_ack_message','hop_xfer_rx_handle_abort','hop_xfer_rx_handle_done','hop_xfer_rx_dispatch_done_ack_message'])
        dispatch_handlers+='\nstatic const hop_xfer_rx_dispatch_handlers s_rx_dispatch_handlers = { hop_xfer_rx_handle_file_begin, hop_xfer_rx_handle_image_begin, hop_xfer_rx_handle_file_chunk, hop_xfer_rx_handle_file_end, hop_xfer_rx_dispatch_file_ack_message, hop_xfer_rx_handle_abort, hop_xfer_rx_handle_done, hop_xfer_rx_dispatch_done_ack_message };\n'
        fixture=(ROOT/'tests/receive_abort_fixture.c.in').read_text(encoding='utf-8')
        values={
            'RX_STATE':state_contract,
            'WIRE_SEND':extract(sender,'send_abort_msg' if platform=='win' else 'send_abort'),
            'STATUS_FUNCTIONS':'\n'.join(extract(sender,n) for n in ['status_for','retry_paths_clear','status_begin','status_end']),
            'CLEAR_STATE':extract(receiver,'hop_xfer_rx_reset_batch_state'),
            'TERMINATE':extract(receiver,'rx_release_terminal_resources')+'\n'+extract(receiver,'hop_xfer_rx_terminate_batch'),
            'BEGIN_BATCH':extract(receiver,'hop_xfer_rx_begin_batch'),
            'FINISH_BATCH':extract(receiver,'hop_xfer_rx_finish_batch'),
            'RX_SERVICE_CALLBACKS':'\n'.join([
                'static void fixture_send_abort(void *context,uint32_t batch,uint8_t reason){(void)context;trace_abort(ABORT_SEND);\n#ifdef FIXTURE_WINDOWS\nsend_abort_msg(s_x.client,batch,reason,HOP_ABORT_TO_SENDER);\n#else\nsend_abort(batch,reason);\n#endif\n}',
                'static int fixture_add_top_path(void *context,const void *path){(void)context;(void)path;return 1;}',
                'static void fixture_remove_top_path(void *context,const void *path){(void)context;(void)path;}',
                'static void fixture_finish_clipboard(void *context,uint32_t batch,const void *image,uint32_t w,uint32_t h,uint32_t stride,int image_valid,const void *const *paths,int count,int allow){(void)context;if(allow&&image_valid&&image){apply_image((const uint8_t*)image,(int)w,(int)h,(int)stride);return;}if(allow&&count>0){if(batch&HOP_XFER_PASTE_BATCH_FLAG){',
                '#ifdef FIXTURE_WINDOWS',
                'clip_complete_remote_paste(batch,(const wchar_t *const *)paths,count,1);',
                '#else',
                'clipboard_complete_remote_paste(batch,(const char *const *)paths,count,1);',
                '#endif',
                '}else apply_paths(paths,count);}else if(batch&HOP_XFER_PASTE_BATCH_FLAG){',
                '#ifdef FIXTURE_WINDOWS',
                'clip_complete_remote_paste(batch,NULL,0,0);',
                '#else',
                'clipboard_complete_remote_paste(batch,NULL,0,0);',
                '#endif',
                '}}',
                'static void fixture_cancel_clipboard(void *context,uint32_t batch){(void)context;trace_abort(ABORT_CANCEL_CLIPBOARD);if(batch&HOP_XFER_PASTE_BATCH_FLAG){',
                '#ifdef FIXTURE_WINDOWS',
                'clip_complete_remote_paste(batch,NULL,0,0);',
                '#else',
                'clipboard_complete_remote_paste(batch,NULL,0,0);',
                '#endif',
                '}}',
                'static uint64_t fixture_now_ns(void *context){(void)context;return rate_now_ns();}',
                'static int fixture_status_begin(void *context,uint32_t batch,uint32_t files,uint64_t bytes,const char *name,int phase){(void)context;return status_begin(batch,HOP_XFER_DIR_RECEIVE,files,bytes,name,phase);}',
                'static void fixture_status_end(void *context,uint32_t batch,int phase,const char *detail){(void)context;if(tracing_abort){assert(batch==traced_batch && !s_rx.batch_state.active && !s_rx.task.initialized);trace_abort(ABORT_STATUS_END);}status_end(HOP_XFER_DIR_RECEIVE,batch,phase,detail);}',
                'static void fixture_status_add_file(void *context,uint32_t batch,uint32_t id,const char *path,uint64_t size,int directory){(void)context;hop_xfer_tracking_file(&s_receive_status,batch,id,path,size,directory,HOP_XFER_FILE_RECEIVING);}',
                'static void fixture_status_image(void *context,uint32_t batch,uint64_t size){(void)context;status_image(batch,HOP_XFER_DIR_RECEIVE,size);}',
                'static void fixture_status_stage(void *context,uint32_t batch,int stage,uint64_t elapsed){(void)context;status_stage_time(HOP_XFER_DIR_RECEIVE,batch,stage,elapsed);}',
                'static void fixture_status_chunk(void *context,uint32_t batch,uint32_t id,uint64_t offset,uint32_t length,uint64_t crc,uint64_t receive){(void)context;status_chunk_timed(HOP_XFER_DIR_RECEIVE,batch,id,offset,length,0,crc,0,receive);}',
                'static void fixture_status_file_phase(void *context,uint32_t batch,int index,int phase,uint32_t attempts){(void)context;status_file_phase(HOP_XFER_DIR_RECEIVE,batch,index,phase,attempts);}',
                'static void fixture_status_total(void *context,uint32_t total){(void)context;s_receive_status.status.files_total=total;}',
                'static void fixture_status_reset(void *context){(void)context;hop_xfer_tracking_reset(&s_receive_status);}',
                'static void fixture_clear_cancel_request(void *context){(void)context;}',
                'static int fixture_create_staging_directory(void *context,const char *session_hex,uint32_t batch){xfer_rx_context *rx=(xfer_rx_context*)context;(void)session_hex;(void)batch;if(!rx||fail_directory)return 0;\n#ifdef FIXTURE_WINDOWS\nwcscpy(rx->dir,L"tmp\\\\HopDesk\\\\fixture");\n#else\nstrcpy(rx->dir,"/tmp/HopDesk/fixture");\n#endif\nreturn 1;}',
            ]),
            'RX_WRITER_CALLBACKS':'\n'.join([
                'static void fixture_reset_file_error(void *context){(void)context;}',
                'static int fixture_open_file(void *context,const void *native_path){(void)context;(void)native_path;return 1;}',
                'static int fixture_write_file_chunk(void *context,hop_xfer_task *task,uint64_t offset,const uint8_t *data,uint32_t length){(void)context;if(fail_write)return 0;return wq_push_data(task,offset,data,length);}',
                'static void fixture_close_file(void *context){(void)context;if(tracing_abort){uint8_t reason=0;assert(s_rx.batch_state.active && !hop_xfer_task_is_terminal(&s_rx.task));assert(!hop_xfer_rx_lifecycle_dead_reason(&s_rx_lifecycle,traced_batch,&reason));trace_abort(ABORT_CLOSE);}wq_drain();rx_task task;memset(&task,0,sizeof(task));task.kind=RX_CLOSE;(void)wq_push(&task);wq_drain();}',
                'static int fixture_file_error(void *context){(void)context;return fail_writer_io;}'
            ]),
            'CANCEL_LOCAL':extract(receiver,'rx_cancel_local'),
            'BIND_SESSION':extract(receiver,'rx_bind_session'),
            'POLL_CANCEL':'static volatile int s_receive_cancel_requested;\n'+extract(receiver,'xfer_receive_cancel_request')+'\n'+extract(receiver,'rx_expire_stale_session')+'\n'+extract(receiver,'xfer_receive_poll_cancel')+'\nstatic void rx_poll_cancel(void){xfer_receive_poll_cancel(s_x.peer_ready);}',
            'BUSY':extract(sender,'xfer_busy'),
            'DISPATCH_HANDLERS':dispatch_handlers,
        }
        for key,value in values.items():fixture=fixture.replace('@'+key+'@',value)
        assert '@' not in fixture
        assert 'if (!rx->batch_state.active || rx->batch_state.batch != batch) return;' in extract(receiver,'hop_xfer_rx_handle_file_begin')
        for handler_name in ['hop_xfer_rx_handle_file_begin','hop_xfer_rx_handle_file_end']:
            handler=extract(receiver,handler_name)
            assert 'xfer_rx_context *rx = (xfer_rx_context *)context;' in handler
            assert not any(token in handler for token in ['s_rx.', 's_x.', 's_ack.', 's_wq']), f'{platform} {handler_name} still reads receiver/platform globals'
        assert 'hop_xfer_rx_begin_batch(rx, batch)' in extract(receiver,'hop_xfer_rx_handle_image_begin')
        for core_handler in ['hop_xfer_rx_handle_file_begin','hop_xfer_rx_handle_image_begin','hop_xfer_rx_handle_file_chunk','hop_xfer_rx_handle_file_end','hop_xfer_rx_dispatch_file_ack_message','hop_xfer_rx_handle_abort','hop_xfer_rx_handle_done','hop_xfer_rx_dispatch_done_ack_message']:
            handler=extract(receiver,core_handler)
            assert 'xfer_rx_context *rx = (xfer_rx_context *)context;' in handler
            assert not any(token in handler for token in ['s_rx.', 's_x.', 's_ack.', 's_wq'])
        if platform=='win':fixture='#define FIXTURE_WINDOWS 1\n'+fixture
        run('abort_'+platform,fixture,['src/core/protocol.c','src/core/crc32.c','src/core/xfer_sender_worker.c','src/core/xfer_sender_context.c','src/core/xfer_rate.c','src/core/watchdog.c','src/core/log.c','src/core/xfer_validate.c','src/core/xfer_budget.c','src/core/xfer_task.c','src/core/xfer_tracking.c','src/core/xfer_rx_core.c'],threads=True)

    inject=(ROOT/'src/mac/inject.c').read_text(encoding='utf-8')
    fixture=(ROOT/'tests/inject_release_fixture.c.in').read_text(encoding='utf-8')
    names=['recompute_flags','mod_index','post','inject_release_all','inject_reset','inject_key','inject_button','inject_notify_external_input','inject_has_held_input','inject_poll_stale']
    fixture=fixture.replace('@FUNCTIONS@','\n'.join(extract(inject,n) for n in names))
    run('inject_release',fixture,['src/core/keymap.c'])
    assert 'inject_notify_external_input(0);' in extract(capture, 'capture_event')
    assert 'inject_notify_external_input(1);' in extract(capture, 'capture_event')
    assert 'kCGEventSourceUnixProcessID' in extract(capture, 'capture_event')
    assert 'inject_poll_stale(' in (ROOT/'src/mac/net_client_transport.inc').read_text(encoding='utf-8')
    assert 'inject_release_all();' in extract(inject, 'inject_enter')

    # A recovered Windows low-level hook must not restore a stale physical
    # modifier snapshot as a fresh local key-down during handback.
    kbd=(ROOT/'src/win/kbd_capture.c').read_text(encoding='utf-8')
    mouse_capture=(ROOT/'src/win/mouse_capture.c').read_text(encoding='utf-8')
    assert extract(kbd,'kbd_reinstall').index('kbd_forget_physical_state()') > extract(kbd,'kbd_reinstall').index('kbd_release_all()')
    assert 's_local_release_pending[k->vkCode]' in extract(kbd,'kbd_proc')
    assert 'kbd_retry_pending();' in extract((ROOT/'src/win/win_main.c').read_text(encoding='utf-8'),'wnd_proc')
    assert 'kbd_reconcile_local();' in extract((ROOT/'src/win/win_main.c').read_text(encoding='utf-8'),'wnd_proc')
    assert 'if (m->flags & LLMHF_INJECTED)' in extract(mouse_capture, 'mouse_proc_hook')
    recovery=extract(mouse_capture,'capture_check_hooks')
    assert recovery.index('kbd_forget_physical_state()') < recovery.index('capture_set_sharing(0)')
    kbd_fixture=r'''
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t BYTE;typedef uint16_t WORD;
#define KBD_HELD_MAX 256
#define VK_LSHIFT 0xA0
#define VK_LCONTROL 0xA2
#define VK_LWIN 0x5B
static uint16_t s_held[256];static int s_nheld;
static BYTE s_physical_down[256],s_local_release_pending[256],s_local_restore_pending[256];
static BYTE async_vk_down[256];
static int s_kbd_sharing;
static int remote_key_ups,remote_key_downs,local_key_downs,local_key_ups,fail_local_keyup,fail_local_keydown;
static short GetAsyncKeyState(int vk){return (vk>=0&&vk<256&&async_vk_down[vk])?(short)0x8000:0;}
static int is_mouse_vk(unsigned vk){return vk==1||vk==2||vk==4||vk==5||vk==6;}
static void send_key(uint16_t kc,int down){(void)kc;if(down)remote_key_downs++;else remote_key_ups++;}
static int inject_local_key(WORD vk,int down){(void)vk;if(down){if(fail_local_keydown)return 0;local_key_downs++;}else{if(fail_local_keyup)return 0;local_key_ups++;}return 1;}
static uint16_t hop_vk_to_mac(int vk){return (uint16_t)vk;}
#define HOP_KEY_NONE 0xffff
@FUNCTIONS@
int main(void){
    s_held[0]=0x3B;s_nheld=1;s_physical_down[VK_LSHIFT]=1;
    kbd_end_sharing();
    assert(remote_key_ups==1 && local_key_downs==1 && s_nheld==0);
    remote_key_ups=local_key_downs=0;
    s_held[0]=0x3B;s_nheld=1;s_physical_down[VK_LCONTROL]=1;
    kbd_forget_physical_state();
    kbd_end_sharing();
    assert(remote_key_ups==1 && local_key_downs==0 && s_nheld==0);
    for(unsigned i=0;i<sizeof(s_physical_down);++i)assert(!s_physical_down[i]);
    /* Stale cached VK_LWIN (missed key-up) must be dropped before sending KEY_DOWN. */
    s_physical_down[VK_LWIN]=1;async_vk_down[VK_LWIN]=0;
    kbd_reconcile_local();assert(!s_physical_down[VK_LWIN]);
    s_physical_down[VK_LWIN]=1;async_vk_down[VK_LWIN]=0;remote_key_downs=0;
    kbd_begin_sharing();assert(remote_key_downs==0 && !s_physical_down[VK_LWIN]);
    kbd_end_sharing();
    puts("PASS: Windows hook recovery drops stale physical keys and still releases remote keys");
    return 0;
}
'''
    kbd_fixture=kbd_fixture.replace('@FUNCTIONS@','\n'.join(extract(kbd,n) for n in ['held_add','kbd_release_all','kbd_begin_sharing','kbd_reconcile_local','kbd_end_sharing','kbd_forget_physical_state','kbd_retry_pending']))
    run('kbd_hook_recovery',kbd_fixture)

    # The sender must not lose a failed synthetic local key-up while sharing.
    # Retry the release first, then restore only keys still physically held.
    local_fixture=kbd_fixture.replace('int main(void){', 'int main(void){\n    memset(s_physical_down,0,sizeof(s_physical_down));memset(async_vk_down,0,sizeof(async_vk_down));memset(s_local_release_pending,0,sizeof(s_local_release_pending));memset(s_local_restore_pending,0,sizeof(s_local_restore_pending));\n    remote_key_ups=remote_key_downs=local_key_downs=local_key_ups=0;fail_local_keyup=1;\n    s_physical_down[VK_LSHIFT]=1;async_vk_down[VK_LSHIFT]=1;kbd_begin_sharing();\n    assert(remote_key_downs==1 && s_local_release_pending[VK_LSHIFT]);\n    kbd_end_sharing();assert(remote_key_ups==1 && s_local_restore_pending[VK_LSHIFT] && local_key_downs==0);\n    fail_local_keyup=0;kbd_retry_pending();assert(!s_local_release_pending[VK_LSHIFT] && !s_local_restore_pending[VK_LSHIFT] && local_key_downs==1);\n    s_kbd_sharing=1;fail_local_keyup=1;s_physical_down[VK_LCONTROL]=1;async_vk_down[VK_LCONTROL]=1;kbd_begin_sharing();\n    assert(s_local_release_pending[VK_LCONTROL]);s_physical_down[VK_LCONTROL]=0;async_vk_down[VK_LCONTROL]=0;fail_local_keyup=0;kbd_retry_pending();\n    assert(!s_local_release_pending[VK_LCONTROL] && local_key_downs==1);kbd_end_sharing();remote_key_ups=remote_key_downs=local_key_downs=local_key_ups=0;memset(s_held,0,sizeof(s_held));s_nheld=0;memset(s_physical_down,0,sizeof(s_physical_down));memset(async_vk_down,0,sizeof(async_vk_down));memset(s_local_release_pending,0,sizeof(s_local_release_pending));memset(s_local_restore_pending,0,sizeof(s_local_restore_pending));s_kbd_sharing=0;')
    run('kbd_local_release_retry',local_fixture)


    for platform in ['win','mac']:
        sender=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        receiver=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        receiver+='\n'+(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        fixture=(ROOT/'tests/session_transport_fixture.c.in').read_text(encoding='utf-8')
        context_protocol=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        assert 'hop_xfer_rx_gate_frame' in extract(receiver, 'xfer_receive_process_frame')
        assert 's_sender_context.user = &s_sender_platform' in context_protocol
        for callback in ['sender_context_is_stopping','sender_context_is_batch_cancelled','sender_context_peer_aborted','sender_context_wait_ns']:
            assert 's_x.' not in extract(context_protocol,callback)
        for callback in ['sender_context_session_current','sender_context_write_frame','sender_context_snapshot_session']:
            assert 's_x.' not in extract(sender,callback)
        functions='\n'.join([extract(sender,'sender_context_session_current'),extract(sender,'sender_context_write_frame'),extract(sender,'sender_context_snapshot_session'),extract(sender,'send_small_with_context'),extract(sender,'send_small'),extract(sender,'send_chunk')]+[extract(receiver,name) for name in ['rx_release_terminal_resources','hop_xfer_rx_reset_batch_state','hop_xfer_rx_terminate_batch','hop_xfer_rx_bind_session','rx_bind_session','rx_expire_stale_session']])
        fixture=fixture.replace('@FUNCTIONS@',functions)
        if platform=='win': fixture='#define FIXTURE_WINDOWS 1\n'+fixture
        run('session_transport_'+platform,fixture,['src/core/protocol.c','src/core/session.c','src/core/clock.c','src/core/watchdog.c','src/core/update_state.c','src/core/xfer_rate.c','src/core/xfer_sender_context.c','src/core/xfer_rx_core.c','src/core/xfer_validate.c','src/core/crc32.c','src/core/xfer_task.c','src/core/xfer_budget.c'],threads=True)

    control=(ROOT/'src/mac/net_client.m').read_text(encoding='utf-8')+'\n'+(ROOT/'src/mac/net_client_protocol.inc').read_text(encoding='utf-8')
    for platform,source_name,module_name in [('win','net_server.c','net_server_protocol.inc'),('mac','net_client.m','net_client_protocol.inc')]:
        transport=(ROOT/f'src/{platform}/{source_name}').read_text(encoding='utf-8')
        protocol=(ROOT/f'src/{platform}/{module_name}').read_text(encoding='utf-8')
        assert '#include "'+module_name+'"' in transport
        assert '#include "'+('net_server_transport.inc' if platform=='win' else 'net_client_transport.inc')+'"' in transport
        transport_module=(ROOT/'src'/platform/('net_server_transport.inc' if platform=='win' else 'net_client_transport.inc')).read_text(encoding='utf-8')
        assert 'reader_thread' in transport_module or 'control_sender' in transport_module
        assert 'net_loop_run' in transport_module or 'server_thread' in transport_module
        assert 'HOP_MSG_HELLO' in protocol and 'HOP_MSG_PING' in protocol

    dispatch=extract(control,'dispatch_message')
    dispatch=dispatch.replace('dispatch_async(dispatch_get_main_queue(),^{mac_capture_peer_geometry(pw,ph);});','mac_capture_peer_geometry(pw,ph);')
    dispatch=dispatch.replace('dispatch_async(dispatch_get_main_queue(),^{mac_capture_return();});','mac_capture_return();')
    assert 'dispatch_async' not in dispatch
    fixture=(ROOT/'tests/dual_role_control_fixture.c.in').read_text(encoding='utf-8').replace('@DISPATCH@',dispatch)
    run('dual_role_control',fixture,['src/core/protocol.c','src/core/session.c','src/core/clock.c','src/core/xfer_validate.c','src/core/crc32.c','src/core/audio_protocol.c'],threads=True)

    # An unconfirmed ACK must force a fresh data channel before the same
    # batch/file ID is reused; the unresolved file remains the resume point.
    for platform in ['mac','win']:
        sender=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        receiver=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        receiver+='\n'+(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        engine_adapter=(ROOT/'src/core/xfer_sender_engine_adapter.c').read_text(encoding='utf-8')
        ack_wait_core=engine_adapter
        entry=extract(engine_adapter,'adapter_send_entry')
        assert 'hop_xfer_sender_send_file_entry' in entry
        assert 'ops->tx_buffer + ops->chunk_header_size' in entry
        assert 'malloc(blen)' not in entry
        job=extract(sender,'run_job')
        assert 'hop_xfer_sender_engine_adapter_run(&ops)' in job
        assert 'hop_xfer_sender_run_files' not in job
        assert 'hop_xfer_sender_run_image' not in job
        assert 'window_item' not in job
        engine=(ROOT/'src/core/xfer_sender_engine.c').read_text(encoding='utf-8')
        assert 'int acknowledged;' in engine
        assert 'HOP_XFER_SENDER_SEND_PENDING' in engine
        assert 'if (!item->acknowledged)' in engine
        assert 'hop_xfer_ack_window_advance_checkpoint(next_index,' in engine
        assert 'fill_result = HOP_XFER_SENDER_JOB_NET_DOWN;' in engine
        timeout=engine.index('if (ack == HOP_XFER_SENDER_ACK_TIMEOUT)')
        unregister=engine.index('sender_unregister(ops, batch);',timeout)
        kick=engine.index('ops->request_reconnect(ops->user)',timeout)
        net_down=engine.index('return HOP_XFER_SENDER_JOB_NET_DOWN;',kick)
        assert timeout < unregister < kick < net_down
        reconnect=extract(sender,'sender_context_request_reconnect')
        assert '*ctx->peer_ready = 0' in reconnect and 'shutdown(' in reconnect
        assert 'ctx->request_reconnect' in engine_adapter
        kick=extract(sender,'xfer_kick')
        assert 'sender_context_request_reconnect(&s_sender_platform)' in kick
        assert 'adapter_wait_ack' in engine_adapter
        assert 'static hop_xfer_ack_coordinator *s_ack' not in sender
        assert 'hop_xfer_ack_coordinator_create()' in sender
        assert 's_sender_context.ack_coordinator = coordinator' in sender
        assert 'hop_xfer_ack_coordinator_wait_take(context->ack_coordinator' in ack_wait_core
        peer_abort_body=extract(sender,'sender_context_peer_aborted')
        assert '*ctx->abort_batch == batch' in peer_abort_body
        ack_deliver_body=extract(sender,'ack_deliver')
        assert 'hop_xfer_ack_coordinator_deliver(coordinator, batch, id, status,' in ack_deliver_body
        platform_xfer=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        assert 's_ack' not in platform_xfer
        assert 'sender_context_ack_create()' in platform_xfer
        assert 'sender_context_ack_destroy()' in platform_xfer
        assert 'sender_context_wake_ack()' in platform_xfer
        assert 'adapter_send_entry' in engine_adapter
        assert 'image_send_begin' in engine_adapter
        assert 'image_send_chunk' in engine_adapter
        assert 'hop_xfer_sender_run_image' in engine
        assert 'hop_crc32(0, pixels + offset, length)' in engine
        assert 'hop_xfer_sender_send_file_entry' in engine
        assert 'hop_xfer_ack_coordinator_register(ops->ack_coordinator' in engine
        assert 'hop_xfer_ack_coordinator_mark_sent(ops->ack_coordinator' in engine
        assert 'ops->read_file' in engine and 'ops->send_chunk' in engine
        assert 'hop_xfer_file_crc_step' in engine

        begin=extract(receiver,'hop_xfer_rx_handle_file_begin')
        end=extract(receiver,'hop_xfer_rx_handle_file_end')
        # FILE_BEGIN must keep the candidate path local until the task entry
        # reservation succeeds; only then may it replace live context state
        # or trigger clipboard/status/writer/filesystem side effects.
        admission=begin.index('hop_xfer_rx_entry_reservations_reserve(')
        commit=begin.index('rx->cur_path = (hop_xfer_rx_path_char *)candidate')
        assert admission < commit, 'FILE_BEGIN publishes candidate path before budget admission'
        for side_effect in ['rx->services.reset_file_error(', 'rx->services.remove_top_path(', 'rx->services.status_add_received_file(', 'rx->services.prepare_file_path(']:
            assert admission < begin.index(side_effect), 'FILE_BEGIN side effect precedes budget admission: '+side_effect
        file_ack_handler=extract(receiver,'hop_xfer_rx_dispatch_file_ack_message')
        done_ack_handler=extract(receiver,'hop_xfer_rx_dispatch_done_ack_message')
        services=(ROOT/'src/core/xfer_rx_core.h').read_text(encoding='utf-8')
        core_message_handlers=(ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        assert 'if (!rx->services.write_file_chunk || !rx->services.write_file_chunk(' in core_message_handlers
        context_header=services
        assert 'typedef struct xfer_rx_context' in context_header
        assert 'hop_xfer_rx_services services;' in context_header
        assert 'void *writer;' in context_header
        receive_impl=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        assert 's_rx.services.context = &s_rx;' in receive_impl
        assert 's_rx.writer = s_wq;' in receive_impl
        assert 's_rx.services.build_path = rx_context_build_path;' in receive_impl
        assert 's_rx.services.prepare_file_path = rx_context_prepare_file_path;' in receive_impl
        assert 's_rx.services.is_top_level_path = rx_context_is_top_level_path;' in receive_impl
        assert 's_rx.services.remove_file = rx_context_remove_file;' in receive_impl
        assert 'task != &rx->task' in receive_impl
        assert 'rx->writer' in receive_impl
        assert 'typedef struct xfer_rx_context' not in receiver
        assert all(name in services for name in ['shutdown_data_channel','mark_sender_aborted','send_abort','send_file_ack','send_done_ack','deliver_ack','clear_cancel_request','create_staging_directory','discard_staging_directory','send_abort','reset_file_error','open_file','write_file_chunk','close_file','file_error','build_path','prepare_file_path','is_top_level_path','remove_file'])
        frame_processor=extract(receiver,'xfer_receive_process_frame')
        assert 'hop_xfer_rx_gate_frame(&input, token, type, payload, length)' in frame_processor
        assert 'if (!authenticated) return HOP_RX_FRAME_REJECT_PEER;' in frame_processor
        assert '&hop_xfer_rx_default_dispatch_handlers, &s_rx' in frame_processor
        receive_start=extract(receiver,'xfer_receive_start')
        assert 'hop_xfer_rx_lifecycle_init(&s_rx_lifecycle)' in receive_start
        assert 'hop_xfer_rx_done_receipt_clear(&s_done_receipt)' in receive_start
        assert 'rx_context_configure();' in receive_start
        assert 'hop_xfer_rx_handle_file_ack(p, len, rx_ack_deliver_file, rx)' in file_ack_handler
        assert 'hop_xfer_rx_handle_done_ack(p, len, rx_ack_deliver_done, rx)' in done_ack_handler
        assert 'hop_xfer_rx_batch_abort_decide(' in core_message_handlers
        terminate=extract(core_message_handlers,'hop_xfer_rx_terminate_batch')
        assert 'HOP_RX_BATCH_ABORT_REPLY_ONLY' in terminate
        assert 'rx_release_terminal_resources(rx, 1, 1)' in terminate
        assert terminate.index('rx_release_terminal_resources(rx, 1, 1)') < terminate.index('hop_xfer_rx_reset_batch_state(rx)')
        assert 'hop_xfer_rx_batch_begin_decide(' in core_message_handlers
        assert 'hop_xfer_rx_batch_finish_decide(' in core_message_handlers
        for writer_call in ['reset_file_error','open_file','write_file_chunk','close_file','file_error']:
            assert 'rx->services.'+writer_call in core_message_handlers
        assert not any(token in core_message_handlers for token in ['wq_push(', 'wq_push_data(', 'wq_error_get(', 'rx_close_file(', 'hop_writer_queue_error_reset('])
        assert not re.search(r'(?<!services\.)\b(?:rx_add_top|rx_remove_top|status_add_received_file|status_image|status_stage_time|status_chunk_timed|status_file_phase|rate_now_ns)\s*\(', core_message_handlers)
        for service in ['add_top_path','remove_top_path','finish_clipboard','cancel_clipboard','now_ns','status_begin','status_end','status_add_received_file','status_image','status_stage_time','status_chunk_received','status_file_phase','status_set_files_total','status_reset']:
            assert 'rx->services.'+service in core_message_handlers or service in receiver
        done_handler=extract(receiver,'hop_xfer_rx_handle_done')
        assert 'hop_xfer_rx_done_receipt_find(rx->done_receipt,' in done_handler
        assert 'hop_xfer_rx_done_receipt_find(&rx->done_receipt,' not in done_handler
        shared_ack=(ROOT/'src/core/xfer_rx_core.c').read_text(encoding='utf-8')
        assert 'ack.id < 1u' in shared_ack and 'ack.id > HOP_XFER_FILE_LIMIT' in shared_ack
        assert 'status > HOP_DONE_ACK_FAILED' in shared_ack
        lifecycle=extract(receiver,'hop_xfer_rx_begin_batch')
        assert 'hop_xfer_rx_reset_batch_state(rx)' in lifecycle
        assert 'hop_xfer_rx_reset_batch_state' in core_message_handlers
        assert 'hop_xfer_rx_terminate_batch' in core_message_handlers
        assert 'rx_clear_state' not in receive_impl
        assert 'xfer_rx_batch_lifecycle.inc' not in receive_impl
        assert 's_rx.services.clear_cancel_request = rx_context_clear_cancel_request;' in receive_impl
        assert 's_rx.services.create_staging_directory = rx_context_create_staging_directory;' in receive_impl
        assert 's_rx.services.discard_staging_directory = rx_context_discard_staging_directory;' in receive_impl
        assert 'hop_xfer_rx_bind_session(&s_rx, session);' in receive_impl
        assert 'hop_xfer_rx_bind_session' in core_message_handlers
        if platform=='mac':
            assert 'hop_xfer_rx_fs_mkdir_p(rx->dir)' in receive_impl
        else:
            assert 'hop_xfer_rx_fs_create_directory_if_missing(rx->dir)' in receive_impl
        assert 'rx->services.remove_top_path' in begin
        assert 'rx->services.add_top_path' in begin and 'rx->services.add_top_path' in end
        if platform=='mac':
            assert 'hop_xfer_rx_fs_mkdir_p(copy)' in receive_impl
            fs=(ROOT/'src/mac/xfer_rx_fs.c').read_text(encoding='utf-8')
            assert 'hop_xfer_rx_fs_path_for' in fs and 'hop_xfer_rx_fs_remove_tree' in fs and 'hop_xfer_rx_fs_remove_file' in fs
        else:
            assert 'hop_xfer_rx_fs_create_directory_if_missing(path)' in receive_impl
            assert 'hop_xfer_rx_fs_ensure_dirs(copy)' in receive_impl
            fs=(ROOT/'src/win/xfer_rx_fs.c').read_text(encoding='utf-8')
            assert 'alloc_extended_path' in fs
            assert 'GetFileAttributesW(target)' in fs
            assert 'remove_tree_recursive' in fs
            assert 'FILE_ATTRIBUTE_REPARSE_POINT' in fs
            assert 'RemoveDirectoryW' in fs
            assert 'hop_xfer_rx_fs_path_for' in fs and 'hop_xfer_rx_fs_remove_tree' in fs
            assert 'L"\\\\HopDesk\\\\"' in receive_impl, 'Windows staging cleanup must match the single-separator production path'
            assert 'retaining path for retry' in receive_impl
            assert 'if (!rx->staging_cleanup_pending) rx->dir[0] = 0;' in (ROOT/'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
        close=end.index('rx->services.close_file(')
        cleanup=end.index('rx->services.remove_file(')
        assert close < cleanup, 'failed receive cleanup must wait for writer close'

        queue=extract(sender,'send_thread')
        worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        assert 'hop_xfer_sender_worker_run(&worker)' in queue
        assert 'hop_xfer_sender_scheduler_wait_next' in worker_core
        assert 'hop_xfer_sender_queue_take_head(' not in queue
        assert 'waited_for_queue' not in queue

    # DONE/DONE_ACK retry policy is now shared Core; platform files only adapt
    # current connection/session, wire send, ACK coordinator and wait callbacks.
    commit_core=(ROOT/'src/core/xfer_sender_engine.c').read_text(encoding='utf-8')
    assert 'hop_xfer_sender_run_commit' in commit_core
    assert 'HOP_XFER_SENDER_COMMIT_ACK_TIMEOUT' in commit_core
    assert 'HOP_XFER_SENDER_COMMIT_ACK_SEND_DEAD' in commit_core
    commit_adapter_core=(ROOT/'src/core/xfer_sender_engine_adapter.c').read_text(encoding='utf-8')
    commit=extract(commit_adapter_core,'hop_xfer_sender_engine_adapter_run_commit')
    assert 'hop_xfer_sender_run_commit' in commit
    assert 'commit_current_connection' in commit_adapter_core
    assert 'commit_wait_ack' in commit_adapter_core
    commit_stop=extract(commit_adapter_core,'commit_is_stopping')
    commit_wait=extract(commit_adapter_core,'commit_wait_ms')
    assert 'ctx->is_stopping' in commit_stop
    assert 'ctx->wait_ns' in commit_wait
    for platform in ['win','mac']:
        sender=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        protocol_source=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        assert 'hop_xfer_sender_engine_adapter_run_commit' in protocol_source
        assert 'sender_commit_current_connection' in protocol_source
        reconnect=extract(protocol_source,'sender_context_request_reconnect')
        assert '*ctx->peer_ready = 0' in reconnect and 'shutdown(' in reconnect
        assert 'hop_xfer_ack_coordinator_create()' in protocol_source
        assert 'void ack_deliver(' in protocol_source
        assert 'sender_context_ack_destroy' in protocol_source
        ack_wait_header=(ROOT/'src/core/xfer_sender_engine_adapter.h').read_text(encoding='utf-8')
        for macro in ['XFER_ACK_TIMEOUT','XFER_SEND_DEAD','XFER_LOCAL_IO','XFER_CANCELLED','XFER_PEER_ABORT','XFER_ACK_PENDING']:
            assert f'#define {macro} ' not in protocol_source
        for result in ['HOP_XFER_SENDER_ACK_WAIT_TIMEOUT','HOP_XFER_SENDER_ACK_WAIT_SEND_DEAD','HOP_XFER_SENDER_ACK_WAIT_LOCAL_IO','HOP_XFER_SENDER_ACK_WAIT_CANCELLED','HOP_XFER_SENDER_ACK_WAIT_PEER_ABORT']:
            assert result in ack_wait_header
        assert 'static int ack_register(' not in protocol_source
        assert 'static int send_done(' not in protocol_source
        thread=extract(sender,'send_thread')
        worker=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        flow_core=worker_core
        job_lifecycle_core=worker_core
        assert 'worker.finish_job=sender_worker_finish_job_adapter' in thread
        assert 'sender_worker_finish_job(' in worker
        assert 'hop_xfer_sender_worker_finish_job' in worker
        assert 'hop_xfer_sender_plan_retry(' not in worker
        assert 'hop_xfer_sender_get_terminal_decision(' not in worker
        assert 'hop_xfer_sender_plan_retry(' in flow_core
        assert 'hop_xfer_sender_get_terminal_decision(' in flow_core
        assert 'hop_xfer_sender_context_status_start_job(v.context, job)' in worker_core
        assert 'ops->status_end' in flow_core
        assert 'hop_xfer_sender_context_status_end(&j->sender_context' not in thread
        assert 'hop_xfer_sender_context_status_end(' in job_lifecycle_core
        assert ' status_start_job(' not in thread and ' status_end(' not in thread

        # Shutdown is an ownership transfer, not a best-effort queue cleanup.
        lifecycle=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        submit=(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        shutdown=extract(lifecycle,'xfer_shutdown')
        shutdown_drain=extract(worker,'sender_shutdown_drain_jobs')
        job_free=extract(worker,'job_free')
        defer_job=extract(worker,'sender_job_defer_to_shutdown')
        release_job_resources=extract(job_lifecycle_core,'job_release_resources')
        finish_callback=extract(worker,'sender_worker_task_finish')
        core_release=job_lifecycle_core
        requeue=extract(worker,'sender_worker_requeue_front')
        submit_enter=extract(submit,'sender_submit_enter')
        assert 'XFER_JOB_OWNER_WORKER' in worker and 'XFER_JOB_OWNER_SUBMITTER' in submit
        assert 'HOP_XFER_SENDER_JOB_OWNER_SHUTDOWN' in defer_job
        assert 'XFER_JOB_OWNER_RELEASED' in worker
        assert 'hop_xfer_sender_job_release(' in job_free
        assert 'hop_xfer_task_is_terminal' in core_release and 'hop_xfer_sender_context_task_dispose' in core_release
        assert release_job_resources.index('free(*v->pixels)') < release_job_resources.index('hop_xfer_task_release_image_temp')
        assert 'image_payload_released' in release_job_resources and 'lost its pixel owner' in release_job_resources
        assert core_release.index('job_release_resources(v)') < core_release.index('hop_xfer_sender_context_task_finish')
        assert 'pending_finish_state' in core_release and 'pending_status_end' in worker
        assert 'HOP_XFER_SENDER_JOB_OWNER_SUBMITTER' in core_release
        assert 'pending_finish_state=state' in finish_callback
        assert 'job_release_task_resources' not in finish_callback and 'hop_xfer_sender_context_task_finish' not in finish_callback
        assert 'terminal_was_pending && !job->pending_finish_valid' in shutdown_drain
        status_end_callback=extract(worker,'sender_worker_status_end')
        assert 'hop_xfer_sender_context_status_end(' not in status_end_callback
        assert 'pending_status_end=1' in status_end_callback
        assert 'pending_status_phase=phase' in status_end_callback
        assert 'pending_finish_valid=0' not in status_end_callback
        assert core_release.index('hop_xfer_sender_context_task_dispose') < core_release.index('hop_xfer_sender_context_status_end')
        worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        assert 'Invalid sender worker context' in worker and 'Transfer stopped while queued' in worker_core
        internal=(ROOT/f'src/{platform}/xfer_sender_internal.h').read_text(encoding='utf-8')
        assert 'shutdown_jobs' in internal and 's_x.shutting_down' in shutdown
        # Receiver is an independent production translation unit; xfer.c only
        # includes its narrow lifecycle header.
        assert '#include "xfer_receive.h"' in lifecycle
        assert '#include "xfer_receive.c"' not in lifecycle
        assert 'xfer_receive.inc' not in lifecycle
        assert 'xfer_sender_protocol.inc' not in lifecycle
        assert 'xfer_sender_worker.inc' not in lifecycle
        assert 'xfer_submit.inc' not in lifecycle
        assert not any(name in worker for name in ('xfer_sender_protocol.inc','xfer_sender_worker.inc'))
        assert 'xfer_submit.inc' not in submit

        # Image-temp Reservation must never outlive the stack frame that owns
        # its Task. A Job is allocated first and handles every post-init failure.
        image_submit=extract(submit,'xfer_submit_image_impl')
        assert image_submit.index('calloc(1,sizeof(*job))') < image_submit.index('hop_xfer_task_init_classified(&job->task')
        assert 'job->sender_context=s_sender_context' in image_submit
        assert 'job->image_payload_released=1' in image_submit
        assert 'hop_xfer_task_transfer_image_temp(source_task,&job->task,total64)' in image_submit
        assert 'job_free(job,XFER_JOB_OWNER_SUBMITTER)' in image_submit
        assert 'hop_xfer_task task;' not in image_submit
        assert 'hop_xfer_task_finish(&task' not in image_submit
        assert 'hop_xfer_task_dispose(&task' not in image_submit
        assert 'hop_xfer_task_finish(&job->task' not in image_submit
        assert 'hop_xfer_task_dispose(&job->task' not in image_submit

        # Public status reads share the lifecycle admission lock with Shutdown
        # before touching the platform queue mutex/critical section.
        status_pair=extract(lifecycle,'xfer_get_status_pair')
        lifecycle_read='AcquireSRWLockShared(&s_x_lifecycle_lock)' if platform=='win' else 'pthread_rwlock_rdlock(&s_x_lifecycle_lock)'
        lifecycle_unlock='ReleaseSRWLockShared(&s_x_lifecycle_lock)' if platform=='win' else 'pthread_rwlock_unlock(&s_x_lifecycle_lock)'
        queue_lock='EnterCriticalSection(&s_x.lock)' if platform=='win' else 'pthread_mutex_lock(&s_x.qlock)'
        assert lifecycle_read in status_pair and lifecycle_unlock in status_pair
        assert status_pair.index(lifecycle_read) < status_pair.index('if (s_x.sync_initialized)') < status_pair.index(queue_lock)
        assert status_pair.index('hop_xfer_tracking_snapshot_pair') < status_pair.index(lifecycle_unlock)

        # Queue take/wait policy is shared; only native lock/wait/claim effects remain in adapters.
        worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        scheduler=worker_core
        scheduler_header=(ROOT/'src/core/xfer_sender_worker.h').read_text(encoding='utf-8')
        send_thread=extract(worker,'send_thread')
        assert 'hop_xfer_sender_worker_run(&worker)' in send_thread
        assert 'o->clear_active(o->user, v.batch, v.task->id)' in worker_core
        assert 'memset(&s_x.active_job,0,sizeof(s_x.active_job))' in shutdown_drain
        begin_pass=extract(worker,'sender_scheduler_begin_pass')
        wait_adapter=extract(worker,'sender_scheduler_wait_locked')
        clear_active=extract(worker,'sender_worker_clear_active_job')
        dispose_job=extract(worker,'sender_worker_dispose_job')
        claim_adapter=extract(worker,'sender_scheduler_claim_locked')
        assert 'hop_xfer_sender_scheduler_wait_next' in worker_core
        assert 'hop_xfer_sender_queue_take_head' not in send_thread
        assert 'hop_xfer_sender_queue_take_cancelled' not in send_thread
        assert 'wait_for_work_locked' in scheduler_header and 'wait_for_work_locked' in scheduler
        assert 'claim_job_locked' in scheduler and 'end_pass' in scheduler
        assert 'job->owner=XFER_JOB_OWNER_WORKER' in claim_adapter
        assert 'hop_xfer_sender_active_job_begin' in claim_adapter
        if platform=='win':
            assert 'EnterCriticalSection(&s_x.lock)' in begin_pass
            assert 'LeaveCriticalSection(&s_x.lock)' in wait_adapter and 'WaitForMultipleObjects' in wait_adapter
            assert wait_adapter.index('LeaveCriticalSection') < wait_adapter.index('WaitForMultipleObjects') < wait_adapter.index('EnterCriticalSection')
        else:
            assert begin_pass.index('pthread_mutex_lock(&s_x.slock)') < begin_pass.index('pthread_mutex_lock(&s_x.qlock)')
            assert 'pthread_cond_timedwait(&s_x.qcond,&s_x.qlock' in wait_adapter
        assert 'waited_for_queue' not in worker
        assert 'XFER_JOB_OWNER_QUEUE' in submit and 'XFER_JOB_OWNER_QUEUE' in requeue
        assert 'XFER_JOB_OWNER_WORKER' in requeue and 'sender_worker_is_stopping' in requeue
        assert 'sender_submit_enter' in submit and 'sender_submit_leave' in submit
        assert ('AcquireSRWLockShared' in submit_enter if platform=='win' else 'pthread_rwlock_rdlock' in submit_enter)
        assert ('AcquireSRWLockExclusive' in shutdown if platform=='win' else 'pthread_rwlock_wrlock' in shutdown)
        assert shutdown.index('sender_threads_join') < shutdown.index('sender_shutdown_drain_jobs')
        assert shutdown.index('sender_shutdown_drain_jobs') < shutdown.index('xfer_receive_stop') < shutdown.index('xfer_shutdown_task_audit')
        assert 'rx_reset' not in shutdown and 'wq_stop' not in shutdown
        assert shutdown.index('xfer_shutdown_task_audit') < shutdown.index('hop_xfer_task_history_store_close')
        assert 'Transfer interrupted during shutdown' in shutdown_drain
        assert 'HOP_XFER_TASK_INTERRUPTED' in shutdown_drain
        assert 'hop_xfer_sender_queue_detach_all' in shutdown_drain
        assert 'while (s_x.shutdown_jobs)' in shutdown_drain
        shutdown_audit=extract(lifecycle,'xfer_shutdown_task_audit')
        assert 'hop_xfer_task_reconcile' in shutdown_audit
        assert 'audit.ledger.accounting_errors' in shutdown_audit
        assert 'hop_xfer_sender_queue_empty(&s_x.queue)' in shutdown_audit
        assert 's_x.shutdown_jobs == NULL' in shutdown_audit
        assert 'hop_xfer_sender_active_job_is_active(&s_x.active_job)' in shutdown_audit
        assert 'xfer_receive_owner_clean()' in shutdown_audit
        assert 's_rx.' not in shutdown_audit and 's_wq' not in shutdown_audit
        assert 'HOP_XFER_SENDER_JOB_SHUTDOWN' in flow_core
        assert 'ops->is_stopping' in flow_core
        if platform=='mac':
            assert 'hop_xfer_sender_queue_detach_all' not in thread
        else:
            assert 'sender_context_is_stopping(&s_sender_platform)' in worker

        receive=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        writer_start=extract(receive,'wq_start')
        writer_stop=extract(receive,'wq_stop')
        receiver_start=extract(receive,'xfer_receive_start')
        receiver_stop=extract(receive,'xfer_receive_stop')
        receiver_clean=extract(receive,'xfer_receive_owner_clean')
        assert 'return wq_start();' in receiver_start
        assert receiver_stop.index('if (!wq_stop()) return 0;') < receiver_stop.index('rx_reset(&s_rx)')
        assert 'memcmp(&s_rx.entry_reservations, &empty_entry_reservations' in receiver_clean
        assert '!s_rx.image_buffer.data && !s_rx.tops && s_rx.ntop == 0' in receiver_clean
        assert 'static int wq_stop(void)' in receive and 'return 0;' in writer_stop
        assert 's_rx.writer = s_wq;' in writer_start
        assert 's_rx.writer = NULL;' in writer_stop
        assert 'if (!s_wq)' in writer_stop and writer_stop.index('if (!s_wq)') < writer_stop.index('s_rx.writer = NULL;')
        detach=writer_stop.index('hop_writer_queue *stopped = s_wq;')
        assert detach < writer_stop.index('s_wq = NULL;',detach) < writer_stop.index('s_rx.writer = NULL;',detach) < writer_stop.index('hop_writer_queue_destroy(stopped)',detach)
        assert 'int xfer_shutdown(void)' in lifecycle
        clipboard=(ROOT/('src/win/clipboard.c' if platform=='win' else 'src/mac/clipboard.m')).read_text(encoding='utf-8')
        clip_shutdown=extract(clipboard,'clip_shutdown' if platform=='win' else 'clipboard_shutdown')
        assert ('int clip_shutdown(' if platform=='win' else 'int clipboard_shutdown(') in clipboard
        assert 'image_work_retry_pending()' in clip_shutdown
        assert 'image_work_task_finish_attempt' in clipboard
        assert ('clip_image_task_owner' if platform=='win' else 'image_work_task_owner') in clipboard
        assert 'if (!task->initialized && !task->id) return 1;' in clipboard
        if platform=='win':
            app=(ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
            startup=extract(app,'wWinMain')
            assert startup.index('xfer_init(') < startup.index('net_server_start(')
            assert startup.index('clip_shutdown(') < startup.index('net_server_stop(') < startup.rindex('xfer_shutdown()')
            assert 'while (!xfer_shutdown()) Sleep(100)' in startup
        else:
            app=(ROOT/'src/mac/main.c').read_text(encoding='utf-8')
            startup=extract(app,'main')
            assert startup.index('xfer_init(') < startup.index('net_loop_run(')
            assert startup.index('clipboard_shutdown(') < startup.index('net_loop_shutdown(') < startup.rindex('xfer_shutdown()')
            assert 'while (!xfer_shutdown()) usleep(100000)' in startup
        protocol=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        assert 'send_chunk(&call->job->sender_context' in protocol
        send_message=extract(protocol,'sender_engine_send_message')
        assert 'send_small_with_context(' in send_message and '&call->job->sender_context' in send_message
        assert 'hop_xfer_sender_send_chunk' in protocol
        engine_adapter=(ROOT/'src/core/xfer_sender_engine_adapter.c').read_text(encoding='utf-8')
        ack_core=engine_adapter
        chunk_core=(ROOT/'src/core/xfer_sender_context.c').read_text(encoding='utf-8')
        assert 'hop_xfer_sender_ack_wait' in ack_core
        assert 'hop_xfer_sender_context_job_cancel_requested' in ack_core
        assert 'context->session_current' in ack_core and 'context->peer_aborted' in ack_core
        assert 'hop_xfer_sender_context_status_chunk_timed' in chunk_core
        assert 'hop_xfer_sender_context_status_stage_time' in chunk_core
        assert 'hop_xfer_sender_context_status_file_phase' in engine_adapter
        assert 'hop_xfer_sender_context_status_stage_time' in engine_adapter
        assert 'hop_xfer_sender_ack_wait' in engine_adapter
        assert 'hop_xfer_sender_engine_adapter_run(&ops)' in protocol
        assert 'hop_xfer_sender_run_files' not in protocol
        assert 'hop_xfer_sender_run_image' not in protocol
        commit_wait_ack=extract(engine_adapter,'commit_wait_ack')
        assert 'state->socket_handle' in commit_wait_ack
        assert 'state->epoch' in commit_wait_ack
        assert 'hop_xfer_sender_ack_wait' in commit_wait_ack
        commit_send=extract(protocol,'sender_commit_send_done')
        assert 'send_small_with_context(&job->sender_context' in commit_send
        assert 'HOP_MSG_XFER_DONE' in commit_send
        abort_send=extract(protocol,'send_abort_msg_with_context')
        assert 'send_small_with_context(context' in abort_send
        assert 'send_abort_msg_with_context(&call->job->sender_context' in worker
        assert 'hop_xfer_sender_engine_adapter_run_commit(&ops)' in worker
        assert 'hop_xfer_sender_get_terminal_decision' not in thread and 'completion_path' in flow_core

    # Shared CUI task selection is keyed by Task ID, not row position.
    transfer_ui=(ROOT/'src/ui/ui_page_transfer.c').read_text(encoding='utf-8')
    common=r"""
#include "xfer_task.h"
#include "i18n.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define T(id) hop_tr(HOP_STR_##id)
typedef struct {
    hop_xfer_task_snapshot tasks[8];
    int task_count;
} hopdesk_ui_model;
typedef struct {
    hopdesk_ui_model model;
    hop_xfer_task_id selected_task;
} hopdesk_ui_state;
static hopdesk_ui_state g_ui;
"""
    main=r"""
int main(void) {
    g_ui.model.task_count=3;
    g_ui.model.tasks[0].id=101;
    g_ui.model.tasks[1].id=202;
    g_ui.model.tasks[2].id=303;
    g_ui.selected_task=202;
    assert(selected_task() && selected_task()->id==202);

    /* Reordering rows must not change the selected task identity. */
    hop_xfer_task_snapshot tmp=g_ui.model.tasks[0];
    g_ui.model.tasks[0]=g_ui.model.tasks[2];
    g_ui.model.tasks[2]=tmp;
    assert(selected_task() && selected_task()->id==202);

    /* If the selected task disappears, selection safely falls back to the
     * first current task; an empty list returns NULL. */
    g_ui.model.tasks[1]=g_ui.model.tasks[2];
    g_ui.model.task_count=2;
    assert(selected_task() && selected_task()->id==303);
    g_ui.model.task_count=0;
    assert(selected_task()==NULL);

    hop_i18n_set_lang(HOP_LANG_ZH_CN);
    assert(strcmp(task_state_text(HOP_XFER_TASK_COMPLETED),"已完成")==0);
    assert(strcmp(task_state_text(HOP_XFER_TASK_CANCELLED),"已取消")==0);
    assert(strcmp(task_state_text(HOP_XFER_TASK_INTERRUPTED),"已中断")==0);
    hop_i18n_set_lang(HOP_LANG_EN);
    assert(strcmp(task_state_text(HOP_XFER_TASK_COMPLETED),"Completed")==0);
    assert(strcmp(task_state_text(HOP_XFER_TASK_CANCELLED),"Cancelled")==0);
    assert(strcmp(task_state_text(HOP_XFER_TASK_INTERRUPTED),"Interrupted")==0);
    puts("PASS: shared UI selection follows Task ID through reordering and stale rows");
    return 0;
}
"""
    code=common+'\n'.join(extract(transfer_ui,n) for n in ['selected_task','task_state_text'])+main
    run('task_list_selection_shared',code,['src/core/i18n.c'])

    # Cancellation and history remain in the shared page and route through
    # platform operations without reintroducing platform-owned list widgets.
    assert 'g_ui.ops->cancel_task(g_ui.cancel_confirm_task)' in transfer_ui
    assert 'g_ui.ops->retry_file(g_ui.model.file_batch, g_ui.selected_file)' in transfer_ui
    assert 'g_ui.model.history_count' in transfer_ui and 'g_ui.model.history_total' in transfer_ui
    assert '"hopdesk-transfer-history"' in transfer_ui

    # Manager-owned disconnect timer must be receive-only, monotonic, and reset
    # by reconnect (including clock rollback); no reservation is independently
    # released until the task owner terminates the task.
    timer_fixture=r"""
#include "xfer_task.h"
#include <assert.h>
#include <stdio.h>
uint64_t hop_wallclock_ms(void){return 1700000000000ull;}
int main(void) {
 hop_xfer_task rx={0},tx={0};hop_xfer_task_audit audit;
 assert(hop_xfer_task_init_classified(&rx,0,0,17,HOP_XFER_DIR_RECEIVE,HOP_TASK_KIND_FILES));
 assert(hop_xfer_task_init_classified(&tx,0,0,17,HOP_XFER_DIR_SEND,HOP_TASK_KIND_FILES));
 assert(hop_xfer_task_reserve_job(&rx)&&hop_xfer_task_reserve_job(&tx));
 assert(hop_xfer_task_set_state(&rx,HOP_XFER_TASK_ACTIVE)&&hop_xfer_task_set_state(&tx,HOP_XFER_TASK_ACTIVE));
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,0,0,100));
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,0,99,100));
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,1,101,100));
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,0,150,100));
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,0,140,100));
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,0,239,100));
 assert(hop_xfer_task_rx_disconnect_expired(&rx,0,240,100));
 assert(!hop_xfer_task_request_cancel(rx.id)); /* expiry claimed first */
 assert(!hop_xfer_task_rx_disconnect_expired(&tx,0,1000,1));
 assert(hop_xfer_task_reconcile(&audit) && !audit.mismatches && audit.jobs==2);
 assert(hop_xfer_task_finish(&rx,HOP_XFER_TASK_INTERRUPTED));
 assert(hop_xfer_task_reconcile(&audit) && !audit.mismatches && audit.jobs==1);
 assert(!hop_xfer_task_rx_disconnect_expired(&rx,0,500,1));
 assert(hop_xfer_task_finish(&tx,HOP_XFER_TASK_COMPLETED));
 hop_xfer_task_dispose(&rx);hop_xfer_task_dispose(&tx);
 assert(hop_xfer_task_reconcile(&audit) && !audit.mismatches && !audit.jobs);
 puts("PASS: manager-owned receiver timeout, reconnect reset, clock rollback and reservations");return 0;
}
"""
    run('task_disconnect_timer',timer_fixture,['src/core/xfer_budget.c','src/core/xfer_task.c'],threads=True)

    # Cancellation and DONE completion share one manager lock. Exactly one
    # contender must claim the terminal transition; the loser cannot win later.
    if os.name != 'nt':
        race_fixture=r"""
#include "xfer_task.h"
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
uint64_t hop_wallclock_ms(void){return 1700000000000ull;}
static hop_xfer_task task;
static pthread_mutex_t gate_lock=PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t gate_cond=PTHREAD_COND_INITIALIZER;
static int ready,go,completion_won,cancel_won;
static void await_gate(void){pthread_mutex_lock(&gate_lock);ready++;if(ready==3){go=1;pthread_cond_broadcast(&gate_cond);}while(!go)pthread_cond_wait(&gate_cond,&gate_lock);pthread_mutex_unlock(&gate_lock);}
static void *complete(void *unused){(void)unused;await_gate();completion_won=hop_xfer_task_begin_completion(&task);return NULL;}
static void *cancel(void *unused){(void)unused;await_gate();cancel_won=hop_xfer_task_request_cancel(task.id);return NULL;}
int main(void){
 for(unsigned i=0;i<500;i++){
  task=(hop_xfer_task){0};completion_won=cancel_won=0;
  assert(hop_xfer_task_init_classified(&task,0,0,i+1,HOP_XFER_DIR_RECEIVE,HOP_TASK_KIND_FILES));
  assert(hop_xfer_task_reserve_job(&task));
  assert(hop_xfer_task_set_state(&task,HOP_XFER_TASK_ACTIVE));
  pthread_mutex_lock(&gate_lock);ready=0;go=0;pthread_mutex_unlock(&gate_lock);
  pthread_t a,b;assert(pthread_create(&a,NULL,complete,NULL)==0);
  assert(pthread_create(&b,NULL,cancel,NULL)==0);
  await_gate();pthread_join(a,NULL);pthread_join(b,NULL);
  assert(completion_won+cancel_won==1);
  assert(!hop_xfer_task_request_cancel(task.id) || cancel_won);
  assert(hop_xfer_task_finish(&task,cancel_won?HOP_XFER_TASK_CANCELLED:HOP_XFER_TASK_COMPLETED));
  hop_xfer_task_dispose(&task);
 }
 hop_xfer_task_audit audit;assert(hop_xfer_task_reconcile(&audit)&&!audit.mismatches&&!audit.jobs);
 puts("PASS: 500 concurrent receive cancellation vs DONE completion races");return 0;
}
"""
        run('task_cancel_completion_race',race_fixture,['src/core/xfer_budget.c','src/core/xfer_task.c'],threads=True)


    run('task_history',(ROOT/'tests/task_history_tests.c').read_text(encoding='utf-8'),['src/core/xfer_budget.c','src/core/xfer_task.c'],threads=True)

    assert 'hopdesk-transfer-history' in ui
    assert 'hop_xfer_task_history_record history[HOPDESK_UI_HISTORY_CAP]' in (ROOT/'src/ui/hopdesk_ui.h').read_text(encoding='utf-8')

    for platform,source_name in [('win','clipboard.c'),('mac','clipboard.m')]:
        clipboard_source=(ROOT/f'src/{platform}/{source_name}').read_text(encoding='utf-8')
        paste_module=(ROOT/f'src/{platform}/clipboard_paste.inc').read_text(encoding='utf-8')
        offer_module=(ROOT/f'src/{platform}/clipboard_offer.inc').read_text(encoding='utf-8')
        assert '#include "clipboard_paste.inc"' in clipboard_source
        assert '#include "clipboard_offer.inc"' in clipboard_source
        assert 'clip_send_offer' in offer_module and 'clip_publish_local' in offer_module
        assert 'clip_send_paste_failed' in paste_module
        assert 'clip_complete_remote_paste' in paste_module or 'clipboard_complete_remote_paste' in paste_module

    # A paste request cannot be replayed as a generic transfer: that would
    # discard destination/version context and may overwrite the peer clipboard.
    retry_fixture=(ROOT/'tests/retry_guard_fixture.c.in').read_text(encoding='utf-8')
    for platform in ['win','mac']:
        sender=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        fixture=retry_fixture.replace('@RETRY@',extract(sender,'xfer_retry_file'))
        if platform=='win':fixture='#define FIXTURE_WINDOWS 1\n'+fixture
        run('retry_guard_'+platform,fixture,[])

    # Receive writer queues trim their reusable buffer pool after every drain.
    for platform in ['win','mac']:
        writer=(ROOT/f'src/{platform}/xfer_writer_queue.c').read_text(encoding='utf-8')
        drain=extract(writer,'hop_writer_queue_drain')
        assert 'hop_xfer_buffer_pool_trim_idle_locked' in drain
        assert 'HOP_XFER_DEFAULT_RX_POOL_RETAIN_BYTES' in drain

    # The shared Core queue policy is production-linked by both platform workers.
    queue_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
    queue_header=(ROOT/'src/core/xfer_sender_worker.h').read_text(encoding='utf-8')
    queue_tests=(ROOT/'tests/xfer_sender_queue_tests.c').read_text(encoding='utf-8')
    assert 'hop_xfer_sender_queue_push_back' in queue_core
    assert 'hop_xfer_sender_queue_push_front' in queue_core
    assert 'hop_xfer_sender_queue_detach_all' in queue_core
    assert 'hop_xfer_sender_queue_contains_batch' in queue_core
    assert 'hop_xfer_sender_queue_take_cancelled' in queue_core
    assert 'hop_xfer_sender_queue_take_head' in queue_core
    assert 'now_ms >= give_up_at' in queue_core
    assert 'retry_at_ms(ops->user, node) <= now_ms' in queue_core
    assert 'HOP_XFER_SENDER_QUEUE_READY' in queue_header
    assert 'HOP_XFER_SENDER_QUEUE_EXPIRED' in queue_header
    assert 'test_cancelled_middle_and_tail' in queue_tests
    assert 'test_head_readiness_and_fifo' in queue_tests
    assert 'test_front_insert_lookup_and_detach' in queue_tests
    assert 'test_expiry_while_offline' in queue_tests
    scheduler_core=queue_core
    scheduler_header=queue_header
    scheduler_tests=(ROOT/'tests/xfer_sender_scheduler_tests.c').read_text(encoding='utf-8')
    active_core=queue_core
    active_header=queue_header
    active_tests=(ROOT/'tests/xfer_sender_active_job_tests.c').read_text(encoding='utf-8')
    abort_fixture=(ROOT/'tests/receive_abort_fixture.c.in').read_text(encoding='utf-8')
    context_adapter=(ROOT/'src/core/xfer_sender_context.c').read_text(encoding='utf-8')
    context_adapter_header=(ROOT/'src/core/xfer_sender_context.h').read_text(encoding='utf-8')
    context_adapter_tests=(ROOT/'tests/xfer_sender_context_adapter_tests.c').read_text(encoding='utf-8')
    assert 'hop_xfer_sender_scheduler_wait_next' in scheduler_core
    assert 'hop_xfer_sender_queue_take_cancelled' in scheduler_core
    assert 'hop_xfer_sender_queue_take_head' in scheduler_core
    assert 'wait_for_work_locked' in scheduler_header
    assert 'test_offline_wait_refreshes_peer_before_selection' in scheduler_tests
    assert 'test_stop_after_wait_leaves_queue_owned_by_shutdown' in scheduler_tests
    assert 'hop_xfer_sender_active_job_take_cancelled_and_clear' in active_core
    assert 'hop_xfer_sender_active_job_record_peer_abort' in active_core
    assert 'hop_xfer_sender_active_job_matches' in active_core
    assert 'hop_xfer_sender_active_job_clear_if_matches' in active_header
    assert 'test_abort_is_scoped_to_active_batch' in active_tests
    assert 'hop_xfer_sender_active_job_record_peer_abort' in abort_fixture
    assert 's_x.cur_batch' not in abort_fixture and 's_x.abort_batch' not in abort_fixture
    assert 'hop_xfer_sender_context_task_cancel_requested' in context_adapter
    assert 'hop_xfer_sender_context_task_dispose' in context_adapter
    assert 'hop_xfer_sender_context_status_chunk_timed' in context_adapter
    assert 'hop_xfer_sender_context_logf' in context_adapter
    assert 'hop_xfer_sender_context_task_bind_session' in context_adapter_header
    assert 'test_task_lifecycle_forwarding' in context_adapter_tests
    task_core=(ROOT/'src/core/xfer_task.c').read_text(encoding='utf-8')
    budget_core=(ROOT/'src/core/xfer_budget.c').read_text(encoding='utf-8')
    task_finish=extract(task_core,'finish')
    task_dispose=extract(task_core,'hop_xfer_task_dispose')
    budget_release=extract(budget_core,'hop_xfer_budget_release')
    assert task_finish.index('hop_xfer_budget_release(&r->reservation)') < task_finish.index('r->state=state')
    assert 'if (!hop_xfer_budget_release(&r->reservation)) return 0;' in task_finish
    assert 'r->reservation.active ||' in task_dispose
    assert 'r->jobs > s_used.jobs' in budget_release
    assert 'return 0;' in budget_release
    for platform in ['win','mac']:
        worker=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        submission=(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        send_thread=extract(worker,'send_thread')
        clear_active=extract(worker,'sender_worker_clear_active_job')
        dispose_job=extract(worker,'sender_worker_dispose_job')
        job_free=extract(worker,'job_free')
        job_claim=extract(worker,'sender_job_claim_release')
        job_defer=extract(worker,'sender_job_defer_to_shutdown')
        mark_released=extract(worker,'sender_job_mark_released')
        job_lifecycle_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        requeue_front=extract(worker,'sender_worker_requeue_front')
        owner_lock='EnterCriticalSection(&s_x.lock)' if platform=='win' else 'pthread_mutex_lock(&s_x.qlock)'
        assert owner_lock in job_claim
        assert 'j->owner = XFER_JOB_OWNER_RELEASING' in job_claim
        assert owner_lock in job_defer
        assert 'j->owner == XFER_JOB_OWNER_RELEASING' in job_defer
        assert owner_lock in mark_released and 'j->owner = XFER_JOB_OWNER_RELEASED' in mark_released
        assert 'hop_xfer_sender_job_release(' in job_free
        assert 'job_claim_for_release' not in job_free and 'job_release_task_resources' not in job_free
        assert job_lifecycle_core.index('if (!o->claim') < job_lifecycle_core.index('if (!job_release_resources(v)')
        assert job_lifecycle_core.index('job_release_resources(v)') < job_lifecycle_core.index('hop_xfer_sender_context_task_dispose')
        assert job_lifecycle_core.index('hop_xfer_sender_context_task_dispose') < job_lifecycle_core.index('if (!o->mark_released')
        assert job_lifecycle_core.index('if (!o->mark_released') < job_lifecycle_core.index('o->free_storage(o->user')
        assert requeue_front.index(owner_lock) < requeue_front.index('call->job->owner')
        assert 'hop_xfer_sender_active_job_clear_if_matches' in requeue_front
        assert requeue_front.index('hop_xfer_sender_active_job_clear_if_matches') < requeue_front.index('call->job->owner=XFER_JOB_OWNER_QUEUE')
        assert 'call->job=NULL' in dispose_job
        transport=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        init=extract(transport,'xfer_init')
        assert init.index('if (s_x.sync_initialized)') < init.index('memset(&s_x')
        connected=extract(transport,'xfer_connected')
        busy=extract(transport,'xfer_busy')
        cancel=extract(transport,'xfer_cancel')
        cancel_task=extract(transport,'xfer_cancel_task')
        if platform=='win':
            lifecycle_read='AcquireSRWLockShared(&s_x_lifecycle_lock)'
            lifecycle_unlock='ReleaseSRWLockShared(&s_x_lifecycle_lock)'
        else:
            lifecycle_read='pthread_rwlock_rdlock(&s_x_lifecycle_lock)'
            lifecycle_unlock='pthread_rwlock_unlock(&s_x_lifecycle_lock)'
        assert lifecycle_read in connected and lifecycle_unlock in connected
        assert connected.index(lifecycle_read) < connected.index('xfer_platform_connected_locked')
        for entry in (busy,cancel,cancel_task):
            assert lifecycle_read in entry and lifecycle_unlock in entry
            assert entry.index(lifecycle_read) < entry.index('s_x.sync_initialized')
        connected_guard=extract(transport,'xfer_platform_connected_locked')
        assert 's_x.sync_initialized' in connected_guard and 's_x.shutting_down' in connected_guard
        submit=(ROOT/f'src/{platform}/xfer_submit.c').read_text(encoding='utf-8')
        kick=extract(submit,'xfer_kick')
        kick_try='TryAcquireSRWLockShared(&s_x_lifecycle_lock)' if platform=='win' else 'pthread_rwlock_tryrdlock(&s_x_lifecycle_lock)'
        assert kick_try in kick and lifecycle_unlock in kick
        assert kick.index(kick_try) < kick.index('s_x.sync_initialized') < kick.index(lifecycle_unlock)
        assert 'if (!TryAcquireSRWLockShared' in kick if platform=='win' else 'if (pthread_rwlock_tryrdlock' in kick
        if platform=='win':
            listening=extract(submit,'xfer_listening')
            assert lifecycle_read in listening and lifecycle_unlock in listening
            assert listening.index(lifecycle_read) < listening.index('s_x.sync_initialized')
        receive=(ROOT/f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
        protocol=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
        internal=(ROOT/f'src/{platform}/xfer_sender_internal.h').read_text(encoding='utf-8')
        assert 's_x.' not in receive
        assert 'xfer_sender_internal.h' not in receive
        assert '#include "../core/xfer_sender_worker.h"' in internal
        assert 'hop_xfer_sender_active_job active_job' in internal
        assert 'hop_xfer_sender_active_job_cancel_target' in transport
        assert 'hop_xfer_sender_active_job_is_active' in transport
        assert 'hop_xfer_sender_active_job_matches' in submission
        assert 'hop_xfer_sender_active_job_begin' in worker
        assert 'hop_xfer_sender_active_job_take_cancelled_and_clear' in worker
        assert 'hop_xfer_sender_active_job_clear_if_matches' in clear_active
        assert dispose_job.index('sender_worker_clear_active_job') < dispose_job.index('job_free')
        assert 'sender_worker_clear_active_job(call->job)' in dispose_job
        assert 'hop_xfer_sender_active_job_record_peer_abort' in transport
        assert 'hop_xfer_sender_active_job_reset_peer_abort' in transport
        assert 'active_job.abort_batch' in protocol
        assert '#include "../core/xfer_sender_context.h"' in internal
        assert 'hop_xfer_sender_context_job_cancel_requested(' in protocol
        assert 'hop_xfer_sender_context_task_cancel_requested(' in worker
        assert 'hop_xfer_sender_context_task_dispose(' in job_lifecycle_core
        assert 'hop_xfer_sender_context_status_end(' in job_lifecycle_core
        assert 'sender_task_cancel_requested(' not in protocol+worker
        assert 'sender_status_end(' not in protocol+worker
        assert 's_x.cur_batch' not in transport+worker+receive
        assert 's_x.cur_task_id' not in transport+worker+receive
        assert 's_x.abort_batch' not in transport+worker+receive
        assert 's_x.abort_reason' not in transport+worker+receive
        assert 's_x.cur_batch' not in submission
        worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
        assert 'hop_xfer_sender_scheduler_wait_next' in worker_core
        assert 'hop_xfer_sender_queue_take_head' not in worker
        assert 'queue_unlink' not in worker
        transport=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        thread_adapter=(ROOT/f'src/{platform}/xfer_sender_threads.c').read_text(encoding='utf-8')
        if platform=='win':
            assert 'CreateThread(' not in transport
            assert 'hop_win_sender_threads_start' in transport
            assert 'CreateThread(' in thread_adapter and 'WaitForSingleObject(' in thread_adapter
        else:
            assert 'pthread_create(' not in transport
            assert 'pthread_join(' not in transport
            assert 'hop_mac_sender_threads_start' in transport
            assert 'pthread_create(' in thread_adapter and 'pthread_join(' in thread_adapter

    # Native owner claim/defer adapters and the shared release transaction are
    # covered by the dedicated Sender Job Lifecycle test target. The former
    # extracted-function harness depended on the removed platform job_free
    # state machine and is retired after the Core migration.
    owner_platform='win' if os.name=='nt' else 'mac'

    # Execute both production shutdown entry points with native lock/event
    # primitives and failures injected at join, Job drain, Writer stop and
    # audit. Writer stop must succeed before resetting Receiver state.
    shutdown_source=(ROOT/f'src/{owner_platform}/xfer.c').read_text(encoding='utf-8')
    shutdown_function=extract(shutdown_source,'xfer_shutdown')
    retry_paths_function=extract(shutdown_source,'retry_paths_clear')
    receiver_source=(ROOT/f'src/{owner_platform}/xfer_receive.c').read_text(encoding='utf-8')
    receiver_stop_function=extract(receiver_source,'xfer_receive_stop')
    shutdown_prefix=r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "xfer_tracking.h"
#define HOP_LOG_ERROR 1
#define HOP_LOG_WARN 2
static int join_failures=1, drain_failures=1, writer_failures=1, audit_failures=1;
static unsigned join_calls, drain_calls, reset_calls, writer_calls, audit_calls;
static unsigned wake_calls, ack_destroy_calls, history_close_calls;
#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
typedef uintptr_t SOCKET;
#define INVALID_SOCKET ((SOCKET)-1)
#define SD_BOTH 2
typedef struct {
    CRITICAL_SECTION lock;
    SOCKET client;
    HANDLE stop, q_evt, rate_timer;
    int sync_initialized, shutting_down, sender_threads;
} shutdown_state;
static shutdown_state s_x;
static CRITICAL_SECTION s_txlock;
static SRWLOCK s_x_lifecycle_lock=SRWLOCK_INIT;
static SRWLOCK s_status_lock=SRWLOCK_INIT;
static hop_xfer_tracking s_send_status,s_receive_status;
static void **s_retry_paths;
static int s_retry_path_count;
static int shutdown(SOCKET socket_handle,int how) {
    (void)socket_handle; (void)how;
    return 0;
}
static int hop_win_sender_threads_join(void *threads,DWORD timeout_ms,int *joined) {
    (void)threads;
    assert(timeout_ms==3000);
    join_calls++;
    if (join_failures) { join_failures--; *joined=0; return 0; }
    *joined=1;
    return 1;
}
static void shutdown_fixture_init(void) {
    InitializeCriticalSection(&s_x.lock);
    InitializeCriticalSection(&s_txlock);
    s_x.stop=CreateEventW(NULL,TRUE,FALSE,NULL);
    s_x.q_evt=CreateEventW(NULL,FALSE,FALSE,NULL);
    assert(s_x.stop && s_x.q_evt);
    s_x.client=INVALID_SOCKET;
    s_x.sync_initialized=1;
}
#else
#include <pthread.h>
#include <stdatomic.h>
#define SHUT_RDWR 2
typedef struct {
    pthread_mutex_t slock, qlock;
    pthread_cond_t qcond;
    _Atomic int stop;
    int sock;
    int sync_initialized, shutting_down, sender_threads;
} shutdown_state;
static shutdown_state s_x;
static pthread_rwlock_t s_x_lifecycle_lock=PTHREAD_RWLOCK_INITIALIZER;
static pthread_mutex_t s_status_lock=PTHREAD_MUTEX_INITIALIZER;
static hop_xfer_tracking s_send_status,s_receive_status;
static void **s_retry_paths;
static int s_retry_path_count;
static int shutdown(int socket_fd,int how) {
    (void)socket_fd; (void)how;
    return 0;
}
static int hop_mac_sender_threads_join(void *threads) {
    (void)threads;
    join_calls++;
    if (join_failures) { join_failures--; return 0; }
    return 1;
}
static void shutdown_fixture_init(void) {
    assert(pthread_mutex_init(&s_x.slock,NULL)==0);
    assert(pthread_mutex_init(&s_x.qlock,NULL)==0);
    assert(pthread_cond_init(&s_x.qcond,NULL)==0);
    atomic_init(&s_x.stop,0);
    s_x.sock=-1;
    s_x.sync_initialized=1;
}
#endif
static void sender_context_wake_ack(void) { wake_calls++; }
static int sender_shutdown_drain_jobs(void) {
    drain_calls++;
    if (drain_failures) { drain_failures--; return 0; }
    return 1;
}
static int s_rx;
static int s_rx_initialized;
static int wq_stop(void) {
    writer_calls++;
    if (writer_failures) { writer_failures--; return 0; }
    return 1;
}
static void rx_reset(int *state) {
    assert(state == &s_rx);
    reset_calls++;
}
static int xfer_shutdown_task_audit(void) {
    audit_calls++;
    if (audit_failures) { audit_failures--; return 0; }
    return 1;
}
static void sender_context_ack_destroy(void) { ack_destroy_calls++; }
static void hop_xfer_task_history_store_close(void) { history_close_calls++; }
static void hop_log(int level,const char *format, ...) { (void)level; (void)format; }
'''
    shutdown_main=r"""
int main(void) {
    shutdown_fixture_init();

    /* Join timeout: no queue drain, Receiver reset, or native destruction. */
    assert(!xfer_shutdown());
    assert(s_x.sync_initialized && s_x.shutting_down);
    assert(join_calls==1 && !drain_calls && !reset_calls && !writer_calls);
    assert(!audit_calls && !ack_destroy_calls && !history_close_calls);
#if defined(_WIN32)
    assert(WaitForSingleObject(s_x.stop,0)==WAIT_OBJECT_0);
    assert(s_x.stop && s_x.q_evt);
#else
    assert(atomic_load_explicit(&s_x.stop,memory_order_acquire)==1);
#endif

    /* Job drain failure: all thread state remains joined but shared state lives. */
    assert(!xfer_shutdown());
    assert(join_calls==2 && drain_calls==1);
    assert(!reset_calls && !writer_calls && !audit_calls);
    assert(!ack_destroy_calls && !history_close_calls && s_x.sync_initialized);

    /* Writer stop failure: keep Receiver state alive for the next attempt. */
    assert(!xfer_shutdown());
    assert(join_calls==3 && drain_calls==2 && !reset_calls && writer_calls==1);
    assert(!audit_calls && !ack_destroy_calls && !history_close_calls);
    assert(s_x.sync_initialized);

    /* Final audit failure: ACK/history/locks must still remain alive. */
    assert(!xfer_shutdown());
    assert(join_calls==4 && drain_calls==3 && reset_calls==1 && writer_calls==2);
    assert(audit_calls==1 && !ack_destroy_calls && !history_close_calls);
    assert(s_x.sync_initialized);

    /* A later retry finishes cleanup exactly once. */
    assert(xfer_shutdown());
    assert(join_calls==5 && drain_calls==4 && reset_calls==2 && writer_calls==3);
    assert(audit_calls==2 && ack_destroy_calls==1 && history_close_calls==1);
    assert(wake_calls==5 && !s_x.sync_initialized);
#if defined(_WIN32)
    assert(!s_x.stop && !s_x.q_evt && !s_x.rate_timer);
#endif

    /* Shutdown after successful teardown is idempotent and touches no dead lock. */
    assert(xfer_shutdown());
    assert(join_calls==5 && drain_calls==4 && reset_calls==2 && writer_calls==3);
    assert(audit_calls==2 && ack_destroy_calls==1 && history_close_calls==1);
    puts("PASS: production xfer_shutdown retains native state across Join, Job drain, Writer stop, and audit failures; retry and idempotent close succeed");
    return 0;
}
"""
    run('sender_shutdown_orchestration_retry',
        shutdown_prefix+retry_paths_function+'\n'+receiver_stop_function+'\n'+shutdown_function+'\n'+shutdown_main,
        ['src/core/xfer_tracking.c'], threads=(owner_platform=='mac'))

    worker_core=(ROOT/'src/core/xfer_sender_worker.c').read_text(encoding='utf-8')
    worker_header=(ROOT/'src/core/xfer_sender_worker.h').read_text(encoding='utf-8')
    retry_core=worker_core
    retry_header=worker_header
    retry_tests=(ROOT/'tests/xfer_sender_retry_tests.c').read_text(encoding='utf-8')
    assert 'hop_xfer_sender_plan_retry' in retry_core
    assert 'retry_add_saturating' in retry_core
    assert 'HOP_XFER_SENDER_RETRY_SCHEDULED' in retry_header
    assert 'HOP_XFER_SENDER_RETRY_EXHAUSTED' in retry_header
    assert 'test_initial_and_repeated_retry' in retry_tests
    assert 'test_attempt_and_deadline_exhaustion' in retry_tests
    assert 'test_saturating_deadlines_and_invalid_input' in retry_tests
    worker_tests=(ROOT/'tests/xfer_sender_worker_tests.c').read_text(encoding='utf-8')
    assert 'hop_xfer_sender_worker_run' in worker_core
    assert 'hop_xfer_sender_scheduler_wait_next' in worker_core
    assert 's_x' not in worker_core and 's_rx' not in worker_core
    assert 'test_ready' in worker_tests and 'test_expired_cancel' in worker_tests
    assert 'test_invalid_view_clears_active' in worker_tests
    assert 'if (v.task && v.task->id) o->clear_active' in worker_core
    for platform in ['win','mac']:
        worker=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        send_thread=extract(worker,'send_thread')
        assert 'hop_xfer_sender_worker_run' in send_thread
        assert 'for (;;)' not in send_thread
        assert 'HOP_XFER_TASK_ACTIVE' not in send_thread
        assert 'job_bind_session' not in worker
        xfer=(ROOT/f'src/{platform}/xfer.c').read_text(encoding='utf-8')
        assert 'job_bind_session' not in xfer
        internal=(ROOT/f'src/{platform}/xfer_sender_internal.h').read_text(encoding='utf-8')
        assert 'job_bind_session' not in internal

    worker_flow_core=worker_core
    assert 'hop_xfer_sender_plan_retry' in worker_flow_core
    for platform in ['win','mac']:
        worker=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        assert 'hop_xfer_sender_worker_finish_job' in worker
        assert 'hop_xfer_sender_plan_retry' not in worker

    lifecycle_core=worker_core
    lifecycle_header=worker_header
    lifecycle_tests=(ROOT/'tests/xfer_sender_lifecycle_tests.c').read_text(encoding='utf-8')
    assert 'hop_xfer_sender_get_terminal_decision' in lifecycle_core
    assert 'HOP_XFER_SENDER_JOB_COMMIT_UNKNOWN' in lifecycle_core
    assert 'HOP_XFER_SENDER_JOB_COMMIT_REJECTED' in lifecycle_core
    assert 'hop_xfer_sender_terminal_decision' in lifecycle_header
    assert 'expect(HOP_XFER_SENDER_JOB_COMMIT_REJECTED' in lifecycle_tests
    assert 'expect(HOP_XFER_SENDER_JOB_COMMIT_UNKNOWN' in lifecycle_tests
    assert 'HOP_XFER_TASK_INTERRUPTED' in lifecycle_tests
    assert 'Cancelled by receiver' in lifecycle_tests
    assert 'hop_xfer_sender_get_terminal_decision' in worker_flow_core
    for platform in ['win','mac']:
        worker=(ROOT/f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')+'\n'+(ROOT/f'src/{platform}/xfer_sender_worker_adapter.c').read_text(encoding='utf-8')
        assert 'hop_xfer_sender_worker_finish_job' in worker
        assert 'hop_xfer_sender_get_terminal_decision' not in worker

    win_main=(ROOT/'src/win/win_main.c').read_text(encoding='utf-8')
    assert win_main.index('clip_shutdown(g_app.hwnd)') < win_main.index('net_server_stop(g_app.net)') < win_main.rindex('xfer_shutdown()')

    # macOS control workers can call xfer_kick during disconnect handling;
    # they must be joined before xfer_shutdown destroys transfer synchronization.
    mac_main=(ROOT/'src/mac/main.c').read_text(encoding='utf-8')
    mac_transport=(ROOT/'src/mac/net_client_transport.inc').read_text(encoding='utf-8')
    assert mac_main.index('clipboard_shutdown()') < mac_main.index('net_loop_shutdown()') < mac_main.rindex('xfer_shutdown()')
    assert 'pthread_detach' not in mac_transport
    assert 'pthread_join(s_net_thread' in mac_transport
    assert 'pthread_join(s_control_sender_thread' in mac_transport

    # Clipboard image-work Tasks own image-temp Reservations independently
    # of sender Jobs. Failed release/dispose must retain an explicit owner.
    for platform in ['win','mac']:
        clip=(ROOT/f'src/{platform}/clipboard.c').read_text(encoding='utf-8') if platform=='win' else (ROOT/'src/mac/clipboard.m').read_text(encoding='utf-8')
        clip_header=(ROOT/'src/win/app.h').read_text(encoding='utf-8') if platform=='win' else (ROOT/'src/mac/mac_app.h').read_text(encoding='utf-8')
        clip_shutdown=extract(clip,'clip_shutdown' if platform=='win' else 'clipboard_shutdown')
        finish_attempt=extract(clip,'image_work_task_finish_attempt')
        retry_pending=extract(clip,'image_work_retry_pending')
        owner_type='clip_image_task_owner' if platform=='win' else 'image_work_task_owner'
        assert owner_type in clip and 's_pending_image_tasks' in clip
        assert 'hop_xfer_task_release_image_temp' in finish_attempt
        assert 'hop_xfer_task_is_terminal' in finish_attempt and 'hop_xfer_task_finish' in finish_attempt
        assert 'hop_xfer_task_dispose' in finish_attempt
        assert 'return 0;' in finish_attempt and 'return !task->initialized && !task->id;' in finish_attempt
        assert 'image_work_retry_pending' in clip_shutdown and 'return 0;' in clip_shutdown
        if platform=='win':
            assert 'WaitForSingleObject(s_image_thread' in clip_shutdown
            assert re.search(r'int\s+clip_shutdown\s*\(HWND hwnd\);', clip_header)
            assert 'while (!clip_shutdown(g_app.hwnd)) Sleep(100)' in win_main
        else:
            assert 'dispatch_group_wait(s_paste_group' in clip_shutdown
            assert 'pthread_mutex_lock(&s_offer_lock)' in retry_pending
            assert re.search(r'int\s+clipboard_shutdown\s*\(void\);', clip_header)
            assert 'while (!clipboard_shutdown()) usleep(100000)' in mac_main

    # hop_xfer_tracking embeds 8192 file records with 1024-byte paths
    # (~8 MiB). Keep these fixtures off Windows' default 1 MiB thread stack.
    core_tests=(ROOT/'tests/core_tests.c').read_text(encoding='utf-8')
    for name in ['test_xfer_tracking_stage_timing','test_xfer_tracking_speed_and_eta']:
        body=extract(core_tests,name)
        assert not re.search(r'(?m)^\s*(?:const\s+)?hop_xfer_tracking\s+\w+\s*;',body), (
            name+' must not place the multi-megabyte tracking object on the stack'
        )


    # Clipboard policy has one state owner and direct domain operations.
    clip_core=(ROOT/'src/core/xfer_clipboard_txn.c').read_text(encoding='utf-8')
    clip_header=(ROOT/'src/core/xfer_clipboard_txn.h').read_text(encoding='utf-8')
    assert not (ROOT/'src/core/xfer_clipboard_coord.c').exists()
    assert not (ROOT/'src/core/xfer_clipboard_coord.h').exists()
    for forbidden in ['hop_clip_action','hop_clip_outcome','HOP_CLIP_ACT_','_txn_coord_']:
        assert forbidden not in clip_core+clip_header
    for api in ['hop_clipboard_remote_offer','hop_clipboard_offer_clear','hop_clipboard_paste_request',
                'hop_clipboard_begin_paste','hop_clipboard_complete_paste','hop_clipboard_paste_apply',
                'hop_clipboard_link_state','hop_clipboard_retire_offers','hop_clipboard_consume_offers',
                'hop_clipboard_publish_local_offer']:
        assert api in clip_core and api in clip_header
    assert 'HOP_CLIPBOARD_TXN_SEEN_REQUESTS' in clip_header
    for platform,main_name in [('win','clipboard.c'),('mac','clipboard.m')]:
        main=(ROOT/f'src/{platform}/{main_name}').read_text(encoding='utf-8')
        offer=(ROOT/f'src/{platform}/clipboard_offer.inc').read_text(encoding='utf-8')
        paste=(ROOT/f'src/{platform}/clipboard_paste.inc').read_text(encoding='utf-8')
        assert 'xfer_clipboard_txn.h' in main
        assert 'hop_clipboard_publish_local_offer' in offer
        assert 'hop_clipboard_retire_offers' in offer and 'hop_clipboard_consume_offers' in offer
        assert 'hop_clipboard_link_state' in paste
        assert 'hop_clipboard_paste_apply' in main
        for api in ['hop_clipboard_remote_offer','hop_clipboard_offer_clear','hop_clipboard_begin_paste',
                    'hop_clipboard_paste_request','hop_clipboard_complete_paste']:
            assert api in paste
        assert 'hop_clip_action' not in main+offer+paste
        assert 'hop_clip_outcome' not in main+offer+paste
        assert 's_seen_paste_requests' not in paste and 's_offer_request_seq' not in paste

    print('All targeted regressions passed.',flush=True)

# Mouse click-state regression: the shared tracker is used by the Windows
# low-level hook, and the Quartz injector must preserve the count end-to-end.
mouse_core = (ROOT / 'src/core/mouse_click.c').read_text(encoding='utf-8')
mouse_header = (ROOT / 'src/core/mouse_click.h').read_text(encoding='utf-8')
win_mouse = (ROOT / 'src/win/mouse_capture.c').read_text(encoding='utf-8')
mac_capture = (ROOT / 'src/mac/capture.c').read_text(encoding='utf-8')
mac_inject = (ROOT / 'src/mac/inject.c').read_text(encoding='utf-8')
mac_protocol = (ROOT / 'src/mac/net_client_protocol.inc').read_text(encoding='utf-8')
assert 'hop_mouse_click_next' in win_mouse and 'hop_mouse_click_complete' in win_mouse
assert 'GetDoubleClickTime()' in win_mouse and 'SM_CXDOUBLECLK' in win_mouse and 'SM_CYDOUBLECLK' in win_mouse
assert 'uint8_t p[3]' in win_mouse and 'net_server_send(g_app.net, HOP_MSG_MOUSE_BUTTON, p, 3)' in win_mouse
assert 'kCGMouseEventClickState' in mac_capture and 'uint8_t p[3]' in mac_capture
assert 'CGEventSetIntegerValueField(e, kCGMouseEventClickState, click_count)' in mac_inject
assert 'len >= 3 ? p[2] : 1' in mac_protocol
assert 'click_count < 1 || click_count > 3' in mac_inject
mac_statusbar = (ROOT / 'src/mac/statusbar.m').read_text(encoding='utf-8')
mac_app_header = (ROOT / 'src/mac/mac_app.h').read_text(encoding='utf-8')
assert 'void mac_cursor_restore(void);' in mac_app_header
assert '[NSCursor setHiddenUntilMouseMoves:NO]' in mac_statusbar
assert 'mac_cursor_restore();' in extract(mac_inject, 'post_move')
assert 'mac_cursor_restore();' in extract(mac_inject, 'leave_edge')
assert 'mac_cursor_restore();' in extract(mac_inject, 'inject_reset')
assert 'mac_cursor_restore();' in extract(mac_inject, 'inject_button')
assert 'mac_cursor_restore();' in extract(mac_inject, 'inject_wheel')
assert 'click_count' in mouse_core and 'hop_mouse_click_tracker' in mouse_header

# Transport latency, safety and cross-platform symmetry regressions.
win_ctrl = (ROOT / 'src/win/net_server_transport.inc').read_text(encoding='utf-8')
mac_ctrl = (ROOT / 'src/mac/net_client_transport.inc').read_text(encoding='utf-8')
win_xfer = (ROOT / 'src/win/xfer.c').read_text(encoding='utf-8')
mac_xfer = (ROOT / 'src/mac/xfer.c').read_text(encoding='utf-8')
mac_ack = (ROOT / 'src/mac/xfer_ack_coordinator.c').read_text(encoding='utf-8')
ack_wait = (ROOT / 'src/core/xfer_sender_engine_adapter.c').read_text(encoding='utf-8')
sender_engine = (ROOT / 'src/core/xfer_sender_engine.c').read_text(encoding='utf-8')

assert 'TCP_NODELAY' in extract(win_ctrl, 'server_thread')
assert 'TCP_NODELAY' in extract(win_ctrl, 'client_thread')
assert 'TCP_NODELAY' in extract(mac_ctrl, 'net_thread')
assert 'hop_encode_frame(' in extract(win_ctrl, 'sender_thread')
assert 'hop_encode_frame(' in extract(mac_ctrl, 'control_sender')
assert 'HOP_MSG_MOUSE_MOVE' in extract(mac_ctrl, 'net_send')
assert 'hop_watchdog_begin("DNS resolution"' not in win_ctrl and 'hop_watchdog_begin("DNS resolution"' not in mac_ctrl
assert 'SO_RCVBUF' in extract(win_xfer, 'xfer_data_client_thread')
assert 'SO_SNDBUF' in extract(win_xfer, 'xfer_data_client_thread')
assert 'TCP_NODELAY' in extract(win_xfer, 'xfer_data_listener_thread')
assert 'TCP_NODELAY' in extract(win_xfer, 'xfer_data_client_thread')
assert 'TCP_NODELAY' in extract(mac_xfer, 'configure_data_socket')
assert 'coalesced[' in extract(win_xfer, 'sender_context_write_frame')
assert 'coalesced[' in extract(mac_xfer, 'sender_context_write_frame')
assert 'sender_context_wake_ack()' in extract(win_xfer, 'retire_data_socket')
assert 'sender_context_wake_ack()' in extract(mac_xfer, 'retire_data_socket')
assert 'SetEvent(s_x.q_evt)' in extract(win_xfer, 'xfer_data_frame')
assert 'pthread_cond_signal(&s_x.qcond)' in extract(mac_xfer, 'xfer_data_frame')
assert 'SENDER_ACK_POLL_INTERVAL_MS 100u' in (ROOT / 'src/win/xfer_sender.c').read_text(encoding='utf-8')
assert 'SENDER_ACK_POLL_INTERVAL_MS 100u' in (ROOT / 'src/mac/xfer_sender.c').read_text(encoding='utf-8')
mac_server_loop = extract(mac_xfer, 'run_data_server')
assert 'hop_xfer_hello_bound(' in mac_server_loop and 'hop_xfer_hello_encode(' in mac_server_loop
assert mac_server_loop.index('hop_xfer_hello_bound(') < mac_server_loop.index('hop_xfer_hello_encode(')
assert 'pthread_cond_timedwait_relative_np' in mac_ack and 'CLOCK_MONOTONIC' in mac_ack
assert 'HOP_XFER_ACK_WINDOW_MAX_BYTES' in sender_engine
assert 'wait_take(context->ack_coordinator,\n                    batch, id, 0u' in ack_wait or 'batch, id, 0u' in ack_wait

# Tier-2 transfer performance, validation, long-path and image CRC regressions.
assert 'hop_decoder_new_with_limit(' in win_ctrl and 'HOP_CTRL_MAX_PAYLOAD' in win_ctrl
assert 'hop_decoder_new_with_limit(' in mac_ctrl and 'HOP_CTRL_MAX_PAYLOAD' in mac_ctrl
for platform in ['win', 'mac']:
    rx_src = (ROOT / f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
    sender_src = (ROOT / f'src/{platform}/xfer_sender.c').read_text(encoding='utf-8')
    scanner_src = (ROOT / f'src/{platform}/xfer_scanner.c').read_text(encoding='utf-8')
    assert 'hop_writer_queue_flush(' in extract(rx_src, 'rx_context_close_file')
    assert 'hop_writer_queue_drain(' in extract(rx_src, 'rx_context_status_end')
    assert 'hop_xfer_rate_feedback(&s_x.rate, ack_rtt_us, 0u)' in extract(sender_src, 'rate_feedback')
    assert 'skipped_links' in scanner_src
rx_handlers = (ROOT / 'src/core/xfer_rx_message_handlers.c').read_text(encoding='utf-8')
assert 'image_crc = hop_xfer_file_crc_step(' in extract(sender_engine, 'hop_xfer_sender_run_image')
assert 'msg.file_crc != rx->image_state.crc' in extract(rx_handlers, 'hop_xfer_rx_handle_file_end')
crc_src = (ROOT / 'src/core/crc32.c').read_text(encoding='utf-8')
assert 'static const uint32_t s_tab[256]' in crc_src and 'volatile' not in crc_src
for platform in ['win', 'mac']:
    rx_src = (ROOT / f'src/{platform}/xfer_receive.c').read_text(encoding='utf-8')
    assert 'hop_xfer_task_get_snapshot(' not in extract(rx_src, 'wq_write_time')
mac_wq = (ROOT / 'src/mac/xfer_writer_queue.c').read_text(encoding='utf-8')
assert 'char *path;' in mac_wq and 'char path[4096]' not in mac_wq
for rel_path in ['src/mac/xfer_sender_worker_adapter.c', 'src/mac/xfer_sender_threads.c', 'src/mac/xfer_writer_worker.c']:
    assert 'pthread_cond_timedwait_relative_np' in (ROOT / rel_path).read_text(encoding='utf-8')
