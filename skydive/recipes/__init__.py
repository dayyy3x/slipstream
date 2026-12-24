"""Reviewed, parameterized workflows. They run with zero model calls and still go
through Harness.act, so approvals, lock, budget and stop apply to every step.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from ..harness.models import HarnessError


@dataclass(frozen=True)
class Recipe:
    name: str
    description: str
    params: dict                 # name -> (type, required, description)
    run: Callable


RECIPES: dict[str, Recipe] = {}


def recipe(name, description, params):
    def add(fn):
        RECIPES[name] = Recipe(name, description, params, fn)
        return fn
    return add


class Steps:
    """Helpers that stop at the first mismatch instead of guessing."""

    def __init__(self, harness, agent_id, cancelled):
        self.h, self.agent, self.cancelled = harness, agent_id, cancelled
        self.obs = None
        self.count = 0

    def look(self):
        self.obs = self.h.observe(self.agent, elements=True, cancelled=self.cancelled, send_image=False)
        return self.obs

    def find(self, name, role=None) -> dict:
        hits = [e for e in self.obs.capture.elements
                if e.get("name", "").strip() == name and (role is None or e["role"] == role)]
        if len(hits) != 1:
            raise HarnessError("recipe_mismatch", f"Expected one '{name}' control, found {len(hits)}. Nothing further was done.")
        return hits[0]

    def act(self, kind, **kw):
        self.count += 1
        r = self.h.act({"agent_id": self.agent, "frame_id": self.obs.frame_id, "kind": kind, **kw},
                       self.cancelled, send_image=False, elements=True)
        if r.status != "ok":
            raise HarnessError(r.error, f"Recipe stopped at step {self.count} ({kind}): {r.message}")
        self.obs = r.observation
        return r


def run_recipe(harness, name: str, params: dict, agent_id="main", cancelled=lambda: False) -> dict:
    r = RECIPES.get(name)
    if not r:
        raise HarnessError("unknown_recipe", f"Available recipes: {', '.join(RECIPES)}")
    if not isinstance(params, dict) or set(params) - set(r.params):
        raise HarnessError("bad_params", f"Allowed parameters: {', '.join(r.params)}")
    for key, (kind, required, _) in r.params.items():
        if key not in params:
            if required:
                raise HarnessError("bad_params", f"'{key}' is required")
        elif not isinstance(params[key], kind) or isinstance(params[key], bool):
            raise HarnessError("bad_params", f"'{key}' must be {kind.__name__}")
    steps = Steps(harness, agent_id, cancelled)
    out = r.run(steps, **params)
    return {"status": "ok", "recipe": name, "steps": steps.count, "model_calls": 0, **out}


from . import practice_form  # noqa: E402,F401  (registers itself)
