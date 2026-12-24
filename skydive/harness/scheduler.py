"""Exclusive input lock per surface: agents take turns on one mouse and keyboard."""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager

from .models import HarnessError


class NullMutex:
    """Used by isolated surfaces, whose input queue is private to them."""

    def acquire(self, timeout: float) -> bool:
        return True

    def release(self) -> None:
        pass


class InputLock:
    """FIFO between agents in this process, plus an optional OS mutex between processes."""

    def __init__(self, os_mutex=None):
        self._cv = threading.Condition()
        self._queue: list[object] = []
        self._os = os_mutex or NullMutex()
        self.holder: str | None = None

    @contextmanager
    def hold(self, agent_id: str, timeout: float = 15, cancelled=lambda: False):
        ticket = object()
        deadline = time.monotonic() + timeout
        with self._cv:
            self._queue.append(ticket)
            try:
                while self._queue[0] is not ticket:
                    if cancelled():
                        raise HarnessError("interrupted", "Cancelled while waiting for the desktop.")
                    if time.monotonic() > deadline:
                        raise HarnessError("timeout", "Another agent is still using the desktop.")
                    self._cv.wait(0.05)
            except BaseException:
                self._queue.remove(ticket)
                self._cv.notify_all()
                raise
        got = False
        try:
            got = self._os.acquire(max(0.0, deadline - time.monotonic()))
            if not got:
                raise HarnessError("timeout", "Another program is using the harness desktop lock.")
            self.holder = agent_id
            yield
        finally:  # also runs if the holder crashes, so the lock cannot leak
            self.holder = None
            if got:
                self._os.release()
            with self._cv:
                self._queue.remove(ticket)
                self._cv.notify_all()
