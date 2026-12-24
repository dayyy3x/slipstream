"""The more accurate recognizer, fed recordings of a synthetic voice through the microphone's path. No microphone is opened."""
import math, subprocess, tempfile, time, unittest, wave
from array import array
from pathlib import Path
import fakes  # finds the project
from skydive.ui.overlay import OverlayUI

SPEECH = Path.home() / ".skydive-harness" / "speech"
LINES = ["send that screenshot to my chat with Claude", "open my downloads folder and find the newest zip file", "resume"]
SAY = """Add-Type -AssemblyName System.Speech; $f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,'Sixteen','Mono'); $i=0
foreach($l in $env:LINES.Split('|')){ $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.SetOutputToWaveFile("$env:OUT\\$i.wav",$f); $s.Speak($l); $s.Dispose(); $i++ }"""


def until(fn, s=12):
    end = time.monotonic() + s
    while time.monotonic() < end and not fn(): time.sleep(.05)
    return fn()


def children(pid):
    out = subprocess.run(["powershell", "-NoProfile", "-Command", f"@(Get-CimInstance Win32_Process -Filter 'ParentProcessId={pid}').ProcessId"], capture_output=True, text=True).stdout
    return out.split()


class Speech(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import os
        cls.tmp = tempfile.TemporaryDirectory(); cls.dir = Path(cls.tmp.name)
        subprocess.run(["powershell", "-NoProfile", "-Command", SAY], env={**os.environ, "OUT": cls.tmp.name, "LINES": "|".join(LINES)}, check=True)
        rd = lambda n: array("h", wave.open(str(cls.dir / f"{n}.wav")).readframes(10 ** 7))
        quiet = array("h", [0] * 24000)
        cls.write("two.wav", rd(0) + quiet + rd(1) + quiet)
        cls.write("bump.wav", quiet + array("h", (int(15000 * math.exp(-i / 1500) * math.sin(i / 25)) for i in range(16000))) + quiet)

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    @classmethod
    def write(cls, name, data):
        with wave.open(str(cls.dir / name), "wb") as w: w.setparams((1, 2, 16000, 0, "NONE", "")); w.writeframes(data.tobytes())

    def open(self, speech):
        self.ui = OverlayUI(test=True, speech=speech); self.events = []; self.logs = []; self.ui.log = self.logs.append
        self.ui.start(); self.ui.on_event = self.events.append; self.addCleanup(self.ui.close); self.ui._send("test_input", what="voice", text="0"); time.sleep(.3)

    def hear(self, name): self.ui._send("test_input", what="hear", text=str(self.dir / name))
    def said(self): return " ".join(e["text"] for e in self.events if e["event"] == "user_message")
    def kind(self): return self.ui._ask("snapshot", 2)["speech"]

    @unittest.skipUnless((SPEECH / "model.bin").exists(), "recognizer files not present")
    def test_words_arrive_right_and_in_order_and_its_process_ends_with_the_bar(self):
        self.open(SPEECH); self.assertEqual(self.kind(), "whisper"); self.hear("two.wav")
        want = f"{LINES[0]} {LINES[1]}".lower(); plain = lambda: self.said().lower().replace(".", "").replace(",", "")
        hints = set(); snap = lambda: (self.ui._ask("snapshot", 2) or {"hint": ""})["hint"]
        until(lambda: hints.add(snap()) or plain() == want, 20); self.assertEqual(hints, {""})        # what the person says is not written on their screen
        shown = [e["text"].lower().replace(".", "").replace(",", "") for e in self.events if e["event"] == "user_talking"]; self.assertEqual(plain(), want); self.assertEqual(self.logs, [])
        early = [s for s in shown if s]; words = [w for s in early for w in s.split()]; good = [w for w in words if w in want.split()]
        self.assertTrue(early, shown); self.assertGreaterEqual(len(good), len(words) * .9, shown)             # words show while they are said, and are the real ones
        kids = children(self.ui.pid); self.assertTrue(kids); self.ui.close()
        gone = lambda: not subprocess.run(["powershell", "-NoProfile", "-Command", f"@(Get-Process -Id {','.join(kids)} -ErrorAction SilentlyContinue | ? Name -eq SkydiveUi).Id"], capture_output=True, text=True).stdout.split()
        self.assertTrue(until(gone, 5))

    @unittest.skipUnless((SPEECH / "model.bin").exists(), "recognizer files not present")
    def test_bumps_are_not_words_and_stop_drops_what_was_being_read(self):
        self.open(SPEECH); self.hear("bump.wav"); time.sleep(4); self.assertEqual(self.said(), "")
        self.hear("0.wav"); until(lambda: [e for e in self.events if e["event"] == "user_talking"]); self.ui._send("test_input", what="stop", text=""); self.ui.status("stopped")
        time.sleep(4); self.assertEqual(self.said(), ""); self.assertFalse([e for e in self.events if e["event"] == "resume"])

    def test_without_the_files_or_with_broken_ones_windows_still_hears(self):
        bad = self.dir / "bad"; (bad / "engine").mkdir(parents=True); (bad / "model.bin").write_bytes(b"no"); (bad / "engine/whisper.dll").write_bytes(b"no")
        for folder in (self.dir / "none", bad):
            with self.subTest(folder.name):
                self.open(folder); self.assertEqual(self.kind(), "whisper" if folder == bad else "windows"); self.hear("0.wav")
                self.assertTrue(until(self.said)); self.ui.close()


if __name__ == "__main__": unittest.main()
