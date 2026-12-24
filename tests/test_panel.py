"""The in-app panel's protocol side, and the bar that opens and closes with Claude. Headless, practice only."""
import os, sys, tempfile, time, unittest
from pathlib import Path
from mcp_client import Client, ROOT
sys.path.insert(0, str(ROOT))
from skydive.adapters.mcp_server import Companion
from skydive.harness.models import HarnessError

FAKE = """import sys
for l in sys.stdin:
    print('%s' if l.strip() == 'release' else 'ok', flush=True)
    if l.strip() == 'release' and '%s' == 'ok': break
"""
fake = lambda says: Companion([sys.executable, "-c", FAKE % (says, says)])


class Panel(unittest.TestCase):
    def client(self, ui=True, **env):
        c = Client(env={"SKYDIVE_HEADLESS": "true", "SKYDIVE_STATE_DIR": tempfile.mkdtemp(prefix="slip-"), **env}); self.info = c.init(ui=ui); self.addCleanup(lambda: c.p.poll() is None and c.close()); return c

    def test_panel_is_offered_and_read(self):
        c = self.client(); tools = {t["name"]: t for t in c.rpc("tools/list")["result"]["tools"]}
        uri = tools["skydive_panel"]["_meta"]["ui"]["resourceUri"]; self.assertEqual(tools["skydive_panel_do"]["_meta"]["ui"]["visibility"], ["app"])
        self.assertEqual(c.rpc("resources/list")["result"]["resources"][0]["uri"], uri)
        r = c.rpc("resources/read", {"uri": uri})["result"]["contents"][0]; self.assertEqual(r["mimeType"], "text/html;profile=mcp-app")
        for outside in ("https://", "http://localhost", "src=\"http", "eval(", "<form"): self.assertNotIn(outside, r["text"])       # self-contained
        self.assertEqual(c.rpc("resources/read", {"uri": "ui://slipstream/../x"})["error"]["code"], -32002)
        plain = self.client(ui=False); names = {t["name"] for t in plain.rpc("tools/list")["result"]["tools"]}; self.assertIn("skydive_panel", names); self.assertNotIn("skydive_panel_do", names)

    def test_panel_shows_and_stops_but_cannot_resume_or_approve(self):
        c = self.client(); self.assertEqual(c.call("panel_state")[0]["active"], False); self.assertEqual(c.call("panel")[0]["shown"], True)
        c.call("session_start", task="T"); c.call("tasks", op="add", text="Tidy up"); f = c.call("observe")[0]["observation"]["frame_id"]
        s, r = c.call("panel_state"); self.assertEqual((s["surface"], s["frame_id"], s["tasks"][0]["title"], len(r["content"])), ("practice", f, "Tidy up", 2))
        self.assertEqual(len(c.call("panel_state", have=f)[1]["content"]), 1)                                   # same picture is not sent again
        c.call("panel_do", action="stop"); self.assertEqual(c.call("panel_state")[0]["control"], "stopped"); self.assertEqual(c.call("observe")[0]["error"], "stopped")
        self.assertEqual(c.call("panel_state")[0]["control"], "stopped")
        for bad in ("resume", "approve", "theme"): self.assertTrue(c.call("panel_do", action=bad)[1]["isError"])

    def test_bar_is_not_opened_unless_chosen(self):
        self.assertFalse(self.client().call("panel_state")[0]["bar"])


class Bar(unittest.TestCase):
    def test_handover(self):
        c = fake("busy"); c.start(); self.assertEqual(c.tell("show"), "ok")
        with self.assertRaises(HarnessError): c.release()
        self.assertTrue(c.running); c.close(); self.assertFalse(c.running)
        c = fake("ok"); c.start(); self.assertTrue(c.release()); self.assertFalse(c.running); self.assertFalse(c.release())

    def test_real_bar_opens_with_claude_makes_way_and_closes(self):
        c = Client(env={"SKYDIVE_HEADLESS": "true", "SKYDIVE_OPEN_WITH_CLAUDE": "true", "SKYDIVE_STATE_DIR": tempfile.mkdtemp(prefix="slip-"), "SKYDIVE_TEST_LEASE": "-bar" + str(os.getpid())}); c.init(ui=True)
        self.assertTrue(c.call("panel_state")[0]["bar"]); t = time.monotonic()
        self.assertEqual(c.call("session_start", task="From a chat")[0]["surface"], "practice"); print(f"handover {time.monotonic() - t:.1f}s")
        self.assertFalse(c.call("panel_state")[0]["bar"]); c.call("session_end"); self.assertTrue(c.call("panel_state")[0]["bar"]); time.sleep(2)
        self.assertEqual(c.close(), 0)


if __name__ == "__main__":
    unittest.main()
