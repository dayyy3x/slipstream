"""Harness: observe -> validate -> approve -> act -> verify, with interruption anywhere.

Every caller (Claude over MCP, the standalone runner, recipes) goes through this
class, so the policy gate, lock, budget and stop button cannot be bypassed.
"""
from __future__ import annotations

import hashlib
import threading
import time
import re
import struct
import uuid
import zlib
from collections import Counter, OrderedDict, deque
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace
from dataclasses import dataclass, field
from typing import Callable, Optional

from . import adjust
from .budget import Budget
from .config import Config
from .events import EventLog
from .lessons import Lessons
from .models import (BACKGROUND_KINDS, KEYBOARD_KINDS, POINT_KINDS, Action, HarnessError, Observation, Result, Target)
from .policy import BROWSERS, RISKY_NAME, OffLimits, Policy
from .replay import Replay
from .scheduler import InputLock
from .state import State, Task
from .tasks import TaskStore
from .wake import Wake

COLORS = ["#A8CFE8", "#C4C5DF", "#BED9CB", "#E6CCA4", "#E9B8B5", "#C9D3A8"]   # agentA, agentB, then companions
MAX_AGENTS = len(COLORS)
Cancelled = Callable[[], bool]


def _never() -> bool:
    return False

NO_ANSWER = ("The user is not there to say yes, so this was not done. Their yes is still needed: a note about it stays on their screen. Go on with every part "
             "that does not depend on it, do not look for a way around it, and list it when you finish. Try it again once they are back.")
UNDO_KEYS = {"delete", "backspace", "ctrl+v", "ctrl+x", "ctrl+b", "ctrl+i", "ctrl+u"}


@dataclass
class Agent:
    id: str
    label: str
    color: str
    task: Task
    latest: Optional[Observation] = None
    typed: tuple = ("", "")            # window and text of the last typing, shown when asking to send
    steps: int = 0                     # finished actions, shown on the agent's row
    did: deque = field(default_factory=lambda: deque(maxlen=30))      # finished actions, newest last, for undo


def png(bgra: bytes, width: int, height: int) -> bytes:
    """Screen pixels as a lossless PNG."""
    rgb = bytearray(width * height * 3)
    rgb[0::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[0::4]
    n = width * 3
    rows = b"".join(b"\0" + rgb[y * n:(y + 1) * n] for y in range(height))
    part = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows, 6)) + part(b"IEND", b"")

# Said in the middle of a job, these may mean: not that.
CHANGE = re.compile(r"\b(no|nah|nope|not|wait|stop|don.?t|actually|instead|never ?mind|hold on|cancel|rather|scratch|leave)\b", re.I)


# What speech recognition makes of a hum, a breath or background sound. Nobody asked for anything.
NOISE = re.compile(r"m+|h+m+|m+h+m+|u+h+|u+m+|e+r+m*|a+h+|heh|and|the|but|so|a", re.I)
SOUNDS = re.compile(r"[\[(*][^\])*]*[\])*]")                  # [music], (silence), *coughs*
# Said along the way. Claude still gets to read it, but the step it is taking is not thrown away for it.
NOD = set("okay ok alright cool nice thanks thank you yeah yep".split())
QUESTION = re.compile(r"^((so|and|but|wait|okay|ok|hey|claude|yo|um|uh) )*(who|what|whats|when|where|wheres|why|how|hows|which|whose|is|are|am|was|were|do|does|did|has|have|"
                      r"can you (hear|see|tell|explain|understand)|(can|could|would|should|will) (i|we|it|this|that|he|she|they)) ", re.I)
NOBODY = ("", "0", "None")              # the window id when no window has the keyboard
SLIDES = ("slider", "spinner", "combobox", "list", "listitem")       # the wheel can change the value of these
VAGUE = ("", "pane", "window", "document", "group", "custom")          # what an app answers before it has found the control itself
FIND = re.compile(r"^(search|google search|search button|submit search)$", re.I)
PLAYING = re.compile(r"\b(playing|recording|sharing|in a call|using your)\b", re.I)
TAB_KEYS = re.compile(r"^(ctrl\+(shift\+)?(tab|pageup|pagedown)|ctrl\+[1-9]|ctrl\+shift\+t|ctrl\+(shift\+)?n)$")


def _plain(s: str) -> list:
    return re.sub(r"[^\w ]", "", s.lower()).split()


def _noise(s: str) -> bool:
    return all(NOISE.fullmatch(w) for w in _plain(SOUNDS.sub("", s)))


def _page(title: str) -> str:
    """A browser window's title without what changes by itself: unread counts, how many tabs there are, the browser's own name."""
    s = re.sub(r"^\(\d+\+?\)\s*|\s+and \d+ more pages?\b.*$|( - [^-]+)? - Microsoft\W*Edge$| [-—] (Google Chrome|Mozilla Firefox|Brave|Opera|Vivaldi)$", "", title or "")
    return s.strip().lower()


def asks(text: str) -> bool:
    return text.rstrip().endswith("?") or bool(QUESTION.search(" ".join(_plain(text)) + " "))


class Harness:
    def __init__(self, config: Config, driver, ui, log: EventLog | None = None,
                 budget: Budget | None = None, os_mutex=None):
        self.config, self.driver, self.ui = config, driver, ui
        self.log = log or EventLog()
        self._own_budget = budget is None               # a budget handed in is kept as it is
        self.budget = budget or self._new_budget()
        self.off = OffLimits(config.off_limits, config.state_dir / "off-limits.txt")
        driver.off_limits = self.off.hit
        self.replay = Replay(config.state_dir / "replays", config.keep_replay)
        self._done, self._failed, self._began, self._title = Counter(), Counter(), time.time(), ""
        self.policy = Policy(driver.surface, config.approval_level, all_apps=config.allow_all_apps, off=self.off.hit)
        self.lock = InputLock(None if driver.isolated else os_mutex)
        self.agents: dict[str, Agent] = {}
        self.active = False
        self.view_only = False            # the user allowed looking but not touching
        self._tasks: Optional[TaskStore] = None
        self._picking = False
        self._pick = None                            # the screenshot box the user is adjusting
        self._stay: dict = {}                        # agent id -> (display it was sent to, the front window then)
        self._said: tuple = ([], 0.0)                # the unfinished words Claude has read, and when
        self._screen = None                          # what the last look at a whole screen covered
        self._full = ("", None)                      # the last screenshot the user asked for, at full size
        self._shots: OrderedDict = OrderedDict()     # recent screenshots that may be shared
        self._marks = 0
        self._reply = ""                             # the reply that is on the screen now
        self._open_notes: list = []                  # notes that stay until the person says something
        self._away = False                           # the bar says that Claude is not listening
        self.unanswered = ""                         # a question that has had no reply on the screen yet
        self._later: dict = {}                       # actions whose approval card got no answer: what each one is
        self._later_mark = ""
        self._refused: set = set()                   # actions the person said no to, until they say something new
        self._gone = False                           # the last card got no answer, and nobody has touched the PC or spoken since
        self._calls = 0                              # tool calls from Claude that are running
        self._watching = False
        self._at_work = self._pulsed = False
        self._session: object = None                 # a new one each time a session starts
        self._tabs: dict = {}                        # browser window -> the tabs Claude opened in it
        self._unsent = ""                            # the window that holds text Claude typed and has not sent
        self._streak = 0                             # refused steps in a row
        self.quick, self.said = None, 0  # a small model that answers at once; replies the big one has given
        self.account = None              # shows how much of the person's Claude plan is used
        self.wake, self._woken = Wake(config.state_dir), 0.0       # a chat with a shell can be woken by a message
        self.pushes_messages = False      # True when a bridge delivers messages itself
        self.control = "running"          # running | paused | stopped
        self.control_reason = ""
        self._interrupt = threading.Event()
        self._cv = threading.Condition()
        self._messages: list[dict] = []
        self._known = False                 # the only waiting message repeats words Claude has read
        self._early: Optional[dict] = None   # what the user has said so far in a sentence they have not finished
        self._inflight = 0
        self._last_call = 0.0
        self._human_epoch = 0
        self._hand_moved = float("-inf")  # last time the person used the mouse or keyboard
        self._yielded = False           # paused only because the person is using the PC; carries on by itself
        self._yield_lock = threading.RLock()
        self._count_lock = threading.Lock()
        self._ask_line = InputLock()      # one approval card at a time, however many agents are working
        self.on_call = False             # voice mode is open in the bar
        self._control_epoch = 0           # every pause, stop and resume
        self.limited = ""                 # the limit that was hit, in plain words, until the person resets it
        self._reset_news = False          # they did, and Claude has not been told yet
        self._choice_epoch = 0            # only those the person chose; waiting for their mouse does not count
        self._hands_on = 0                # running actions that use the real mouse or keyboard
        self._window_locks: dict = {}     # background work in different windows runs side by side
        self._window_epoch: dict = {}
        self._action_epoch = 0
        self._focus_owner = ""            # agent whose action last placed the keyboard focus
        self._mutex = threading.RLock()   # agents / frames bookkeeping
        self._capture_lock = threading.Lock()
        ui.on_event = self.on_ui_event

    @property
    def tasks(self) -> TaskStore:
        if self._tasks is None:
            self._tasks = TaskStore(self.config.state_dir / "tasks.json")
        return self._tasks

    @property
    def lessons(self) -> Lessons:
        return Lessons(self.config.notes_dir or self.config.state_dir / "notes")

    # ---------------------------------------------------------------- session
    def _consent(self, driver, cancelled: Cancelled = _never) -> bool:
        """Ask to share the real screen. Returns True for look-only. Never remembered between sessions."""
        if not self.ui.alive:
            raise HarnessError("no_overlay", "The overlay with the stop button is not running, so input is disabled.")
        answer = self.ui.approve(
            "Let Claude use your real screen?",
            "Screenshots of everything visible, and of windows Claude works in, are sent to Claude. With control, " +
            ("your setting lets it use every app without asking, except for " if self.config.allow_all_apps
             else "you still approve each app, and always ") +
            "anything that sends, deletes or buys. Stop or closing Slipstream ends it.",
            session_label="See only", yes="See and control",
            timeout=self.config.approval_timeout, cancelled=cancelled)
        if answer not in ("once", "session"):
            raise HarnessError("denied", "The user did not approve screen sharing. Do not retry unless they ask.")
        return answer == "session"

    def switch(self, driver, os_mutex=None) -> None:
        """Move the running session between the practice page and the real screen."""
        view = self._consent(driver) if driver.surface == "desktop" else False
        with self._mutex:
            if self.lock.holder or self._inflight:
                raise HarnessError("busy", "An action is still running. Stop it first.")
            old, self.driver = self.driver, driver
            driver.off_limits = self.off.hit
            self.policy = Policy(driver.surface, self.config.approval_level, all_apps=self.config.allow_all_apps, off=self.off.hit)      # app approvals start over
            self.lock = InputLock(None if driver.isolated else os_mutex)
            self.view_only = view
            self._human_epoch += 1
            self._control_epoch += 1
            self._choice_epoch += 1
            self._focus_owner = ""
            self._shots.clear()
            self._full = ("", None)
            self._pick = self._screen = None
            self._stay.clear()
            for a in self.agents.values():
                a.latest = None
        old.close()
        self.ui.clear()
        self.ui.surface("view" if view else driver.surface)
        self.log.add("surface", surface=driver.surface, view_only=view)

    def _new_budget(self) -> Budget:
        c = self.config
        return Budget(max_actions=c.max_actions, max_images=c.max_images or max(1000, c.max_actions), max_seconds=self.config.max_minutes * 60)

    def start(self, title: str, agent_id: str = "main", label: str = "Claude",
              cancelled: Cancelled = _never) -> dict:
        with self._mutex:
            first = not self.active
        if first:
            self.ui.start()
            if self.driver.surface == "desktop":
                self.view_only = self._consent(self.driver, cancelled)
            if self._own_budget:
                self.budget = self._new_budget()             # limits are per session, not per run of the server
            self.active = True
            self.wake.begin()
            self._woken = 0.0
            for x in (self._later, self._refused, self._tabs, self._open_notes):
                x.clear()
            self._later_mark = self._reply = self._unsent = self.unanswered = ""
            self._streak, self._gone, self._away, self._pulsed = 0, False, False, False
            self.limited, self._reset_news = "", False
            self._last_call, self._at_work, self._session = time.monotonic(), True, object()
            threading.Thread(target=self._pulse, args=(self._session,), daemon=True).start()
            self.replay.begin()
            self._done, self._failed, self._began, self._title = Counter(), Counter(), time.time(), title
            self.log.add("session_start", surface=self.driver.surface)
            if self.account:
                self.account.refresh(fresh=True)
            if self.quick:
                self.quick.begin()
        elif self.control != "running":
            # A stop is only undone by the human, never by the model starting again.
            answer = self.ui.approve("Resume control?", f"Claude wants to continue: {title[:120]}",
                                     timeout=self.config.approval_timeout, cancelled=cancelled)
            if answer != "once":
                raise HarnessError("denied", "The user did not resume. Wait for them.")
            self._resume("approved")
        agent = self._agent(agent_id, label, title)
        self._show("working")
        return {"agent_id": agent.id, "color": agent.color, "surface": self.driver.surface,
                "control": self.control, "view_only": self.view_only, "windows": [x for x in self.driver.windows() if not self.off.hit(x.get("app"), x.get("title"))][:25]}

    def _agent(self, agent_id: str, label: str = "", title: str = "") -> Agent:
        with self._mutex:
            a = self.agents.get(agent_id)
            if a is None:
                if len(self.agents) >= MAX_AGENTS:
                    raise HarnessError("too_many_agents", f"At most {MAX_AGENTS} agents.")
                used = {x.color for x in self.agents.values()}
                color = next(c for c in COLORS if c not in used)
                a = Agent(agent_id, label or agent_id, color,
                          Task("t_" + uuid.uuid4().hex[:8], title or "Task", self._task_changed))
                self.agents[agent_id] = a
            else:
                if title:
                    a.task.title = title
                if label:
                    a.label = label
        self.ui.task(a.id, a.task.title, a.color, a.task.state.value, self._who(a))
        return a

    def get_agent(self, agent_id: str) -> Agent:
        if not self.active:
            raise HarnessError("no_session", "Call session_start first.")
        a = self.agents.get(agent_id)
        if not a:
            raise HarnessError("unknown_agent", f"No agent '{agent_id}'. Start it with session_start.")
        return a

    def remove_agent(self, agent_id: str) -> None:
        with self._mutex:
            gone = self.agents.pop(agent_id, None)
        if gone:
            self.ui.remove(agent_id)

    def wait_clear(self, timeout: float, cancelled: Cancelled = _never) -> None:
        """Workers hold here while the user is talking to the lead or has paused control."""
        with self._cv:
            end = time.monotonic() + timeout
            while (self._messages or self.control == "paused") and not cancelled() and time.monotonic() < end:
                self._cv.wait(0.2)

    def _task_changed(self, task: Task, old: State, new: State) -> None:
        self.log.add("task_state", task=task.id, frm=old.value, to=new.value)
        for a in list(self.agents.values()):
            if a.task is task:
                self.ui.task(a.id, task.title, a.color, new.value, self._who(a))

    def finish(self, agent_id: str, status: str = "done") -> None:
        a = self.get_agent(agent_id)
        a.task.to(State.DONE if status == "done" else State.ERROR)
        if agent_id == "main":
            self.rest()

    def end(self) -> None:
        if not self.active:
            return
        self.active = self._at_work = False
        self.wake.end()
        if self.quick:
            self.quick.end()
        self._interrupt.set()
        self._safe_release()
        self.log.add("session_end", budget=self.budget.report())
        try:
            self.lessons.log_run(self._title, self._began, self._done, self._failed)
        except OSError as e:
            self.log.add("notes_failed", error=str(e))
        self.ui.close()
        with self._mutex:
            self.agents.clear()
            self.policy.grants.clear()
        with self._cv:
            self._messages.clear()
            self._early = None
            self._cv.notify_all()
        self.control = "running"
        self._interrupt.clear()

    # ------------------------------------------------------------ human input
    def on_ui_event(self, ev: dict) -> None:
        kind = ev.get("event")
        if kind == "mic":
            self.on_call = bool(ev.get("on"))
        elif kind == "human":
            self._hand_moved, self._gone = time.monotonic(), False
            if self._hands_on:       # background actions share nothing with the person
                self._halt("paused", f"Waiting while you use the mouse. I’ll go on after {self.config.hands_off:g} idle seconds, or press Resume.", True)
                if self._yielded:
                    threading.Thread(target=self._carry_on, args=(self._control_epoch,), daemon=True).start()
            elif ev.get("kind") != "move":
                for tabs in list(self._tabs.values()):
                    tabs["here"] = "maybe"      # they may have switched tabs
                self._human_epoch += 1      # the screen may have changed under the frame
        elif kind == "stop":
            self._halt("stopped", "Stopped: heard “stop”." if ev.get("by") == "voice" else "Stopped by the user.")
        elif kind == "pause" and ev.get("by") == "voice" and self._picking:      # "wait": keep the box, do not pause everything
            with self._cv:
                self._messages.append({"text": "wait", "source": "voice"})
                self._cv.notify_all()
        elif kind == "pause":
            self._halt("paused", "Paused by the user.")
        elif kind == "replay":
            threading.Thread(target=self.replay.open, daemon=True).start()
        elif kind == "limit_reset":          # only the overlay sends this, and only for a real click
            self._reset_limit()
        elif kind == "resume":
            self._resume("user")
        elif kind == "user_talking":
            text = str(ev.get("text", "")).strip()[:4000]
            if text and _noise(text):
                return
            with self._cv:
                if not text or self.control != "running" or self._picking or not self.active:
                    self._early = None
                else:
                    self._early = {"text": text, "at": time.monotonic(), "new": True, "told": bool(self._early and self._early["told"]),
                                   "read": self._early["read"] if self._early else 0}
                self._cv.notify_all()
            if self.quick and self._early:
                self.quick.hear(text, False)
        elif kind == "user_message":
            text = str(ev.get("text", "")).strip()[:4000]
            if not text:
                return
            if ev.get("source") == "voice" and _noise(text):
                self.log.add("noise_ignored", length=len(text))
                with self._cv:
                    self._early = None
                return
            self._gone = False
            self._refused.clear()
            notes, self._open_notes = self._open_notes, []
            for m in notes:                      # they have answered, or moved on
                self.ui.clear(None, m)
            self.log.add("user_message", source=ev.get("source", "text"), length=len(text))
            if self.control != "running":
                self._resume("new instruction")
            with self._cv:
                begun = ev.get("source") == "voice" and self._early and self._early["told"]
                # Claude has read all of it already: tell it that the user is done, but do not hold up the step it is taking.
                known = begun and not self._early["new"] and _plain(self._early["text"]) == _plain(text) and not ev.get("unsure")
                nod = len(_plain(text)) <= 4 and set(_plain(text)) <= NOD and not notes       # with a question open, "yeah" is the answer
                self._known = bool(known or nod) and (not self._messages or self._known)
                self._messages.append({"text": text, "source": ev.get("source", "text"), **({"unsure": True} if ev.get("unsure") else {}),
                                       **({"finished": True} if begun else {})})
                if ev.get("source") == "voice":
                    self._early = None
                self._cv.notify_all()
            self.ui.heard()                      # at once, whatever Claude is doing
            if self.quick and not nod and not ev.get("unsure"):
                self.quick.hear(text, True)
            self._call_claude()
        elif kind == "ui_closed" and self.active:
            self._halt("stopped", "The overlay closed, so control stopped.")

    def _reset_limit(self) -> None:
        if not self.active:
            return
        self.log.add("limit_reset", budget=self.budget.report())
        self.budget, was = self.budget.again(), self.limited
        self.limited, self._streak = "", 0
        with self._cv:
            if not self.pushes_messages:
                self._reset_news = True
            elif was:                            # in the app the turn has ended, so this starts the next one
                self._messages.append({"text": "I pressed Reset limit. Carry on where you left off.", "source": "menu"})
            self._cv.notify_all()
        if self.control == "running":
            self.ui.status("working" if self._at_work else "listening", "Limit reset. Counting from zero.")
        self._call_claude()

    def take_reset(self) -> bool:
        """Once: the person has reset the limits since Claude last heard from here."""
        with self._cv:
            news, self._reset_news = self._reset_news, False
            self.wake.message(bool(self._messages))
        return news

    def _show(self, mode: str) -> None:
        """The state on the bar. A limit that was hit stays in view, with its button, until it is reset."""
        self.ui.status(*(("budget", self.limited) if self.limited else (mode,)))

    def _call_claude(self) -> None:
        """Something is waiting to be read. Wake the chat if it left a listener behind, and look later whether it came."""
        if self.pushes_messages:
            return
        with self._cv:
            if self._messages or self._reset_news:       # not when a waiting call has taken it already
                if self.wake.armed():
                    self._woken = time.monotonic()
                self.wake.message(True)
        threading.Timer(12, self._hint_if_unread).start()

    def _hint_if_unread(self) -> None:
        with self._cv:
            unread = bool(self._messages or self._reset_news)
        if unread and self.active and time.monotonic() - self._woken < 40:       # it takes a moment to start a turn
            if not self._inflight and time.monotonic() - self._last_call > 12:
                self.ui.status("working", "Got it. Waking Claude…")
            threading.Timer(30, self._hint_if_unread).start()
            return
        if unread and self.active and not self._inflight and time.monotonic() - self._last_call > 12:
            self._away = True
            self.ui.status("away", ("The limit is reset" if self._reset_news and not self._messages else "Your message is saved") + ", but Claude isn’t on the bar right now. To reach it sooner, write in the Claude app.")

    def _halt(self, mode: str, reason: str, yielded: bool = False) -> None:
        with self._yield_lock:
            self._halt_now(mode, reason, yielded)

    def _halt_now(self, mode: str, reason: str, yielded: bool = False) -> None:
        if self.control == "stopped" and mode == "paused":
            return
        if yielded and self.control == "paused":
            return                          # already waiting, or the person pressed Pause
        if not yielded:
            self._early = None
        self._yielded = yielded             # background work goes on; only work with the real mouse waits
        self._choice_epoch += not yielded
        self.control, self.control_reason = mode, reason
        self._interrupt.set()
        self._human_epoch += 1
        self._control_epoch += 1
        if mode == "stopped" or not self._inflight:
            self._safe_release()
        self.log.add(mode, reason=reason)
        for a in list(self.agents.values()):
            if not (yielded and self._window(a)):
                a.task.to(State.STOPPED if mode == "stopped" else State.PAUSED)
        self.ui.status(mode, reason)
        with self._cv:
            self._cv.notify_all()

    def _carry_on(self, epoch: int) -> None:
        """Resume once the person has left the mouse and keyboard alone. Their own Pause or Stop always wins."""
        while self.active and self._yielded and self._control_epoch == epoch:
            if not self._hands_on and time.monotonic() - self._hand_moved >= self.config.hands_off:
                return self._resume("hands off", epoch)
            time.sleep(0.05)

    def _await_person(self, cancelled: Cancelled, quiet: float = 0.0) -> None:
        """Wait, for a while, for the person to finish using the PC."""
        end = time.monotonic() + self.config.yield_wait
        while self._yielded or time.monotonic() - self._hand_moved < quiet:
            if cancelled() or not self.active or self.control != "running" and not self._yielded:
                return self._gate(cancelled)
            if time.monotonic() > end:
                raise HarnessError("user_busy", "The user is still using the PC. Nothing was done. Observe again to keep waiting, then continue.")
            time.sleep(0.03)

    def _resume(self, how: str, epoch: Optional[int] = None) -> None:
        with self._yield_lock:
            if epoch is not None and not (self._yielded and self._control_epoch == epoch):
                return                      # the person pressed Pause or Stop meanwhile
            self._resume_now(how)

    def _resume_now(self, how: str) -> None:
        self._choice_epoch += not self._yielded
        self._yielded = False
        self._human_epoch += 1              # every old frame is now stale
        self._control_epoch += 1
        self.control, self.control_reason = "running", ""
        self._interrupt.clear()
        self.log.add("resume", how=how)
        self._show("working")
        with self._cv:
            self._cv.notify_all()

    def cancel(self) -> None:
        """Model-side cancel. It can only stop control, never restart it."""
        self._halt("paused", "Cancelled by Claude.")

    def drain_messages(self) -> list[dict]:
        with self._cv:
            out, self._messages = self._messages, []
            self.wake.message(self._reset_news)
            if not out and self._news():         # the start of a sentence, so that work can begin
                out = [{"text": self._early["text"], "source": "voice", "still_talking": True}]
                self._early.update(new=False, told=True, read=len(self._early["text"]))
                self._said = (_plain(self._early["text"]), time.monotonic())
            self._cv.notify_all()
        for m in out:
            self._at_work = True
            if not m.get("still_talking") and asks(m["text"]):
                m["question"], self.unanswered = True, m["text"][:200]
        return out

    def _talking(self) -> bool:
        """The user is in the middle of a sentence. The bar says so again and again; silence from it ends this."""
        return bool(self._early) and time.monotonic() - self._early["at"] < 6

    def _news(self) -> bool:
        return self._talking() and self._early["new"]

    def _let_finish(self, cancelled: Cancelled) -> None:
        """Half a sentence is enough to look around and open things, not to type, or to do what needs a yes."""
        with self._cv:
            while self._talking() and not self._messages and not cancelled() and self.control == "running":
                self._cv.wait(0.1)
            if self._messages and not self._known:
                raise HarnessError("user_message", "The user has now finished talking. Read the whole message before acting.")

    def wait_for_user(self, timeout: float, cancelled: Cancelled = _never) -> dict:
        if not self.active:
            raise HarnessError("no_session", "Call session_start first.")
        self.rest()
        for a in self.agents.values():
            if a.task.state in (State.DONE, State.IDLE, State.OBSERVE, State.VERIFY, State.PROPOSE):
                a.task.to(State.LISTEN)
        if self.control == "running":
            self._show("listening")
        deadline = time.monotonic() + timeout
        halted = self.control != "running"
        with self._cv:
            while not self._messages and not self._reset_news and not self._news() and not (halted and self.control == "running") and time.monotonic() < deadline and not cancelled() and self.active:
                self._cv.wait(0.2)
        if self.control == "running":
            self._show("working" if self._messages or self._reset_news or self._news() else "listening")
        return {"control": self.control, "reason": self.control_reason}

    def glance(self) -> Optional[tuple]:
        """The screen as it is while the user speaks, sent along with their words: it saves Claude a turn spent asking for it.
        Returns the look and whether it differs from the last picture. None when a look has to wait, or was not wanted."""
        agent = self.agents.get("main")
        with self._cv:
            heard = bool(self._messages or self._news())
        if not (heard and agent and agent.latest and self.control == "running") or self._window(agent) or self._picking:
            return None                          # nothing seen yet, or it works in one window: it knows best where to look
        if time.monotonic() - self._hand_moved < self.config.hand_rest:
            return None
        before = agent.latest.capture
        try:
            self.budget.check("image")
            obs = self.observe("main", send_image=False)
        except HarnessError:
            return None
        now = obs.capture
        where = lambda c: (c.origin_x, c.origin_y, c.width, c.height, c.scale_x)
        new = where(now) != where(before) or now.image != before.image
        if new:
            self.count_image(obs)
        return obs, new

    def touch(self) -> None:
        self._last_call = time.monotonic()
        if self._away or self._pulsed:
            self._away = self._pulsed = False
            if self.control == "running" and self.active:
                self._show("working")

    def rest(self) -> None:
        """Claude has finished, or is only listening: nothing may say that it is still at work."""
        self._at_work = False
        if self._pulsed:
            self._pulsed = False
            if self.control == "running" and self.active:
                self._show("listening")

    @contextmanager
    def calling(self):
        """Around each tool call from Claude, so that silence can be told from work."""
        self.touch()
        with self._count_lock:
            self._calls += 1
        try:
            yield
        finally:
            with self._count_lock:
                self._calls -= 1
            self._last_call = time.monotonic()

    def _pulse(self, session) -> None:
        """A sign of life that does not need Claude to call anything. It ends when the work ends, and after a longer silence it
        says only what is true: nothing has been heard for a while."""
        after, gave_up = self.config.pulse_after, False
        while self.active and self._session is session:
            time.sleep(min(0.5, after / 4))
            still, agent = time.monotonic() - self._last_call, self.agents.get("main")
            busy = self._calls and not self._watching           # a call that shows its own state, or waits for the person
            if not agent or not self._at_work or self.limited or self.control != "running" or busy or self._away or still < after:
                gave_up = False
            elif still >= self.config.quiet_after and not self._watching:
                if not gave_up:
                    gave_up = self._pulsed = True
                    self.ui.status("away", "Nothing from Claude for a while. If this stays, write to it in the Claude app.")
                    self._show_cursor(agent, None, "waiting", wait=False)
            elif not self._pulsed:
                self._pulsed = True
                self.ui.status("working", f"Still working on {agent.task.title[:60]}")
                self._show_cursor(agent, None, "thinking", wait=False)

    # ---------------------------------------------------------------- observe
    def _held(self, bg: bool = False) -> bool:
        return self._interrupt.is_set() and not (bg and self._yielded)

    def _in_background(self, agent_id: str) -> bool:
        a = self.agents.get(agent_id)
        return bool(a and self._window(a))

    def _gate(self, cancelled: Cancelled = _never, bg: bool = False) -> None:
        if not self.active:
            raise HarnessError("no_session", "Call session_start first.")
        if cancelled():
            raise HarnessError("interrupted", "Cancelled.")
        if self.control != "running" and not (bg and self._yielded):
            raise HarnessError(self.control, f"{self.control_reason} Only the user can resume. Call wait_for_user.")

    def _require_ui(self) -> None:
        if self.driver.needs_ui and not self.ui.alive:
            raise HarnessError("no_overlay", "The overlay with the stop button is not running, so input is disabled.")

    def observe(self, agent_id: str = "main", elements: bool = False,
                cancelled: Cancelled = _never, send_image: bool = True,
                region: Optional[dict] = None, display: int = 0, window: str = "", asked: bool = False, box: Optional[tuple] = None) -> Observation:
        bg = bool(window or region and self._in_background(agent_id))
        if not bg:
            self._await_person(cancelled)
        self._gate(cancelled, bg)
        agent = self.get_agent(agent_id)
        if window and (region or display):
            raise HarnessError("bad_params", "window_id cannot be combined with region or display.")
        ready = bool(box)                        # ready: its box is on the screen already
        if box:                                  # already in screen points: an area the user adjusted
            region = box
        elif region:
            region = self._region(agent, region)
            window = self._window(agent)         # a close-up of a background frame stays in that window
        if display and (region or not self.driver.displays()):
            raise HarnessError("bad_params", "display works only for a whole-screen look at the desktop.")
        if send_image:
            self.budget.check("image")
        agent.task.to(State.OBSERVE)
        obs = self._observe(agent, elements, region, display, window)
        if send_image:
            self.count_image(obs)
            c = obs.capture
            if asked:
                self._full = (obs.frame_id, c.snapshot if c.scale_x > 1 or c.scale_y > 1 else None)
            box = None if window or c.background else region or (c.origin_x, c.origin_y, c.width * c.scale_x, c.height * c.scale_y)
            if asked:                            # Claude's own looks stay quiet
                self._show_look(agent, obs, box, asked, ready)
        agent.task.to(State.PROPOSE)
        return obs

    def _show_look(self, agent: Agent, obs: Observation, box, asked: bool = False, ready: bool = False) -> None:
        """A small animation for the person: Claude's cursor drags out the exact area of a screenshot they asked for, and it
        is peeled off the screen. A window behind others gets the photographer."""
        a, b = (self.driver.to_screen(box[0], box[1]), self.driver.to_screen(box[0] + box[2], box[1] + box[3])) if box else (None, None)
        if a and b:
            image = obs.capture.image if len(obs.capture.image) < 2_000_000 else b""      # too big to send twice: the piece is tinted
            self.ui.peel(agent.id, agent.color, agent.label, (a[0], a[1], b[0] - a[0], b[1] - a[1]), image, asked, ready)
        else:
            self.ui.snap()

    # ------------------------------------------------------- an adjustable screenshot
    def pick_area(self, agent_id: str = "main", region: Optional[dict] = None, seconds: float = 45, cancelled: Cancelled = _never) -> dict:
        """Hold a box on the screen while the user nudges it by voice or typing. Returns {"obs": ...} once it is taken."""
        self._gate(cancelled)
        agent = self.get_agent(agent_id)
        if region:
            box = self._region(agent, region)
            s = self._screen
            fits = s and s[0] - 1 <= box[0] and s[1] - 1 <= box[1] and box[0] + box[2] <= s[0] + s[2] + 1 and box[1] + box[3] <= s[1] + s[3] + 1
            c = agent.latest.capture
            self._pick = {"box": box, "area": s if fits else (c.origin_x, c.origin_y, c.width * c.scale_x, c.height * c.scale_y), "past": [], "hold": False}
        p = self._pick
        if not p:
            raise HarnessError("bad_params", "Pass region the first time: the area the user named.")
        agent.task.to(State.LISTEN) if agent.task.state in (State.DONE, State.IDLE, State.OBSERVE, State.VERIFY, State.PROPOSE) else None
        self._show_box(agent)
        self.ui.status("listening", "“Down a little”, “bigger”, or “take it”")
        self._picking = True
        end, quiet = time.monotonic() + seconds, time.monotonic() + self.config.pick_quiet
        try:
            while True:
                self._gate(cancelled)
                with self._cv:
                    m = self._messages[0] if self._messages else None
                    if m and m["source"] == "voice" and time.monotonic() - self._said[1] < 12 and _plain(m["text"]) == self._said[0]:
                        self._messages.pop(0)              # the whole of a sentence that Claude has read and is acting on
                        self._said = ([], 0.0)
                        continue
                    steps = adjust.parse(m["text"]) if m else None
                    if m and steps is None:                    # not about the box: for Claude to read, and the box can be picked up again
                        return {"box": "waiting", "note": "The user said something else. Answer it. Call again without region to go on with the same box."}
                    if m:
                        self._messages.pop(0)
                    else:
                        self._cv.wait(0.05)
                for step in steps or ():
                    if step[0] == "drop":
                        self._pick = None
                        return {"box": "cancelled", "note": "The user does not want the screenshot."}
                    if step[0] == "hold":
                        p["hold"] = True
                    elif step[0] in ("take", "full"):
                        return self._take(agent, p["area"] if step[0] == "full" else p["box"], cancelled)
                    else:
                        p["box"], p["hold"] = adjust.apply(step, p["box"], p["area"], p["past"]), False
                        self._show_box(agent)
                if steps:
                    quiet = time.monotonic() + self.config.pick_quiet
                elif time.monotonic() > quiet and not p["hold"]:
                    return self._take(agent, p["box"], cancelled)
                elif time.monotonic() > end:
                    return {"box": "waiting", "note": "Still adjusting. Call again without region."}
        finally:
            self._picking = False
            self.ui.box(agent.id)
            if self.control == "running" and self.active:
                self.ui.status("working")

    def nudge(self, steps) -> None:
        """Move the last box before showing it again."""
        if not self._pick:
            raise HarnessError("bad_params", "There is no box yet. Pass region: the area the user named.")
        for s in steps:
            if s[0] not in ("take", "drop", "hold", "full"):
                self._pick["box"] = adjust.apply(s, self._pick["box"], self._pick["area"], self._pick["past"])

    def _take(self, agent: Agent, box: tuple, cancelled: Cancelled) -> dict:
        self.ui.box(agent.id)
        return {"obs": self.observe(agent.id, cancelled=cancelled, asked=True, box=tuple(box))}

    def _show_box(self, agent: Agent) -> None:
        x, y, w, h = self._pick["box"]
        a, b = self.driver.to_screen(x, y), self.driver.to_screen(x + w, y + h)
        if a and b:
            self.ui.box(agent.id, agent.color, agent.label, (a[0], a[1], b[0] - a[0], b[1] - a[1]))

    def count_image(self, obs: Observation) -> None:
        self.budget.images += 1
        self.budget.image_bytes += len(obs.capture.image)

    @staticmethod
    def _region(agent: Agent, r: dict) -> tuple:
        """Turn a box drawn on the agent's latest frame into surface points."""
        obs = agent.latest
        if set(r) != {"frame_id", "x", "y", "width", "height"} or any(
                isinstance(r[k], bool) or not isinstance(r[k], (int, float)) or not abs(r[k]) < 1e6 for k in ("x", "y", "width", "height")):
            raise HarnessError("bad_params", "region needs frame_id, x, y, width and height.")
        if obs is None or obs.frame_id != r["frame_id"]:
            raise HarnessError("stale_frame", "region must use your latest frame. Observe again without it first.")
        c = obs.capture
        x0, y0 = max(0, r["x"]), max(0, r["y"])
        x1, y1 = min(c.width, r["x"] + r["width"]), min(c.height, r["y"] + r["height"])
        if not (x1 - x0 >= 8 and y1 - y0 >= 8):
            raise HarnessError("bad_params", "region must cover at least 8 by 8 pixels of that frame.")
        return c.origin_x + x0 * c.scale_x, c.origin_y + y0 * c.scale_y, (x1 - x0) * c.scale_x, (y1 - y0) * c.scale_y

    @staticmethod
    def _window(agent: Agent) -> str:
        """The window this agent is working in without the real mouse, or ''."""
        c = agent.latest.capture if agent.latest else None
        return c.window_id if c and c.background else ""

    def _observe(self, agent: Agent, elements: bool = False, region=None, display: int = 0, window: str = "") -> Observation:
        human, act, control = self._human_epoch, self._action_epoch, self._choice_epoch
        touched = dict(self._window_epoch)
        cap = self._look(agent, elements, display) if not region and not window else self._capture(elements, region, display, window)
        obs = Observation("f_" + uuid.uuid4().hex[:10], agent.id, cap, human, act, control_epoch=control, windows=touched)
        if not region and not window:
            self._screen = (cap.origin_x, cap.origin_y, cap.width * cap.scale_x, cap.height * cap.scale_y)
        self._note_tab(cap)
        with self._mutex:
            agent.latest = obs
            self._shots[obs.frame_id] = (cap.image, cap.mime, cap.title or cap.app)
            while len(self._shots) > 8:
                self._shots.popitem(last=False)
        return obs

    def _look(self, agent: Agent, elements: bool, display: int):
        """A whole display. The one Claude was sent to stays its place until another window comes to the front."""
        stay = None if display else self._stay.get(agent.id)
        if stay and stay[0] <= len(self.driver.displays()):
            cap = self._capture(elements, None, stay[0])
            if cap.window_id == stay[1]:
                return cap
        self._stay.pop(agent.id, None)
        cap = self._capture(elements, None, display)
        if display:
            self._stay[agent.id] = (display, cap.window_id)
        return cap

    def come_over(self, agent_id: str = "main") -> None:
        """Bring the bar and this agent's cursor to the display in its latest picture."""
        agent = self.get_agent(agent_id)
        c = agent.latest.capture
        mid = (c.origin_x + c.width * c.scale_x / 2, c.origin_y + c.height * c.scale_y / 2)
        at = self.driver.to_screen(*mid)
        if at:
            self.ui.over(*at)
            self._show_cursor(agent, mid, "active", wait=True)

    def watch(self, agent_id: str, seconds: float, cancelled: Cancelled = _never, region: Optional[dict] = None,
              quiet: float = 1.5, poll: float = 0.6, elements: bool = False) -> tuple:
        """Wait on this PC, sending nothing, until the screen changes and settles. For replies and slow pages."""
        bg = self._in_background(agent_id)
        self._gate(cancelled, bg)
        agent = self.get_agent(agent_id)
        box, window = self._region(agent, region) if region else None, self._window(agent)
        self.budget.check("image")
        agent.task.to(State.OBSERVE)
        self._watching = True
        try:
            return self._watch(agent, seconds, cancelled, box, window, bg, quiet, poll, elements)
        finally:
            self._watching = False

    def _watch(self, agent, seconds, cancelled, box, window, bg, quiet, poll, elements) -> tuple:
        look = lambda: self._capture(False, box, 0, window)
        last, end, changed_at = look(), time.monotonic() + seconds, 0.0
        while time.monotonic() < end and not self._messages and not self._news():
            time.sleep(poll)
            self._gate(cancelled, bg)
            now = look()
            if self.driver.differs(last, now):
                last, changed_at = now, time.monotonic()
            elif changed_at and time.monotonic() - changed_at >= quiet:
                break
        obs = self._observe(agent, elements, box, 0, window)
        self.count_image(obs)
        agent.task.to(State.PROPOSE)
        return obs, bool(changed_at)

    def _capture(self, elements=False, region=None, display: int = 0, window: str = ""):
        with self._capture_lock:
            cap = self.driver.capture_window(window, elements, region) if window else self.driver.capture(elements, region, display)
            end = time.monotonic() + 0.6
            while not window and cap.window_id in NOBODY and time.monotonic() < end:      # between two windows: a moment later there is one
                time.sleep(0.05)
                cap = self.driver.capture(elements, region, display)
        if hit := self.off.hit(cap.app, cap.title):
            if window:
                raise HarnessError("blocked", f"'{hit}' is on the user's off-limits list. Leave it alone; only they can take it off.")
            cap.elements, cap.title = [], "Off-limits window"         # the driver has blacked it out of the picture
        return cap

    @property
    def last_shot(self) -> str:
        return next(reversed(self._shots), "")

    def shot(self, frame_id: str):
        s = self._shots.get(frame_id)
        return SimpleNamespace(image=s[0], mime=s[1]) if s else None

    def mark(self) -> str:
        with self._mutex:
            self._marks += 1
            return f"m{self._marks}"

    def _fresh(self, agent: Agent, frame_id: str, target_only: bool = False, background: bool = False,
               window: str = "", plain: bool = False) -> Observation:
        obs = agent.latest
        if obs is None or obs.frame_id != frame_id:
            raise HarnessError("stale_frame", "That frame is not the latest for this agent. Observe again.")
        if time.time() - obs.timestamp > self.config.frame_ttl:
            raise HarnessError("stale_frame", "That frame is too old. Observe again.")
        if background:
            # The person may work elsewhere. The caller re-checks the control and its pixels inside the window.
            if obs.control_epoch != self._choice_epoch:
                raise HarnessError("stale_frame", "Control was paused since that frame. Observe again.")
        # plain: a simple click whose target and pixels are compared again right before it, so clicking elsewhere does not matter.
        elif obs.human_epoch != self._human_epoch and not (plain and obs.control_epoch == self._choice_epoch):
            raise HarnessError("stale_frame", "The user used the computer since that frame. Observe again.")
        # target_only: another agent worked elsewhere; the caller checks the target itself is unchanged.
        # Background work in one window does not disturb work in another.
        window = window or obs.capture.window_id
        same = obs.windows.get(window, 0) == self._window_epoch.get(window, 0) and (background or obs.action_epoch == self._action_epoch)
        if not same and not target_only:
            raise HarnessError("stale_frame", "Another action ran since that frame. Observe again.")
        return obs

    # -------------------------------------------------------------------- act
    def act(self, raw: dict, cancelled: Cancelled = _never, send_image: bool = True,
            elements: bool = False, brisk: bool = False) -> Result:
        """Run one proposed action. Refusals come back as results, not exceptions."""
        agent = None
        try:
            action = Action.parse(raw)
            action.brisk = brisk
            bg = self._in_background(action.agent_id)
            if not bg:
                self._await_person(cancelled)
            self._gate(cancelled, bg)
            agent = self.get_agent(action.agent_id)
            with self._cv:
                if self._messages and not self._known:
                    raise HarnessError("user_message", "The user just spoke. Read their message before acting.")
                if self._news() and CHANGE.search(self._early["text"][self._early["read"]:]):
                    raise HarnessError("user_message", "The user is talking and may be changing the request. Read it before acting.")
            if self.view_only and action.kind != "move":
                raise HarnessError("view_only", "The user allowed looking only. Tell them what to do instead, or draw it.")
            if action.kind == "paste_image" and action.shot_id not in self._shots:
                raise HarnessError("unknown_shot", "That screenshot is no longer kept. Observe again and use the new frame_id.")
            self.budget.check("action")
            if send_image:
                self.budget.check("image")
            page, self._at_work = agent.latest.capture.title if agent.latest else "", True
            result = self._run(agent, action, cancelled)
            self._streak = 0
            if action.kind == "press_keys" and action.keys == "enter" and self.policy.is_search(agent.did[-1]["target"]):
                result.message = self._finish_search(agent, page, agent.did[-1]["target"], cancelled) or result.message
            window = self._window(agent) if action.kind != "focus_window" else ""
            try:
                obs = self._observe(agent, elements, window=window)
            except HarnessError:
                if not window:
                    raise
                agent.latest, result.changed = None, True       # e.g. the click closed the window
                result.message = "Done, but that window can no longer be seen. Observe again without window_id."
                agent.task.to(State.PROPOSE)
                self.log.add("action_ok", **action.log_view())
                return result
            if send_image:
                self.count_image(obs)
            result.observation = obs
            self.replay.add(agent.label, action, agent.did[-1]["target"], obs.capture)
            before = result.changed        # digest stashed by _run
            result.changed = before != hashlib.sha1(obs.capture.image).hexdigest()
            if window:
                if action.kind == "fill":
                    result.focused = self._readback(obs, obs.to_surface(action.x, action.y))
            if not self._held(bool(window)):
                agent.task.to(State.PROPOSE)
            self.log.add("action_ok", **action.log_view())
            self.show_usage()
            return result
        except HarnessError as e:
            return self._refusal(agent, raw, e)
        except Exception as e:             # driver bug: release input, report, keep serving
            self._safe_release()
            return self._refusal(agent, raw, HarnessError("driver_error", f"{type(e).__name__}: {e}"))

    def act_steps(self, raw: dict, then: list, cancelled: Cancelled = _never, send_image: bool = True, elements: bool = False):
        """Several actions planned from one picture. Every step has the usual checks and approvals, and the chain stops at the
        first surprise: a refusal, a different window, or a changed spot where the next click would land. Returns (result, done)."""
        if not isinstance(then, list) or not 1 <= len(then) <= 7 or not all(isinstance(s, dict) for s in then):
            raise HarnessError("bad_params", "then takes 1 to 7 steps.")
        who = raw.get("agent_id") or "main"
        try:                                          # a typo in a later step must not leave the job half done
            for s in then:
                if {"frame_id", "agent_id"} & set(s):
                    raise HarnessError("invalid_action", "Steps in then use the same frame and agent. Leave out frame_id and agent_id.")
                Action.parse({**s, "frame_id": "f", "agent_id": who})
        except HarnessError as e:
            return Result("rejected", e.code, e.message), 0
        start = self.get_agent(who).latest
        r, done, seen = self.act(raw, cancelled, False), 0, start.capture if start else None
        expect = raw.get("window_id") if raw.get("kind") == "focus_window" else seen.window_id if seen else ""
        for i, s in enumerate(then):
            if r.status != "ok":
                return r, done
            done, obs = done + 1, r.observation
            why = ""
            if obs and obs.capture.window_id in NOBODY and s["kind"] in KEYBOARD_KINDS and self._bring(expect, who, cancelled):
                obs = r.observation = self._observe(self.get_agent(who))
            if not obs:
                why = "that window can no longer be seen"
            else:
                c = obs.capture
                if (c.width, c.height, c.origin_x, c.origin_y) != (seen.width, seen.height, seen.origin_x, seen.origin_y):
                    why = "the view moved"
                elif s["kind"] != "focus_window" and c.window_id != expect:
                    why = "another window came to the front"
                elif s["kind"] in POINT_KINDS and s["kind"] != "scroll" and not self._still_named(seen, obs, s):
                    spots = [(s["x"], s["y"])] + ([(s["x2"], s["y2"])] if s["kind"] == "drag" else [])
                    if any(obs.in_bounds(*p) and not self.driver.unchanged_at(seen, *obs.to_surface(*p)) for p in spots):
                        why = "the screen changed where the next step would land"
            if why:
                return Result("rejected", "stale_frame", f"Stopped after step {done}: {why}. Observe, then continue from there."), done
            last = i == len(then) - 1
            obs.known = seen.elements                # the names in the picture that Claude planned from
            r = self.act({**s, "agent_id": who, "frame_id": obs.frame_id}, cancelled, send_image and last, elements and last)
            if s["kind"] == "focus_window":
                expect = s["window_id"]
        return r, done + (r.status == "ok")

    # ------------------------------------------------------------------- undo
    def undo(self, agent_id: str = "main", count: int = 1, cancelled: Cancelled = _never) -> list[dict]:
        """Take back the newest edits, one at a time, with the app's own Undo and the usual checks. Stops at the first
        step that has no undo, such as a click on Send, instead of guessing."""
        agent, out = self.get_agent(agent_id), []
        for _ in range(count):
            left = list(agent.did)
            while left and left[-1]["a"].kind in ("move", "scroll", "focus_window"):
                left.pop()                       # changed nothing
            if not left:
                out.append({"undone": False, "note": "There are no more steps to undo."})
                break
            e = left[-1]
            step = f"{e['a'].kind.replace('_', ' ')} {e['target'].name[:60]!r} in {e['target'].app}"
            try:
                ok, note = self._undo_one(agent, e, cancelled)
            finally:
                agent.did = deque(left, maxlen=30)          # the undo's own key presses are not steps
            out.append({"step": step, "undone": ok, "note": note})
            if not ok:
                break
            agent.did.pop()
        self.log.add("undo", agent=agent_id, undone=sum(x["undone"] for x in out))
        return out

    def _undo_one(self, agent: Agent, e: dict, cancelled: Cancelled) -> tuple:
        a, t, before = e["a"], e["target"], None if e["target"].value is None else e["target"].value[:300]
        text = a.kind in ("fill", "type_text")
        if not (text or a.kind in ("paste_image", "drag") or a.kind == "press_keys" and a.keys in UNDO_KEYS):
            return False, "This kind of step has no undo. Look at the screen and reverse it by hand if that is safe, or tell the user."
        go = lambda **k: self.act({"agent_id": agent.id, "frame_id": agent.latest.frame_id, **k}, cancelled, False)
        point = lambda: dict(zip("xy", ((e["at"][0] - agent.latest.capture.origin_x) / agent.latest.capture.scale_x,
                                        (e["at"][1] - agent.latest.capture.origin_y) / agent.latest.capture.scale_y)))
        self.observe(agent.id, cancelled=cancelled, send_image=False, window=t.window_id if e["bg"] else "")
        if e["bg"]:
            if not (text and before):
                return False, "In a background window only replaced text can be put back. Observe without window_id to use Ctrl+Z."
            r = go(kind="fill", text=before, replace=True, **point())
            good = r.status == "ok" and (r.focused or {}).get("value") == before
            return good, "The old text is back." if good else r.message or "The old text could not be confirmed. Look at the screen."
        if agent.latest.capture.window_id != t.window_id:
            r = go(kind="focus_window", window_id=t.window_id)
            if r.status != "ok":
                return False, r.message
        if text and e["at"] and self.driver.describe_focus().name != t.name:
            r = go(kind="click", **point())
            if r.status != "ok":
                return False, r.message
        last = None
        for _ in range(8 if text and before is not None else 1):
            r = go(kind="press_keys", keys="ctrl+z")
            if r.status != "ok":
                return False, r.message
            now = (r.focused or {}).get("value")
            if text and before is not None and now == before:
                return True, "The old text is back."
            if now == last:
                break
            last = now
        if text and before is not None:
            return False, "Ctrl+Z did not bring back the old text. Look at the screen and fix it by hand."
        return True, "Ctrl+Z was pressed. Look at the screen to confirm."

    def show_usage(self) -> None:
        if self.account:
            self.account.refresh()

    def budget_spent(self) -> bool:
        """Whether one of the session's own limits is used up, rather than some smaller cap."""
        b = self.budget
        return b.actions >= b.max_actions or b.images >= b.max_images or time.monotonic() - b.started >= b.max_seconds

    def hit_limit(self, why: str) -> None:
        self.limited = why
        self.log.add("limit_hit", budget=self.budget.report())
        if self.control == "running":
            self.ui.status("budget", why)

    def _refusal(self, agent, raw, e: HarnessError) -> Result:
        kind = raw.get("kind") if isinstance(raw, dict) else None
        self.log.add("action_refused", code=e.code, kind=str(kind)[:30])
        if e.code == "budget_exceeded":
            self.hit_limit(e.message)
        if agent and self.control == "running" and agent.task.state in (
                State.VALIDATE, State.APPROVAL, State.ACT, State.VERIFY):
            if agent.task.state is not State.VALIDATE:
                agent.task.to(State.OBSERVE)
            agent.task.to(State.PROPOSE)
        if e.code not in ("paused", "stopped", "interrupted", "user_message", "user_busy", "no_session"):
            kind = raw.get("kind") if isinstance(raw, dict) else ""
            self._failed[str(kind).replace("_", " ")[:20], agent.latest.capture.app if agent and agent.latest else "", e.code] += 1
        note = e.message
        if e.code in ("stale_frame", "wrong_target", "driver_error", "timeout", "out_of_bounds", "unsupported_action"):
            self._streak += 1
            if self._streak >= 3:
                note += (f" That is {self._streak} refused steps in a row. Look again and go another way: a keyboard shortcut, include_elements, a close-up, "
                         "scrolling, the page's address. Only when several ways have failed, leave one clear note for the user and go on with the rest.")
        status = {"denied": "denied", "no_answer": "waiting", "driver_error": "error", "timeout": "error"}.get(e.code)
        if not status:
            status = "interrupted" if e.code in ("paused", "stopped", "interrupted", "user_message", "user_busy") else "rejected"
        return Result(status, e.code, note)

    def _describe(self, a: Action, obs: Observation, p1, p2) -> Target:
        if a.kind == "focus_window":
            return self._guard(self.driver.describe_window(a.window_id))
        if obs.capture.background:
            return self._guard(self.driver.describe_in(obs.capture.window_id, *p1))
        if a.kind in KEYBOARD_KINDS:
            return self._guard(self._focus_in(obs.capture.window_id, a.agent_id))
        t = self.driver.describe_point(*p1)
        if a.kind == "drag":
            end = self.driver.describe_point(*p2)
            if end.window_id != t.window_id:
                t.drop = end
            t.is_harness_ui = t.is_harness_ui or end.is_harness_ui
        return self._guard(t)

    def _focus_in(self, window: str, agent_id: str) -> Target:
        """What has the keyboard in this window. For a moment no window may have it, as when a list of suggestions closes: wait,
        then give it back. When another window has it, nothing is sent there."""
        end, brought = time.monotonic() + 0.5, False
        while (t := self.driver.describe_focus()).window_id != window:
            if t.window_id not in NOBODY and not t.is_harness_ui or window in NOBODY or self._interrupt.is_set():
                raise HarnessError("wrong_target", "Focus moved to a different window. Observe again.")
            if time.monotonic() > end:
                if brought or not self._bring(window, agent_id):
                    raise HarnessError("wrong_target", "No window has the keyboard, and it could not be given back. Observe again.")
                brought, end = True, time.monotonic() + 0.5
            time.sleep(0.04)
        return t

    def _bring(self, window: str, agent_id: str, cancelled: Cancelled = _never) -> bool:
        """Give the keyboard back to the window Claude was working in. Never while the person is using the PC."""
        if window in NOBODY or self._interrupt.is_set() or cancelled() or self.view_only or time.monotonic() - self._hand_moved < self.config.hand_rest:
            return False
        try:
            t = self._guard(self.driver.describe_window(window))
            if self.policy.evaluate(Action(agent_id, "", "focus_window", window_id=window), t).verdict == "block":
                return False
            with nullcontext() if self.lock.holder == agent_id else self.lock.hold(agent_id, timeout=3, cancelled=self._interrupt.is_set):
                self.driver.bring(window, lambda: self.control_reason or "Interrupted." if self._interrupt.is_set() else "")
        except HarnessError as e:
            self.log.add("focus_not_returned", code=e.code)
            return False
        self.log.add("focus_returned")
        return True

    # ------------------------------------------------- the same control, a moment later
    @staticmethod
    def _named(elements: list, x: float, y: float) -> Optional[dict]:
        """The control Claude saw at a point of its picture, if nothing else there has its name and kind."""
        at = [e for e in elements or () if e.get("name") and e.get("w") and abs(x - e["x"]) <= e["w"] / 2 and abs(y - e["y"]) <= e["h"] / 2]
        e = min(at, key=lambda e: e["w"] * e["h"], default=None)
        if not e or RISKY_NAME.search(e["name"]) or e["role"] in VAGUE or sum((o.get("name"), o.get("role")) == (e["name"], e["role"]) for o in elements) != 1:
            return None
        return e

    def _still_named(self, seen, obs: Observation, step: dict) -> bool:
        """The control planned for this step is still in its place, whatever moves around it."""
        e = self._named(seen.elements, step["x"], step["y"]) if step["kind"] in ("click", "double_click", "right_click", "fill") else None
        if not e or not obs.in_bounds(step["x"], step["y"]) or obs.capture.background:
            return False
        t = self.driver.describe_point(*obs.to_surface(step["x"], step["y"]))
        return (t.window_id, t.name, t.role) == (obs.capture.window_id, e["name"], e["role"])

    def _where_now(self, window: str, e: dict) -> Optional[tuple]:
        """Where the control Claude saw is now: the only one in that window with the same name and kind."""
        found = self.driver.controls(window)
        same = [f for f in found if (f.get("name"), f.get("role")) == (e["name"], e["role"])]
        return (same[0]["cx"], same[0]["cy"]) if len(same) == 1 and len(found) < 120 else None      # 120: the list was cut short

    @staticmethod
    def _differs(a: Action, was: Target, now: Target) -> list:
        """What is no longer the same about a target. The wheel moves the page, whatever passes under the pointer."""
        end = lambda t: t.drop and (t.drop.app, t.drop.window_id)
        out = [k for k in ("app", "window_id", "is_password", "is_harness_ui") if getattr(was, k) != getattr(now, k)] + ["drop"] * (end(was) != end(now))
        if was.name != now.name and not (a.kind == "scroll" and now.role.lower() not in SLIDES):
            out.append("name")
        return out

    def _look_again(self, a: Action, obs: Observation, p1, p2, target: Target, cancelled: Cancelled, bg: bool) -> Target:
        """The target right before the input. Apps can answer with a neighbour or with nothing, so a different name gets a moment."""
        end = time.monotonic() + 0.8
        while True:
            now = self._describe(a, obs, p1, p2)
            diff = self._differs(a, target, now)
            if diff != ["name"] or target.role.lower() in VAGUE and now.name or time.monotonic() > end:
                if diff:                           # which part, never the words themselves
                    self.log.add("target_changed", kind=a.kind, differs=diff, roles=[target.role, now.role], unnamed=[not target.name, not now.name])
                return now
            time.sleep(0.06)
            self._gate(cancelled, bg)

    # -------------------------------------------------------------- searching
    def _finish_search(self, agent: Agent, before: str, box: Target, cancelled: Cancelled) -> str:
        """Enter was pressed in a search box. See that the page moved on; if not, use the search button or press Enter once more.
        Returns what to tell Claude."""
        words = (box.value or (agent.typed[1] if agent.typed[0] == box.window_id else "")).strip().lower()

        def went() -> bool:
            end = time.monotonic() + self.config.search_wait
            while True:
                try:
                    page = _page(self.driver.describe_window(box.window_id).title)
                except HarnessError:
                    return False
                if page != _page(before) or words and words in page:
                    return True
                if time.monotonic() > end or cancelled() or self._interrupt.is_set():
                    return False
                time.sleep(0.05)
        if went():
            return "The page answered the search. Check that results are showing."
        unsure = "Enter was pressed, but the page still has the same title. Look: if no results are showing, the search is not done yet, so finish it."
        try:
            c = self.observe(agent.id, cancelled=cancelled, send_image=False).capture
            if c.window_id != box.window_id:
                return "Enter was pressed, but another window is in front now. Look at the screen."
            step = Action(agent.id, agent.latest.frame_id, "press_keys", keys="enter")
            found = [f for f in self.driver.controls(box.window_id) if f.get("role") == "button" and FIND.search(f.get("name") or "")]
            if len(found) == 1:
                x, y = (found[0]["cx"] - c.origin_x) / c.scale_x, (found[0]["cy"] - c.origin_y) / c.scale_y
                if agent.latest.in_bounds(x, y):
                    step = Action(agent.id, agent.latest.frame_id, "click", x=x, y=y)
            t = self._describe(step, agent.latest, agent.latest.to_surface(step.x, step.y) if step.kind == "click" else None, None)
            if self.policy.evaluate(step, t).verdict != "allow" or not (self.policy.is_search(t) if step.kind == "press_keys" else FIND.search(t.name or "")):
                return unsure
            self._run(agent, step, cancelled)
            self.log.add("search_again", how=step.kind)
        except HarnessError as e:
            if e.code in ("paused", "stopped", "interrupted"):
                raise
            return unsure
        return "The search needed a second try, and then the page answered it. Check that results are showing." if went() else unsure

    # ------------------------------------------------------- tabs Claude opened itself
    def _track_tabs(self, a: Action, t: Target, obs: Observation) -> None:
        """Remember which browser tabs Claude opened. When it is not certain which tab is in front, that counts as not its own."""
        if (t.app or "").lower() not in BROWSERS or obs.capture.background:
            return
        if a.kind in ("type_text", "fill") and not self.policy.is_search(t):
            self._unsent = t.window_id
        elif self._unsent == t.window_id and (a.keys == "enter" or a.kind == "click" and RISKY_NAME.search(t.name or "")):
            self._unsent = ""
        tabs = self._tabs.get(t.window_id)
        if a.kind == "press_keys" and a.keys == "ctrl+t":
            tabs = self._tabs.setdefault(t.window_id, {"pages": [], "here": True, "from": ""})
            tabs["pages"].append("")
            tabs["here"], tabs["from"] = True, _page(obs.capture.title)
        elif not tabs:
            return
        elif a.keys == "ctrl+w":
            if a.own_tab:
                tabs["pages"].remove(_page(t.title))
            tabs["here"], self._unsent = "maybe", ""
        elif TAB_KEYS.match(a.keys) or a.kind == "click" and t.role.lower() == "tabitem":
            tabs["here"] = "maybe"

    def _note_tab(self, cap) -> None:
        """Keep the name of Claude's own tab up to date as it moves from page to page."""
        tabs = self._tabs.get(cap.window_id)
        if not tabs or tabs["here"] is not True or not tabs["pages"]:
            return
        page = _page(cap.title)
        if not tabs["pages"][-1] and page == tabs["from"]:       # Ctrl+T opened nothing, or that cannot be told
            tabs["pages"].pop()
            tabs["here"] = "maybe"
        else:
            tabs["pages"][-1] = page

    def _own_tab(self, t: Target) -> bool:
        """Is the tab in front one that Claude opened, with nothing playing and nothing typed in it? If in doubt, no."""
        tabs, page = self._tabs.get(t.window_id), _page(t.title)
        if not tabs or not page or page not in tabs["pages"] or tabs["here"] is True and page != tabs["pages"][-1] or self._unsent == t.window_id:
            return False
        if t.role.lower() in ("edit", "textarea", "combobox") and t.value and not self.policy.is_search(t):
            return False
        same = [c["name"] for c in self.driver.controls(t.window_id) if c.get("role") == "tabitem" and _page(c.get("name", "")).startswith(page)]
        return bool(same) and not any(PLAYING.search(n) for n in same) and (tabs["here"] is True or len(same) == 1)

    @property
    def open_tabs(self) -> int:
        return sum(len(t["pages"]) for t in self._tabs.values())

    def _guard(self, t: Target) -> Target:
        """Claude windows also report their buttons, so an open permission prompt blocks everything."""
        if self.policy.is_claude(t):
            t.buttons = self.driver.buttons(t.window_id)
        return t

    def _run(self, agent: Agent, a: Action, cancelled: Cancelled) -> Result:
        task = agent.task
        if task.state is State.LISTEN and agent.latest and agent.latest.frame_id == a.frame_id:
            task.to(State.PROPOSE)           # heard something and acts on the picture it already has, if that is still fresh
        if task.state is not State.PROPOSE:
            raise HarnessError("stale_frame", "Observe before acting.")
        task.to(State.VALIDATE)
        self._require_ui()
        bg = bool(self._window(agent)) and a.kind != "focus_window"
        if bg and a.kind not in BACKGROUND_KINDS:
            raise HarnessError("unsupported_action", f"{a.kind} needs the real mouse or keyboard. In a background window use "
                               f"{', '.join(sorted(BACKGROUND_KINDS))}, or observe without window_id first.")
        plain = a.kind in ("click", "double_click", "right_click", "scroll", "move")
        obs = self._fresh(agent, a.frame_id, a.kind in POINT_KINDS, bg, plain=plain)
        if a.kind in KEYBOARD_KINDS and self._focus_owner not in ("", agent.id):
            raise HarnessError("focus_lost", "Another agent has moved the keyboard focus. Click your field first, then type.")
        p1 = p2 = None
        if a.kind in POINT_KINDS:
            if not obs.in_bounds(a.x, a.y) or (a.kind == "drag" and not obs.in_bounds(a.x2, a.y2)):
                raise HarnessError("out_of_bounds", f"Point is outside the {obs.capture.width}x{obs.capture.height} image.")
            p1 = obs.to_surface(a.x, a.y)
            p2 = obs.to_surface(a.x2, a.y2) if a.kind == "drag" else None
        target = self._describe(a, obs, p1, p2)
        pointing = a.kind in ("click", "double_click", "right_click", "fill")
        known = self._named(getattr(obs, "known", None) or obs.capture.elements, a.x, a.y) if pointing else None
        moved = False

        def find() -> bool:
            """The control Claude saw has moved: aim at it again. Only ever the same name and kind in the same window."""
            nonlocal p1, moved
            at = self._where_now(obs.capture.window_id, known) if known and not bg else None
            t = self._describe(a, obs, at, None) if at else None
            if not t or (t.window_id, t.name, t.role) != (obs.capture.window_id, known["name"], known["role"]):
                return False
            p1, moved = at, True
            self.log.add("aimed_again", kind=a.kind)
            return True
        if known and (target.name, target.role) != (known["name"], known["role"]) and find():
            target = self._describe(a, obs, p1, None)
        # Consequential controls need a frame newer than every other agent's action (no double submit).
        local = a.kind in POINT_KINDS and not RISKY_NAME.search(target.name or "")
        plain = plain and local and bool(target.name)            # an unnamed control could be anything: strict
        self._fresh(agent, a.frame_id, local, bg, target.window_id, plain)
        a.soft = self.policy.chat_box(target)
        a.own_tab = a.kind == "press_keys" and a.keys == "ctrl+w" and self._own_tab(target)
        decision = self.policy.evaluate(a, target)
        if decision.verdict == "block":
            raise HarnessError("blocked", decision.reason)
        if agent.id == "main":
            self.ui.doing(a.intent.strip())
        if p1 and decision.verdict != "ask" and not self._held(bg):
            self._show_cursor(agent, p1, "active", wait=False, glide=True)     # on its way while the rest is checked
        if a.kind in ("type_text", "fill", "paste_image", "drag") or decision.verdict == "ask" and not decision.grant:
            self._let_finish(cancelled)
        if decision.verdict == "ask":
            task.to(State.APPROVAL)
            if self._ask(agent, a, target, decision, cancelled, bg):
                obs.human_epoch = self._human_epoch
            if self.ui.has_controls:         # always leave the hand a moment to move off the Approve button
                self._hand_moved = max(self._hand_moved, time.monotonic() - self.config.hand_rest + 0.4)
        if not bg:
            self._await_person(cancelled, self.config.hand_rest)     # also lets the hand leave the Approve button
        self._gate(cancelled, bg)

        def abort() -> str:
            if self._held(bg):
                return self.control_reason or "Interrupted."
            return "Cancelled." if cancelled() else ""

        lane = self._lane(target.window_id)
        if (lane if bg else self.lock).holder:
            self.ui.task(agent.id, task.title, agent.color, "queued", self._who(agent))
        waiting = lambda: bool(abort())
        with nullcontext() if bg else self.lock.hold(agent.id, cancelled=waiting), lane.hold(agent.id, cancelled=waiting):
            self._gate(cancelled, bg)
            task.to(State.ACT)
            self._show_cursor(agent, p1, "active", wait=True)
            # Last look, with the lock held and immediately before input.
            self._gate(cancelled, bg)
            self._fresh(agent, a.frame_id, local, bg, target.window_id, plain)
            now = self._look_again(a, obs, p1, p2, target, cancelled, bg)
            if self._differs(a, target, now) == ["name"]:
                if known and known["name"] == target.name and find():
                    now = self._describe(a, obs, p1, None)
                    self._show_cursor(agent, p1, "active", wait=False)
                elif pointing and target.role.lower() in VAGUE and decision.verdict == "allow" and self.policy.evaluate(a, now).verdict == "allow":
                    target = now                   # the app says only now which control it is, and that needs no yes. The spot itself is compared below.
            if a.kind != "scroll" and a.soft != self.policy.chat_box(now) or self._differs(a, target, now) or self.policy.evaluate(a, now).verdict == "block":
                raise HarnessError("wrong_target", "The target changed before the action. Observe again.")
            if a.own_tab and not self._own_tab(now):
                raise HarnessError("wrong_target", "The tab changed before it was closed. Observe again.")
            sure = moved or known and (now.name, now.role) == (known["name"], known["role"]) or a.kind == "scroll" and not bg      # a video may play around it
            for p in (p1, p2):
                if p and not sure and not self.driver.unchanged_at(obs.capture, *p):
                    raise HarnessError("stale_frame", "The screen changed at that point. Observe again.")
            digest = hashlib.sha1(obs.capture.image).hexdigest()
            note = ""
            with self._count_lock:
                self.budget.check("action")         # again: another agent may have used the last one while this one waited
                self.budget.actions += 1
                self._inflight += 1
                self._hands_on += not bg
                self._window_epoch[target.window_id] = self._window_epoch.get(target.window_id, 0) + 1
            try:
                if a.kind not in ("move", "scroll") and not bg:
                    self._focus_owner = agent.id
                if a.kind in ("press_keys", "type_text") and not bg:
                    self._stay.pop(agent.id, None)        # keys go to the front window, so look there
                if not bg:
                    self._action_epoch += 1    # frames held by every other agent are now stale
                if a.kind in ("click", "double_click", "right_click"):
                    self.ui.ripple(agent.id)
                if bg:
                    note = self.driver.perform_in(a, p1, target, abort)
                elif a.kind == "double_click" and target.app == "explorer" and target.role == "listitem" and hasattr(self.driver, "open_item"):
                    self.driver.open_item(a, p1, target, abort)
                elif a.kind == "click" and hasattr(self.driver, "press_direct") and self.driver.press_direct(a, p1, target):
                    pass                       # the person's own pointer never moved
                elif a.kind == "fill":
                    self._fill(a, p1, target, abort)
                elif a.kind == "paste_image":
                    self._focus(a, p1, target, abort)
                    self.driver.paste_image(*self._shots[a.shot_id][:2], abort)
                else:
                    self.driver.perform(a, p1, p2, abort,
                                        lambda x, y: self._show_cursor(agent, (x, y), "active", wait=False))
                time.sleep(min(0.08, self.config.settle) if a.brisk else self.config.settle)
            finally:
                with self._count_lock:
                    self._inflight -= 1
                    self._hands_on -= not bg
                if not self._hands_on:            # never let go of keys another agent is holding
                    self._safe_release()
            # Read back before the next agent's turn: afterwards the focus may be in its field, and this one would type again.
            focused = self._readback() if not bg and (a.kind in KEYBOARD_KINDS or a.kind in ("click", "fill")) else None
        agent.steps += 1
        agent.did.append({"a": a, "target": target, "at": p1, "bg": bg})
        self._done[a.kind.replace("_", " "), target.app] += 1
        reason = abort()
        if reason:
            raise HarnessError("interrupted", reason)
        task.to(State.VERIFY)
        self._show_cursor(agent, None, "waiting", wait=False)
        if a.kind in ("type_text", "fill"):
            agent.typed = (target.window_id, a.text)
        self._track_tabs(a, target, obs)
        return Result("ok", message=note, changed=digest, focused=focused)

    def _fill(self, a: Action, p, target: Target, abort) -> None:
        """Focus and type as one turn, so no other agent can move the focus in between."""
        self._focus(a, p, target, abort)
        def sub(kind, **kw):
            self.driver.perform(Action(a.agent_id, a.frame_id, kind, **kw), None, None, abort, lambda x, y: None)
        if a.replace:
            sub("press_keys", keys="ctrl+a")
        sub("type_text", text=a.text, soft=a.soft)

    def _focus(self, a: Action, p, target: Target, abort) -> None:
        self.driver.focus_at(a, p, abort)
        time.sleep(min(0.15, self.config.settle))
        f = self.driver.describe_focus()
        if f.is_password or f.window_id != target.window_id or (f.name, f.role) != (target.name, target.role):
            raise HarnessError("wrong_target", "That control did not take keyboard focus, so nothing was typed.")

    def _ask(self, agent, a: Action, t: Target, d, cancelled: Cancelled, bg: bool = False) -> bool:
        with self._ask_line.hold(agent.id, timeout=self.config.approval_timeout * 2,
                                 cancelled=lambda: cancelled() or self._held(bg)):
            if self.policy.evaluate(a, t).verdict != "allow":        # another agent's card may have just allowed this app
                return self._ask_card(agent, a, t, d, cancelled, bg)
        return False

    def _ask_card(self, agent, a: Action, t: Target, d, cancelled: Cancelled, bg: bool) -> bool:
        """Ask on a card. True: the person may have clicked elsewhere meanwhile, and that is fine for this action."""
        what = {"fill": f'type "{a.text[:120]}" into', "type_text": f'type "{a.text[:120]}"', "press_keys": f"press {a.keys}",
                "paste_image": f"paste the screenshot of “{self._shots.get(a.shot_id, (0, 0, '?'))[2][:50]}” into",
                "focus_window": "bring this window forward"}.get(a.kind, a.kind.replace("_", " "))
        where = f"'{t.name[:60]}' in {t.app}" if t.name else f"{t.app} ({t.title[:50]})"
        detail = f"{agent.label}: {what} {'' if a.kind in ('fill', 'paste_image') else 'on '}{where}. {d.reason}"
        # Show the exact message that is about to leave, not just the button.
        said = t.value if a.kind == "press_keys" and t.value else agent.typed[1] if agent.typed[0] == t.window_id else ""
        if said and a.kind in ("press_keys", "click"):
            more = f" … and {len(said) - 1500} more characters, in the box on your screen." if len(said) > 1500 else ""
            detail += f" Text: “{said[:1500]}”{more}"
        if a.intent:
            detail += f" Claude says: {a.intent[:120]}"
        key, short = (a.kind, t.app, t.window_id, t.name, a.keys, a.text), f"{what} {'' if a.kind in ('fill', 'paste_image') else 'on '}{where}"
        if key in self._refused:
            raise HarnessError("denied", "The user already said no to this. Leave it, and do not look for another way to do it.")
        if self._gone and key in self._later:
            raise HarnessError("no_answer", NO_ANSWER)
        # The first plain click in an app: clicking elsewhere meanwhile must not throw the card away, because the spot is compared
        # again right before the click. Typing, sending and the like stay strict: what the card shows could have changed.
        easy = bool(d.grant) and a.kind in ("click", "double_click", "right_click", "scroll", "move")
        now = lambda: self._choice_epoch if bg or easy else self._human_epoch
        epoch = now()
        answer = self.ui.approve(
            "Approve this action?", detail,
            session_label=f"Allow {d.grant} this session" if d.grant else "",
            timeout=min(self.config.away_wait, self.config.approval_timeout) if self._gone else self.config.approval_timeout,
            cancelled=lambda: cancelled() or self._held(bg) or now() != epoch)
        self.log.add("approval", kind=a.kind, app=t.app, answer=answer)
        self._gate(cancelled, bg)
        if answer == "session" and d.grant:
            self.policy.grant(d.grant)
        elif answer == "stale":
            raise HarnessError("stale_frame", "The user used the computer while the approval was open. Observe again.")
        elif answer == "timeout":                # never a yes: the action is not done, and only a new card can allow it
            self._gone = True
            self._later[key] = short
            self._show_later()
            raise HarnessError("no_answer", NO_ANSWER)
        elif answer != "once":
            self._refused.add(key)
            self._settled(key)
            raise HarnessError("denied", "The user said no. That is final: do not retry it or look for another way to do it. Go on with what does not need it.")
        self._settled(key)
        return easy

    @property
    def waiting(self) -> list:
        """What still needs the user's yes. None of it has been done."""
        return list(self._later.values())

    def _settled(self, key) -> None:
        if self._later.pop(key, None):
            self._show_later()

    def _show_later(self) -> None:
        """One note on the screen for everything that waits for a yes. It stays until that is settled."""
        if self._later_mark:
            self.ui.clear("main", self._later_mark)
            self._later_mark = ""
        if self._later:
            what = "; ".join(x[:90] for x in list(self._later.values())[-3:])
            self._later_mark = self._write(f"This needs your yes: {what}. Nothing was done yet. Say “go ahead” when you’re back.", 0)[0]

    def _readback(self, obs: Optional[Observation] = None, p=None) -> Optional[dict]:
        try:
            t = self.driver.describe_in(obs.capture.window_id, *p) if obs else self.driver.describe_focus()
        except Exception:
            return None
        out = {"name": t.name[:80], "role": t.role}
        if not t.is_password and t.value is not None:
            out["value"] = t.value[:300]
        return out

    def _safe_release(self) -> None:
        try:
            self.driver.release_all()
        except Exception as e:
            self.log.add("release_failed", error=str(e))

    # ---------------------------------------------------------------- overlay
    def _lane(self, window_id: str) -> InputLock:
        with self._count_lock:
            return self._window_locks.setdefault(window_id, InputLock())

    def _who(self, a: Agent) -> str:
        """The name on an agent's row, with proof that it is moving."""
        return a.label + (" · background" if self._window(a) else "") + (f" · step {a.steps}" if a.steps else "")

    def _show_cursor(self, agent: Agent, point, state: str, wait: bool, label: str = "", glide: bool = False) -> None:
        s = self.driver.to_screen(*point) if point else None
        self.ui.cursor(agent.id, agent.color, label or agent.label,
                       s[0] if s else None, s[1] if s else None, state, wait, **({"glide": True} if glide else {}))

    def screen_points(self, agent_id: str, points: list) -> list:
        agent = self.get_agent(agent_id)
        if agent.latest is None:
            raise HarnessError("no_frame", "Observe first so positions match what you see.")
        out = []
        for x, y in points:
            if not agent.latest.in_bounds(x, y):
                raise HarnessError("out_of_bounds", f"({x}, {y}) is outside the screenshot.")
            s = self.driver.to_screen(*agent.latest.to_surface(x, y))
            if s is None:
                raise HarnessError("no_overlay", "This surface is headless, so there is nothing to draw on.")
            out.append([s[0], s[1]])
        return out

    def say(self, text: str, needs_answer: bool = False) -> dict:
        """A reply, written on the screen beside the work. One that needs an answer stays until the person says something."""
        self.unanswered, self.said = "", self.said + 1
        if self._reply:
            self.ui.clear("main", self._reply)
        mark, placed = self._write(text, 0 if needs_answer else self.reading_time(text), reply=True)
        self._reply = "" if needs_answer else mark
        if needs_answer and mark:
            self.keep_until_answered(mark)
        return {"placed": placed}

    def task_title(self) -> str:
        a = self.agents.get("main")
        return a.task.title if a else ""

    def quick_reply(self, text: str, seen: int) -> bool:
        """The small model's line. It never counts as the answer, and gives way to the real one."""
        if not self.active or self.control != "running" or self.said != seen or self._picking or self._open_notes:
            return False
        if self._reply:
            self.ui.clear("main", self._reply)
        mark, _ = self._write(text, self.reading_time(text))
        self._reply = mark
        if self.said != seen and mark:       # the real answer came while this was being written
            self.ui.clear("main", mark)
        return True

    def keep_until_answered(self, mark: str) -> None:
        self._open_notes.append(mark)

    @staticmethod
    def reading_time(text: str, wanted: float = 0) -> float:
        """Seconds a note stays once it is written: never less than it takes to read, and as long as was asked for."""
        return max(wanted, 5, 3 + len(text) / 14)

    def _write(self, text: str, ttl: float, reply: bool = False) -> tuple:
        """Text near the last step, clear of controls. Above the bar when nothing is known of the screen. Returns (mark, placed)."""
        agent = self.agents.get("main")
        obs = agent.latest if agent else None
        spot = None
        if obs:
            c = obs.capture
            at = agent.did[-1]["at"] if agent.did else None
            x, y = ((at[0] - c.origin_x) / c.scale_x, (at[1] - c.origin_y) / c.scale_y) if at else (-1, -1)
            if not obs.in_bounds(x, y):
                x, y = c.width / 2, c.height * 0.4
            spot = self.driver.to_screen(*obs.to_surface(x, y))
        if not spot:
            self.ui.say(text, **({} if ttl else {"stay": True}))
            return "", False
        subject, avoid = self.surroundings("main", x, y)
        sx, sy, w, h = subject or (*spot, 0, 0)
        mark = self.mark()
        out = self.ui.text(agent="main", color=agent.color, label=agent.label, x=sx, y=sy, w=w, h=h, avoid=avoid, mark=mark,
                           text=text, size=15, ttl=ttl, reply=reply) or {}
        return mark, out.get("placed", True)

    def surroundings(self, agent_id: str, x: float, y: float) -> tuple:
        """The control at a point, and every other control a note must not cover, as screen boxes."""
        obs, subject, others = self.get_agent(agent_id).latest, None, []
        if not obs or not obs.capture.elements:
            return None, []
        c = obs.capture
        for e in c.elements:
            if e.get("role") in ("text", "document", "output") or not e.get("w") or e["w"] * e["h"] > c.width * c.height / 5:
                continue
            a = self.driver.to_screen(*obs.to_surface(e["x"] - e["w"] / 2, e["y"] - e["h"] / 2))
            b = self.driver.to_screen(*obs.to_surface(e["x"] + e["w"] / 2, e["y"] + e["h"] / 2))
            if not a or not b:
                return None, []
            box = [round(a[0]), round(a[1]), round(b[0] - a[0]), round(b[1] - a[1])]
            if abs(x - e["x"]) <= e["w"] / 2 and abs(y - e["y"]) <= e["h"] / 2:
                subject = box
            else:
                others.append(box)
        return subject, others[:120]

    def save_shot(self, shot_id: str, name: str, cancelled: Cancelled = _never) -> str:
        """Write one recent screenshot to Pictures\\Slipstream, after the user agrees. Never overwrites."""
        self._gate(cancelled)
        self._require_ui()
        if shot_id not in self._shots:
            raise HarnessError("unknown_shot", "That screenshot is no longer kept. Observe again and use the new frame_id.")
        image, mime, title = self._shots[shot_id]
        kept, raw = self._full
        if kept == shot_id and raw and len(raw[0]) == raw[3] * raw[4] * 4:       # Claude looks at a smaller copy; the user gets every pixel
            image, mime = png(raw[0], raw[3], raw[4]), "image/png"
        stem = re.sub(r"[^\w\- ]", "", name or title).strip()[:60] or "Screenshot"
        folder = self.config.pictures
        file = folder / f"{stem} {time.strftime('%Y-%m-%d %H.%M.%S')} {shot_id[-4:]}{'.png' if mime == 'image/png' else '.jpg'}"
        if self.ui.approve("Save this screenshot?", f"The picture of “{title[:60]}” will be saved as {file.name} in {folder}.",
                           timeout=self.config.approval_timeout, cancelled=cancelled) != "once":
            raise HarnessError("denied", "The user did not approve saving it.")
        folder.mkdir(parents=True, exist_ok=True)
        with open(file, "xb") as f:
            f.write(image)
        self.log.add("screenshot_saved")
        return str(file)

    def arrange(self, window_ids, display: int = 0, restore: bool = False, cancelled: Cancelled = _never) -> dict:
        """Tidy windows into a split view, or put them back. The user agrees first unless they already allowed those apps."""
        self._await_person(cancelled)
        self._gate(cancelled)
        self._require_ui()
        if self.view_only:
            raise HarnessError("view_only", "The user allowed looking only.")
        if restore:
            with self.lock.hold("arrange", cancelled=lambda: cancelled() or self._interrupt.is_set()):
                n = self.driver.put_back()
                self._action_epoch += 1
            return {"put_back": n}
        ids = list(dict.fromkeys(str(i) for i in window_ids or []))
        if not 1 <= len(ids) <= 6:
            raise HarnessError("bad_params", "Give 1 to 6 different window_ids.")
        targets = [self._guard(self.driver.describe_window(i)) for i in ids]
        ask = False
        for i, t in zip(ids, targets):
            d = self.policy.evaluate(Action("main", "", "focus_window", window_id=i), t)
            if d.verdict == "block":
                raise HarnessError("blocked", d.reason)
            ask = ask or d.verdict == "ask"
        if ask:
            where = f" on monitor {display}" if display else ""
            names = ", ".join(f"“{t.title[:40]}”" for t in targets)
            if self.ui.approve("Arrange these windows?", f"Claude wants to line up {names} side by side{where}. It can put them back afterwards.",
                               timeout=self.config.approval_timeout, cancelled=lambda: cancelled() or self._interrupt.is_set()) != "once":
                raise HarnessError("denied", "The user did not approve moving the windows.")
        with self.lock.hold("arrange", cancelled=lambda: cancelled() or self._interrupt.is_set()):
            self._gate(cancelled)
            self._action_epoch += 1          # every older picture is out of date
            self._human_epoch += 1
            self._choice_epoch += 1          # also for plain clicks: everything moved
            out = self.driver.arrange(ids, display)
        self.log.add("arranged", count=len(ids))
        return {"windows": out}

    def px_scale(self, agent_id: str) -> float:
        """Screen pixels per screenshot pixel, for sizes such as circle radii."""
        a, b = self.screen_points(agent_id, [(0, 0), (1, 0)])
        return b[0] - a[0]

    def status(self) -> dict:
        return {
            "active": self.active, "view_only": self.view_only, "surface": self.driver.surface, "control": self.control,
            "reason": self.control_reason, "lock_holder": self.lock.holder,
            "overlay": self.ui.alive, "granted_apps": sorted(self.policy.grants),
            "all_apps_allowed": self.policy.all_apps,
            "agents": [{"agent_id": a.id, "label": a.label, "color": a.color, "task_id": a.task.id,
                        "task": a.task.title, "state": a.task.state.value} for a in self.agents.values()],
            "waiting_for_yes": self.waiting, "limit_reached": self.limited, "budget": self.budget.report(),
        }
