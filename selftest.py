"""Tests for the Nous permission rules and agent loop. No API key, no screen, no mouse needed.
Run:  python selftest.py
"""
import json
import os
import shutil
import tempfile
import threading
from types import SimpleNamespace as NS

import policy
from agent import run_task, trim_screenshots, estimate_cost, OLD_SHOT
from logger import Logger
from settings import Settings

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
passed = failed = 0


def check(name, cond):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed += 1
        print(f"  FAIL  {name}")


class FakeExec:
    def __init__(self):
        self.ran = []

    def run(self, name, inp):
        self.ran.append((name, inp))
        if name == "screenshot":
            return [{"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}]
        return "OK"


def tu(i, name, inp, computer=True):
    b = NS(type="tool_use", id=f"t{i}", name=name, input=inp)
    if computer:
        b.toolset_name = "computer"
    return b


class FakeClient:
    """Plays back scripted responses; records what the agent sent back."""
    usage = NS(input_tokens=0, output_tokens=0)

    def __init__(self, script):
        self.script, self.calls, self.messages, self.last_messages = list(script), 0, None, []
        self.messages_api = NS(create=self._create)
        self.messages = self.messages_api

    def _create(self, **kw):
        self.calls += 1
        self.last_messages = kw["messages"]
        if self.script:
            return NS(content=self.script.pop(0), usage=self.usage)
        return NS(content=[tu(self.calls, "screenshot", {})], usage=self.usage)


def run(script, s=None, approve=True, stop=None):
    tmp = tempfile.mkdtemp()
    log = Logger(tmp)
    s = s or Settings()
    ex = FakeExec()
    client = FakeClient(script)
    asked, handed = [], []
    status = run_task("test task", s, client, ex, log, stop or threading.Event(),
                      lambda t: (asked.append(t), approve)[1], lambda t: handed.append(t))
    events = [json.loads(l) for l in open(log.path, encoding="utf-8")]
    results = [m for m in client.last_messages if m["role"] == "user" and isinstance(m["content"], list)]
    return status, ex, asked, handed, events, client, results, tmp


print("Card number detection")
check("valid test card is caught", policy.looks_like_card_number("pay with 4111 1111 1111 1111 now"))
check("dashed card is caught", policy.looks_like_card_number("4111-1111-1111-1111"))
check("random 16 digits are not", not policy.looks_like_card_number("1234567812345678"))
check("short number is not", not policy.looks_like_card_number("call 555 1234"))

print("Per-action rules")
s = Settings()
check("typing a card number is denied", policy.check_action("type", {"text": "4111111111111111"}, s).verdict == "deny")
check("normal typing is allowed", policy.check_action("type", {"text": "hello"}, s).verdict == "allow")
check("ctrl+alt+delete is denied", policy.check_action("key", {"text": "ctrl+alt+Delete"}, s).verdict == "deny")
check("alt+f4 asks", policy.check_action("key", {"text": "alt+F4"}, s).verdict == "ask")
check("screenshot always allowed even in careful mode", policy.check_action("screenshot", {}, Settings(careful=True)).verdict == "allow")
check("careful mode asks for a click", policy.check_action("left_click", {"coordinate": [1, 1]}, Settings(careful=True)).verdict == "ask")

print("Approval rules")
check("purchase asks by default", policy.check_approval("purchase", 20, Settings()).verdict == "ask")
check("purchase denied when never allowed", policy.check_approval("purchase", 5, Settings(purchases="never_allowed")).verdict == "deny")
check("purchase under cap auto-approved", policy.check_approval("purchase", 20, Settings(purchases="cap", buy_cap=25)).verdict == "allow")
check("purchase over cap asks", policy.check_approval("purchase", 40, Settings(purchases="cap", buy_cap=25)).verdict == "ask")
check("purchase with no amount asks even under cap mode", policy.check_approval("purchase", None, Settings(purchases="cap", buy_cap=25)).verdict == "ask")
check("cap of 0 never auto-approves", policy.check_approval("purchase", 1, Settings(purchases="cap", buy_cap=0)).verdict == "ask")
check("drafts_only denies sending", policy.check_approval("send_message", None, Settings(send_message="drafts_only")).verdict == "deny")
check("post_public never_allowed denies", policy.check_approval("post_public", None, Settings(post_public="never_allowed")).verdict == "deny")
check("delete asks by default", policy.check_approval("delete", None, Settings()).verdict == "ask")
check("unknown kind asks", policy.check_approval("other", None, Settings()).verdict == "ask")

print("Agent loop: user denies a purchase")
script = [
    [tu(1, "screenshot", {}), tu(2, "request_approval", {"kind": "purchase", "description": "buy a mug", "amount": 20}, computer=False)],
    [NS(type="text", text="I did not buy it.")],
]
status, ex, asked, handed, events, client, results, tmp = run(script, approve=False)
check("task finishes", status == "done")
check("user was asked about the purchase", any("purchase" in a for a in asked))
check("denial reaches the model", any("DENIED" in str(r.get("content")) for m in results for r in m["content"]))
check("approval logged as not approved", any(e["event"] == "approval" and e["approved"] is False for e in events))
shutil.rmtree(tmp)

print("Agent loop: card number typing is blocked and later actions skipped")
script = [
    [tu(1, "type", {"text": "4111111111111111"}), tu(2, "left_click", {"coordinate": [5, 5]})],
    [NS(type="text", text="stopped")],
]
status, ex, asked, handed, events, client, results, tmp = run(script)
check("nothing was typed", ex.ran == [])
check("denied result is an error", results[0]["content"][0].get("is_error") is True)
check("second action skipped", "Not executed" in results[0]["content"][1]["content"])
check("denial logged", any(e["event"] == "action_denied" for e in events))
shutil.rmtree(tmp)

print("Agent loop: stop hotkey")
stop = threading.Event()
stop.set()
status, ex, asked, handed, events, client, results, tmp = run([[tu(1, "screenshot", {})]], stop=stop)
check("stopped before any model call", status == "stopped" and client.calls == 0)
shutil.rmtree(tmp)
class StopMid(FakeClient):
    pass
stop2 = threading.Event()
script = [[tu(1, "screenshot", {}), tu(2, "left_click", {"coordinate": [1, 1]})]]
tmp = tempfile.mkdtemp(); log = Logger(tmp); ex = FakeExec()
client = FakeClient(script)
orig = ex.run
def run_then_stop(name, inp):
    r = orig(name, inp); stop2.set(); return r
ex.run = run_then_stop
status = run_task("t", Settings(), client, ex, log, stop2, lambda t: True, lambda t: None)
check("stop mid-turn skips the remaining action", [n for n, _ in ex.ran] == ["screenshot"])
check("stop ends the task", status == "stopped")
shutil.rmtree(tmp)

print("Agent loop: step limit")
status, ex, asked, handed, events, client, results, tmp = run([], s=Settings(max_steps=3))
check("ends at the step limit", status == "max_steps" and client.calls == 3)
shutil.rmtree(tmp)

print("Agent loop: cap auto-approves without asking")
script = [
    [tu(1, "request_approval", {"kind": "purchase", "description": "buy pens", "amount": 10}, computer=False)],
    [NS(type="text", text="done")],
]
status, ex, asked, handed, events, client, results, tmp = run(script, s=Settings(purchases="cap", buy_cap=25))
check("no prompt was shown", asked == [])
check("approval auto-logged", any(e["event"] == "approval" and e.get("auto") for e in events))
shutil.rmtree(tmp)

print("Agent loop: hand to user")
script = [
    [tu(1, "hand_to_user", {"reason": "enter your password"}, computer=False)],
    [NS(type="text", text="done")],
]
status, ex, asked, handed, events, client, results, tmp = run(script)
check("user was handed control", handed == ["enter your password"])
shutil.rmtree(tmp)

print("Log hygiene")
script = [[tu(1, "type", {"text": "my secret note"}), tu(2, "screenshot", {})], [NS(type="text", text="done")]]
status, ex, asked, handed, events, client, results, tmp = run(script)
log_text = open(os.path.join(tmp, os.listdir(tmp)[0], "log.jsonl"), encoding="utf-8").read()
check("typed text is not written to the log", "secret" not in log_text and "text_length" in log_text)
check("screenshot file is saved next to the log", any(f.startswith("shot_") for f in os.listdir(os.path.join(tmp, os.listdir(tmp)[0]))))
shutil.rmtree(tmp)

print("Screenshot trimming")
def shot_msg(n):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": PNG}}]}]}
msgs = [{"role": "user", "content": "task"}] + [shot_msg(i) for i in range(6)]
trim_screenshots(msgs, 3)
kinds = [m["content"][0]["content"][0]["type"] for m in msgs[1:]]
check("only the newest 3 screenshots stay", kinds == ["text", "text", "text", "image", "image", "image"])
check("old ones are replaced by a note", msgs[1]["content"][0]["content"][0]["text"] == OLD_SHOT)
trim_screenshots(msgs, 3)
check("trimming twice changes nothing more", [m["content"][0]["content"][0]["type"] for m in msgs[1:]] == kinds)
trim_screenshots(msgs, 0)
check("keep=0 removes all screenshots", all(m["content"][0]["content"][0]["type"] == "text" for m in msgs[1:]))

print("Cost tracking and stop")
check("fable cost is right", abs(estimate_cost("claude-fable-5-2", NS(input_tokens=1_000_000, output_tokens=100_000)) - 12.0) < 1e-9)
check("sonnet cost is right", abs(estimate_cost("claude-sonnet-5-5", NS(input_tokens=1_000_000, output_tokens=100_000)) - 3.0) < 1e-9)
check("unknown model uses the highest price", abs(estimate_cost("mystery", NS(input_tokens=1_000_000, output_tokens=0)) - 8.0) < 1e-9)
check("missing usage costs zero", estimate_cost("claude-fable-5-2", None) == 0.0)
FakeClient.usage = NS(input_tokens=500_000, output_tokens=0)   # $4 per call on Fable
status, ex, asked, handed, events, client, results, tmp = run([], s=Settings(max_steps=10, max_cost_usd=3.0))
check("task stops once it passes the cost limit", status == "cost_limit" and client.calls == 1)
check("cost limit is logged", any(e["event"] == "cost_limit_reached" for e in events))
shutil.rmtree(tmp)
FakeClient.usage = NS(input_tokens=1000, output_tokens=100)    # about half a cent per call
status, ex, asked, handed, events, client, results, tmp = run([], s=Settings(max_steps=4, max_cost_usd=3.0))
check("cheap steps are not stopped early", status == "max_steps" and client.calls == 4)
costs = [e["total_usd"] for e in events if e["event"] == "cost"]
check("running cost is logged and rising", len(costs) == 4 and costs == sorted(costs) and costs[-1] > 0)
shutil.rmtree(tmp)
FakeClient.usage = NS(input_tokens=0, output_tokens=0)
status, ex, asked, handed, events, client, results, tmp = run([[tu(1, "screenshot", {})]] * 6 + [[NS(type="text", text="ok")]], s=Settings(max_steps=10, keep_screenshots=2, trim_history=True))
shots = sum(1 for m in client.last_messages if m["role"] == "user" and isinstance(m["content"], list)
            for r in m["content"] if isinstance(r.get("content"), list) for b in r["content"] if b.get("type") == "image")
check("live loop keeps only 2 screenshots in history", shots == 2)
shutil.rmtree(tmp)

print("Mac support")
import importlib
import io as _io
import base64 as _b64
from PIL import Image as _Img
import plat as _plat
import executor as _ex
check("model note is empty on Windows and Linux", _plat.system_note() == "" or _plat.IS_MAC)
_old = _plat.IS_MAC
_plat.IS_MAC = True
try:
    check("Mac note tells the model to use cmd and Spotlight", "cmd" in _plat.system_note() and "cmd+space" in _plat.system_note())
finally:
    _plat.IS_MAC = _old
_old_map = dict(_ex.KEY_MAP)
_ex.KEY_MAP.update({"super": "command", "alt": "option", "win": "command"})
check("Windows key and Alt become Command and Option on a Mac", _ex._map_key("Super") == "command" and _ex._map_key("alt") == "option" and _ex._map_key("ctrl") == "ctrl")
_ex.KEY_MAP.clear(); _ex.KEY_MAP.update(_old_map)
class _FakePG:
    def screenshot(self, region=None):
        return _Img.new("RGB", (2880, 1800), (10, 20, 30))  # a Retina screen: twice the point size
e2 = _ex.Executor.__new__(_ex.Executor)
e2.pg = _FakePG(); e2.size = (1440, 900); e2.scale = _ex.scale_factor(1440, 900)
_img = _Img.open(_io.BytesIO(_b64.b64decode(e2._shot())))
check("Retina screenshot matches the size clicks are scaled to", _img.size == (int(1440 * e2.scale), int(900 * e2.scale)))
check("click positions map back to screen points", e2._xy([_img.size[0] // 2, _img.size[1] // 2]) == (int((_img.size[0] // 2) / e2.scale), int((_img.size[1] // 2) / e2.scale)))
check("Mac shortcuts that quit apps ask first", "cmd+q" in __import__("policy").ASK_KEYS)
check("Mac permission check answers on any system", set(_plat.mac_permissions()) == {"access", "screen"})

print(f"\n{passed} passed, {failed} failed")
raise SystemExit(0 if failed == 0 else 1)
