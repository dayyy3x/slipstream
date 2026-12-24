"""Task lifecycle (Diagram 2) as an explicit, checked state machine."""
from __future__ import annotations

import threading
from enum import Enum

from .models import HarnessError


class State(str, Enum):
    IDLE = "idle"
    LISTEN = "listen"
    OBSERVE = "observe"
    PROPOSE = "propose"
    VALIDATE = "validate"
    APPROVAL = "approval"
    ACT = "act"
    VERIFY = "verify"
    PAUSED = "paused"
    STOPPED = "stopped"
    DONE = "done"
    ERROR = "error"


S = State
_ANY = {S.PAUSED, S.STOPPED, S.ERROR, S.DONE}
_NEXT = {
    S.IDLE: {S.LISTEN, S.OBSERVE},
    S.LISTEN: {S.OBSERVE, S.IDLE, S.PROPOSE},
    S.OBSERVE: {S.PROPOSE, S.OBSERVE, S.LISTEN},
    S.PROPOSE: {S.VALIDATE, S.OBSERVE, S.LISTEN},
    S.VALIDATE: {S.APPROVAL, S.ACT, S.OBSERVE, S.PROPOSE},
    S.APPROVAL: {S.ACT, S.OBSERVE, S.PROPOSE},
    S.ACT: {S.VERIFY, S.OBSERVE},
    S.VERIFY: {S.OBSERVE, S.PROPOSE, S.LISTEN},
    # Resuming always goes through a fresh observation, never a stale click.
    S.PAUSED: {S.OBSERVE},
    S.STOPPED: {S.OBSERVE},
    S.ERROR: {S.OBSERVE},
    S.DONE: {S.OBSERVE, S.LISTEN},
}


class Task:
    def __init__(self, task_id: str, title: str, on_change=None):
        self.id = task_id
        self.title = title
        self.state = S.IDLE
        self._lock = threading.Lock()
        self._on_change = on_change

    def to(self, new: State) -> None:
        with self._lock:
            old = self.state
            if new == old:
                return
            if new not in _ANY and new not in _NEXT[old]:
                raise HarnessError("bad_transition", f"task cannot go from {old.value} to {new.value}")
            self.state = new
        if self._on_change:
            self._on_change(self, old, new)
