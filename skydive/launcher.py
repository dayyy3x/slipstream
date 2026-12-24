"""Slipstream desktop app: overlay, practice page and Claude.

It always starts on the practice page. The real screen is used only after the user picks it from the menu and
agrees on the consent card, and only until they switch back or close the app. Nothing remembers that choice.
"""
from __future__ import annotations

import ctypes
import queue
import subprocess
import sys
import threading
import time

from .harness.config import Config
from .harness.models import HarnessError

WELCOME = "Hi, I'm Slipstream. Type or talk in the bar below. I only use this practice page unless you let me use your screen."


def real_screen(ui, config):
    from .drivers.win32 import Win32Driver, WinMutex
    return Win32Driver(ui, config.max_edge), WinMutex("SkydiveHarnessInput")


def bring_back() -> bool:
    """Un-hide the copy that is already running."""
    k = ctypes.WinDLL("kernel32")
    k.OpenEventW.restype = ctypes.c_void_p
    e = k.OpenEventW(2, False, "Local\\SlipstreamShow")
    if not e:
        return False
    k.SetEvent(ctypes.c_void_p(e))
    k.CloseHandle(ctypes.c_void_p(e))
    return True


def run(bridge_command=None, headless=False, ui=None, config=None, ready=None, screen=real_screen,
        orders=None, answer=None) -> None:
    from .adapters.bridge import ClaudeBridge
    from .app import MAKE_WAY, ControllerLease, Listener, build
    from .recipes import run_recipe

    c = config or Config.from_env()
    c.surface, c.headless = "practice", headless        # fixed here on purpose; no setting overrides it
    lease = ControllerLease()
    try:
        lease.acquire()
    except HarnessError:
        if bring_back():
            return
        raise HarnessError("busy", "Slipstream is already running, or a Claude chat is using it.\n"
                                   "Look for the bar at the bottom of your screen.")
    h = bridge = way = None
    events: queue.Queue = queue.Queue()
    if orders:                               # opened by the Claude extension: an idle bar also makes way for its other copy
        way = Listener(MAKE_WAY, lambda: bridge and bridge.busy or h and h._inflight or events.put({"event": "menu", "item": "quit"}))
    try:
        if ui is None:
            from .ui.overlay import OverlayUI
            ui = OverlayUI(app=True, reduce_motion=c.reduce_motion, place_file=c.state_dir / "place.txt")
        h = build(c, ui)
        assert h.driver.surface == "practice"
        bridge = ClaudeBridge(h, bridge_command)

        def on_event(ev):
            if ev.get("event") in ("menu", "ui_closed"):
                events.put(ev)
            bridge.on_event(ev)
        ui.on_event = on_event
        h.start("Practice mode")
        show_tasks = lambda: ui.tasks([t for t in h.tasks.unfinished() if t["status"] == "paused"][:5])
        h.tasks.on_change = show_tasks
        show_tasks()
        if not orders:                                  # opened with Claude: only the bar. The practice page opens when it is used
            h.observe(send_image=False)
        ui.status("idle")
        a = h.agents["main"]
        spot = h.driver.to_screen(600, 60)
        if spot:
            ui.text(agent=a.id, color=a.color, label=a.label, x=spot[0], y=spot[1], text=WELCOME, ttl=12)

        def check():
            why = bridge.problem()
            h.log.add("launch", claude_ready=not why)
            if why:
                ui.status("idle", why)
        threading.Thread(target=check, daemon=True).start()
        if orders:
            def follow():                    # opened by the Claude extension: close with it, and make way for its chats
                for word in orders:
                    word = word.strip()
                    if word == b"show":
                        ui.show()
                    busy = bridge.busy or bool(h._inflight)
                    answer("busy" if busy and word == b"release" else "ok")
                    if word == b"release" and not busy:
                        break
                events.put({"event": "menu", "item": "quit"})
            threading.Thread(target=follow, daemon=True).start()
        if ready:
            ready(h, bridge, events)

        switching = threading.Lock()

        def switch():
            if not switching.acquire(blocking=False):
                return
            try:
                if h.driver.surface == "practice":
                    h.switch(*screen(ui, c))
                    ui.status("idle", "Claude can see your screen now. Choose “Go back to practice mode” to end it.")
                else:
                    from .drivers.browser import BrowserDriver
                    h.switch(BrowserDriver(headless))
                    h.observe(send_image=False)
                    ui.status("idle", "Back in practice mode. Claude can’t see your screen.")
            except HarnessError as e:
                ui.status("idle", "Nothing changed. Claude still can’t see your screen." if e.code == "denied" else e.message)
            finally:
                switching.release()

        def demo():
            try:
                bridge.fresh_budget()
                h.driver.show()
                h.finish("main")
                ui.status("working")
                run_recipe(h, "practice_form", {"name": "Ada Lovelace", "color": "Blue", "submit": "yes"})
                ui.status("idle")
                ui.say("That was the practice demo. It ran without Claude.")
                h.finish("main")
            except HarnessError as e:
                if h.control == "running":
                    ui.status("idle", e.message)

        while True:
            ev = events.get()
            item = ev.get("item")
            if ev["event"] == "ui_closed" or item == "quit":
                return
            if item in ("demo", "screen") and bridge.busy:
                ui.status("working", "Claude is working. Stop it first.")
            elif item == "screen":
                if h.control != "running":
                    h.on_ui_event({"event": "resume"})
                threading.Thread(target=switch, daemon=True).start()
            elif item == "forget":
                h.tasks.clear()
            elif item and item.startswith("task:"):
                t = next((t for t in h.tasks.unfinished() if t["id"] == item[5:]), None)
                if t:
                    ui.on_event({"event": "user_message", "source": "menu", "text": f"Continue saved task {t['id']}: {t['title']}"})
            elif item == "demo":
                if h.driver.surface != "practice":
                    ui.status("idle", "The demo runs in practice mode. Go back to it first.")
                else:
                    if h.control != "running":
                        h.on_ui_event({"event": "resume"})
                    threading.Thread(target=demo, daemon=True).start()
            elif item == "signin" and bridge.command:
                # Opens Anthropic's own sign-in in a window the user completes themselves.
                subprocess.Popen([*bridge.command, "auth", "login"], creationflags=subprocess.CREATE_NEW_CONSOLE)
                ui.status("idle", "Finish signing in, then send your message again.")
    finally:
        if way:
            way.close()
        if bridge:
            bridge.close()
        if h:
            h.end()
            h.driver.close()
        elif ui:
            ui.close()
        lease.release()


def main() -> None:
    if "--proxy" in sys.argv[1:]:
        from .adapters.bridge import proxy
        return proxy()
    try:
        if "--companion" in sys.argv[1:]:
            run(orders=sys.stdin.buffer, answer=lambda s: print(s, flush=True))
        else:
            run()
    except HarnessError as e:
        print(e.message, file=sys.stderr)
        sys.exit(3 if e.code == "busy" else 1)
