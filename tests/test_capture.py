"""Screenshots must be pixel-exact and map back to the right place. Reads the screen; sends no input."""
import random, struct, time, unittest, zlib
from types import SimpleNamespace
from fakes import NullUI, make
from skydive.drivers.base import MAX_PIXELS, fit
from skydive.drivers.browser import BrowserDriver
from skydive.drivers.win32 import Win32Driver, user32
from skydive.harness.core import Harness
from skydive.harness.models import Capture, HarnessError, Observation


def png(data):
    """Decode an 8-bit RGB(A) PNG to (width, height, rows of RGB tuples)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"; at, idat = 8, b""
    while at < len(data):
        n, kind = struct.unpack(">I4s", data[at:at + 8]); body = data[at + 8:at + 8 + n]; at += n + 12
        if kind == b"IHDR": w, h, depth, color = struct.unpack(">IIBB", body[:10])
        if kind == b"IDAT": idat += body
    bpp = {2: 3, 6: 4}[color]; raw = zlib.decompress(idat); prev = bytearray(w * bpp); rows = []
    for y in range(h):
        o = y * (w * bpp + 1); f, line = raw[o], bytearray(raw[o + 1:o + 1 + w * bpp])
        for i in range(len(line)):
            a, b, c = line[i - bpp] if i >= bpp else 0, prev[i], prev[i - bpp] if i >= bpp else 0; p = a + b - c
            line[i] = (line[i] + (0, a, b, (a + b) // 2, min((abs(p - a), 0, a), (abs(p - b), 1, b), (abs(p - c), 2, c))[2])[f]) & 255
        rows.append([tuple(line[i:i + 3]) for i in range(0, len(line), bpp)]); prev = line
    return w, h, rows


def frame(d, *a, **k): return Observation("f", "main", d.capture(*a, **k), 0, 0)


class Desktop(unittest.TestCase):
    """The capture code only. The app itself still cannot look at the desktop."""
    def setUp(self):
        self.d = Win32Driver(NullUI())
        import tkinter as tk
        rnd = random.Random(7); self.W, self.H = 160, 90
        self.want = [[(rnd.randrange(256), rnd.randrange(256), rnd.randrange(256)) for _ in range(self.W)] for _ in range(self.H)]
        self.tk = tk.Tk(); self.tk.overrideredirect(True); self.tk.attributes("-topmost", True); self.tk.geometry(f"{self.W}x{self.H}+301+203")
        self.img = tk.PhotoImage(data=b"P6 %d %d 255 " % (self.W, self.H) + bytes(v for r in self.want for p in r for v in p), format="PPM")
        tk.Label(self.tk, image=self.img, bd=0, highlightthickness=0).pack()
        for _ in range(12): self.tk.update(); time.sleep(.03)

    def tearDown(self): self.tk.destroy()

    def test_a_screenshot_asked_for_is_saved_as_what_was_on_screen(self):
        import tempfile; from pathlib import Path; from fakes import FakeUI
        with tempfile.TemporaryDirectory() as tmp:
            ui = FakeUI(["once"] * 3); h, _ = make(driver=Win32Driver(ui), ui=ui, pictures=Path(tmp) / "shots"); o = h.observe(display=1); c = o.capture
            box = {"frame_id": o.frame_id, "x": (301 - c.origin_x) / c.scale_x, "y": (203 - c.origin_y) / c.scale_y, "width": self.W / c.scale_x, "height": self.H / c.scale_y}
            full = h.observe(display=1, asked=True); mon = full.capture.snapshot[3:]; w, t = struct.unpack(">II", Path(h.save_shot(full.frame_id, "whole")).read_bytes()[16:24])
            self.assertEqual((w, t), tuple(mon)); box["frame_id"] = full.frame_id                                    # every pixel, not Claude's smaller copy
            z = h.observe(region=box, asked=True); f = Path(h.save_shot(z.frame_id, "asked")); w, t, rows = png(f.read_bytes())
            dx, dy = round(301 - z.capture.origin_x), round(203 - z.capture.origin_y); self.assertTrue(abs(w - self.W) <= 2 and abs(t - self.H) <= 2, (w, t))
            for y in range(2, self.H - 2): self.assertEqual(rows[y + dy][2 + dx:self.W - 2 + dx], self.want[y][2:self.W - 2])
            peel = [k for k in ui.calls if k[0] == "peel"][-1]; self.assertTrue(all(abs(a - b) <= 2 for a, b in zip(peel[1], (301, 203, self.W, self.H))), peel)

    def test_close_up_is_lossless_and_maps_to_exact_pixels(self):
        f = frame(self.d, region=(301, 203, self.W, self.H)); c = f.capture
        self.assertEqual((c.mime, c.width, c.height, c.origin_x, c.origin_y, c.scale_x), ("image/png", self.W, self.H, 301, 203, 1))
        w, h, rows = png(c.image); self.assertEqual((w, h), (self.W, self.H)); self.assertEqual(rows, self.want)     # every pixel
        for x, y in ((0, 0), (77, 41), (self.W - 1, self.H - 1)):
            sx, sy = f.to_surface(x, y); self.assertEqual((int(sx), int(sy)), (301 + x, 203 + y))
        self.assertTrue(self.d.unchanged_at(c, 340, 240))

    def test_full_screen_then_close_up_finds_the_same_spot(self):
        obs = frame(self.d, display=1); c = obs.capture; user = self.d.displays()[0]
        self.assertLessEqual(c.width * c.height, MAX_PIXELS * 1.002)
        self.assertAlmostEqual(c.width * c.scale_x, user["width"], delta=.01)
        box = {"frame_id": obs.frame_id, "x": 301 / c.scale_x, "y": 203 / c.scale_y, "width": self.W / c.scale_x, "height": self.H / c.scale_y}
        z = self.d.capture(region=Harness._region(SimpleNamespace(latest=obs), box)); dx, dy = 301 - z.origin_x, 203 - z.origin_y
        self.assertTrue(0 <= dx <= 1 and 0 <= dy <= 1, (dx, dy)); _, _, rows = png(z.image)
        self.assertEqual([r[dx:dx + self.W - 2] for r in rows[dy:dy + self.H - 2]], [r[:self.W - 2] for r in self.want[:self.H - 2]])

    def test_displays(self):
        s = self.d.displays(); self.assertEqual(len(s), user32.GetSystemMetrics(80)); self.assertTrue(s[0]["primary"])
        for i, m in enumerate(s, 1): self.assertEqual(self.d.capture(display=i).display_id, m["display_id"])
        with self.assertRaises(HarnessError): self.d.capture(display=len(s) + 1)


class Mapping(unittest.TestCase):
    def test_left_hand_monitor_with_negative_origin(self):
        o = Observation("f", "main", Capture(b"", "", 1400, 788, -2560, -200, 2560 / 1400, 1440 / 788, 144, "", "", "", ""), 0, 0)
        x, y = o.to_surface(0, 0); self.assertTrue(-2560 <= x < -2558 and -200 <= y < -198)
        x, y = o.to_surface(1399, 787); self.assertTrue(-2 <= x < 0 and 1238 <= y < 1240)

    def test_never_larger_than_claude_reads_at_full_size(self):
        for w, h in ((1920, 1080), (2560, 1600), (3840, 2160), (3440, 1440), (1200, 1920), (1000, 1000)):
            k = fit(w, h, 1400); self.assertLessEqual(max(w, h) * k, 1400.01); self.assertLessEqual(w * h * k * k, MAX_PIXELS + 1)
        self.assertEqual(fit(300, 200, 1400), 1)

    def test_bad_regions_refused(self):
        h, d = make(); f = h.observe().frame_id; ok = {"frame_id": f, "x": 10, "y": 10, "width": 50, "height": 50}
        for bad in ({**ok, "frame_id": "old"}, {**ok, "width": 2}, {**ok, "x": 5000}, {**ok, "x": float("nan")}, {**ok, "x": True}, {"x": 1}):
            with self.assertRaises(HarnessError, msg=str(bad)): h.observe(region=bad)
        with self.assertRaises(HarnessError): h.observe(display=2)


class Page(unittest.TestCase):
    def test_acting_from_a_close_up_hits_the_right_field(self):
        h, d = make(BrowserDriver(headless=True))
        try:
            o = h.observe(elements=True); e = next(x for x in o.capture.elements if x["name"] == "Notes")
            z = h.observe(elements=True, region={"frame_id": o.frame_id, "x": e["x"] - e["w"] / 2, "y": e["y"] - e["h"] / 2, "width": e["w"], "height": e["h"]})
            w, ht, _ = png(z.capture.image); self.assertEqual((w, ht), (z.capture.width, z.capture.height)); self.assertLess(w, o.capture.width)
            self.assertEqual([x["name"] for x in z.capture.elements], ["Notes"])
            r = h.act({"kind": "fill", "frame_id": z.frame_id, "x": w / 2, "y": ht / 2, "text": "exact"}, elements=True)
            self.assertEqual(r.status, "ok", r.meta()); got = {x["name"]: x.get("value") for x in r.observation.capture.elements}
            self.assertEqual((got["Notes"], got["Full name"]), ("exact", ""))
        finally: d.close()


if __name__ == "__main__":
    unittest.main()
