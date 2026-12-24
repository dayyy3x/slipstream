"""Manual check: plays the overlay animations and saves stills. Never moves the mouse.
Usage: python tests/visual_check.py OUTPUT_DIR"""
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skydive.drivers.win32 import Win32Driver
from skydive.ui.base import NullUI
from skydive.ui.overlay import OverlayUI

out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
drv = Win32Driver(NullUI(), 1680)
shot = lambda n: (out / f"{n}.jpg").write_bytes(drv.capture().image)
ui = OverlayUI(test=True, capturable=True, log=print); ui.start(); print(ui.info)
C, D = "#A8CFE8", "#C4C5DF"
ui.task("main", "Match the current interaction", C, "act"); ui.status("working")
ui.cursor("main", C, "Claude", 500, 700)
ui._ask("stats", 2)
t = ui.text(agent="main", color=C, label="Claude", x=300, y=300, w=200, h=30, text="On-screen text appears a character at a time, and the card stretches to fit it."); print("text", t)
for i in range(3): time.sleep(.55); shot(f"text{i}")
time.sleep(1)
print("arrow", ui.draw(agent="main", color=C, label="Claude", shape="arrow", points=[[420, 480], [900, 620]], text="Look here"))
for i in range(2): time.sleep(.5); shot(f"arrow{i}")
ui.cursor("b", D, "Researcher", 1300, 500); ui.task("b", "Second agent", D, "queued", "Researcher")
print("circle", ui.draw(agent="b", color=D, label="Researcher", shape="circle", points=[[1250, 700]], radius=110, radius_y=60))
time.sleep(.6); shot("circle0"); ui.say("Captions show what is being said.", ); time.sleep(1); shot("circle1")
print(ui._ask("stats", 2)); time.sleep(2.5); print("idle", ui._ask("stats", 2))
ui._pending[999] = __import__("queue").Queue(); ui._send("approve", id=999, title="Approve this action?", detail="Claude: click on 'Send' in outlook. 'Send' looks consequential.", session="Allow outlook this session")
time.sleep(.6); shot("approve"); ui._send("approve_cancel"); ui.clear(); time.sleep(.6)
ui.usage("15% of your weekly Claude limit used"); ui._send("test_input", what="menu"); time.sleep(.5); shot("menu"); ui._send("test_input", what="move", text="1300,260,1.5"); time.sleep(.4); ui._send("test_input", what="hover", text="1"); time.sleep(.4); shot("moved"); ui._send("test_input", what="reset"); ui._send("test_input", what="hover", text="1"); time.sleep(.4)
for i, v in enumerate((0, .3, .7, 1)): ui._send("test_input", what="voice", text=str(v)); time.sleep(.12)
shot("voice"); print("voice", ui._ask("snapshot", 2)); ui._send("test_input", what="voice", text="-1")
for m in ("paused", "stopped", "budget"): ui.status(m); time.sleep(.5); shot(m); print(m, ui._ask("snapshot", 2)["phase"])
ui.close()
