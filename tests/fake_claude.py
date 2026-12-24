"""Stand-in for `claude -p` with stream-json. Uses the MCP config it is given, like the real client."""
import json, os, queue, random, re, sys, threading, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if sys.argv[1:3] == ["auth", "status"]:
    print(json.dumps({"loggedIn": os.environ.get("FAKE_SIGNED_IN") == "1"})); sys.exit()
from mcp_client import Client
arg = lambda n: sys.argv[sys.argv.index(n) + 1]
assert arg("--tools") == "" and arg("--allowedTools") == "mcp__skydive" and "--strict-mcp-config" in sys.argv
cfg = json.loads(arg("--mcp-config"))["mcpServers"]["skydive"]
c = Client([cfg["command"], *cfg["args"]], {k: re.sub(r"\$\{(\w+)\}", lambda m: os.environ[m[1]], v) for k, v in cfg["env"].items()})
c.init(); tools = [t["name"] for t in c.rpc("tools/list")["result"]["tools"]]
out = lambda m: print(json.dumps(m), flush=True)
out({"type": "system", "subtype": "init", "mcp_servers": [{"name": "skydive", "status": "connected"}], "tools": tools})
q = queue.Queue(); stopped = threading.Event()
def read():
    for line in sys.stdin:
        m = json.loads(line)
        if m["type"] == "control_request": stopped.set()
        else: q.put(m["message"]["content"][0]["text"])
    q.put(None)
threading.Thread(target=read, daemon=True).start()
while (text := q.get()) is not None:
    stopped.clear(); reply, err = "plain answer", False
    if text.startswith("name "):
        f = c.call("observe")[0]["observation"]
        f = c.call("act", kind="click", frame_id=f["frame_id"], x=100, y=30)[0]["observation"]
        c.call("act", kind="type_text", frame_id=f["frame_id"], text=text[5:]); c.call("say", text="Typed it.")
    elif text == "listen":
        while not (m := c.call("status")[0].get("user_messages")): time.sleep(.05)
        reply = "heard " + m[0]["text"]
    elif text.startswith("split "):               # lead: delegate, wait, report what came back
        first = c.call("delegate", workers=json.loads(text[6:]))[0]; heard = []; s = first
        while first["status"] == "ok" and not s.get("all_finished"):
            s = c.call("wait_for_workers", seconds=20)[0]; heard += [m["text"] for m in s.pop("user_messages", [])]
            if s["control"] == "stopped": break
        s["heard"] = heard; reply = f"counts {s.get('counts')}"
        open(os.environ["FAKE_OUT"], "w").write(json.dumps(s))
    elif text.startswith("fill|"):                # worker: fill one field several times, verifying each
        _, field, *values = text.split("|"); refused = 0
        for v in values:
            for _ in range(60):
                els = c.call("observe", include_elements=True)[0]
                f, e = els["observation"], next(e for e in els["observation"]["elements"] if e["name"] == field)
                time.sleep(random.uniform(0, .2))                     # thinking
                r = c.call("act", kind="fill", frame_id=f["frame_id"], x=e["x"], y=e["y"], text=v, replace=e["role"] != "combobox")[0]
                if r["status"] == "ok" and r["focused"].get("value") == v: break
                refused += 1
            else: err = True
        reply = f"Filled {field} with {values[-1]}; refused {refused}"
    elif text.startswith("queue|"):
        for t in text.split("|")[1:]: c.call("tasks", op="add", text=t)
    elif m := re.search(r"task (t\d+): (finish|leave|slow)", text):
        if m[2] == "finish": c.call("tasks", op="done", task_id=m[1])
        elif m[2] == "slow": stopped.wait(20); reply, err = "interrupted", True
    elif text == "drag":
        f = c.call("observe")[0]["observation"]; c.call("act", kind="drag", frame_id=f["frame_id"], x=10, y=10, x2=300, y2=250)
    elif text == "escape":                        # worker tries to exceed its role
        got = [c.call("observe", agent_id="main")[0]["error"]]
        got += [c.rpc("tools/call", {"name": "skydive_" + n, "arguments": {}})["error"]["code"] for n in ("delegate", "say", "session_end", "wait_for_user")]
        reply = json.dumps(got)
    elif text == "long": stopped.wait(20); reply, err = "interrupted", True
    elif text == "stubborn": time.sleep(20)
    elif text == "crash": os._exit(7)
    elif text == "expired": reply, err = "Failed to authenticate: this login reached its time limit", True
    elif text == "tools": reply = " ".join(tools)
    out({"type": "result", "is_error": err, "result": reply, "total_cost_usd": 0})
c.close()
