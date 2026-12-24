"""Makes assets/slipstream.ico and .png from assets/logo.webp. Needs Pillow; only used when the logo changes."""
import io, struct
from pathlib import Path
from PIL import Image, ImageDraw
A = Path(__file__).resolve().parents[1] / "assets"
logo = Image.open(A / "logo.webp").convert("RGB"); k = logo.width / 1254


def icon(n):
    # Small sizes show the mascot alone: the trails and glow would only blur it.
    x, y, w = (75, 45, 1080) if n > 32 else (270, 157, 856)
    im = logo.crop([round(v * k) for v in (x, y, x + w, y + w)]).resize((n, n), Image.LANCZOS)
    m = Image.new("L", (n * 8, n * 8)); ImageDraw.Draw(m).rounded_rectangle((0, 0, n * 8 - 1, n * 8 - 1), n * 8 * .22, 255)
    im.putalpha(m.resize((n, n), Image.LANCZOS)); return im


def png(im): b = io.BytesIO(); im.save(b, "PNG"); return b.getvalue()


sizes = (16, 20, 24, 32, 48, 64, 128, 256); data = [png(icon(n)) for n in sizes]; at = 6 + 16 * len(sizes); head = struct.pack("<3H", 0, 1, len(sizes))
for n, d in zip(sizes, data): head += struct.pack("<4B2H2I", n % 256, n % 256, 0, 0, 1, 32, len(d), at); at += len(d)
(A / "slipstream.ico").write_bytes(head + b"".join(data)); (A / "slipstream.png").write_bytes(png(icon(256)))
