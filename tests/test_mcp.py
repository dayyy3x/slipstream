"""Fake Claude client against the real server process on the isolated practice page."""
import base64, tempfile, time, unittest
from mcp_client import Client

ENV = {"SKYDIVE_HEADLESS": "true", "SKYDIVE_STATE_DIR": tempfile.mkdtemp(prefix="skydive-test-")}


class Mcp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = Client(env=ENV); cls.info = cls.c.init()

    @classmethod
    def tearDownClass(cls): assert cls.c.close() == 0

    def test_1_discovery(self):
        self.assertEqual(self.info["protocolVersion"], "2025-06-18")
        tools = self.c.rpc("tools/list")["result"]["tools"]
        self.assertEqual(len(tools), 26)
        for t in tools:
            self.assertRegex(t["name"], r"^skydive_[a-z_]+$")
            self.assertFalse(t["inputSchema"]["additionalProperties"])
        self.assertTrue(next(t for t in tools if t["name"] == "skydive_act")["annotations"]["destructiveHint"])
        self.assertEqual(self.c.rpc("prompts/list")["result"]["prompts"][0]["name"], "live")
        self.assertIn("composer", self.c.rpc("prompts/get", {"name": "live"})["result"]["messages"][0]["content"]["text"])
        self.assertEqual(self.c.rpc("nope")["error"]["code"], -32601)
        self.assertEqual(self.c.rpc("tools/call", {"name": "shell"})["error"]["code"], -32602)

    def test_2_needs_session(self):
        body, r = self.c.call("observe")
        self.assertEqual((body["error"], r["isError"]), ("no_session", True))

    def test_3_practice_task(self):
        self.assertEqual(self.c.call("session_start", task="Practice")[0]["surface"], "practice")
        body, r = self.c.call("observe", include_elements=True)
        img = base64.b64decode(r["content"][1]["data"])
        self.assertTrue(img.startswith(b"\xff\xd8")); self.assertLess(len(r["content"][1]["data"]), 900_000)
        els = {e["name"]: e for e in body["observation"]["elements"]}
        self.assertNotIn("value", els["Password"])
        n, frame = els["Full name"], body["observation"]["frame_id"]
        body, r = self.c.call("act", kind="click", frame_id=frame, x=n["x"], y=n["y"])
        self.assertEqual((body["status"], body["focused"]["name"]), ("ok", "Full name"))
        body, r = self.c.call("act", kind="type_text", frame_id=body["observation"]["frame_id"], text="Grace", return_image=False)
        self.assertEqual((body["focused"]["value"], len(r["content"])), ("Grace", 1))
        body, r = self.c.call("act", kind="click", frame_id=frame, x=1, y=1)
        self.assertEqual((body["error"], r["isError"]), ("stale_frame", True))
        lv = els["Level"]
        f = self.c.call("observe")[0]["observation"]["frame_id"]
        body, _ = self.c.call("act", kind="drag", frame_id=f, x=lv["x"] - lv["w"] // 2 + 8, y=lv["y"], x2=lv["x"], y2=lv["y"], include_elements=True)
        level = next(e for e in body["observation"]["elements"] if e["name"] == "Level")["value"]
        self.assertAlmostEqual(int(level), 50, delta=4)

    def test_4_recipe(self):
        body, _ = self.c.call("run_recipe", name="practice_form", params={"name": "Ada Lovelace", "color": "Green", "submit": "yes"})
        self.assertEqual((body["values"], body["submitted"], body["model_calls"]),
                         ({"Full name": "Ada Lovelace", "Color": "Green"}, True, 0))

    def test_5_bad_arguments(self):
        for tool, args in (("act", {"kind": "run", "frame_id": "f"}), ("observe", {"path": "C:/"}), ("wait_for_user", {"seconds": 999}),
                           ("draw", {"shape": "circle", "points": [["a", 1]]}), ("say", {"text": 5})):
            body, r = self.c.call(tool, **args)
            self.assertTrue(r["isError"], tool)

    def test_6_cancel_request_and_ping_while_waiting(self):
        i = self.c.send("tools/call", {"name": "skydive_wait_for_user", "arguments": {"seconds": 20}})
        self.assertEqual(self.c.rpc("ping")["result"], {})                 # not blocked by the wait
        self.c.send("notifications/cancelled", {"requestId": i}, notify=True)
        t = time.monotonic(); self.c.call("status"); self.assertLess(time.monotonic() - t, 2)

    def test_7_model_cancel_cannot_be_undone_by_model(self):
        self.assertEqual(self.c.call("cancel")[0]["control"], "paused")
        self.assertEqual(self.c.call("observe")[0]["error"], "paused")
        self.assertEqual(self.c.call("session_start", task="again")[0]["error"], "denied")
        self.assertEqual(self.c.call("session_end")[0]["status"], "ok")

    def test_8_second_client_is_refused_while_busy(self):
        self.c.call("session_start", task="one")
        d = Client(env=ENV); d.init()
        self.assertEqual(d.call("session_start", task="two")[0]["error"], "busy"); d.close()
        self.c.call("session_end")


if __name__ == "__main__":
    unittest.main()
