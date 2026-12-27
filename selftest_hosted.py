"""End-to-end test of hosted mode: the real app code and the real AI SDK talk to a local Nous server with a fake AI behind it.
Needs the server code in ../nous-server (or NOUS_SERVER_DIR). Run:  python selftest_hosted.py"""
import json
import os
import sys
import tempfile
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
SRV = os.environ.get("NOUS_SERVER_DIR") or os.path.join(os.path.dirname(HERE), "nous-server")
if not os.path.exists(os.path.join(SRV, "server.py")):
    print("server code not found, skipping hosted test")
    raise SystemExit(0)
sys.path.insert(0, SRV)
import server as srv  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402

passed = failed = 0


def chk(name, cond):
    global passed, failed
    passed += bool(cond)
    failed += (not cond)
    print(("  PASS  " if cond else "  FAIL  ") + name)


def fake_up(body, headers):
    return 200, json.dumps({"id": "msg_1", "type": "message", "role": "assistant", "model": json.loads(body)["model"],
                            "content": [{"type": "text", "text": "ok"}], "stop_reason": "end_turn", "stop_sequence": None,
                            "usage": {"input_tokens": 2000, "output_tokens": 1000}}).encode(), "application/json"


d = tempfile.mkdtemp()
sapp = srv.create_app(DB_PATH=os.path.join(d, "s.db"), PBKDF2_ITERS=1000, UPSTREAM_FN=fake_up, ANTHROPIC_API_KEY="sk-ant-REAL", ADMIN_TOKEN="adm")
httpd = make_server("127.0.0.1", 0, sapp, threaded=True)
port = httpd.server_port
threading.Thread(target=httpd.serve_forever, daemon=True).start()

os.environ["NOUS_SERVER"] = f"http://127.0.0.1:{port}"
os.environ["NOUS_DATA"] = tempfile.mkdtemp()
sys.path.insert(0, HERE)
import nous_app as na  # noqa: E402

chk("hosted mode switches on", na.HOSTED and na.SERVER_URL.endswith(str(port)))
st, j = na.server_call("POST", "/api/signup", None, {"email": "t@t.com", "password": "password123"})
chk("signup through app helper", st == 200 and j["token"].startswith("nous_"))
tok = j["token"]
st, j = na.server_call("POST", "/api/signup", None, {"email": "t@t.com", "password": "password123"})
chk("duplicate gives readable error", st == 409 and "already" in j["error"])

app = na.App()
app.keys.save(tok)
app.refresh_account()
chk("account loaded", app.account and app.account["email"] == "t@t.com" and app.account["balance_usd"] == 0)
chk("state says hosted + account", app.state()["hosted"] is True and app.state()["account"]["email"] == "t@t.com")

import anthropic  # noqa: E402
client = anthropic.Anthropic(api_key=tok, base_url=na.SERVER_URL)
try:
    client.messages.create(model="claude-haiku-5-5", max_tokens=50, messages=[{"role": "user", "content": "hi"}])
    chk("no credits is refused", False)
except Exception as e:
    chk("no credits is refused", "credits" in str(e).lower())
    chk("friendly message for no credits", "out of credits" in na.friendly_error(e))
na.server_call("POST", "/admin/grant", None, None)  # (no admin header: must do nothing)
import requests  # noqa: E402
requests.post(na.SERVER_URL + "/admin/grant", json={"email": "t@t.com", "usd": 2}, headers={"X-Admin": "adm"})
r = client.messages.create(model="claude-haiku-5-5", max_tokens=50, messages=[{"role": "user", "content": "hi"}])
chk("SDK call works through the server", r.content[0].text == "ok")
app.refresh_account()
# haiku 2000*0.1 + 1000*0.5 = 700 micro, x1.4 = 980 -> 2 - 0.00098
chk("balance dropped by cost x1.4", abs(app.account["balance_usd"] - (2 - 0.00098)) < 1e-6)
import agent  # noqa: E402
chk("app now shows prices with the markup", abs(agent.COST_MULT - 1.4) < 1e-9)
chk("wrong token is a login error", "log in" in na.friendly_error(Exception("Error code: 401 - Please log in again.")).lower())
chk("legal text is the hosted version", "OpenFSAI's server" in na.legal.DOCS_HOSTED["privacy"])
chk("no provider named in the app screens", all(w not in open(os.path.join(HERE, "ui", "index.html")).read().split("function connectHtml")[0].split("function authHtml")[1].lower() for w in ("anthropic", "claude")))

# ---------- referrals through the app ----------
rapp = srv.create_app(DB_PATH=os.path.join(d, "r.db"), PBKDF2_ITERS=1000, UPSTREAM_FN=fake_up, ANTHROPIC_API_KEY="sk-ant-REAL", ADMIN_TOKEN="adm",
                      REFERRAL_BONUS_USD=0.5, REFERRAL_MIN_USE_USD=0.0005, PUBLIC_URL="https://nous.example")
rhttpd = make_server("127.0.0.1", 0, rapp, threaded=True)
threading.Thread(target=rhttpd.serve_forever, daemon=True).start()
na.SERVER_URL = f"http://127.0.0.1:{rhttpd.server_port}"
ra = na.App()
code, out = na.route(ra, "/api/ref_public", {})
chk("app can read the public referral terms before login", out["referral"]["on"] and out["referral"]["bonus_usd"] == 0.5 and out["referral"]["max"] == 10)
code, out = na.route(ra, "/api/auth", {"mode": "signup", "email": "one@t.com", "password": "password123"})
chk("signup without a code works", out["ok"])
ra.refresh_account()
R = ra.account["referral"]
chk("account carries a code and link", R["on"] and len(R["code"]) == 8 and R["link"] == f"https://nous.example/?ref={R['code']}")
ra.keys.delete()
code, out = na.route(ra, "/api/auth", {"mode": "signup", "email": "two@t.com", "password": "password123", "ref": " " + R["code"].lower() + "! "})
chk("signup with a friend's code (typed sloppily) works", out["ok"])
ra.refresh_account()
tok2 = ra.keys.load()
requests.post(na.SERVER_URL + "/admin/grant", json={"email": "two@t.com", "usd": 1}, headers={"X-Admin": "adm"})
c2 = anthropic.Anthropic(api_key=tok2, base_url=na.SERVER_URL)
c2.messages.create(model="claude-haiku-5-5", max_tokens=50, messages=[{"role": "user", "content": "hi"}])
ra.refresh_account()
chk("the friend got the bonus after first use", ra.account["balance_usd"] > 1.4)
ra.keys.delete()
code, out = na.route(ra, "/api/auth", {"mode": "signup", "email": "three@t.com", "password": "password123", "ref": "NOSUCH99"})
chk("a wrong code gives a readable error", out["ok"] is False and "referral code" in out["error"])
code, out = na.route(ra, "/api/auth", {"mode": "login", "email": "one@t.com", "password": "password123", "ref": "IGNORED1"})
chk("a code is ignored when logging in", out["ok"])
ra.refresh_account()
chk("the sharer got paid", ra.account["balance_usd"] >= 0.5 and ra.account["referral"]["rewarded"] == 1)
print(f"\n{passed} passed, {failed} failed")
raise SystemExit(1 if failed else 0)
