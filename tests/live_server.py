"""Test-only server: practice page, no overlay, and one simulated composer message after the first look."""
import sys, tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from skydive.adapters.mcp_server import Server
from skydive.app import build
from skydive.harness.config import Config

out = sys.stdout.buffer; sys.stdout = sys.stderr
h = build(Config(headless=True, state_dir=Path(tempfile.gettempdir()) / "skydive-live-test"))
real, sent = h.observe, []
def observe(*a, **k):
    r = real(*a, **k)
    if not sent:
        sent.append(1); h.on_ui_event({"event": "user_message", "text": "Actually, use the name Grace Hopper instead.", "source": "voice"})
    return r
h.observe = observe
Server(h, None, out).serve(sys.stdin.buffer)
