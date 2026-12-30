"""Checks for Receipts (no screen, no key)."""
import os, sys, types
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import receipts as R
ok = bad = 0
def check(name, cond):
    global ok, bad
    print(("  PASS  " if cond else "  FAIL  ") + name)
    ok, bad = (ok + 1, bad) if cond else (ok, bad + 1)
steps = [{"k": "act", "t": "Opened Notepad"}, {"k": "act", "t": "Typed text"}, {"k": "note", "t": "You allowed: Save a file"},
         {"k": "warn", "t": "Blocked: delete"}, {"k": "note", "t": "You said no to: send email"}, {"k": "say", "t": "Done"}]
c = R.counts(steps)
check("counts actions/allowed/declined/blocked", c == {"actions": 2, "allowed": 1, "declined": 1, "blocked": 1, "handoffs": 0})
good = '{"did": ["Opened Notepad", "Typed a list"], "changed": ["Created list.txt on the Desktop"], "undo": "Delete list.txt from the Desktop."}'
class FC:
    def __init__(self, t): self.messages = types.SimpleNamespace(create=lambda **k: types.SimpleNamespace(content=[types.SimpleNamespace(text=t)]))
rc = R.make(FC("Here: " + good), "m", "write a list", steps, "ok", "done")
check("receipt parsed with counts", rc and rc["changed"] == ["Created list.txt on the Desktop"] and rc["counts"]["actions"] == 2)
check("junk reply gives no receipt", R.make(FC("nothing"), "m", "t", steps, "", "done") is None)
check("task with no actions gets no receipt", R.make(FC(good), "m", "t", [{"k": "say", "t": "hi"}], "", "done") is None)
long = '{"did": ["a"] , "changed": ["x"]*0, "undo": ""}'
check("bad json tolerated", R.parse(long) is None)
big = R.parse('{"did": ' + str(["s%d" % i for i in range(20)]).replace("'", '"') + ', "changed": [], "undo": "' + "u" * 500 + '"}')
check("lists and text are capped", len(big["did"]) == 5 and len(big["undo"]) == 200)
check("undo text asks before risky steps", "Ask me before" in R.undo_request(rc) and R.undo_request({"changed": [], "undo": "x"}) == "")
print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
