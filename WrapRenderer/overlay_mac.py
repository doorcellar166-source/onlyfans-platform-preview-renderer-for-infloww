"""
macOS overlay backend: click-through guide window, menu-bar item, global hotkeys.

  * Guides: borderless transparent NSWindow above everything, ignores the mouse, on every Space.
  * Menu bar: the Wrap Renderer glyph (the tray equivalent) with Open / guides / set position / reset / Quit.
  * Hotkeys: Carbon RegisterEventHotKey (no Accessibility permission needed).
    Same keys as Windows: Ctrl+Shift+F6…F11 (on laptops add fn).

Needs PyObjC (pyobjc-framework-Cocoa), which "Start Wrap Renderer.command" installs into a private venv.

Interface (same as overlay_win.Overlay; used by wrap_renderer.App):
  Overlay(on_open, on_quit) .start() .ready .state() .toggle(name) .set_ratio(r) .nudge(d)
  .set_box(**px) .calibrate(proc) .reset_wrap() .balloon(title, text) .stop() .run_main_loop(done)
  .focus_window(proc) .close_window(proc)
Module functions: set_dpi_aware(), acquire_single_instance(), notify(msg)
"""
import ctypes
import ctypes.util
import os
import subprocess
import sys
import threading

import objc  # noqa: F401  (loads the bridge)
from AppKit import (NSApplication, NSBackingStoreBuffered, NSBezierPath, NSColor, NSCursor, NSEvent, NSFont,
                    NSFontAttributeName, NSForegroundColorAttributeName, NSImage, NSMenu, NSMenuItem,
                    NSRunningApplication, NSScreen, NSStatusBar, NSVariableStatusItemLength, NSView, NSWindow,
                    NSRectFillUsingOperation, NSTrackingActiveAlways, NSTrackingArea, NSTrackingInVisibleRect,
                    NSTrackingMouseMoved)
from Foundation import NSMakeRect, NSObject, NSString
from PyObjCTools import AppHelper

from wr_common import (APP_NAME, BOX_DEFAULT, CYAN_RGB, DASH_LEN, DASH_STEP, DEFAULT_MOBILE_RATIO, GREEN_RGB,
                       GUIDE_PC_LEFT_REF, GUIDE_PC_WIDTH_DEFAULT, GUIDE_WRAP_DEFAULT_REF, HOTKEYS, OVERLAY_ALPHA,
                       RED_RGB, REF_H, REF_W, clear_box, clear_wrap, data_dir, load_box, load_wrap_ref,
                       resource_path, save_box, save_wrap_ref)

_OVERLAY = None  # the single Overlay instance; read by GuideView / MenuTarget / hotkey callback

NS_ACTIVATION_ACCESSORY = 1          # no Dock icon
NS_STATUS_WINDOW_LEVEL = 25          # above normal and floating windows
NS_COMPOSITE_COPY = 1
NS_ACTIVATE_IGNORING_OTHER_APPS = 1 << 1
COLLECTION = (1 << 0) | (1 << 4) | (1 << 6) | (1 << 8)  # all Spaces | stationary | ignores cycle | fullscreen aux


def _nscolor(rgb):
    r, g, b = rgb
    return NSColor.colorWithCalibratedRed_green_blue_alpha_(r / 255, g / 255, b / 255, OVERLAY_ALPHA / 255)


# ----------------------------------------------------------------------------
# Carbon global hotkeys
# ----------------------------------------------------------------------------
_carbon = ctypes.CDLL(ctypes.util.find_library("Carbon"))


def _fourcc(s):
    return int.from_bytes(s.encode("ascii"), "big")


class EventHotKeyID(ctypes.Structure):
    _fields_ = [("signature", ctypes.c_uint32), ("id", ctypes.c_uint32)]


class EventTypeSpec(ctypes.Structure):
    _fields_ = [("eventClass", ctypes.c_uint32), ("eventKind", ctypes.c_uint32)]


EventHandlerProc = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)
_carbon.GetApplicationEventTarget.restype = ctypes.c_void_p
_carbon.GetApplicationEventTarget.argtypes = []
_carbon.InstallEventHandler.restype = ctypes.c_int32
_carbon.InstallEventHandler.argtypes = [ctypes.c_void_p, EventHandlerProc, ctypes.c_ulong,
                                        ctypes.POINTER(EventTypeSpec), ctypes.c_void_p, ctypes.c_void_p]
_carbon.RegisterEventHotKey.restype = ctypes.c_int32
_carbon.RegisterEventHotKey.argtypes = [ctypes.c_uint32, ctypes.c_uint32, EventHotKeyID, ctypes.c_void_p,
                                        ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)]
_carbon.UnregisterEventHotKey.restype = ctypes.c_int32
_carbon.UnregisterEventHotKey.argtypes = [ctypes.c_void_p]
_carbon.GetEventParameter.restype = ctypes.c_int32
_carbon.GetEventParameter.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_void_p,
                                      ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
K_EVENT_CLASS_KEYBOARD = _fourcc("keyb")
K_EVENT_HOTKEY_PRESSED = 5
K_PARAM_DIRECT = _fourcc("----")
K_TYPE_HOTKEY_ID = _fourcc("hkid")
CARBON_SHIFT, CARBON_CONTROL = 0x0200, 0x1000
HOTKEY_SIGNATURE = _fourcc("WRen")
HOTKEY_ESC, KEY_ESC = 99, 53   # plain Esc, registered only while calibrating (works even if we never get focus)


@EventHandlerProc
def _hotkey_handler(_callref, event, _userdata):
    hk = EventHotKeyID()
    _carbon.GetEventParameter(event, K_PARAM_DIRECT, K_TYPE_HOTKEY_ID, None, ctypes.sizeof(hk), None,
                              ctypes.byref(hk))
    if _OVERLAY:
        try:
            _OVERLAY._hotkey(hk.id)
        except Exception as e:
            print("hotkey error:", e, file=sys.stderr)
    return 0


# ----------------------------------------------------------------------------
# Cocoa classes
# ----------------------------------------------------------------------------
class GuideView(NSView):
    def isFlipped(self):  # top-left origin, same maths as Windows
        return True

    def drawRect_(self, rect):
        NSColor.clearColor().set()
        NSRectFillUsingOperation(rect, NS_COMPOSITE_COPY)
        if _OVERLAY:
            _OVERLAY._draw()


class CaptureWindow(NSWindow):
    def canBecomeKeyWindow(self):  # borderless windows can't by default; Esc needs key events
        return True


class CaptureView(NSView):
    """Calibration: takes the two clicks and draws the crosshair, box and instructions (Overlay._draw_calibration)."""
    def isFlipped(self):
        return True

    def acceptsFirstResponder(self):
        return True

    def acceptsFirstMouse_(self, event):
        return True

    def resetCursorRects(self):
        self.addCursorRect_cursor_(self.bounds(), NSCursor.crosshairCursor())

    def drawRect_(self, rect):
        NSColor.colorWithCalibratedWhite_alpha_(0, 0.01).set()  # nearly invisible, but not 0: clear pixels pass clicks through
        NSRectFillUsingOperation(rect, NS_COMPOSITE_COPY)
        if _OVERLAY:
            _OVERLAY._draw_calibration()

    def _point(self, event):
        p = self.convertPoint_fromView_(event.locationInWindow(), None)
        return (p.x, p.y)

    def mouseMoved_(self, event):
        _OVERLAY._cal_move(self._point(event))

    def mouseDown_(self, event):
        _OVERLAY._cal_click(self._point(event))

    def rightMouseDown_(self, event):
        _OVERLAY._cal_end()

    def keyDown_(self, event):
        if event.keyCode() == 53:  # Esc
            _OVERLAY._cal_end()


class MenuTarget(NSObject):
    def openRenderer_(self, sender):
        _OVERLAY._async(_OVERLAY.on_open)

    def toggleInfloww_(self, sender):
        _OVERLAY.toggle("infloww")

    def toggleMobile_(self, sender):
        _OVERLAY.toggle("mobile")

    def togglePC_(self, sender):
        _OVERLAY.toggle("pc")

    def resetWrap_(self, sender):
        _OVERLAY.reset_wrap()

    def calibrate_(self, sender):
        _OVERLAY.calibrate()

    def quitApp_(self, sender):
        _OVERLAY._async(_OVERLAY.on_quit)

    def menuNeedsUpdate_(self, menu):
        _OVERLAY._sync_menu()


# ----------------------------------------------------------------------------
# Overlay
# ----------------------------------------------------------------------------
class Overlay:
    """Callers: wrap_renderer.App (constructor, start, run_main_loop, focus/close, stop),
    /api/* handlers (toggle, set_ratio, nudge, reset_wrap, state)."""

    def __init__(self, on_change=None, on_open=None, on_quit=None):
        self.on_change = on_change or (lambda st: None)
        self.on_open = on_open or (lambda: None)
        self.on_quit = on_quit or (lambda: None)
        self.lock = threading.Lock()
        self.ready = threading.Event()
        self.show_infloww = False
        self.show_mobile = False
        self.show_pc = False
        self.mobile_ratio = DEFAULT_MOBILE_RATIO
        self.pc_left_ref = float(GUIDE_PC_LEFT_REF)      # 1920-ref units, set by the page via set_pc()
        self.pc_width_ref = float(GUIDE_PC_WIDTH_DEFAULT)
        self.hotkey_errors = []
        self.sw, self.sh = float(REF_W), float(REF_H)
        self.dpi_scale = 1.0                             # macOS works in points, which are CSS px
        self.wrap_px = float(GUIDE_WRAP_DEFAULT_REF)     # points, like the box below
        self.left_px, self.top_px, self.bottom_px = (float(BOX_DEFAULT[k]) for k in ("left", "top", "bottom"))
        self.cal = None        # calibration in progress: {"p1": first click or None, "mouse": (x, y)}
        self._proc = None      # renderer browser process, hidden while calibrating
        self._hotkey_refs = []

    # ---- geometry (points) ----------------------------------------------------
    def _x(self, ref):
        return ref * self.sw / REF_W

    def _y(self, ref):
        return ref * self.sh / REF_H

    def wrap_ref(self):
        return round(self.wrap_px * REF_W / self.sw, 2)

    def state(self):
        """box = the calibrated guide box in points (= CSS px, so dpiScale is 1)."""
        with self.lock:
            return {"infloww": self.show_infloww, "mobile": self.show_mobile, "pc": self.show_pc,
                    "wrapRef": self.wrap_ref(), "leftRef": round(self.left_px * REF_W / self.sw, 2),
                    "box": {"left": self.left_px, "top": self.top_px, "bottom": self.bottom_px, "wrap": self.wrap_px},
                    "dpiScale": self.dpi_scale, "calibrating": self.cal is not None,
                    "screen": [self.sw, self.sh], "hotkeyErrors": list(self.hotkey_errors),
                    "available": True}

    def _load_geometry(self):
        box, ref = load_box(), load_wrap_ref()
        self.left_px, self.top_px, self.bottom_px = self._x(box["left"]), self._y(box["top"]), self._y(box["bottom"])
        self.wrap_px = self._x(ref if ref is not None else GUIDE_WRAP_DEFAULT_REF)

    def _save_geometry(self):  # caller holds self.lock
        save_box({"left": self.left_px * REF_W / self.sw, "top": self.top_px * REF_H / self.sh,
                  "bottom": self.bottom_px * REF_H / self.sh})
        save_wrap_ref(self.wrap_px * REF_W / self.sw)

    # ---- setup: must run on the main thread before run_main_loop -----------------
    def start(self):
        global _OVERLAY
        _OVERLAY = self
        app = NSApplication.sharedApplication()
        app.setActivationPolicy_(NS_ACTIVATION_ACCESSORY)

        frame = NSScreen.mainScreen().frame()
        self.sw, self.sh = float(frame.size.width), float(frame.size.height)
        self._load_geometry()
        self.red, self.cyan, self.green = _nscolor(RED_RGB), _nscolor(CYAN_RGB), _nscolor(GREEN_RGB)

        win = NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 0, NSBackingStoreBuffered, False)
        win.setOpaque_(False)
        win.setBackgroundColor_(NSColor.clearColor())
        win.setIgnoresMouseEvents_(True)
        win.setHasShadow_(False)
        win.setLevel_(NS_STATUS_WINDOW_LEVEL)
        win.setCollectionBehavior_(COLLECTION)
        win.setReleasedWhenClosed_(False)
        view = GuideView.alloc().initWithFrame_(NSMakeRect(0, 0, self.sw, self.sh))
        win.setContentView_(view)
        win.setFrame_display_(frame, False)
        win.orderOut_(None)
        self.win, self.view = win, view

        cap = CaptureWindow.alloc().initWithContentRect_styleMask_backing_defer_(frame, 0, NSBackingStoreBuffered, False)
        cap.setOpaque_(False)
        cap.setBackgroundColor_(NSColor.clearColor())
        cap.setHasShadow_(False)
        cap.setLevel_(NS_STATUS_WINDOW_LEVEL + 1)
        cap.setCollectionBehavior_(COLLECTION)
        cap.setReleasedWhenClosed_(False)
        cap.setAcceptsMouseMovedEvents_(True)
        cap_view = CaptureView.alloc().initWithFrame_(NSMakeRect(0, 0, self.sw, self.sh))
        cap_view.addTrackingArea_(NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            ((0, 0), (0, 0)), NSTrackingMouseMoved | NSTrackingActiveAlways | NSTrackingInVisibleRect, cap_view, None))
        cap.setContentView_(cap_view)
        cap.setFrame_display_(frame, False)
        cap.orderOut_(None)
        self.cap, self.cap_view = cap, cap_view

        self._build_menu()
        self._register_hotkeys()
        self.ready.set()

    def _build_menu(self):
        self.target = MenuTarget.alloc().init()
        self.item = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        img = NSImage.alloc().initWithContentsOfFile_(resource_path(os.path.join("icons", "menubar-template.png")))
        if img:
            hi = NSImage.alloc().initWithContentsOfFile_(resource_path(os.path.join("icons", "menubar-template@2x.png")))
            for rep_ in (hi.representations() if hi else []):
                rep_.setSize_((18, 18))  # the PNGs carry no DPI, so say the 36px rep is the 2x one
                img.addRepresentation_(rep_)  # sharp on Retina
            img.setSize_((18, 18))
            img.setTemplate_(True)  # macOS tints it for light/dark menu bars
            self.item.button().setImage_(img)
        else:
            self.item.button().setTitle_("⫼")
        self.item.button().setToolTip_(f"{APP_NAME} (Ctrl+Shift+F9 Infloww, F12 PC, F7 Mobile, F8 quit)")
        menu = NSMenu.alloc().init()
        menu.setAutoenablesItems_(False)
        menu.setDelegate_(self.target)

        def add(title, action):
            it = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(title, action, "")
            it.setTarget_(self.target)
            menu.addItem_(it)
            return it

        add("Open renderer  (⌃⇧F6)", "openRenderer:")
        menu.addItem_(NSMenuItem.separatorItem())
        self.mi_inf = add("Infloww guides  (⌃⇧F9)", "toggleInfloww:")
        self.mi_pc = add("PC guides  (⌃⇧F12)", "togglePC:")
        self.mi_mob = add("Mobile guides  (⌃⇧F7)", "toggleMobile:")
        add("Set overlay position…", "calibrate:")
        add("Reset overlay position", "resetWrap:")
        menu.addItem_(NSMenuItem.separatorItem())
        add("Quit  (⌃⇧F8)", "quitApp:")
        self.item.setMenu_(menu)

    def _sync_menu(self):
        self.mi_inf.setState_(1 if self.show_infloww else 0)
        self.mi_mob.setState_(1 if self.show_mobile else 0)
        self.mi_pc.setState_(1 if self.show_pc else 0)

    def _register_hotkeys(self):
        target = _carbon.GetApplicationEventTarget()
        spec = EventTypeSpec(K_EVENT_CLASS_KEYBOARD, K_EVENT_HOTKEY_PRESSED)
        _carbon.InstallEventHandler(target, _hotkey_handler, 1, ctypes.byref(spec), None, None)
        for hid, (label, _vk, keycode, _rep) in HOTKEYS.items():
            ref = ctypes.c_void_p()
            err = _carbon.RegisterEventHotKey(keycode, CARBON_CONTROL | CARBON_SHIFT,
                                              EventHotKeyID(HOTKEY_SIGNATURE, hid), target, 0, ctypes.byref(ref))
            if err:
                self.hotkey_errors.append(label)
            else:
                self._hotkey_refs.append(ref)

    # ---- events (main thread) --------------------------------------------------------
    def _hotkey(self, hid):
        if hid == HOTKEY_ESC:
            if self.cal is not None:
                self._cal_end()
        elif hid == 1:
            self.toggle("infloww")
        elif hid == 5:
            self.toggle("mobile")
        elif hid == 7:
            self.toggle("pc")
        elif hid in (2, 3):
            self.nudge(-1 if hid == 2 else 1)
        elif hid == 4:
            self._async(self.on_quit)
        elif hid == 6:
            self._async(self.on_open)

    def _refresh(self):
        if (self.show_infloww or self.show_mobile or self.show_pc) and self.cal is None:
            self.win.orderFrontRegardless()
        else:
            self.win.orderOut_(None)
        self.view.setNeedsDisplay_(True)

    def _draw(self):
        with self.lock:
            inf, mob, wrap, ratio = self.show_infloww, self.show_mobile, self.wrap_px, self.mobile_ratio
            pc, pcw = self.show_pc, self.pc_width_ref
            left, top, bottom = self.left_px, self.top_px, self.bottom_px

        def bar(x, y0, y1, color):
            color.set()
            NSBezierPath.fillRect_(NSMakeRect(round(x), y0, 1, y1 - y0))

        def dashed(x, color):
            y = top
            while y < bottom:
                bar(x, y, min(y + DASH_LEN, bottom), color)
                y += DASH_STEP

        if inf:
            bar(left, top, bottom, self.red)
            bar(wrap, top, bottom, self.red)
            dashed((left + wrap) / 2, self.red)
        if mob:
            mwrap = left + (wrap - left) * ratio
            if not inf:
                bar(left, top, bottom, self.cyan)
            bar(mwrap, top, bottom, self.cyan)
            dashed((left + mwrap) / 2, self.cyan)
        if pc:  # starts at the Infloww text edge, PC text width
            pl, pr = left, left + pcw  # same left edge as the Infloww text; width is absolute (points = CSS px)
            pt, pb = top, bottom  # same vertical span as the Infloww guides
            bar(pl, pt, pb, self.green)
            bar(pr, pt, pb, self.green)
            y = pt
            while y < pb:
                bar((pl + pr) / 2, y, min(y + DASH_LEN, pb), self.green)
                y += DASH_STEP

    # ---- calibration ("Set position on screen", main thread) ---------------------------
    # Click 1 = top-left of Infloww's message text, click 2 = where it wraps, at the bottom of the box.
    # Esc or right-click cancels. The renderer's browser is hidden meanwhile so Infloww is visible.
    def _cal_start(self):
        if self.cal is not None:
            return
        loc, f = NSEvent.mouseLocation(), self.cap.frame()   # start the crosshair where the pointer is
        self.cal = {"p1": None, "mouse": (loc.x - f.origin.x, f.origin.y + f.size.height - loc.y)}
        target, ref = _carbon.GetApplicationEventTarget(), ctypes.c_void_p()
        if not _carbon.RegisterEventHotKey(KEY_ESC, 0, EventHotKeyID(HOTKEY_SIGNATURE, HOTKEY_ESC), target, 0,
                                           ctypes.byref(ref)):
            self._esc_ref = ref
        ra = self._renderer_app()
        if ra:
            ra.hide()
        self.win.orderOut_(None)
        NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
        self.cap.makeKeyAndOrderFront_(None)
        self.cap.makeFirstResponder_(self.cap_view)
        self.cap.invalidateCursorRectsForView_(self.cap_view)
        self.cap_view.setNeedsDisplay_(True)
        self._async(lambda: self.on_change(self.state()))

    def _cal_end(self, box=None):
        if self.cal is None:  # Esc can arrive twice: as the hotkey and as a key event
            return
        self.cal = None
        if getattr(self, "_esc_ref", None):
            _carbon.UnregisterEventHotKey(self._esc_ref)
            self._esc_ref = None
        self.cap.orderOut_(None)
        if box:
            with self.lock:
                self.left_px, self.top_px, self.wrap_px, self.bottom_px = box
                self.show_infloww = True  # show the result straight away
                self._save_geometry()
        ra = self._renderer_app()
        if ra:
            ra.unhide()
            ra.activateWithOptions_(NS_ACTIVATE_IGNORING_OTHER_APPS)
        self._refresh()
        self._async(lambda: self.on_change(self.state()))

    def _cal_move(self, pt):
        if self.cal is not None:
            self.cal["mouse"] = pt
            self.cap_view.setNeedsDisplay_(True)

    def _cal_click(self, pt):
        if self.cal is None:
            return
        self.cal["mouse"] = pt
        p1 = self.cal["p1"]
        if p1 is None:
            self.cal["p1"] = pt
        elif abs(pt[0] - p1[0]) >= 40 and abs(pt[1] - p1[1]) >= 10:  # too small: probably a slip, keep waiting
            self._cal_end((round(min(pt[0], p1[0])), round(min(pt[1], p1[1])),
                           round(max(pt[0], p1[0])), round(max(pt[1], p1[1]))))
            return
        self.cap_view.setNeedsDisplay_(True)

    def _draw_calibration(self):
        if self.cal is None:
            return
        red = NSColor.colorWithCalibratedRed_green_blue_alpha_(RED_RGB[0] / 255, RED_RGB[1] / 255, RED_RGB[2] / 255, 1)
        red.set()
        mx, my = self.cal["mouse"]
        p1 = self.cal["p1"]
        NSBezierPath.fillRect_(NSMakeRect(round(mx), 0, 1, self.sh))     # crosshair
        NSBezierPath.fillRect_(NSMakeRect(0, round(my), self.sw, 1))
        if p1:
            x0, x1, y0, y1 = min(mx, p1[0]), max(mx, p1[0]), min(my, p1[1]), max(my, p1[1])
            NSBezierPath.strokeRect_(NSMakeRect(round(x0) + 0.5, round(y0) + 0.5, round(x1 - x0), round(y1 - y0)))
            text = f"Now click where the text wraps, at the bottom of the box  ·  {round(x1 - x0)} px wide  ·  Esc to cancel"
        else:
            text = "Click the top-left corner of Infloww's message text  ·  Esc to cancel"
        attrs = {NSFontAttributeName: NSFont.systemFontOfSize_weight_(14, 0.3),
                 NSForegroundColorAttributeName: NSColor.whiteColor()}
        ns = NSString.stringWithString_(text)
        size = ns.sizeWithAttributes_(attrs)
        top = 60  # below the menu bar, including the notch on newer MacBooks
        banner = NSMakeRect((self.sw - size.width - 48) / 2, top, size.width + 48, 40)
        NSColor.colorWithCalibratedRed_green_blue_alpha_(0x1C / 255, 0x1C / 255, 0x1F / 255, 1).set()
        NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(banner, 8, 8).fill()
        ns.drawAtPoint_withAttributes_(((self.sw - size.width) / 2, top + (40 - size.height) / 2), attrs)

    def _renderer_app(self):
        proc = self._proc
        if proc is None or proc.poll() is not None:
            return None
        return NSRunningApplication.runningApplicationWithProcessIdentifier_(proc.pid)

    # ---- thread-safe API ---------------------------------------------------------
    def set_box(self, left=None, top=None, bottom=None, wrap=None):
        """Move the guide box (points; any subset). Ignored unless the result is a sensible box. Caller: /api/box."""
        with self.lock:
            l, t, b, w = (float(round(v)) if v is not None else cur for v, cur in
                          ((left, self.left_px), (top, self.top_px), (bottom, self.bottom_px), (wrap, self.wrap_px)))
            if not (0 <= l and w - l >= 40 and w <= self.sw and 0 <= t and b - t >= 10 and b <= self.sh):
                return False
            self.left_px, self.top_px, self.bottom_px, self.wrap_px = l, t, b, w
            self._save_geometry()
        AppHelper.callAfter(self._refresh)
        return True

    def calibrate(self, proc=None):
        """Start "Set position on screen". Callers: /api/calibrate (passes the renderer's browser), menu bar."""
        if proc is not None:
            self._proc = proc
        AppHelper.callAfter(self._cal_start)
    def toggle(self, name):
        with self.lock:
            if name == "infloww":
                self.show_infloww = not self.show_infloww
            elif name == "mobile":
                self.show_mobile = not self.show_mobile
            elif name == "pc":
                self.show_pc = not self.show_pc
        AppHelper.callAfter(self._refresh)

    def set_ratio(self, r):
        if r and 0.2 < r < 3:
            with self.lock:
                self.mobile_ratio = r
            AppHelper.callAfter(self._refresh)

    def set_pc(self, left, width):
        """PC guide: left text edge + text width, both 1920-ref units."""
        if left and width and 0 < left < REF_W and 50 < width < REF_W:
            with self.lock:
                self.pc_left_ref, self.pc_width_ref = float(left), float(width)
            AppHelper.callAfter(self._refresh)

    def nudge(self, d):
        with self.lock:
            self.wrap_px = max(self.left_px + 40, self.wrap_px + d)
            save_wrap_ref(self.wrap_px * REF_W / self.sw)
        AppHelper.callAfter(self._refresh)

    def reset_wrap(self):
        """Back to the default box and wrap line."""
        clear_wrap()
        clear_box()
        with self.lock:
            self._load_geometry()
        AppHelper.callAfter(self._refresh)

    def balloon(self, title, text):
        script = f'display notification {_as_str(text)} with title {_as_str(title)}'
        subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def stop(self):
        AppHelper.callAfter(NSApplication.sharedApplication().terminate_, None)

    def run_main_loop(self, done):
        AppHelper.runEventLoop(installInterrupt=True)

    # ---- renderer window helpers ------------------------------------------------------
    def focus_window(self, proc):
        """proc = the browser process running our app window (wrap_renderer.App.open_window)."""
        if proc is not None:
            self._proc = proc  # remembered for calibration from the menu bar
        if proc is None or proc.poll() is not None:
            return False
        ra = NSRunningApplication.runningApplicationWithProcessIdentifier_(proc.pid)
        if ra is None:
            return False
        ra.activateWithOptions_(NS_ACTIVATE_IGNORING_OTHER_APPS)
        return True

    def close_window(self, proc):
        if proc is not None and proc.poll() is None:
            proc.terminate()  # our private browser profile, so this only closes the renderer

    @staticmethod
    def _async(fn):
        threading.Thread(target=fn, daemon=True).start()


def _as_str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"') + '"'


def set_dpi_aware():
    pass  # macOS works in points already


_LOCK_FH = None


def acquire_single_instance():
    global _LOCK_FH
    import fcntl
    _LOCK_FH = open(os.path.join(data_dir(), "instance.lock"), "w")
    try:
        fcntl.flock(_LOCK_FH, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        _LOCK_FH.close()  # retried by wrap_renderer.acquire_single_instance after a restart
        _LOCK_FH = None
        return False


def notify(msg):
    subprocess.Popen(["osascript", "-e", f'display dialog {_as_str(msg)} with title {_as_str(APP_NAME)} buttons {{"OK"}}'],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
