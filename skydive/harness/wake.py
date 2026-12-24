"""How a message on the bar reaches Claude after it has ended its turn. An MCP server cannot start a turn, but a chat with a shell can leave a
command running in the background and is woken when that command ends. The command waits for a flag file; the words themselves never go to disk."""
from __future__ import annotations

import time
from pathlib import Path


class Wake:
    def __init__(self, folder: Path):
        self.open, self.unread, self.listening = (folder / n for n in ("bar-open", "bar-unread", "bar-listening"))

    def command(self) -> str:
        o, u, l = (p.as_posix() for p in (self.open, self.unread, self.listening))
        return (f"while [ -e '{o}' ] && [ ! -e '{u}' ]; do touch '{l}'; sleep 1; done; rm -f '{l}'; "
                f"[ -e '{u}' ] && echo 'New message on the Slipstream bar: call skydive_wait_for_user to read it.' || echo 'The bar is closed or the message was already read.'")

    def armed(self) -> bool:
        """Somebody is waiting: the command touches its file every second."""
        try:
            return time.time() - self.listening.stat().st_mtime < 5
        except OSError:
            return False

    def _set(self, path: Path, on: bool) -> None:
        try:
            if on:
                path.parent.mkdir(parents=True, exist_ok=True); path.touch()
            else:
                path.unlink(missing_ok=True)
        except OSError:
            pass                        # the bar must work without it

    def begin(self) -> None:
        self._set(self.unread, False); self._set(self.open, True)

    def end(self) -> None:
        self._set(self.unread, False); self._set(self.open, False)

    def message(self, waiting: bool) -> None:
        self._set(self.unread, waiting)
