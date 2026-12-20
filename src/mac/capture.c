/* Server input capture. All state is main-runloop-owned; net_send only queues. */
#include "mac_app.h"
#include <ApplicationServices/ApplicationServices.h>
#include <dispatch/dispatch.h>
#include <string.h>
#include <math.h>
#include <stdatomic.h>
static CFMachPortRef tap;
static int connected,sharing;
static unsigned s_input_mode;
static int s_local_paste_keyup_suppressed;
static double peer_w,peer_h;
static uint64_t edge_since,cooldown;
static CGPoint anchor;
static int have_last;
static unsigned char held[128],buttons[3],button_clicks[3];
#define HOP_CAPTURE_EVENT_TAG INT64_C(0x484F504445534B)
static CGEventFlags physical_flags(void){return CGEventSourceFlagsState(kCGEventSourceStateHIDSystemState);}
static CGMouseButton cg_button(int b){return b==0?kCGMouseButtonLeft:b==1?kCGMouseButtonCenter:kCGMouseButtonRight;}
static CGEventType cg_button_type(int b,int down){
    if(b==0)return down?kCGEventLeftMouseDown:kCGEventLeftMouseUp;
    if(b==1)return down?kCGEventOtherMouseDown:kCGEventOtherMouseUp;
    return down?kCGEventRightMouseDown:kCGEventRightMouseUp;
}
static void post_local_key(unsigned k,int down,CGEventFlags flags){
    CGEventRef e=CGEventCreateKeyboardEvent(NULL,(CGKeyCode)k,down?true:false);
    if(!e)return;
    if(hop_mac_key_is_mod((uint16_t)k))CGEventSetType(e,kCGEventFlagsChanged);
    CGEventSetFlags(e,flags);
    CGEventSetIntegerValueField(e,kCGEventSourceUserData,HOP_CAPTURE_EVENT_TAG);
    CGEventPost(kCGHIDEventTap,e);CFRelease(e);
}
static void post_local_button(int b,int down,CGPoint point,CGEventFlags flags){
    CGEventRef e=CGEventCreateMouseEvent(NULL,cg_button_type(b,down),point,cg_button(b));
    if(!e)return;
    CGEventSetFlags(e,flags);
    CGEventSetIntegerValueField(e,kCGEventSourceUserData,HOP_CAPTURE_EVENT_TAG);
    CGEventPost(kCGHIDEventTap,e);CFRelease(e);
}
static void send_key(unsigned k,int down){uint8_t p[2];hop_put_be16(p,(uint16_t)k);net_send(down?HOP_MSG_KEY_DOWN:HOP_MSG_KEY_UP,p,2);}
static void send_button(int b,int down,int click_count){
    if(b<0||b>=3)return;
    if(click_count<1||click_count>3)click_count=1;
    uint8_t p[3]={(uint8_t)b,(uint8_t)down,(uint8_t)click_count};
    net_send(HOP_MSG_MOUSE_BUTTON,p,3);
    buttons[b]=(unsigned char)down;
    button_clicks[b]=down?(unsigned char)click_count:0;
}
static int event_click_count(CGEventRef event,int button,int down){
    int64_t count=CGEventGetIntegerValueField(event,kCGMouseEventClickState);
    if(count<1||count>3)count=down?1:(button_clicks[button]?button_clicks[button]:1);
    return (int)count;
}
void mac_capture_peer_geometry(uint32_t w,uint32_t h){peer_w=w;peer_h=h;}
void mac_capture_return(void) {
    if (!sharing) return;
    for (unsigned k = 0; k < 128; ++k) if (held[k]) { send_key(k, 0); held[k] = 0; }
    for (int b = 0; b < 3; ++b) if (buttons[b]) send_button(b, 0, button_clicks[b]?button_clicks[b]:1);
    /* Queue releases first; empty EDGE_LEAVE then clears peer-side sharing. */
    if (connected && (s_input_mode & HOP_INPUT_MOUSE))
        net_send(HOP_MSG_EDGE_LEAVE, NULL, 0);
    sharing = 0;
    edge_since = 0;
    cooldown = hop_monotonic_ms() + g_mac.cfg.switch_cooldown_ms;
    if (s_input_mode & HOP_INPUT_MOUSE) CGWarpMouseCursorPosition(anchor);
    unsigned char physical_keys[128] = {0}, physical_buttons[3] = {0};
    for (unsigned k = 0; k < 128; ++k)
        if (k != 0x39) physical_keys[k] = CGEventSourceKeyState(kCGEventSourceStateHIDSystemState, (CGKeyCode)k);
    physical_buttons[0] = CGEventSourceButtonState(kCGEventSourceStateHIDSystemState, kCGMouseButtonLeft);
    physical_buttons[1] = CGEventSourceButtonState(kCGEventSourceStateHIDSystemState, kCGMouseButtonCenter);
    physical_buttons[2] = CGEventSourceButtonState(kCGEventSourceStateHIDSystemState, kCGMouseButtonRight);
    CGEventFlags flags = physical_flags();
    if (s_input_mode & HOP_INPUT_KEYBOARD)
        for (unsigned k = 0; k < 128; ++k) if (physical_keys[k]) post_local_key(k, 1, flags);
    if (s_input_mode & HOP_INPUT_MOUSE)
        for (int b = 0; b < 3; ++b) if (physical_buttons[b]) post_local_button(b, 1, anchor, flags);
    statusbar_update(connected, 0);
}
void mac_capture_set_input_mode(unsigned mode) {
    unsigned clamped = mode & HOP_INPUT_MODES;
    dispatch_async(dispatch_get_main_queue(), ^{
        if (sharing && (!(clamped & HOP_INPUT_MOUSE) || !(clamped & HOP_INPUT_KEYBOARD)))
            mac_capture_return();
        s_input_mode = clamped;
        edge_since = 0;
    });
}
void mac_capture_connected(int on){connected=on;
    if(!on)mac_capture_return();}
static int at_edge(CGPoint p){
    int e=g_mac.cfg.server_edge;return e==0?p.x<=0:e==1?p.x>=g_mac.screen_w-1:e==2?p.y<=0:p.y>=g_mac.screen_h-1;
}
static int is_edge_motion_event(CGEventType type) {
    return type == kCGEventMouseMoved ||
           type == kCGEventLeftMouseDragged ||
           type == kCGEventRightMouseDragged ||
           type == kCGEventOtherMouseDragged;
}
static void enter(CGPoint p){
    int e=g_mac.cfg.server_edge;
    double extent=e<2?g_mac.screen_w:g_mac.screen_h;
    double m=g_mac.cfg.edge_margin_px;
    if(m<1)m=1;
    if(m>extent/2)m=extent/2;
    anchor=p;
    if(e<2)anchor.x=e==0?m:g_mac.screen_w-1-m;else anchor.y=e==2?m:g_mac.screen_h-1-m;
    double along=e<2?p.y:p.x,local=e<2?g_mac.screen_h:g_mac.screen_w,remote=e<2?peer_h:peer_w;
    if(remote>0&&local>0)along=along*remote/local;
    if(along<0)along=0;
    if(along>65535)along=65535;
    uint8_t data[2];hop_put_be16(data,(uint16_t)along);
    if(!net_send(HOP_MSG_MOUSE_ENTER,data,2))return;
    unsigned char physical_keys[128]={0},physical_buttons[3]={0};
    for(unsigned k=0;k<128;++k)if(k!=0x39)physical_keys[k]=CGEventSourceKeyState(kCGEventSourceStateHIDSystemState,(CGKeyCode)k);
    physical_buttons[0]=CGEventSourceButtonState(kCGEventSourceStateHIDSystemState,kCGMouseButtonLeft);
    physical_buttons[1]=CGEventSourceButtonState(kCGEventSourceStateHIDSystemState,kCGMouseButtonCenter);
    physical_buttons[2]=CGEventSourceButtonState(kCGEventSourceStateHIDSystemState,kCGMouseButtonRight);
    sharing=1;edge_since=0;memset(held,0,sizeof(held));memset(buttons,0,sizeof(buttons));
    CGWarpMouseCursorPosition(anchor);statusbar_update(1,1);
    /* Move every physically held key/button to the peer, then release the
     * corresponding local OS state. Tagged synthetic events bypass this tap. */
    if (s_input_mode & HOP_INPUT_KEYBOARD) {
        for(unsigned k=0;k<128;++k)if(physical_keys[k]){
            held[k]=1;send_key(k,1);post_local_key(k,0,0);
        }
    }
    if (s_input_mode & HOP_INPUT_MOUSE) {
        for(int b=0;b<3;++b)if(physical_buttons[b]){
            buttons[b]=1;send_button(b,1,1);post_local_button(b,0,anchor,0);
        }
    }
}
static CGEventRef capture_event(CGEventTapProxy proxy,CGEventType type,CGEventRef event,void *ctx){
    (void)proxy;(void)ctx;
    if(type==kCGEventTapDisabledByTimeout||type==kCGEventTapDisabledByUserInput){mac_capture_return();
    if(tap)CGEventTapEnable(tap,true);return event;}
    if(CGEventGetIntegerValueField(event,kCGEventSourceUserData)==HOP_CAPTURE_EVENT_TAG)return event;
    if(!connected)return event;
    CGPoint p=CGEventGetLocation(event);
    if(!sharing){
        if (type == kCGEventLeftMouseDown || type == kCGEventRightMouseDown ||
            type == kCGEventOtherMouseDown) {
            inject_notify_external_input(0);
        } else if (type == kCGEventKeyDown || type == kCGEventFlagsChanged) {
            inject_notify_external_input(1);
        }
        if(type==kCGEventKeyUp && s_local_paste_keyup_suppressed &&
           CGEventGetIntegerValueField(event,kCGKeyboardEventKeycode)==0x09) {
            s_local_paste_keyup_suppressed=0; return NULL;
        }
        if(type==kCGEventKeyDown &&
           CGEventGetIntegerValueField(event,kCGKeyboardEventKeycode)==0x09 &&
           (CGEventGetFlags(event)&(kCGEventFlagMaskCommand|kCGEventFlagMaskControl)) &&
           clipboard_request_remote_paste()) {
            s_local_paste_keyup_suppressed=1; return NULL;
        }
        if(type==kCGEventKeyDown &&
           (s_input_mode & HOP_INPUT_KEYBOARD) && !(s_input_mode & HOP_INPUT_MOUSE) &&
           CGEventGetIntegerValueField(event,kCGKeyboardEventKeycode)==0x35 &&
           (CGEventGetFlags(event)&kCGEventFlagMaskControl) &&
           (CGEventGetFlags(event)&kCGEventFlagMaskAlternate)) {
            sharing=1;memset(held,0,sizeof(held));statusbar_update(1,1);return NULL;
        }
        if((s_input_mode & HOP_INPUT_MOUSE) && is_edge_motion_event(type)){
            /* Ignore synthetic cursor motion posted by other apps (e.g. remote desktop). */
            if (CGEventGetIntegerValueField(event, kCGEventSourceUnixProcessID) != 0) {
                edge_since = 0;
                return event;
            }
            if(at_edge(p)&&hop_monotonic_ms()>=cooldown){if(!edge_since)edge_since=hop_monotonic_ms();}
            else edge_since=0;
            have_last=1;
        }
        return event;
    }
    switch(type){
    case kCGEventMouseMoved:case kCGEventLeftMouseDragged:case kCGEventRightMouseDragged:case kCGEventOtherMouseDragged:{
        if(!(s_input_mode & HOP_INPUT_MOUSE))return event;
        int dx=(int)CGEventGetIntegerValueField(event,kCGMouseEventDeltaX),dy=(int)CGEventGetIntegerValueField(event,kCGMouseEventDeltaY);
        if(dx>32767)dx=32767;
    if(dx< -32768)dx= -32768;
    if(dy>32767)dy=32767;
    if(dy< -32768)dy= -32768;
        if(dx||dy){uint8_t data[4];hop_put_be16(data,(uint16_t)(int16_t)dx);hop_put_be16(data+2,(uint16_t)(int16_t)dy);net_send(HOP_MSG_MOUSE_MOVE,data,4);}
        CGWarpMouseCursorPosition(anchor);return NULL;
    }
    case kCGEventLeftMouseDown:if(!(s_input_mode & HOP_INPUT_MOUSE))return event;send_button(0,1,event_click_count(event,0,1));return NULL;
    case kCGEventLeftMouseUp:if(!(s_input_mode & HOP_INPUT_MOUSE))return event;send_button(0,0,event_click_count(event,0,0));return NULL;
    case kCGEventRightMouseDown:if(!(s_input_mode & HOP_INPUT_MOUSE))return event;send_button(2,1,event_click_count(event,2,1));return NULL;
    case kCGEventRightMouseUp:if(!(s_input_mode & HOP_INPUT_MOUSE))return event;send_button(2,0,event_click_count(event,2,0));return NULL;
    case kCGEventOtherMouseDown:if(!(s_input_mode & HOP_INPUT_MOUSE))return event;send_button(1,1,event_click_count(event,1,1));return NULL;
    case kCGEventOtherMouseUp:if(!(s_input_mode & HOP_INPUT_MOUSE))return event;send_button(1,0,event_click_count(event,1,0));return NULL;
    case kCGEventScrollWheel:{
        if(!(s_input_mode & HOP_INPUT_MOUSE))return event;
        int dy=(int)CGEventGetIntegerValueField(event,kCGScrollWheelEventDeltaAxis1)*120;
        int dx=(int)CGEventGetIntegerValueField(event,kCGScrollWheelEventDeltaAxis2)*120;
        if(dx>32767)dx=32767;
    if(dx< -32768)dx= -32768;
    if(dy>32767)dy=32767;
    if(dy< -32768)dy= -32768;
        uint8_t data[4];hop_put_be16(data,(uint16_t)(int16_t)dx);hop_put_be16(data+2,(uint16_t)(int16_t)dy);net_send(HOP_MSG_MOUSE_WHEEL,data,4);return NULL;
    }
    case kCGEventKeyDown:case kCGEventKeyUp:case kCGEventFlagsChanged:{
        unsigned k=(unsigned)CGEventGetIntegerValueField(event,kCGKeyboardEventKeycode);
        if(k==0x35&&(CGEventGetFlags(event)&kCGEventFlagMaskControl)&&(CGEventGetFlags(event)&kCGEventFlagMaskAlternate)){mac_capture_return();return NULL;}
        if(!(s_input_mode & HOP_INPUT_KEYBOARD))return event;
        if(k>=128)return NULL;
        int down=type==kCGEventFlagsChanged?CGEventSourceKeyState(kCGEventSourceStateHIDSystemState,(CGKeyCode)k):type==kCGEventKeyDown;
        held[k]=(unsigned char)down;send_key(k,down);return NULL;
    }
    default:return event;
    }
}
static uint64_t s_last_held_reconcile;
static void edge_tick(CFRunLoopTimerRef timer,void *ctx){
    (void)timer;(void)ctx;
    if(!connected)return;
    if(sharing){
        if(s_input_mode & HOP_INPUT_KEYBOARD){
            uint64_t now = hop_monotonic_ms();
            if(now - s_last_held_reconcile >= 500u){
                s_last_held_reconcile = now;
                for(unsigned k=0;k<128;++k){
                    if(k!=0x39 && held[k] &&
                       !CGEventSourceKeyState(kCGEventSourceStateHIDSystemState,(CGKeyCode)k)){
                        held[k]=0;
                        send_key(k,0);
                    }
                }
            }
        }
        return;
    }
    if(!edge_since||!have_last||!(s_input_mode & HOP_INPUT_MOUSE))return;
    CGEventRef e=CGEventCreate(NULL);
    if(!e)return;CGPoint p=CGEventGetLocation(e);CFRelease(e);
    if(!at_edge(p)){edge_since=0;return;}
    if(hop_monotonic_ms()-edge_since>=(uint64_t)g_mac.cfg.switch_delay_ms)enter(p);
}
/* Permission self-healing. TCC grants made after launch do not retroactively
 * create a failed event tap, so retry on the main run loop until it succeeds.
 * Readers on other threads (IPC status) only see the published atomics. */
static _Atomic int s_tap_active;
static _Atomic int s_tap_needs_restart;
static CFRunLoopTimerRef s_retry_timer;
static unsigned s_retry_failures;
int mac_capture_active(void){return atomic_load(&s_tap_active);}
int mac_capture_needs_restart(void){return atomic_load(&s_tap_needs_restart);}
static int capture_install(void){
    CGEventMask mask=CGEventMaskBit(kCGEventKeyDown)|CGEventMaskBit(kCGEventKeyUp)|
        CGEventMaskBit(kCGEventMouseMoved)|CGEventMaskBit(kCGEventLeftMouseDragged)|
        CGEventMaskBit(kCGEventRightMouseDragged)|CGEventMaskBit(kCGEventOtherMouseDragged)|
        CGEventMaskBit(kCGEventLeftMouseDown)|CGEventMaskBit(kCGEventLeftMouseUp)|
        CGEventMaskBit(kCGEventRightMouseDown)|CGEventMaskBit(kCGEventRightMouseUp)|
        CGEventMaskBit(kCGEventOtherMouseDown)|CGEventMaskBit(kCGEventOtherMouseUp)|
        CGEventMaskBit(kCGEventScrollWheel)|CGEventMaskBit(kCGEventFlagsChanged);
    tap=CGEventTapCreate(kCGHIDEventTap,kCGHeadInsertEventTap,kCGEventTapOptionDefault,mask,capture_event,NULL);
    if(!tap)return 0;
    CFRunLoopSourceRef source=CFMachPortCreateRunLoopSource(NULL,tap,0);
    if(!source){CFMachPortInvalidate(tap);CFRelease(tap);tap=NULL;return 0;}
    CFRunLoopAddSource(CFRunLoopGetMain(),source,kCFRunLoopCommonModes);CFRelease(source);
    CFRunLoopTimerRef timer=CFRunLoopTimerCreate(NULL,CFAbsoluteTimeGetCurrent()+.02,.02,0,0,edge_tick,NULL);
    CFRunLoopAddTimer(CFRunLoopGetMain(),timer,kCFRunLoopCommonModes);CFRelease(timer);
    CGEventTapEnable(tap,true);
    atomic_store(&s_tap_active,1);
    atomic_store(&s_tap_needs_restart,0);
    return 1;
}
static void capture_retry(CFRunLoopTimerRef timer,void *ctx){
    (void)timer;(void)ctx;
    if(tap)return;
    /* Preflight only queries TCC; it never prompts from the background. */
    if(!AXIsProcessTrusted()||!CGPreflightListenEventAccess())return;
    if(capture_install()){
        hop_log(HOP_LOG_INFO,"capture: event tap installed after permission grant; no restart required");
        if(s_retry_timer){CFRunLoopTimerInvalidate(s_retry_timer);CFRelease(s_retry_timer);s_retry_timer=NULL;}
        s_retry_failures=0;
        return;
    }
    /* Granted but still refused: TCC is pinned to an old process identity. */
    if(++s_retry_failures==3){
        atomic_store(&s_tap_needs_restart,1);
        hop_log(HOP_LOG_WARN,"capture: permissions report granted but event tap is refused; restart the HopDesk background");
    }
}
void mac_capture_init(void){
    s_input_mode = g_mac.cfg.input_mode & HOP_INPUT_MODES;
    if(capture_install())return;
    hop_log(HOP_LOG_ERROR,"capture: waiting for Accessibility (Device Control) and Input Monitoring permissions; will retry automatically");
    mac_check_input_permissions();
    if(!s_retry_timer){
        s_retry_timer=CFRunLoopTimerCreate(NULL,CFAbsoluteTimeGetCurrent()+2.0,2.0,0,0,capture_retry,NULL);
        if(s_retry_timer)CFRunLoopAddTimer(CFRunLoopGetMain(),s_retry_timer,kCFRunLoopCommonModes);
    }
}
