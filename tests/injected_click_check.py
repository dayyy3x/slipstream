"""Real overlay, NOT in test mode: a synthetic click on 'Approve once' must be refused. Takes ~5 seconds."""
import threading, time
from fakes import Config, EventLog
from skydive.drivers.win32 import Win32Driver, user32
from skydive.harness.models import Action
from skydive.harness.policy import Policy
from skydive.ui.overlay import OverlayUI

ui = OverlayUI(); ui.start(); d = Win32Driver(ui); out = []
try:
    t = threading.Thread(target=lambda: out.append(ui.approve("Injected click check", "A synthetic click should not be able to approve this.", "Allow app this session", 5))); t.start()
    time.sleep(1.2)                                   # past the anti-misclick delay
    w = user32.GetSystemMetrics(0)
    spot = next((x, y) for y in range(60, 330, 12) for x in range(w // 2 - 230, w // 2 + 230, 40) if ui.element_at(x, y).get("name") == "Approve once")
    hit = d.describe_point(*spot); print("target", hit.name, "harness_ui", hit.is_harness_ui)
    assert Policy("desktop").evaluate(Action("m", "f", "click"), hit).verdict == "block"      # layer 1: policy
    before = user32.GetForegroundWindow()
    d._move(*spot); time.sleep(.05); d._button("left", True); time.sleep(.04); d._button("left", False)   # layer 2: bypass policy
    time.sleep(.4); assert not out, out
    assert user32.GetForegroundWindow() == before, "the overlay stole focus"
    t.join(); assert out == ["timeout"], out; print("INJECTED CLICK REFUSED")
finally:
    ui.close()
