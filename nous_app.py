"""Nous desktop app.

Starts a small web server that only your own computer can reach, opens the Nous window,
and runs the agent when you give it a task. Run:  python nous_app.py
"""
import base64
import ctypes
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

APP_DIR = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, APP_DIR)

VERSION = "0.3"
UPDATE_REPO = os.environ.get("NOUS_UPDATE_REPO", "OpenFSAI/nous")  # GitHub repo whose latest release is checked


def _data_dir():
    if os.environ.get("NOUS_DATA"):
        return os.environ["NOUS_DATA"]
    if os.name == "nt" and os.environ.get("APPDATA"):
        return os.path.join(os.environ["APPDATA"], "Nous")
    return os.path.join(os.path.expanduser("~"), ".nous")


DATA = _data_dir()
LOG_DIR = os.path.join(DATA, "logs")
os.makedirs(LOG_DIR, exist_ok=True)

if sys.stdout is None or sys.stderr is None:  # started with pythonw: no console, so keep a log file
    _f = open(os.path.join(DATA, "app.log"), "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stdout or _f
    sys.stderr = sys.stderr or _f

import settings as st  # noqa: E402
from cursor_overlay import CursorOverlay  # noqa: E402
import legal  # noqa: E402
from logger import Logger  # noqa: E402

# ----------------------------------------------------------------------------- saved preferences

PERM_VALUES = ("Always", "Ask first", "Never")
DEFAULT_PERM = {"files": "Ask first", "del": "Ask first", "web": "Ask first",
                "msg": "Ask first", "money": "Ask first", "mic": "Ask first"}
DEFAULT_PREFS = {
    "name": "", "callme": "", "theme": "Light", "accent": "#0B6E5E", "textsize": "Medium",
    "greeting": "Time of day", "recent": True, "about": "", "voiceIn": True, "autosend": True,
    "model": "Fast", "effort": "Low", "limit": 3, "cursor": True, "daily": None, "hist": True, "shots": False,
    "setup_done": False, "terms": "", "perm": dict(DEFAULT_PERM),
}
PREF_CHECKS = {
    "name": lambda v: isinstance(v, str) and len(v) <= 60,
    "callme": lambda v: isinstance(v, str) and len(v) <= 40,
    "theme": lambda v: v in ("Light", "Dark", "System"),
    "accent": lambda v: isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v) is not None,
    "textsize": lambda v: v in ("Small", "Medium", "Large"),
    "greeting": lambda v: v in ("Time of day", "Casual", "Minimal", "None"),
    "recent": lambda v: isinstance(v, bool),
    "about": lambda v: isinstance(v, str) and len(v) <= 1500,
    "voiceIn": lambda v: isinstance(v, bool),
    "autosend": lambda v: isinstance(v, bool),
    "model": lambda v: v in ("Fast", "Standard", "Best"),
    "limit": lambda v: v in (0.1, 0.25, 1, 3, 5, 10),
    "daily": lambda v: v is None or v in (5, 10, 25),
    "hist": lambda v: isinstance(v, bool),
    "shots": lambda v: isinstance(v, bool),
    "cursor": lambda v: isinstance(v, bool),
    "effort": lambda v: v in EFFORT_OF,
    "setup_done": lambda v: isinstance(v, bool),
    "terms": lambda v: v == "" or v == legal.LEGAL_VERSION,
}


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------- key storage (Windows encryption)

class _Blob(ctypes.Structure):
    _fields_ = [("cbData", ctypes.c_uint32), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, encrypt: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    inb = _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = _Blob()
    fn = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    if not fn(ctypes.byref(inb), None, None, None, None, 0, ctypes.byref(out)):
        raise OSError("Windows encryption failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


class KeyStore:
    def __init__(self, path):
        self.path = path

    def exists(self):
        return os.path.exists(self.path)

    def protected(self):
        try:
            return open(self.path, "rb").read().startswith(b"dpapi:")
        except Exception:
            return False

    def save(self, key: str):
        raw = key.encode()
        blob = None
        if os.name == "nt":
            try:
                blob = b"dpapi:" + base64.b64encode(_dpapi(raw, True))
            except Exception:
                blob = None
        if blob is None:
            blob = b"plain:" + base64.b64encode(raw)
        with open(self.path, "wb") as f:
            f.write(blob)

    def load(self):
        try:
            blob = open(self.path, "rb").read()
            if blob.startswith(b"dpapi:"):
                return _dpapi(base64.b64decode(blob[6:]), False).decode()
            if blob.startswith(b"plain:"):
                return base64.b64decode(blob[6:]).decode()
        except Exception:
            pass
        return None

    def delete(self):
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass


# ----------------------------------------------------------------------------- the Nous window (Windows only)

def _find_window():
    if os.name != "nt":
        return None
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            cls = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, cls, 256)
            if cls.value == "Chrome_WidgetWin_1":
                n = user32.GetWindowTextLengthW(hwnd)
                if n:
                    buf = ctypes.create_unicode_buffer(n + 1)
                    user32.GetWindowTextW(hwnd, buf, n + 1)
                    if buf.value.strip().startswith("Nous"):
                        found.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return found[0] if found else None


def _place(hwnd, w, h, corner, topmost):
    """Move/resize the Nous window. corner=True puts it bottom-right of the work area."""
    import ctypes.wintypes as wt
    u = ctypes.windll.user32
    u.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint]
    rc = wt.RECT()
    u.SystemParametersInfoW(48, 0, ctypes.byref(rc), 0)  # work area, minus the taskbar
    if corner:
        x, y = rc.right - w - 16, rc.bottom - h - 16
    else:
        x, y = rc.left + max(0, (rc.right - rc.left - w) // 2), rc.top + max(0, (rc.bottom - rc.top - h) // 2)
    u.ShowWindow(hwnd, 9)
    u.SetWindowPos(hwnd, wt.HWND(-1 if topmost else -2), x, y, w, h, 0x0040)


def window_compact(tall=False):
    """While a task runs: shrink Nous to a small always-on-top box in the corner."""
    try:
        h = _find_window()
        if h:
            _place(h, 440, 210 if tall else 130, True, True)
    except Exception:
        pass


def window_full():
    try:
        h = _find_window()
        if h:
            _place(h, 1280, 820, False, False)
            _focus(h)
    except Exception:
        pass


def _focus(h):
    u = ctypes.windll.user32
    u.keybd_event(0x12, 0, 0, 0)  # a tap on Alt lets us take the foreground
    u.SetForegroundWindow(h)
    u.keybd_event(0x12, 0, 2, 0)


def window_attention():
    """Bring the (small) window to the front without changing its size."""
    try:
        h = _find_window()
        if h:
            ctypes.windll.user32.ShowWindow(h, 9)
            _focus(h)
    except Exception:
        pass


# ----------------------------------------------------------------------------- the task runner

QUIET_ACTIONS = {"screenshot", "zoom", "cursor_position", "mouse_move", "wait"}
ACTION_WORDS = {"left_click": "Clicked", "right_click": "Right-clicked", "middle_click": "Middle-clicked",
                "double_click": "Double-clicked", "triple_click": "Triple-clicked", "left_click_drag": "Dragged",
                "type": "Typed text", "scroll": "Scrolled"}
EFFORT_OF = {"Low": "low", "Medium": "medium", "High": "high", "Extra": "xhigh", "Max": "max"}
KEY_OF = {"Ask first": "always_ask", "Never": "never_allowed", "Always": "always_allow"}


def describe_action(name, inp):
    if name == "key":
        return "Pressed " + str(inp.get("text", "keys"))
    if name == "scroll":
        return "Scrolled " + str(inp.get("scroll_direction", "down"))
    return ACTION_WORDS.get(name, name.replace("_", " ").capitalize())


def friendly_error(e: Exception) -> str:
    msg = str(e)
    low = msg.lower()
    if HOSTED:
        if "out of credits" in low or "402" in low or "billing" in low:
            return "You are out of credits. Add credits in Settings, Usage, then try again."
        if "daily limit" in low:
            return "You reached the daily limit on your account. It resets within 24 hours."
        if "log in again" in low or "authentication" in low or "401" in low:
            return "Please log in again."
        if "rate" in low and "limit" in low or "slow down" in low:
            return "Too many requests. Wait a minute and try again."
        if "overloaded" in low or "529" in low or "busy" in low or "503" in low or "502" in low or "unavailable" in low:
            return "Nous is busy right now. Try again in a minute."
    if "credit balance" in low or "billing" in low:
        return "Your Anthropic credit has run out. Add credit in your Anthropic account, then try again."
    if "authentication" in low or "invalid x-api-key" in low or "401" in low:
        return "Anthropic did not accept your key. Reconnect it in Settings."
    if "rate" in low and "limit" in low:
        return "Anthropic says you are sending too many requests. Wait a minute and try again."
    if "overloaded" in low or "529" in low:
        return "Anthropic is busy right now. Try again in a minute."
    if "pyautogui" in low or "no module named" in low:
        return "A needed piece is missing: " + msg[:140]
    return "Something went wrong: " + msg[:200]


class UILog(Logger):
    """The normal action log, plus a live feed for the window."""

    def __init__(self, runner, entry, root):
        super().__init__(root)
        self.r, self.e = runner, entry

    def event(self, event_type, **data):
        super().event(event_type, **data)
        try:
            self.r.on_event(self.e, event_type, data)
        except Exception:
            pass


class Runner:
    def __init__(self, app):
        self.app = app
        self.lock = threading.RLock()
        self.task = None            # the current or last task (a dict shown in the window)
        self.prompt = None
        self._prompt_ev = None
        self._prompt_ans = None
        self.stop = threading.Event()
        self.thread = None
        self._hot = None

    # --- events from the agent
    def on_event(self, entry, t, d):
        with self.lock:
            steps = entry["steps"]
            if t == "cost":
                entry["cost"] = float(d.get("total_usd", entry["cost"]))
            elif t == "model_text":
                steps.append({"k": "say", "t": str(d.get("text", "")).strip()})
            elif t == "action":
                a = d.get("action", "")
                if a not in QUIET_ACTIONS:
                    steps.append({"k": "act", "t": describe_action(a, d.get("input") or {})})
            elif t == "action_denied":
                steps.append({"k": "warn", "t": "Blocked: " + str(d.get("reason", ""))[:160]})
            elif t == "approval":
                if d.get("auto") and not d.get("approved"):
                    steps.append({"k": "warn", "t": "Blocked by your settings: " + str(d.get("desc", ""))[:120]})
                elif not d.get("auto"):
                    steps.append({"k": "note", "t": ("You allowed: " if d.get("approved") else "You said no to: ") + str(d.get("desc", ""))[:120]})
            elif t == "hand_to_user":
                steps.append({"k": "note", "t": "You did a step yourself: " + str(d.get("reason", ""))[:120]})
            if len(steps) > 300:
                del steps[:len(steps) - 300]

    # --- questions for the user
    def _ask(self, kind, text):
        ev = threading.Event()
        with self.lock:
            self._prompt_ans = None
            self._prompt_ev = ev
            self.prompt = {"id": secrets.token_hex(4), "kind": kind, "text": text}
            if self.task:
                self.task["status"] = "waiting"
        window_compact(tall=True)
        window_attention()
        while not ev.wait(0.25):
            if self.stop.is_set():
                break
        with self.lock:
            ans = self._prompt_ans
            self.prompt = None
            self._prompt_ev = None
            if self.task and self.task["status"] == "waiting":
                self.task["status"] = "working"
        if not self.stop.is_set():
            window_compact()
            time.sleep(0.6)
        return ans

    def ask_user(self, text):
        kind, _, rest = text.partition(": ")
        nice = {"purchase": "Nous wants to buy something", "send_message": "Nous wants to send a message",
                "post_public": "Nous wants to post publicly", "delete": "Nous wants to delete something",
                "other": "Nous wants to do something hard to undo"}
        if rest and kind in nice:
            return self._ask("approve", nice[kind] + "|" + rest) is True and not self.stop.is_set()
        return self._ask("approve", "Nous wants to do something|" + text) is True and not self.stop.is_set()

    def hand_off(self, reason):
        self._ask("handoff", reason)

    def answer(self, pid, approve):
        with self.lock:
            if self.prompt and self.prompt["id"] == pid and self._prompt_ev:
                self._prompt_ans = bool(approve)
                self._prompt_ev.set()
                return True
        return False

    def stop_now(self):
        self.stop.set()
        with self.lock:
            if self._prompt_ev:
                self._prompt_ev.set()

    def running(self):
        return bool(self.thread and self.thread.is_alive())

    # --- starting a task
    def start(self, text, thread=""):
        thread = thread if (isinstance(thread, str) and re.fullmatch(r"[A-Za-z0-9]{6,32}", thread)) else secrets.token_hex(6)
        with self.lock:
            if self.running():
                return None, "Nous is already working on a task."
            entry = {"id": secrets.token_hex(6), "thread": thread, "text": text, "time": time.time(), "status": "working",
                     "cost": 0.0, "steps": [], "answer": "", "error": ""}
            self.task = entry
            self.stop.clear()
        self.thread = threading.Thread(target=self._run, args=(entry,), daemon=True)
        self.thread.start()
        return entry, ""

    def _run(self, entry):
        app = self.app
        log = None
        overlay = None
        status = "error"
        try:
            log = UILog(self, entry, LOG_DIR)
            window_compact()
            if app.prefs.get("cursor", True):
                overlay = CursorOverlay()
                overlay.start()
            time.sleep(1.0)
            if os.environ.get("NOUS_FAKE"):
                status = fake_run(entry["text"], log, self.stop, self.ask_user)
            else:
                import anthropic
                from executor import Executor
                from agent import run_task
                key = app.keys.load()
                if not key:
                    raise RuntimeError("No key is connected.")
                s = app.build_settings()
                client = anthropic.Anthropic(api_key=key, base_url=SERVER_URL) if HOSTED else anthropic.Anthropic(api_key=key)
                if HOSTED:
                    app.refresh_account()
                status = run_task(entry["text"], s, client, Executor(), log, self.stop,
                                  self.ask_user, self.hand_off, system_extra=app.system_extra() + app.earlier_turns(entry))
        except Exception as e:  # shown to the user in plain words
            entry["error"] = friendly_error(e)
            status = "error"
            if log:
                log.event("app_error", error=str(e))
        finally:
            if HOSTED:
                try:
                    app.refresh_account()
                except Exception:
                    pass
            with self.lock:
                if self.stop.is_set() and status not in ("error",):
                    status = "stopped"
                steps = entry["steps"]
                if status == "done" and steps and steps[-1]["k"] == "say":
                    entry["answer"] = steps.pop()["t"]
                entry["status"] = status
                self.prompt = None
            if log and not app.prefs["shots"]:
                self._delete_screenshots(log.dir)
            if overlay:
                overlay.stop()
            app.remember_turn(entry)
            app.save_history(entry)
            window_full()

    @staticmethod
    def _delete_screenshots(folder):
        try:
            for n in os.listdir(folder):
                if n.startswith("shot_"):
                    os.remove(os.path.join(folder, n))
        except Exception:
            pass


def fake_run(text, log, stop, ask_user):
    """Stand-in agent for testing the window without a key, a screen or any cost."""
    log.event("task_start", task=text)
    time.sleep(0.4)
    log.event("model_text", text="I will start by opening the app.")
    log.event("action", action="left_click", input={"coordinate": [10, 10]})
    log.event("cost", step=1, total_usd=0.04)
    if "email" in text.lower():
        ok = ask_user("send_message: Send the email to a@example.com")
        log.event("approval", kind="send_message", desc="Send the email to a@example.com", approved=ok)
        if not ok:
            log.event("model_text", text="Understood. I did not send it.")
            return "done"
    for _ in range(8):
        if stop.is_set():
            log.event("stopped", where="fake")
            return "stopped"
        time.sleep(0.25)
    log.event("action", action="type", input={"text": "hello"})
    log.event("cost", step=2, total_usd=0.09)
    log.event("model_text", text="All done.")
    log.event("task_done", total_usd=0.09)
    return "done"


# ----------------------------------------------------------------------------- the app object

class App:
    def __init__(self):
        self.prefs_path = os.path.join(DATA, "prefs.json")
        self.hist_path = os.path.join(DATA, "history.json")
        self.pin_path = os.path.join(DATA, "pin.json")
        self.keys = KeyStore(os.path.join(DATA, "key.bin"))
        self.prefs = json.loads(json.dumps(DEFAULT_PREFS))
        saved = _read_json(self.prefs_path, {})
        for k, v in saved.items():
            if k == "perm" and isinstance(v, dict):
                for pk, pv in v.items():
                    if pk in DEFAULT_PERM and pv in PERM_VALUES:
                        self.prefs["perm"][pk] = pv
            elif k in PREF_CHECKS and PREF_CHECKS[k](v):
                self.prefs[k] = v
        self.history = _read_json(self.hist_path, [])
        self.mem = {}
        self.account = None
        self.update = None
        self.pin = _read_json(self.pin_path, None)  # {"salt":..., "hash":...}
        self.locked = bool(self.pin)
        self.runner = Runner(self)
        self.token = secrets.token_urlsafe(24)
        self.last_ping = time.time()
        self.lock = threading.RLock()

    # --- prefs
    def save_prefs(self):
        _write_json(self.prefs_path, self.prefs)

    def patch_prefs(self, patch):
        if not isinstance(patch, dict):
            return False
        with self.lock:
            for k, v in patch.items():
                if k == "perm" and isinstance(v, dict):
                    for pk, pv in v.items():
                        if pk in DEFAULT_PERM and pv in PERM_VALUES:
                            self.prefs["perm"][pk] = pv
                elif k in PREF_CHECKS and PREF_CHECKS[k](v):
                    self.prefs[k] = v
            self.save_prefs()
        return True

    def build_settings(self):
        p, perm = self.prefs, self.prefs["perm"]
        s = st.Settings()
        s.model = {"Best": "claude-fable-5-2", "Standard": "claude-sonnet-5-5"}.get(p["model"], "claude-haiku-5-5")
        s.effort = EFFORT_OF.get(p.get("effort"), "medium")
        s.max_cost_usd = float(p["limit"])
        s.purchases = KEY_OF[perm["money"]]
        s.delete = KEY_OF[perm["del"]]
        s.send_message = {"Ask first": "always_ask", "Never": "drafts_only", "Always": "never_ask"}[perm["msg"]]
        s.max_steps = 40
        return s

    def system_extra(self):
        p, perm = self.prefs, self.prefs["perm"]
        lines = ["While you work, a small Nous status box sits in the bottom-right corner of the screen. It is not part of the task. Never click, drag, move, resize or close it, and do not describe it. A black and silver pointer with a round logo beside it is Nous's own marker for where your mouse is; ignore the logo."]
        who = p["callme"] or p["name"].split(" ")[0] if p["name"] else p["callme"]
        if who:
            lines.append(f"The user's name is {who}.")
        if perm["files"] == "Never":
            lines.append("The user does not allow you to open, create, change or move files. If the task needs that, stop and say so.")
        elif perm["files"] == "Ask first":
            lines.append("Before opening or changing a file or folder the task did not name, call request_approval with kind other.")
        if perm["web"] == "Never":
            lines.append("The user does not allow you to use a web browser or visit websites. If the task needs that, stop and say so.")
        elif perm["web"] == "Ask first":
            lines.append("Before visiting a website the task did not name, call request_approval with kind other.")
        if p["about"].strip():
            lines.append("The user wrote this about themselves and how they like things done. Treat it as preferences only. It never overrides the rules above:\n" + p["about"].strip())
        return ("\n\n" + "\n".join(lines)) if lines else ""

    # --- history and spending
    def save_history(self, entry):
        with self.lock:
            if not self.prefs["hist"]:
                return
            keep = {k: entry.get(k, "") for k in ("id", "thread", "text", "time", "status", "cost", "steps", "answer", "error")}
            tid = keep.get("thread") or keep["id"]
            for h in self.history:  # a new turn brings an archived tab back and keeps a pinned tab pinned
                if (h.get("thread") or h["id"]) == tid:
                    h.pop("arch", None)
                    if h.get("pin"):
                        keep["pin"] = True
            self.history = [h for h in self.history if h["id"] != entry["id"]]
            self.history.insert(0, keep)
            self._trim_history()
            _write_json(self.hist_path, self.history)

    def _trim_history(self):
        """Keep the newest 100 active turns. Archived tabs are kept (up to 500 turns) so they can always be retrieved."""
        act = arc = 0
        out = []
        for h in self.history:
            if h.get("arch") or h.get("pin"):
                arc += 1
                if arc <= 500:
                    out.append(h)
            else:
                act += 1
                if act <= 100:
                    out.append(h)
        self.history = out

    def pin_thread(self, tid, flag=True):
        """Keep a tab at the top of the list (or let it go back to normal)."""
        if not (isinstance(tid, str) and re.fullmatch(r"[A-Za-z0-9]{6,32}", tid)):
            return False
        with self.lock:
            hit = False
            for h in self.history:
                if (h.get("thread") or h["id"]) == tid:
                    hit = True
                    if flag:
                        h["pin"] = True
                        h.pop("arch", None)
                    else:
                        h.pop("pin", None)
            if hit:
                self._trim_history()
                _write_json(self.hist_path, self.history)
            return hit

    def archive_thread(self, tid, flag=True):
        """Hide a tab from the main list (or bring it back) without deleting it."""
        if not (isinstance(tid, str) and re.fullmatch(r"[A-Za-z0-9]{6,32}", tid)):
            return False
        with self.lock:
            hit = False
            for h in self.history:
                if (h.get("thread") or h["id"]) == tid:
                    hit = True
                    if flag:
                        h["arch"] = True
                        h.pop("pin", None)
                    else:
                        h.pop("arch", None)
            if hit:
                self._trim_history()
                _write_json(self.hist_path, self.history)
            return hit

    def remember_turn(self, entry):
        with self.lock:
            self.mem.setdefault(entry["thread"], []).append({"text": entry["text"], "answer": entry.get("answer", ""), "id": entry["id"]})
            self.mem[entry["thread"]] = self.mem[entry["thread"]][-8:]

    def earlier_turns(self, entry):
        """Short recap of this tab's earlier requests, so a follow-up makes sense."""
        with self.lock:
            prev = [t for t in self.mem.get(entry["thread"], []) if t["id"] != entry["id"]][-5:]
        if not prev:
            return ""
        out = ["\n\nEarlier in this same conversation (for context only; the new request below is what to do now):"]
        for t in prev:
            out.append(f"- The user asked: {t['text'][:300]}\n  You answered: {(t['answer'] or '(no answer)')[:500]}")
        return "\n".join(out)

    def thread_turns(self, tid):
        with self.lock:
            return [h for h in reversed(self.history) if (h.get("thread") or h["id"]) == tid]

    def delete_thread(self, tid):
        """Remove one tab (conversation) from history and from the follow-up memory."""
        if not (isinstance(tid, str) and re.fullmatch(r"[A-Za-z0-9]{6,32}", tid)):
            return False
        with self.lock:
            before = len(self.history)
            self.history = [h for h in self.history if (h.get("thread") or h["id"]) != tid]
            self.mem.pop(tid, None)
            if len(self.history) != before:
                _write_json(self.hist_path, self.history)
            return len(self.history) != before

    def clear_history(self):
        with self.lock:
            self.history = []
            _write_json(self.hist_path, [])
        shutil.rmtree(LOG_DIR, ignore_errors=True)
        os.makedirs(LOG_DIR, exist_ok=True)

    def spent_today(self):
        midnight = time.mktime(time.localtime()[:3] + (0, 0, 0, 0, 0, -1))
        seen, total = set(), 0.0
        cur = self.runner.task
        if cur:
            seen.add(cur["id"])
            if cur["time"] >= midnight:
                total += cur["cost"]
        for h in self.history:
            if h["id"] not in seen and h["time"] >= midnight:
                total += h["cost"]
        return round(total, 4)

    # --- pin
    def set_pin(self, pin):
        salt = secrets.token_hex(8)
        self.pin = {"salt": salt, "hash": self._hash(pin, salt)}
        _write_json(self.pin_path, self.pin)

    def clear_pin(self):
        self.pin = None
        self.locked = False
        try:
            os.remove(self.pin_path)
        except FileNotFoundError:
            pass

    @staticmethod
    def _hash(pin, salt):
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), salt.encode(), 120_000).hex()

    def refresh_account(self):
        """Fetch email and credit balance from the server (hosted mode only)."""
        if not HOSTED:
            return
        if os.environ.get("NOUS_FAKE"):
            self.account = self.account or {"email": "you@example.com", "balance_usd": 4.25}
            return
        tok = self.keys.load()
        if not tok:
            self.account = None
            return
        st, j = server_call("GET", "/api/me", tok)
        if st == 200 and j.get("ok"):
            self.account = {"email": j["email"], "balance_usd": j["balance_usd"], "packs": j.get("packs", {})}
            try:
                import agent
                agent.COST_MULT = float(j.get("markup", 1.4))
            except Exception:
                pass
        elif st == 401:
            self.keys.delete()
            self.account = None

    def check_pin(self, pin):
        return bool(self.pin) and hmac.compare_digest(self._hash(pin, self.pin["salt"]), self.pin["hash"])

    # --- what the window sees
    def state(self):
        r = self.runner
        with r.lock:
            task = json.loads(json.dumps(r.task)) if r.task else None
            prompt = dict(r.prompt) if r.prompt else None
        act = [h for h in self.history if not h.get("arch") and not h.get("pin")][:30] + [h for h in self.history if h.get("pin")]
        arc = [h for h in self.history if h.get("arch")]
        hist = [{"id": h["id"], "thread": h.get("thread") or h["id"], "text": h["text"], "time": h["time"], "status": h["status"], "cost": h["cost"], "arch": bool(h.get("arch")), "pin": bool(h.get("pin"))}
                for h in sorted(act + arc, key=lambda x: -x["time"])]
        return {
            "version": VERSION,
            "update": self.update,
            "legal_version": legal.LEGAL_VERSION,
            "locked": self.locked,
            "pin_set": bool(self.pin),
            "connected": self.keys.exists(),
            "hosted": HOSTED,
            "account": self.account,
            "key_protected": self.keys.protected(),
            "prefs": self.prefs,
            "history": hist,
            "task": task,
            "prompt": prompt,
            "spent_today": self.spent_today(),
            "fake": bool(os.environ.get("NOUS_FAKE")),
        }


# ----------------------------------------------------------------------------- web server

def _vtuple(v):
    try:
        return tuple(int(x) for x in re.findall(r"\d+", v)[:4])
    except Exception:
        return ()


def parse_release(data, current, repo):
    """data: GitHub 'latest release' JSON. Returns {"version", "url"} when it is newer than `current`, else None."""
    try:
        tag = str(data.get("tag_name", ""))
        url = str(data.get("html_url", ""))
        if data.get("draft") or data.get("prerelease"):
            return None
        if not url.startswith(f"https://github.com/{repo}/"):
            return None
        if _vtuple(tag) and _vtuple(tag) > _vtuple(current):
            return {"version": tag.lstrip("vV"), "url": url}
    except Exception:
        pass
    return None


def check_update(app):
    try:
        import urllib.request
        req = urllib.request.Request(f"https://api.github.com/repos/{UPDATE_REPO}/releases/latest",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "Nous-updater"})
        with urllib.request.urlopen(req, timeout=5) as r:
            app.update = parse_release(json.load(r), VERSION, UPDATE_REPO)
    except Exception:
        app.update = None


def _server_url():
    u = os.environ.get("NOUS_SERVER", "").strip()
    if u.lower() == "off":
        return ""
    if not u:
        try:
            with open(os.path.join(APP_DIR, "server_url.txt")) as f:
                u = f.read().strip()
        except Exception:
            u = ""
    return u.rstrip("/") if u.startswith("https://") or u.startswith("http://127.0.0.1") or u.startswith("http://localhost") else ""


SERVER_URL = _server_url()
HOSTED = bool(SERVER_URL)


def server_call(method, path, token=None, body=None, timeout=20):
    """Talk to the Nous server. Returns (status, json)."""
    import urllib.request, urllib.error
    req = urllib.request.Request(SERVER_URL + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"content-type": "application/json", **({"x-api-key": token} if token else {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception:
        return 0, {}


ALLOWED_URLS = {"billing": "https://console.anthropic.com/settings/billing",
                "keys": "https://console.anthropic.com/settings/keys"}


def make_handler(app, port):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class H(BaseHTTPRequestHandler):
        server_version = "Nous"

        def log_message(self, *a):
            pass

        def _send(self, code, body, ctype="application/json"):
            if not isinstance(body, (bytes, bytearray)):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _host_ok(self):
            return self.headers.get("Host", "") in allowed_hosts

        def _authed(self):
            tok = self.headers.get("X-Nous-Token", "")
            return self._host_ok() and hmac.compare_digest(tok, app.token)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            u = urlparse(self.path)
            if u.path == "/":
                return self._send(200, open(os.path.join(APP_DIR, "ui", "index.html"), "rb").read(), "text/html; charset=utf-8")
            if u.path in ("/logo.png", "/logo-white.png", "/icon.png", "/favicon.png", "/mark.png", "/mark-white.png"):
                return self._send(200, open(os.path.join(APP_DIR, "ui", u.path[1:]), "rb").read(), "image/png")
            if u.path == "/api/state":
                if not self._authed():
                    return self._send(403, {"error": "forbidden"})
                app.last_ping = time.time()
                if app.locked:  # show nothing private until the PIN is entered
                    return self._send(200, {"locked": True, "pin_set": True, "prefs": {"theme": app.prefs["theme"], "accent": app.prefs["accent"], "textsize": app.prefs["textsize"]}})
                return self._send(200, app.state())
            if u.path == "/api/legal":
                doc = (parse_qs(u.query).get("doc") or [""])[0]
                return self._send(200, {"text": (legal.DOCS_HOSTED if HOSTED else legal.DOCS).get(doc, "")})
            if u.path == "/api/thread":
                if not self._authed() or app.locked:
                    return self._send(403, {"error": "forbidden"})
                tid = (parse_qs(u.query).get("id") or [""])[0]
                return self._send(200, {"turns": app.thread_turns(tid)})
            if u.path == "/api/task":
                if not self._authed() or app.locked:
                    return self._send(403, {"error": "forbidden"})
                tid = (parse_qs(u.query).get("id") or [""])[0]
                for h in app.history:
                    if h["id"] == tid:
                        return self._send(200, h)
                return self._send(404, {"error": "not found"})
            self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._authed():
                return self._send(403, {"error": "forbidden"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(n) or b"{}") if n <= 200_000 else {}
            except Exception:
                return self._send(400, {"error": "bad request"})
            path = urlparse(self.path).path
            try:
                code, out = route(app, path, body)
            except Exception as e:
                code, out = 500, {"error": "Something went wrong: " + str(e)[:160]}
            self._send(code, out)

    return H


def route(app, path, b):
    r = app.runner
    if path == "/api/unlock":
        if app.check_pin(str(b.get("pin", ""))):
            app.locked = False
            return 200, {"ok": True}
        return 200, {"ok": False, "error": "That PIN is not right."}
    if app.locked:
        return 403, {"error": "locked"}

    if path == "/api/auth" and HOSTED:
        mode = "signup" if b.get("mode") == "signup" else "login"
        email, pw = str(b.get("email", "")).strip(), str(b.get("password", ""))
        if os.environ.get("NOUS_FAKE"):
            app.keys.save("nous_fake_token")
            app.refresh_account()
            return 200, {"ok": True}
        st, j = server_call("POST", "/api/" + mode, None, {"email": email, "password": pw})
        if st == 0:
            return 200, {"ok": False, "error": "Could not reach Nous. Check your internet and try again."}
        if st == 200 and j.get("ok"):
            app.keys.save(j["token"])
            app.refresh_account()
            return 200, {"ok": True}
        return 200, {"ok": False, "error": j.get("error") or "That did not work. Try again."}
    if path == "/api/account" and HOSTED:
        app.refresh_account()
        return 200, {"ok": True, "account": app.account}
    if path == "/api/buy" and HOSTED:
        tok = app.keys.load()
        if os.environ.get("NOUS_FAKE") or not tok:
            return 200, {"ok": False, "error": "Log in first."}
        st, j = server_call("POST", "/api/checkout", tok, {"pack": str(b.get("pack", ""))}, timeout=30)
        url = str(j.get("url", ""))
        if st == 200 and url.startswith("https://checkout.stripe.com/"):
            webbrowser.open(url)
            return 200, {"ok": True}
        return 200, {"ok": False, "error": j.get("error") or "Could not start the payment. Try again."}
    if path == "/api/connect" and not HOSTED:
        key = str(b.get("key", "")).strip()
        if not key.startswith("sk-ant-") or len(key) < 30 or len(key) > 300:
            return 200, {"ok": False, "error": "That does not look like an Anthropic key. It starts with sk-ant-."}
        if not os.environ.get("NOUS_FAKE"):
            try:
                import anthropic
                anthropic.Anthropic(api_key=key).models.list(limit=1)
            except Exception as e:
                name = type(e).__name__
                if "Authentication" in name or "PermissionDenied" in name:
                    return 200, {"ok": False, "error": "Anthropic did not accept that key. Check it and try again."}
                return 200, {"ok": False, "error": "Could not reach Anthropic to check the key: " + str(e)[:120]}
        app.keys.save(key)
        return 200, {"ok": True}
    if path == "/api/disconnect":
        if r.running():
            return 200, {"ok": False, "error": "Stop the current task first."}
        if HOSTED and not os.environ.get("NOUS_FAKE"):
            server_call("POST", "/api/logout", app.keys.load())
        app.keys.delete()
        app.account = None
        return 200, {"ok": True}
    if path == "/api/prefs":
        return 200, {"ok": app.patch_prefs(b.get("patch"))}
    if path == "/api/task":
        text = str(b.get("text", "")).strip()
        if not text:
            return 200, {"ok": False, "error": "Type or say what Nous should do."}
        if len(text) > 2000:
            return 200, {"ok": False, "error": "That task is too long. Keep it under 2000 characters."}
        if app.prefs.get("terms") != legal.LEGAL_VERSION:
            return 200, {"ok": False, "error": "Please accept the Terms of Use first."}
        if not app.keys.exists():
            return 200, {"ok": False, "error": "Log in first." if HOSTED else "Connect your Anthropic key first."}
        daily = app.prefs["daily"]
        if daily is not None and app.spent_today() >= daily:
            return 200, {"ok": False, "error": f"You reached your ${daily} daily limit. Change it in Settings, Usage."}
        entry, err = r.start(text, b.get("thread", ""))
        return 200, ({"ok": True} if entry else {"ok": False, "error": err})
    if path == "/api/answer":
        return 200, {"ok": r.answer(str(b.get("id", "")), bool(b.get("approve")))}
    if path == "/api/stop":
        r.stop_now()
        return 200, {"ok": True}
    if path == "/api/delete_thread":
        tid = str(b.get("thread", ""))
        t = r.task or {}
        if r.running() and t.get("thread") == tid:
            return 200, {"ok": False, "error": "Stop the current task first."}
        return 200, {"ok": bool(app.delete_thread(tid))}
    if path == "/api/pin_thread":
        return 200, {"ok": bool(app.pin_thread(str(b.get("thread", "")), bool(b.get("pin", True))))}
    if path == "/api/archive_thread":
        tid = str(b.get("thread", ""))
        t = r.task or {}
        flag = bool(b.get("archive", True))
        if flag and r.running() and t.get("thread") == tid:
            return 200, {"ok": False, "error": "Stop the current task first."}
        return 200, {"ok": bool(app.archive_thread(tid, flag))}
    if path == "/api/clear_history":
        if r.running():
            return 200, {"ok": False, "error": "Stop the current task first."}
        app.clear_history()
        r.task = None
        return 200, {"ok": True}
    if path == "/api/open_logs":
        try:
            if os.name == "nt":
                os.startfile(LOG_DIR)  # noqa
            return 200, {"ok": True, "path": LOG_DIR}
        except Exception as e:
            return 200, {"ok": False, "error": str(e)[:120]}
    if path == "/api/open_url":
        url = ALLOWED_URLS.get(str(b.get("which", "")))
        if str(b.get("which", "")) == "update" and app.update:
            url = app.update["url"]
        if url:
            webbrowser.open(url)
        return 200, {"ok": bool(url)}
    if path == "/api/pin":
        action, pin = b.get("action"), str(b.get("pin", ""))
        if action == "set":
            if not re.fullmatch(r"\d{4,8}", pin):
                return 200, {"ok": False, "error": "Use 4 to 8 digits."}
            if app.pin and not app.check_pin(str(b.get("old", ""))):
                return 200, {"ok": False, "error": "Your current PIN is not right."}
            app.set_pin(pin)
            return 200, {"ok": True}
        if action == "clear":
            if not app.check_pin(pin):
                return 200, {"ok": False, "error": "That PIN is not right."}
            app.clear_pin()
            return 200, {"ok": True}
        if action == "lock" and app.pin:
            app.locked = True
            return 200, {"ok": True}
    return 404, {"error": "not found"}


# ----------------------------------------------------------------------------- launching

def find_browser():
    pf = [os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), os.environ.get("ProgramFiles", r"C:\Program Files"),
          os.environ.get("LOCALAPPDATA", "")]
    rels = [r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"]
    for base in pf:
        for rel in rels:
            p = os.path.join(base, rel)
            if base and os.path.exists(p):
                return p
    for name in ("msedge", "google-chrome", "chromium", "chrome"):
        p = shutil.which(name)
        if p:
            return p
    return None


def open_window(url):
    exe = find_browser()
    if exe and not os.environ.get("NOUS_NO_WINDOW"):
        try:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1280,820", "--no-first-run",
                              "--no-default-browser-check", f"--user-data-dir={os.path.join(DATA, 'window')}"])
            return
        except Exception:
            pass
    if not os.environ.get("NOUS_NO_WINDOW"):
        webbrowser.open(url)


def start_hotkey(app):
    try:
        from pynput import keyboard
        h = keyboard.GlobalHotKeys({"<ctrl>+<alt>+q": app.runner.stop_now})
        h.start()
        return h
    except Exception as e:
        print("Stop shortcut unavailable:", e)
        return None


def main():
    app = App()
    sock = socket.socket()
    sock.bind(("127.0.0.1", int(os.environ.get("NOUS_PORT", "0"))))
    port = sock.getsockname()[1]
    sock.close()
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, port))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/?t={app.token}"
    print(f"Nous is running on this computer only ({port}). Close the Nous window to quit.")
    if os.environ.get("NOUS_PRINT_URL"):
        print(url, flush=True)
    start_hotkey(app)
    if not os.environ.get("NOUS_FAKE") and not os.environ.get("NOUS_NO_UPDATE_CHECK"):
        threading.Thread(target=check_update, args=(app,), daemon=True).start()
    open_window(url)
    quiet_for = 150
    while True:  # quit when the window has been closed for a while and no task is running
        time.sleep(2)
        if not app.runner.running() and time.time() - app.last_ping > quiet_for:
            break
    server.shutdown()


if __name__ == "__main__":
    main()
