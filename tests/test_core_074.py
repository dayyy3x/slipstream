"""What 0.7.4 added: searches that finish, steps that survive small changes, notes, approvals nobody answered, tabs and signs of life."""
import io, json, re, tempfile, threading, time, unittest
from pathlib import Path
from fakes import FakeUI, MockDriver, desktop, make, step
from skydive.harness.budget import Budget
from skydive.harness.config import Config
from skydive.harness.core import _noise, asks
from skydive.harness.models import Capture, HarnessError, Target

# A browser page: name -> (x, y, w, h, role)
HOME = {"Search or ask a question": (20, 20, 200, 30, "combobox"), "Search": (230, 20, 40, 30, "button"), "Play": (20, 100, 60, 30, "button"),
        "Message": (20, 150, 200, 30, "edit"), "Send": (230, 150, 60, 30, "button")}
BOX, PLAY, MESSAGE, SEND = dict(x=100, y=35), dict(x=50, y=115), dict(x=100, y=165), dict(x=250, y=165)


class Web(MockDriver):
    """Edge with a page. enters: how many Enters or Search clicks it takes until results show."""
    def __init__(self, enters=1):
        super().__init__(app="msedge", surface="desktop"); self.needs_ui, self.settle_ms = True, 0
        self.page, self.title, self.values, self.enters, self.video = dict(HOME), "YouTube - Personal - Microsoft Edge", {}, enters, 0
        self.front, self.brought, self.tabs, self.blur, self.answers, self.window = None, [], ["YouTube"], 0, [], "w1"
    def _hit(self, x, y): return next((n for n, (l, t, w, h, r) in self.page.items() if l <= x < l + w and t <= y < t + h), "")
    def _target(self, n, window=None):
        return Target(self.app, window or self.window, self.title, n, self.page[n][4] if n in self.page else "document", False, False, self.values.get(n))
    def describe_point(self, x, y): return self.answers.pop(0) if self.answers else self._target(self._hit(x, y))
    def describe_window(self, window_id): return Target(self.app, window_id, self.title)
    def describe_focus(self):
        if self.blur: self.blur -= 1; return Target("", "0", "")
        return Target("chat", self.front, "Other", "Message", "edit") if self.front else self._target(self.focus)
    def bring(self, window_id, abort): self.brought.append(window_id); self.blur = 0
    def controls(self, window_id):
        return [{"name": n, "role": r, "cx": x + w / 2, "cy": y + h / 2, "w": w, "h": h} for n, (x, y, w, h, r) in self.page.items()] + [{"name": t, "role": "tabitem", "cx": 1, "cy": 1} for t in self.tabs]
    def capture(self, elements=False, region=None, display=0):
        els = [{"name": n, "role": r, "x": x + w // 2, "y": y + h // 2, "w": w, "h": h} for n, (x, y, w, h, r) in self.page.items()]
        pic = json.dumps([self.title, self.values, self.video, self.page]).encode()
        return Capture(pic, "image/png", 400, 300, 0, 0, 1, 1, 96, "mock", self.window, self.title, self.app, pic, els if elements else [])
    def unchanged_at(self, cap, x, y): return cap.snapshot == self.capture().snapshot
    def perform(self, a, p1, p2, abort, progress):
        self.log.append((a.kind, a.keys or (self._hit(*p1) if p1 else "") or a.text))
        n = self._hit(*p1) if p1 else self.focus
        if a.kind == "click" and n != "Search": self.focus = n
        if a.kind == "type_text": self.values[self.focus] = a.text
        if a.keys == "enter" and self.focus.startswith("Search") or a.kind == "click" and n == "Search":
            self.enters -= 1
            if self.enters == 0: self.title = f"{self.values.get('Search or ask a question')} - {self.title}"
        if a.keys == "ctrl+t": self.tabs.append("New tab"); self.title, self.focus = "New tab and 1 more page - Personal - Microsoft Edge", ""
        if a.keys == "ctrl+w": self.tabs.pop(); self.title = self.tabs[-1] + " - Personal - Microsoft Edge"


def web(answers=(), enters=1, **cfg):
    ui, d = FakeUI(["once", *answers]), Web(enters); cfg = {"allow_all_apps": True, "search_wait": .15, "hand_rest": 0, **cfg}
    h, d = make(d, ui, **cfg); return h, d, ui
def look(h): return h.observe(elements=True).frame_id
def search(h): return h.act_steps({"kind": "fill", "frame_id": look(h), "text": "nba 2027 draft", **BOX}, [{"kind": "press_keys", "keys": "enter"}])
def notes(ui): return [c[1] for c in ui.calls if c[0] == "text"]
def says(ui): return [c for c in ui.calls if c[0] == "status"]


class Search(unittest.TestCase):
    def test_a_chained_search_needs_no_yes_and_is_checked(self):
        h, d, ui = web(); r, done = search(h)
        self.assertEqual((r.status, done, len(ui.asked), d.log[-1]), ("ok", 2, 1, ("press_keys", "enter"))); self.assertIn("answered", r.message)

    def test_it_waits_while_no_window_has_the_keyboard(self):
        h, d, ui = web(); f = look(h); self.assertEqual(h.act({"kind": "fill", "frame_id": f, "text": "x", **BOX}).status, "ok")
        f = look(h); d.blur = 3; self.assertEqual(step(h, "press_keys", f, keys="enter").status, "ok"); self.assertEqual(d.brought, [])                # it came back by itself
        h, d, ui = web(); h.act({"kind": "fill", "frame_id": look(h), "text": "x", **BOX}); f = look(h); d.blur = 9999
        self.assertEqual(step(h, "press_keys", f, keys="enter").status, "ok"); self.assertEqual(d.brought, ["w1"])                                 # it did not: given back

    def test_a_key_never_goes_to_another_window(self):
        h, d, ui = web(); h.act({"kind": "fill", "frame_id": look(h), "text": "x", **BOX}); f = look(h); d.front = "w9"; n = len(d.log)
        self.assertEqual((step(h, "press_keys", f, keys="enter").error, len(d.log), d.brought), ("wrong_target", n, []))
        d.front, d.blur = None, 9999; h._hand_moved = time.monotonic() + 9; h.config.hand_rest = .01                                                 # the person is busy: focus is not taken
        self.assertRaises(HarnessError, h._focus_in, "w1", "main"); self.assertEqual((len(d.log), d.brought), (n, []))

    def test_a_page_that_did_not_answer_gets_one_more_try_then_the_truth(self):
        h, d, ui = web(enters=2); r, _ = search(h); self.assertIn("second try", r.message); self.assertEqual(d.log[-1], ("click", "Search"))
        h, d, ui = web(enters=2); del d.page["Search"]; r, _ = search(h); self.assertIn("second try", r.message); self.assertEqual(d.log[-1], ("press_keys", "enter"))
        h, d, ui = web(enters=9); r, _ = search(h); self.assertIn("not done yet", r.message); self.assertEqual(sum(x[1] in ("enter", "Search") for x in d.log), 2)

    def test_other_boxes_still_ask_before_enter(self):
        h, d, ui = web(["deny"]); r, done = h.act_steps({"kind": "fill", "frame_id": look(h), "text": "hi", **MESSAGE}, [{"kind": "press_keys", "keys": "enter"}])
        self.assertEqual((r.status, done, len(ui.asked)), ("denied", 1, 2)); self.assertNotIn(("press_keys", "enter"), d.log)


class Aim(unittest.TestCase):
    def test_an_app_that_names_the_control_late_is_not_refused(self):
        h, d, ui = web(); f = h.observe().frame_id; d.answers = [Target("msedge", "w1", d.title, "YouTube", "document")]
        self.assertEqual(step(h, "click", f, **PLAY).status, "ok"); self.assertEqual(d.log, [("click", "Play")])
        log = [e for e in h.log.recent if "target_changed" in json.dumps(e)]; self.assertIn("name", json.dumps(log)); self.assertNotIn("YouTube", json.dumps(log))
        h, d, ui = web(); f = h.observe().frame_id; d.answers = [d._target("Play"), Target("msedge", "w1", d.title, "", "pane")]                    # a blink the other way
        self.assertEqual(step(h, "click", f, **PLAY).status, "ok")

    def test_a_late_name_that_needs_a_yes_or_another_control_is_refused(self):
        h, d, ui = web(); f = h.observe().frame_id; d.answers = [Target("msedge", "w1", d.title, "", "document")]
        self.assertEqual((step(h, "click", f, **SEND).error, d.log), ("wrong_target", []))
        h, d, ui = web(); f = h.observe().frame_id; other = Target("msedge", "w1", d.title, "Like", "button"); d.answers = [d._target("Play")] + [other] * 99
        self.assertEqual((step(h, "click", f, **PLAY).error, d.log), ("wrong_target", []))
        h, d, ui = web(); f = h.observe().frame_id; d.answers = [d._target("Play"), d._target("Play", "w9")]
        self.assertEqual((step(h, "click", f, **PLAY).error, d.log), ("wrong_target", []))

    def test_a_moving_video_stops_neither_named_clicks_nor_scrolls(self):
        h, d, ui = web(); f = look(h); d.video += 1; self.assertEqual(step(h, "click", f, **PLAY).status, "ok")
        f = look(h); d.video += 1; self.assertEqual(step(h, "scroll", f, dy=3, x=390, y=290).status, "ok")
        f = h.observe().frame_id; d.video += 1; self.assertEqual(step(h, "click", f, **PLAY).error, "stale_frame")                                   # not known by name: strict
        d.hook = None; play = d.perform; d.perform = lambda *a: (setattr(d, "video", d.video + 1), play(*a))
        r, done = h.act_steps({"kind": "scroll", "frame_id": look(h), "dy": 1, "x": 5, "y": 5}, [{"kind": "click", **PLAY}, {"kind": "scroll", "dy": 1, "x": 5, "y": 5}]); self.assertEqual((r.status, done), ("ok", 3), r.message)

    def test_a_control_that_moved_is_found_again_only_if_it_is_the_same_one(self):
        h, d, ui = web(); f = look(h); d.page["Play"] = (20, 220, 60, 30, "button"); self.assertEqual(step(h, "click", f, **PLAY).status, "ok"); self.assertEqual(d.log, [("click", "Play")])
        h, d, ui = web(); f = look(h); d.page["Pause"] = d.page.pop("Play"); self.assertNotEqual(step(h, "click", f, **PLAY).status, "ok"); self.assertEqual(d.log, [])
        h, d, ui = web(["once"]); f = look(h); d.page["Send"] = (230, 220, 60, 30, "button"); self.assertNotEqual(step(h, "click", f, **SEND).status, "ok"); self.assertEqual(d.log, [])     # nothing consequential

    def test_three_refusals_in_a_row_say_to_go_another_way(self):
        h, d, ui = web(); out = [step(h, "click", "f_old", **PLAY).message for _ in range(3)]
        self.assertNotIn("another way", out[1]); self.assertIn("another way", out[2]); step(h, "click", **PLAY); self.assertNotIn("another way", step(h, "click", "f_old", **PLAY).message)


class Walk_away(unittest.TestCase):
    def test_what_was_asked_for_and_its_ordinary_steps_never_ask(self):
        h, d, ui = web(); step(h, "press_keys", keys="ctrl+t"); d.title, d.tabs[-1] = "YouTube and 1 more page - Personal - Microsoft Edge", "YouTube"; d.tabs[0] = "Mail"
        search(h); step(h, "scroll", dy=3, x=5, y=5); step(h, "click", look(h), **PLAY); d.tabs[-1] = "nba 2027 draft - YouTube"
        self.assertEqual(step(h, "press_keys", keys="ctrl+w").status, "ok"); self.assertEqual(len(ui.asked), 1)                                     # only sharing the screen

    def test_an_unanswered_card_is_never_a_yes_and_holds_up_nothing_else(self):
        h, d, ui = web(["timeout"]); r = h.act({"kind": "click", "frame_id": look(h), **SEND}); self.assertEqual((r.status, r.error, d.log), ("waiting", "no_answer", []))
        self.assertEqual(len(h.waiting), 1); self.assertIn("Send", h.waiting[0]); self.assertEqual(notes(ui)[-1]["ttl"], 0); self.assertIn("your yes", notes(ui)[-1]["text"])
        self.assertEqual(step(h, "click", look(h), **PLAY).status, "ok"); self.assertEqual(h.control, "running")                                    # the rest goes on
        n = len(ui.asked); self.assertEqual(step(h, "click", look(h), **SEND).error, "no_answer"); self.assertEqual(len(ui.asked), n)                # nobody there: not asked over and over
        h.on_ui_event({"event": "user_message", "text": "go ahead"}); h.drain_messages(); ui.answers = ["deny"]                                     # words alone do not press Send either
        self.assertEqual(step(h, "click", look(h), **SEND).error, "denied"); self.assertEqual((h.waiting, [x for x in d.log if x[1] == "Send"]), ([], []))
        h, d, ui = web(["timeout", "once"]); step(h, "click", look(h), **SEND); h.on_ui_event({"event": "user_message", "text": "go ahead"}); h.drain_messages()
        self.assertEqual(step(h, "click", look(h), **SEND).status, "ok"); self.assertEqual(h.waiting, []); self.assertIn(("clear", notes(ui)[0]["mark"]), ui.calls)

    def test_a_no_is_final_until_they_say_something_new(self):
        h, d, ui = web(["deny", "once"]); self.assertEqual(step(h, "click", look(h), **SEND).error, "denied"); n = len(ui.asked)
        r = step(h, "click", look(h), **SEND); self.assertEqual((r.error, len(ui.asked), d.log), ("denied", n, []))
        h.on_ui_event({"event": "stop"}); self.assertEqual(step(h, "click", "f", **PLAY).error, "stopped"); self.assertEqual(d.log, [])

    def test_the_second_card_waits_less_while_nobody_is_there(self):
        waits = []
        class UI(FakeUI):
            def approve(self, *a, timeout=50, **k): waits.append(timeout); return super().approve(*a, timeout=timeout, **k)
        h, d = make(Web(), UI(["once", "timeout", "timeout"]), allow_all_apps=True, hand_rest=0); step(h, "click", look(h), **SEND); step(h, "press_keys", look(h), keys="delete")
        self.assertEqual(waits[1:], [50, 12]); self.assertEqual(len(h.waiting), 2)


class Tabs(unittest.TestCase):
    def own(self, answers=()):
        h, d, ui = web(answers); step(h, "press_keys", keys="ctrl+t"); d.title, d.tabs[-1] = "Draft - YouTube and 1 more page - Personal - Microsoft Edge", "Draft - YouTube"; h.observe(); return h, d, ui

    def test_only_its_own_tab_closes_without_asking(self):
        h, d, ui = self.own(["deny"]); self.assertEqual(h.open_tabs, 1); self.assertEqual(step(h, "press_keys", keys="ctrl+w").status, "ok"); self.assertEqual((h.open_tabs, len(ui.asked)), (0, 1))
        self.assertEqual(step(h, "press_keys", keys="ctrl+w").error, "denied"); self.assertEqual(len(ui.asked), 2)                                   # the user's own tab is in front now

    def test_playing_unsent_or_uncertain_tabs_ask(self):
        def playing(h, d): d.tabs[-1] += " - Audio playing"
        def typed(h, d): step(h, "fill", look(h), text="hello", **MESSAGE)
        def theirs(h, d): d.focus = "Message"; d.values["Message"] = "half a thought"
        def switched(h, d): h.on_ui_event({"event": "human", "kind": "click"}); d.title = "YouTube and 1 more page - Personal - Microsoft Edge"
        def twins(h, d): h.on_ui_event({"event": "human", "kind": "click"}); d.tabs[0] = "Draft - YouTube"
        for change in (playing, typed, theirs, switched, twins):
            h, d, ui = self.own(["deny"]); change(h, d); r = step(h, "press_keys", keys="ctrl+w"); self.assertEqual((r.error, len(ui.asked)), ("denied", 2), change.__name__); self.assertEqual(len(d.tabs), 2)

    def test_other_apps_still_ask_before_ctrl_w(self):
        h, d, ui = desktop(answers=["deny"], allow_all_apps=True); self.assertEqual(step(h, "press_keys", keys="ctrl+w").error, "denied")


class Words(unittest.TestCase):
    def hear(self, h, text, source="voice"): h.on_ui_event({"event": "user_message", "text": text, "source": source})

    def test_noise_and_nods_do_not_stop_a_step_but_words_do(self):
        for s in ("mm", "Hmm.", "uh, um", "[music]", "(silence)", "and", "the"): self.assertTrue(_noise(s), s)
        for s in ("no", "stop", "wait", "yes", "music", "go", "so stop"): self.assertFalse(_noise(s), s)
        h, d = make(); f = h.observe().frame_id; self.hear(h, "Hmm."); self.assertEqual(step(h, "click", f, x=100, y=30).status, "ok"); self.assertEqual(h.drain_messages(), [])
        self.hear(h, "okay, thanks"); self.assertEqual(step(h, "click", x=100, y=30).status, "ok"); self.assertEqual(h.drain_messages()[0]["text"], "okay, thanks")
        for s in ("no", "yes", "wait"): self.hear(h, s); self.assertEqual(step(h, "click", x=100, y=30).error, "user_message", s); h.drain_messages()
        self.hear(h, "use the blue one"); self.hear(h, "okay"); self.assertEqual(step(h, "click", x=100, y=30).error, "user_message"); h.drain_messages()
        h.on_ui_event({"event": "pause"}); self.hear(h, "mm"); self.assertEqual(h.control, "paused")

    def test_a_question_is_marked_until_it_is_answered(self):
        for s in ("what is that", "so how many are left", "Is it done", "really?", "can you see this"): self.assertTrue(asks(s), s)
        for s in ("open YouTube", "can you open YouTube", "find what I need"): self.assertFalse(asks(s), s)
        h, d = make(); h.observe(); self.hear(h, "what is that"); self.assertIn(("heard",), h.ui.calls); self.assertTrue(h.drain_messages()[0]["question"]); self.assertTrue(h.unanswered)
        h.say("A form."); self.assertEqual(h.unanswered, "")


class Notes(unittest.TestCase):
    def test_replies_go_beside_the_work(self):
        h, d = make(); h.say("Hello"); self.assertEqual(h.ui.calls[-1], ("say", "Hello", False))                                                       # nothing seen yet
        h.observe(elements=True); step(h, "click", x=100, y=30); h.observe(elements=True); h.say("Found it"); n = notes(h.ui)[-1]
        self.assertEqual((n["x"], n["y"], n["w"], n["h"], n["reply"]), (20, 20, 200, 30, True)); self.assertEqual(len(n["avoid"]), 3); h.say("Next"); self.assertIn(("clear", n["mark"]), h.ui.calls)

    def test_times(self):
        h, d = make(); self.assertEqual(h.reading_time("hi", 40), 40); self.assertEqual(h.reading_time("hi", 2), 5); self.assertGreater(h.reading_time("x" * 280, 2), 20)
        from skydive.adapters.mcp_server import Server
        s = Server(h, out=io.BytesIO(), owns_session=False); h.observe(); show = lambda **k: s.t_show_text({"x": 50, "y": 50, **k}, None)[0]
        for want in (40, 20, 25): r = show(text="Which one do you want?", seconds=want); self.assertEqual((r["stays_seconds"], notes(h.ui)[-1]["ttl"]), (want, want)); self.assertNotIn("seconds", r)
        self.assertEqual(show(text="Hi", seconds=1)["stays_seconds"], 5); self.assertEqual(show(text="Hi")["stays_seconds"], "until cleared")
        self.assertEqual(show(text="Which?", seconds=3, needs_answer=True)["stays_seconds"], "until answered"); mark = notes(h.ui)[-1]["mark"]; self.assertEqual(notes(h.ui)[-1]["ttl"], 0)
        h.say("Go on?", needs_answer=True); second = notes(h.ui)[-1]["mark"]; h.say("An update"); cleared = [c[1] for c in h.ui.calls if c[0] == "clear"]; self.assertNotIn(mark, cleared); self.assertNotIn(second, cleared)
        h.on_ui_event({"event": "user_message", "text": "the first"}); cleared = [c[1] for c in h.ui.calls if c[0] == "clear"]; self.assertIn(mark, cleared); self.assertIn(second, cleared)


class Alive(unittest.TestCase):
    def hints(self, h): return [c[2] for c in says(h.ui) if len(c) > 2 and c[2]]

    def test_a_sign_of_life_while_working_and_none_otherwise(self):
        cfg = dict(pulse_after=.1, quiet_after=.4); h, d = make(**cfg); h.observe(); time.sleep(.25); self.assertEqual(self.hints(h), ["Still working on test"])
        self.assertTrue([c for c in h.ui.calls if c[0] == "cursor" and c[-1] == "thinking"]); time.sleep(.4); self.assertIn("Nothing from Claude", self.hints(h)[-1]); time.sleep(.3); self.assertEqual(len(self.hints(h)), 2)
        h.touch(); self.assertEqual(says(h.ui)[-1], ("status", "working", ""))
        for end in (lambda h: h.finish("main"), lambda h: h.on_ui_event({"event": "stop"}), lambda h: h.on_ui_event({"event": "pause"}), lambda h: h.end(), lambda h: h.wait_for_user(.01)):
            h, d = make(**cfg); h.observe(); end(h); n = len(self.hints(h)); time.sleep(.6); self.assertEqual(len(self.hints(h)), n)

    def test_a_running_call_is_not_silence(self):
        h, d = make(pulse_after=.1)
        with h.calling(): time.sleep(.3)
        self.assertEqual(self.hints(h), [])

    def test_limits_name_themselves_and_start_over(self):
        with self.assertRaises(HarnessError) as e: Budget(max_actions=3, actions=3).check("action")
        self.assertIn("all 3 of its actions", e.exception.message); self.assertIn("Action limit per session", e.exception.message)
        for b, what, name in ((Budget(max_images=1, images=1), "image", "Picture limit"), (Budget(max_seconds=0), "", "Time limit")):
            with self.assertRaises(HarnessError) as e: b.check(what)
            self.assertIn(name, e.exception.message)
        images = lambda env: make(**{k: getattr(Config.from_env(env), k) for k in ("max_actions", "max_images", "max_minutes")})[0].budget
        b = images({}); self.assertEqual((b.max_actions, b.max_images, b.max_seconds), (200, 1000, 10800)); self.assertEqual(images({"SKYDIVE_MAX_ACTIONS": "5000"}).max_images, 5000)
        self.assertEqual(images({"SKYDIVE_MAX_IMAGES": "50", "SKYDIVE_MAX_MINUTES": "60"}).max_images, 50)
        h, d = make(); h.budget.images = h.budget.actions = 99; h.end(); h.start("again"); self.assertEqual((h.budget.images, h.budget.actions), (0, 0))


class Limit(unittest.TestCase):
    def server(self, h):
        from skydive.adapters.mcp_server import Server
        s = Server(h, out=io.BytesIO(), owns_session=False); sent = []; s._send = sent.append
        def call(name, **args):
            s._call(1, {"name": "skydive_" + name, "arguments": args}, threading.Event()); return json.loads(sent[-1]["result"]["content"][0]["text"])
        return s, call

    def full(self):
        h, d = make(); f = h.observe().frame_id; h.budget.actions = h.budget.max_actions
        r = step(h, "click", f, x=100, y=30); self.assertEqual(r.error, "budget_exceeded"); return h, d, r

    def test_the_bar_names_the_limit_until_it_is_reset(self):
        h, d, r = self.full(); self.assertEqual(says(h.ui)[-1], ("status", "budget", r.message)); self.assertIn("Reset limit", r.message); self.assertIn("restarted", r.message)
        h.wait_for_user(.01); self.assertEqual(says(h.ui)[-1][1], "budget"); self.assertEqual(h.status()["limit_reached"], r.message)
        h.on_ui_event({"event": "limit_reset"}); self.assertEqual((says(h.ui)[-1][1], h.limited, h.status()["limit_reached"]), ("listening", "", ""))

    def test_a_click_starts_from_zero_and_reaches_claude_at_once(self):
        h, d, r = self.full(); s, call = self.server(h); agent, seen = h.agents["main"], len(h.agents)
        threading.Timer(.2, h.on_ui_event, ({"event": "limit_reset"},)).start(); t = time.monotonic(); out = call("wait_for_user", seconds=20)
        self.assertIn("limit_reset", out); self.assertLess(time.monotonic() - t, 2); self.assertEqual(h.budget.actions, 0); self.assertTrue(h.active); self.assertIs(h.agents["main"], agent); self.assertEqual(len(h.agents), seen)
        self.assertNotIn("limit_reset", call("status")); self.assertEqual(step(h, "click", x=100, y=30).status, "ok")
        h.on_ui_event({"event": "limit_reset"}); self.assertIn("limit_reset", call("observe"))                                                      # or with whatever Claude does next

    def test_the_time_limit_is_reset_too_and_keeps_its_length(self):
        h, d = make(); h.budget.max_seconds = 60; h.budget.started -= 61; self.assertRaises(HarnessError, h.observe); h.on_ui_event({"event": "limit_reset"}); h.observe(); self.assertEqual(h.budget.max_seconds, 60)

    def test_a_picture_limit_shows_on_the_bar_as_well(self):
        h, d = make(); s, call = self.server(h); h.budget.images = h.budget.max_images; self.assertEqual(call("observe")["error"], "budget_exceeded"); self.assertEqual(says(h.ui)[-1][1], "budget")

    def test_nothing_but_the_button_resets(self):
        h, d, r = self.full(); s, call = self.server(h)
        for text, source in (("reset limit", "voice"), ("I pressed reset limit", "text")): h.on_ui_event({"event": "user_message", "text": text, "source": source})
        h.drain_messages(); self.assertEqual(h.budget.actions, h.budget.max_actions)
        s.names = s.names | {"skydive_panel_do"} if isinstance(s.names, (set, frozenset)) else [*s.names, "skydive_panel_do"]                      # as in the Claude app
        self.assertEqual(call("panel_do", action="limit_reset")["status"], "refused"); out = []; s._send = out.append
        s._call(1, {"name": "skydive_limit_reset", "arguments": {}}, threading.Event()); self.assertEqual(out[0]["error"]["code"], -32602)
        from skydive.adapters.mcp_server import COORDINATOR_TOOLS, PANEL_TOOLS, TOOLS
        self.assertFalse([t["name"] for t in TOOLS + PANEL_TOOLS + COORDINATOR_TOOLS if "reset" in t["name"]]); self.assertTrue(h.limited); self.assertEqual(h.budget.actions, h.budget.max_actions)
        pill = (Path(__file__).parents[1] / "skydive/ui/native/Pill.cs").read_text(encoding="utf-8")
        self.assertEqual(pill.count('Wire.Event("limit_reset")'), 1); self.assertIn('if (Brand.Human()) Wire.Event("limit_reset")', pill)            # real clicks only, as for Resume

    def test_a_new_session_starts_at_zero_and_still_asks_to_share_the_screen(self):
        h, d, ui = web(["once"]); h.budget.max_seconds = 60; h.budget.started -= 3741; self.assertRaises(HarnessError, h.observe); h.end(); h.start("again")
        self.assertLess(h.budget.report()["seconds"][0], 2); h.observe(); self.assertEqual((h.limited, len(ui.asked)), ("", 2))

    def test_a_finished_helper_leaves_the_screen(self):
        h, d, r = self.full(); s, call = self.server(h); gone = []; h.ui.remove = gone.append; h.start("Find food", "scout", "Scout")
        call("finish_task", agent_id="scout"); self.assertEqual((gone, list(h.agents)), (["scout"], ["main"]))
        call("finish_task"); self.assertEqual((gone, list(h.agents)), (["scout"], ["main"]))

    def test_in_the_app_a_reset_starts_the_next_turn(self):
        h, d, r = self.full(); h.pushes_messages = True; h.on_ui_event({"event": "limit_reset"}); self.assertIn("Carry on", h.drain_messages()[0]["text"]); self.assertFalse(h.take_reset())


class Looks(unittest.TestCase):
    ROOT = Path(__file__).parents[1]

    def test_twenty_scenes_come_with_it(self):
        import struct
        files = sorted((self.ROOT / "skydive/ui/characters").glob("*.png")); self.assertEqual(len(files), 20)
        for f in files: self.assertEqual(struct.unpack(">II", f.read_bytes()[16:24]), (145, 24 * 60), f.name); self.assertTrue(f.stem.endswith("-13.33fps"))

    def test_the_mark_is_slipstreams_own_and_a_local_one_can_replace_it(self):
        from skydive.adapters.mcp_server import own_mark
        html = (self.ROOT / "skydive/adapters/panel.html").read_text(encoding="utf-8"); arrow = re.search(r'Arrow = "([^"]+)"', (self.ROOT / "skydive/ui/native/Brand.cs").read_text(encoding="utf-8"))[1]
        self.assertIn(f'<path id="mark" d="{arrow}"', html)
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "mark.txt"; self.assertEqual(own_mark(html, f), html)
            f.write_text("M2,2 L22,12 L2,22 z\n4,28\n"); self.assertIn('<path id="mark" d="M2,2 L22,12 L2,22 z"', own_mark(html, f))
            for bad in ("", '"><script>alert(1)</script>', "M2,2 url(x)", "M" + "1" * 30000): f.write_text(bad); self.assertEqual(own_mark(html, f), html)


if __name__ == "__main__":
    unittest.main()
