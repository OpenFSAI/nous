"""On-screen pieces drawn while Nous works: Nous's own dart pointer (the real pointer is hidden) and a spinning Nous
logo at the top of the screen. Both are drawn with per-pixel transparency, so edges are smooth at any screen sharpness.
Windows only; quietly does nothing if anything is missing (and then never hides the real pointer)."""
import os
import threading
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))

DART = [(4, 4), (22, 12.5), (12.8, 15.2), (10.8, 25)]  # the "dart" pointer; its tip is at (4, 4)


def _log(where):
    try:
        base = os.environ.get("NOUS_DATA") or os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "Nous")
        os.makedirs(base, exist_ok=True)
        with open(os.path.join(base, "overlay.log"), "a", encoding="utf-8") as f:
            f.write(f"--- {where}\n{traceback.format_exc()}\n")
    except Exception:
        pass


def _dpi_scale():
    try:
        import ctypes
        ctypes.windll.user32.SetProcessDPIAware()
        return max(1.0, min(3.0, ctypes.windll.user32.GetDpiForSystem() / 96.0))
    except Exception:
        return 1.0


# ----------------------------------------------------------------------------- pictures

def build_dart(ui=1.0, scale=8):
    """Returns (RGBA picture, hotspot offset): a black dart with a white outline, smooth edges, no logo."""
    from PIL import Image, ImageDraw
    W = H = 28
    px = max(1.0, ui) * 1.5  # device pixels per design unit
    out_w, out_h = max(1, round(W * px)), max(1, round(H * px))
    S = scale * px
    big = Image.new("RGBA", (round(W * S), round(H * S)), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    pts = [(x * S, y * S) for x, y in DART]
    d.polygon(pts, fill=(255, 255, 255, 255))
    d.line(pts + [pts[0]], fill=(255, 255, 255, 255), width=round(3.2 * S), joint="curve")
    for x, y in pts:
        r = 1.6 * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
    d.polygon(pts, fill=(11, 11, 13, 255))
    d.line(pts + [pts[0]], fill=(11, 11, 13, 255), width=round(0.6 * S), joint="curve")
    return big.resize((out_w, out_h), Image.LANCZOS), round(DART[0][0] * px)


def build_pulse_frames(ui=1.0, size=70, frames=36):
    """The Nous logo with a soft shadow, beating like a heart (two quick pulses, then a rest). Drawn big and shrunk."""
    import math
    from PIL import Image, ImageFilter
    n = round(size * ui)
    pad = round(n * 0.30)
    full = n + 2 * pad
    S = 3
    mk = Image.open(os.path.join(HERE, "ui", "mark-white.png")).convert("RGBA")
    mk.thumbnail((n * S, n * S), Image.LANCZOS)
    base = Image.new("RGBA", (full * S, full * S), (0, 0, 0, 0))
    ox, oy = (full * S - mk.width) // 2, (full * S - mk.height) // 2
    shadow = Image.new("RGBA", base.size, (0, 0, 0, 0))
    shadow.paste(Image.new("RGBA", mk.size, (0, 0, 0, 255)), (ox, oy + round(2 * S * ui)), mk)
    shadow = shadow.filter(ImageFilter.GaussianBlur(radius=3.2 * S * ui))
    shadow.putalpha(shadow.split()[3].point(lambda a: int(a * 0.75)))
    base.alpha_composite(shadow)
    base.alpha_composite(mk, (ox, oy))

    def beat(t):  # t in 0..1: a strong pulse, a softer second one, then a rest
        g = lambda c, w: math.exp(-((t - c) / w) ** 2)
        return 1.0 + 0.17 * g(0.10, 0.055) + 0.11 * g(0.27, 0.05)
    out = []
    for k in range(frames):
        sc = beat(k / frames)
        sz = max(8, round(full * S * sc))
        im = base.resize((sz, sz), Image.LANCZOS)
        canvas = Image.new("RGBA", base.size, (0, 0, 0, 0))
        canvas.alpha_composite(im, ((base.width - sz) // 2, (base.height - sz) // 2)) if sz <= base.width else canvas.alpha_composite(im.crop(((sz - base.width) // 2, (sz - base.height) // 2, (sz + base.width) // 2, (sz + base.height) // 2)), (0, 0))
        out.append(canvas.resize((full, full), Image.LANCZOS))
    return out


# ----------------------------------------------------------------------------- Windows plumbing

def prep(img):
    """A smooth RGBA picture -> (width, height, premultiplied BGRA bytes) ready for Windows."""
    from PIL import Image, ImageChops
    r, g, b, a = img.convert("RGBA").split()
    pm = Image.merge("RGBA", (ImageChops.multiply(r, a), ImageChops.multiply(g, a), ImageChops.multiply(b, a), a))
    return img.width, img.height, pm.tobytes("raw", "BGRA")


def _api():
    import ctypes
    from ctypes import wintypes as wt
    u, g = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("gdi32", use_last_error=True)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD)]

    class BF(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte), ("AlphaFormat", ctypes.c_ubyte)]

    class PT(ctypes.Structure):
        _fields_ = [("x", wt.LONG), ("y", wt.LONG)]

    class SZ(ctypes.Structure):
        _fields_ = [("cx", wt.LONG), ("cy", wt.LONG)]

    u.GetDC.restype = wt.HDC
    u.GetDC.argtypes = [wt.HWND]
    u.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    g.CreateCompatibleDC.restype = wt.HDC
    g.CreateCompatibleDC.argtypes = [wt.HDC]
    g.CreateDIBSection.restype = wt.HBITMAP
    g.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
    g.SelectObject.restype = wt.HGDIOBJ
    g.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    g.DeleteObject.argtypes = [wt.HGDIOBJ]
    g.DeleteDC.argtypes = [wt.HDC]
    u.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(PT), ctypes.POINTER(SZ), wt.HDC, ctypes.POINTER(PT), wt.COLORREF, ctypes.POINTER(BF), wt.DWORD]
    u.UpdateLayeredWindow.restype = wt.BOOL
    return u, g, BIH, BF, PT, SZ


_API = None


def show_layered(hwnd, prepared, x, y):
    """Puts a prepared picture on a layered window at (x, y): smooth edges, real see-through. True if Windows took it."""
    import ctypes
    from ctypes import wintypes as wt
    global _API
    if _API is None:
        _API = _api()
    u, g, BIH, BF, PT, SZ = _API
    w, h, data = prepared
    screen = u.GetDC(None)
    mem = g.CreateCompatibleDC(screen)
    bih = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    bmp = g.CreateDIBSection(mem, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
    ok = False
    try:
        if bmp and bits:
            ctypes.memmove(bits, data, len(data))
            old = g.SelectObject(mem, bmp)
            ok = bool(u.UpdateLayeredWindow(wt.HWND(hwnd), screen, ctypes.byref(PT(int(x), int(y))), ctypes.byref(SZ(w, h)),
                                            mem, ctypes.byref(PT(0, 0)), 0, ctypes.byref(BF(0, 0, 255, 1)), 2))
            g.SelectObject(mem, old)
    finally:
        if bmp:
            g.DeleteObject(bmp)
        g.DeleteDC(mem)
        u.ReleaseDC(None, screen)
    return ok


def make_host(click_through):
    """A bare Tk window turned into a layered, no-focus, always-on-top window. Returns (root, hwnd)."""
    import ctypes
    import tkinter as tk
    root = tk.Tk()
    root.overrideredirect(True)
    root.attributes("-topmost", True)
    root.geometry("2x2+0+0")
    root.update_idletasks()
    u = ctypes.windll.user32
    u.GetParent.restype = ctypes.c_void_p
    u.GetParent.argtypes = [ctypes.c_void_p]
    u.GetWindowLongW.restype = ctypes.c_long
    u.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
    u.SetWindowLongW.restype = ctypes.c_long
    u.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
    inner = root.winfo_id()
    hwnd = u.GetParent(inner) or inner
    ex = u.GetWindowLongW(hwnd, -20)
    flags = 0x80000 | 0x08000000 | 0x80 | (0x20 if click_through else 0)  # layered, no focus, tool window, click-through
    u.SetWindowLongW(hwnd, -20, ex | flags)
    return root, hwnd


# ----------------------------------------------------------------------------- the real pointer

_CURSOR_IDS = (32512, 32513, 32514, 32515, 32516, 32642, 32643, 32644, 32645, 32646, 32648, 32649, 32650)


def restore_system_cursor():
    """Gives back the normal Windows pointers. Safe to call any time (also on app start, in case of a crash)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.user32.SystemParametersInfoW(0x57, 0, None, 0)  # SPI_SETCURSORS
    except Exception:
        pass


def hide_system_cursor():
    """Makes the real pointer invisible. Undone by restore_system_cursor(). Returns True if it worked."""
    if os.name != "nt":
        return False
    try:
        import atexit
        import ctypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        u.CreateCursor.restype = ctypes.c_void_p
        u.CreateCursor.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]
        u.SetSystemCursor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        u.SetSystemCursor.restype = ctypes.c_int
        and_mask = (ctypes.c_ubyte * 128)(*([0xFF] * 128))
        xor_mask = (ctypes.c_ubyte * 128)(*([0x00] * 128))
        done = 0
        for cid in _CURSOR_IDS:  # each call hands its cursor to Windows, so make a fresh blank one every time
            h = u.CreateCursor(None, 0, 0, 32, 32, ctypes.addressof(and_mask), ctypes.addressof(xor_mask))
            if h and u.SetSystemCursor(h, cid):
                done += 1
        atexit.register(restore_system_cursor)
        if not done:
            restore_system_cursor()
        return done > 0
    except Exception:
        _log("hide_system_cursor")
        restore_system_cursor()
        return False


class CursorOverlay:
    """Nous's own pointer, drawn over the screen at the real pointer's position. Click-through. The real pointer is
    hidden only once this is on screen, and always given back when it ends."""

    def __init__(self):
        self._stop = threading.Event()
        self._hid = False

    def start(self):
        if os.name != "nt":
            return
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._stop.set()

    def _run(self):
        try:
            self._body()
        except Exception:
            _log("CursorOverlay")
        finally:
            if self._hid:
                restore_system_cursor()
            import gc
            gc.collect()  # free the Tk objects in this thread, so no other thread tears them down

    def _body(self):
        import pyautogui
        ui = _dpi_scale()
        img, pad = build_dart(ui=ui)
        prepared = prep(img)
        root, hwnd = make_host(True)
        x, y = pyautogui.position()
        if not show_layered(hwnd, prepared, int(x) - pad, int(y) - pad):
            raise RuntimeError("Windows would not show the pointer window")
        self._hid = hide_system_cursor()  # only now that Nous's own pointer is visible
        last = [x, y]

        def tick():
            if self._stop.is_set():
                root.destroy()
                return
            try:
                cx, cy = pyautogui.position()
                if (cx, cy) != tuple(last):
                    last[0], last[1] = cx, cy
                    show_layered(hwnd, prepared, int(cx) - pad, int(cy) - pad)
                root.attributes("-topmost", True)
            except Exception:
                pass
            root.after(8, tick)

        tick()
        root.mainloop()
        root = tick = None  # break the Tk reference cycle here, in this thread, so no other thread ever frees Tk objects
        import gc
        gc.collect()


# ----------------------------------------------------------------------------- the logo at the top

class StatusPill:
    """The Nous logo, beating gently at the top centre of the screen while Nous works. Click it to stop.
    (Name kept from an earlier design; get_text is not shown any more.)"""

    def __init__(self, get_text, on_stop):
        self._stop_cb = on_stop
        self._done = threading.Event()

    def start(self):
        if os.name != "nt":
            return
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._done.set()

    def _run(self):
        try:
            self._body()
        except Exception:
            _log("StatusPill")
        finally:
            import gc
            gc.collect()

    def _body(self):
        ui = _dpi_scale()
        frames = [prep(f) for f in build_pulse_frames(ui)]
        w = frames[0][0]
        root, hwnd = make_host(False)
        sw = root.winfo_screenwidth()
        px_, py_ = (sw - w) // 2, round(6 * ui)
        if not show_layered(hwnd, frames[0], px_, py_):
            raise RuntimeError("Windows would not show the logo window")

        def click(e):
            try:
                self._stop_cb()
            except Exception:
                pass
        root.bind("<Button-1>", click)
        root.geometry(f"{w}x{w}+{px_}+{py_}")
        n = [0]

        def tick():
            if self._done.is_set():
                root.destroy()
                return
            try:
                n[0] += 1
                show_layered(hwnd, frames[n[0] % len(frames)], px_, py_)
                if n[0] % 30 == 0:
                    root.attributes("-topmost", True)
            except Exception:
                pass
            root.after(38, tick)

        tick()
        root.mainloop()
        root = tick = click = None
        import gc
        gc.collect()
