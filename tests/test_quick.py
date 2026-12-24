"""A small model answers at once and gives way to the real reply."""
import sys, tempfile, threading, time, unittest
from pathlib import Path
from fakes import make
from skydive.adapters.quick import QuickReplies, tidy

FAKE = """import sys, json
for l in sys.stdin:
    t = json.loads(l)["message"]["content"]
    if "crash" in t: sys.exit(1)
    print(json.dumps({"type": "result", "result": "-" if "mom" in t else "On it: " + t.split("They said: ")[1][:40]}), flush=True)
"""


class Quick(unittest.TestCase):
    def setUp(self):
        self.h, _ = make(start=False); d = Path(tempfile.mkdtemp()); f = d / "fake.py"; f.write_text(FAKE)
        self.lines = []; self.h.quick = QuickReplies(self.h, [sys.executable, str(f)], d); real = self.h.quick_reply
        self.h.quick_reply = lambda t, s: (real(t, s) and self.lines.append(t)); self.h.start("Map"); self.addCleanup(self.h.end)
    def say(self, text, **k): self.h.on_ui_event({"event": "user_message", "text": text, "source": "voice", **k})
    def until(self, n):
        end = time.time() + 6
        while len(self.lines) < n and time.time() < end: time.sleep(.02)
        self.assertEqual(len(self.lines), n, self.lines)

    def test_it_answers_and_the_message_still_waits_for_claude(self):
        self.say("open edge and go to my github"); self.until(1); self.assertIn("open edge", self.lines[0]); self.assertEqual(self.h.said, 0)
        self.assertEqual(self.h.drain_messages()[0]["text"], "open edge and go to my github")

    def test_once_while_talking_and_once_after(self):
        for t in ("open", "open edge and", "open edge and go to my", "open edge and go to my github page"): self.h.on_ui_event({"event": "user_talking", "text": t})
        self.until(1); self.say("open edge and go to my github page now"); self.until(2)

    def test_quiet_for_others_nods_and_unsure_words(self):
        self.say("hey mom what is for dinner today"); self.say("yeah"); self.say("open the thing over there", unsure=True); time.sleep(.6); self.assertEqual(self.lines, [])

    def test_the_real_answer_and_a_pause_win(self):
        seen = self.h.said; self.h.say("Done."); self.assertFalse(self.h.quick_reply("On it", seen)); self.assertEqual(self.lines, [])
        self.h.on_ui_event({"event": "pause"}); self.h.quick_reply("On it", self.h.said); self.assertEqual(self.lines, [])

    def test_a_question_that_waits_for_an_answer_is_not_covered(self):
        self.h._open_notes.append("m1"); self.h.quick_reply("On it", self.h.said); self.assertEqual(self.lines, [])

    def test_a_crash_is_survived_and_the_end_ends_it(self):
        self.say("please crash the small model now"); time.sleep(.5); self.say("open edge and go to my github"); self.until(1)
        p = self.h.quick._proc; self.h.end(); self.assertIsNone(self.h.quick._thread); self.assertIsNotNone(p.poll())

    def test_only_short_statements_are_shown(self):
        self.assertEqual([tidy(x) for x in ("-", "", "Which file is it?", "x" * 200, ' "On it:\n opening Edge." ')], ["", "", "", "", "On it: opening Edge."])


if __name__ == "__main__":
    unittest.main()
