"""Real overlay helper in test mode. No mouse or keyboard input is generated."""
import threading, time, unittest
from fakes import make
from skydive.drivers.win32 import Win32Driver
from skydive.ui.overlay import OverlayUI


def similar(a, b):
    """Share of sampled pixels that match between two full captures."""
    pa, pb = a.snapshot[0], b.snapshot[0]
    n = range(0, len(pa) - 4, 4 * 97)
    return sum(pa[i:i + 3] == pb[i:i + 3] for i in n) / len(n)


class Reduced(unittest.TestCase):
    def test_reduced_motion_shows_final_state_at_once(self):
        ui = OverlayUI(test=True, reduce_motion=True); ui.start()
        try:
            ui.cursor("a", "#A8CFE8", "A", 200, 300); t = time.monotonic(); ui.cursor("a", "#A8CFE8", "A", 1200, 700); self.assertLess(time.monotonic() - t, .2)
            self.assertLess(ui.draw(agent="a", color="#A8CFE8", label="A", shape="line", points=[[200, 300], [900, 700]])["seconds"], .1)
            self.assertLess(ui.text(agent="a", color="#A8CFE8", label="A", x=300, y=300, text="x" * 60)["seconds"], .1)
            ui._send("test_input", what="message", text="hi"); ui._send("test_input", what="voice", text=".9"); time.sleep(.2); s = ui._ask("snapshot", 2); self.assertTrue(s["still"]); self.assertFalse(s["life"][0])
        finally: ui.close()


class Base(unittest.TestCase):
    def setUp(self):
        self.ui = OverlayUI(test=True); self.events = []
        self.ui.start(); self.ui.on_event = self.events.append

    def tearDown(self): self.ui.close()


class Design(Base):
    def test_layout_and_states_follow_the_design_kit(self):
        self.follows("design-claude")

    def follows(self, folder):
        import json; from pathlib import Path
        kit = json.loads((Path(__file__).parents[1] / "assets" / folder / "tokens.json").read_text(encoding="utf-8")); size = kit["size"]
        snap = lambda: self.ui._ask("snapshot", 2)
        time.sleep(.6); s = snap()
        self.assertEqual((s["composer"], s["pill"][1], s["below"], s["gap"]), ([size["composerWidth"], size["composerHeight"]], size["pillHeight"], size["safeEdge"], 6))
        self.ui._send("test_input", what="voice", text="0"); time.sleep(.1); self.assertFalse(snap()["composer_live"])        # inert at once
        time.sleep(.5); s = snap()
        self.assertEqual((s["mode"], s["composer"], s["bloom"], s["below"], s["gap"]), ("voice", None, [size["blossom"], size["blossomHitArea"]], size["safeEdge"], size["voiceGap"]))
        self.ui.status("working"); time.sleep(.3); self.assertTrue(snap()["pill_stop"])                # Stop stays in view in voice mode
        self.ui.status("paused"); time.sleep(.2); self.assertEqual((snap()["mic"], snap()["mode"], snap()["phase"]), (True, "voice", "Paused · say “resume”"))
        self.ui._send("test_input", what="voice", text="-1"); self.ui.status("idle"); time.sleep(.6); until(lambda: snap()["bloom"] is None, 2); self.assertIsNone(snap()["bloom"])      # fades fully, a little later on a busy PC
        self.ui.usage("15% of your weekly Claude limit used"); time.sleep(.2); self.assertEqual(snap()["usage"], "15% of your weekly Claude limit used"); self.ui.usage(None)
        def phase(): time.sleep(.3); return self.ui._ask("snapshot", 2)["phase"]
        self.assertEqual(phase(), "Ready")
        self.ui.status("working"); self.ui.task("main", "T", "#A8CFE8", "act"); self.assertTrue(phase().startswith("Doing the next step"))
        self.ui.task("main", "T", "#A8CFE8", "verify"); self.assertTrue(phase().startswith("Verifying the result"))
        self.ui._send("test_input", what="stop"); self.assertEqual(phase(), "Stopping")      # not "Stopped" until the harness says so
        self.ui.status("stopped"); self.assertEqual(phase(), "Stopped")
        self.ui.status("budget"); self.assertEqual(phase(), "Limit reached", self.ui._ask("snapshot", 2)); self.assertTrue(self.ui._ask("snapshot", 2)["reset"])
        self.ui.task("w1", "T", "#C4C5DF", "queued", "Names"); time.sleep(.2); self.assertEqual(self.ui._ask("snapshot", 2)["rows"], 1)
        self.ui.remove("w1"); time.sleep(.2); self.assertEqual(self.ui._ask("snapshot", 2)["rows"], 0)
        self.ui.status("idle"); self.ui.task("main", "", "#A8CFE8", "idle"); time.sleep(.3)

    def test_bloom_follows_the_voice_and_rests_in_silence(self):
        shape = lambda: self.ui._ask("snapshot", 2)["shape"]
        def talk():
            for _ in range(12): self.ui._send("test_input", what="voice", text="1"); time.sleep(.05)
        for _ in range(3): talk()                                                                  # past the entrance
        s = shape(); self.assertTrue(1.05 < s[0] < 1.2 and s[0] == s[1] and s[3] > 1.3, s)         # the rays draw the voice
        time.sleep(1.2); a = shape(); time.sleep(.4); b = shape(); self.assertNotEqual(a, b); self.assertLess(b[3], 1.2)      # quiet, but alive
        self.ui.status("paused"); end = time.monotonic() + 3; time.sleep(1); a = shape(); time.sleep(.3); b = shape()
        while time.monotonic() < end and max(abs(x - y) for x, y in zip(a[:5], b[:5])) > .02: a = b; time.sleep(.3); b = shape()      # a busy PC draws fewer frames, so it takes longer to come to rest
        for x, y in zip(a[:5], b[:5]): self.assertAlmostEqual(x, y, delta=.02)                      # paused means still
        self.ui.status("idle"); seen = [b[5]]
        for _ in range(3): self.ui._send("test_input", what="voice", text="-1"); time.sleep(.45); self.ui._send("test_input", what="voice", text="0"); time.sleep(.2); seen.append(shape()[5])
        self.assertTrue(all(x != y for x, y in zip(seen, seen[1:])), seen)                          # a different entrance each time

    def test_sound_effects_follow_events_and_the_choice_is_kept(self):
        from pathlib import Path
        import tempfile
        self.ui.close(); d = Path(tempfile.mkdtemp(prefix="slip-")); self.ui.place_file = d / "place.txt"; self.ui.start(); time.sleep(.5)
        sound = lambda: self.ui._ask("snapshot", 2)["sound"]; send = lambda w, x="": (self.ui._send("test_input", what=w, text=x), time.sleep(.25))
        self.assertEqual(sound()[0], "warm"); self.ui.say("Hi"); time.sleep(.2); self.assertEqual(sound()[1], "reply"); send("message", "yo"); self.assertEqual(sound()[1], "sent")
        self.ui.status("working"); self.ui.status("stopped"); time.sleep(.2); self.assertEqual(sound()[1], "stopped"); self.ui.status("idle"); self.ui.task("main", "T", "#A8CFE8", "done"); time.sleep(.2); self.assertEqual(sound()[1], "done")
        for want in ("glass", "wood", "off"): send("sound"); self.assertEqual(sound()[0], want)
        self.assertEqual((d / "sound.txt").read_text(), "off"); self.ui.close(); self.ui.start(); time.sleep(.5); self.assertEqual(sound()[0], "off")

    def test_fifty_little_scenes_come_round_before_any_repeats(self):
        seen = []
        for i in range(100): self.ui.say(f"Here is reply number {i}"); time.sleep(.05); seen.append(self.ui._ask("snapshot", 2)["buddy"])
        self.assertEqual((sorted(seen[:50]), sorted(seen[50:])), (list(range(50)), list(range(50)))); self.assertNotEqual(seen[49], seen[50])
        self.assertTrue(self.ui.alive)

    def test_reset_limit_shows_only_at_a_limit_and_reports_the_click(self):
        got = []; self.ui.on_event = got.append; snap = lambda: self.ui._ask("snapshot", 2)
        self.ui.status("working"); time.sleep(.3); self.assertFalse(snap()["reset"]); self.ui.status("budget", "Limit reached: all 200 actions."); time.sleep(.4); self.assertTrue(snap()["reset"])
        self.ui._send("test_input", what="limit"); time.sleep(.3); self.assertIn("limit_reset", [e.get("event") for e in got]); self.ui.status("idle")

    def test_a_longer_reply_beside_the_work_brings_a_scene(self):
        kw = dict(agent="a", color="#A8CFE8", label="A", x=500, y=500, w=80, h=30, ttl=0); self.assertTrue(self.ui.text(text="Here is what I found on that page.", reply=True, mark="r1", **kw)["placed"]); self.ui.clear(mark="r1")

    def test_replies_are_text_only(self):
        self.ui.say("Hello there"); time.sleep(.3); self.assertEqual(self.ui._ask("snapshot", 2)["caption"], "Hello there")
        from pathlib import Path
        code = (Path(__file__).parents[1] / "skydive/ui/native/Voice.cs").read_text(encoding="utf-8"); self.assertNotIn("SpeakAsync", code)

    def test_notes_avoid_controls_and_erase_one_by_one(self):
        n = lambda **k: self.ui.text(agent="a", color="#A8CFE8", label="A", text="A short note", **k); items = lambda: self.ui._ask("stats", 2)["items"]
        self.assertTrue(n(x=700, y=400, mark="m1")["placed"]); self.ui.draw(agent="a", color="#A8CFE8", label="A", shape="line", points=[[200, 300], [500, 300]], mark="m2"); time.sleep(1.3)
        self.assertEqual(items(), 2); self.ui.clear(mark="m1"); time.sleep(.5); self.assertEqual(items(), 1)
        self.assertFalse(n(x=700, y=400, avoid=[[0, 0, 5000, 5000]])["placed"]); time.sleep(.2); self.assertEqual((items(), self.ui._ask("snapshot", 2)["caption"]), (1, "A short note"))


class Place(Base):
    def test_the_bar_and_cursor_go_to_another_monitor_and_back(self):
        from skydive.drivers.win32 import Win32Driver, MONITORINFOEX, user32; from skydive.ui.base import NullUI; import ctypes
        mons = []
        for m in Win32Driver(NullUI())._monitors():
            i = MONITORINFOEX(cbSize=ctypes.sizeof(MONITORINFOEX)); user32.GetMonitorInfoW(ctypes.c_void_p(m[0]), ctypes.byref(i)); r = i.rcMonitor; mons.append((r.left, r.top, r.right, r.bottom))
        if len(mons) < 2: self.skipTest("one monitor")
        bar = lambda: self.ui._ask("snapshot", 2)["bar"]; time.sleep(.5); home = bar()
        for l, t, r, b in (mons[1], mons[0]):
            self.ui.over((l + r) / 2, (t + b) / 2); time.sleep(.6); x, y, x2 = bar(); self.assertTrue(l <= x < x2 <= r and t <= y < b, (x, y, x2, (l, t, r, b))); self.assertAlmostEqual((x + x2) / 2, (l + r) / 2, delta=4)
        for a, b in zip(bar(), home): self.assertAlmostEqual(a, b, delta=4)

    def test_move_resize_hide_and_remember(self):
        import tempfile; from pathlib import Path
        snap = lambda: self.ui._ask("snapshot", 2); send = lambda w, x="": (self.ui._send("test_input", what=w, text=x), time.sleep(.45))
        self.ui.close(); self.ui.place_file = f = Path(tempfile.mkdtemp(prefix="slip-")) / "place.txt"; self.ui.start(); time.sleep(.5); home = snap()["bar"]
        send("move", "700,240,1.5"); until(lambda: snap()["bar"][1] < 400, 2); s = snap(); w = s["bar"][2] - s["bar"][0]
        self.assertTrue(s["top"]); self.assertAlmostEqual(w / (home[2] - home[0]), 1.5, delta=.02); self.assertAlmostEqual((s["bar"][0] + s["bar"][2]) / 2, 700, delta=2)
        out = []; t = threading.Thread(target=lambda: out.append(self.ui.approve("T", "long " * 60, "S", 4))); t.start(); time.sleep(.6)
        d = snap()["dock"]; self.assertGreaterEqual(d[1], 0); self.assertAlmostEqual(snap()["bar"][1], s["bar"][1], delta=2)   # card opens below, on screen
        self.ui._send("test_input", what="deny"); t.join()
        send("move", "-9000,99999,9"); s = snap(); self.assertGreaterEqual(s["bar"][0], 0 if s["bar"][0] >= 0 else -1e5); self.assertEqual(s["zoom"], 2)
        send("move", "700,240,1.2"); until(lambda: abs(snap()["zoom"] - 1.2) < .01 and snap()["bar"][1] < 400, 4); at = snap()["bar"]; self.ui.close(); self.ui.start(); time.sleep(.6); until(lambda: abs(snap()["bar"][0] - at[0]) < 3, 4)
        for a, b in zip(snap()["bar"], at): self.assertAlmostEqual(a, b, delta=3)
        send("hide"); self.assertFalse(snap()["visible"]); self.assertFalse([e for e in self.events if e["event"] == "pause"])
        send("show"); self.assertTrue(snap()["visible"])
        self.ui.status("working"); time.sleep(.2); send("hide"); self.assertTrue([e for e in self.events if e["event"] == "pause"])       # no hidden work
        t = threading.Thread(target=lambda: self.ui.approve("T", "D", timeout=1)); t.start(); time.sleep(.5); self.assertTrue(snap()["visible"]); t.join()
        send("reset"); self.assertEqual((snap()["bar"], f.read_text()), (home, ""))


class Own(Base):
    def test_your_own_characters_play_next_and_bad_sheets_are_skipped(self):
        import sys, tempfile
        from pathlib import Path
        root = Path(__file__).parents[1]; sys.path.insert(0, str(root / "packaging")); from make_character_example import N, W, png, sheet
        self.assertEqual((root / "assets/characters/example-dash.png").read_bytes(), png(sheet(), W)); rows = sheet(); self.assertEqual(len(rows), 36 * N)
        self.ui.close(); d = Path(tempfile.mkdtemp(prefix="slip-")); mine = d / "characters"; mine.mkdir(); self.ui.place_file = d / "place.txt"; self.ui.start(); time.sleep(.5)
        def say(): self.ui.say("Here is a reply that is long enough"); time.sleep(.15); s = self.ui._ask("snapshot", 2); return s["buddy_own"], s["room"]
        self.assertEqual(say(), (False, 38)); (mine / "dash-15fps.png").write_bytes(png(rows, W)); self.assertEqual(say(), (True, 74)); self.assertEqual(say(), (False, 38))      # a new one plays next, then joins the mix
        big = [b"\0" + b"".join(r[1 + i * 4:5 + i * 4] * 2 for i in range(W)) for r in rows[:72] for _ in (0, 1)]; (mine / "big.png").write_bytes(png(big, W * 2)); self.assertTrue(say()[0])      # an exact enlargement
        low = [b"\0" + bytes((200, 90, 60, 255)) * 145] * 48; (mine / "low.png").write_bytes(png(low, 145)); self.assertEqual(say(), (True, 50))      # the lower size works too
        (mine / "odd.png").write_bytes(png(rows[:50], W)); self.assertFalse(say()[0]); (mine / "torn.png").write_bytes(png(rows, W)[:900]); say(); (mine / "text.png").write_text("no"); self.assertFalse(say()[0]); self.assertTrue(self.ui.alive)
        seen = [say()[0] for _ in range(20)]; self.assertLess(sum(seen), 5); [f.unlink() for f in mine.iterdir()]; self.assertFalse(say()[0])
        for i in range(30): (mine / f"set{i:02d}.png").write_bytes(png(low, 145))         # a whole set is shuffled in with the fifty, now and after a restart
        for again in (False, True):
            if again: self.ui.close(); self.ui.start(); time.sleep(.5)
            seen = [say()[0] for _ in range(24)]; self.assertTrue(1 <= sum(seen) <= 20, seen)


class Photo(Base):
    def test_the_photographer_plays_once_in_a_while_and_makes_way_for_replies(self):
        snap = lambda: self.ui._ask("snapshot", 2); time.sleep(.4); bar = snap()["bar"]
        self.ui.snap(); time.sleep(.3); s = snap(); self.assertEqual((s["snap"], s["bar"]), ([True, 1], bar))        # the bar does not move
        self.ui.say("Here is a reply that is long enough"); time.sleep(.2); self.assertEqual(snap()["snap"], [False, 1])
        self.ui.snap(); time.sleep(.2); self.assertEqual(snap()["snap"], [False, 1])                                       # neither over a reply nor again so soon


class Calm(Base):
    def test_a_note_goes_where_it_covers_no_words(self):
        import subprocess, sys
        code = ("import tkinter as t; r=t.Tk(); r.overrideredirect(1); r.attributes('-topmost',1); r.geometry('1100x560+100+100'); c=t.Canvas(r,bg='white',highlightthickness=0); c.pack(fill='both',expand=1)\n"
                "for y in range(6,560,17):\n for x in range(4,1100,330):\n  if not (x>600 and 250<y<420): c.create_text(x,y,anchor='w',text='words and more words that a person is reading now',font=('Segoe UI',11))\n"
                "r.update(); print('up',flush=True); r.after(9000,r.destroy); r.mainloop()")
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(p.stdout.readline().strip(), "up"); time.sleep(.4)
            t = time.monotonic(); r = self.ui.text(agent="a", color="", label="A", x=600, y=330, w=60, h=30, size=15, text="Easy to read here"); took = time.monotonic() - t
            x, y, w, h = self.ui._ask("stats", 2)["notes"][0]; self.assertTrue(r["placed"]); self.assertLess(took, 3)      # about .3 s on a quiet PC
            self.assertTrue(740 < x and x + w < 1200 and 345 < y and y + h < 520, (x, y, w, h))                         # the empty patch, not the words beside it
        finally: p.kill(); p.wait(); p.stdout.close()


class Peel(Base):
    def test_a_close_up_is_dragged_out_and_clicks_pass_through_it(self):
        import ctypes, io; from ctypes import wintypes; from PIL import Image
        u = ctypes.windll.user32; u.WindowFromPoint.restype = wintypes.HWND; u.WindowFromPoint.argtypes = [wintypes.POINT]
        u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        def owner():
            n = wintypes.DWORD(); u.GetWindowThreadProcessId(u.WindowFromPoint(wintypes.POINT(400, 300)), ctypes.byref(n)); return n.value
        b = io.BytesIO(); Image.new("RGB", (500, 300), "red").save(b, "JPEG"); items = lambda: self.ui._ask("stats", 2)["items"]
        time.sleep(.5); under = owner(); peel = lambda **k: self.ui.peel("a", "", "Claude", (200, 150, 500, 300), b.getvalue(), **k)
        peel(); time.sleep(.6); self.assertEqual((items(), owner()), (1, under)); peel(); peel(asked=True); self.assertEqual(items(), 1)        # never two at once
        until(lambda: items() == 0, 5); self.assertEqual(items(), 0)
        self.ui.peel("a", "", "Claude", (200, 150, 500, 300), b""); time.sleep(.3); self.assertEqual(items(), 1)                               # a picture too big to send
        self.ui.status("stopped"); time.sleep(.2); self.assertEqual(items(), 0)
        self.ui.status("listening"); self.ui.box("a", "", "Claude", (200, 150, 500, 300)); time.sleep(.3); self.ui.box("a", "", "Claude", (220, 200, 500, 300)); time.sleep(1.8)
        s = self.ui._ask("stats", 2); self.assertEqual((s["items"], s["ticking"], owner()), (1, False, under))                                  # one box, at rest, clicks go through
        self.ui.box("a"); time.sleep(.2); self.assertEqual(items(), 0)


class Lively(Base):
    def test_the_bar_moves_when_sending_and_talking_and_rests_after(self):
        life = lambda: self.ui._ask("snapshot", 2)["life"]; say = lambda what, text="": self.ui._send("test_input", what=what, text=text); time.sleep(.8)
        def comes(fn): until(fn, 4); return fn()
        # life: moving, open, tallest wave, rings, words
        self.assertFalse(life()[0]); say("message", "Open my notes"); s = life(); self.assertTrue(s[0] and s[3] == 2 and s[4], s)
        self.assertTrue(comes(lambda: not life()[0])); say("tap"); s = life(); self.assertTrue(s[0] and s[3] >= 2, s)
        time.sleep(1); quiet = life(); self.assertGreater(quiet[1], .9); self.assertLess(quiet[2], 8)
        for _ in range(5): say("voice", ".9"); time.sleep(.08)
        self.assertGreater(life()[2], 20); time.sleep(1.2); self.assertLess(life()[2], 8)                   # the waves follow the voice
        self.ui.status("paused"); self.assertTrue(comes(lambda: not life()[0]))                                # paused means still
        self.ui.status("idle"); self.assertTrue(comes(lambda: life()[1] > .9)); say("voice", "-1"); self.assertTrue(comes(lambda: not life()[0]))


class Smooth(Base):
    def test_animation_takes_time_and_then_rests(self):
        self.ui.cursor("a", "#4C8DFF", "A", 200, 300)
        t = time.monotonic(); self.ui.cursor("a", "#4C8DFF", "A", 1200, 700); took = time.monotonic() - t
        self.assertTrue(.2 < took < .9, took)      # 220 ms glide plus the round trip
        self.ui._ask("stats", 2)
        s = self.ui.text(agent="a", color="#4C8DFF", label="A", x=300, y=300, text="word " * 8 + "ab")["seconds"]
        self.assertAlmostEqual(s, 1.42, delta=.1)
        time.sleep(s + .8)
        st = self.ui._ask("stats", 2)
        self.assertGreater(st["frames"], 30); self.assertFalse(st["ticking"])
        self.ui.clear(); time.sleep(.5); self.assertEqual(self.ui._ask("stats", 2)["items"], 0)


class Themes(Base):
    def test_there_is_one_look_and_an_old_choice_is_ignored(self):
        import tempfile; from pathlib import Path
        self.ui.close(); d = Path(tempfile.mkdtemp(prefix="slip-")); (d / "theme.txt").write_text("glass"); self.ui.place_file = d / "place.txt"; self.ui.start(); time.sleep(.8); s = self.ui._ask("snapshot", 2)      # chosen before the Glass look was removed
        self.assertEqual((s["theme"], s["ink"], s["bar_color"], s["frost"]), ("claude", "#FF3D3929", "#C7F4F3EE" if s["frosted"] else "#FFF4F3EE", s["frosted"]))

    def test_glass_effect_makes_way_for_voice_and_hiding(self):
        snap = lambda: self.ui._ask("snapshot", 2); time.sleep(.6)
        if not snap()["frosted"]: self.skipTest("Windows transparency effects are off")
        self.ui._send("test_input", what="voice", text="0"); time.sleep(.6); self.assertFalse(snap()["frost"])
        self.ui._send("test_input", what="voice", text="-1"); time.sleep(.7); self.assertTrue(snap()["frost"])


def until(fn, s=5):
    end = time.monotonic() + s
    while time.monotonic() < end and not fn(): time.sleep(.05)


class Call(Base):
    def test_settled_words_go_out_while_the_person_still_talks(self):
        send = lambda w, x="": self.ui._send("test_input", what=w, text=x); early = lambda: [e["text"] for e in self.events if e["event"] == "user_talking"]
        send("voice", "0"); time.sleep(.5); send("heard", ".9|Open my notes"); until(early, 1); self.assertEqual((early(), self.said()), (["Open my notes"], []))
        send("heard", ".9|and make a list"); until(lambda: early()[1:], 1); self.assertEqual(early()[1:2], ["Open my notes and make a list"]); until(self.said); self.assertEqual(len(self.said()), 1)
        self.events.clear(); send("heard", ".3|Mumble mumble mumble"); until(self.said); self.assertEqual(early(), [])                       # unclear words wait for the end

    def test_a_whole_request_goes_at_once_and_an_unfinished_one_waits(self):
        send = lambda w, x="": self.ui._send("test_input", what=w, text=x); send("voice", "0"); time.sleep(.5)
        def took(s): self.events.clear(); t = time.monotonic(); send("heard", ".9|" + s); until(self.said); self.assertEqual(self.ui._ask("snapshot", 2)["hint"], ""); return time.monotonic() - t
        self.assertLess(took("Open my notes"), .85)
        for s in ("Open my notes and", "Go to the", "Open my notes,", "Um"): self.assertGreater(took(s), 1.1, s)

    def said(self): return [(e["text"], e["unsure"]) for e in self.events if e["event"] == "user_message"]

    def test_voice_mode_works_like_a_call(self):
        send = lambda w, x="": self.ui._send("test_input", what=w, text=x); snap = lambda: self.ui._ask("snapshot", 2)
        send("voice", "0"); time.sleep(.5); send("heard", ".9|Open my notes and"); time.sleep(.8); self.assertEqual(self.said(), []); send("heard", ".8|make a list"); time.sleep(.15); self.assertEqual(self.said(), [])      # still talking
        until(self.said); self.assertEqual(self.said(), [("Open my notes and make a list", False)])
        send("heard", ".1|Uh"); send("heard", ".3|The blue one"); until(lambda: self.said()[1:]); self.assertEqual(self.said()[1:], [("The blue one", True)]); self.assertEqual((snap()["mode"], snap()["mic"]), ("voice", True))
        self.ui.status("working"); send("spoken:stop"); time.sleep(.2); self.ui.status("stopped"); send("heard", ".9|Use the other folder"); time.sleep(1.5)
        self.assertEqual(len(self.said()), 2); self.assertTrue(snap()["mic"]); self.assertFalse([e for e in self.events if e["event"] == "resume"])                       # talk alone never restarts work
        send("spoken:resume"); time.sleep(.3); self.assertEqual([e["event"] for e in self.events if e["event"] in ("stop", "resume")], ["stop", "resume"]); self.assertEqual(self.said()[2], ("Use the other folder", False))
        send("voice", "-1"); time.sleep(.5); self.assertEqual((snap()["mode"], snap()["mic"]), ("text", False))


class Overlay(Base):
    def test_hidden_from_screenshots(self):
        self.assertTrue(self.ui.info["hidden_from_capture"])
        d = Win32Driver(self.ui)
        self.ui.draw(agent="a", color="#FF00FF", label="A", shape="highlight", points=[[100, 500], [1500, 500]])
        time.sleep(1.6)
        c = d.capture(); px, w = c.snapshot[0], c.snapshot[3]
        row = px[500 * w * 4:501 * w * 4]
        magenta = sum(1 for i in range(100 * 4, 1500 * 4, 4) if row[i] > 200 and row[i + 1] < 90 and row[i + 2] > 200)
        self.assertEqual(magenta, 0)

    def test_composer_messages_stop_and_approvals(self):
        h, d = make(ui=self.ui)
        self.ui._send("test_input", what="message", text="draw a circle")
        h.wait_for_user(3)
        self.assertEqual(h.drain_messages(), [{"text": "draw a circle", "source": "text"}])
        out = []
        t = threading.Thread(target=lambda: out.append(self.ui.approve("T", "D", "S", 5))); t.start()
        time.sleep(.3); self.ui._send("test_input", what="once"); t.join(); self.assertEqual(out, ["once"])
        self.assertEqual(self.ui.approve("T", "D", timeout=.3), "timeout")
        self.ui._send("test_input", what="stop"); time.sleep(.4); self.assertEqual(h.control, "stopped")
        self.ui._send("test_input", what="resume"); time.sleep(.4); self.assertEqual(h.control, "running")

    def test_stop_freezes_the_cursor_and_unfinished_drawings(self):
        self.ui.cursor("a", "#A8CFE8", "A", 200, 300)
        self.ui.draw(agent="a", color="#A8CFE8", label="A", shape="line", points=[[200, 300], [1200, 700]]); self.ui.status("stopped"); time.sleep(1.2)
        st = self.ui._ask("stats", 2); self.assertEqual((st["items"], st["ticking"]), (0, False))

    def test_overlay_crash_stops_control(self):
        h, d = make(ui=self.ui)
        self.ui._proc.kill(); time.sleep(.6)
        self.assertEqual((h.control, self.ui.alive), ("stopped", False))
        self.assertEqual(self.ui.approve("T", "D"), "deny")

    def test_simulated_input_is_ignored_outside_test_mode(self):
        self.ui.close(); self.ui._flags = []; self.ui.start()
        self.ui._send("test_input", what="message", text="fake"); time.sleep(.4)
        self.assertFalse([e for e in self.events if e["event"] == "user_message"])


if __name__ == "__main__":
    unittest.main()
