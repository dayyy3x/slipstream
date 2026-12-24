"""Append-only JSONL activity log with redaction."""
from __future__ import annotations

import json
import re
import threading
import time
from collections import deque
from pathlib import Path

_SECRET = [
    re.compile(r"\b(?:sk|pk|rk|ghp|gho|xox[abp])[-_][A-Za-z0-9_\-]{12,}"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]+(?:\.[A-Za-z0-9_\-]+)?"),
    re.compile(r"(?i)\b(password|passwd|pwd|secret|token|api[_ -]?key)\b\s*[:=]\s*\S+"),
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),
    re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"),
]


def redact(value):
    if isinstance(value, str):
        for p in _SECRET:
            value = p.sub("[redacted]", value)
        return value[:500]
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


class EventLog:
    def __init__(self, path: Path | None = None, keep: int = 200):
        self.path = path
        self.recent: deque = deque(maxlen=keep)
        self._lock = threading.Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, event: str, **data) -> None:
        row = {"t": round(time.time(), 3), "event": event, **redact(data)}
        with self._lock:
            self.recent.append(row)
            if self.path:
                try:
                    with self.path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(row, ensure_ascii=False) + "\n")
                except OSError:
                    pass  # logging must never break or block a safety path
