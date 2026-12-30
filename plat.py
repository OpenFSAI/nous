"""Things that differ between Windows and Mac, kept in one place."""
import os
import shutil
import subprocess
import sys

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"
STOP_KEYS = "Ctrl + Option + Q" if IS_MAC else "Ctrl + Alt + Q"
STOP_KEYS_PLAIN = "Ctrl+Option+Q" if IS_MAC else "Ctrl+Alt+Q"
NAME = "mac" if IS_MAC else ("win" if IS_WIN else "other")

# Chromium browsers Nous can use for its own small window on a Mac: (app name for AppleScript, path)
MAC_BROWSERS = [
    ("Google Chrome", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
    ("Microsoft Edge", "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ("Brave Browser", "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
]
_browser_app = [""]


def mac_browser():
    """(AppleScript app name, executable) of the first Chromium browser found, or (None, None)."""
    for app, path in MAC_BROWSERS:
        if os.path.exists(path):
            return app, path
        home = os.path.join(os.path.expanduser("~"), path.lstrip("/"))
        if os.path.exists(home):
            return app, home
    return None, None


def set_window_app(name):
    _browser_app[0] = name or ""


def _osa(script, timeout=6):
    try:
        r = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=timeout)
        return r.stdout.strip() if r.returncode == 0 else ""
    except Exception:
        return ""


def mac_screen_size():
    out = _osa('tell application "Finder" to get bounds of window of desktop')
    try:
        a = [int(float(x)) for x in out.replace(" ", "").split(",")]
        return a[2], a[3]
    except Exception:
        return 1440, 900


_native = [None]


def set_native_window(win):
    """Nous's own Mac window (pywebview). When set, placing and focusing use it instead of a Chromium window."""
    _native[0] = win


def _native_screen():
    try:
        import webview
        s = webview.screens[0]
        return int(s.width), int(s.height)
    except Exception:
        return mac_screen_size()


def _native_place(w, h, corner):
    win = _native[0]
    sw, sh = _native_screen()
    if corner:
        x1, y1 = sw - w - 16, sh - h - 16
    else:
        x1, y1 = max(0, (sw - w) // 2), max(30, (sh - h) // 2)
    try:
        win.restore()
    except Exception:
        pass
    try:
        win.resize(w, h)
        win.move(x1, y1)
        win.on_top = bool(corner)
    except Exception:
        pass


def mac_place(w, h, corner):
    """Move and resize the Nous window (its own window, or a Chromium app window that needs the Mac's one-time 'control Chrome' approval)."""
    if _native[0] is not None:
        return _native_place(w, h, corner)
    app = _browser_app[0]
    if not app:
        return
    sw, sh = mac_screen_size()
    if corner:
        x1, y1 = sw - w - 16, sh - h - 16
    else:
        x1, y1 = max(0, (sw - w) // 2), max(30, (sh - h) // 2)
    script = f'''tell application "{app}"
  repeat with w in windows
    if (title of w) starts with "Nous" then
      set bounds of w to {{{x1}, {y1}, {x1 + w}, {y1 + h}}}
    end if
  end repeat
end tell'''
    _osa(script)


def mac_focus():
    if _native[0] is not None:
        try:
            _native[0].show()
            _native[0].restore()
        except Exception:
            pass
        return
    app = _browser_app[0]
    if not app:
        return
    _osa(f'''tell application "{app}"
  activate
  repeat with w in windows
    if (title of w) starts with "Nous" then set index of w to 1
  end repeat
end tell''')


def mac_permissions():
    """{'access': bool, 'screen': bool} for this app on a Mac; both True elsewhere."""
    if not IS_MAC:
        return {"access": True, "screen": True}
    out = {"access": True, "screen": True}
    try:
        import ctypes
        a = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        a.AXIsProcessTrusted.restype = ctypes.c_bool
        out["access"] = bool(a.AXIsProcessTrusted())
    except Exception:
        pass
    try:
        import ctypes
        c = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
        c.CGPreflightScreenCaptureAccess.restype = ctypes.c_bool
        out["screen"] = bool(c.CGPreflightScreenCaptureAccess())
    except Exception:
        pass
    return out


def mac_open_privacy(which):
    pane = {"access": "Privacy_Accessibility", "screen": "Privacy_ScreenCapture"}.get(which)
    if not pane:
        return False
    if which == "screen":
        try:
            import ctypes
            c = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            c.CGRequestScreenCaptureAccess.restype = ctypes.c_bool
            c.CGRequestScreenCaptureAccess()
        except Exception:
            pass
    subprocess.Popen(["open", f"x-apple.systempreferences:com.apple.preference.security?{pane}"])
    return True


def open_folder(path):
    if IS_WIN:
        os.startfile(path)  # noqa
    elif IS_MAC:
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


def clip_get():
    if not IS_MAC:
        return None
    try:
        r = subprocess.run(["pbpaste"], capture_output=True, timeout=3)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None
    except Exception:
        return None


def clip_set(text):
    if not IS_MAC:
        return False
    try:
        r = subprocess.run(["pbcopy"], input=text.encode("utf-8"), timeout=3)
        return r.returncode == 0
    except Exception:
        return False


def system_note():
    """Extra instructions for the model about this kind of computer."""
    if IS_MAC:
        return ("The computer is a Mac. Use cmd (the Command key) where Windows would use ctrl: cmd+c, cmd+v, cmd+a, cmd+t, cmd+w, cmd+s, cmd+f. "
                "Open an app by pressing cmd+space, typing its name, then pressing Return. There is no Start menu or taskbar: the Dock is at the edge of the screen and the menu bar is at the top. "
                "Use Finder instead of File Explorer, TextEdit instead of Notepad, and Safari or Chrome for the web.")
    return ""
