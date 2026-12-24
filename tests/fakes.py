import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skydive.drivers.mock import MockDriver
from skydive.harness.budget import Budget
from skydive.harness.config import Config
from skydive.harness.core import Harness
from skydive.harness.events import EventLog
from skydive.ui.base import NullUI


class FakeUI(NullUI):
    """Records drawing and answers approvals from a script."""
    alive = True
    pid = -5

    def __init__(self, answers=()):
        super().__init__()
        self.answers, self.asked, self.calls = list(answers), [], []

    def approve(self, title, detail, session_label="", timeout=50, cancelled=lambda: False, yes=""):
        self.asked.append((title, detail, session_label))
        a = self.answers.pop(0) if self.answers else "deny"
        return a() if callable(a) else a

    def cursor(self, agent, color, label, x, y, state="active", wait=True, glide=False):
        self.calls.append(("cursor", agent, color, label, x, y, state))

    def peel(self, agent, color, label, box, image, asked=False, ready=False): self.calls.append(("peel", [round(v) for v in box], len(image), asked)); self.ready = ready
    def box(self, agent, color="", label="", area=None): self.calls.append(("box", area and [round(v) for v in area]))
    def snap(self): self.calls.append(("snap",))
    def text(self, **kw): self.calls.append(("text", kw)); return {"seconds": 1}
    def say(self, text, stay=False): self.calls.append(("say", text, stay))
    def clear(self, agent=None, mark=""): self.calls.append(("clear", mark))
    def heard(self): self.calls.append(("heard",))
    def draw(self, **kw): self.calls.append(("draw", kw)); return {"seconds": 1}
    def status(self, mode, hint=""): self.calls.append(("status", mode, hint))


def make(driver=None, ui=None, budget=None, start=True, **cfg):
    c = Config(settle=0, state_dir=Path(tempfile.gettempdir()), **cfg)
    d = driver or MockDriver()
    h = Harness(c, d, ui or FakeUI(), EventLog(), budget)
    if start:
        h.start("test")
    return h, d


def desktop(app="notepad", answers=(), **cfg):
    ui = FakeUI(["once", *answers])          # first answer: share the screen
    d = MockDriver(app=app, surface="desktop")
    d.needs_ui = True
    return *make(d, ui, **cfg), ui


def step(h, kind, frame=None, agent="main", **kw):
    f = frame or h.observe(agent).frame_id
    return h.act({"agent_id": agent, "frame_id": f, "kind": kind, **kw})
