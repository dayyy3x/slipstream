"""Runs the independent test files at the same time, each with a hard time limit.
Real mouse/keyboard tests are separate: python tests/desktop_smoke.py"""
import os, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
here = Path(__file__).parent; sys.stdout.reconfigure(errors="replace")
t0 = time.time()
groups = (  # longest first
          "test_speech.Speech.test_bumps_are_not_words_and_stop_drops_what_was_being_read test_speech.Speech.test_without_the_files_or_with_broken_ones_windows_still_hears", "test_overlay.Themes test_overlay.Own", "test_coordinator.Limits", "test_overlay.Design.test_sound_effects_follow_events_and_the_choice_is_kept test_overlay.Design.test_fifty_little_scenes_come_round_before_any_repeats test_overlay.Design.test_notes_avoid_controls_and_erase_one_by_one", "test_panel", "test_overlay.Overlay test_overlay.Photo test_overlay.Peel test_overlay.Calm test_overlay.Lively", "test_overlay.Design.test_layout_and_states_follow_the_design_kit test_overlay.Design.test_bloom_follows_the_voice_and_rests_in_silence test_overlay.Design.test_replies_are_text_only", "test_overlay.Place test_overlay.Reduced", "test_overlay.Call", "test_core test_background", "test_mcp test_package", "test_launcher.Bridge", "test_coordinator.Coordination", "test_launcher.App", "test_abilities", "test_wake", "test_quick", "test_chain", "test_capture", "test_launcher.Reopen test_launcher.MakeWay", "test_multi", "test_coordinator.SharedPage test_coordinator.Closing", "test_core_074", "test_overlay.Design.test_a_longer_reply_beside_the_work_brings_a_scene test_overlay.Design.test_reset_limit_shows_only_at_a_limit_and_reports_the_click")

TRACED = "import sys, faulthandler, unittest; sys.path.insert(0, ''); faulthandler.dump_traceback_later(55); unittest.main(None)"       # shows where a stuck test is


def run(job):
    i, name = job
    env = {**os.environ, "SKYDIVE_TEST_LEASE": f"-test{os.getpid()}-{i}"}          # own lease: a running Slipstream is left alone
    p = subprocess.Popen([sys.executable, "-c", TRACED, *name.split()], cwd=here, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    try:
        out = p.communicate(timeout=60)[0].decode(errors="replace")
    except subprocess.TimeoutExpired:
        p.kill(); out = p.communicate()[0].decode(errors="replace") + "\nTIMED OUT"; p.returncode = p.returncode or 1
    print(f"{'PASS' if p.returncode == 0 else 'FAIL'} {name} ({time.time() - t0:.0f}s): " + (next((l for l in out.splitlines() if l.startswith("Ran ")), "ok") if p.returncode == 0 else "\n" + out), flush=True)
    return p.returncode != 0


bad = run((99, "test_overlay.Smooth")) + run((98, "test_speech.Speech.test_words_arrive_right_and_in_order_and_its_process_ends_with_the_bar"))      # timed, so each gets the PC to itself
with ThreadPoolExecutor(8) as pool:          # not all at once: the animation timing checks need some headroom
    bad += sum(pool.map(run, enumerate(groups)))
print(f"{time.time() - t0:.0f}s"); sys.exit(bad)
