"""Deterministic in-memory form used by CI. Records every input event."""
from __future__ import annotations

import json

from ..harness.models import Action, Capture, HarnessError, Target
from .base import Driver

FIELDS = {
    "Full name": (20, 20, 200, 30, "edit"),
    "Color": (20, 70, 200, 30, "combobox"),
    "Password": (20, 120, 200, 30, "edit"),
    "Submit": (20, 170, 100, 30, "button"),
}


class MockDriver(Driver):
    surface = "practice"

    def __init__(self, app="127.0.0.1", surface="practice"):
        self.app, self.surface = app, surface
        self.values = {"Full name": "", "Color": "", "Password": ""}
        self.focus = ""
        self.window = "w1"
        self.version = 0             # bump to simulate the page changing
        self.log: list = []
        self.held: set = set()
        self.hook = lambda phase: None    # tests inject failures or human input here
        self.submitted = False
        self.title, self.names, self.pasted, self.drop = "Practice", [], [], None

    def _state(self):
        return json.dumps([self.values, self.focus, self.window, self.version, self.submitted]).encode()

    def capture(self, elements=False, region=None, display=0):
        els = [{"name": n, "role": r, "x": x + w // 2, "y": y + h // 2, "w": w, "h": h, "value": self.values.get(n, "")}
               for n, (x, y, w, h, r) in FIELDS.items()] if elements else []
        l, t, wd, ht = region or (0, 0, 400, 300)
        els = [{**e, "x": e["x"] - l, "y": e["y"] - t} for e in els if l <= e["x"] < l + wd and t <= e["y"] < t + ht]
        return Capture(self._state(), "image/png", int(wd), int(ht), l, t, 1, 1, 96, "mock", self.window,
                       "Practice", self.app, (self.version, self.window), els)

    def arrange(self, window_ids, display=0):
        self.log.append(("arrange", tuple(window_ids), display))
        return [{"window_id": i, "title": self.title, "moved": True, "fits": True, "at": [0, 0, 1, 1]} for i in window_ids]

    def put_back(self): self.log.append(("put_back",)); return 1

    def capture_window(self, window_id, elements=False, region=None):
        if window_id != self.window:
            raise HarnessError("wrong_target", "That window no longer exists.")
        cap = self.capture(elements, region)
        cap.background = True
        return cap

    def describe_in(self, window_id, x, y): return self._target(self._hit(x, y))

    def perform_in(self, a, p, target, abort):
        self.log.append(("background", a.agent_id, a.kind))
        self.hook("begin")
        self._check(abort)
        if a.kind == "fill":
            self.values[target.name] = a.text if a.replace else self.values.get(target.name, "") + a.text
        self.submitted = self.submitted or target.name == "Submit"
        return ""

    def unchanged_at(self, cap, x, y):
        return cap.snapshot == (self.version, self.window)

    def _hit(self, x, y):
        for n, (fx, fy, w, h, r) in FIELDS.items():
            if fx <= x < fx + w and fy <= y < fy + h:
                return n
        return ""

    def _target(self, n):
        return Target(self.app, self.window, self.title, n, FIELDS[n][4] if n else "",
                      n == "Password", False, self.values.get(n))

    def describe_point(self, x, y): return self.drop if self.drop and x > 300 else self._target(self._hit(x, y))
    def find(self, window_id, name): return super().find(window_id, name) or [{"name": n, "role": r, "cx": x + w / 2, "cy": y + h / 2, "w": w, "h": h} for n, (x, y, w, h, r) in FIELDS.items()]
    def buttons(self, window_id): return self.names
    def differs(self, a, b): return a.image != b.image
    def paste_image(self, image, mime, abort): self.pasted.append(image)
    def describe_focus(self): return self._target(self.focus)
    def describe_window(self, window_id): return Target(self.app, window_id, "Practice")
    def to_screen(self, x, y): return x, y

    def _check(self, abort):
        r = abort()
        if r:
            raise HarnessError("interrupted", r)

    def perform(self, a: Action, p1, p2, abort, progress):
        self.log.append(("begin", a.agent_id, a.kind))
        self.hook("begin")
        self._check(abort)
        if a.kind == "click":
            n = self._hit(*p1)
            self.focus = n if n != "Submit" else self.focus
            self.submitted = self.submitted or n == "Submit"
        elif a.kind == "drag":
            self.held.add("left")
            for i in range(1, 6):
                self.hook("drag")
                self._check(abort)
                progress(p1[0] + (p2[0] - p1[0]) * i / 5, p1[1] + (p2[1] - p1[1]) * i / 5)
            self.held.discard("left")
        elif a.kind == "press_keys" and a.keys == "ctrl+a":
            self.values[self.focus] = ""          # select all: the next key replaces it
        elif a.kind == "type_text":
            for ch in a.text:
                self.hook("type")
                self._check(abort)
                self.values[self.focus] = self.values.get(self.focus, "") + ch
        self.log.append(("end", a.agent_id, a.kind))

    def release_all(self):
        self.held.clear()
