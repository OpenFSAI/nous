"""A black-and-silver pointer with the OpenFSAI mark beside it, drawn over the real cursor while Nous works.
Click-through (never takes a click), always on top. Windows only; quietly does nothing if anything is missing."""
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
KEY = (1, 1, 1)  # colour that becomes see-through


def build_image(scale=4, ui=1.0):
    """Returns a PIL image: arrow with its tip at (PAD, PAD), logo badge to the right."""
    from PIL import Image, ImageDraw
    S = scale
    W, H, PAD = 74, 44, 4
    img = Image.new("RGB", (W * S, H * S), KEY)
    d = ImageDraw.Draw(img)
    arrow = [(0, 0), (0, 18), (4.6, 13.8), (7.8, 21), (10.6, 19.8), (7.6, 12.8), (13.5, 12.6)]
    pts = [((x + PAD) * S, (y + PAD) * S) for x, y in arrow]
    d.polygon(pts, fill=(192, 196, 204), outline=(192, 196, 204))
    d.line(pts + [pts[0]], fill=(192, 196, 204), width=int(2.6 * S), joint="curve")
    inner = [((x * 0.8 + 1.6 + PAD) * S, (y * 0.8 + 2.0 + PAD) * S) for x, y in arrow]
    d.polygon(inner, fill=(14, 14, 18))
    # logo badge: silver disc with the black mark
    cx, cy, r = 38 + PAD, 17 + PAD + 8, 14
    d.ellipse([(cx - r) * S, (cy - r) * S, (cx + r) * S, (cy + r) * S], fill=(192, 196, 204))
    d.ellipse([(cx - r + 1.6) * S, (cy - r + 1.6) * S, (cx + r - 1.6) * S, (cy + r - 1.6) * S], fill=(228, 230, 235))
    try:
        mark = Image.open(os.path.join(HERE, "ui", "mark.png")).convert("RGBA")
        side = int(19 * S)
        mark = mark.resize((int(side * mark.width / mark.height), side), Image.LANCZOS)
        img.paste(mark, (int((cx - mark.width / S / 2) * S), int((cy - side / S / 2) * S)), mark)
    except Exception:
        pass
    return img.resize((max(1, round(W * ui)), max(1, round(H * ui))), Image.LANCZOS), round(PAD * ui)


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
