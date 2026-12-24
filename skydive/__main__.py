"""python -m skydive serve | tryout | demo | run GOAL"""
from __future__ import annotations

import argparse
import json


def main() -> None:
    p = argparse.ArgumentParser(prog="skydive")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="MCP server on stdin/stdout (Claude starts this)")
    sub.add_parser("tryout", help="try the composer, voice, drawings and approvals locally; no Claude, no app control")
    d = sub.add_parser("demo", help="practice form recipe with the live overlay, no model")
    d.add_argument("--headless", action="store_true")
    r = sub.add_parser("run", help="standalone task using the Responses API (needs your key)")
    r.add_argument("goal")
    r.add_argument("--record", help="save proposals for replay (includes any typed text)")
    a = p.parse_args()
    if a.cmd == "serve":
        from .adapters.mcp_server import main as serve
        return serve()

    if a.cmd == "tryout":
        return tryout()
    from .app import ControllerLease, build
    from .harness.config import Config
    from .recipes import run_recipe
    c = Config.from_env()
    if a.cmd == "demo":
        c.surface, c.headless = "practice", a.headless
    lease = ControllerLease()
    lease.acquire()
    h = build(c)
    try:
        if a.cmd == "demo":
            h.start("Fill the practice form")
            print(json.dumps(run_recipe(h, "practice_form", {"name": "Ada Lovelace", "color": "Blue", "submit": "yes"}), indent=1))
            h.finish("main")
        else:
            from .adapters.models import ResponsesModel
            from .harness.runner import run_task
            model = ResponsesModel()
            rec = open(a.record, "w", encoding="utf-8") if a.record else None
            print(json.dumps(run_task(h, model, a.goal, record=rec), indent=1))
    finally:
        h.end()
        h.driver.close()
        lease.release()


def tryout(minutes: float = 5) -> None:
    import queue
    import time
    from .drivers.win32 import set_dpi_aware, user32
    from .ui.overlay import OverlayUI
    set_dpi_aware()
    ui, events = OverlayUI(), queue.Queue()
    ui.on_event = events.put
    ui.start()
    w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
    me = dict(agent="main", color="#A8CFE8", label="Claude")
    try:
        ui.task("main", "Local tryout", me["color"], "act")
        ui.status("working")
        ui.text(**me, x=w * .3, y=h * .4, text="Type in the bar, or click the voice button to talk. Press stop to finish.")
        time.sleep(3)
        print("Approval answer:", ui.approve("Try an approval", "Nothing will happen. Click any button.", "Allow this session", 40))
        end = time.monotonic() + minutes * 60
        while time.monotonic() < end:
            try:
                e = events.get(timeout=1)
            except queue.Empty:
                continue
            if e["event"] in ("stop", "ui_closed"):
                break
            if e["event"] == "user_message":
                print(f"{e['source']}: {e['text']}")
                ui.clear()
                ui.say("You said: " + e["text"])
                ui.draw(**{**me, "text": e["text"][:200]}, shape="circle", points=[[w * .5, h * .5]], radius=130, radius_y=70)
    finally:
        ui.close()


if __name__ == "__main__":
    main()
