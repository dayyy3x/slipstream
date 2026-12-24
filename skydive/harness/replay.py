"""A step-by-step replay of recent sessions, kept only on this PC. The newest five are kept."""
from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

KEEP, MAX_STEPS = 5, 300
VERB = {"click": "Clicked", "double_click": "Double-clicked", "right_click": "Right-clicked", "move": "Pointed at", "drag": "Dragged", "scroll": "Scrolled",
        "type_text": "Typed", "fill": "Filled", "press_keys": "Pressed", "focus_window": "Switched to", "paste_image": "Pasted a picture into"}
PAGE = """<!doctype html><meta charset="utf-8"><title>Slipstream replay</title><style>
body{margin:0;font:15px/1.5 "Segoe UI",sans-serif;background:#262624;color:#f0eee6;display:flex;flex-direction:column;height:100vh}
main{flex:1;min-height:0;display:grid;place-items:center;padding:16px}#f{position:relative;max-width:100%;max-height:100%}
#f img{display:block;max-width:100%;max-height:calc(100vh - 150px);border-radius:10px}#dot{position:absolute;width:26px;height:26px;margin:-13px;border:3px solid #d97757;border-radius:50%;box-shadow:0 0 0 2px #0006;transition:all .25s}
footer{padding:12px 20px 18px;background:#30302e}#c{min-height:24px}#row{display:flex;gap:12px;align-items:center;margin-top:8px}input{flex:1;accent-color:#d97757}
button{font:inherit;color:inherit;background:#3d3d3a;border:0;border-radius:8px;padding:6px 16px;cursor:pointer}button:focus-visible,input:focus-visible{outline:2px solid #d97757}</style>
<main><div id="f"><img id="i" alt=""><div id="dot"></div></div></main><footer><div id="c" aria-live="polite"></div><div id="row"><button id="b">Back</button><button id="p">Play</button><button id="n">Next</button><input id="r" type="range" min="0" value="0" aria-label="Step"><span id="t"></span></div></footer>
<script>const S=__STEPS__,$=x=>document.getElementById(x);let k=0,timer;$('r').max=S.length-1;
function show(j){k=Math.max(0,Math.min(S.length-1,j));const s=S[k];$('i').src=s.file;$('c').textContent=s.time+'  '+s.agent+': '+s.text;$('r').value=k;$('t').textContent=(k+1)+' / '+S.length;$('dot').hidden=s.x==null;$('dot').style.left=s.x*100+'%';$('dot').style.top=s.y*100+'%'}
function stop(){clearInterval(timer);timer=0;$('p').textContent='Play'}
$('b').onclick=()=>{stop();show(k-1)};$('n').onclick=()=>{stop();show(k+1)};$('r').oninput=e=>{stop();show(+e.target.value)};
$('p').onclick=()=>{if(timer)return stop();if(k==S.length-1)k=-1;$('p').textContent='Pause';show(k+1);timer=setInterval(()=>k<S.length-1?show(k+1):stop(),1200)};
onkeydown=e=>{if(e.target.tagName=='INPUT')return;if(e.key=='ArrowRight')$('n').click();if(e.key=='ArrowLeft')$('b').click()};show(0)</script>"""


class Replay:
    def __init__(self, folder: Path, on: bool = True):
        self.folder, self.on, self.dir, self.steps = Path(folder), on, None, []

    def begin(self) -> None:
        self.dir, self.steps = None, []

    def add(self, agent: str, a, target, capture) -> None:
        """Called after each finished step. A full disk or a locked folder must never stop the work."""
        if not self.on or len(self.steps) >= MAX_STEPS:
            return
        try:
            if self.dir is None:
                self.dir = self.folder / time.strftime("%Y-%m-%d %H-%M-%S")
                self.dir.mkdir(parents=True, exist_ok=True)
                mine = sorted(p for p in self.folder.iterdir() if p.is_dir() and (p / "replay.html").exists())
                for old in mine[:-(KEEP - 1)]:
                    shutil.rmtree(old, ignore_errors=True)
            name = f"{len(self.steps) + 1:03d}." + ("png" if capture.mime.endswith("png") else "jpg")
            (self.dir / name).write_bytes(capture.image)
            what = f" {len(a.text)} characters" if a.kind == "type_text" else f" {a.keys}" if a.kind == "press_keys" else ""
            where = f" “{target.name[:60]}”" if target.name and a.kind != "focus_window" and not target.is_password else ""
            self.steps.append({"file": name, "time": time.strftime("%H:%M:%S"), "agent": agent, "x": None if a.x is None else round(a.x / capture.width, 4),
                               "y": None if a.y is None else round(a.y / capture.height, 4), "text": f"{VERB.get(a.kind, a.kind)}{what}{where} in {target.app}"})
            (self.dir / "replay.html").write_text(PAGE.replace("__STEPS__", json.dumps(self.steps).replace("</", "<\\/")), encoding="utf-8")
        except OSError:
            pass

    def latest(self):
        try:
            return max((p / "replay.html" for p in self.folder.iterdir() if (p / "replay.html").exists()), default=None)
        except OSError:
            return None

    def open(self) -> str:
        p = self.latest()
        if p:
            os.startfile(p)
        return str(p or "")
