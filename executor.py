"""Does the real clicking and typing on the user's computer (Windows and Mac)."""
import base64
import io
import math
import sys
import time

import plat

KEY_MAP = {
    "return": "enter", "escape": "esc", "super": "win", "page_down": "pagedown",
    "page_up": "pageup", "backspace": "backspace", "delete": "delete", "tab": "tab",
    "space": "space", "up": "up", "down": "down", "left": "left", "right": "right",
    "control": "ctrl", "ctrl": "ctrl", "alt": "alt", "shift": "shift",
}


if plat.IS_MAC:  # Mac names: Command and Option instead of Windows key and Alt
    KEY_MAP.update({"super": "command", "win": "command", "windows": "command", "cmd": "command", "command": "command",
                    "meta": "command", "alt": "option", "option": "option", "opt": "option"})
PASTE_KEY = "command" if plat.IS_MAC else "ctrl"
SCROLL_UNIT = 5 if plat.IS_MAC else 120  # a Mac scrolls by lines, Windows by wheel notches of 120


def scale_factor(width: int, height: int) -> float:
    """Keep screenshots inside the API's size limits (conservative values from the docs)."""
    return min(1.0, 1568 / max(width, height), math.sqrt(920_000 / (width * height)))


def _map_key(k: str) -> str:
    return KEY_MAP.get(k.strip().lower(), k.strip().lower())


class Executor:
    def __init__(self):
        if plat.IS_WIN:
            try:  # make coordinates match real pixels on high-DPI Windows screens
                import ctypes
                ctypes.windll.user32.SetProcessDPIAware()
            except Exception:
                pass
        import pyautogui
        pyautogui.FAILSAFE = True   # slam the mouse into a screen corner to abort
        pyautogui.PAUSE = 0.02
        self.pg = pyautogui
        w, h = pyautogui.size()
        self.scale = scale_factor(w, h)
        self.size = (w, h)

    def _shot(self):
        img = self.pg.screenshot()
        # A Retina Mac gives a picture with twice the pixels of the screen's point size; always return the size the model's clicks are scaled to.
        target = (max(1, int(self.size[0] * self.scale)), max(1, int(self.size[1] * self.scale)))
        if img.size != target:
            img = img.resize(target)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="JPEG", quality=80)  # much smaller than PNG, so it uploads faster
        return base64.b64encode(buf.getvalue()).decode()

    def settle(self, least=0.12, most=0.6):
        """Wait only as long as the screen is still changing: stop as soon as two small looks in a row match."""
        t0 = time.time()
        time.sleep(least)
        try:
            def look():
                return self.pg.screenshot().resize((48, 27)).tobytes()
            prev = look()
            while time.time() - t0 < most:
                time.sleep(0.07)
                cur = look()
                if cur == prev:
                    return
                prev = cur
        except Exception:
            time.sleep(max(0.0, 0.5 - (time.time() - t0)))

    def screenshot_block(self):
        return [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                              "data": self._shot()}}]

    def _xy(self, coord):
        if not coord:
            return None
        return int(coord[0] / self.scale), int(coord[1] / self.scale)

    def _type_text(self, text):
        """Type text reliably. Short ASCII is typed key by key; long, multi-line or
        non-ASCII text is pasted through the clipboard (typing fast drops characters)."""
        pg = self.pg
        short = text.isascii() and "\n" not in text and len(text) <= 60
        if short:
            pg.write(text, interval=0.02)
            return
        old = _clip_get()
        if _clip_set(text):
            pg.hotkey(PASTE_KEY, "v")
            time.sleep(0.3)
            if old is not None:
                _clip_set(old)
            return
        try:
            import pyperclip  # fallback when the Windows clipboard call is not available
            pyperclip.copy(text)
            pg.hotkey(PASTE_KEY, "v")
            time.sleep(0.3)
            return
        except Exception:
            pass
        for i in range(0, len(text), 40):  # last resort: slow chunked typing
            pg.write(text[i:i + 40], interval=0.03)

    def run(self, name: str, inp: dict):
        pg = self.pg
        if name == "screenshot":
            return self.screenshot_block()
        if name == "zoom":
            x0, y0, x1, y1 = [int(v / self.scale) for v in inp["region"]]
            img = pg.screenshot(region=(x0, y0, x1 - x0, y1 - y0))
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                  "data": base64.b64encode(buf.getvalue()).decode()}}]
        if name in ("left_click", "right_click", "middle_click", "double_click", "triple_click"):
            xy = self._xy(inp.get("coordinate"))
            button = {"left_click": "left", "right_click": "right", "middle_click": "middle",
                      "double_click": "left", "triple_click": "left"}[name]
            clicks = {"double_click": 2, "triple_click": 3}.get(name, 1)
            mods = [_map_key(m) for m in (inp.get("text") or "").split("+") if m]
            for m in mods:
                pg.keyDown(m)
            try:
                if xy:
                    pg.click(xy[0], xy[1], clicks=clicks, button=button)
                else:
                    pg.click(clicks=clicks, button=button)
            finally:
                for m in reversed(mods):
                    pg.keyUp(m)
            return "OK"
        if name == "mouse_move":
            xy = self._xy(inp["coordinate"])
            pg.moveTo(xy[0], xy[1])
            return "OK"
        if name == "left_click_drag":
            s = self._xy(inp["start_coordinate"])
            e = self._xy(inp["coordinate"])
            pg.moveTo(s[0], s[1])
            pg.dragTo(e[0], e[1], duration=0.25, button="left")
            return "OK"
        if name == "cursor_position":
            x, y = pg.position()
            return f"X={int(x * self.scale)}, Y={int(y * self.scale)}"
        if name == "scroll":
            xy = self._xy(inp.get("coordinate"))
            if xy:
                pg.moveTo(xy[0], xy[1])
            amt = int(inp.get("scroll_amount", 3))
            d = inp.get("scroll_direction", "down")
            if d in ("up", "down"):
                pg.scroll(amt * SCROLL_UNIT if d == "up" else -amt * SCROLL_UNIT)
            else:
                pg.hscroll(amt * SCROLL_UNIT if d == "right" else -amt * SCROLL_UNIT)
            return "OK"
        if name == "type":
            text = inp["text"]
            self._type_text(text)
            return "OK"
        if name == "key":
            keys = [_map_key(k) for k in inp["text"].replace(" ", "").split("+")]
            for _ in range(int(inp.get("repeat", 1))):
                pg.hotkey(*keys)
            return "OK"
        if name == "wait":
            time.sleep(min(float(inp.get("duration", 1)), 30))
            return "OK"
        raise ValueError(f"Unimplemented action: {name}")


def _win_api():
    import ctypes
    from ctypes import wintypes
    u, k = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32", use_last_error=True)
    u.OpenClipboard.argtypes = [wintypes.HWND]
    u.OpenClipboard.restype = wintypes.BOOL
    u.CloseClipboard.restype = wintypes.BOOL
    u.EmptyClipboard.restype = wintypes.BOOL
    u.GetClipboardData.argtypes = [wintypes.UINT]
    u.GetClipboardData.restype = wintypes.HANDLE
    u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    u.SetClipboardData.restype = wintypes.HANDLE
    k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    k.GlobalAlloc.restype = wintypes.HGLOBAL
    k.GlobalLock.argtypes = [wintypes.HGLOBAL]
    k.GlobalLock.restype = wintypes.LPVOID
    k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    k.GlobalUnlock.restype = wintypes.BOOL
    return u, k


def _open_clipboard(u):
    for _ in range(10):  # another program may hold it for a moment
        if u.OpenClipboard(None):
            return True
        time.sleep(0.05)
    return False


def _clip_get():
    """Current text on the Windows clipboard, or None (not Windows, empty, or not text)."""
    if plat.IS_MAC:
        return plat.clip_get()
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        u, k = _win_api()
        if not _open_clipboard(u):
            return None
        try:
            h = u.GetClipboardData(13)  # CF_UNICODETEXT
            if not h:
                return None
            ptr = k.GlobalLock(h)
            if not ptr:
                return None
            try:
                return ctypes.wstring_at(ptr)
            finally:
                k.GlobalUnlock(h)
        finally:
            u.CloseClipboard()
    except Exception:
        return None


def _clip_set(text):
    """Put text on the Windows clipboard. Returns True on success."""
    if plat.IS_MAC:
        return plat.clip_set(text)
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        u, k = _win_api()
        data = (text + "\0").encode("utf-16-le")
        if not _open_clipboard(u):
            return False
        try:
            u.EmptyClipboard()
            h = k.GlobalAlloc(0x0002, len(data))  # GMEM_MOVEABLE
            if not h:
                return False
            ptr = k.GlobalLock(h)
            if not ptr:
                return False
            ctypes.memmove(ptr, data, len(data))
            k.GlobalUnlock(h)
            return bool(u.SetClipboardData(13, h))
        finally:
            u.CloseClipboard()
    except Exception:
        return False
