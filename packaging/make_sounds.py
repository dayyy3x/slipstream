"""Makes Slipstream's own sound effects from scratch (no samples, no downloads) and a page to compare them.
Usage: python packaging/make_sounds.py"""
import base64, html, math, random, struct, wave
from pathlib import Path
RATE, OUT = 24000, Path(__file__).resolve().parents[1] / "assets" / "sounds"
C4, D4, E4, G4, A4, C5, D5, E5, G5, A5, C6 = (261.6, 293.7, 329.6, 392.0, 440.0, 523.3, 587.3, 659.3, 784.0, 880.0, 1046.5)
# name: (label, notes as (start seconds, pitch, loudness))
EVENTS = {
    "open": ("Call starts", [(0, G4, .7), (.08, D5, .8), (.24, G4, .5), (.32, D5, .7), (.42, G5, 1)]),      # two quick rings, then picked up
    "close": ("Call ends", [(0, G5, .8), (.13, D5, .8), (.27, G4, .9)]),
    "sent": ("Text sent (pop)", None),
    "reply": ("Claude replies", [(0, E5, .7), (.11, G5, .8)]),
    "ask": ("Needs your OK", [(0, D5, .9), (.15, A5, 1), (.3, D5, .6)]),
    "done": ("Task done", [(0, C5, .7), (.08, E5, .7), (.16, G5, .8), (.26, C6, .7)]),
    "stopped": ("Stopped", [(0, E4, 1), (.12, C4, 1)]),
}
# name: (label, description, octave shift, seconds to fade, overtones as (ratio, level, fade speed), attack, tap noise)
SETS = {
    "warm": ("Warm", "Soft felt keys, closest to Claude’s feel", 1, .30, [(1, 1, 1), (2, .22, 1.8), (3, .07, 3), (4, .05, 5)], .008, .02),
    "glass": ("Glass", "Light, clear bells", 1, .42, [(1, .8, 1), (2.76, .28, 2.2), (5.4, .10, 4)], .003, 0),
    "wood": ("Wood", "Short, dry taps", .5, .11, [(1, 1, 1), (3.9, .35, 3), (9.2, .10, 6)], .001, .12),
}

# The pop: a bubble whose pitch jumps up as it bursts. name: (from Hz, to Hz, seconds, second harmonic, click)
POPS = {"warm": (330, 880, .075, .10, .05), "glass": (620, 1650, .065, .22, .02), "wood": (240, 610, .055, .30, .22)}


def pop(low, high, length, second, click):
    rnd, phase, x = random.Random(3), 0.0, []
    for i in range(int(length * 2.4 * RATE)):
        t = i / RATE; k = min(1, t / length); phase += 2 * math.pi * (low + (high - low) * k ** 1.7) / RATE
        body = min(1, t / .004) * (1 - k * .35 if k < 1 else .65 * math.exp(-(t - length) * 95))
        x.append(body * (math.sin(phase) + second * math.sin(2 * phase)) + click * math.exp(-t * 700) * rnd.uniform(-1, 1))
    for i in range(120): x[-1 - i] *= i / 120
    top = max(map(abs, x)); return [v / top * .32 for v in x]


def render(notes, octave, fade, partials, attack, tap):
    rnd = random.Random(7); n = int((notes[-1][0] + fade * 3.2) * RATE); x = [0.0] * n
    for start, pitch, loud in notes:
        s = int(start * RATE)
        for i in range(n - s):
            t = i / RATE; v = sum(l * math.exp(-t * d / fade * 1.6) * math.sin(2 * math.pi * pitch * octave * r * t) for r, l, d in partials)
            x[s + i] += loud * min(1, t / attack) * v + (tap * loud * math.exp(-t * 260) * rnd.uniform(-1, 1) if tap and t < .03 else 0)
    for delay, g in ((.031, .16), (.053, .10), (.083, .06)):        # a little room
        k = int(delay * RATE)
        for i in range(n - 1, k - 1, -1): x[i] += g * x[i - k]
    tail = int(.03 * RATE)
    for i in range(tail): x[n - 1 - i] *= i / tail
    top = max(map(abs, x)); return [v / top * .30 for v in x]         # quiet on purpose


def main():
    rows = ""
    for key, (label, about, *how) in SETS.items():
        (OUT / key).mkdir(parents=True, exist_ok=True); buttons = ""
        for name, (title, notes) in EVENTS.items():
            pcm = b"".join(struct.pack("<h", int(v * 32767)) for v in (render(notes, *how) if notes else pop(*POPS[key]))); file = OUT / key / f"{name}.wav"
            with wave.open(str(file), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(pcm)
            buttons += f'<button data-s="{base64.b64encode(file.read_bytes()).decode()}">{html.escape(title)}</button>'
        rows += f'<section><h2>{label}</h2><p>{about}</p><div>{buttons}<button class="all">Play all</button></div></section>'
    (OUT / "preview.html").write_text(f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Slipstream sound tests</title>
<style>body{{font:15px/1.5 "Segoe UI",sans-serif;background:#f4f3ee;color:#2b2a27;margin:0;padding:28px;max-width:720px}}h1{{font-size:22px;margin:0 0 4px}}h2{{font-size:17px;margin:0}}p{{margin:2px 0 12px;color:#66635c}}
section{{background:#fff;border:1px solid #e2dfd6;border-radius:14px;padding:16px 18px;margin-top:16px}}div{{display:flex;flex-wrap:wrap;gap:8px}}
button{{font:inherit;padding:8px 14px;border-radius:999px;border:1px solid #d8d4c9;background:#faf9f5;color:inherit;cursor:pointer}}button:hover{{background:#f0ede4}}button.on{{background:#c6613f;border-color:#c6613f;color:#fff}}button:focus-visible{{outline:2px solid #c6613f;outline-offset:2px}}.all{{border-style:dashed}}</style>
<h1>Slipstream sound tests</h1><p>Click any sound, then tell me which set you like. You can mix sets too.</p>{rows}
<script>let now;const play=b=>new Promise(d=>{{if(now){{now.a.pause();now.b.classList.remove('on')}}const a=new Audio('data:audio/wav;base64,'+b.dataset.s);now={{a,b}};b.classList.add('on');a.onended=()=>{{b.classList.remove('on');d()}};a.play().catch(d)}});
document.querySelectorAll('button').forEach(b=>b.onclick=async()=>{{if(b.dataset.s)return play(b);for(const x of b.parentNode.querySelectorAll('[data-s]')){{await play(x);await new Promise(r=>setTimeout(r,250))}}}})</script>""", encoding="utf-8")


if __name__ == "__main__": main()
