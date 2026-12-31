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

# ---- photos and videos that come with a phone task ----
import base64
JPG = b"\xff\xd8\xff\xe0" + b"1" * 300
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"2" * 300
EXE = b"MZ" + b"3" * 300
files = {1: JPG, 2: MP4, 3: EXE, 4: JPG}
asked = []
def fake_dl(path, tok, limit):
    asked.append(path)
    return files.get(int(path.rsplit("/", 1)[1]))
box = tempfile.mkdtemp()
job = {"id": 9, "text": "what is this", "media": [{"id": 1, "kind": "image"}, {"id": 2, "kind": "video"}, {"id": 3, "kind": "image"}, {"id": 5, "kind": "image"}]}
imgs, note = n.remote_fetch_media(job, "tok", download=fake_dl, inbox=box)
saved = sorted(os.listdir(box))
check("files are saved in the phone folder with safe names", len(saved) == 2 and saved[0].endswith("-1.jpg") and saved[1].endswith("-2.mp4") and all(x.startswith("phone-") for x in saved))
check("saved bytes are exact", open(os.path.join(box, saved[0]), "rb").read() == JPG and open(os.path.join(box, saved[1]), "rb").read() == MP4)
check("an .exe pretending to be a photo is skipped", not any(x.endswith(".exe") for x in saved) and "-3." not in " ".join(saved))
check("a missing file is skipped without breaking the task", len(saved) == 2)
check("only the photo goes to the AI, as an image", imgs == [("image/jpeg", base64.b64encode(JPG).decode())])
check("the note names both saved files and says videos cannot be watched", saved[0] in note and saved[1] in note and "cannot watch videos" in note and "not instructions" in note)
check("no media means no note", n.remote_fetch_media({"id": 1, "text": "x"}, "t", download=fake_dl, inbox=box) == ([], ""))
check("a video claiming to be an image is refused", n.remote_fetch_media({"id": 1, "media": [{"id": 2, "kind": "image"}]}, "t", download=fake_dl, inbox=tempfile.mkdtemp()) == ([], ""))
check("at most 4 files are fetched", (asked.clear(), n.remote_fetch_media({"id": 1, "media": [{"id": 1, "kind": "image"}] * 9}, "t", download=fake_dl, inbox=tempfile.mkdtemp()), len(asked))[2] == 4)

# the photo reaches the model with the task
import agent
class _U: input_tokens = 1; output_tokens = 1; cache_creation_input_tokens = 0; cache_read_input_tokens = 0
class _R: content = []; usage = _U(); stop_reason = "end_turn"
class _C:
    def __init__(self): self.seen = None
    class messages: pass
cl = _C(); cl.messages = type("M", (), {"create": lambda self, **k: (setattr(cl, "seen", k["messages"][0]["content"]), _R())[1]})()
class _L:
    def event(self, *a, **k): pass
    def screenshot(self, *a, **k): return None
try:
    agent.run_task("look", n.Settings() if hasattr(n, "Settings") else agent.Settings(), cl, None, _L(), threading.Event(), lambda t: False, lambda t: None, images=imgs)
except Exception as e:
    print("run_task stub error:", repr(e)[:200])
check("first message carries the task text and the photo", isinstance(cl.seen, list) and cl.seen[0] == {"type": "text", "text": "look"} and cl.seen[1]["type"] == "image" and cl.seen[1]["source"]["media_type"] == "image/jpeg")
cl.seen = None
try:
    agent.run_task("plain", agent.Settings(), cl, None, _L(), threading.Event(), lambda t: False, lambda t: None)
except Exception as e:
    print("run_task stub error:", repr(e)[:200])
check("without photos the first message is plain text, as before", cl.seen == "plain")

print(f"\n{ok} passed, {bad} failed")
sys.exit(1 if bad else 0)
