"""Client for the native overlay helper.

IPC is the helper's own stdin/stdout. Those anonymous pipes exist only between
these two processes, so there is no port or named endpoint for others to reach.
"""
from __future__ import annotations

import base64
import itertools
import json
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

from ..harness.models import HarnessError
from .base import NullUI, read_sound

EXE = Path(__file__).resolve().parent / "bin" / "SkydiveUi.exe"
CHARACTERS = Path(__file__).resolve().parent / "characters"          # twenty scenes that come with Slipstream


class OverlayUI(NullUI):
    has_controls = True

    def __init__(self, test: bool = False, capturable: bool = False, app: bool = False, reduce_motion: bool = False,
                 place_file=None, speech=None, log=lambda m: None):
        super().__init__()
        self.place_file = place_file        # remembers where the user put the bar
        self.speech = speech or (place_file.parent / "speech" if place_file else None)     # the more accurate recognizer, if it is there
        self.log = log
        self._flags = (["--test"] if test else []) + (["--capturable"] if capturable else []) + (["--app"] if app else []) + (["--reduce-motion"] if reduce_motion else [])
        self._proc = None
        self.pid = -1
        self.info: dict = {}
        self._ids = itertools.count(1)
        self._pending: dict[int, queue.Queue] = {}
        self._write = threading.Lock()
        self._ready = threading.Event()
        self._events: queue.Queue = queue.Queue()

    @property
    def alive(self) -> bool:
        return self._proc is not None and self._proc.poll() is None and self._ready.is_set()

    def start(self) -> None:
        if self.alive:
            return
        if not EXE.exists():
            raise HarnessError("no_overlay", f"Overlay not built. Run {EXE.parent.parent / 'native' / 'build.ps1'}")
        self._ready.clear()
        self._proc = subprocess.Popen([str(EXE), *self._flags, *self._place(), "--sound", read_sound(self.place_file.parent) if self.place_file else "warm", *(["--characters", str(self.place_file.parent / "characters"), "--mark", str(self.place_file.parent / "mark.txt")] if self.place_file else []), *([] if "--test" in self._flags else ["--bundled-characters", str(CHARACTERS)]), *(["--speech", str(self.speech)] if self.speech else [])], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._read, args=(self._proc,), daemon=True).start()
        threading.Thread(target=self._pump, args=(self._events,), daemon=True).start()
        if not self._ready.wait(15):
            self.close()
            raise HarnessError("no_overlay", "The overlay did not start.")

    def _place(self) -> list:
        try:
            at = self.place_file.read_text(encoding="utf-8").strip() if self.place_file else ""
        except (OSError, UnicodeDecodeError):
            at = ""
        return ["--place", at] if re.fullmatch(r"-?[0-9]{1,5},-?[0-9]{1,5},[0-9.]{1,6},[01]", at) else []

    def close(self) -> None:
        p, self._proc = self._proc, None
        self._ready.clear()
        self.pid = -1
        self._events.put(None)
        self._events = queue.Queue()
        if p:
            try:
                p.stdin.close()             # the helper exits when its pipe closes
            except OSError:
                pass
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                p.kill()

    def _read(self, proc) -> None:
        for raw in proc.stdout:
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            if "id" in m:
                q = self._pending.pop(m["id"], None)
                if q:
                    q.put(m.get("result"))
            elif m.get("event") == "ready":
                self.info, self.pid = m, m["pid"]
                self._ready.set()
            elif m.get("event") == "log":
                self.log(m.get("message", ""))
            elif m.get("event") == "place":
                if self.place_file:
                    try:
                        self.place_file.parent.mkdir(parents=True, exist_ok=True)
                        self.place_file.write_text(m.get("at", ""), encoding="utf-8")
                    except OSError as e:
                        self.log(f"place not saved: {e}")
            elif m.get("event") == "sound":
                if self.place_file and m.get("name") in ("warm", "glass", "wood", "off"):
                    try:
                        self.place_file.parent.mkdir(parents=True, exist_ok=True)
                        (self.place_file.parent / "sound.txt").write_text(m["name"], encoding="utf-8")
                    except OSError as e:
                        self.log(f"sound choice not saved: {e}")
            else:
                self._events.put(m)
        proc.stdout.close()
        for q in list(self._pending.values()):
            q.put(None)
        self._pending.clear()
        if self._proc is proc:              # died on its own, not through close()
            self._events.put({"event": "ui_closed"})

    def _pump(self, events) -> None:
        while (m := events.get()) is not None:
            try:
                self.on_event(m)
            except Exception as e:
                self.log(f"event handler: {e}")

    def _send(self, cmd: str, **kw) -> None:
        p = self._proc
        if not p:
            return
        try:
            with self._write:
                p.stdin.write((json.dumps({"cmd": cmd, **kw}) + "\n").encode())
                p.stdin.flush()
        except (OSError, ValueError):
            pass

    def _ask(self, cmd: str, timeout: float, **kw):
        if not self.alive:
            return None
        i = next(self._ids)
        q = self._pending[i] = queue.Queue(1)
        self._send(cmd, id=i, **kw)
        try:
            return q.get(timeout=timeout)
        except queue.Empty:
            self._pending.pop(i, None)
            return None

    # --------------------------------------------------------------- drawing
    def cursor(self, agent, color, label, x, y, state="active", wait=True, glide=False):
        kw = dict(agent=agent, color=color, label=label, state=state, glide=wait or glide)
        if x is not None:
            kw.update(x=x, y=y)
        if wait and x is not None:
            self._ask("cursor", 1.5, **kw)
        else:
            self._send("cursor", **kw)

    def doing(self, text): self._send("doing", text=text)
    def ripple(self, agent): self._send("ripple", agent=agent)
    def text(self, **kw):
        s = self._ask("text", 3, **kw) or 0
        return {"seconds": round(max(0, s), 2), "placed": s >= 0}
    def draw(self, **kw): return {"seconds": round(self._ask("draw", 3, **kw) or 0, 2)}
    def clear(self, agent=None, mark=""): self._send("clear", agent=agent or "", mark=mark)
    def show(self): self._send("show")
    def usage(self, text): self._send("usage", text=text or "")
    def surface(self, mode): self._send("surface", mode=mode)
    def buttons(self, window): return self._ask("buttons", 3, window=int(window or 0))
    def remove(self, agent): self._send("remove", agent=agent)
    def over(self, x, y): self._send("over", x=x, y=y)
    def snap(self): self._send("snap")
    def heard(self): self._send("heard")
    def box(self, agent, color="", label="", area=None):
        self._send("box", agent=agent, color=color, label=label, **(dict(zip("xywh", area)) if area else {}))
    def peel(self, agent, color, label, box, image, asked=False, ready=False):
        self._send("peel", agent=agent, color=color, label=label, x=box[0], y=box[1], w=box[2], h=box[3], asked=asked, ready=ready, image=base64.b64encode(image).decode())
    def say(self, text, stay=False): self._send("say", text=text, stay=stay)          # on-screen text only, never a voice
    def tasks(self, items): self._send("tasks", items=[{"id": t["id"], "title": t["title"]} for t in items])
    def task(self, agent, label, color, status, name=""):
        self._send("task", agent=agent, label=label, color=color, status=status, name=name or agent)
    def status(self, mode, hint=""): self._send("status", mode=mode, hint=hint)

    # -------------------------------------------------------------- questions
    def approve(self, title, detail, session_label="", timeout=50, cancelled=lambda: False, yes="") -> str:
        if not self.alive:
            return "deny"
        i = next(self._ids)
        q = self._pending[i] = queue.Queue(1)
        self._send("approve", id=i, title=title, detail=detail, session=session_label, yes=yes or "Approve once")
        end = time.monotonic() + timeout
        while True:
            try:
                return q.get(timeout=0.1) or "deny"
            except queue.Empty:
                if not self.alive:
                    return "deny"
                if cancelled() or time.monotonic() > end:
                    why = "stale" if cancelled() else "timeout"
                    self._pending.pop(i, None)
                    self._send("approve_cancel", answer=why)
                    return why

    def element_at(self, x, y): return self._ask("element", 1.5, x=x, y=y) or {}
    def focused(self): return self._ask("focused", 1.5) or {}
    def elements(self, window=0): return self._ask("elements", 3, window=int(window or 0)) or []
    def named(self, window, name): return self._ask("named", 3, window=int(window or 0), name=name) or []
    def element_in(self, window, x, y): return self._ask("element_in", 3, window=int(window), x=x, y=y) or {}
    def act_in(self, window, kind, x, y, name, role, **kw):
        return self._ask("act_in", 6, window=int(window), kind=kind, x=x, y=y, name=name, role=role, **kw)
