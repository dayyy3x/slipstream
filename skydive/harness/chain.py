"""Several steps from one thought: each names the control it wants, and it is found when it shows.

The slow part of using a screen is the trip back to the model between two clicks, not the click. A chain makes that trip once.
Every step still goes through Harness.act, so the checks, the approvals, Stop and the user's own mouse work exactly as for one step."""
from __future__ import annotations

import time

from .models import BACKGROUND_KINDS, HarnessError, Result

POINTED = {"click", "double_click", "right_click", "fill", "scroll"}
KINDS = ("click", "double_click", "right_click", "fill", "scroll", "type_text", "press_keys", "focus_window", "wait_for")
FIELDS = {"kind", "on", "role", "nth", "app", "text", "keys", "dx", "dy", "replace", "intent", "wait"}
PLAIN = {"text", "image", "group", "pane", "custom", "document"}         # usually the label inside the control that is meant
NOBODY = ("", "0", "None")
POLL = 0.12


def check(steps) -> None:
    """All of it before the first step, so a typo in the last one cannot leave the job half done."""
    if not isinstance(steps, list) or not 1 <= len(steps) <= 12:
        raise HarnessError("bad_params", "steps takes 1 to 12 steps.")
    for i, s in enumerate(steps, 1):
        bad = lambda why: HarnessError("invalid_action", f"Step {i}: {why}")
        if not isinstance(s, dict) or s.get("kind") not in KINDS:
            raise bad(f"kind must be one of {', '.join(KINDS)}.")
        if set(s) - FIELDS:
            raise bad(f"unknown fields: {sorted(set(s) - FIELDS)}")
        k = s["kind"]
        if k in ("click", "double_click", "right_click", "fill", "wait_for") and not s.get("on", "").strip():
            raise bad("on is required: the exact name of the control.")
        if k in ("type_text", "fill") and not s.get("text"):
            raise bad("text is required.")
        if k == "press_keys" and not s.get("keys"):
            raise bad("keys is required.")
        if k == "focus_window" and not s.get("app"):
            raise bad("app is required: which program's window.")


def pick(found: list, name: str, role: str = "", nth: int = 0) -> list:
    """The controls meant by a name: the exact name first, then a part of it. One that sits inside another counts once."""
    want = " ".join(name.lower().split())
    named = [(" ".join((f.get("name") or "").lower().split()), f) for f in found if f.get("w") and (not role or f.get("role") == role.lower())]
    hits = [f for n, f in named if n == want] or [f for n, f in named if len(want) > 2 and want in n]
    if not role:
        hits = [f for f in hits if f.get("role") not in PLAIN] or hits
    out: list = []
    for f in sorted(hits, key=lambda f: -f["w"] * f["h"]):
        if not any(abs(f["cx"] - o["cx"]) <= o["w"] / 2 and abs(f["cy"] - o["cy"]) <= o["h"] / 2 for o in out):
            out.append(f)
    out.sort(key=lambda f: (round(f["cy"] / 10), f["cx"]))               # reading order
    return out[nth - 1:nth] if nth else out


def run(h, steps: list, who: str = "main", cancelled=lambda: False, send_image: bool = True, window: str = "") -> tuple:
    """Returns (result, steps done). It stops at the first surprise, with a fresh picture to go on from. window: work in that one, in the background."""
    check(steps)
    if window and (no := [s["kind"] for s in steps if s["kind"] not in BACKGROUND_KINDS | {"wait_for"} or s.get("app")]):
        raise HarnessError("unsupported_action", f"{no[0]} with app or keys needs the front window. With window_id use {', '.join(sorted(BACKGROUND_KINDS))} and wait_for.")
    front, r = None, None
    for i, s in enumerate(steps):
        for again in range(3):
            try:
                r, front = _step(h, s, who, front, cancelled, window)
            except HarnessError as e:
                r = Result("rejected", e.code, e.message)
            # Refused before anything was touched, since the page was still moving: look once more. Never after a card.
            if again == 2 or r.error not in ("stale_frame", "wrong_target") or "approval" in r.message or "find" in r.message:
                break
            time.sleep(POLL)
        if r.status != "ok":
            r.message = f"Stopped at step {i + 1} ({s['kind']}{' ' + repr(s['on']) if s.get('on') else ''}): {r.message}"
            break
    done = i + (r.status == "ok")
    if r.status in ("ok", "rejected") and r.error not in ("user_message", "budget_exceeded", "no_session"):
        if r.status == "ok":
            time.sleep(h.config.settle)                                  # the last step gets the time to show what it did
        try:
            r.observation = h.observe(who, True, cancelled, send_image, window=window)
        except HarnessError as e:
            r.message = r.message or e.message
    return r, done


def _step(h, s: dict, who: str, front, cancelled, window: str = "") -> tuple:
    end = time.monotonic() + min(15, max(0, s.get("wait", 5)))
    kind, app = s["kind"], s.get("app", "").lower().removesuffix(".exe")
    if kind == "focus_window":
        at = [x for x in h.driver.windows() if x["app"].lower() == app and not h.off.hit(x.get("app"), x.get("title"))]
        if not at:
            raise HarnessError("not_found", f"No window of {app} is open. session status lists the windows.")
        f = h.observe(who, False, cancelled, False)
        r = h.act({"agent_id": who, "frame_id": f.frame_id, "kind": kind, "window_id": at[0]["window_id"], "intent": s.get("intent", "")}, cancelled, False, brisk=True)
        return r, at[0]["window_id"]
    hits, why = [], ""
    while True:
        obs = h.observe(who, False, cancelled, False, window=window)
        c = obs.capture
        ready = c.window_id not in NOBODY and (c.app.lower() == app if app else front in (None, c.window_id))
        if not ready:
            why = f"{app} did not come to the front; {c.app or 'nothing'} is there" if app else f"another window came to the front ({c.app})"
        elif not s.get("on"):
            break
        else:
            hits = pick(h.driver.find(c.window_id, s["on"]), s["on"], s.get("role", ""), s.get("nth", 0))
            if len(hits) > 1:
                raise HarnessError("ambiguous", f"{len(hits)} controls are called that: " + ", ".join(
                    f"{n}. {f['role']} {f['name'][:40]!r}" for n, f in enumerate(hits[:6], 1)) + ". Add role or nth.")
            if hits and _uncovered(h, c.window_id, hits[0], bool(window)):
                break
            why = "something covers it" if hits else "it did not show in the window"
        if time.monotonic() > end:
            raise HarnessError("not_found", f"I could not find it in time: {why}.")
        time.sleep(POLL)
        h._gate(cancelled, bool(window))
        if h._messages and not h._known:
            raise HarnessError("user_message", "The user just spoke. Read their message before going on.")
    if kind == "wait_for":
        return Result("ok"), c.window_id
    a = {k: s[k] for k in ("text", "keys", "dx", "dy", "replace", "intent") if k in s}
    if kind in POINTED:
        x, y = (hits[0]["cx"], hits[0]["cy"]) if hits else (c.origin_x + c.width * c.scale_x / 2, c.origin_y + c.height * c.scale_y / 2)
        a["x"], a["y"] = (x - c.origin_x) / c.scale_x - 0.5, (y - c.origin_y) / c.scale_y - 0.5
        if hits:                       # known by name, so a page that moves a little does not stop the step
            f = hits[0]
            obs.known = [{"name": f["name"], "role": f["role"], "x": a["x"], "y": a["y"], "w": f["w"] / c.scale_x, "h": f["h"] / c.scale_y}]
    return h.act({**a, "agent_id": who, "frame_id": obs.frame_id, "kind": kind}, cancelled, False, brisk=True), c.window_id


def _uncovered(h, window: str, f: dict, bg: bool = False) -> bool:
    """Nobody has seen this spot, so make sure that it is the named control and not something on top of it."""
    t = h.driver.describe_in(window, f["cx"], f["cy"]) if bg else h.driver.describe_point(f["cx"], f["cy"])
    a, b = (t.name or "").lower(), (f["name"] or "").lower()
    return t.window_id == window and (not a or a in b or b in a or t.role == f["role"] == "edit")
