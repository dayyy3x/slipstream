"""UI contract. NullUI denies every approval, so a missing UI fails closed."""
from __future__ import annotations

from pathlib import Path

def read_sound(folder) -> str:
    try:
        name = (Path(folder) / "sound.txt").read_text(encoding="utf-8").strip()
    except OSError:
        name = ""
    return name if name in ("warm", "glass", "wood", "off") else "warm"


class NullUI:
    alive = False
    has_controls = False

    def __init__(self):
        self.on_event = lambda ev: None

    def start(self): pass
    def close(self): pass
    def cursor(self, agent, color, label, x, y, state="active", wait=True, glide=False): pass
    def ripple(self, agent): pass
    def text(self, **kw) -> dict: return {}
    def draw(self, **kw) -> dict: return {}
    def clear(self, agent=None, mark=""): pass
    def show(self): pass                    # bring a hidden bar back
    def usage(self, text): pass          # None hides it
    def surface(self, mode): pass           # practice | desktop | view
    def buttons(self, window): return None
    def tasks(self, items): pass            # unfinished tasks for the menu
    def remove(self, agent): pass
    def say(self, text, stay=False): pass     # stay: until the person says something
    def peel(self, agent, color, label, box, image, asked=False, ready=False): pass      # a close-up of part of the screen
    def box(self, agent, color="", label="", area=None): pass  # an area being adjusted; no area takes it away
    def over(self, x, y): pass              # the bar moves to the display at this point
    def heard(self): pass                   # a message has arrived
    def snap(self): pass                    # a picture was taken
    def task(self, agent, label, color, status, name=""): pass
    def status(self, mode, hint=""): pass
    def approve(self, title, detail, session_label="", timeout=50, cancelled=lambda: False, yes="") -> str:
        return "deny"
    def element_at(self, x, y) -> dict: return {}
    def focused(self) -> dict: return {}
    def elements(self, window=0) -> list: return []
    def named(self, window, name) -> list: return []                            # controls with exactly this name
    def element_in(self, window, x, y) -> dict: return {}
    def doing(self, text): pass                                                 # what Claude is about to do, in its own few words
    def act_in(self, window, kind, x, y, name, role, **kw): return None      # None: no answer, outcome unknown
