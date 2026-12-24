"""Manual check: the look over a small test window. Saves only that window's area. Never moves the mouse.
Usage: python tests/theme_check.py OUTPUT_DIR"""
import struct, subprocess, sys, threading, time, zlib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skydive.drivers.win32 import Win32Driver
from skydive.ui.base import NullUI
from skydive.ui.overlay import OverlayUI
W, H, X, Y = 760, 620, 120, 120
BACK = f"""import ctypes, tkinter as t
ctypes.windll.shcore.SetProcessDpiAwareness(2)
r = t.Tk(); r.overrideredirect(1); r.geometry('{W}x{H}+{X}+{Y}'); r.attributes('-topmost', 1); c = t.Canvas(r, bg='#23303a', highlightthickness=0); c.pack(fill='both', expand=1)
for i in range(0, {H}, 26): c.create_text(8, i, anchor='nw', text='Sample text behind the bar 0123456789 ' * 3, fill=('#ffffff', '#e0a040', '#60c0ff')[i // 26 % 3], font=('Segoe UI', 13))
c.create_rectangle(400, 0, {W}, {H}, fill='#f7f7f7', outline=''); c.create_text(420, 60, anchor='nw', text='Light side', fill='#222', font=('Segoe UI', 20)); r.after(90000, r.destroy); r.mainloop()"""


def save(name):
    snap = drv.capture().snapshot; px, w = snap[0], snap[3]
    at = lambda x, y: tuple(px[(y * w + x) * 4:(y * w + x) * 4 + 3])
    if at(X + 2, Y + 2) != (0x3A, 0x30, 0x23) or at(X + W - 3, Y + H - 3) != (0xF7, 0xF7, 0xF7): sys.exit("the test window is not showing; nothing saved")      # never save anything else
    rows = b"".join(b"\0" + bytes(v for x in range(X, X + W) for v in (px[(y * w + x) * 4 + 2], px[(y * w + x) * 4 + 1], px[(y * w + x) * 4])) for y in range(Y, Y + H))
    part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))
    (out / f"{name}.png").write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 3)) + part(b"IEND", b""))


out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True); drv = Win32Driver(NullUI(), 1680); back = subprocess.Popen([sys.executable, "-c", BACK]); time.sleep(3)
ui = OverlayUI(test=True, capturable=True, log=print); ui.start(); send = lambda w, x="": ui._send("test_input", what=w, text=x)
try:
    send("move", f"{X + 380},{Y + 560},1"); time.sleep(.6)
    for name in ("claude",):
        ui.status("working"); ui.usage("15% of your weekly Claude limit used"); ui.task("main", "Demo", "#A8CFE8", "act")
        for i, (color, who) in enumerate((("#A8CFE8", "A"), ("#C4C5DF", "B"), ("#BED9CB", "C"), ("#E6CCA4", "D"), ("#E9B8B5", "E"), ("#C9D3A8", "F"))): ui.cursor(who, color, who, X + 40 + i * 115, Y + 40, "act" if i == 0 else "waiting")
        ui.text(agent="A", color="#A8CFE8", label="A", x=X + 60, y=Y + 150, w=60, h=20, text="I'll check these details.")
        t = threading.Thread(target=lambda: ui.approve("Send this message?", "Claude: click Send in Mail.", "Allow Mail this session", 6)); t.start(); time.sleep(2); save(name + "-text"); send("deny"); t.join()
        for v in (0, .4, .8, 1): send("voice", str(v)); time.sleep(.15)
        time.sleep(.3); save(name + "-voice"); send("voice", "-1"); time.sleep(.5); send("menu"); time.sleep(.4); save(name + "-menu"); print(name, ui._ask("snapshot", 2)["frost"]); ui.clear(); send("move", f"{X + 380},{Y + 560},1"); time.sleep(.4)
finally: ui.close(); back.kill()
