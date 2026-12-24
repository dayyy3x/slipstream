"""Typed contracts shared by every module: Observation, Action, Result."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional

ACTION_KINDS = (
    "click", "double_click", "right_click", "move", "drag",
    "scroll", "type_text", "press_keys", "focus_window", "fill", "paste_image",
)
POINT_KINDS = {"click", "double_click", "right_click", "move", "drag", "scroll", "fill", "paste_image"}
KEYBOARD_KINDS = {"type_text", "press_keys"}
BACKGROUND_KINDS = {"click", "double_click", "right_click", "scroll", "fill"}     # possible without the real mouse
MAX_TEXT = 4000


class HarnessError(Exception):
    """An expected, reportable refusal or failure. `code` is stable for callers."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Target:
    """What is under a point, or what has keyboard focus."""
    app: str = ""
    window_id: str = ""
    title: str = ""
    name: str = ""
    role: str = ""
    is_password: bool = False
    is_harness_ui: bool = False
    value: Optional[str] = None
    drop: Optional["Target"] = None         # where a drag ends, if that is another window
    buttons: Optional[list] = None          # button names in a Claude window, None if unreadable


@dataclass
class Capture:
    """Raw driver output. Image pixels map to surface points by origin + px * scale."""
    image: bytes
    mime: str
    width: int
    height: int
    origin_x: float
    origin_y: float
    scale_x: float
    scale_y: float
    dpi: int
    display_id: str
    window_id: str
    title: str
    app: str
    snapshot: Any = None          # opaque; the driver uses it to detect change
    elements: list = field(default_factory=list)
    background: bool = False      # one window, read and used without the real mouse or keyboard


@dataclass
class Observation:
    frame_id: str
    agent_id: str
    capture: Capture
    human_epoch: int
    action_epoch: int
    timestamp: float = field(default_factory=time.time)
    windows: dict = field(default_factory=dict)      # per window: how many actions had touched it
    control_epoch: int = 0         # changes on pause, stop and resume only

    def to_surface(self, x: float, y: float) -> tuple[float, float]:
        c = self.capture
        # Aim at the pixel centre so rounding never drifts to a neighbour.
        return c.origin_x + (x + 0.5) * c.scale_x, c.origin_y + (y + 0.5) * c.scale_y

    def in_bounds(self, x: float, y: float) -> bool:
        return 0 <= x < self.capture.width and 0 <= y < self.capture.height

    def meta(self) -> dict:
        c = self.capture
        out = {
            "frame_id": self.frame_id, "agent_id": self.agent_id,
            "display_id": c.display_id, "width": c.width, "height": c.height,
            "origin": [c.origin_x, c.origin_y],
            "scale": [round(c.scale_x, 4), round(c.scale_y, 4)],
            "dpi": c.dpi, "timestamp": round(self.timestamp, 3),
            "window_id": c.window_id, "window_title": c.title, "app": c.app,
        }
        if c.background:
            out["background"] = True
        if c.elements:
            out["elements"] = c.elements
        return out


def _num(d: dict, key: str) -> float:
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) > 1e6:
        raise HarnessError("invalid_action", f"'{key}' must be a number")
    return float(v)


@dataclass
class Action:
    agent_id: str
    frame_id: str
    kind: str
    task_id: str = ""
    intent: str = ""
    x: Optional[float] = None
    y: Optional[float] = None
    x2: Optional[float] = None
    y2: Optional[float] = None
    text: str = ""
    keys: str = ""
    dx: int = 0
    dy: int = 0
    window_id: str = ""
    replace: bool = False
    shot_id: str = ""
    soft: bool = False           # set by the harness, never by the model: a new line is Shift+Enter here

    own_tab: bool = False        # set by the harness too: this closes a tab that Claude opened itself

    brisk: bool = False          # and this: one step of a chain, which waits for its next control instead of a fixed time

    FIELDS = {"agent_id", "frame_id", "kind", "task_id", "intent", "x", "y", "x2", "y2",
              "text", "keys", "dx", "dy", "window_id", "replace", "shot_id"}

    @classmethod
    def parse(cls, d: Any) -> "Action":
        """Strictly validate untrusted model output. Nothing is coerced or guessed."""
        if not isinstance(d, dict):
            raise HarnessError("invalid_action", "action must be an object")
        extra = set(d) - cls.FIELDS
        if extra:
            raise HarnessError("invalid_action", f"unknown fields: {sorted(extra)}")
        kind = d.get("kind")
        if kind not in ACTION_KINDS:
            raise HarnessError("unsupported_action", f"kind must be one of {', '.join(ACTION_KINDS)}")
        for k in ("agent_id", "frame_id", "task_id", "intent", "text", "keys", "window_id", "shot_id"):
            if k in d and not isinstance(d[k], str):
                raise HarnessError("invalid_action", f"'{k}' must be a string")
        if not d.get("frame_id"):
            raise HarnessError("invalid_action", "frame_id is required; observe first")
        a = cls(agent_id=d.get("agent_id") or "main", frame_id=d["frame_id"], kind=kind,
                task_id=d.get("task_id", ""), intent=d.get("intent", "")[:200],
                window_id=d.get("window_id", ""))
        if kind in POINT_KINDS:
            a.x, a.y = _num(d, "x"), _num(d, "y")
        if kind == "drag":
            a.x2, a.y2 = _num(d, "x2"), _num(d, "y2")
        if kind == "scroll":
            a.dx = int(_num(d, "dx")) if "dx" in d else 0
            a.dy = int(_num(d, "dy")) if "dy" in d else 0
            if not (a.dx or a.dy) or abs(a.dx) > 20 or abs(a.dy) > 20:
                raise HarnessError("invalid_action", "scroll needs dx or dy between -20 and 20 notches")
        if not isinstance(d.get("replace", False), bool):
            raise HarnessError("invalid_action", "'replace' must be true or false")
        a.replace = d.get("replace", False)
        if kind in ("type_text", "fill"):
            a.text = d.get("text", "")
            if not a.text or len(a.text) > MAX_TEXT:
                raise HarnessError("invalid_action", f"text must be 1-{MAX_TEXT} characters")
        if kind == "paste_image":
            a.shot_id = d.get("shot_id", "")
            if not a.shot_id:
                raise HarnessError("invalid_action", "shot_id is required: the frame_id of a recent screenshot")
        if kind == "press_keys":
            a.keys = normalize_keys(d.get("keys", ""))
        if kind == "focus_window" and not a.window_id:
            raise HarnessError("invalid_action", "window_id is required")
        return a

    def log_view(self) -> dict:
        """Safe for logs: typed content is never written, only its length."""
        out = {"agent": self.agent_id, "kind": self.kind, "frame": self.frame_id}
        for k in ("x", "y", "x2", "y2"):
            if getattr(self, k) is not None:
                out[k] = getattr(self, k)
        if self.text:
            out["text_len"] = len(self.text)
        if self.keys:
            out["keys"] = self.keys
        return out


MODIFIERS = ("ctrl", "alt", "shift", "win")
NAMED_KEYS = {
    "enter": 0x0D, "tab": 0x09, "escape": 0x1B, "space": 0x20, "backspace": 0x08,
    "delete": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21,
    "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}
ALIASES = {"control": "ctrl", "esc": "escape", "return": "enter", "del": "delete",
           "windows": "win", "meta": "win", "super": "win", "cmd": "win"}


def normalize_keys(s: Any) -> str:
    """'Shift+Ctrl+s' -> 'ctrl+shift+s'. One chord only."""
    if not isinstance(s, str) or not s.strip():
        raise HarnessError("invalid_action", "keys is required, e.g. 'ctrl+s'")
    parts = [ALIASES.get(p.strip().lower(), p.strip().lower()) for p in s.split("+")]
    mods = [m for m in MODIFIERS if m in parts]
    keys = [p for p in parts if p not in MODIFIERS]
    if len(keys) > 1 or (not keys and mods != ["win"]):
        raise HarnessError("invalid_action", "use one chord with one main key, e.g. 'ctrl+s'")
    for k in keys:
        if k not in NAMED_KEYS and not (len(k) == 1 and k.isascii() and k.isalnum()):
            raise HarnessError("invalid_action", f"unsupported key '{k}'")
    return "+".join(mods + keys)


@dataclass
class Result:
    status: str                       # ok | rejected | denied | interrupted | error
    error: str = ""
    message: str = ""
    observation: Optional[Observation] = None
    changed: Optional[bool] = None
    focused: Optional[dict] = None

    def meta(self) -> dict:
        out = {"status": self.status}
        for k in ("error", "message", "changed", "focused"):
            v = getattr(self, k)
            if v not in (None, ""):
                out[k] = v
        if self.observation:
            out["observation"] = self.observation.meta()
        return out
