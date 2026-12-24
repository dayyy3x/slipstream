"""How much of the user's own Claude plan is used, as Claude Code itself reports it with /usage.
That command answers locally: no model turn, no cost. Slipstream never reads the sign-in or talks to the service itself."""
import json, os, re, subprocess, threading, time

LINE = re.compile(r"^Current (session|week \(all models\))[^:\n]*: (\d+(?:\.\d+)?)% used", re.M)
NAMES = {"session": "5-hour", "week (all models)": "weekly"}


def parse(text: str):
    """(percent, limit name) for the limit closest to running out, or None."""
    found = [(float(p), NAMES[n]) for n, p in LINE.findall(text)]
    return max(found) if found else None


def words(percent: float, limit: str) -> str:
    step = min(100, int(percent // 5) * 5)
    return f"{step}% of your {limit} Claude limit used" if step else f"Under 5% of your {limit} Claude limit used"


class AccountUsage:
    """Pops up at the start of a session and at every further 5%, then tucks away. From 90% it stays."""

    def __init__(self, ui, command, cwd, every: float = 120, show: float = 8):
        self.ui, self.command, self.cwd, self.every, self.show = ui, command, cwd, every, show
        self._last, self._shown, self._lock, self.off = float("-inf"), None, threading.Lock(), not command

    def refresh(self, fresh: bool = False) -> None:
        if fresh:
            self._shown = None
        if self.off or time.monotonic() - self._last < (2 if fresh else self.every):
            return
        self._last = time.monotonic()
        threading.Thread(target=self._check, daemon=True).start()

    def _read(self):
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
        self.cwd.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([*self.command, "-p", "/usage", "--output-format", "json", "--no-session-persistence", "--strict-mcp-config",
                            "--tools", "", "--max-turns", "1"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, env=env,
                           cwd=self.cwd, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        m = json.loads(r.stdout)
        if m.get("num_turns") or m.get("total_cost_usd"):
            self.off = True                      # a version that treats /usage as a question: never ask again
            return None
        return parse(str(m.get("result") or ""))

    def _check(self) -> None:
        with self._lock:
            try:
                got = self._read()
            except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
                return
            if not got:
                return
            text = words(*got)
            if text == self._shown:
                return
            self._shown = text
            self.ui.usage(text)
            if got[0] < 90:
                t = threading.Timer(self.show, lambda: self._shown == text and self.ui.usage(None))
                t.daemon = True
                t.start()
