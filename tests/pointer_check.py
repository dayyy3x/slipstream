"""Real desktop, practice window only (about 8 seconds): the person's own pointer is where they left it after every step."""
import ctypes, subprocess, sys, threading, time
from ctypes import wintypes
from fakes import Config, EventLog, Harness
from skydive.drivers.win32 import Win32Driver, WinMutex
from skydive.ui.overlay import EXE, OverlayUI

sys.stdout.reconfigure(encoding="utf-8")
ui = OverlayUI(test=True, log=print); ui.approve = lambda t, d, session_label="", **k: (print("asked:", t, "|", session_label), "once" if "screen" in t.lower() else "session" if session_label else "once")[1]
h = Harness(Config(surface="desktop"), Win32Driver(ui), ui, EventLog(), os_mutex=WinMutex("SkydiveHarnessInput")); win = subprocess.Popen([str(EXE), "--practice-window"])
def at(): p = wintypes.POINT(); ctypes.windll.user32.GetCursorPos(ctypes.byref(p)); return p.x, p.y
try:
    h.start("Pointer check")
    for _ in range(40):
        w = next((w for w in h.driver.windows() if w["title"] == "Harness practice window"), None)
        if w: break
        time.sleep(.1)
    r = h.act({"frame_id": h.observe().frame_id, "kind": "focus_window", "window_id": w["window_id"]}); assert r.status == "ok", r.message
    h.driver._move(37, 411); time.sleep(.1); home = at(); obs = h.observe(elements=True)
    print("controls", [(e["name"], e["role"]) for e in obs.capture.elements][:24])
    for role, kind in (("checkbox", "click"), ("button", "click"), ("edit", "click"), ("radiobutton", "click"), ("edit", "scroll")):
        e = next((e for e in obs.capture.elements if e["role"] == role and e["name"] not in ("Close", "Minimize", "Maximize", "Password")), None)
        if not e: print(role, "none here"); continue
        seen, on = set(), [True]
        def spy():
            while on[0]: seen.add(at()); time.sleep(.004)
        s = threading.Thread(target=spy); s.start(); t = time.monotonic()
        r = h.act({"frame_id": obs.frame_id, "kind": kind, "x": e["x"], "y": e["y"], **({"dy": 1} if kind == "scroll" else {})}, elements=True); took = time.monotonic() - t; on[0] = False; s.join()
        print(f"{kind:7} {role:12} {e['name'][:24]:24} {r.status} {r.message or ''} {took:.2f}s  pointer moved: {len(seen) > 1}  back home: {at() == home}")
        assert r.status == "ok" and max(abs(a - b) for a, b in zip(at(), home)) <= 1; obs = r.observation
    print("POINTER CHECK PASSED")
finally:
    h.end(); win.terminate()
