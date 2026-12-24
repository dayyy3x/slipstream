"""Plays every pixel scene on the main screen, large, with its name. Controls nothing. Hide or stop it to end early."""
import ctypes, sys, threading, time
import fakes
from skydive.ui.overlay import OverlayUI
NAMES = ("Stroll,Paper plane,Nap,Notebook,Surfing,Rocket,Fireflies,Juggling,Balloon,Peekaboo,Duck family,Snail,Ghost,Flying saucer,Little train,Fast car,Butterflies,Leaping fish,Whale,Bird,"
         "Growing flower,Hot drink,Robot patrol,Snake game,Terminal rain,Progress bar,Equalizer,Rally,Invaders,Falling blocks,Fireworks,Campfire,Umbrella,Skipping rope,Fishing,Skateboard,Guitar,Weightlifting,First snow,Tiny terminal,"
         "Powering up,Energy beam,The big one lands,Alien fleet,Sword dash,Giant at the edge,Sky duel,Meteor shower,Rocket fist,Smoke vanish").split(",")
order = [int(x) for x in sys.argv[1].split(",")] if len(sys.argv) > 1 else [*range(40, 50), *range(40)]
quit = threading.Event(); ui = OverlayUI(test=True, log=lambda m: None)
ui.on_event = lambda e: quit.set() if e.get("event") in ("stop", "hidden", "pause", "ui_closed") else None
ui.start()
from skydive.drivers.win32 import Win32Driver, set_dpi_aware
set_dpi_aware(); r = Win32Driver._monitors()[0][1].rcWork          # the main monitor
try:
    ui._send("test_input", what="move", text=f"{(r.left + r.right) // 2},{r.top + (r.bottom - r.top) * 3 // 5},1.8"); time.sleep(1)
    for n, i in enumerate(order, 1):
        if quit.is_set() or not ui.alive: break
        ui._send("test_input", what="buddy", text=str(i)); ui.say(f"{n} of {len(order)}: {NAMES[i]}"); print(n, NAMES[i], flush=True); quit.wait(4.5)
finally: ui.close(); print("ended early" if quit.is_set() else "all shown")
