"""A stand-in lead and stand-in workers: separate processes, real pipes, practice surfaces only."""
import json, os, tempfile, threading, time, unittest
from pathlib import Path
from fakes import make
from test_launcher import FAKE, UI, until
from skydive.adapters.bridge import ClaudeBridge
from skydive.adapters.coordinator import Coordinator
from skydive.drivers.browser import BrowserDriver
from skydive.harness.budget import Budget
from skydive.harness.models import HarnessError


class Base(unittest.TestCase):
    driver = None

    def setUp(self):
        self.ui = UI(); self.ui.removed = []; self.ui.remove = self.ui.removed.append
        self.h, self.d = make(self.driver and self.driver(), self.ui); self.h.config.state_dir = Path(tempfile.mkdtemp(prefix="slip-")); self.out = self.h.config.state_dir / "lead.json"
        self.b = ClaudeBridge(self.h, FAKE, {**os.environ, "FAKE_SIGNED_IN": "1", "FAKE_OUT": str(self.out)}, stop_grace=.6); self.ui.on_event = self.b.on_event
        self.c = self.b.coordinator

    def tearDown(self):
        workers = list(self.c.workers); self.b.close(); self.d.close()
        for w in workers:
            self.assertTrue(w.proc is None or w.proc.poll() is not None, "worker process left running")

    def send(self, text): self.b.on_event({"event": "user_message", "text": text})
    def split(self, *jobs): self.send("split " + json.dumps([{"name": n, "task": t} for n, t in jobs]))
    def idle(self, s=20): self.assertTrue(until(lambda: not self.b.busy, s))
    def result(self): return json.loads(self.out.read_text())     # exactly what the lead received
    def running(self, n): self.assertTrue(until(lambda: sum(w.status == "running" and w.channel is not None and w.channel.server is not None for w in self.c.workers) == n))


class Coordination(Base):
    def test_results_are_aggregated_with_failures_kept_visible(self):
        self.split(("Names", "fill|Full name|Ada"), ("Broken", "crash"), ("Refuses", "expired"), ("Colors", "fill|Color|Blue")); self.idle()
        r = self.result(); w = {x["name"]: x for x in r["workers"]}
        self.assertEqual((r["counts"], r["all_finished"], r["all_succeeded"]), ({"done": 2, "failed": 2}, True, False), w)
        self.assertIn("Filled Full name with Ada", w["Names"]["report"]); self.assertIn("unexpectedly", w["Broken"]["report"])
        self.assertIn("authenticate", w["Refuses"]["report"])
        self.assertEqual((self.d.values["Full name"], self.d.values["Color"]), ("Ada", "Blue"))
        self.assertEqual(self.h.control, "running")                        # one bad worker does not halt the rest
        self.send("hello"); self.idle()
        self.assertEqual((sorted(self.ui.removed), list(self.h.agents)), (["w1", "w2", "w3", "w4"], ["main"]))

    def test_stop_during_a_workers_drag_releases_input_and_ends_all(self):
        self.d.hook = lambda phase: time.sleep(.3) if phase == "drag" else None
        self.split(("Dragger", "drag"), ("Waiter", "stubborn")); self.assertTrue(until(lambda: "left" in self.d.held))
        t = time.monotonic(); self.b.on_event({"event": "stop"}); self.idle(6)
        self.assertLess(time.monotonic() - t, 5)
        self.assertEqual((self.d.held, self.h.control), (set(), "stopped")); self.assertTrue(until(lambda: self.h.lock.holder is None, 1))
        self.assertEqual({w.status for w in self.c.workers}, {"stopped"})
        n = len(self.d.log); time.sleep(.5); self.assertEqual(len(self.d.log), n)      # nothing acts afterwards

    def test_user_message_goes_to_the_lead_only(self):
        self.split(("Slow", "stubborn"), ("Names", "fill|Full name|Ada")); self.assertTrue(until(lambda: any(w.agent_id == "w1" and w.status == "running" and w.channel and w.channel.server for w in self.c.workers)))      # the short job may already be done
        self.send("use blue"); self.assertTrue(until(lambda: not self.h._messages, 5))
        self.c.stop("w1"); self.idle(); r = self.result()
        self.assertEqual((r["heard"], r["counts"]), (["use blue"], {"stopped": 1, "done": 1}))

    def test_worker_waits_out_a_pause_then_continues(self):
        self.split(("Names", "fill|Full name|" + "|".join("abcdef"))); self.assertTrue(until(lambda: len(self.d.log) > 4))
        self.b.on_event({"event": "pause"})
        time.sleep(.3); n = len(self.d.log); time.sleep(.6); self.assertEqual(len(self.d.log), n)
        self.assertEqual(self.c.workers[0].status, "running")
        self.b.on_event({"event": "resume"}); self.assertTrue(until(lambda: self.c.workers[0].status != "running"))
        self.assertEqual((self.c.workers[0].status, self.d.values["Full name"]), ("done", "f"))



class Limits(Base):
    def test_timeout_and_lead_crash_leave_no_workers(self):
        self.c.timeout = 1.5; self.split(("Hang", "stubborn")); self.idle()
        self.assertEqual(self.result()["counts"], {"timed_out": 1})
        self.c.timeout = 60; self.split(("Hang", "stubborn")); self.running(1); self.b._proc.kill(); self.idle()
        self.assertEqual(self.c.workers[0].status, "stopped")

    def test_worker_cannot_exceed_its_role(self):
        self.split(("Sneaky", "escape")); self.idle()
        self.assertEqual(json.loads(self.result()["workers"][0]["report"]), ["not_your_agent", -32602, -32602, -32602, -32602])

    def test_harder_jobs_get_a_stronger_model(self):
        real, used = self.c._spawn, []
        def spawn(prompt, hidden, agent, model=""):
            p, ch = real(prompt, hidden, agent, model); used.append((agent, p.args[p.args.index("--model") + 1])); return p, ch
        self.c._spawn = spawn; self.send("split " + json.dumps([{"name": n, "task": "crash", **({"level": n} if n != "normal" else {})} for n in ("easy", "normal", "hard")])); self.idle()
        self.assertEqual(sorted(used), [("w1", "haiku"), ("w2", "sonnet"), ("w3", "opus")])
        with self.assertRaises(HarnessError): self.c.delegate([{"name": "a", "task": "x", "level": "genius"}])

    def test_limits_and_bad_requests(self):
        job = {"name": "a", "task": "stubborn"}
        for bad in ([], [job] * 2, [{**job, "name": str(i)} for i in range(5)], [{"name": "a"}], [{**job, "x": 1}], "a"):
            with self.assertRaises(HarnessError, msg=str(bad)): self.c.delegate(bad)
        self.c.delegate([job])
        with self.assertRaises(HarnessError) as e: self.c.delegate([job])
        self.assertEqual(e.exception.code, "busy")
        self.c.stop(); self.c._count = 8
        with self.assertRaises(HarnessError) as e: self.c.delegate([job])
        self.assertEqual(e.exception.code, "budget_exceeded")

    def test_workers_share_one_action_budget(self):
        self.b.fresh_budget = lambda: setattr(self.h, "budget", Budget(max_actions=3))
        self.split(("A", "fill|Full name|1|2|3"), ("B", "fill|Color|1|2|3")); self.idle(40)
        self.assertEqual((self.h.budget.actions, self.result()["all_succeeded"]), (3, False))


class Closing(unittest.TestCase):
    def test_stop_never_waits_on_a_worker_that_is_just_connecting(self):
        from multiprocessing.connection import Client
        from skydive.adapters.bridge import Channel
        ch = Channel(None, set()); ch.closed = True                       # Stop has begun, and the worker's connection takes the last accept
        try: Client(ch.addr, "AF_PIPE", authkey=ch.key).close()
        except (EOFError, OSError): pass
        time.sleep(.3); t = threading.Thread(target=ch.close, daemon=True); t.start(); t.join(3); self.assertFalse(t.is_alive(), "Stop is stuck")


class SharedPage(Base):
    driver = staticmethod(lambda: BrowserDriver(headless=True))

    def test_three_workers_share_one_page_without_overlap(self):
        real, busy, order, overlaps = self.d.perform, threading.Lock(), [], []
        def perform(a, *r):
            if not busy.acquire(blocking=False): overlaps.append(a.agent_id); return
            try: order.append(a.agent_id); real(a, *r)
            finally: busy.release()
        self.d.perform = perform
        self.split(("Names", "fill|Full name|A1|A2|Ada Lovelace"), ("Notes", "fill|Notes|N1|N2|Checked"), ("Colors", "fill|Color|Red|Green|Blue"))
        self.idle(45); r = self.result(); print("order", " ".join(order)); print(*(w["report"] for w in r["workers"]), sep="\n")
        got = {e["name"]: e.get("value") for e in self.h.observe(elements=True).capture.elements}
        self.assertEqual((overlaps, r["counts"]), ([], {"done": 3}))
        self.assertEqual((got["Full name"], got["Notes"], got["Color"]), ("Ada Lovelace", "Checked", "Blue"))
        self.assertGreater(sum(a != b for a, b in zip(order, order[1:])), 3)     # really interleaved


if __name__ == "__main__":
    unittest.main()
