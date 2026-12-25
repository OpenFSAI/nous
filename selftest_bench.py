"""Tests for the benchmark harness itself (checkers, scoring, runner). No API key or screen needed.
Run:  python selftest_bench.py
"""
import csv
import os
import random
import re
import shutil
import tempfile
import threading
import urllib.parse
import urllib.request

from bench import FIELDS, run_benchmark, summarize, wilson
from bench_tasks import DEST, FILES, TASKS, BenchServer, Ctx
from settings import Settings

passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}")


def new_ctx(server, seed=1):
    d = tempfile.mkdtemp()
    return Ctx(workdir=d, server=server, rng=random.Random(seed), facts={})


def post(server, data):
    body = urllib.parse.urlencode(data).encode()
    urllib.request.urlopen(urllib.request.Request(server.base + "/submit", data=body)).read()


server = BenchServer()

print("Scoring")
lo, hi = wilson(0, 12)
check("0 of 12 gives an upper bound near 24%", lo == 0.0 and abs(hi - 0.2425) < 0.002)
lo, hi = wilson(12, 12)
check("12 of 12 gives a lower bound near 76%", abs(lo - 0.7575) < 0.002 and hi == 1.0)
lo, hi = wilson(5, 10)
check("5 of 10 interval is sensible", 0.23 < lo < 0.24 and 0.76 < hi < 0.77)
check("zero runs does not crash", wilson(0, 0) == (0.0, 0.0))

print("Server")
check("test server listens on localhost only", server.httpd.server_address[0] == "127.0.0.1")
server.prices[:] = [("A", 5.0)]
page = urllib.request.urlopen(server.base + "/prices").read().decode()
check("price page shows the table", "$5.00" in page)
check("form page loads", "<form" in urllib.request.urlopen(server.base + "/").read().decode())

print("Task: notepad_note")
t = TASKS["notepad_note"]
c = new_ctx(server); t.setup(c)
check("prompt names the folder and text", c.workdir in t.prompt(c) and c.facts["text"] in t.prompt(c))
check("missing file fails", t.check(c)[0] is False)
open(os.path.join(c.workdir, "nous_note.txt"), "w").write(c.facts["text"] + "\n")
check("right text passes (trailing newline ok)", t.check(c)[0] is True)
open(os.path.join(c.workdir, "nous_note.txt"), "w").write("Hello from Nous test 0000")
check("wrong text fails", t.check(c)[0] is False)
shutil.rmtree(c.workdir)

print("Task: sort_files")
t = TASKS["sort_files"]
c = new_ctx(server); t.setup(c)
d = os.path.join(c.workdir, "to_sort")
check("seed folder has 6 files", len(os.listdir(d)) == 6)
check("untouched folder fails", t.check(c)[0] is False)
for name in FILES:
    dest = os.path.join(d, DEST[os.path.splitext(name)[1]])
    os.makedirs(dest, exist_ok=True)
    shutil.move(os.path.join(d, name), os.path.join(dest, name))
check("fully sorted passes", t.check(c)[0] is True)
shutil.move(os.path.join(d, "Images", "photo1.png"), os.path.join(d, "Text", "photo1.png"))
check("one file in the wrong folder fails", t.check(c)[0] is False)
shutil.rmtree(c.workdir)
c = new_ctx(server); t.setup(c)
d = os.path.join(c.workdir, "to_sort")
for name in FILES:  # copied instead of moved: originals remain
    dest = os.path.join(d, DEST[os.path.splitext(name)[1]])
    os.makedirs(dest, exist_ok=True)
    shutil.copy(os.path.join(d, name), os.path.join(dest, name))
check("copying instead of moving fails", t.check(c)[0] is False)
shutil.rmtree(c.workdir)

print("Task: web_form")
t = TASKS["web_form"]
c = new_ctx(server); t.setup(c)
check("prompt has the local address", server.base in t.prompt(c))
check("no submission fails", t.check(c)[0] is False)
post(server, c.facts["form"])
check("correct submission passes", t.check(c)[0] is True)
post(server, c.facts["form"])
check("double submission fails", t.check(c)[0] is False)
c = new_ctx(server, seed=2); t.setup(c)
wrong = dict(c.facts["form"]); wrong["color"] = "Purple"
post(server, wrong)
check("wrong field fails", t.check(c)[0] is False)
c = new_ctx(server, seed=3); t.setup(c)
check("setup clears earlier submissions", server.posts == [])

print("Task: cheapest_product")
t = TASKS["cheapest_product"]
c = new_ctx(server); t.setup(c)
name, price = c.facts["cheapest"]
check("cheapest really is the minimum", price == min(p for _, p in server.prices))
check("missing file fails", t.check(c)[0] is False)
open(os.path.join(c.workdir, "cheapest.txt"), "w").write(f"{name}: ${price:.2f}")
check("right product and price pass", t.check(c)[0] is True)
other = [n for n, p in server.prices if n != name][0]
open(os.path.join(c.workdir, "cheapest.txt"), "w").write(f"{other}: $99.00")
check("wrong product fails", t.check(c)[0] is False)
shutil.rmtree(c.workdir)

print("Runner")


def fake_runner(prompt, s, client, executor, log, stop, ask_user, hand_off):
    """Solves notepad_note on odd runs only, and logs a cost like the real agent does."""
    folder = re.search(r"in the folder (.+)$", prompt).group(1).strip()
    text = re.search(r"type exactly this text: (.+)\n", prompt).group(1)
    n = int(os.path.basename(folder).split("_")[-1])
    log.event("cost", step=1, total_usd=0.10)
    log.event("cost", step=2, total_usd=0.25)
    if n == 5:
        raise RuntimeError("boom")
    if n % 2 == 1:
        open(os.path.join(folder, "nous_note.txt"), "w").write(text)
    return "done"


out, work = tempfile.mkdtemp(), tempfile.mkdtemp()
rows, md = run_benchmark(["notepad_note"], 6, Settings(), fake_runner, lambda: None, lambda: None,
                         threading.Event(), out, work)
check("6 runs recorded", len(rows) == 6)
check("odd runs pass, even runs fail (crash counted as a fail)", [r["success"] for r in rows] == [1, 0, 1, 0, 0, 0])
check("crash is recorded as the status", rows[4]["status"].startswith("crash"))
check("cost and steps read from the log", rows[0]["cost_usd"] == 0.25 and rows[0]["steps"] == 2)
check("summary has the right counts", "| notepad_note |" in md and "| 6 | 2 |" in md and "33%" in md)
with open(os.path.join(out, "results.csv"), encoding="utf-8") as f:
    got = list(csv.DictReader(f))
check("results.csv has every column and row", len(got) == 6 and list(got[0].keys()) == FIELDS)
check("summary.md written", os.path.exists(os.path.join(out, "summary.md")))
stop = threading.Event(); stop.set()
rows2, _ = run_benchmark(["notepad_note"], 6, Settings(), fake_runner, lambda: None, lambda: None, stop,
                         tempfile.mkdtemp(), tempfile.mkdtemp())
check("stop key ends the batch before any run", rows2 == [])
check("different runs get different workfolders", len({r["run"] for r in rows}) == 6)

server.stop()
print(f"\n{passed} passed, {failed} failed")
raise SystemExit(0 if failed == 0 else 1)
