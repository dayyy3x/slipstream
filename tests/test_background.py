"""Background windows: Claude and the person work at the same time. Simulated apps only."""
import threading, time, unittest
from fakes import desktop, make, step
from skydive.harness.config import Config
from skydive.harness.models import HarnessError

NAME, SUBMIT, PASSWORD = dict(x=100, y=30), dict(x=50, y=180), dict(x=100, y=130)
HUMAN = {"event": "human", "kind": "click"}


def back(h, kind, **kw):
    return h.act({"frame_id": h.observe(window="w1").frame_id, "kind": kind, **kw})


class SplitView(unittest.TestCase):
    def test_asks_once_then_follows_the_app_grant(self):
        h, d, ui = desktop(answers=["deny", "once", "session"])
        with self.assertRaises(HarnessError): h.arrange(["w1"])
        self.assertEqual(d.log, []); f = h.observe().frame_id
        self.assertTrue(h.arrange(["w1", "w1"], 2)["windows"][0]["fits"]); self.assertEqual(d.log, [("arrange", ("w1",), 2)])
        self.assertEqual(step(h, "click", f, **NAME).error, "stale_frame")                      # windows moved, so old pictures are void
        self.assertEqual(step(h, "click", **NAME).status, "ok"); n = len(ui.asked); h.arrange(["w1"]); self.assertEqual(len(ui.asked), n)
        self.assertEqual(h.arrange(None, restore=True), {"put_back": 1})
        for bad in ([], [str(i) for i in range(7)]):
            with self.assertRaises(HarnessError): h.arrange(bad)

    def test_blocked_apps_and_a_pause_are_respected(self):
        h, d, ui = desktop(app="keepass"); asked = len(ui.asked)
        with self.assertRaises(HarnessError): h.arrange(["w1"])
        self.assertEqual((len(ui.asked), d.log), (asked, []))
        h, d, ui = desktop(answers=["once"]); h.on_ui_event({"event": "pause"})
        with self.assertRaises(HarnessError): h.arrange(["w1"])
        self.assertEqual(d.log, [])

    def test_boxes_never_overlap_or_leave_the_screen(self):
        from skydive.drivers.win32 import Win32Driver
        for screen in ((0, 0, 1920, 1032), (-1200, -300, 0, 1572)):
            for n in range(1, 7):
                b = Win32Driver.cells(n, *screen); self.assertEqual(len(b), n)
                for i, (x0, y0, x1, y1) in enumerate(b):
                    self.assertTrue(screen[0] <= x0 < x1 <= screen[2] and screen[1] <= y0 < y1 <= screen[3])
                    for X0, Y0, X1, Y1 in b[i + 1:]: self.assertTrue(x1 <= X0 or X1 <= x0 or y1 <= Y0 or Y1 <= y0, (screen, n))


class SideBySide(unittest.TestCase):
    def two_windows(self, answers=("once",) + ("session",) * 9):
        from skydive.drivers.mock import MockDriver
        from fakes import FakeUI
        class Two(MockDriver):
            def capture_window(self, window_id, elements=False, region=None):
                c = self.capture(elements, region); c.background, c.window_id = True, window_id; return c
            def describe_in(self, window_id, x, y): t = self._target(self._hit(x, y)); t.window_id = window_id; return t
            def unchanged_at(self, cap, x, y): return True
        d = Two(app="notepad", surface="desktop"); d.needs_ui = True; h, d = make(d, FakeUI(answers)); step(h, "click", **NAME)
        for i, a in enumerate(("b", "c")): h.start("job", a, f"Worker {i}")
        return h, d

    def test_background_and_screen_work_overlap_and_keep_their_pictures(self):
        h, d = self.two_windows(); gate, inside = threading.Event(), []
        def hook(phase):
            if threading.current_thread().name == "screen": inside.append("screen"); gate.wait(5)
        d.hook = hook; out = []
        f = h.observe().frame_id; fb = h.observe("b", window="w2").frame_id; fc = h.observe("c", window="w3").frame_id
        t = threading.Thread(target=lambda: out.append(h.act({"kind": "click", "frame_id": f, **NAME})), name="screen"); t.start()
        for _ in range(100):
            if inside: break
            time.sleep(.01)
        for a, frame in (("b", fb), ("c", fc)):                                     # both finish while the on-screen click is still held
            r = h.act({"agent_id": a, "kind": "fill", "text": a, "frame_id": frame, **NAME}); self.assertEqual((r.status, r.message), ("ok", "")); self.assertTrue(t.is_alive())
        self.assertEqual(h._hands_on, 1); gate.set(); t.join(5); self.assertEqual((out[0].status, h._hands_on, h._inflight), ("ok", 0, 0)); d.hook = lambda p: None
        f = h.observe().frame_id; self.assertEqual(h.act({"agent_id": "b", "kind": "click", "frame_id": h.agents["b"].latest.frame_id, **NAME}).status, "ok")
        self.assertEqual(step(h, "type_text", f, text="still valid").status, "ok")                                      # another window's work did not void this picture
        self.assertIn("background · step", h._who(h.agents["b"]))

    def test_background_goes_on_while_the_screen_waits_for_the_person(self):
        h, d = self.two_windows(); h.config.hands_off = .6; gate, inside, out = threading.Event(), [], []
        def hook(phase):
            if threading.current_thread().name == "screen": inside.append(1); gate.wait(5)
        d.hook = hook; f = h.observe().frame_id; fb = h.observe("b", window="w2").frame_id
        t = threading.Thread(target=lambda: out.append(h.act({"kind": "drag", "frame_id": f, "x": 10, "y": 10, "x2": 200, "y2": 200})), name="screen"); t.start()
        for _ in range(200):
            if inside: break
            time.sleep(.01)
        h.on_ui_event({"event": "human", "kind": "move"}); gate.set(); t.join(5); self.assertEqual((out[0].status, h.control), ("interrupted", "paused"))
        for i in range(2): r = h.act({"agent_id": "b", "kind": "fill", "text": str(i), "frame_id": h.agents["b"].latest.frame_id, **NAME}); self.assertEqual((r.status, h.control), ("ok", "paused"), r)
        d.hook = lambda p: None; h.observe(); self.assertEqual(h.control, "running"); self.assertEqual(h.act({"agent_id": "b", "kind": "click", "frame_id": h.agents["b"].latest.frame_id, **NAME}).status, "ok")
        h.on_ui_event({"event": "pause"}); self.assertEqual(h.act({"agent_id": "b", "kind": "click", "frame_id": h.agents["b"].latest.frame_id, **NAME}).error, "paused")      # their own Pause stops everything

    def test_agents_asking_together_get_one_card_at_a_time(self):
        h, d = self.two_windows(); frames = {a: h.observe(a, window=w).frame_id for a, w in (("b", "w2"), ("c", "w3"))}; h.policy.grants.clear() if hasattr(h.policy, "grants") else None
        up, most = [], []
        def approve(*a, **k): up.append(1); most.append(len(up)); time.sleep(.2); up.pop(); return "once"
        h.ui.approve = approve; out = []
        ts = [threading.Thread(target=lambda a=a: out.append(h.act({"agent_id": a, "kind": "click", "frame_id": frames[a], **SUBMIT}))) for a in "bc"]; [t.start() for t in ts]; [t.join(5) for t in ts]
        self.assertEqual((most, [r.status for r in out]), ([1, 1], ["ok", "ok"]), out)

    def test_two_agents_in_one_window_cannot_both_submit(self):
        h, d = self.two_windows(["once"] * 20); fb, fc = (h.observe(a, window="w2").frame_id for a in "bc")
        got = [h.act({"agent_id": a, "kind": "click", "frame_id": f, **SUBMIT}) for a, f in (("b", fb), ("c", fc))]; self.assertEqual(got[1].error, "stale_frame", got)


class Background(unittest.TestCase):
    def test_person_can_work_during_an_action(self):
        h, d, ui = desktop(answers=["session"])
        d.hook = lambda phase: h.on_ui_event(HUMAN)
        r = back(h, "fill", text="Ada", **NAME)
        self.assertEqual((r.status, h.control, d.values["Full name"], r.focused["value"]), ("ok", "running", "Ada", "Ada"))
        self.assertEqual(d.log, [("background", "main", "fill")])          # the real mouse was never used
        self.assertTrue(r.observation.capture.background)

    def test_person_can_work_between_look_and_action_and_during_approval(self):
        h, d, ui = desktop(answers=[lambda: (h.on_ui_event(HUMAN), "session")[1], lambda: (h.on_ui_event(HUMAN), "once")[1]])
        f = h.observe(window="w1").frame_id; h.on_ui_event(HUMAN)
        self.assertEqual(step(h, "click", f, **NAME).status, "ok")
        self.assertEqual(back(h, "click", **SUBMIT).status, "ok"); self.assertTrue(d.submitted)

    def test_real_mouse_actions_still_pause(self):
        h, d, ui = desktop(answers=["session"])
        d.hook = lambda phase: h.on_ui_event(HUMAN)
        self.assertEqual((step(h, "click", **NAME).status, h.control), ("interrupted", "paused"))

    def test_stop_and_resume_still_count(self):
        h, d, ui = desktop(answers=["session"] * 3)
        d.hook = lambda phase: h.on_ui_event({"event": "stop"})
        self.assertEqual((back(h, "fill", text="x", **NAME).status, h.control, d.values["Full name"]), ("interrupted", "stopped", ""))
        d.hook = lambda phase: None; h.on_ui_event({"event": "resume"}); f = h.observe(window="w1").frame_id
        h.on_ui_event({"event": "pause"}); h.on_ui_event({"event": "resume"})
        self.assertNotEqual(step(h, "click", f, **NAME).status, "ok")

    def test_changed_target_and_unsupported_kinds_are_refused(self):
        h, d, ui = desktop(answers=["session"] * 3)
        f = h.observe(window="w1").frame_id; d.version += 1
        self.assertEqual(step(h, "click", f, **NAME).error, "stale_frame")
        for kw in (dict(kind="press_keys", keys="enter"), dict(kind="type_text", text="x"), dict(kind="drag", x=1, y=1, x2=9, y2=9), dict(kind="move", x=1, y=1)):
            self.assertEqual(back(h, **kw).error, "unsupported_action")
        self.assertEqual(d.log, [])

    def test_policy_is_the_same(self):
        h, d, ui = desktop(answers=["session", "deny"])
        self.assertEqual(back(h, "fill", text="x", **PASSWORD).error, "blocked")
        self.assertEqual(back(h, "click", **NAME).status, "ok")
        self.assertEqual(back(h, "click", **SUBMIT).error, "denied"); self.assertFalse(d.submitted)
        h, d, ui = desktop("powershell"); self.assertEqual(back(h, "click", **NAME).error, "blocked")

    def test_closeup_and_wait_stay_in_the_window(self):
        h, d, ui = desktop()
        f = h.observe(window="w1").frame_id
        self.assertTrue(h.observe(region=dict(frame_id=f, x=0, y=0, width=50, height=50)).capture.background)
        self.assertTrue(h.watch("main", .1, poll=.05)[0].capture.background)
        self.assertFalse(h.observe().capture.background)

    def test_window_that_closes_is_reported_as_done(self):
        h, d, ui = desktop(answers=["session"])
        d.hook = lambda phase: setattr(d, "window", "gone")
        r = back(h, "click", **NAME)
        self.assertEqual((r.status, r.observation, r.changed), ("ok", None, True)); h.observe()


class AllApps(unittest.TestCase):
    def test_setting_skips_only_the_app_question(self):
        h, d, ui = desktop(answers=["deny"], allow_all_apps=True)
        self.assertIn("every app without asking", ui.asked[0][1])          # the share card says so
        self.assertEqual(step(h, "click", **NAME).status, "ok"); self.assertEqual(len(ui.asked), 1)
        self.assertEqual(step(h, "click", **SUBMIT).error, "denied")       # consequential: still asks
        h, d, ui = desktop("1password", allow_all_apps=True)
        self.assertEqual(step(h, "click", **NAME).error, "blocked")

    def test_off_by_default_and_set_only_by_the_environment(self):
        self.assertFalse(Config.from_env({}).allow_all_apps); self.assertFalse(Config.from_env({"SKYDIVE_ALLOW_ALL_APPS": "${user_config.x}"}).allow_all_apps)
        self.assertTrue(Config.from_env({"SKYDIVE_ALLOW_ALL_APPS": "true"}).allow_all_apps)


if __name__ == "__main__":
    unittest.main()
