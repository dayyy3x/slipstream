"""Wires configuration, UI, driver and harness together."""
from __future__ import annotations

import ctypes
import os
import sys
import threading
import time

from .harness.config import Config
from .harness.core import Harness
from .harness.events import EventLog
from .harness.models import HarnessError
from .ui.base import NullUI


MAKE_WAY = "Local\\SlipstreamMakeWay" + os.environ.get("SKYDIVE_TEST_LEASE", "")


def signal(name: str) -> bool:
    """Set a named event if another process is waiting on it."""
    k = ctypes.WinDLL("kernel32")
    k.OpenEventW.restype = ctypes.c_void_p
    e = k.OpenEventW(2, False, name)
    if not e:
        return False
    k.SetEvent(ctypes.c_void_p(e))
    k.CloseHandle(ctypes.c_void_p(e))
    return True


class Listener:
    """Calls back whenever another process sets a named event, until closed."""

    def __init__(self, name: str, fn):
        self._k = k = ctypes.WinDLL("kernel32")
        k.CreateEventW.restype = ctypes.c_void_p
        self._e = ctypes.c_void_p(k.CreateEventW(None, False, False, name))
        self._on = True
        self._t = threading.Thread(target=self._run, args=(fn,), daemon=True)
        self._t.start()

    def _run(self, fn):
        while self._on:
            if self._k.WaitForSingleObject(self._e, 300) == 0 and self._on:
                fn()

    def close(self):
        self._on = False
        self._t.join(2)
        self._k.CloseHandle(self._e)


class ControllerLease:
    """One controlling session per Windows login, so two Claude chats never compete."""

    def __init__(self):
        self._h = None

    def acquire(self) -> None:
        if self._h or sys.platform != "win32":
            return
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = ctypes.c_void_p
        h = k.CreateMutexW(None, False, "Local\\SkydiveHarnessController" + os.environ.get("SKYDIVE_TEST_LEASE", ""))
        exists = ctypes.get_last_error() == 183
        if exists or not h:
            if h:
                k.CloseHandle(ctypes.c_void_p(h))
            raise HarnessError("busy", "Another Claude session is already using the harness. End it there first.")
        self._h = h

    def take(self, seconds: float = 12) -> bool:
        """Like acquire, but first asks an idle Slipstream bar to step aside. Claude may run this extension twice, and each copy
        can only close the bar it opened itself. True if a bar made way."""
        try:
            self.acquire()
            return False
        except HarnessError:
            if not signal(MAKE_WAY):
                raise
        end = time.monotonic() + seconds
        while True:
            time.sleep(.15)
            try:
                self.acquire()
                return True
            except HarnessError:
                if time.monotonic() > end:
                    raise HarnessError("busy", "Slipstream is busy in another Claude chat or in its own bar. End it there first.")

    def release(self) -> None:
        if self._h:
            ctypes.WinDLL("kernel32").CloseHandle(ctypes.c_void_p(self._h))
            self._h = None


def build(config: Config, ui=None) -> Harness:
    h = _build(config, ui)
    if not os.environ.get("SKYDIVE_TEST_LEASE"):          # tests never call the real Claude Code
        from .adapters.bridge import find_claude
        from .adapters.usage import AccountUsage
        h.account = AccountUsage(h.ui, find_claude(), config.state_dir / "claude")
        if config.quick_replies:
            from .adapters.quick import QuickReplies
            h.quick = QuickReplies(h, find_claude(), config.state_dir / "claude")
    return h


def _build(config: Config, ui=None) -> Harness:
    log = EventLog(config.state_dir / "logs" / time.strftime("activity-%Y%m%d.jsonl"))
    if ui is None:
        if config.headless and config.surface == "practice":
            ui = NullUI()
        else:
            from .ui.overlay import OverlayUI
            ui = OverlayUI(reduce_motion=config.reduce_motion, place_file=config.state_dir / "place.txt", log=lambda m: log.add("overlay_log", message=m))
    if config.surface == "desktop":
        from .drivers.win32 import Win32Driver, WinMutex
        return Harness(config, Win32Driver(ui, config.max_edge), ui, log, os_mutex=WinMutex("SkydiveHarnessInput"))
    from .drivers.browser import BrowserDriver
    from .drivers.win32 import set_dpi_aware
    set_dpi_aware()
    return Harness(config, BrowserDriver(config.headless), ui, log)
