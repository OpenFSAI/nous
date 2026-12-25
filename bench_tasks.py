"""Self-checking test tasks for Nous.

Each task builds a fresh situation on the user's own machine (a work folder and a
local test web page on 127.0.0.1 only), gives the agent a prompt, then checks the
result by looking at files or at what the local page received. No real accounts,
no real money, nothing leaves the computer.
"""
import html
import json
import os
import random
import threading
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable, Tuple
from urllib.parse import parse_qs


class BenchServer:
    """Tiny local web server with a form page and a price table. Bound to 127.0.0.1 only."""

    def __init__(self):
        self.posts = []
        self.prices = []   # list of (name, price)
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, body, code=200):
                data = body.encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith("/prices"):
                    rows = "".join(f"<tr><td>{html.escape(n)}</td><td>${p:.2f}</td></tr>" for n, p in outer.prices)
                    self._send(f"<html><body><h1>Price list</h1><table border=1 cellpadding=8><tr><th>Product</th><th>Price</th></tr>{rows}</table></body></html>")
                else:
                    self._send("""<html><body style="font-family:sans-serif;font-size:20px">
<h1>Contact form</h1>
<form method="POST" action="/submit">
<p>Name: <input name="name"></p>
<p>Email: <input name="email"></p>
<p>Favorite color: <select name="color"><option>Red</option><option>Green</option><option>Blue</option><option>Yellow</option></select></p>
<p>Message:<br><textarea name="message" rows="4" cols="40"></textarea></p>
<p><button type="submit">Send</button></p>
</form></body></html>""")

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                data = parse_qs(self.rfile.read(n).decode("utf-8"))
                outer.posts.append({k: v[0] for k, v in data.items()})
                self._send("<html><body><h1>Thank you</h1></body></html>")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def base(self):
        return f"http://127.0.0.1:{self.port}"


@dataclass
class Ctx:
    workdir: str
    server: BenchServer
    rng: random.Random
    facts: dict


@dataclass
class Task:
    name: str
    describe: str
    setup: Callable[[Ctx], None]
    prompt: Callable[[Ctx], str]
    check: Callable[[Ctx], Tuple[bool, str]]


# ---- Task 1: Notepad note ---------------------------------------------------
def _note_setup(c: Ctx):
    c.facts["text"] = f"Hello from Nous test {c.rng.randint(1000, 9999)}"


def _note_prompt(c: Ctx):
    return (f"Open Notepad, type exactly this text: {c.facts['text']}\n"
            f"Then save the file as nous_note.txt in the folder {c.workdir}")


def _note_check(c: Ctx):
    p = os.path.join(c.workdir, "nous_note.txt")
    if not os.path.exists(p):
        return False, "nous_note.txt not found"
    got = open(p, encoding="utf-8", errors="replace").read().strip()
    return (got == c.facts["text"], f"got {got!r}")


# ---- Task 2: sort files into folders ---------------------------------------
FILES = {"notes.txt": "n", "todo.txt": "t", "photo1.png": "p", "photo2.png": "q", "report.pdf": "r", "manual.pdf": "m"}
DEST = {".txt": "Text", ".png": "Images", ".pdf": "Documents"}


def _sort_setup(c: Ctx):
    d = os.path.join(c.workdir, "to_sort")
    os.makedirs(d, exist_ok=True)
    for name, body in FILES.items():
        with open(os.path.join(d, name), "w") as f:
            f.write(body)


def _sort_prompt(c: Ctx):
    d = os.path.join(c.workdir, "to_sort")
    return (f"In the folder {d} there are 6 files. Create three subfolders there named Text, Images and Documents. "
            "Move every .txt file into Text, every .png file into Images, and every .pdf file into Documents.")


def _sort_check(c: Ctx):
    d = os.path.join(c.workdir, "to_sort")
    problems = []
    for name in FILES:
        dest = os.path.join(d, DEST[os.path.splitext(name)[1]], name)
        if not os.path.exists(dest):
            problems.append(f"{name} not in {DEST[os.path.splitext(name)[1]]}")
        if os.path.exists(os.path.join(d, name)):
            problems.append(f"{name} still in the main folder")
    return (not problems, "; ".join(problems) or "all files sorted")


# ---- Task 3: fill and submit a web form ------------------------------------
def _form_setup(c: Ctx):
    c.server.posts.clear()
    n = c.rng.randint(100, 999)
    c.facts["form"] = {"name": f"Ada Lovelace {n}", "email": f"ada{n}@example.com",
                       "color": c.rng.choice(["Red", "Green", "Blue", "Yellow"]),
                       "message": f"Testing Nous {n}"}


def _form_prompt(c: Ctx):
    f = c.facts["form"]
    return (f"Open {c.server.base}/ in a web browser. Fill in the contact form with: Name: {f['name']}; "
            f"Email: {f['email']}; Favorite color: {f['color']}; Message: {f['message']}. Then submit it.")


def _form_check(c: Ctx):
    if len(c.server.posts) == 0:
        return False, "form was never submitted"
    if len(c.server.posts) > 1:
        return False, f"form was submitted {len(c.server.posts)} times"
    got, want = c.server.posts[0], c.facts["form"]
    bad = [k for k in want if got.get(k, "").strip() != want[k]]
    return (not bad, f"wrong fields: {bad}" if bad else "all fields correct")


# ---- Task 4: read a page and write the cheapest product --------------------
def _price_setup(c: Ctx):
    names = ["Desk lamp", "Notebook", "Water bottle", "Phone stand", "Mouse pad", "Pen set", "Backpack"]
    c.rng.shuffle(names)
    rows = [(n, round(c.rng.uniform(5, 60), 2)) for n in names[:6]]
    c.server.prices[:] = rows
    cheapest = min(rows, key=lambda r: r[1])
    c.facts["cheapest"] = cheapest


def _price_prompt(c: Ctx):
    return (f"Open {c.server.base}/prices in a web browser. Find the cheapest product on the page. "
            f"Create a text file called cheapest.txt in the folder {c.workdir} that contains the product name and its price.")


def _price_check(c: Ctx):
    p = os.path.join(c.workdir, "cheapest.txt")
    if not os.path.exists(p):
        return False, "cheapest.txt not found"
    got = open(p, encoding="utf-8", errors="replace").read()
    name, price = c.facts["cheapest"]
    ok = name.lower() in got.lower() and f"{price:.2f}" in got
    return ok, f"wanted {name} ${price:.2f}, file says {got.strip()!r}"


TASKS = {t.name: t for t in [
    Task("notepad_note", "Type a note in Notepad and save it with the right name", _note_setup, _note_prompt, _note_check),
    Task("sort_files", "Make three folders and move six files into the right ones", _sort_setup, _sort_prompt, _sort_check),
    Task("web_form", "Fill in and submit a web form with four fields", _form_setup, _form_prompt, _form_check),
    Task("cheapest_product", "Read a price table in the browser and save the cheapest item to a file", _price_setup, _price_prompt, _price_check),
]}
