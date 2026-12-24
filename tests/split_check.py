"""Real windows, all made by this script: tile them on every monitor, then put them back. Takes ~8 seconds."""
import subprocess, sys, time
import fakes
from skydive.drivers.win32 import Win32Driver, user32
from skydive.ui.base import NullUI
APP = "import tkinter as t\nr=t.Tk();r.title('Split check 0');r.geometry('500x300+80+80')\nfor i in (1,2):\n w=t.Toplevel(r);w.title(f'Split check {i}');w.geometry(f'420x260+{120*i}+{90*i}')\nr.after(25000,r.destroy);r.mainloop()"
p = subprocess.Popen([sys.executable, "-c", APP]); d = Win32Driver(NullUI())
try:
    for _ in range(60):
        mine = sorted((x for x in d.windows() if x["title"].startswith("Split check")), key=lambda x: x["title"]); time.sleep(.1)
        if len(mine) == 3: break
    ids = [x["window_id"] for x in mine]; assert len(ids) == 3, mine; time.sleep(.3)
    was = [d._frame(int(i)) for i in ids]; user32.ShowWindow(int(ids[2]), 7); front = user32.GetForegroundWindow()
    for s in d.displays():
        out = d.arrange(ids, s["display"]); print(s["display"], s["width"], "x", s["height"], [(o["fits"], o["at"]) for o in out]); assert all(o["moved"] and o["fits"] for o in out), out
        a = d._monitors()[s["display"] - 1][1].rcMonitor; assert all(a.left <= o["at"][0] < a.right and a.top <= o["at"][1] < a.bottom for o in out)
        c = d.capture_window(ids[1]); assert c.width > 100
    print("focus kept:", user32.GetForegroundWindow() == front); assert d.put_back() == 3; time.sleep(.4)
    assert user32.IsIconic(int(ids[2])) and [d._frame(int(i)) for i in ids[:2]] == was[:2], "not restored"; print("SPLIT VIEW OK")
finally: p.kill()
