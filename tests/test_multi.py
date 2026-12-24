"""Two agents, one page, one shared input focus. Real browser input, but no real mouse."""
import random, subprocess, sys, threading, time, unittest
from fakes import make, step
from skydive.drivers.browser import BrowserDriver
from skydive.drivers.win32 import WinMutex


class Multi(unittest.TestCase):
    def test_agent_cannot_type_into_another_agents_field(self):
        h, d = make(); h.start("second", "b")
        step(h, "click", x=100, y=30)                              # main focuses Full name
        step(h, "click", agent="b", x=100, y=80)                   # b moves focus to Color
        r = step(h, "type_text", text="Ada")                       # fresh frame, but focus is b's
        self.assertEqual((r.error, d.values["Color"]), ("focus_lost", ""))
        step(h, "click", x=100, y=30)
        self.assertEqual(step(h, "type_text", text="Ada").status, "ok")
        self.assertEqual(d.values["Full name"], "Ada")

    def test_two_agents_share_one_task(self):
        h, _ = make(BrowserDriver(headless=True)); h.start("same form", "b", "Researcher")
        jobs = {"main": ("Full name", "Ada Lovelace"), "b": ("Notes", "Checked by the second agent")}
        refused, errors, order = [], [], []
        real = h.driver.perform
        busy = threading.Lock()
        def perform(a, *r):
            self.assertTrue(busy.acquire(blocking=False), "inputs overlapped")
            try: order.append(a.agent_id); real(a, *r)
            finally: busy.release()
        h.driver.perform = perform
        def work(agent):
            field, text = jobs[agent]
            try:
                for _ in range(40):
                    obs = h.observe(agent, elements=True)
                    el = next(e for e in obs.capture.elements if e["name"] == field)
                    if el.get("value") == text: return
                    r = h.act({"agent_id": agent, "frame_id": obs.frame_id, "kind": "click", "x": el["x"], "y": el["y"]})
                    if r.status == "ok":
                        r = h.act({"agent_id": agent, "frame_id": r.observation.frame_id, "kind": "type_text", "text": text})
                    if r.status != "ok": refused.append(r.error); time.sleep(random.uniform(0, .15))
                errors.append(f"{agent} never finished")
            except Exception as e: errors.append(repr(e))
        try:
            ts = [threading.Thread(target=work, args=(a,)) for a in jobs]
            [t.start() for t in ts]; [t.join(30) for t in ts]
            got = {e["name"]: e.get("value") for e in h.observe(elements=True).capture.elements}
            print("order", order, "refused", refused)
            self.assertEqual((errors, got["Full name"], got["Notes"]), ([], "Ada Lovelace", "Checked by the second agent"))
        finally: h.driver.close()

    def test_os_lock_between_processes_survives_a_crash(self):
        code = ("import sys,time;sys.path.insert(0,'..');from skydive.drivers.win32 import WinMutex;"
                "m=WinMutex('SlipstreamTest');m.acquire(1);print('held',flush=True);time.sleep(30)")
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE)
        self.assertIn(b"held", p.stdout.readline()); m = WinMutex("SlipstreamTest")
        self.assertFalse(m.acquire(.2))
        p.kill(); p.wait(); p.stdout.close()
        self.assertTrue(m.acquire(2)); m.release()


if __name__ == "__main__":
    unittest.main()
