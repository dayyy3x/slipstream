"""Real mouse and keyboard, on the harness's own practice window only (about 10 seconds).
Touching the mouse during the run pauses it, which is the takeover feature working.
Usage: python tests/desktop_smoke.py [still.jpg]"""
import subprocess, sys, time
from pathlib import Path
from fakes import Config, EventLog, Harness
from skydive.drivers.win32 import Win32Driver, WinMutex
from skydive.recipes import run_recipe
from skydive.ui.overlay import EXE, OverlayUI

sys.stdout.reconfigure(encoding="utf-8")
still = sys.argv[1] if len(sys.argv) > 1 else None
ui = OverlayUI(test=True, capturable=bool(still), log=print)
asked = []
def approve(title, detail, session_label="", **kw):
    asked.append(detail); return "session" if session_label else "once"
ui.approve = approve
h = Harness(Config(surface="desktop", settle=.25), Win32Driver(ui), ui, EventLog(), os_mutex=WinMutex("SkydiveHarnessInput"))
win = subprocess.Popen([str(EXE), "--practice-window"])
try:
    h.start("Desktop smoke test")
    for _ in range(40):
        w = next((w for w in h.driver.windows() if w["title"] == "Harness practice window"), None)
        if w: break
        time.sleep(.1)
    f = h.observe().frame_id
    r = h.act({"frame_id": f, "kind": "focus_window", "window_id": w["window_id"]}); print("focus", r.status, r.message)
    assert r.status == "ok" and r.observation.capture.window_id == w["window_id"]
    out = run_recipe(h, "practice_form", {"name": "Ada Löve 🎛", "color": "Blue", "submit": "yes"}); print(out)
    obs = h.observe(elements=True); lv = next(e for e in obs.capture.elements if e["name"] == "Level" and e["role"] == "slider")
    r = h.act({"frame_id": obs.frame_id, "kind": "drag", "x": lv["x"] - lv["w"] // 2 * obs.capture.width // 1680 + 5, "y": lv["y"], "x2": lv["x"], "y2": lv["y"]}, elements=True)
    level = next(e for e in r.observation.capture.elements if e["name"] == "Level" and e["role"] == "slider")["value"]; print("drag", r.status, r.message, level)
    assert r.status == "ok" and 40 < float(level) < 60
    pw = next(e for e in r.observation.capture.elements if e["name"] == "Password" and e["role"] == "edit"); assert "value" not in pw
    r = h.act({"frame_id": r.observation.frame_id, "kind": "click", "x": pw["x"], "y": pw["y"]})
    r = h.act({"frame_id": r.observation.frame_id, "kind": "type_text", "text": "x"}); print("password:", r.status, r.message); assert r.error == "blocked"
    if still: Path(still).write_bytes(h.observe().capture.image)
    print("approvals:", *asked, sep="\n  "); print("DESKTOP SMOKE PASSED")
finally:
    h.end(); win.terminate()
