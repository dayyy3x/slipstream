import os, sys, tempfile, threading, time, unittest
from multiprocessing.connection import AuthenticationError, Client as Pipe
from pathlib import Path
from fakes import Config, FakeUI, make
from skydive import launcher
from skydive.adapters.bridge import ClaudeBridge
from skydive.drivers.browser import BrowserDriver

FAKE = [sys.executable, str(Path(__file__).with_name("fake_claude.py"))]


class UI(FakeUI):
    def __init__(self): super().__init__(); self.said = []
    def say(self, text, stay=False): self.said.append(text)
    def text(self, **kw): self.said.append(kw["text"]); return {}
    def hints(self): return " | ".join(c[2] for c in self.calls if c[0] == "status")


def until(fn, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn(): return True
        time.sleep(.03)
    return False


class Bridge(unittest.TestCase):
    def setUp(self):
        self.ui = UI(); self.h, self.d = make(ui=self.ui); self.h.config.state_dir = Path(tempfile.mkdtemp(prefix="slip-"))
        self.b = ClaudeBridge(self.h, FAKE, {**os.environ, "FAKE_SIGNED_IN": "1"}, stop_grace=.6); self.ui.on_event = self.b.on_event

    def tearDown(self): self.b.close()
    def send(self, text): self.b.on_event({"event": "user_message", "text": text})
    def idle(self, s=12): self.assertTrue(until(lambda: not self.b.busy, s))

    def test_message_starts_a_turn_that_acts_and_speaks(self):
        self.send("name Ada"); self.idle()
        self.assertEqual((self.d.values["Full name"], self.ui.said), ("Ada", ["Typed it."]))
        self.send("hello"); self.idle()                                   # same process, silent turn is spoken
        self.assertEqual(self.ui.said[-1], "plain answer")

    def test_message_during_a_turn_reaches_it(self):
        self.send("listen"); time.sleep(1); self.send("the blue one"); self.idle()
        self.assertEqual(self.ui.said, ["heard the blue one"])

    def test_stop_ends_the_turn_and_next_message_works(self):
        self.send("long"); self.assertTrue(until(lambda: self.b._server)); time.sleep(.4)
        self.b.on_event({"event": "stop"}); self.idle(5)
        self.assertEqual((self.h.control, self.ui.said, self.b._proc.poll()), ("stopped", [], None))
        self.send("stubborn"); time.sleep(.3); self.b.on_event({"event": "stop"}); self.idle(5)
        self.assertIsNotNone(self.b._proc.poll())                          # did not comply, so it was ended
        self.send("hello"); self.idle(); self.assertEqual(self.ui.said, ["plain answer"])

    def test_crash_and_expired_login_are_explained_and_recover(self):
        self.send("crash"); self.idle(); self.assertIn("stopped unexpectedly", self.ui.hints())
        self.send("expired"); self.idle(); self.assertIn("sign in", self.ui.hints())
        self.send("hello"); self.idle(); self.assertEqual(self.ui.said, ["plain answer"])

    def test_signed_out_and_missing(self):
        self.b._env["FAKE_SIGNED_IN"] = "0"; self.send("hello"); self.idle()
        self.assertIn("not sent", self.ui.hints()); self.assertIsNone(self.b._proc)
        self.b.command = None; self.assertIn("not found", self.b.problem())

    def test_only_harness_tools_and_key_required(self):
        self.send("tools"); self.idle(); tools = self.ui.said[0].split()
        self.assertIn("skydive_act", tools); self.assertNotIn("skydive_session_end", tools)
        with self.assertRaises(AuthenticationError): Pipe(self.b._channel.addr, "AF_PIPE", authkey=b"wrong")


class App(unittest.TestCase):
    def test_app_stays_in_practice_and_runs_demo(self):
        os.environ["SKYDIVE_ALLOW_DESKTOP"] = "true"                      # must be ignored by the shortcut
        ui, got = UI(), {}
        def ready(h, b, q): got.update(h=h); q.put({"event": "menu", "item": "demo"})
        t = threading.Thread(target=launcher.run, kwargs=dict(bridge_command=FAKE, headless=True, ui=ui, ready=ready,
                             config=Config.from_env({**os.environ, "SKYDIVE_STATE_DIR": tempfile.mkdtemp(prefix="slip-")})))
        t.start()
        try:
            self.assertTrue(until(lambda: ui.said, 40), ui.hints())
            self.assertIn("without Claude", ui.said[0]); self.assertEqual(got["h"].driver.surface, "practice")
            self.assertTrue(until(lambda: "sign in" in ui.hints(), 5))
        finally:
            del os.environ["SKYDIVE_ALLOW_DESKTOP"]; ui.on_event({"event": "menu", "item": "quit"}); t.join(20)
        self.assertFalse(t.is_alive())


    def test_opened_with_claude_it_shows_only_the_bar_until_the_page_is_used(self):
        ui, got, r, w = UI(), {}, *os.pipe(); orders = os.fdopen(r, "rb")
        t = threading.Thread(target=launcher.run, kwargs=dict(bridge_command=FAKE, headless=True, ui=ui, ready=lambda h, b, q: got.update(h=h), orders=orders, answer=lambda s: None,
                             config=Config.from_env({**os.environ, "SKYDIVE_STATE_DIR": tempfile.mkdtemp(prefix="slip-")}))); t.start()
        try:
            self.assertTrue(until(lambda: got, 20)); time.sleep(1); self.assertIsNone(got["h"].driver.proc)
            ui.on_event({"event": "menu", "item": "demo"}); self.assertTrue(until(lambda: ui.said, 40), ui.hints()); self.assertIsNotNone(got["h"].driver.proc)
        finally: os.close(w); t.join(20); orders.close()                      # Claude closed: the bar goes too
        self.assertFalse(t.is_alive())


class MakeWay(unittest.TestCase):
    def test_an_idle_bar_steps_aside_for_the_other_copy_and_a_busy_one_does_not(self):
        import subprocess
        from skydive.app import MAKE_WAY, ControllerLease
        from skydive.harness.models import HarnessError
        code = ("import sys; sys.path[:0]=[r'%s']; from skydive.app import *\n"
                "l=ControllerLease(); l.acquire(); import threading; e=threading.Event(); w=Listener(MAKE_WAY, lambda: sys.argv[1]=='busy' or e.set()); print('up',flush=True); e.wait(9); l.release(); w.close()") % Path(__file__).parents[1]
        for kind in ("idle", "busy"):
            p = subprocess.Popen([sys.executable, "-c", code, kind], stdout=subprocess.PIPE, text=True); lease = ControllerLease()
            try:
                self.assertEqual(p.stdout.readline().strip(), "up"); self.assertRaises(HarnessError, lease.acquire); t = time.monotonic()
                if kind == "idle": self.assertTrue(lease.take()); self.assertLess(time.monotonic() - t, 3)
                else: self.assertRaises(HarnessError, lease.take, 1)
            finally: lease.release(); p.kill(); p.wait(); p.stdout.close()
        lease = ControllerLease(); self.assertFalse(lease.take()); lease.release()


class Reopen(unittest.TestCase):
    def test_closed_practice_window_reopens(self):
        d = BrowserDriver(True); d.capture(); first = d.proc.pid
        for url in ("https://example.com", "http://192.0.2.1"):            # the practice browser is offline
            r = d._cdp("Runtime.evaluate", awaitPromise=True, returnByValue=True, expression=f"fetch('{url}',{{mode:'no-cors'}}).then(()=>'reached',()=>'blocked')")
            self.assertEqual(r["result"]["value"], "blocked")
        d._cdp("Page.close"); time.sleep(.5)
        self.assertEqual(d.capture().app, "127.0.0.1"); self.assertNotEqual(d.proc.pid, first); d.close()


if __name__ == "__main__":
    unittest.main()
