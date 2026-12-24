"""Real windows, made by this script: an off-limits one must be black in the picture, except where another window is in front. ~4 seconds."""
import subprocess, sys, time
import fakes
from skydive.drivers.win32 import Win32Driver
from skydive.harness.policy import OffLimits
from skydive.ui.base import NullUI
APP = "import tkinter as t\nr=t.Tk();r.title('Cover check bank');r.configure(bg='#ff0000');r.geometry('500x320+100+100');r.attributes('-topmost',1)\nw=t.Toplevel(r);w.title('Cover check front');w.configure(bg='#00ff00');w.geometry('200x160+200+180');w.attributes('-topmost',1);r.after(400,w.lift)\nr.after(15000,r.destroy);r.mainloop()"
p = subprocess.Popen([sys.executable, "-c", APP]); d = Win32Driver(NullUI())
try:
    for _ in range(60):
        mine = {x["title"]: int(x["window_id"]) for x in d.windows() if x["title"].startswith("Cover check")}; time.sleep(.1)
        if len(mine) == 2: break
    time.sleep(1); bank, front = d._frame(mine["Cover check bank"]), d._frame(mine["Cover check front"])
    def look(x, y):
        c = d.capture(display=1); px, left, top, w, _ = c.snapshot; o = ((y - top) * w + x - left) * 4; return px[o + 2], px[o + 1], px[o]
    inside, over = (bank[0] + 40, bank[3] - 40), ((front[0] + front[2]) // 2, front[3] - 40)
    print("before", look(*inside), look(*over)); assert look(*inside) == (255, 0, 0) and look(*over) == (0, 255, 0)
    d.off_limits = OffLimits("cover check bank").hit; print("after", look(*inside), look(*over)); assert look(*inside) == (0, 0, 0) and look(*over) == (0, 255, 0)
    print("OFF-LIMITS COVER OK")
finally: p.kill()
