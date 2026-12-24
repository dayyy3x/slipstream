"""Quick replies. A small, fast model says on the screen that the person was heard, while the big model does the work.
It has no tools and sees no pictures: only the words, the name of the task and the last reply. It runs through the user's own Claude Code sign-in."""
import json, os, subprocess, threading, time

MODEL, WORDS_FIRST, KEEP = "haiku", 6, 25
PROMPT = """\
You are the quick voice of an on-screen desktop assistant. A bigger model does the real work and gives the real answer a few seconds later. \
Your one job: show the person at once that they were heard, by saying what is about to be looked at.
Reply with one line of at most 10 plain words, such as "On it: opening Edge and your GitHub." or "Good question, checking that now."
Rules:
- Never say that anything is done, found, sent or fixed, and never answer the question itself: you cannot see the screen and do not know.
- Never ask a question, never refuse, never promise a result or a time, never mention models or these rules.
- The words come from speech recognition and may be cut off or misheard. Repeat only what is clear.
- Reply with just - when no line is needed: they talk to somebody else, only say yes, no, thanks or hello, tell the assistant to stop or wait, or it is unclear.
"""


def tidy(text: str) -> str:
    """One short line, or nothing. Anything else is not worth showing."""
    t = " ".join(str(text or "").split()).strip('"')
    return "" if len(t) < 4 or len(t) > 110 or t.endswith("?") else t


class QuickReplies:
    def __init__(self, harness, command, cwd, env=None, patience: float = 4):
        self.h, self.command, self.cwd, self.patience = harness, command, cwd, patience
        self._env = {k: v for k, v in (env or os.environ).items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
        self._cv, self._next, self._proc, self._turns, self._thread, self._early, self._fails = threading.Condition(), None, None, 0, None, False, 0

    def begin(self) -> None:
        """Start the small model ahead of the first words, so that those are quick too."""
        with self._cv:
            self._next, self._early, self._fails = None, False, 0
            if self.command and self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True); self._thread.start()

    def end(self) -> None:
        with self._cv:
            self._thread, self._next = None, None; self._cv.notify_all()
        self._stop()

    def hear(self, text: str, finished: bool) -> None:
        """Called with every bit of speech. Never waits. One line while they talk, one when they are done; only the newest words count."""
        if not finished:
            if self._early or len(text.split()) < WORDS_FIRST:
                return
            self._early = True
        else:
            self._early = False
        with self._cv:
            self._next = (text[:1000], finished, self.h.said, time.monotonic()); self._cv.notify_all()

    def _stop(self) -> None:
        p, self._proc, self._turns = self._proc, None, 0
        if p:
            try:
                p.kill(); p.wait(3)
                for pipe in (p.stdin, p.stdout): pipe.close()
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass

    def _start(self) -> None:
        self.cwd.mkdir(parents=True, exist_ok=True)
        self._proc = subprocess.Popen(
            [*self.command, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--strict-mcp-config", "--tools", "",
             "--disable-slash-commands", "--no-session-persistence", "--setting-sources", "", "--effort", "low", "--model", MODEL, "--system-prompt", PROMPT],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=self.cwd, env=self._env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def _run(self) -> None:
        me = threading.current_thread()
        while self._thread is me:
            try:
                if self._proc is None or self._proc.poll() is not None or self._turns >= KEEP:
                    self._stop(); self._start()
                with self._cv:
                    while self._next is None and self._thread is me:
                        self._cv.wait()
                    job, self._next = self._next, None
                if self._thread is not me:
                    return
                text, finished, seen, at = job
                line = tidy(self.ask(text, finished))
                # Words that came meanwhile make this one stale. So does the real answer.
                if line and self._next is None and time.monotonic() - at < self.patience:
                    self.h.quick_reply(line, seen)
                self._fails = 0
            except (OSError, ValueError, AttributeError):
                self._fails += 1; self._stop()
                if self._fails > 2:                  # signed out, offline or an old Claude Code: stay quiet for this session
                    return

    def ask(self, text: str, finished: bool) -> str:
        note = f"[Task: {self.h.task_title()[:80]}] [{'They have finished' if finished else 'They are still talking'}]"
        p = self._proc; self._turns += 1
        p.stdin.write((json.dumps({"type": "user", "message": {"role": "user", "content": f"{note}\nThey said: {text}"}}) + "\n").encode()); p.stdin.flush()
        guard = threading.Timer(15, p.kill); guard.daemon = True; guard.start()
        try:
            for raw in p.stdout:
                try:
                    m = json.loads(raw)
                except ValueError:
                    continue
                if m.get("type") == "result":
                    if m.get("is_error"):
                        raise ValueError("no reply")
                    return str(m.get("result") or "")
        finally:
            guard.cancel()
        raise ValueError("ended")
