"""Chats, files, screenshots, tasks and the screen switch. Mock drivers only: no real screen or mouse."""
import os, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path
from fakes import Config, FakeUI, MockDriver, desktop, make, step
from skydive.harness.models import HarnessError, Target
from skydive import launcher
from skydive.adapters.bridge import ClaudeBridge
from skydive.harness.tasks import TaskStore

NAME, SUBMIT = dict(x=100, y=30), dict(x=50, y=180)
FAKE = [sys.executable, str(Path(__file__).with_name("fake_claude.py"))]
tmp = lambda: Path(tempfile.mkdtemp(prefix="slip-"))


def until(fn, seconds=12):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if fn(): return True
        time.sleep(.03)
    return False


class Chats(unittest.TestCase):
    def claude(self, app="claude", title="Claude", names=("Send message", "New chat"), answers=("session",)):
        h, d, ui = desktop(app, answers=answers); d.title, d.names = title, None if names is None else list(names); return h, d, ui

    def test_typing_is_allowed_and_every_send_shows_the_text(self):
        for app, title in (("claude", "Claude"), ("chrome", "Plan - Claude - Google Chrome"), ("chrome", "ChatGPT - Google Chrome")):
            h, d, ui = self.claude(app, title, answers=("session", "once", "deny"))
            self.assertEqual(step(h, "fill", text="How is the build going?", **NAME).status, "ok", title)
            self.assertEqual(step(h, "press_keys", keys="enter").status, "ok")
            self.assertIn("How is the build going?", ui.asked[-1][1]); self.assertEqual(ui.asked[-1][2], "")      # no blanket grant
            self.assertEqual(step(h, "press_keys", keys="enter").error, "denied")

    def test_permission_prompts_in_claude_are_never_touched(self):
        for names in (["Allow once", "Deny"], ["Always allow"], ["Yes, and don't ask again"], None):
            for app, title in (("claude", "Claude"), ("msedge", "Claude - Microsoft Edge")):
                h, d, ui = self.claude(app, title, names)
                for kw in (dict(kind="click", **NAME), dict(kind="fill", text="hi", **NAME)):
                    self.assertEqual(step(h, **kw).error, "blocked", names)
                self.assertEqual(d.log, [])

    def test_prompt_that_appears_during_approval_stops_the_send(self):
        h, d, ui = self.claude(answers=["session"]); step(h, "fill", text="hello", **NAME); n = len(d.log)
        ui.answers = [lambda: (d.names.append("Allow once"), "once")[1]]
        self.assertNotEqual(step(h, "press_keys", keys="enter").status, "ok"); self.assertEqual(len(d.log), n)

    def test_commands_shortcuts_and_controls_in_claude_are_blocked(self):
        h, d, ui = self.claude(answers=["session"] * 9); step(h, "click", **NAME)
        for kw in (dict(kind="type_text", text="/permissions"), dict(kind="fill", text="!del", **NAME), dict(kind="press_keys", keys="shift+tab"), dict(kind="press_keys", keys="ctrl+v"),
                   dict(kind="click", x=390, y=290), dict(kind="drag", x=50, y=30, x2=90, y2=30), dict(kind="fill", text="x", **SUBMIT)):
            self.assertEqual(step(h, **kw).error, "blocked", kw)

    def test_ordinary_page_about_claude_is_not_treated_as_claude(self):
        h, d, ui = self.claude("chrome", "Claude Monet paintings - Google Chrome", None); self.assertEqual(step(h, "click", **NAME).status, "ok")


class Prompts(unittest.TestCase):
    LONG = "Please build a small site.\nGoal: bookings\n• text reminders\n" + "More detail. " * 60 + "THE END"

    def test_a_new_line_in_a_chat_box_does_not_send_and_the_send_shows_it_all(self):
        for app, title in (("claude", "Claude"), ("msedge", "ChatGPT - Microsoft Edge"), ("chatgpt", "ChatGPT")):
            h, d, ui = desktop(app, answers=("session", "deny")); d.title, d.names = title, ["Send message"]; soft = []; real = d.perform
            d.perform = lambda a, *r: (soft.append((a.kind, a.soft)), real(a, *r))[1]
            self.assertEqual(step(h, "fill", text=self.LONG, **NAME).status, "ok"); self.assertIn(("type_text", True), soft); self.assertEqual(len(ui.asked), 2, title)      # screen, first use; nothing about sending
            self.assertEqual(step(h, "press_keys", keys="enter").error, "denied"); self.assertIn("THE END", ui.asked[-1][1])

    def test_elsewhere_a_new_line_still_asks(self):
        for app, title in (("chrome", "Contact form - Google Chrome"), ("discord", "ChatGPT")):
            h, d, ui = desktop(app, answers=("session", "deny")); d.title = title; step(h, "click", **NAME)
            self.assertEqual(step(h, "fill", text="a\nb", **NAME).error, "denied"); self.assertIn("submit or send", ui.asked[-1][1])

    def test_claude_cannot_set_the_flag_itself(self):
        from skydive.harness.models import Action, HarnessError
        with self.assertRaises(HarnessError): Action.parse({"kind": "type_text", "frame_id": "f", "text": "a", "soft": True})

    def test_the_keys_for_a_new_line(self):
        from unittest import mock; from fakes import NullUI; from skydive.drivers import win32; from skydive.harness.models import Action
        for soft, want in ((True, [(16, True), (13, True), (13, False), (16, False)]), (False, [(13, True), (13, False)])):
            d = win32.Win32Driver(NullUI()); keys = []; u = mock.Mock(wraps=win32.user32); u.GetForegroundWindow = lambda: 1
            with mock.patch.object(win32, "_send", lambda *a: None), mock.patch.object(win32, "user32", u), mock.patch.object(d, "_vk", lambda k, down: keys.append((k, down))):      # nothing reaches the PC
                d.perform(Action("main", "f", "type_text", text="a\nb", soft=soft), None, None, lambda: "", lambda x, y: None)
            self.assertEqual(keys, want)


class Icons(unittest.TestCase):
    def test_an_icon_opens_once_and_only_that_icon(self):
        from unittest import mock; from fakes import NullUI; from skydive.drivers import win32; from skydive.harness.models import Action, HarnessError, Target
        t = Target("explorer", "5", "Program Manager", "Microsoft Edge", "listitem", False, False, None); other = Target("explorer", "5", "Program Manager", "Uninstall", "listitem", False, False, None)
        for answer, focus, enter, fine in (({"ok": True}, other, 0, True), ({"ok": False, "why": "none"}, t, 1, True), ({"ok": False, "why": "none"}, other, 0, False), ({"ok": False, "why": "changed"}, t, 0, False), (None, t, 0, False)):
            d = win32.Win32Driver(NullUI()); did = []; d.ui.act_in = lambda *a, **k: answer
            with mock.patch.object(d, "perform", lambda a, *r: did.append(a.kind)), mock.patch.object(d, "_tap", did.append), mock.patch.object(d, "describe_focus", lambda: focus):      # nothing reaches the PC
                try: d.open_item(Action("main", "f", "double_click", x=1, y=1), (1, 1), t, lambda: ""); ok = True
                except HarnessError: ok = False
            self.assertEqual((ok, did), (fine, ["click"] + [0x0D] * enter))


class Pointer(unittest.TestCase):
    """The person's own pointer stays theirs."""
    def driver(self, *a, front=5, answer=None):
        from unittest import mock; from fakes import NullUI; from skydive.drivers import win32
        d = win32.Win32Driver(NullUI()); self.at = [40, 50]; self.moves = []; d.ui.act_in = lambda *a, **k: answer
        def move(x, y): self.at[:] = [x, y]; self.moves.append((x, y))
        def where(p): p._obj.x, p._obj.y = map(int, self.at); return 1
        for t in (mock.patch.object(d, "_move", move), mock.patch.object(d, "_button", lambda *a: None), mock.patch.object(win32, "_send", lambda *a: None),
                  mock.patch.object(win32, "user32", mock.Mock(GetCursorPos=where, GetForegroundWindow=lambda: front))): t.start(); self.addCleanup(t.stop)
        return d

    def test_it_is_put_back_after_real_input_unless_the_person_took_it(self):
        from skydive.harness.models import Action
        go = lambda d, kind, **k: d.perform(Action("main", "f", kind, x=1, y=1, **k), (300, 400), (500, 600) if kind == "drag" else None, lambda: "", lambda x, y: None)
        for kind, k in (("click", {}), ("double_click", {}), ("scroll", {"dy": 1}), ("drag", {})): d = self.driver(); go(d, kind, **k); self.assertEqual((self.at, self.moves[0]), ([40, 50], (300, 400)), kind)
        d = self.driver(); go(d, "move"); self.assertEqual(self.at, [300, 400])                                     # a hover has to stay
        d = self.driver(); d._button = lambda b, down: down or self.at.__setitem__(0, 900); go(d, "click"); self.assertEqual(self.at, [900, 400])      # they moved it themselves

    def test_buttons_in_front_are_pressed_without_it_and_nothing_else(self):
        from skydive.harness.models import Action, HarnessError, Target
        a = Action("main", "f", "click", x=1, y=1); t = lambda role="button", name="Play": Target("msedge", "5", "Edge", name, role, False, False, None)
        self.assertTrue(self.driver(answer={"ok": True}).press_direct(a, (1, 1), t())); self.assertFalse(self.driver(answer={"ok": False, "why": "none"}).press_direct(a, (1, 1), t()))
        for front, x in ((6, t()), (5, t("edit")), (5, t(name=""))): self.assertFalse(self.driver(front=front, answer={"ok": True}).press_direct(a, (1, 1), x))
        for answer in (None, {"ok": False, "why": "changed"}): self.assertRaises(HarnessError, self.driver(answer=answer).press_direct, a, (1, 1), t())       # never a second try on a guess
        self.assertEqual(self.moves, [])


class Files(unittest.TestCase):
    def test_drag_into_another_window_asks_each_time(self):
        h, d, ui = desktop("explorer", answers=["deny", "once"]); d.drop = Target("winword", "w2", "Report", "Page", "document")
        go = lambda: step(h, "drag", x=50, y=30, x2=350, y2=200)
        self.assertEqual((go().error, d.log), ("denied", [])); self.assertIn("winword", ui.asked[-1][1]); self.assertEqual((go().error, len(ui.asked)), ("denied", 2))         # a no stands...
        h.on_ui_event({"event": "user_message", "text": "do drag it there"}); h.drain_messages(); self.assertEqual(go().status, "ok"); self.assertEqual(len(ui.asked), 3)      # ...until they say otherwise, and then it asks again

    def test_drag_into_a_blocked_app_is_refused(self):
        for app in ("powershell", "1password", ""):
            h, d, ui = desktop("explorer", answers=["session"] * 3); d.drop = Target(app, "w2", "T", "", "pane")
            self.assertEqual(step(h, "drag", x=50, y=30, x2=350, y2=200).error, "blocked", app)

    def test_clipboard_picture_round_trip(self):
        r = subprocess.run([sys.executable, str(Path(__file__).with_name("clipboard_check.py"))], capture_output=True, text=True, timeout=30)
        self.assertIn("clipboard ok", r.stdout, r.stderr)

    def test_share_and_save_screenshots_ask_first(self):
        h, d, ui = desktop("chrome", answers=["once", "deny", "deny", "once"]); shot = h.observe().frame_id
        self.assertEqual(step(h, "paste_image", shot_id=shot, **NAME).status, "ok"); self.assertEqual(len(d.pasted), 1); self.assertIn("screenshot", ui.asked[-1][1])
        self.assertEqual(step(h, "paste_image", shot_id=shot, **NAME).error, "denied"); self.assertEqual(len(d.pasted), 1)
        self.assertEqual(step(h, "paste_image", shot_id="nope", **NAME).error, "unknown_shot")
        h.config.pictures = tmp() / "p"
        with self.assertRaises(HarnessError): h.save_shot(shot, "x")
        self.assertFalse(h.config.pictures.exists())
        f = Path(h.save_shot(shot, "..\\..\\evil:name")); self.assertEqual(f.parent, h.config.pictures); self.assertTrue(f.read_bytes())


class Watching(unittest.TestCase):
    def test_wait_returns_after_change_settles_and_on_stop(self):
        h, d = make(); h.observe()
        for delay in (.2, .5): threading.Timer(delay, lambda: setattr(d, "version", d.version + 1)).start()
        t = time.monotonic(); obs, changed = h.watch("main", 6, quiet=.4, poll=.05); took = time.monotonic() - t
        self.assertTrue(changed); self.assertTrue(.8 < took < 2.5, took); self.assertEqual(obs.capture.snapshot[0], 2)
        self.assertFalse(h.watch("main", .3, poll=.05)[1])
        threading.Timer(.2, lambda: h.on_ui_event({"event": "stop"})).start()
        with self.assertRaises(HarnessError): h.watch("main", 6, poll=.05)

    def test_desktop_comparison_ignores_a_caret(self):
        from skydive.drivers.win32 import Win32Driver
        from types import SimpleNamespace as N
        w, h = 400, 300; a = bytes(w * h * 4); shot = lambda px: N(snapshot=(px, 0, 0, w, h))
        def paint(cw, ch): b = bytearray(a); [b.__setitem__(slice((y * w) * 4, (y * w + cw) * 4), b"\xff" * cw * 4) for y in range(ch)]; return bytes(b)
        differs = lambda px: Win32Driver.differs(None, shot(a), shot(px))
        self.assertFalse(differs(paint(2, 16))); self.assertTrue(differs(paint(120, 20)))


class Tasks(unittest.TestCase):
    def test_saved_notes_survive_and_nothing_restarts_itself(self):
        f = tmp() / "tasks.json"; s = TaskStore(f); s.add("Tidy files"); s.add("Email Sam"); s.set("t1", "active"); s.note("t1", "Folder is D:/Work")
        s = TaskStore(f); self.assertEqual([t["status"] for t in s.view()], ["paused", "paused"]); self.assertIn("Folder is D:/Work", s.view()[0]["notes"]); self.assertIn("Email Sam", s.brief())
        for bad in ("card 4111 1111 1111 1111", ""):
            with self.assertRaises(HarnessError): s.note("t1", bad)
        self.assertNotIn("4111", f.read_text()); s.clear(); self.assertEqual(TaskStore(f).view(), [])
        f.write_text("{broken"); self.assertEqual(TaskStore(f).view(), [])

    def setUp(self):
        class UI(FakeUI):
            def __init__(s): super().__init__(); s.said = []
            def say(s, text): s.said.append(text)
        self.ui = UI(); self.h, self.d = make(ui=self.ui); self.h.config.state_dir = tmp()
        self.b = ClaudeBridge(self.h, FAKE, {**os.environ, "FAKE_SIGNED_IN": "1"}, stop_grace=.6)
    def tearDown(self): self.b.close()
    def send(self, t): self.b.on_event({"event": "user_message", "text": t})
    state = lambda self: [t["status"] for t in self.h.tasks.view()]

    def test_queue_runs_one_by_one_after_the_turn(self):
        self.send("queue|finish first|finish second|leave third"); self.assertTrue(until(lambda: self.state() == ["done", "done", "paused"]), self.h.tasks.view())
        self.assertTrue(until(lambda: not self.b.busy)); self.assertIn("before this was marked done", self.h.tasks.view()[2]["notes"][-1])      # not retried forever

    def test_stop_stops_the_queue_and_a_message_resumes_one(self):
        self.send("queue|slow|finish second"); self.assertTrue(until(lambda: self.state()[:1] == ["active"] and self.b.busy)); time.sleep(.3)
        self.b.on_event({"event": "stop"}); self.assertTrue(until(lambda: not self.b.busy, 5)); time.sleep(.3); self.assertEqual(self.state(), ["paused", "paused"])
        self.send("Continue saved task t2: finish second"); self.assertTrue(until(lambda: self.state() == ["paused", "done"]), self.h.tasks.view())


class Screen(unittest.TestCase):
    def test_app_uses_the_screen_only_after_consent_and_can_go_back(self):
        class UI(FakeUI):
            modes = []
            def surface(s, m): s.modes.append(m)
        ui, got = UI(["deny", "session", "once"]), {}; d = MockDriver(app="notepad", surface="desktop"); d.needs_ui = True; d.isolated = True
        t = threading.Thread(target=launcher.run, kwargs=dict(bridge_command=FAKE, headless=True, ui=ui, ready=lambda h, b, q: got.update(h=h), config=Config(state_dir=tmp()), screen=lambda u, c: (d, None))); t.start()
        pick = lambda: (time.sleep(.3), ui.on_event({"event": "menu", "item": "screen"})); hints = lambda: " ".join(c[2] for c in ui.calls if c[0] == "status")
        try:
            self.assertTrue(until(lambda: got, 20)); h = got["h"]; self.assertEqual(h.driver.surface, "practice")
            pick(); self.assertTrue(until(lambda: "Nothing changed" in hints())); self.assertEqual(h.driver.surface, "practice")
            pick(); self.assertTrue(until(lambda: ui.modes == ["view"])); self.assertEqual(step(h, "click", **NAME).error, "view_only"); self.assertEqual(d.log, [])
            pick(); self.assertTrue(until(lambda: "Back in practice" in hints(), 20)); self.assertEqual(ui.modes, ["view", "practice"]); self.assertFalse(h.view_only)
            pick(); self.assertTrue(until(lambda: ui.modes[-1] == "desktop")); ui.answers = ["once"]; self.assertEqual(step(h, "click", **NAME).status, "ok")
        finally: ui.on_event({"event": "menu", "item": "quit"}); t.join(20)
        self.assertFalse(t.is_alive())


if __name__ == "__main__":
    unittest.main()
