"""A sharp black dart pointer with a white outline, drawn over the real cursor while Nous works.
Click-through (never takes a click), always on top. Windows only; quietly does nothing if anything is missing."""
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = (1, 1, 1)  # colour that becomes see-through


DART = [(4, 4), (22, 12.5), (12.8, 15.2), (10.8, 25)]  # the "dart" pointer; its tip is at (4, 4)


def build_image(scale=8, ui=1.0):
    """Returns (PIL image, hotspot offset). A black dart with a white outline, no logo, drawn big and shrunk
    so its edges stay sharp. The outer edge is cut hard (no blend with the see-through colour) so no dark halo shows."""
    from PIL import Image, ImageDraw
    W = H = 28
    px = max(1.0, ui) * 1.25  # device pixels per design unit
    out_w, out_h = max(1, round(W * px)), max(1, round(H * px))
    S = scale * px
    big = Image.new("RGBA", (round(W * S), round(H * S)), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    pts = [(x * S, y * S) for x, y in DART]
    d.polygon(pts, fill=(255, 255, 255, 255))
    d.line(pts + [pts[0]], fill=(255, 255, 255, 255), width=round(3.2 * S), joint="curve")
    for x, y in pts:  # round the outline corners
        r = 1.6 * S
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255, 255))
    d.polygon(pts, fill=(11, 11, 13, 255))
    d.line(pts + [pts[0]], fill=(11, 11, 13, 255), width=round(0.6 * S), joint="curve")
    small = big.resize((out_w, out_h), Image.LANCZOS)
    img = Image.new("RGB", (out_w, out_h), KEY)
    sp, ip = small.load(), img.load()
    for yy in range(out_h):
        for xx in range(out_w):
            r_, g_, b_, a_ = sp[xx, yy]
            if a_ >= 128:  # keep the colour of the pixel, cut the edge hard
                ip[xx, yy] = (r_, g_, b_)
    return img, round(DART[0][0] * px)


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
    """Makes the real pointer invisible while Nous draws its own. Undone by restore_system_cursor()."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        u = ctypes.windll.user32
        u.CreateCursor.restype = ctypes.c_void_p
        u.SetSystemCursor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        and_mask = (ctypes.c_ubyte * 128)(*([0xFF] * 128))
        xor_mask = (ctypes.c_ubyte * 128)(*([0x00] * 128))
        for cid in _CURSOR_IDS:  # each call hands its cursor to Windows, so make a fresh blank one every time
            h = u.CreateCursor(None, 0, 0, 32, 32, and_mask, xor_mask)
            if h:
                u.SetSystemCursor(ctypes.c_void_p(h), cid)
        import atexit
        atexit.register(restore_system_cursor)
        return True
    except Exception:
        restore_system_cursor()
        return False


class CursorOverlay:
    def __init__(self):
        self._stop = threading.Event()
        self._t = None

    def start(self):
        if os.name != "nt":
            return
        self._hid = hide_system_cursor()
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def stop(self):
        self._stop.set()
        if getattr(self, "_hid", False):
            restore_system_cursor()

    def _run(self):
        try:
            self._body()
        finally:
            import gc
            gc.collect()

    def _body(self):
        try:
            import ctypes
            import tkinter as tk
            from PIL import ImageTk
            import pyautogui
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
            ui = 1.0
            try:  # bigger on high-DPI screens so it stays the same visual size
                ui = max(1.0, min(2.5, ctypes.windll.user32.GetDpiForSystem() / 96.0))
            except Exception:
                pass
            img, pad = build_image(ui=ui)
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            key = "#%02x%02x%02x" % KEY
            root.configure(bg=key)
            root.attributes("-transparentcolor", key)
            photo = ImageTk.PhotoImage(img)
            lab = tk.Label(root, image=photo, bd=0, highlightthickness=0, bg=key)
            lab.pack()
            root.geometry(f"{img.width}x{img.height}+0+0")
            root.update_idletasks()
            try:  # click-through, no focus, no taskbar button
                u = ctypes.windll.user32
                hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
                GWL_EXSTYLE = -20
                ex = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
                u.SetWindowLongW(hwnd, GWL_EXSTYLE, ex | 0x80000 | 0x20 | 0x08000000 | 0x80)
            except Exception:
                pass

            def tick():
                if self._stop.is_set():
                    root.destroy()
                    return
                try:
                    x, y = pyautogui.position()
                    root.geometry(f"+{int(x) - pad}+{int(y) - pad}")
                    root.attributes("-topmost", True)
                except Exception:
                    pass
                root.after(16, tick)

            tick()
            root.mainloop()
        except Exception:
            restore_system_cursor()  # no overlay drawn, so never leave the real pointer hidden


PKEY = (58, 58, 62)  # see-through colour for the status card
BORDER = (84, 84, 90)


def _font(px):
    from PIL import ImageFont
    for name in ("segoeui.ttf", "SegoeUI.ttf", "arial.ttf", "DejaVuSans.ttf"):
        for base in (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), "/usr/share/fonts/truetype/dejavu"):
            try:
                return ImageFont.truetype(os.path.join(base, name), px)
            except Exception:
                pass
    return ImageFont.load_default()


def render_bar(text, ui=1.0, W=320, H=56):
    """The status bar as a smooth RGBA picture (drawn 4x and shrunk, so every edge is anti-aliased)."""
    from PIL import Image, ImageDraw
    w, h, S = round(W * ui), round(H * ui), 4
    big = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(big)
    r = h * S // 2
    d.rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=r, fill=(255, 255, 255, 46))      # soft light rim
    d.rounded_rectangle([S, S, w * S - 1 - S, h * S - 1 - S], radius=r - S, fill=(38, 38, 42, 236))
    msz = round(26 * ui) * S
    try:
        mk = Image.open(os.path.join(HERE, "ui", "mark-white.png")).convert("RGBA")
        mk.thumbnail((msz, msz), Image.LANCZOS)
        big.alpha_composite(mk, (round(24 * ui) * S + (msz - mk.width) // 2, (h * S - mk.height) // 2))
    except Exception:
        pass
    f = _font(round(15 * ui) * S)
    d.text((round(24 * ui) * S + msz + round(12 * ui) * S, h * S // 2), text, font=f, fill=(246, 246, 247, 255), anchor="lm")
    br = round(18 * ui) * S
    cx = w * S - round(15 * ui) * S - br
    d.ellipse([cx - br, h * S // 2 - br, cx + br, h * S // 2 + br], fill=(255, 255, 255, 255))
    q = round(6.5 * ui) * S
    d.rounded_rectangle([cx - q, h * S // 2 - q, cx + q, h * S // 2 + q], radius=S * 2, fill=(17, 17, 19, 255))
    return big.resize((w, h), Image.LANCZOS), (cx - br) // S


def _show_layered(hwnd, img, x, y):
    """Puts a per-pixel-alpha picture on a window (smooth edges, real see-through). Returns True if Windows took it."""
    import ctypes
    from ctypes import wintypes as wt
    u, g = ctypes.windll.user32, ctypes.windll.gdi32
    w, h = img.size
    px = bytearray(img.tobytes("raw", "BGRA"))
    for i in range(0, len(px), 4):  # premultiply
        a = px[i + 3]
        if a != 255:
            px[i] = px[i] * a // 255
            px[i + 1] = px[i + 1] * a // 255
            px[i + 2] = px[i + 2] * a // 255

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
    hwnd = wt.HWND(hwnd)
    screen = u.GetDC(None)
    mem = g.CreateCompatibleDC(screen)
    bih = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, w * h * 4, 0, 0, 0, 0)
    bits = ctypes.c_void_p()
    bmp = g.CreateDIBSection(mem, ctypes.byref(bih), 0, ctypes.byref(bits), None, 0)
    ok = False
    try:
        if bmp and bits:
            ctypes.memmove(bits, bytes(px), len(px))
            old = g.SelectObject(mem, bmp)
            ok = bool(u.UpdateLayeredWindow(hwnd, screen, ctypes.byref(PT(int(x), int(y))), ctypes.byref(SZ(w, h)),
                                            mem, ctypes.byref(PT(0, 0)), 0, ctypes.byref(BF(0, 0, 255, 1)), 2))
            g.SelectObject(mem, old)
    finally:
        if bmp:
            g.DeleteObject(bmp)
        g.DeleteDC(mem)
        u.ReleaseDC(None, screen)
    return ok


class StatusPill:
    """A round dark bar at the top centre of the screen while Nous works: the Nous mark, what it is doing now, and a
    stop button. Smooth edges and real see-through (per-pixel alpha); falls back to a simpler window if Windows refuses.
    Windows only; quietly does nothing if anything is missing."""

    W, H = 320, 56

    def __init__(self, get_text, on_stop):
        self._get, self._stop_cb = get_text, on_stop
        self._done = threading.Event()

    def start(self):
        if os.name != "nt":
            return
        threading.Thread(target=self._run, daemon=True).start()

    def stop(self):
        self._done.set()

    def _run(self):
        try:
            if not self._layered():
                self._canvas_body()
        finally:
            import gc
            gc.collect()  # free the Tk objects in this thread, so no other thread tears them down

    def _layered(self):
        try:
            import ctypes
            import tkinter as tk
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
            ui = 1.0
            try:
                ui = max(1.0, min(2.5, ctypes.windll.user32.GetDpiForSystem() / 96.0))
            except Exception:
                pass
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            root.geometry("1x1+0+0")
            root.update_idletasks()
            u = ctypes.windll.user32
            u.GetParent.restype = ctypes.c_void_p
            u.GetWindowLongW.restype = ctypes.c_long
            hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
            ex = u.GetWindowLongW(ctypes.c_void_p(hwnd), -20)
            u.SetWindowLongW(ctypes.c_void_p(hwnd), -20, ex | 0x80000 | 0x08000000 | 0x80)
            text = [self._get() or "Working"]
            img, stop_x = render_bar(text[0][:30], ui, self.W, self.H)
            sw = root.winfo_screenwidth()
            px_, py_ = (sw - img.width) // 2, round(14 * ui)
            if not _show_layered(hwnd, img, px_, py_):
                root.destroy()
                return False

            def click(e):
                if e.x >= stop_x - 6:
                    try:
                        self._stop_cb()
                    except Exception:
                        pass
            root.bind("<Button-1>", click)
            root.geometry(f"{img.width}x{img.height}+{px_}+{py_}")

            def tick():
                if self._done.is_set():
                    root.destroy()
                    return
                try:
                    t = (self._get() or "Working")[:30]
                    if t != text[0]:
                        text[0] = t
                        im, _ = render_bar(t, ui, self.W, self.H)
                        _show_layered(hwnd, im, px_, py_)
                    root.attributes("-topmost", True)
                except Exception:
                    pass
                root.after(300, tick)

            tick()
            root.mainloop()
            return True
        except Exception:
            return False

    def _canvas_body(self):
        try:
            import ctypes
            import tkinter as tk
            from PIL import Image, ImageDraw, ImageTk
            try:
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
            ui = 1.0
            try:
                ui = max(1.0, min(2.5, ctypes.windll.user32.GetDpiForSystem() / 96.0))
            except Exception:
                pass
            w, h = round(self.W * ui), round(self.H * ui)
            S = 4
            big = Image.new("RGBA", (w * S, h * S), (0, 0, 0, 0))
            bd = ImageDraw.Draw(big)
            rad = h * S // 2  # fully round ends
            bd.rounded_rectangle([0, 0, w * S - 1, h * S - 1], radius=rad, fill=BORDER + (255,))
            bd.rounded_rectangle([2 * S, 2 * S, w * S - 1 - 2 * S, h * S - 1 - 2 * S], radius=rad - 2 * S, fill=(44, 44, 47, 255))
            small = big.resize((w, h), Image.LANCZOS)
            # the see-through colour is nearly the border colour, so the soft edge shows no dark halo
            img = Image.new("RGB", (w, h), PKEY)
            img.paste(small.convert("RGB"), mask=small.split()[3].point(lambda a: 255 if a >= 70 else 0))
            root = tk.Tk()
            root.overrideredirect(True)
            root.attributes("-topmost", True)
            key = "#%02x%02x%02x" % PKEY
            root.configure(bg=key)
            root.attributes("-transparentcolor", key)
            root.attributes("-alpha", 0.9)
            photo = ImageTk.PhotoImage(img)
            cv = tk.Canvas(root, width=w, height=h, bd=0, highlightthickness=0, bg=key)
            cv.pack()
            cv.create_image(0, 0, image=photo, anchor="nw")
            # the spinning mark (12 pre-rotated frames)
            msz = round(24 * ui)
            frames = []
            try:
                mk = Image.open(os.path.join(HERE, "ui", "mark-white.png")).convert("RGBA")
                mk.thumbnail((msz, msz), Image.LANCZOS)
                sq = Image.new("RGBA", (msz, msz), (0, 0, 0, 0))
                sq.paste(mk, ((msz - mk.width) // 2, (msz - mk.height) // 2))
                for k in range(12):
                    frames.append(ImageTk.PhotoImage(sq.rotate(-30 * k, resample=Image.BICUBIC)))
            except Exception:
                pass
            mx = round(22 * ui) + msz // 2
            mark_item = cv.create_image(mx, h // 2, image=frames[0]) if frames else None
            font = ("Segoe UI", max(9, round(10 * ui * 0.8)))
            tx = round(22 * ui) + msz + round(10 * ui)
            txt = cv.create_text(tx, h // 2, text="Working", fill="#f4f4f5", font=font, anchor="w")
            br = round(17 * ui)  # the usual stop button: a dark circle with a white square
            bcx = w - round(14 * ui) - br
            bx0 = bcx - br
            cv.create_oval(bcx - br, h // 2 - br, bcx + br, h // 2 + br, fill="#ffffff", outline="")
            sq = round(6 * ui)
            cv.create_rectangle(bcx - sq, h // 2 - sq, bcx + sq, h // 2 + sq, fill="#111111", outline="")

            def click(e):
                if e.x >= bx0 - 4:
                    try:
                        self._stop_cb()
                    except Exception:
                        pass
            cv.bind("<Button-1>", click)
            sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
            root.geometry(f"{w}x{h}+{(sw - w) // 2}+{round(14 * ui)}")
            root.update_idletasks()
            try:  # no focus, no taskbar button
                u = ctypes.windll.user32
                hwnd = u.GetParent(root.winfo_id()) or root.winfo_id()
                ex = u.GetWindowLongW(hwnd, -20)
                u.SetWindowLongW(hwnd, -20, ex | 0x08000000 | 0x80)
            except Exception:
                pass
            last = [""]
            n = [0]

            def tick():
                if self._done.is_set():
                    root.destroy()
                    return
                try:
                    n[0] += 1
                    if frames:
                        cv.itemconfigure(mark_item, image=frames[n[0] % 12])
                    if n[0] % 4 == 0:
                        t = (self._get() or "Working")[:30]
                        if t != last[0]:
                            last[0] = t
                            cv.itemconfigure(txt, text=t)
                        root.attributes("-topmost", True)
                except Exception:
                    pass
                root.after(90, tick)

            tick()
            root.mainloop()
        except Exception:
            pass
