"""Manual check: film strips of the spark's entrances, listening, talking, thinking, and of live typing.
Saves only a plain backdrop this script opens. Usage: python tests/motion_check.py OUTPUT_DIR"""
import os, struct, subprocess, sys, time, zlib
from pathlib import Path
import fakes
from skydive.drivers.win32 import Win32Driver
from skydive.ui.base import NullUI
from skydive.ui.overlay import OverlayUI
W, H, X, Y = 620, 440, int((sys.argv + [""] * 4)[3] or 160), 160; BG = (0x3A, 0x30, 0x23)
BACK = f"import ctypes,tkinter as t\nctypes.windll.shcore.SetProcessDpiAwareness(2)\nr=t.Tk();r.overrideredirect(1);r.geometry('{W}x{H}+{X}+{Y}');r.attributes('-topmost',1);r.configure(bg='#23303a')\ndef gone():\n import os\n (r.after(500,gone) if ctypes.windll.kernel32.WaitForSingleObject(P,0)==258 else r.destroy())\nP=ctypes.windll.kernel32.OpenProcess(0x100000,0,{os.getpid()});gone();r.mainloop()"
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); drv = Win32Driver(NullUI(), 1680); back = subprocess.Popen([sys.executable, "-c", BACK]); time.sleep(2)


def strip(name, box, n, gap, each=lambda i: None, cols=8):
    x, y, w, h = box; shots = []; t0 = time.monotonic()
    for i in range(n):
        each(i); time.sleep(max(0, t0 + i * gap - time.monotonic())); px, _ = drv._grab(X, Y, W, H, (W, H))
        if tuple(px[8 * W * 4 + 32:8 * W * 4 + 35]) != BG: sys.exit("the backdrop is not showing; nothing saved")      # never save anything else
        shots.append([bytes(v for q in range(x, x + w) for v in (px[(r * W + q) * 4 + 2], px[(r * W + q) * 4 + 1], px[(r * W + q) * 4])) for r in range(y, y + h)])
    shots += [[b"\0" * w * 3] * h] * (-n % cols); rows = b"".join(b"\0" + b"".join(s[r] for s in shots[k:k + cols]) for k in range(0, len(shots), cols) for r in range(h))
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d)); tall = len(shots) // cols * h
    (out / f"{name}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w * cols, tall, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 3)) + part(b"IEND", b"")); print(name, f"{time.monotonic() - t0:.1f}s")


ui = OverlayUI(test=True, capturable=True, log=print); ui.start(); send = lambda w, x="": ui._send("test_input", what=w, text=x)
full = lambda name: strip(name, (0, 0, W, H), 1, 0, cols=1)
try:
    send("move", f"{X + 310},{Y + 340},1"); time.sleep(.6); s = ui._ask("snapshot", 2); cx = 310; cy = 292; spark = (cx - 48, cy - 48, 96, 96)
    for _ in range(0 if len(sys.argv) > 2 else 3):
        send("voice", "0"); time.sleep(.05); strip(f"entrance-{ui._ask('snapshot', 2)['shape'][5]:.0f}", spark, 8, .1); send("voice", "-1"); time.sleep(.6)
    if len(sys.argv) < 3: send("voice", "0"); time.sleep(1.5); full("full-voice"); strip("listening", spark, 8, .35); strip("talking", spark, 8, .12, lambda i: send("voice", str((.9, .2, .7, 1, .3, 0, .8, .5)[i]))); ui.status("working"); time.sleep(.8); strip("thinking", spark, 8, .14); send("voice", "-1"); time.sleep(.6)
    if len(sys.argv) < 3: ui.status("idle"); ui.say("Found it. The newest zip is in Downloads, from this morning."); strip("reply", (90, 340, 440, 80), 8, .24, cols=2); full("full-reply")
    if len(sys.argv) < 3: ui.text(agent="A", color="#A8CFE8", label="A", x=X + 60, y=Y + 60, w=60, h=20, text="Click here first, then choose Export."); strip("note", (20, 20, 440, 130), 6, .2, cols=2)
    if len(sys.argv) > 2:
        for i in map(int, sys.argv[2].split(",")): send("buddy", str(i)); ui.say("Found it. The newest zip is in Downloads, from this morning."); time.sleep(.5); strip(f"scene-{i}", (165, 334, 290, 48), 6, .55, cols=3)
finally: ui.close(); back.kill()
