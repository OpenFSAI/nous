"""Nous prototype. Usage:
    python nous.py --setup            answer the first-run questions
    python nous.py "your task here"   run a task
Stop at any time: press Ctrl+Alt+Q, or slam the mouse into a screen corner.
"""
import argparse
import sys
import threading

import os
import settings as st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", nargs="?")
    ap.add_argument("--setup", action="store_true")
    ap.add_argument("--careful", action="store_true", help="approve every single action")
    args, extra = ap.parse_known_args()
    if extra and args.task:  # unquoted/split task text: rejoin it
        args.task = " ".join([args.task] + extra)
    args.task = os.environ.get("NOUS_TASK") or args.task

    if args.setup:
        st.run_setup()
        return
    if not args.task:
        ap.print_help()
        return
    s = st.load()
    if os.environ.get("NOUS_MODEL"):
        s.model = os.environ["NOUS_MODEL"]
    if args.careful:
        s.careful = True

    print("Nous will control THIS computer: it can click, type and open things.")
    print("Use a spare computer or a test account while Nous is a prototype.")
    print("Stop it any time with Ctrl+Alt+Q (or move the mouse into a screen corner).")
    if input("Type YES to continue: ").strip() != "YES":
        print("Cancelled.")
        return

    import anthropic
    from executor import Executor
    from logger import Logger
    from agent import run_task
    from pynput import keyboard

    stop = threading.Event()
    hot = keyboard.GlobalHotKeys({"<ctrl>+<alt>+q": lambda: (print("\n[Stop pressed]"), stop.set())})
    hot.start()
    log = Logger()
    print(f"Logging to {log.dir}")

    def ask_user(text):
        return input(f"\nApprove? {text}  [y/N]: ").strip().lower() == "y"

    def hand_off(reason):
        input(f"\nNous needs you: {reason}\nDo it yourself, then press Enter here to continue.")

    try:
        status = run_task(args.task, s, anthropic.Anthropic(), Executor(), log, stop, ask_user, hand_off)
    finally:
        hot.stop()
    print(f"Finished: {status}. Log: {log.path}")
    sys.exit(0)


if __name__ == "__main__":
    main()
