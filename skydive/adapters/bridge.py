"""Connects the desktop app to Claude through the user's own Claude Code sign-in.

A composer message starts a Claude turn directly, so nothing polls while idle.
Claude gets only the harness tools, over a private pipe that needs a random key.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
from multiprocessing.connection import AuthenticationError, Client, Listener
from pathlib import Path

from ..harness.models import HarnessError
from .coordinator import Coordinator
from .mcp_server import INSTRUCTIONS, Server

ROOT = Path(__file__).resolve().parents[2]
HIDDEN = {"skydive_session_end", "skydive_wait_for_user"}
PROMPT = """\
You are the assistant inside Slipstream, a small Windows app. The user talks to you through its on-screen composer; \
each user message comes from there and the session is already started. A note with each message says what you can see: \
the built-in practice page, or the user's real screen. Only the user can change that, from the Slipstream menu. For a request with clearly independent parts you may use \
skydive_delegate to split it between workers; do small jobs yourself. After workers finish, observe and verify before \
reporting, and say plainly if any part failed. Reply with skydive_say in one or two short sentences: replies are on-screen text, never a voice. \
Draw or write on the overlay when it helps. Observe before acting. When you are finished, just end your turn: the \
user's next message reaches you automatically.

""" + INSTRUCTIONS[INSTRUCTIONS.index("- `user_messages`"):]
WHERE = {"practice": "You can see and control only the practice page.",
         "desktop": "You can see the user's real screen and use apps they approve.",
         "view": "You can see the user's real screen but not control it. Point, draw and explain."}


def find_claude():
    p = shutil.which("claude")
    if p and p.lower().endswith(".exe"):
        return [p]
    exe = Path.home() / ".local" / "bin" / "claude.exe"
    return [str(exe)] if exe.exists() else None


class _PipeOut:
    """Lets the MCP server write whole lines to the pipe as if it were stdout."""

    def __init__(self, conn): self.conn = conn
    def write(self, b): self.conn.send_bytes(b)
    def flush(self): pass


class Channel:
    """One private pipe with its own key, serving the harness tools to one Claude process."""

    def __init__(self, harness, hidden, agent_id=None, coordinator=None):
        self.h, self.opts = harness, dict(hidden=hidden, agent_id=agent_id, coordinator=coordinator)
        self.key = secrets.token_bytes(32)
        self.addr = r"\\.\pipe\slipstream-" + secrets.token_hex(12)
        self.server = None
        self.closed = False
        self._listener = Listener(self.addr, "AF_PIPE", authkey=self.key)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while not self.closed:
            try:
                conn = self._listener.accept()
            except (AuthenticationError, EOFError, OSError):
                if self.closed:
                    return
                continue
            if self.closed:
                conn.close()
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn) -> None:
        def lines():
            while True:
                try:
                    yield conn.recv_bytes()
                except (EOFError, OSError):
                    return
        self.server = Server(self.h, None, _PipeOut(conn), owns_session=False, **self.opts)
        self.server.serve(lines())
        conn.close()

    def cancel(self) -> None:
        """Takes no more calls, ends the ones under way and releases input. Never waits."""
        self.closed = True
        if self.server:
            self.server.cancel_all()

    def close(self) -> None:
        self.cancel()
        def wake():                          # ends the waiting accept
            try:
                Client(self.addr, "AF_PIPE", authkey=self.key).close()
            except (AuthenticationError, EOFError, OSError):
                pass
        t = threading.Thread(target=wake, daemon=True)
        t.start()
        t.join(.5)                           # if a worker's connection took that accept, nobody answers this one
        self._listener.close()


class ClaudeBridge:
    def __init__(self, harness, command=None, env=None, stop_grace: float = 4):
        self.h = harness
        self.command = command or find_claude()
        self.stop_grace = stop_grace
        self._env = {k: v for k, v in (env or os.environ).items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
        self._lock = threading.RLock()
        self._proc = None
        self._told = False
        self._turn = 0
        self.busy = False
        self.closed = False
        self._queued = None              # the queued task this turn is for, if any
        harness.pushes_messages = True
        self.coordinator = Coordinator(harness, self._spawn)
        self._channel = Channel(harness, HIDDEN, coordinator=self.coordinator)

    @property
    def _server(self):
        return self._channel.server

    # ---------------------------------------------------------- Claude side
    def signed_in(self) -> bool:
        """Asks the CLI. Never reads or stores credentials itself."""
        try:
            r = subprocess.run([*self.command, "auth", "status"], capture_output=True, timeout=20, env=self._env,
                               stdin=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
            return bool(json.loads(r.stdout).get("loggedIn"))
        except (OSError, ValueError, subprocess.TimeoutExpired):
            return False

    def problem(self) -> str:
        if not self.command:
            return "Claude Code was not found on this PC, so there is nobody to answer yet."
        if not self.signed_in():
            return "Claude needs you to sign in. Click the logo, then Sign in to Claude."
        return ""

    def _spawn(self, prompt, hidden, agent_id, model=""):
        channel = Channel(self.h, hidden, agent_id)
        try:
            return self._launch(prompt, channel, model), channel
        except OSError:
            channel.close()
            raise

    def _launch(self, prompt, channel, model=""):
        cwd = self.h.config.state_dir / "claude"
        cwd.mkdir(parents=True, exist_ok=True)
        config = {"mcpServers": {"skydive": {
            "command": sys.executable, "args": ["-I", str(ROOT / "launch.py"), "--proxy"],
            "env": {"SLIPSTREAM_PIPE": "${SLIPSTREAM_PIPE}", "SLIPSTREAM_KEY": "${SLIPSTREAM_KEY}"}}}}
        return subprocess.Popen(
            [*self.command, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
             "--mcp-config", json.dumps(config), "--strict-mcp-config", "--tools", "", "--allowedTools", "mcp__skydive",
             "--disable-slash-commands", "--no-session-persistence", "--append-system-prompt", prompt,
             *(["--model", model] if model else [])],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, cwd=cwd,
            env={**self._env, "SLIPSTREAM_PIPE": channel.addr, "SLIPSTREAM_KEY": channel.key.hex()},
            creationflags=subprocess.CREATE_NO_WINDOW)

    def _start(self) -> None:
        self._proc = self._launch(PROMPT, self._channel)
        threading.Thread(target=self._read, args=(self._proc,), daemon=True).start()

    def _write(self, m: dict) -> None:
        self._proc.stdin.write((json.dumps(m) + "\n").encode())
        self._proc.stdin.flush()

    def on_event(self, ev: dict) -> None:
        self.h.on_ui_event(ev)
        if ev.get("event") in ("user_message", "user_talking", "limit_reset"):
            self.pump()
        elif ev.get("event") in ("stop", "ui_closed"):
            self.interrupt()
            self.h.tasks.settle("Stopped by the user.", queued=True)      # Stop stops the queue too

    def pump(self) -> None:
        """Start a turn for waiting messages. Mid-turn, tool results deliver them instead."""
        with self._lock:
            if self.busy or self.closed:
                return
            messages = self.h.drain_messages()
            self._queued = None
            if not messages:
                task = self.h.tasks.next() if self.h.active and self.h.control == "running" else None
                if not task:
                    return
                self._queued = task["id"]
                self.h.tasks.set(task["id"], "active")
                notes = " Notes: " + " | ".join(task["notes"]) if task["notes"] else ""
                messages = [{"text": f"Now do queued task {task['id']}: {task['title']}.{notes}"}]
            self.h.tasks.locked = bool(self._queued)
            self.busy = True
            self._turn += 1
        threading.Thread(target=self._begin, args=(messages,), daemon=True).start()

    def _begin(self, messages) -> None:
        try:
            if self._proc is None or self._proc.poll() is not None:
                why = self.problem()
                if why:
                    return self._end(why + " Your message was not sent.")
                self._told = False
                self._start()
            first = not self._told
            self._told = True
            self.fresh_budget()
            self.coordinator.new_request()
            if self._server:
                self._server.said = False
            self.h.ui.status("working")
            self.h.driver.show()
            self._write({"type": "user", "message": {"role": "user", "content": [
                {"type": "text", "text": "\n".join(m["text"] + (" [unsure: speech that may be misheard]" if m.get("unsure") else "") + (" [still_talking]" if m.get("still_talking") else " [finished]" if m.get("finished") else "") for m in messages)},
                {"type": "text", "text": self._context(first)}]}})
        except (OSError, ValueError, HarnessError) as e:
            self._end(f"Claude could not be started ({type(e).__name__}). Your message was not sent.")

    def _context(self, first: bool) -> str:
        """A note from Slipstream itself, sent after the user's own words."""
        out = "[From Slipstream] " + WHERE["view" if self.h.view_only else self.h.driver.surface]
        if first and (saved := self.h.tasks.brief()):
            out += "\n" + saved
        if first and (names := self.h.lessons.routines()):
            out += "\nThe user's saved routines (skydive_routines): " + ", ".join(names)
        return out

    def fresh_budget(self) -> None:
        """Limits apply per request, since the app may stay open all day."""
        self.h.budget, self.h.limited = self.h._new_budget(), ""

    def _end(self, hint: str = "") -> None:
        self.coordinator.stop()          # workers never run on without a lead
        if self._queued and self.h.control == "running":
            self.h.tasks.settle("The turn ended before this was marked done." if not hint else hint)
        elif hint:
            self.h.tasks.settle(hint, queued=True)       # do not burn through the queue while Claude is unavailable
        self.h.rest()                    # the bar must not say that work goes on
        with self._lock:
            self.busy = False
        if self.h.control == "running":
            self.h.ui.status(*(("budget", self.h.limited) if self.h.limited else ("idle", hint)))
        self.pump()

    def _read(self, proc) -> None:
        for raw in proc.stdout:
            try:
                m = json.loads(raw)
            except ValueError:
                continue
            if m.get("type") == "system" and m.get("subtype") == "init":
                bad = [s for s in m.get("mcp_servers", []) if s.get("status") in ("failed", "needs-auth")]
                if bad:
                    self.h.log.add("bridge_tools_failed", detail=str(bad))
            elif m.get("type") == "result" and self.busy:
                text = str(m.get("result") or "")
                self.h.log.add("claude_turn", ok=not m.get("is_error"), cost_usd=m.get("total_cost_usd"))
                if m.get("is_error"):
                    login = "authenticate" in text.lower() or "log in" in text.lower() or "/login" in text
                    if login or self.h.control == "running":     # an interrupted turn keeps its process and memory
                        proc.kill()      # a fresh process picks up a new sign-in
                        proc.wait(5)
                    if self.h.control == "running":
                        self._end("Claude needs you to sign in. Click the logo, then Sign in to Claude." if login
                                  else "Claude could not finish: " + text[:140])
                    else:
                        self._end()
                else:
                    if text and not (self._server and self._server.said) and self.h.control == "running":
                        self.h.say(text[:600])
                    self._end()
        proc.wait()                      # fully gone before the next message can start a new one
        for pipe in (proc.stdin, proc.stdout):
            try:
                pipe.close()
            except OSError:
                pass
        with self._lock:
            crashed = self.busy and proc is self._proc and not self.closed
        if crashed:
            self._end("Claude stopped unexpectedly. Send your message again.")

    def interrupt(self) -> None:
        """Stop Claude's own turn too, not just the mouse. Ends the process if it does not comply."""
        self.coordinator.stop()
        with self._lock:
            if not self.busy or self._proc is None:
                return
            proc, turn = self._proc, self._turn
        try:
            self._write({"type": "control_request", "request_id": secrets.token_hex(6), "request": {"subtype": "interrupt"}})
        except (OSError, ValueError):
            pass

        def force():
            if self.busy and self._turn == turn and proc.poll() is None:
                proc.kill()
        t = threading.Timer(self.stop_grace, force)
        t.daemon = True
        t.start()

    def close(self) -> None:
        self.closed = True
        self.coordinator.stop()
        p = self._proc
        if p and p.poll() is None:
            try:
                p.stdin.close()
                p.wait(2)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                p.kill()
        self._channel.close()


def proxy() -> None:
    """Runs inside Claude's MCP slot: copies lines between stdio and the app's pipe."""
    conn = Client(os.environ["SLIPSTREAM_PIPE"], "AF_PIPE", authkey=bytes.fromhex(os.environ["SLIPSTREAM_KEY"]))

    def down():
        try:
            while True:
                sys.stdout.buffer.write(conn.recv_bytes())
                sys.stdout.buffer.flush()
        except (EOFError, OSError):
            os._exit(0)
    threading.Thread(target=down, daemon=True).start()
    for line in sys.stdin.buffer:
        conn.send_bytes(line)
    os._exit(0)
