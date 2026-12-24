"""Queued tasks and short notes that survive a restart. A plain JSON file on this PC, nothing else."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from .models import HarnessError
from .policy import looks_secret

MAX_TASKS, MAX_NOTES, MAX_CHARS = 50, 20, 500
OPEN = ("queued", "active", "paused")


def peek(path: Path) -> list[dict]:
    """Read without taking over: another Slipstream process may own the file."""
    try:
        return [t for t in json.loads(Path(path).read_text(encoding="utf-8"))["tasks"] if isinstance(t, dict) and {"id", "title", "status", "notes"} <= set(t)]
    except (OSError, ValueError, KeyError, TypeError):
        return []


class TaskStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._lock = threading.RLock()
        self.locked = False              # true while a queued task runs, so work cannot queue more work by itself
        self.on_change = lambda: None
        self.tasks: list[dict] = peek(self.path)
        self.settle("Slipstream closed before this was finished.", queued=True)      # nothing old starts by itself

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"tasks": self.tasks}, indent=1, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)       # never leaves a half-written file
        self.on_change()

    @staticmethod
    def _clean(text, what: str) -> str:
        text = " ".join(str(text or "").split())[:MAX_CHARS]
        if not text:
            raise HarnessError("bad_params", f"A {what} is required.")
        if looks_secret(text):
            raise HarnessError("blocked", "That looks like a card number or access key, so it was not saved.")
        return text

    def _get(self, task_id: str) -> dict:
        for t in self.tasks:
            if t["id"] == task_id:
                return t
        raise HarnessError("unknown_task", f"No task '{task_id}'. List them first.")

    def view(self) -> list[dict]:
        with self._lock:
            return [{**t, "notes": list(t["notes"])} for t in self.tasks]

    def add(self, title: str) -> dict:
        with self._lock:
            if self.locked:
                raise HarnessError("not_now", "A queued task cannot queue more. Only the user's own message can.")
            title = self._clean(title, "title")
            finished = [t for t in self.tasks if t["status"] not in OPEN]
            if len(self.tasks) >= MAX_TASKS:
                if not finished:
                    raise HarnessError("too_many_tasks", f"At most {MAX_TASKS} unfinished tasks.")
                self.tasks.remove(finished[0])
            n = max([int(t["id"][1:]) for t in self.tasks if t["id"][1:].isdigit()] or [0]) + 1
            t = {"id": f"t{n}", "title": title, "status": "queued", "notes": [], "added": time.strftime("%Y-%m-%d %H:%M")}
            self.tasks.append(t)
            self._save()
            return dict(t)

    def set(self, task_id: str, status: str, note: str = "") -> dict:
        with self._lock:
            t = self._get(task_id)
            if note:
                self._note(t, note)
            t["status"] = status
            self._save()
            return dict(t)

    def _note(self, t: dict, note: str) -> None:
        t["notes"] = (t["notes"] + [self._clean(note, "note")])[-MAX_NOTES:]

    def note(self, task_id: str, note: str) -> dict:
        with self._lock:
            t = self._get(task_id)
            self._note(t, note)
            self._save()
            return dict(t)

    def remove(self, task_id: str) -> None:
        with self._lock:
            self.tasks.remove(self._get(task_id))
            self._save()

    def unfinished(self) -> list[dict]:
        return [t for t in self.view() if t["status"] in OPEN]

    def settle(self, why: str, queued: bool = False) -> None:
        """Nobody is working any more, so nothing may still claim to be active."""
        with self._lock:
            stuck = [t for t in self.tasks if t["status"] == "active"]
            for t in stuck:
                self._note(t, why)
            if queued:
                stuck += [t for t in self.tasks if t["status"] == "queued"]
            for t in stuck:
                t["status"] = "paused"
            if stuck:
                self._save()

    def next(self) -> dict | None:
        with self._lock:
            return next((dict(t) for t in self.tasks if t["status"] == "queued"), None)

    def clear(self) -> None:
        with self._lock:
            self.tasks = []
            self._save()

    def brief(self) -> str:
        """Unfinished work, for a Claude that has just started."""
        rows = [f"- {t['id']} [{t['status']}] {t['title']}" + (f" (last note: {t['notes'][-1]})" if t["notes"] else "")
                for t in self.view() if t["status"] in OPEN][:12]
        return "Unfinished tasks saved from earlier. Continue one only if the user asks:\n" + "\n".join(rows) if rows else ""
