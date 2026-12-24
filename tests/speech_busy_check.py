"""Does speech still arrive while every processor is busy? Separate from run_all because it slows the PC for about 20 s."""
import os, subprocess, sys, time
import fakes, test_speech as T
T.Speech.setUpClass(); t = T.Speech("test_bumps_are_not_words_and_stop_drops_what_was_being_read"); load = []
try:
    load = [subprocess.Popen([sys.executable, "-c", "while 1: pass"], creationflags=0x08000000) for _ in range(os.cpu_count() - 2)]
    t.open(T.SPEECH); start = time.monotonic(); t.hear("two.wav"); T.until(lambda: "newest zip file" in t.said().lower(), 40)
    print(round(time.monotonic() - start, 1), "s:", t.said(), t.logs); ok = "newest zip file" in t.said().lower() and "screenshot" in t.said().lower() and not t.logs
finally:
    [p.kill() for p in load]; t.doCleanups(); T.Speech.tearDownClass()
print("OK" if ok else "FAILED"); sys.exit(not ok)
