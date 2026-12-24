"""Driver contract. Coordinates here are surface points, not image pixels."""
from __future__ import annotations

from typing import Callable

from ..harness.models import Action, Capture, HarnessError, Target

Abort = Callable[[], str]            # returns a reason string when input must stop
Progress = Callable[[float, float], None]


# Claude shrinks bigger pictures on arrival, which would shift every coordinate it reads from them.
MAX_PIXELS = 1_150_000
MAX_LOSSLESS = 700_000               # bytes; larger close-ups use high-quality JPEG instead of PNG


def fit(width: float, height: float, max_edge: int) -> float:
    """Scale (never above 1) that keeps a picture within what Claude reads at full size."""
    return min(1.0, max_edge / max(width, height), (MAX_PIXELS / (width * height)) ** 0.5)


class Driver:
    surface = "mock"
    off_limits = staticmethod(lambda *texts: "")     # the harness puts the user's list here
    needs_ui = False                 # True: refuse to act without a live stop button
    isolated = True                  # True: private input queue, no OS-wide lock needed

    def capture(self, elements: bool = False, region=None, display: int = 0) -> Capture:
        """region: (left, top, width, height) in surface points, captured at full detail. display: 1-based, 0 = active."""
        raise NotImplementedError
    def capture_window(self, window_id: str, elements: bool = False, region=None) -> Capture:
        """One window's own picture, even when other windows cover it. Its actions go through perform_in."""
        raise HarnessError("unsupported_action", "Background windows work only on the real desktop. Observe without window_id.")
    def describe_in(self, window_id: str, x: float, y: float) -> Target:
        """What is at a point of that window, ignoring anything on top of it."""
        raise NotImplementedError
    def perform_in(self, a: Action, p, target: Target, abort: Abort) -> str:
        """Act inside target's window without the real mouse, keyboard or focus. Returns a note for the caller, or ''."""
        raise NotImplementedError
    def displays(self) -> list[dict]: return []
    def arrange(self, window_ids: list, display: int = 0) -> list[dict]:
        """Line windows up side by side on one display, without taking focus. Remembers where they were."""
        raise HarnessError("unsupported_action", "Arranging windows works only on the real desktop.")
    def put_back(self) -> int: return 0        # undo arrange; returns how many windows moved
    def unchanged_at(self, cap: Capture, x: float, y: float) -> bool: raise NotImplementedError
    def describe_point(self, x: float, y: float) -> Target: raise NotImplementedError
    def describe_focus(self) -> Target: raise NotImplementedError
    def describe_window(self, window_id: str) -> Target: raise NotImplementedError
    def show(self) -> None: pass
    def windows(self) -> list[dict]: return []
    def perform(self, a: Action, p1, p2, abort: Abort, progress: Progress) -> None: raise NotImplementedError
    def focus_at(self, a: Action, p, abort: Abort) -> None:
        """Put keyboard focus on the control at p. Default: click it."""
        self.perform(Action(a.agent_id, a.frame_id, "click"), p, None, abort, lambda x, y: None)
    def differs(self, a: Capture, b: Capture) -> bool:
        """Did the picture change in a way a person would notice?"""
        return a.image != b.image
    def buttons(self, window_id): return []     # button names in that window; None if they cannot be read
    def controls(self, window_id: str) -> list[dict]:
        """The named controls showing in a window: name, role, and the centre cx, cy in surface points."""
        return []
    def find(self, window_id: str, name: str) -> list[dict]:
        """Controls that may be meant by a name. Same fields as controls."""
        return self.controls(window_id)
    def bring(self, window_id: str, abort: Abort) -> None:
        """Give the keyboard back to a window when no window has it."""
    def paste_image(self, image: bytes, mime: str, abort: Abort) -> None:
        raise HarnessError("unsupported_action", "Pasting pictures is not available here.")
    def release_all(self) -> None: raise NotImplementedError
    def to_screen(self, x: float, y: float): return None
    def close(self) -> None: pass
