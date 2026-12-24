"""A message on the bar reaches a chat that has ended its turn."""
import shutil, subprocess, tempfile, time, unittest
from pathlib import Path
from fakes import make
from skydive.harness.wake import Wake
BASH = next((b for b in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("bash") or "") if b and Path(b).exists()), None)


class Waking(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="it's a bar ".replace("'", ""))); self.h, _ = make(start=False); self.h.wake = Wake(self.dir); self.h.start("t"); self.addCleanup(shutil.rmtree, self.dir, True); self.addCleanup(self.h.end)
    def say(self, text): self.h.on_ui_event({"event": "user_message", "text": text})
    def listen(self):
        p = subprocess.Popen([BASH, "-c", self.h.wake.command()], stdout=subprocess.PIPE, text=True); self.addCleanup(p.kill); end = time.time() + 8
        while not self.h.wake.armed() and time.time() < end: time.sleep(.05)
        self.assertTrue(self.h.wake.armed()); return p

    def test_flag_follows_what_is_unread_and_holds_no_words(self):
        w = self.h.wake; self.assertTrue(w.open.exists()); self.assertFalse(w.unread.exists())
        self.say("play the beat"); self.assertTrue(w.unread.exists()); self.assertEqual(w.unread.read_bytes(), b"")
        self.assertEqual(self.h.drain_messages()[0]["text"], "play the beat"); self.assertFalse(w.unread.exists())
        self.h._reset_limit(); self.assertTrue(w.unread.exists()); self.h.take_reset(); self.assertFalse(w.unread.exists())
        self.h.end(); self.assertFalse(w.open.exists())

    @unittest.skipUnless(BASH, "needs bash")
    def test_the_command_ends_when_the_user_speaks(self):
        p = self.listen(); time.sleep(1.2); self.assertIsNone(p.poll()); self.say("make the intro longer")
        self.assertIn("New message", p.communicate(timeout=6)[0]); self.assertGreater(self.h._woken, 0); self.assertEqual(len(self.h.drain_messages()), 1)

    @unittest.skipUnless(BASH, "needs bash")
    def test_said_before_it_started_and_closing_the_bar(self):
        self.say("hello"); self.assertIn("New message", subprocess.run([BASH, "-c", self.h.wake.command()], capture_output=True, text=True, timeout=8).stdout)
        self.h.drain_messages(); p = self.listen(); self.h.end(); self.assertIn("closed", p.communicate(timeout=6)[0])

    def test_the_bar_says_it_is_waking_claude_and_only_then_that_nobody_came(self):
        says = lambda: [c for c in self.h.ui.calls if c[0] == "status"]
        self.h.wake.listening.touch(); self.say("hi"); self.h._last_call = time.monotonic() - 20; self.h._hint_if_unread(); self.assertIn("Waking", says()[-1][2])
        self.h._woken = time.monotonic() - 60; self.h._hint_if_unread(); self.assertEqual(says()[-1][1], "away")
        self.h.wake.listening.unlink(); self.h.drain_messages(); self.say("again"); self.h._woken = 0; self.h._hint_if_unread(); self.assertEqual(says()[-1][1], "away")


if __name__ == "__main__":
    unittest.main()
