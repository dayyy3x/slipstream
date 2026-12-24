"""Standalone loop for use without Claude: observe, propose, act, verify, repeat."""
from __future__ import annotations

import json
from dataclasses import asdict

from .models import HarnessError


def run_task(harness, model, goal: str, agent_id: str = "main", record=None, wait: float = 600) -> dict:
    h = harness
    h.start(goal, agent_id)
    history: list[str] = []
    failures = 0
    text = ""
    try:
        while True:
            if h.control != "running":
                h.wait_for_user(wait)
                if h.control != "running":
                    return {"status": h.control, "reason": h.control_reason, "history": history}
            messages = h.drain_messages()
            try:
                obs = h.observe(agent_id)
            except HarnessError as e:
                if e.code in ("paused", "stopped"):
                    continue
                raise
            h.budget.check("model")
            p = model.propose(goal, history, obs, messages)
            b = h.budget
            b.model_calls += 1
            b.input_tokens += p.input_tokens
            b.output_tokens += p.output_tokens
            b.cost_usd += p.cost_usd
            if record:
                c = obs.capture
                record.write(json.dumps({"seen": [c.window_id, c.title, c.width, c.height], "proposal": asdict(p)}) + "\n")
            if p.kind == "done":
                h.finish(agent_id)
                return {"status": "done", "message": p.text, "history": history}
            if p.kind == "say":
                h.ui.say(p.text)
                history.append(f"asked user: {p.text[:120]}")
                h.wait_for_user(wait)
                with h._cv:
                    answered = bool(h._messages)
                if not answered and h.control == "running":
                    return {"status": "waiting", "message": p.text, "history": history}
                continue
            r = h.act({**p.action, "agent_id": agent_id, "frame_id": obs.frame_id}, send_image=False)
            history.append(f"{p.action.get('kind')}: {r.status} {r.error} {r.message}".strip())
            failures = 0 if r.status in ("ok", "interrupted") else failures + 1
            if failures >= 3:
                text = "Three steps in a row were refused."
                break
    except HarnessError as e:
        text = e.message
        if e.code not in ("budget_exceeded", "model_error", "replay_mismatch"):
            h.finish(agent_id, "failed")
            raise
    h.finish(agent_id, "failed")
    return {"status": "failed", "message": text, "history": history}
