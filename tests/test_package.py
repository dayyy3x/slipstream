"""Unpacks the built bundle like a host would and drives it from there."""
import json, re, sys, tempfile, unittest, zipfile
from pathlib import Path
from mcp_client import Client, ROOT
sys.path.insert(0, str(ROOT / "packaging"))
import build_bundle


class Package(unittest.TestCase):
    def test_bundle_runs_from_a_fresh_folder(self):
        with tempfile.TemporaryDirectory(prefix="Claude Extensions ", ignore_cleanup_errors=True) as tmp:
            tmp = Path(tmp); bundle = build_bundle.build(tmp / "out"); home = tmp / "installed copy"
            with zipfile.ZipFile(bundle) as z:
                self.assertIsNone(z.testzip())
                self.assertIn("manifest.json", z.namelist())
                self.assertFalse([n for n in z.namelist() if "__pycache__" in n or n.endswith(".jsonl") or n.startswith("tests")])
                z.extractall(home)
            m = json.loads((home / "manifest.json").read_text(encoding="utf-8"))
            self.assertFalse(m["user_config"]["allow_desktop"]["default"]); self.assertFalse(m["user_config"]["open_with_claude"]["default"])
            self.assertEqual((m["name"], m["manifest_version"], m["compatibility"]["platforms"]), ("slipstream", "0.3", ["win32"]))
            self.assertIn("ui/initialize", (home / "skydive/adapters/panel.html").read_text(encoding="utf-8")); self.assertTrue((home / "launch.py").exists())
            def fill(s):
                s = s.replace("${__dirname}", str(home))
                return re.sub(r"\$\{user_config\.(\w+)\}", lambda k: str(m["user_config"][k[1]]["default"]).lower(), s)
            cfg = m["server"]["mcp_config"]
            env = {k: fill(v) for k, v in cfg["env"].items()} | {"SKYDIVE_HEADLESS": "true", "SKYDIVE_STATE_DIR": str(tmp / "state")}
            c = Client([cfg["command"], *map(fill, cfg["args"])], env, cwd=str(tmp))
            try:
                c.init()
                self.assertEqual({t["name"] for t in c.rpc("tools/list")["result"]["tools"]}, {t["name"] for t in m["tools"]})
                self.assertEqual(c.call("session_start", task="Bundle check")[0]["surface"], "practice")
                self.assertTrue(c.call("run_recipe", name="practice_form", params={"name": "Ada", "color": "Red", "submit": "yes"})[0]["submitted"])
                c.call("cancel"); self.assertEqual(c.call("observe")[0]["error"], "paused")
            finally:
                self.assertEqual(c.close(), 0)


if __name__ == "__main__":
    unittest.main()
