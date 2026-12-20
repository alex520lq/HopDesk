/* =====================================================================
 *  HopDesk - macOS Autostart (SMAppService) & Permission Integration
 * ===================================================================== */
#import <Cocoa/Cocoa.h>
#import <ApplicationServices/ApplicationServices.h>
#import <ServiceManagement/ServiceManagement.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "mac_app.h"
#include "split_ui.h"
#include "../ui/hopdesk_ui.h"

static NSString *const kLoginAgentPlistName = @"com.hopdesk.login-agent.plist";
static NSString *const kLegacyAgentLabel = @"com.hopdesk.agent";

static NSString *legacy_autostart_plist_path(void) {
    NSString *home = NSHomeDirectory();
    if (!home.length) return nil;
    return [home stringByAppendingPathComponent:@"Library/LaunchAgents/com.hopdesk.agent.plist"];
}

static int run_tool(NSString *path, NSArray<NSString *> *args) {
    NSTask *task = [NSTask new];
    task.executableURL = [NSURL fileURLWithPath:path];
    task.arguments = args;
    task.standardOutput = [NSFileHandle fileHandleWithNullDevice];
    task.standardError = [NSFileHandle fileHandleWithNullDevice];
    NSError *err = nil;
    if (![task launchAndReturnError:&err]) {
        hop_log(HOP_LOG_ERROR, "sys: failed to launch %s: %s",
                path.UTF8String, err.localizedDescription.UTF8String);
        return -1;
    }
    [task waitUntilExit];
    return task.terminationStatus;
}

static int legacy_autostart_is_enabled(void) {
    NSString *plist = legacy_autostart_plist_path();
    if (!plist.length) return 0;
    NSDictionary *dict = [NSDictionary dictionaryWithContentsOfFile:plist];
    if (![dict isKindOfClass:[NSDictionary class]]) return 0;
    NSNumber *runAtLoad = dict[@"RunAtLoad"];
    NSArray *args = dict[@"ProgramArguments"];
    return ([runAtLoad isKindOfClass:[NSNumber class]] && runAtLoad.boolValue &&
            [args isKindOfClass:[NSArray class]] && args.count > 0) ? 1 : 0;
}

static void remove_legacy_autostart(void) {
    NSString *plist = legacy_autostart_plist_path();
    NSString *target = [NSString stringWithFormat:@"gui/%u/%@", getuid(), kLegacyAgentLabel];
    (void)run_tool(@"/bin/launchctl", @[@"bootout", target]);
    if (plist.length && unlink(plist.fileSystemRepresentation) == 0) {
        hop_log(HOP_LOG_INFO, "autostart: removed legacy LaunchAgent plist %s", plist.UTF8String);
    }
}

void mac_get_app_path(char *out, size_t cap) {
    if (!out || !cap) return;
    out[0] = '\0';
    NSString *path = NSBundle.mainBundle.bundlePath;
    if (!path.length) path = NSBundle.mainBundle.executablePath;
    if (path.length) snprintf(out, cap, "%s", path.UTF8String);
}

int mac_autostart_state(void) {
    if (@available(macOS 13.0, *)) {
        SMAppService *service = [SMAppService agentServiceWithPlistName:kLoginAgentPlistName];
        switch (service.status) {
            case SMAppServiceStatusEnabled:
                return HOPDESK_UI_AUTOSTART_ON;
            case SMAppServiceStatusRequiresApproval:
                return HOPDESK_UI_AUTOSTART_NEEDS_APPROVAL;
            case SMAppServiceStatusNotRegistered:
            case SMAppServiceStatusNotFound:
            default:
                break;
        }
    }
    return legacy_autostart_is_enabled() ? HOPDESK_UI_AUTOSTART_ON : HOPDESK_UI_AUTOSTART_OFF;
}

int mac_autostart_is_enabled(void) {
    return mac_autostart_state() != HOPDESK_UI_AUTOSTART_OFF ? 1 : 0;
}

int mac_autostart_set_enabled(int enabled) {
    if (@available(macOS 13.0, *)) {
        SMAppService *service = [SMAppService agentServiceWithPlistName:kLoginAgentPlistName];
        NSError *err = nil;
        /* Always clear the legacy ~/Library/LaunchAgents plist so only one
         * launchd job owns HopDesk autostart. */
        remove_legacy_autostart();
        if (!enabled) {
            SMAppServiceStatus st = service.status;
            if (st == SMAppServiceStatusNotRegistered || st == SMAppServiceStatusNotFound) {
                hop_log(HOP_LOG_INFO, "autostart: login item already unregistered");
                return 1;
            }
            if ([service unregisterAndReturnError:&err] ||
                service.status == SMAppServiceStatusNotRegistered) {
                hop_log(HOP_LOG_INFO, "autostart: unregistered SMAppService login item");
                return 1;
            }
            hop_log(HOP_LOG_ERROR, "autostart: failed to unregister login item: %s",
                    err ? err.localizedDescription.UTF8String : "unknown error");
            return 0;
        }

        BOOL ok = [service registerAndReturnError:&err];
        SMAppServiceStatus st = service.status;
        if (ok || st == SMAppServiceStatusEnabled || st == SMAppServiceStatusRequiresApproval) {
            hop_log(HOP_LOG_INFO, "autostart: registered SMAppService login item (status=%ld)", (long)st);
            return 1;
        }
        hop_log(HOP_LOG_ERROR, "autostart: failed to register login item (status=%ld): %s",
                (long)st, err ? err.localizedDescription.UTF8String : "unknown error");
        return 0;
    }
    return 0;
}

static BOOL open_privacy_pane(NSString *pane) {
    NSString *base = @"x-apple.systempreferences:com.apple.preference.security?";
    if (@available(macOS 13.0, *))
        base = @"x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?";
    BOOL opened = [NSWorkspace.sharedWorkspace openURL:
        [NSURL URLWithString:[base stringByAppendingString:pane]]];
    if (!opened) {
        NSString *legacy = [@"x-apple.systempreferences:com.apple.preference.security?" stringByAppendingString:pane];
        opened = [NSWorkspace.sharedWorkspace openURL:[NSURL URLWithString:legacy]];
    }
    return opened;
}

int mac_permission_reset(unsigned services) {
    NSString *bundleId = NSBundle.mainBundle.bundleIdentifier;
    if (!bundleId.length) bundleId = @"com.hopdesk.app";
    int ok = 1;
    if (services & MAC_TCC_ACCESSIBILITY) {
        int rc = run_tool(@"/usr/bin/tccutil", @[@"reset", @"Accessibility", bundleId]);
        hop_log(rc == 0 ? HOP_LOG_INFO : HOP_LOG_ERROR,
                "permission: tccutil reset Accessibility %s (rc=%d)", bundleId.UTF8String, rc);
        if (rc != 0) ok = 0;
    }
    if (services & MAC_TCC_LISTEN_EVENT) {
        int rc = run_tool(@"/usr/bin/tccutil", @[@"reset", @"ListenEvent", bundleId]);
        hop_log(rc == 0 ? HOP_LOG_INFO : HOP_LOG_ERROR,
                "permission: tccutil reset ListenEvent %s (rc=%d)", bundleId.UTF8String, rc);
        if (rc != 0) ok = 0;
    }
    return ok;
}

int mac_permission_action(int action) {
    if (action == HOPDESK_UI_PERM_DIALOG) {
        mac_request_accessibility_permission();
        return 1;
    }
    if (action == HOPDESK_UI_PERM_ACCESSIBILITY) {
        NSDictionary *prompt = @{(__bridge NSString *)kAXTrustedCheckOptionPrompt: @YES};
        (void)AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)prompt);
        (void)CGRequestPostEventAccess();
        BOOL ok = open_privacy_pane(@"Privacy_Accessibility");
        hop_log(ok ? HOP_LOG_INFO : HOP_LOG_ERROR, "permission: %s Accessibility settings",
                ok ? "opened" : "failed to open");
        return ok ? 1 : 0;
    }
    if (action == HOPDESK_UI_PERM_INPUT_MONITORING) {
        (void)CGRequestListenEventAccess();
        BOOL ok = open_privacy_pane(@"Privacy_ListenEvent");
        hop_log(ok ? HOP_LOG_INFO : HOP_LOG_ERROR, "permission: %s Input Monitoring settings",
                ok ? "opened" : "failed to open");
        return ok ? 1 : 0;
    }
    if (action == HOPDESK_UI_PERM_SCREEN_AUDIO) {
        BOOL ok = open_privacy_pane(@"Privacy_ScreenCapture");
        hop_log(ok ? HOP_LOG_INFO : HOP_LOG_ERROR, "permission: %s Screen & System Audio Recording settings",
                ok ? "opened" : "failed to open");
        return ok ? 1 : 0;
    }
    if (action == HOPDESK_UI_PERM_REVEAL_APP) {
        NSString *path = NSBundle.mainBundle.bundlePath;
        if (!path.length) path = NSBundle.mainBundle.executablePath;
        if (!path.length) return 0;
        [NSWorkspace.sharedWorkspace activateFileViewerSelectingURLs:@[[NSURL fileURLWithPath:path]]];
        hop_log(HOP_LOG_INFO, "permission: revealed app in Finder: %s", path.UTF8String);
        return 1;
    }
    if (action == HOPDESK_UI_PERM_RESET_TCC) {
        int ok = mac_permission_reset(MAC_TCC_ACCESSIBILITY | MAC_TCC_LISTEN_EVENT);
        if (ok) {
            NSDictionary *prompt = @{(__bridge NSString *)kAXTrustedCheckOptionPrompt: @YES};
            (void)AXIsProcessTrustedWithOptions((__bridge CFDictionaryRef)prompt);
            (void)CGRequestPostEventAccess();
            (void)CGRequestListenEventAccess();
            (void)open_privacy_pane(@"Privacy_Accessibility");
        }
        return ok;
    }
    if (action == HOPDESK_UI_PERM_RESTART_AGENT) {
        return split_ui_restart_agent();
    }
    if (action == HOPDESK_UI_PERM_LOGIN_ITEMS) {
        if (@available(macOS 13.0, *)) {
            [SMAppService openSystemSettingsLoginItems];
            hop_log(HOP_LOG_INFO, "autostart: opened System Settings Login Items");
            return 1;
        }
        BOOL ok = [NSWorkspace.sharedWorkspace openURL:
            [NSURL URLWithString:@"x-apple.systempreferences:com.apple.LoginItems-Settings.extension"]];
        return ok ? 1 : 0;
    }
    return 0;
}
