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


class CursorOverlay:
    def __init__(self):
        self._stop = threading.Event()
        self._t = None

    def start(self):
        if os.name != "nt":
            return
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def stop(self):
        self._stop.set()

    def _run(self):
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
            pass  # no overlay is fine; the task still works
