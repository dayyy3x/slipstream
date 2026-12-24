"""Step, time, image and spend limits. The run stops at the limit."""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from .models import HarnessError


@dataclass
class Budget:
    max_actions: int = 200
    max_images: int = 1000
    max_seconds: float = 3 * 3600
    max_model_calls: int = 60
    max_cost_usd: float = 1.0
    actions: int = 0
    images: int = 0
    image_bytes: int = 0
    model_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    started: float = field(default_factory=time.monotonic)

    def check(self, about_to: str = "") -> None:
        over, where = None, ""
        if time.monotonic() - self.started >= self.max_seconds:
            over, where = f"its {self.max_seconds / 60:.0f} minutes", "Time limit per session"
        elif about_to == "action" and self.actions >= self.max_actions:
            over, where = f"all {self.max_actions} of its actions", "Action limit per session"
        elif about_to == "image" and self.images >= self.max_images:
            over, where = f"all {self.max_images} of its pictures of the screen", "Picture limit per session"
        elif about_to == "model" and self.model_calls >= self.max_model_calls:
            over = f"all {self.max_model_calls} of its model calls"
        elif about_to == "model" and self.cost_usd >= self.max_cost_usd:
            over = f"its budget of ${self.max_cost_usd:.2f}"
        if over:
            raise HarnessError("budget_exceeded", f"Limit reached: this session has used {over}. Nothing is broken. Press “Reset limit” on the bar and I go on from here; a new session also starts from zero." +
                               (f" To raise it: Claude app, Settings, Extensions, Slipstream, “{where}”. The new number counts once Slipstream has restarted." if where else ""))

    def again(self) -> "Budget":
        """The same limits, with every counter at zero."""
        return Budget(self.max_actions, self.max_images, self.max_seconds, self.max_model_calls, self.max_cost_usd)

    def report(self) -> dict:
        return {
            "actions": [self.actions, self.max_actions],
            "images": [self.images, self.max_images],
            "image_bytes": self.image_bytes,
            "seconds": [round(time.monotonic() - self.started), round(self.max_seconds)],
            "model_calls": self.model_calls,
            "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 4),
        }
