"""Several named steps from one thought: found when they show, checked like any other step, stopped at the first surprise."""
import threading, time, unittest
from fakes import step
from test_core_074 import web, HOME
from skydive.harness import chain
from skydive.harness.chain import pick
from skydive.harness.models import HarnessError, Target


def do(h, *steps, **kw): return chain.run(h, list(steps), **kw)
def kinds(d): return [x[0] for x in d.log]


class Chain(unittest.TestCase):
    def test_a_search_and_a_click_need_one_call(self):
        h, d, ui = web(); r, n = do(h, {"kind": "fill", "on": "Search or ask a question", "text": "maps"}, {"kind": "press_keys", "keys": "enter"}, {"kind": "click", "on": "Play"})
        self.assertEqual((r.status, n), ("ok", 3), r.message); self.assertTrue(r.observation.capture.elements); self.assertEqual(d.values["Search or ask a question"], "maps")

    def test_it_waits_for_a_control_that_is_not_there_yet(self):
        h, d, ui = web(); play, looks, real = d.page.pop("Play"), [0], d.find
        def find(w, name):
            looks[0] += 1
            if looks[0] == 3: d.page["Play"] = play
            return real(w, name)
        d.find = find; r, n = do(h, {"kind": "click", "on": "play"}); self.assertEqual((r.status, n), ("ok", 1), r.message); self.assertGreaterEqual(looks[0], 3)

    def test_missing_control_stops_with_a_picture(self):
        h, d, ui = web(); r, n = do(h, {"kind": "click", "on": "Play"}, {"kind": "click", "on": "Checkout", "wait": .2}, {"kind": "click", "on": "Play"})
        self.assertEqual((r.status, r.error, n, kinds(d)), ("rejected", "not_found", 1, ["click"])); self.assertIn("step 2", r.message); self.assertTrue(r.observation)

    def test_sending_still_asks_and_a_no_ends_it(self):
        h, d, ui = web(["deny"]); r, n = do(h, {"kind": "fill", "on": "Message", "text": "hi"}, {"kind": "press_keys", "keys": "enter"}, {"kind": "click", "on": "Play"})
        self.assertEqual((r.status, n, len(ui.asked)), ("denied", 1, 2)); self.assertNotIn("press_keys", kinds(d))

    def test_another_window_in_front_stops_it_unless_it_was_expected(self):
        for app, want in (("", ("rejected", 1)), ("msedge", ("ok", 2))):
            h, d, ui = web(); real = d.perform
            def perform(*a, real=real, d=d): real(*a); d.window = "w2"
            d.perform = perform; r, n = do(h, {"kind": "click", "on": "Play"}, {"kind": "click", "on": "Message", "wait": .2, **({"app": app} if app else {})})
            self.assertEqual((r.status, n), want, r.message)

    def test_a_covered_control_is_not_clicked(self):
        h, d, ui = web(); real = d.describe_point; d.describe_point = lambda x, y: Target("msedge", "w1", d.title, "Buy now", "button")
        r, n = do(h, {"kind": "click", "on": "Play", "wait": .2}); self.assertEqual((r.error, d.log), ("not_found", [])); self.assertIn("covers", r.message)

    def test_same_name_twice_is_never_guessed(self):
        h, d, ui = web(); d.page["play "] = (20, 200, 60, 30, "button"); r, n = do(h, {"kind": "click", "on": "Play"}); self.assertEqual((r.error, d.log), ("ambiguous", []))
        r, n = do(h, {"kind": "click", "on": "Play", "nth": 1}); self.assertEqual(r.status, "ok", r.message)

    def test_in_a_background_window_the_front_one_is_left_alone(self):
        from fakes import make; h, d = make()
        r, n = do(h, {"kind": "fill", "on": "Full name", "text": "Ada"}, {"kind": "click", "on": "Submit"}, window="w1")
        self.assertEqual((r.status, n, d.values["Full name"], {x[0] for x in d.log}), ("ok", 2, "Ada", {"background"}), r.message)
        with self.assertRaises(HarnessError): do(h, {"kind": "press_keys", "keys": "enter"}, window="w1")

    def test_the_user_speaking_interrupts(self):
        h, d, ui = web(); h.on_ui_event({"event": "user_message", "text": "wait, stop", "source": "voice"}); r, n = do(h, {"kind": "click", "on": "Play"}); self.assertEqual((r.error, n, d.log), ("user_message", 0, []))

    def test_the_user_is_heard_while_it_waits(self):
        h, d, ui = web(); threading.Timer(.3, h.on_ui_event, [{"event": "user_message", "text": "never mind", "source": "voice"}]).start(); t = time.monotonic()
        r, n = do(h, {"kind": "click", "on": "Checkout", "wait": 8}); self.assertEqual((r.error, n), ("user_message", 0)); self.assertLess(time.monotonic() - t, 3)

    def test_a_typo_stops_it_before_the_first_step(self):
        h, d, ui = web()
        for bad in ({"kind": "click"}, {"kind": "press_keys"}, {"kind": "click", "on": "Play", "x": 5}, {"kind": "run"}):
            with self.assertRaises(HarnessError): do(h, {"kind": "click", "on": "Play"}, bad)
        self.assertEqual(d.log, [])


class Pick(unittest.TestCase):
    def c(self, name, role, x=50, y=50, w=40, h=20): return {"name": name, "role": role, "cx": x, "cy": y, "w": w, "h": h}
    def test_a_label_inside_its_link_counts_once(self):
        self.assertEqual(pick([self.c("Home", "text", w=20), self.c("Home", "link")], "home")[0]["role"], "link")
        self.assertEqual(len(pick([self.c("Home", "link", w=20), self.c("Home", "listitem")], "Home")), 1)
    def test_exact_beats_part(self):
        found = [self.c("Send", "button"), self.c("Send later", "button", x=150)]
        self.assertEqual([f["name"] for f in pick(found, "send")], ["Send"]); self.assertEqual([f["name"] for f in pick(found, "later")], ["Send later"])


if __name__ == "__main__": unittest.main()
