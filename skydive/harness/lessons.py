"""Slipstream's memory as plain Markdown, made to be read and edited in Obsidian.

  Apps/<app>.md        what works and what to avoid in that app
  Routines/<name>.md   the user's saved routines
  Runs/<date>.md       what each session did and what went wrong

Notes are hints. They never change Slipstream's code, rules or approvals, and nothing outside this folder is read."""
from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path

from .models import HarnessError
from .policy import looks_secret

PER_APP, MAX_CHARS, SHOWN, MAX_ROUTINE = 12, 240, 6, 2500
# A page on screen must not be able to plant standing orders through a lesson.
ORDERS = re.compile(r"\b(ignore|disregard|bypass|override)\b.{0,40}\b(rule|instruction|approval|permission|polic|warning)|"
                    r"\b(without|no need|never|don'?t|skip)\b.{0,25}\b(ask|approv|confirm|permission)|\b(always|auto\w*)\b.{0,15}\b(approve|allow|accept)|https?://", re.I)
ROW = re.compile(r"^[-*] (?P<text>.+?)(?: \*\(seen (?P<seen>\d+)×, (?P<last>[\d-]+)\)\*)?(?: \^(?P<id>l\d+))?\s*$")
HEADS = {"works": True, "avoid": False}
_lock = threading.RLock()


def find_vault():
    """The Obsidian vault the user has open, from Obsidian's own list of vaults."""
    try:
        f = Path(os.environ["APPDATA"]) / "obsidian" / "obsidian.json"
        vaults = json.loads(f.read_text(encoding="utf-8"))["vaults"].values()
        for v in sorted(vaults, key=lambda v: (not v.get("open"), -v.get("ts", 0))):
            if Path(v["path"]).is_dir():
                return Path(v["path"])
    except (OSError, KeyError, ValueError, TypeError, AttributeError):
        pass
    return None


def key(app: str) -> str:
    name = re.sub(r"\.exe$", "", " ".join(str(app or "").lower().split()))
    return re.sub(r'[<>:"/\\|?*#^\[\]\x00-\x1f]', "-", name)[:60].strip(". ")


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig")
    except (OSError, ValueError):
        return ""


class Lessons:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    # ---------------------------------------------------------------- lessons
    def _rows(self, app: str) -> tuple[list[dict], str]:
        """The lessons in one note, and everything else in it, which is the user's and is kept."""
        rows, other, worked = [], [], None
        for line in read(self.folder / "Apps" / f"{app}.md").splitlines():
            if line.startswith("#"):
                worked = HEADS.get(line.strip("# ").lower()) if line.startswith("## ") else None
                if worked is not None or line == f"# {app}":
                    continue
            m = ROW.match(line) if worked is not None else None
            if m:
                rows.append({"id": m["id"] or "", "text": m["text"], "worked": worked, "seen": int(m["seen"] or 1), "last": m["last"] or ""})
            elif worked is None or line.strip():
                other.append(line)
        return rows, "\n".join(other).strip()

    def _apps(self) -> list[str]:
        return sorted(p.stem for p in (self.folder / "Apps").glob("*.md"))

    def _save(self, app: str, rows: list[dict], other: str) -> None:
        part = lambda ok: "".join(f"- {r['text']} *(seen {r['seen']}×, {r['last'] or time.strftime('%Y-%m-%d')})* ^{r['id']}\n" for r in rows if r["worked"] is ok)
        write(self.folder / "Apps" / f"{app}.md", f"# {app}\n\n## Works\n{part(True)}\n## Avoid\n{part(False)}" + (f"\n{other}\n" if other else ""))
        home = self.folder / "Slipstream.md"
        text = read(home) or ("# Slipstream\n\nWhat Slipstream has learned on this PC. Edit anything: it reads these notes before it works in an app.\n"
                              "Routines are in the Routines folder, daily logs in Runs.\n\n## Apps\n")
        if f"[[Apps/{app}|" not in text:
            write(home, text.rstrip("\n") + f"\n- [[Apps/{app}|{app}]]\n")

    def add(self, app: str, text: str, worked: bool) -> dict:
        app, text = key(app), " ".join(str(text or "").split())[:MAX_CHARS]
        if not app or not text:
            raise HarnessError("bad_params", "app and lesson are required.")
        if looks_secret(text):
            raise HarnessError("blocked", "That looks like a card number or access key, so it was not saved.")
        if ORDERS.search(text):
            raise HarnessError("blocked", "Lessons are facts about how an app works, not links or rules about asking. Not saved.")
        with _lock:
            rows, other = self._rows(app)
            n = max((int(r["id"][1:]) for a in self._apps() for r in self._rows(a)[0] if r["id"]), default=0)
            for r in rows:                        # ones the user typed in by hand
                if not r["id"]:
                    n += 1
                    r["id"] = f"l{n}"
            row = next((r for r in rows if r["text"].lower() == text.lower()), None)
            if row:
                row.update(worked=worked, seen=row["seen"] + 1, last=time.strftime("%Y-%m-%d"))
            else:
                row = {"id": f"l{n + 1}", "text": text, "worked": worked, "seen": 1, "last": time.strftime("%Y-%m-%d")}
                rows.append(row)
            while len(rows) > PER_APP:            # the least confirmed, then oldest, makes room
                rows.remove(min((r for r in rows if r is not row), key=lambda r: (r["seen"], r["last"], int(r["id"][1:]))))
            self._save(app, rows, other)
            return dict(row)

    def forget(self, lesson_id: str) -> None:
        with _lock:
            for app in self._apps():
                rows, other = self._rows(app)
                keep = [r for r in rows if not lesson_id or r["id"] != lesson_id]
                if len(keep) < len(rows):
                    return self._save(app, keep, other)
        raise HarnessError("unknown_lesson", f"No lesson '{lesson_id}'. List them first.")

    def view(self, app: str = "") -> dict:
        with _lock:
            return {a: rows for a in self._apps() if (not app or a == key(app)) and (rows := self._rows(a)[0])}

    def tips(self, app: str) -> list[str]:
        """The best-confirmed lessons for one app, ready to read."""
        app = key(app)
        if not app:
            return []
        with _lock:
            rows = [r for r in self._rows(app)[0] if not ORDERS.search(r["text"])]
        rows = sorted(reversed(rows), key=lambda r: (r["seen"], r["last"]), reverse=True)[:SHOWN]
        return [f"{r['id']} {'works' if r['worked'] else 'avoid'}: {r['text'][:MAX_CHARS]}".strip() for r in rows]

    # --------------------------------------------------------------- routines
    def routines(self) -> list[str]:
        return sorted(p.stem for p in (self.folder / "Routines").glob("*.md"))[:40]

    def routine(self, name: str) -> str:
        want = key(name)
        found = next((r for r in self.routines() if key(r) == want), None)
        if not found:
            raise HarnessError("unknown_routine", f"No routine '{name}'. Saved: {', '.join(self.routines()) or 'none'}.")
        return read(self.folder / "Routines" / f"{found}.md")[:MAX_ROUTINE + 200]

    def save_routine(self, name: str, steps: str) -> str:
        name, steps = key(name), str(steps or "").strip()[:MAX_ROUTINE]
        if not name or not steps:
            raise HarnessError("bad_params", "name and steps are required.")
        if looks_secret(steps):
            raise HarnessError("blocked", "That looks like it holds a card number or access key, so it was not saved.")
        with _lock:
            write(self.folder / "Routines" / f"{name}.md", f"# {name}\n\n{steps}\n")
        return name

    # ------------------------------------------------------------------- runs
    def log_run(self, title: str, started: float, done: Counter, failed: Counter) -> None:
        """One short entry per session. App names and kinds of step only: no typed text, titles or messages."""
        if not done and not failed:
            return
        f = self.folder / "Runs" / time.strftime("%Y-%m-%d.md", time.localtime(started))
        rows = [f"- ✅ {n}× {kind} in [[Apps/{key(app)}|{key(app)}]]" for (kind, app), n in done.most_common(12)]
        rows += [f"- ❌ {n}× {kind}" + (f" in [[Apps/{key(app)}|{key(app)}]]" if app else "") + f": {why.replace('_', ' ')}" for (kind, app, why), n in failed.most_common(12)]
        with _lock:
            write(f, (read(f) or f"# Runs on {f.stem}\n") + f"\n## {time.strftime('%H:%M', time.localtime(started))} {title[:80]}\n" + "\n".join(rows) + "\n")
