"""Nous benchmark: run each test task many times and report how often it works.

    python bench.py --task all --runs 10
    python bench.py --task web_form --runs 20 --model claude-sonnet-5-5

The agent will use THIS computer's mouse, keyboard and screen while the benchmark runs.
Do not touch the computer until it finishes. Stop any time with Ctrl+Alt+Q.

Results are saved raw (results.csv plus a log folder per run). Scoring rule, fixed in
advance: a run counts as a success only if the task's own checker passes. Fix problems
in the code, then run a FRESH batch. Do not re-score or drop old runs.
"""
import argparse
import csv
import math
import os
import random
import shutil
import statistics
import tempfile
import threading
import time

import settings as st
from bench_tasks import TASKS, BenchServer, Ctx
from logger import Logger


def wilson(successes: int, n: int, z: float = 1.96):
    if n == 0:
        return 0.0, 0.0
    p = successes / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, centre - half), min(1.0, centre + half)


def run_one(task, run_no, s, runner, make_client, make_executor, stop, server, workroot, out_dir, seed):
    workdir = os.path.join(workroot, f"{task.name}_{run_no:03d}")
    os.makedirs(workdir, exist_ok=True)
    ctx = Ctx(workdir=workdir, server=server, rng=random.Random(seed), facts={})
    task.setup(ctx)
    log = Logger(os.path.join(out_dir, "runs", f"{task.name}_{run_no:03d}"))
    notes = {"asked": 0, "handed": 0}

    def ask_user(text):          # benchmark tasks never need approval: count it and say no
        notes["asked"] += 1
        return False

    def hand_off(text):          # nobody is there to help: count it
        notes["handed"] += 1

    t0 = time.time()
    try:
        status = runner(task.prompt(ctx), s, make_client(), make_executor(), log, stop, ask_user, hand_off)
    except Exception as e:       # a crash is a failed run, recorded as such
        status = f"crash: {e}"
    secs = time.time() - t0
    ok, detail = task.check(ctx)
    import json
    events = [json.loads(l) for l in open(log.path, encoding="utf-8")] if os.path.exists(log.path) else []
    costs = [e["total_usd"] for e in events if e.get("event") == "cost"]
    return {"task": task.name, "model": s.model, "run": run_no, "success": int(ok), "status": status,
            "steps": len(costs), "cost_usd": costs[-1] if costs else 0.0, "seconds": round(secs, 1),
            "approvals_asked": notes["asked"], "handed_to_user": notes["handed"], "detail": detail}


FIELDS = ["task", "model", "run", "success", "status", "steps", "cost_usd", "seconds",
          "approvals_asked", "handed_to_user", "detail"]


def summarize(rows):
    groups = {}
    for r in rows:
        groups.setdefault((r["task"], r["model"]), []).append(r)
    lines = ["| Task | Model | Runs | Succeeded | Success rate (95% CI) | Median steps | Avg cost | Total cost |",
             "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for (task, model), rs in sorted(groups.items()):
        n, k = len(rs), sum(int(r["success"]) for r in rs)
        lo, hi = wilson(k, n)
        lines.append(f"| {task} | {model} | {n} | {k} | {100*k/n:.0f}% ({100*lo:.0f}-{100*hi:.0f}%) | "
                     f"{statistics.median(r['steps'] for r in rs):.0f} | ${statistics.mean(r['cost_usd'] for r in rs):.2f} | "
                     f"${sum(r['cost_usd'] for r in rs):.2f} |")
    return "\n".join(lines)


def run_benchmark(task_names, runs, s, runner, make_client, make_executor, stop, out_dir, workroot, seed=2026):
    os.makedirs(out_dir, exist_ok=True)
    server = BenchServer()
    rows = []
    csv_path = os.path.join(out_dir, "results.csv")
    try:
        with open(csv_path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            for name in task_names:
                for i in range(1, runs + 1):
                    if stop.is_set():
                        break
                    row = run_one(TASKS[name], i, s, runner, make_client, make_executor, stop, server,
                                  workroot, out_dir, seed + i)
                    rows.append(row)
                    w.writerow(row)
                    f.flush()
                    print(f"{name} run {i}/{runs}: {'PASS' if row['success'] else 'FAIL'} ({row['detail']}) ${row['cost_usd']:.2f}")
    finally:
        server.stop()
    md = summarize(rows)
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(md + "\n")
    return rows, md


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task", default="all", help="task name or 'all'. Tasks: " + ", ".join(TASKS))
    ap.add_argument("--runs", type=int, default=10)
    ap.add_argument("--model", default=None)
    ap.add_argument("--max-steps", type=int, default=30)
    ap.add_argument("--max-cost", type=float, default=2.0, help="stop one run past this many dollars")
    ap.add_argument("--out", default=time.strftime("bench_results/%Y%m%d-%H%M%S"))
    args = ap.parse_args()
    names = list(TASKS) if args.task == "all" else [args.task]
    for n in names:
        if n not in TASKS:
            raise SystemExit(f"Unknown task {n}. Choose from: {', '.join(TASKS)}")
    s = st.Settings()
    s.max_steps, s.max_cost_usd = args.max_steps, args.max_cost
    if args.model:
        s.model = args.model
    worst = len(names) * args.runs * args.max_cost
    print(f"Benchmark: {len(names)} task(s) x {args.runs} runs on {s.model}.")
    print(f"Worst-case cost if every run hits the limit: ${worst:.2f}. Typical cost is much lower.")
    print("The agent will use this computer's mouse and keyboard. Do not touch it until it finishes.")
    print("Stop any time with Ctrl+Alt+Q.")
    if input("Type YES to start: ").strip() != "YES":
        print("Cancelled.")
        return

    import anthropic
    from agent import run_task
    from executor import Executor
    from pynput import keyboard
    stop = threading.Event()
    hot = keyboard.GlobalHotKeys({"<ctrl>+<alt>+q": lambda: (print("\n[Stop pressed]"), stop.set())})
    hot.start()
    workroot = os.path.join(os.path.expanduser("~"), "Desktop", "nous_bench")
    client = anthropic.Anthropic()
    executor = Executor()
    try:
        rows, md = run_benchmark(names, args.runs, s, run_task, lambda: client, lambda: executor,
                                 stop, args.out, workroot)
    finally:
        hot.stop()
    print("\n" + md)
    print(f"\nRaw results: {args.out}/results.csv")


if __name__ == "__main__":
    main()
