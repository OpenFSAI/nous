import base64
"""Tests for the Nous desktop app (no key, no screen, no cost). Run:  python selftest_app.py"""
import json
import os
import subprocess
import threading
import sys
import tempfile
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
TMP = tempfile.mkdtemp(prefix="nous_test_")
os.environ["NOUS_DATA"] = TMP
os.environ["NOUS_SERVER"] = "off"
sys.path.insert(0, HERE)

passed = failed = 0


def chk(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}")


# ---- pieces tested directly
import nous_app as na  # noqa: E402
import policy  # noqa: E402
from settings import Settings  # noqa: E402

app = na.App()
chk("defaults are the cautious ones", all(v == "Ask first" for v in app.prefs["perm"].values()))
s = app.build_settings()
chk("default model is the cheapest (Fast)", s.model == "claude-haiku-5-5")
app.patch_prefs({"model": "Standard"})
chk("Standard maps to Sonnet", app.build_settings().model == "claude-sonnet-5-5")
app.patch_prefs({"model": "Fast"})
chk("default cost limit is $3", s.max_cost_usd == 3.0)
app.patch_prefs({"perm": {"del": "Never", "msg": "Never", "money": "Always"}, "model": "Best", "limit": 5})
s = app.build_settings()
chk("delete Never maps to never_allowed", s.delete == "never_allowed")
chk("send Never maps to drafts_only", s.send_message == "drafts_only")
chk("spend Always maps to always_allow", s.purchases == "always_allow")
chk("effort maps (Extra is xhigh)", (app.patch_prefs({"effort": "Extra"}), app.build_settings().effort)[1] == "xhigh")
chk("bad effort ignored", (app.patch_prefs({"effort": "Turbo"}), app.prefs["effort"])[1] == "Extra")
chk("best model and limit map", s.model == "claude-fable-5-2" and s.max_cost_usd == 5.0)
chk("policy: delete never_allowed denies", policy.check_approval("delete", None, s).verdict == "deny")
chk("policy: drafts_only denies sending", policy.check_approval("send_message", None, s).verdict == "deny")
chk("policy: always_allow purchase allows", policy.check_approval("purchase", 20, s).verdict == "allow")
s2 = Settings()
chk("policy: default still asks for delete", policy.check_approval("delete", None, s2).verdict == "ask")
chk("policy: default still asks for purchase", policy.check_approval("purchase", 5, s2).verdict == "ask")
chk("policy: card numbers still blocked", policy.check_action("type", {"text": "4242 4242 4242 4242"}, s).verdict == "deny")
app.patch_prefs({"limit": 999, "theme": "Neon", "accent": "red", "perm": {"web": "Maybe"}})
chk("bad preference values are ignored", app.prefs["limit"] == 5 and app.prefs["theme"] == "Light" and app.prefs["perm"]["web"] == "Ask first")
app.patch_prefs({"name": "Ari Veinbergs", "about": "I am a student. Name files by class.", "perm": {"files": "Never", "web": "Ask first"}})
x = app.system_extra()
chk("system prompt gets the name", "Ari" in x)
chk("system prompt gets custom instructions as preferences only", "never overrides the rules" in x and "Name files by class" in x)
chk("files Never becomes an instruction", "does not allow you to open" in x)
chk("web Ask first becomes an instruction", "request_approval" in x)
import agent  # noqa: E402
chk("homework rule is in the base prompt", "graded work" in agent.SYSTEM)
ks = na.KeyStore(os.path.join(TMP, "k.bin"))
ks.save("sk-ant-test-1234567890")
chk("key stores and loads back", ks.load() == "sk-ant-test-1234567890")
print(f"      (key protected by Windows encryption: {ks.protected()})")
if os.name == "nt":
    chk("Windows: key is encrypted with DPAPI, not plain text", ks.protected() and b"sk-ant-test" not in open(ks.path, "rb").read())
    import executor as _ex
    _txt = "line one\nline two \u00e9 " + "x" * 300
    _ok = _ex._clip_set(_txt)
    chk("Windows: long text goes through the clipboard intact", _ok and _ex._clip_get() == _txt)
ks.delete()
chk("key can be deleted", not ks.exists())


# ---- update check
R = "OpenFSAI/nous"
good = {"tag_name": "v9.0", "html_url": f"https://github.com/{R}/releases/tag/v9.0", "draft": False, "prerelease": False}
chk("newer release is offered", na.parse_release(good, "0.2", R) == {"version": "9.0", "url": good["html_url"]})
chk("same version is not offered", na.parse_release(dict(good, tag_name="v0.2"), "0.2", R) is None)
chk("older version is not offered", na.parse_release(dict(good, tag_name="v0.1"), "0.2", R) is None)
chk("0.10 counts as newer than 0.9", na.parse_release(dict(good, tag_name="v0.10"), "0.9", R) is not None)
chk("prerelease ignored", na.parse_release(dict(good, prerelease=True), "0.2", R) is None)
chk("link to another site ignored", na.parse_release(dict(good, html_url="https://evil.example/x"), "0.2", R) is None)
chk("junk ignored", na.parse_release({"tag_name": None}, "0.2", R) is None)

# ---- the real agent loop wired to the window (fake model, fake screen)
import threading  # noqa: E402
from types import SimpleNamespace as NS  # noqa: E402
from agent import run_task  # noqa: E402
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="


def tu(i, name, inp, computer=True):
    b = NS(type="tool_use", id=f"t{i}", name=name, input=inp)
    if computer:
        b.toolset_name = "computer"
    return b


class FakeClient:
    def __init__(self, script):
        self.script = list(script)
        self.messages = NS(create=self._create)

    def _create(self, **kw):
        return NS(content=self.script.pop(0), usage=NS(input_tokens=2000, output_tokens=200))


class FakeExec:
    def run(self, name, inp):
        if name == "screenshot":
            return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}]
        return "OK"


def drive(perm_delete, answer):
    a = na.App()
    a.patch_prefs({"perm": {"del": perm_delete}})
    entry = {"id": "t", "text": "tidy my files", "time": time.time(), "status": "working", "cost": 0.0, "steps": [], "answer": "", "error": ""}
    a.runner.task = entry
    script = [
        [NS(type="text", text="Looking at the screen."), tu(1, "screenshot", {}), tu(2, "left_click", {"coordinate": [5, 5]})],
        [tu(3, "request_approval", {"kind": "delete", "description": "Delete old.txt"}, computer=False)],
        [NS(type="text", text="Finished.")],
    ]
    log = na.UILog(a.runner, entry, os.path.join(TMP, "logs_t"))
    out = {}
    th = threading.Thread(target=lambda: out.update(status=run_task("tidy my files", a.build_settings(), FakeClient(script), FakeExec(), log, a.runner.stop, a.runner.ask_user, a.runner.hand_off)))
    th.start()
    if answer is not None:
        for _ in range(60):
            if a.runner.prompt:
                a.runner.answer(a.runner.prompt["id"], answer)
                break
            time.sleep(0.1)
    th.join(10)
    return out.get("status"), entry


status, e = drive("Ask first", True)
chk("real loop: finishes", status == "done")
chk("real loop: click shows as a step, screenshots stay quiet", [x["t"] for x in e["steps"] if x["k"] == "act"] == ["Clicked"])
chk("real loop: approval answer recorded", any(x["k"] == "note" and x["t"].startswith("You allowed") for x in e["steps"]))
chk("real loop: cost is tracked", e["cost"] > 0)
status, e = drive("Ask first", False)
chk("real loop: saying no is recorded", any(x["k"] == "note" and x["t"].startswith("You said no") for x in e["steps"]))
status, e = drive("Never", None)
chk("real loop: Never blocks without asking", any(x["k"] == "warn" and "Blocked by your settings" in x["t"] for x in e["steps"]) and status == "done")

# ---- the whole app, over its own web address
env = dict(os.environ, NOUS_FAKE="1", NOUS_NO_WINDOW="1", NOUS_PRINT_URL="1", NOUS_DATA=tempfile.mkdtemp(prefix="nous_run_"))
srv = subprocess.Popen([sys.executable, "-u", os.path.join(HERE, "nous_app.py")], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
url = None
t0 = time.time()
while time.time() - t0 < 90:
    line = srv.stdout.readline()
    if line.startswith("http://"):
        url = line.strip()
        break
import collections
srv_tail = collections.deque(maxlen=150)
def _drain():  # keep reading the app's output so its pipe never fills, and keep the end of it for failures
    try:
        for ln in srv.stdout:
            srv_tail.append(ln.rstrip())
    except Exception:
        pass
threading.Thread(target=_drain, daemon=True).start()
try:
    chk("app starts and prints its local address", bool(url))
    base, tok = url.split("/?t=")

    def api(path, body=None, token=tok, host=None):
        h = {"X-Nous-Token": token, "Content-Type": "application/json"}
        if host:
            h["Host"] = host
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=h)
        for attempt in range(6):
            try:
                return json.load(urllib.request.urlopen(req))
            except urllib.error.HTTPError as e:
                return {"http": e.code}
            except (ConnectionError, urllib.error.URLError) as e:
                # a read that was dropped on the way is safe to ask again; anything that changes state is not
                if body is not None or attempt == 5:
                    raise
                print("  (retrying a dropped read: " + path + " " + type(e).__name__ + ")")
                time.sleep(0.3)

    chk("wrong token is refused", api("/api/state", token="nope").get("http") == 403)
    chk("wrong host name is refused", api("/api/state", host="evil.example").get("http") == 403)
    chk("task refused before a key is connected", api("/api/task", {"text": "hi"})["ok"] is False)
    chk("task refused until the terms are accepted", "Terms" in api("/api/task", {"text": "hi"}).get("error", ""))
    import legal
    api("/api/prefs", {"patch": {"terms": legal.LEGAL_VERSION}})
    chk("terms acceptance is saved", api("/api/state")["prefs"]["terms"] == legal.LEGAL_VERSION)
    chk("fake terms version refused", (api("/api/prefs", {"patch": {"terms": "x"}}), api("/api/state")["prefs"]["terms"])[1] == legal.LEGAL_VERSION)
    chk("task refused before a key is connected (after terms)", "key" in api("/api/task", {"text": "hi"}).get("error", ""))
    chk("legal text is served", "Terms of Use" in json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/legal?doc=terms", headers={"X-Nous-Token": tok})))["text"])
    chk("junk key refused", api("/api/connect", {"key": "hello"})["ok"] is False)
    chk("key accepted", api("/api/connect", {"key": "sk-ant-" + "a" * 40})["ok"] is True)
    st = api("/api/state")
    chk("state says connected and never contains the key", st["connected"] and "sk-ant-" not in json.dumps(st))
    chk("empty task refused", api("/api/task", {"text": "  "})["ok"] is False)
    def waitfor(cond, t=20):
        end = time.time() + t
        while time.time() < end:
            if cond(api("/api/state")):
                break
            time.sleep(0.3)
        return api("/api/state")

    api("/api/task", {"text": "send an email please"})
    st = waitfor(lambda x: bool(x["prompt"]))
    chk("approval question appears", bool(st["prompt"]) and st["task"]["status"] == "waiting")
    api("/api/answer", {"id": st["prompt"]["id"], "approve": False})
    st = waitfor(lambda x: x["task"]["status"] != "waiting" and x["task"]["status"] != "working")
    chk("saying no ends the task without doing it", st["task"]["status"] == "done" and "did not send" in st["task"]["answer"])
    for _ in range(40):  # the last task's clean-up can still be finishing on a slow computer
        if api("/api/task", {"text": "do a long thing"}).get("ok"):
            break
        time.sleep(0.5)
    waitfor(lambda x: x["task"] and x["task"]["status"] == "working" and x["task"]["text"] == "do a long thing")
    time.sleep(0.6)
    api("/api/stop", {})
    st = waitfor(lambda x: x["task"]["status"] == "stopped")
    if st["task"]["status"] != "stopped":
        print("DEBUG stop test: task is", json.dumps(st["task"])[:900])
    chk("stop works", st["task"]["status"] == "stopped")
    chk("history is saved", len(st["history"]) >= 2)
    chk("pin must be 4 to 8 digits", api("/api/pin", {"action": "set", "pin": "12"})["ok"] is False)
    chk("pin can be set", api("/api/pin", {"action": "set", "pin": "4821"})["ok"] is True)
    api("/api/pin", {"action": "lock"})
    st = api("/api/state")
    chk("locked app shows no private data", st.get("locked") is True and "history" not in st)
    chk("locked app refuses tasks", api("/api/task", {"text": "hi"}).get("http") == 403)
    chk("wrong pin refused", api("/api/unlock", {"pin": "0000"})["ok"] is False)
    chk("right pin unlocks", api("/api/unlock", {"pin": "4821"})["ok"] is True)
    chk("pin removal needs the pin", api("/api/pin", {"action": "clear", "pin": "1"})["ok"] is False)
    chk("pin can be removed", api("/api/pin", {"action": "clear", "pin": "4821"})["ok"] is True)
    api("/api/prefs", {"patch": {"daily": 5}})
    chk("daily limit saved", api("/api/state")["prefs"]["daily"] == 5)
    # seed two tabs by writing the history file the server reads, then restarting is overkill: use the App class directly
    _a = na.App()
    _a.history = [
        {"id": "i1", "thread": "tabaaa111", "text": "one", "time": 3, "status": "done", "cost": 0.01},
        {"id": "i2", "thread": "tabaaa111", "text": "two", "time": 2, "status": "done", "cost": 0.01},
        {"id": "i3", "thread": "tabbbb222", "text": "three", "time": 1, "status": "done", "cost": 0.01},
    ]
    _a.mem["tabaaa111"] = [{"text": "one", "answer": "", "id": "i1"}]
    chk("delete tab removes all its turns", _a.delete_thread("tabaaa111") and [h["id"] for h in _a.history] == ["i3"])
    chk("delete tab clears its follow-up memory", "tabaaa111" not in _a.mem)
    chk("delete tab leaves other tabs alone", _a.thread_turns("tabbbb222") != [])
    chk("delete unknown or invalid tab does nothing", _a.delete_thread("nope") is False and _a.delete_thread("../x") is False and len(_a.history) == 1)
    # archive: hide a tab, keep it, bring it back
    _a.history = [
        {"id": "a1", "thread": "tabarc111", "text": "one", "time": 3, "status": "done", "cost": 0.01},
        {"id": "a2", "thread": "tabarc111", "text": "two", "time": 2, "status": "done", "cost": 0.01},
        {"id": "a3", "thread": "tabarc333", "text": "three", "time": 1, "status": "done", "cost": 0.01},
    ]
    chk("archive marks every turn of the tab", _a.archive_thread("tabarc111") and all(h.get("arch") for h in _a.history[:2]) and not _a.history[2].get("arch"))
    chk("archived tab still readable", len(_a.thread_turns("tabarc111")) == 2)
    st = _a.state()["history"]
    chk("state flags archived tabs", [h["arch"] for h in st if h["thread"] == "tabarc111"] == [True, True] and not st[-1]["arch"])
    chk("archive survives a restart", any(h.get("arch") for h in json.load(open(_a.hist_path))))
    _a.history = [{"id": f"x{i}", "thread": f"tabx{i:05d}", "text": "t", "time": 1000 - i, "status": "done", "cost": 0} for i in range(120)] + _a.history
    _a.archive_thread("tabx00119"); _a.archive_thread("tabx00118")
    _a.save_history({"id": "new1", "thread": "tabnew111", "text": "n", "time": 5000, "status": "done", "cost": 0})
    chk("old archived tabs are not pushed out by new work", any(h["thread"] == "tabx00119" for h in _a.history) and any(h["thread"] == "tabarc111" for h in _a.history))
    chk("active history still capped at 100", sum(1 for h in _a.history if not h.get("arch")) <= 100)
    chk("restore brings the tab back", _a.archive_thread("tabarc111", False) and not any(h.get("arch") for h in _a.history if h["thread"] == "tabarc111"))
    _a.archive_thread("tabarc333")
    _a.save_history({"id": "a4", "thread": "tabarc333", "text": "follow up", "time": 6000, "status": "done", "cost": 0})
    chk("a new turn un-archives its tab", not any(h.get("arch") for h in _a.history if h["thread"] == "tabarc333"))
    _a.pin_thread("tabarc333")
    chk("pin marks the tab and state reports it", all(h.get("pin") for h in _a.history if h["thread"] == "tabarc333") and any(h["pin"] for h in _a.state()["history"] if h["thread"] == "tabarc333"))
    _a.save_history({"id": "a5", "thread": "tabarc333", "text": "again", "time": 7000, "status": "done", "cost": 0})
    chk("a new turn keeps the tab pinned", all(h.get("pin") for h in _a.history if h["thread"] == "tabarc333"))
    _a.archive_thread("tabarc333")
    chk("archiving a pinned tab unpins it", not any(h.get("pin") for h in _a.history if h["thread"] == "tabarc333"))
    chk("unpin works and bad ids are refused", _a.pin_thread("tabnew111") and _a.pin_thread("tabnew111", False) and _a.pin_thread("../x") is False)
    chk("archive refuses bad ids", _a.archive_thread("../x") is False and _a.archive_thread("nonexist1") is False)
    chk("archive route answers", api("/api/archive_thread", {"thread": "zzzzzz1"})["ok"] is False)
    # ---- v0.4: projects, rename, usage, personality, Nous Chat
    import persona
    chk("persona clean keeps only known values", persona.clean({"preset": "Nope", "tone": "x", "traits": ["Patient", "Patient", "Bad", "Witty", "Direct", "Curious", "Honest"], "custom": " hi "})["preset"] == "Default")
    pc = persona.clean({"traits": ["Patient", "Patient", "Bad", "Witty", "Direct", "Curious", "Honest"], "custom": " hi "})
    chk("persona traits unique, known, max 4", pc["traits"] == ["Patient", "Witty", "Direct", "Curious"] and pc["custom"] == "hi")
    chk("persona default adds only the no-emoji line", persona.prompt(persona.DEFAULT).count("\n- ") == 1 and "Do not use emoji" in persona.prompt(persona.DEFAULT))
    pr = persona.prompt({"preset": "Coach", "length": "Brief", "signoff": "Go!"})
    chk("persona prompt carries style and the honesty guard", "coach" in pr.lower() and "Keep replies short" in pr and "Stay honest" in pr and "Go!" in pr)
    chk("persona prompt is not in the way of rules", "never override your other rules" in pr)
    api("/api/prefs", {"patch": {"persona": {"preset": "Coach", "tone": "Warm", "emoji": "Often"}}})
    st = api("/api/state")
    chk("persona saved and cleaned", st["prefs"]["persona"]["preset"] == "Coach" and st["prefs"]["persona"]["emoji"] == "Often" and "coach" in st["persona_note"])
    chk("state lists persona options for the UI", "Coach" in st["persona_opts"]["presets"] and st["persona_opts"]["max_traits"] == 4)
    api("/api/prefs", {"patch": {"persona": "junk"}})
    chk("bad persona value is ignored", api("/api/state")["prefs"]["persona"]["preset"] == "Coach")
    api("/api/prefs", {"patch": {"persona": {}}})
    chk("empty persona resets to default", api("/api/state")["prefs"]["persona"]["preset"] == "Default")
    r = api("/api/project", {"action": "create", "name": "  School   work "})
    pid = r.get("id")
    chk("project can be created and name is tidied", r["ok"] and any(p["name"] == "School work" for p in api("/api/state")["projects"]))
    chk("empty project name refused", api("/api/project", {"action": "create", "name": "  "})["ok"] is False)
    _a.history = [{"id": "p1", "thread": "tabproj11", "text": "hello", "time": 9000, "status": "done", "cost": 0}]
    _a._save_history_file() if hasattr(_a, "_save_history_file") else None
    chk("rename a tab", _a.rename_thread("tabproj11", " My   title ") and _a.history[0]["title"] == "My title")
    chk("rename refuses bad ids", not _a.rename_thread("../x", "a"))
    _a.projects.append({"id": "pj000001", "name": "P", "time": 1})
    chk("move a tab into a project", _a.thread_project("tabproj11", "pj000001") and _a.history[0]["proj"] == "pj000001")
    chk("unknown project refused", _a.thread_project("tabproj11", "nope") is False)
    _a.save_history({"id": "p2", "thread": "tabproj11", "text": "again", "time": 9100, "status": "done", "cost": 0})
    chk("new turns inherit project and title", all(h.get("proj") == "pj000001" and h.get("title") == "My title" for h in _a.history))
    chk("deleting a project keeps its tabs", _a.project_delete("pj000001") and len(_a.history) == 2 and not any(h.get("proj") for h in _a.history))
    _a.add_usage(0.5, {"in": 100, "out": 50, "cr": 10, "cw": 5}, "task")
    _a.add_usage(0.25, {"in": 40, "out": 10, "cr": 0, "cw": 0}, "chat")
    us = _a.state()["usage"]
    chk("usage ledger totals tokens and cost", us["today"]["tokens"] == 215 and abs(us["today"]["cost"] - 0.75) < 1e-6 and us["today"]["task"] == 1 and us["today"]["chat"] == 1)
    chk("usage has 14 daily points", len(us["daily"]) == 14 and us["daily"][-1]["cost"] > 0)
    _a.clear_history()
    chk("usage survives clearing history", _a.state()["usage"]["all"]["cost"] > 0)
    chk("chat refused before it is allowed", api("/api/chat_send", {"id": "", "text": ""}).get("ok") is False)
    r = api("/api/chat_send", {"id": "", "text": "make a logo please"})
    cid = r.get("id")
    chk("chat send starts", r["ok"] and bool(cid))
    for _ in range(40):
        if not api("/api/state")["chat"]["busy"]:
            break
        time.sleep(0.25)
    # ---- attachments and streaming
    def attach(name, mime, data):
        req = urllib.request.Request(base + "/api/chat_attach", data=data, headers={"X-Nous-Token": tok, "X-File-Name": urllib.parse.quote(name), "X-File-Type": mime, "Content-Type": "application/octet-stream"})
        return json.load(urllib.request.urlopen(req))
    import urllib.parse
    PNGB = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGP4z8DwHwAFAAH/q842iQAAAABJRU5ErkJggg==")
    a_img = attach("photo.png", "image/png", PNGB)
    chk("a photo uploads and gets an id", a_img["ok"] and a_img["kind"] == "image" and len(a_img["id"]) == 16)
    a_txt = attach("notes.txt", "text/plain", "line one\nline two".encode())
    chk("a text file uploads", a_txt["ok"] and a_txt["kind"] == "text")
    a_pdf = attach("paper.pdf", "application/pdf", b"%PDF-1.4 test")
    chk("a PDF uploads", a_pdf["ok"] and a_pdf["kind"] == "pdf")
    chk("an unsupported file type is refused", not attach("program.exe", "application/octet-stream", b"MZ\x90")["ok"])
    chk("a fake photo is refused", not attach("fake.png", "image/png", b"not an image at all")["ok"])
    chk("a binary file pretending to be text is refused", not attach("x.txt", "text/plain", b"abc\x00def")["ok"])
    big = attach("big.txt", "text/plain", b"a" * 400_000)
    chk("a text file over 300 KB is refused with a clear message", not big["ok"] and "too large" in big["error"])
    chk("path tricks in a file name are flattened", attach("../../evil.txt", "text/plain", b"hi")["name"] == "evil.txt")
    r = api("/api/chat_send", {"id": "", "text": "what is in these", "atts": [dict(a_img, thumb="data:image/jpeg;base64,AAAA"), a_txt, {"id": "0" * 16, "name": "ghost"}]})
    acid = r["id"]
    chk("chat send accepts attachments", r["ok"])
    saw_partial = False
    for _ in range(80):
        cc = json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + acid, headers={"X-Nous-Token": tok})))
        if cc.get("partial"):
            saw_partial = True
        if not api("/api/state")["chat"]["busy"]:
            break
        time.sleep(0.05)
    chk("the reply shows up in pieces while it is being written", saw_partial)
    cc = json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + acid, headers={"X-Nous-Token": tok})))
    um = cc["msgs"][0]
    chk("the message keeps its files (an unknown id is dropped)", [a["name"] for a in um["atts"]] == ["photo.png", "notes.txt"] and um["atts"][0]["thumb"].startswith("data:image/jpeg"))
    chk("the reply knows about the attachment", "attached" in cc["msgs"][1]["content"] and cc["partial"] == "")
    r = api("/api/chat_send", {"id": "", "text": "", "atts": [a_txt]}); chk("a file with no words is allowed", r["ok"])
    for _ in range(60):
        if not api("/api/state")["chat"]["busy"]:
            break
        time.sleep(0.1)
    r = api("/api/chat_send", {"id": "", "text": "make a logo please"}); scid = r["id"]
    time.sleep(0.5); api("/api/chat_stop", {})
    for _ in range(60):
        if not api("/api/state")["chat"]["busy"]:
            break
        time.sleep(0.1)
    sc = json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + scid, headers={"X-Nous-Token": tok})))
    chk("stop ends a reply early and keeps what was written", len(sc["msgs"]) == 2 and 0 < len(sc["msgs"][1]["content"]) and "black and white" not in sc["msgs"][1]["content"])
    aid_path = os.path.join(env["NOUS_DATA"], "att", a_img["id"])
    chk("uploaded files are kept on this computer", os.path.exists(aid_path))
    api("/api/chat_delete", {"id": acid})
    chk("deleting a chat deletes its files", not os.path.exists(aid_path))
    c = json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + cid, headers={"X-Nous-Token": tok})))
    chk("chat reply saved with an svg block", len(c["msgs"]) == 2 and c["msgs"][1]["role"] == "assistant" and "```svg" in c["msgs"][1]["content"])
    st = api("/api/state")
    chk("chat listed in state", any(x["id"] == cid for x in st["chats"]) and st["usage"]["today"]["chat"] >= 1)
    chk("chat can be renamed", api("/api/chat_rename", {"id": cid, "title": "Logo chat"})["ok"] and any(x["title"] == "Logo chat" for x in api("/api/state")["chats"]))
    r = api("/api/chat_send", {"id": cid, "text": "now a website"})
    for _ in range(40):
        if not api("/api/state")["chat"]["busy"]:
            break
        time.sleep(0.25)
    c = json.load(urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + cid, headers={"X-Nous-Token": tok})))
    chk("chat keeps history and builds html", len(c["msgs"]) == 4 and "```html" in c["msgs"][3]["content"])
    sid = (c["msgs"][3].get("sites") or [""])[0]
    chk("website saved for the html block", bool(sid))
    try:
        r2 = urllib.request.urlopen(urllib.request.Request(base + "/site/" + sid))
        chk("saved website is served sandboxed", r2.status == 200 and "sandbox" in r2.headers.get("Content-Security-Policy", "") and b"Hello from Nous Chat" in r2.read())
    except Exception as e:
        chk("saved website is served sandboxed " + str(e), False)
    try:
        urllib.request.urlopen(urllib.request.Request(base + "/site/..%2f..%2fprefs"))
        chk("site route refuses odd ids", False)
    except Exception:
        chk("site route refuses odd ids", True)
    chk("open_site answers with a link", api("/api/open_site", {"id": sid}).get("url", "").endswith("/site/" + sid))
    chk("open_site refuses unknown sites", api("/api/open_site", {"id": "nothere12345"})["ok"] is False)
    pj = api("/api/project", {"action": "create", "name": "Sites"})["id"]
    chk("chat can be added to a project", api("/api/chat_meta", {"id": cid, "project": pj})["ok"] and next(x for x in api("/api/state")["chats"] if x["id"] == cid)["proj"] == pj)
    chk("chat refuses an unknown project", api("/api/chat_meta", {"id": cid, "project": "nope"})["ok"] is False)
    chk("chat can be pinned", api("/api/chat_meta", {"id": cid, "pin": True})["ok"] and next(x for x in api("/api/state")["chats"] if x["id"] == cid)["pin"])
    chk("archiving a chat unpins it", api("/api/chat_meta", {"id": cid, "archive": True})["ok"] and (lambda x: x["arch"] and not x["pin"])(next(x for x in api("/api/state")["chats"] if x["id"] == cid)))
    chk("deleting a project frees its chats", api("/api/project", {"action": "delete", "id": pj})["ok"] and next(x for x in api("/api/state")["chats"] if x["id"] == cid)["proj"] == "")
    api("/api/chat_meta", {"id": cid, "archive": False})
    chk("empty chat message refused", api("/api/chat_send", {"id": cid, "text": "   "})["ok"] is False)
    chk("chat can be deleted", api("/api/chat_delete", {"id": cid})["ok"] and not any(x["id"] == cid for x in api("/api/state")["chats"]))
    # --- usage tokens by product, and chat import
    us = api("/api/state")["usage"]
    chk("usage counts tokens for tasks and chats", us["all"]["ttask"] > 0 and us["all"]["tchat"] > 0 and us["daily"][-1]["tokens"] > 0)
    import io, zipfile as _zf
    def upload(data, tk=tok):
        rq = urllib.request.Request(base + "/api/import_upload", data=data, method="POST", headers={"X-Nous-Token": tk})
        return json.loads(urllib.request.urlopen(rq).read())
    def mkzip(files):
        b = io.BytesIO()
        with _zf.ZipFile(b, "w") as z:
            for k, v in files.items():
                z.writestr(k, v)
        return b.getvalue()
    gpt = [{"title": "Trip plan", "update_time": 1700000500.0, "conversation_id": "g1", "current_node": "n3", "mapping": {
        "r": {"id": "r", "message": None, "parent": None},
        "n1": {"id": "n1", "parent": "r", "message": {"author": {"role": "user"}, "content": {"content_type": "text", "parts": ["Plan a trip"]}, "create_time": 1.0, "recipient": "all"}},
        "n2": {"id": "n2", "parent": "n1", "message": {"author": {"role": "assistant"}, "content": {"content_type": "code", "text": "x=1"}, "create_time": 2.0, "recipient": "python"}},
        "n3": {"id": "n3", "parent": "n2", "message": {"author": {"role": "assistant"}, "content": {"content_type": "text", "parts": ["Go to Rome."]}, "create_time": 3.0, "recipient": "all"}}}}]
    cl = [{"uuid": "c1", "name": "Essay", "updated_at": "2026-12-01T10:05:00Z", "chat_messages": [
        {"sender": "human", "text": "Fix my intro", "created_at": "2026-12-01T10:00:00Z", "attachments": [{"file_name": "a.docx", "extracted_content": "SECRETBODY"}]},
        {"sender": "assistant", "text": "", "content": [{"type": "text", "text": "Tighter intro."}], "created_at": "2026-12-01T10:01:00Z"}]}]
    r1 = upload(mkzip({"conversations.json": json.dumps(gpt), "user.json": json.dumps({"email": "a@b.c"})}))
    chk("ChatGPT export imports into a project", r1["ok"] and r1["added"] == 1 and r1["source"] == "ChatGPT" and r1["project"] == "Imported from ChatGPT")
    r2 = upload(mkzip({"conversations.json": json.dumps(cl), "users.json": json.dumps([{"full_name": "Zed Tester", "email_address": "z@z.z"}])}))
    chk("Claude export imports and sets the name", r2["ok"] and r2["added"] == 1 and r2["source"] == "Claude" and api("/api/state")["prefs"].get("callme") == "Zed")
    chk("importing twice adds nothing", upload(mkzip({"conversations.json": json.dumps(cl)}))["added"] == 0)
    st2 = api("/api/state")
    ig = next(x for x in st2["chats"] if x["title"] == "Trip plan")
    chk("imported chat is in its project", ig["proj"] in [q["id"] for q in st2["projects"]])
    got = urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + ig["id"], headers={"X-Nous-Token": tok}))
    msgs = json.loads(got.read())["msgs"]
    chk("tool calls are left out of imported chats", [m["role"] for m in msgs] == ["user", "assistant"] and msgs[1]["content"] == "Go to Rome.")
    cg = next(x for x in api("/api/state")["chats"] if x["title"] == "Essay")
    cm = json.loads(urllib.request.urlopen(urllib.request.Request(base + "/api/chat?id=" + cg["id"], headers={"X-Nous-Token": tok})).read())["msgs"]
    chk("attachment text is never imported", "SECRETBODY" not in json.dumps(cm) and "(attached: a.docx)" in cm[0]["content"])
    chk("bad export is refused politely", upload(b'{"x": 1}')["ok"] is False and upload(b"not a zip")["ok"] is False)
    try:
        upload(b"{}", tk="wrong")
        chk("import needs the app token", False)
    except Exception:
        chk("import needs the app token", True)
    def until_ok(path):  # a task's clean-up can still be running for a moment on a slow computer
        r = {}
        for _ in range(40):
            r = api(path, {})
            if r.get("ok"):
                break
            time.sleep(0.5)
        return r
    chk("history can be cleared", until_ok("/api/clear_history").get("ok") is True and api("/api/state")["history"] == [])
    chk("delete tab route answers", api("/api/delete_thread", {"thread": "zzzzzz1"})["ok"] is False)
    chk("key can be disconnected", until_ok("/api/disconnect").get("ok") is True and api("/api/state")["connected"] is False)
finally:
    if srv.poll() is not None or not url or sys.exc_info()[0] is not None:
        print("--- the app's own output (last lines) ---")
        time.sleep(0.5)
        print("\n".join(srv_tail)[-6000:])
    srv.terminate()

print(f"\n{passed} passed, {failed} failed")
sys.exit(1 if failed else 0)
