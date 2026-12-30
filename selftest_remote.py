"""Checks for the PC side of Remote (no screen, no server)."""
import os, sys, tempfile
os.environ["NOUS_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nous_app as n
ok = bad = 0
def check(name, cond):
    global ok, bad
    print(("  PASS  " if cond else "  FAIL  ") + name)
    ok, bad = (ok + 1, bad) if cond else (ok, bad + 1)

a = n.App(); r = a.runner
check("remote is off by default", a.prefs["remote"] is False)
check("remote pref only takes true or false", a.patch_prefs({"remote": "yes"}) is not True or a.prefs["remote"] is False)
r.task = {"steps": [], "status": "working"}
r._remote_job = 7
check("phone task: approval is refused without asking", r.ask_user("delete: remove file x") is False and r._remote_blocked is True)
check("phone task: the refusal is written in the steps", any("needs your OK" in s["t"] for s in r.task["steps"]))
r._remote_blocked = False
r.hand_off("please solve the captcha")
check("phone task: a hand-off ends the task instead of waiting", r._remote_blocked is True and r.stop.is_set())
st, text = n.remote_result(r, {"status": "done", "answer": "Opened it."}, 7)
check("blocked phone task reports 'declined' with an honest message", st == "declined" and "needed your OK" in text)
r._remote_blocked = False
check("finished phone task reports its answer", n.remote_result(r, {"status": "done", "answer": "Opened it."}, 7) == ("done", "Opened it."))
check("stopped phone task reports stopped", n.remote_result(r, {"status": "stopped"}, 7)[0] == "stopped")
check("failed phone task reports the error", n.remote_result(r, {"status": "error", "error": "No credits."}, 7) == ("error", "No credits."))
check("result is capped", len(n.remote_result(r, {"status": "done", "answer": "x" * 5000}, 7)[1]) == 1500)
r._remote_job = None; r.stop.clear()
import threading
t = threading.Thread(target=lambda: None); t.start(); t.join()
r.ask_user  # normal path still exists
print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
