"""Configuration comes from the human (environment / extension settings), never from tools."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .models import HarnessError


def _int(env, key, default, lo, hi):
    raw = (env.get(key) or "").strip()
    if not raw or raw.startswith("${"):
        return default
    try:
        return max(lo, min(hi, int(float(raw))))
    except ValueError:
        raise HarnessError("bad_config", f"{key} must be a number")


def _bool(env, key, default):
    raw = (env.get(key) or "").strip().lower()
    if not raw or raw.startswith("${"):
        return default
    if raw in ("1", "true", "yes", "on"):
        return True
    if raw in ("0", "false", "no", "off"):
        return False
    raise HarnessError("bad_config", f"{key} must be true or false")


@dataclass
class Config:
    surface: str = "practice"            # practice | desktop
    approval_level: str = "risky"        # risky | every
    hands_off: float = 30                # after the person takes the mouse: idle seconds before carrying on
    hand_rest: float = 0.75              # moment for the hand to leave the Approve button
    yield_wait: float = 45               # how long one call waits for them before reporting back
    allow_all_apps: bool = False         # skip the first-use question per app; risky actions still ask
    off_limits: str = ""                 # apps, sites and folders Claude must leave alone, separated by commas
    notes_dir: Path | None = None        # where lessons and routines live; an Obsidian vault if there is one
    keep_replay: bool = True             # pictures of the last five sessions, on this PC only
    quick_replies: bool = True           # a small model answers at once while the big one works
    headless: bool = False
    open_with_claude: bool = False       # extension only: open the bar when Claude starts
    reduce_motion: bool = False          # also follows the Windows animation setting
    max_actions: int = 200
    max_minutes: int = 180
    max_images: int = 0                  # 0: at least 1000, and never fewer than the actions allow
    max_edge: int = 1400                 # longest screenshot side sent to the model
    frame_ttl: float = 180
    pick_quiet: float = 5                # an adjustable screenshot is taken after this many quiet seconds
    approval_timeout: float = 50
    away_wait: float = 12                # the same when the last card got no answer and nobody has touched the PC since
    search_wait: float = 2.5             # how long a page gets to answer a search before it is tried once more
    pulse_after: float = 12              # quiet seconds from Claude before the bar shows that work is still going on
    quiet_after: float = 90              # and before it stops claiming that
    settle: float = 0.35
    pictures: Path = field(default_factory=lambda: Path.home() / "Pictures" / "Slipstream")
    state_dir: Path = field(default_factory=lambda: Path.home() / ".skydive-harness")

    @classmethod
    def from_env(cls, env=os.environ) -> "Config":
        c = cls()
        # Real desktop control needs an explicit yes; anything else stays in practice.
        c.surface = "desktop" if _bool(env, "SKYDIVE_ALLOW_DESKTOP", False) else "practice"
        c.approval_level = "every" if _bool(env, "SKYDIVE_APPROVE_EVERY_ACTION", False) else "risky"
        c.allow_all_apps = _bool(env, "SKYDIVE_ALLOW_ALL_APPS", False)
        c.reduce_motion = _bool(env, "SKYDIVE_REDUCE_MOTION", False)
        c.open_with_claude = _bool(env, "SKYDIVE_OPEN_WITH_CLAUDE", False)
        c.quick_replies = _bool(env, "SKYDIVE_QUICK_REPLIES", True)
        c.headless = _bool(env, "SKYDIVE_HEADLESS", False)
        c.max_actions = _int(env, "SKYDIVE_MAX_ACTIONS", 200, 1, 5000)
        c.max_minutes = _int(env, "SKYDIVE_MAX_MINUTES", 180, 1, 720)
        c.max_images = _int(env, "SKYDIVE_MAX_IMAGES", 0, 0, 20000)
        c.off_limits = "" if (env.get("SKYDIVE_OFF_LIMITS") or "").startswith("${") else env.get("SKYDIVE_OFF_LIMITS") or ""
        c.keep_replay = _bool(env, "SKYDIVE_KEEP_REPLAY", True)
        notes = env.get("SKYDIVE_NOTES_DIR") or ""
        if notes and not notes.startswith("${"):
            c.notes_dir = Path(notes)
        elif not env.get("SKYDIVE_TEST_LEASE"):
            from .lessons import find_vault
            if vault := find_vault():
                c.notes_dir = vault / "Slipstream"
        c.hands_off = _int(env, "SKYDIVE_RESUME_AFTER", 30, 1, 120)
        d = env.get("SKYDIVE_STATE_DIR") or ""
        if d and not d.startswith("${"):
            c.state_dir = Path(d)
        return c
