"""Runs the desktop app visibly with a screenshot-visible overlay, plays the menu demo, saves stills, quits (~20 s).
Usage: python tests/app_visual_check.py OUTPUT_DIR"""
import sys, threading, time
from pathlib import Path
from fakes import NullUI
from skydive import launcher
from skydive.drivers.win32 import Win32Driver
from skydive.ui.overlay import OverlayUI
out = Path(sys.argv[1]); out.mkdir(parents=True, exist_ok=True)
ui = OverlayUI(test=True, capturable=True, app=True, log=print)
def ready(h, b, q):
    def go():
        try:
            d = Win32Driver(NullUI(), 1680); shot = lambda n: (out / f"{n}.jpg").write_bytes(d.capture().image)
            time.sleep(1.6); shot("welcome"); time.sleep(3); shot("signin")
            ui._send("test_input", what="menu:demo"); time.sleep(2.2); shot("demo"); time.sleep(6); shot("done")
        finally: ui._send("test_input", what="menu:quit")
    threading.Thread(target=go).start()
launcher.run(ui=ui, ready=ready); print("quit cleanly")
