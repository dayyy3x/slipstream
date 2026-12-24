"""Isolated practice surface: Edge/Chrome with a throwaway profile, over local CDP.

Input is dispatched inside that browser, so it never touches the real mouse or
keyboard, and separate instances give agents truly parallel sessions. All other
traffic goes to a dead proxy: only 127.0.0.1 is reachable.
"""
from __future__ import annotations

import base64
import functools
import http.server
import json
import math
import os
import shutil
import socket
import struct
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from ..harness.models import NAMED_KEYS, Action, Capture, HarnessError, Target
from .base import MAX_LOSSLESS, Driver, fit

BROWSERS = [
    r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
]

_INJECT = r"""(() => { if (window.__sky) return; let n = 0; const up = () => n++;
 new MutationObserver(up).observe(document, {subtree:true, childList:true, attributes:true, characterData:true});
 for (const e of ['scroll','input','resize']) addEventListener(e, up, true);
 const name = e => (e.labels && e.labels[0] ? e.labels[0].textContent : e.getAttribute('aria-label') || e.textContent || e.title || '').trim().slice(0,80);
 const role = e => e.tagName==='SELECT' ? 'combobox' : e.tagName==='TEXTAREA' ? 'textarea' : e.type==='range' ? 'slider' :
   e.tagName==='INPUT' ? 'edit' : e.tagName==='BUTTON' ? 'button' : e.tagName==='A' ? 'link' : e.tagName.toLowerCase();
 const info = e => e ? {name: ['BODY','HTML','MAIN','FORM'].includes(e.tagName) ? '' : name(e), role: role(e), password: e.type==='password',
   value: e.type==='password' ? null : ('value' in e ? e.value : null)} : {};
 const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, e.checked, e.disabled].join(); };
 window.__sky = { epoch: () => n, at: (x,y) => {const e=document.elementFromPoint(x,y); return {...info(e), box: box(e)}}, focus: () => info(document.activeElement),
  all: () => [...document.querySelectorAll('input,select,textarea,button,a,[role]')].map(e => { const r = e.getBoundingClientRect();
    return {...info(e), box: box(e), text: e.getAttribute('role') ? e.textContent.trim().slice(0,200) : undefined, x: r.x, y: r.y, w: r.width, h: r.height}; }) };
})()"""


class WebSocket:
    """Minimal RFC 6455 client for the browser's local debugging port."""

    def __init__(self, url: str):
        host, path = url.removeprefix("ws://").split("/", 1)
        name, port = host.split(":")
        self.s = socket.create_connection((name, int(port)), 10)
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET /{path} HTTP/1.1\r\nHost: {host}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        if b"101" not in self.f.readline():
            raise HarnessError("driver_error", "browser debugging handshake failed")
        while self.f.readline() not in (b"\r\n", b""):
            pass

    def _frame(self, op: int, data: bytes) -> None:
        n = len(data)
        head = bytes([0x80 | op]) + (bytes([0x80 | n]) if n < 126 else
                                     bytes([0xFE]) + struct.pack(">H", n) if n < 65536 else
                                     bytes([0xFF]) + struct.pack(">Q", n))
        mask = os.urandom(4)
        pad = (mask * (n // 4 + 1))[:n]
        body = (int.from_bytes(data, "big") ^ int.from_bytes(pad, "big")).to_bytes(n, "big")
        self.s.sendall(head + mask + body)

    def send(self, text: str) -> None:
        self._frame(1, text.encode())

    def _read(self, n: int) -> bytes:
        d = self.f.read(n)
        if len(d) != n:
            raise HarnessError("driver_error", "The practice browser closed.")
        return d

    def recv(self) -> str:
        out = b""
        while True:
            a, b = self._read(2)
            n = b & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            data = self._read(n)
            op = a & 0xF
            if op == 8:
                raise HarnessError("driver_error", "The practice browser closed.")
            if op == 9:
                self._frame(10, data)
            elif op in (0, 1, 2):
                out += data
                if a & 0x80:
                    return out.decode()

    def close(self) -> None:
        self.s.close()


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


class BrowserDriver(Driver):
    surface = "practice"
    isolated = True

    def __init__(self, headless: bool = False):
        self.headless = headless
        self.proc = None
        self.ws = None
        self._id = 0
        self._lock = threading.RLock()
        self._down = None
        self._tmp = None
        self._httpd = None

    # -------------------------------------------------------------- startup
    def _ensure(self) -> None:
        if self.ws:
            try:
                self._cdp("Browser.getVersion")
                return
            except (HarnessError, OSError):
                self.close()             # the window was closed; open a fresh one
        exe = next((p for p in map(os.path.expandvars, BROWSERS) if os.path.exists(p)), None)
        if not exe:
            raise HarnessError("driver_error", "Practice mode needs Microsoft Edge or Chrome.")
        site = Path(__file__).resolve().parent.parent / "practice"
        self._httpd = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), functools.partial(_Quiet, directory=str(site)))
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{self._httpd.server_port}/index.html"
        self._tmp = tempfile.mkdtemp(prefix="skydive-practice-")
        args = [exe, f"--user-data-dir={self._tmp}", "--remote-debugging-port=0", "--no-first-run",
                "--no-default-browser-check", "--disable-extensions", "--disable-sync",
                "--disable-background-networking", "--disable-component-update",
                "--proxy-server=127.0.0.1:9", "--proxy-bypass-list=127.0.0.1",   # dead proxy: no internet
                "--window-size=1000,580", "--window-position=160,40"]
        args += ["--headless=new", "--disable-gpu", url] if self.headless else [f"--app={url}"]
        self.proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        try:
            port_file = Path(self._tmp, "DevToolsActivePort")
            ws_url = self._wait(lambda: self._page(port_file, url), 20)
            self.ws = WebSocket(ws_url)
            self._cdp("Page.enable")
            self._cdp("Page.addScriptToEvaluateOnNewDocument", source=_INJECT)
            self._wait(lambda: self._js("document.readyState") == "complete", 10)
            self._js(_INJECT)
            self._cdp("Page.captureScreenshot", format="jpeg", quality=1)   # triggers first layout
            self._wait(self._settled, 5)
        except BaseException:
            self.close()
            raise

    def _settled(self) -> bool:
        before = self._js("__sky.epoch()")
        time.sleep(0.25)
        return self._js("__sky.epoch()") == before

    @staticmethod
    def _wait(fn, timeout):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                v = fn()
                if v:
                    return v
            except (OSError, ValueError):
                pass
            time.sleep(0.1)
        raise HarnessError("timeout", "The practice browser did not start in time.")

    @staticmethod
    def _page(port_file, url):
        port = int(port_file.read_text().splitlines()[0])
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=3) as r:
            return next((p["webSocketDebuggerUrl"] for p in json.load(r)
                         if p["type"] == "page" and p["url"].startswith(url)), None)

    def _cdp(self, method: str, **params):
        with self._lock:
            self._id += 1
            me = self._id
            self.ws.send(json.dumps({"id": me, "method": method, "params": params}))
            while True:
                m = json.loads(self.ws.recv())
                if m.get("id") == me:
                    if "error" in m:
                        raise HarnessError("driver_error", m["error"].get("message", "browser error"))
                    return m.get("result", {})

    def _js(self, expr: str):
        r = self._cdp("Runtime.evaluate", expression=expr, returnByValue=True)
        if "exceptionDetails" in r:
            raise HarnessError("driver_error", "practice page script failed")
        return r.get("result", {}).get("value")

    def _host(self) -> str:
        return self._js("location.hostname") or ""

    # -------------------------------------------------------------- observe
    def capture(self, elements=False, region=None, display=0) -> Capture:
        self._ensure()
        g = self._js("({w:innerWidth,h:innerHeight,r:devicePixelRatio,t:document.title,e:__sky.epoch(),sx:scrollX,sy:scrollY})")
        r = g["r"]
        # Work in whole device pixels so the picture and its coordinates agree exactly.
        left, top, right, bottom = 0, 0, round(g["w"] * r), round(g["h"] * r)
        if region:
            x, y, rw, rh = (v * r for v in region)
            left, top = max(0, math.floor(x)), max(0, math.floor(y))
            right, bottom = min(right, math.ceil(x + rw)), min(bottom, math.ceil(y + rh))
        dw, dh = right - left, bottom - top
        k = fit(dw, dh, 1400)
        shot = {}
        if region or k < 1:
            shot["clip"] = {"x": g["sx"] + left / r, "y": g["sy"] + top / r, "width": dw / r, "height": dh / r, "scale": k}
        img = b""
        if region and k == 1:
            img = base64.b64decode(self._cdp("Page.captureScreenshot", format="png", **shot)["data"])
        if not img or len(img) > MAX_LOSSLESS:
            img = base64.b64decode(self._cdp("Page.captureScreenshot", format="jpeg", quality=88, **shot)["data"])
        iw, ih = round(dw * k), round(dh * k)
        controls = self._js("__sky.all()")
        els = []
        if elements:
            for e in controls:
                x, y = (e["x"] + e["w"] / 2), (e["y"] + e["h"] / 2)
                x, y = (x * r - left) * k, (y * r - top) * k
                if 0 <= x < iw and 0 <= y < ih:
                    row = {"name": e.get("name", ""), "role": e["role"], "x": int(x), "y": int(y),
                           "w": int(e["w"] * r * k), "h": int(e["h"] * r * k)}
                    for key in ("value", "text"):
                        if e.get(key) is not None:
                            row[key] = e[key]
                    els.append(row)
        return Capture(img, "image/png" if img[:4] == b"\x89PNG" else "image/jpeg", iw, ih, left / r, top / r,
                       dw / iw / r, dh / ih / r,
                       round(96 * r), "practice-browser", "practice", g["t"], self._host(), (g["e"], controls), els)

    def find(self, window_id, name) -> list:
        return [{"name": e.get("name", ""), "role": e["role"], "cx": e["x"] + e["w"] / 2, "cy": e["y"] + e["h"] / 2, "w": e["w"], "h": e["h"]}
                for e in self._js("__sky.all()") or [] if e["w"] and e["h"]]

    def unchanged_at(self, cap, x, y) -> bool:
        epoch, controls = cap.snapshot
        if self._js("__sky.epoch()") == epoch:
            return True
        # Something changed elsewhere. Fine only if this exact control is the same as in the frame.
        now = self._js(f"__sky.at({float(x)},{float(y)})")
        same = ("name", "role", "value", "box")
        return any(all(c.get(k) == now.get(k) for k in same) for c in controls)

    def _target(self, js: str) -> Target:
        e = self._js(js) or {}
        return Target(self._host(), "practice", "Practice page", e.get("name", ""), e.get("role", ""),
                      bool(e.get("password")), False, e.get("value"))

    def describe_point(self, x, y): return self._target(f"__sky.at({float(x)},{float(y)})")
    def describe_focus(self): return self._target("__sky.focus()")

    def describe_window(self, window_id):
        raise HarnessError("unsupported_action", "Practice mode has a single window.")

    def show(self) -> None:
        """Raise the practice page, for when the user has just asked for something on it."""
        self._ensure()
        if not self.headless:
            self._cdp("Page.bringToFront")

    def to_screen(self, x, y):
        if self.headless or not self.ws:
            return None
        g = self._js("({x:screenX,y:screenY,b:(outerWidth-innerWidth)/2,t:outerHeight-innerHeight,r:devicePixelRatio})")
        return (g["x"] + g["b"] + x) * g["r"], (g["y"] + g["t"] - g["b"] + y) * g["r"]

    # ---------------------------------------------------------------- input
    def _mouse(self, kind, x, y, **kw):
        self._cdp("Input.dispatchMouseEvent", type=kind, x=x, y=y, **kw)

    def perform(self, a: Action, p1, p2, abort, progress) -> None:
        def check():
            r = abort()
            if r:
                raise HarnessError("interrupted", r)
        check()
        if p1:
            self._mouse("mouseMoved", *p1)
        if a.kind in ("click", "double_click", "right_click"):
            b = "right" if a.kind == "right_click" else "left"
            for n in range(1, 3 if a.kind == "double_click" else 2):
                self._down = (b, *p1)
                self._mouse("mousePressed", *p1, button=b, clickCount=n)
                self._mouse("mouseReleased", *p1, button=b, clickCount=n)
                self._down = None
        elif a.kind == "drag":
            self._down = ("left", *p1)
            self._mouse("mousePressed", *p1, button="left", clickCount=1)
            for i in range(1, 25):
                check()
                t = i / 24
                t = t * t * (3 - 2 * t)
                x, y = p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t
                self._down = ("left", x, y)
                self._mouse("mouseMoved", x, y, button="left", buttons=1)
                progress(x, y)
                time.sleep(0.012)
            self._mouse("mouseReleased", *p2, button="left", clickCount=1)
            self._down = None
        elif a.kind == "scroll":
            self._mouse("mouseWheel", *p1, deltaX=a.dx * 100, deltaY=a.dy * 100)
        elif a.kind == "type_text":
            for ch in a.text:
                check()
                if ch == "\n":
                    self._press(["enter"])
                else:
                    self._cdp("Input.dispatchKeyEvent", type="keyDown", text=ch, unmodifiedText=ch, key=ch)
                    self._cdp("Input.dispatchKeyEvent", type="keyUp", key=ch)
                time.sleep(0.02)
        elif a.kind == "press_keys":
            self._press(a.keys.split("+"))
        elif a.kind != "move":
            raise HarnessError("unsupported_action", f"{a.kind} is not available in practice mode.")

    def focus_at(self, a, p, abort) -> None:
        # Clicking a dropdown opens a native popup outside the page, so focus it directly.
        if self.describe_point(*p).role == "combobox":
            self._js(f"document.elementFromPoint({float(p[0])},{float(p[1])}).focus()")
        else:
            super().focus_at(a, p, abort)

    def _press(self, parts) -> None:
        mods = sum({"alt": 1, "ctrl": 2, "win": 4, "shift": 8}.get(p, 0) for p in parts)
        for k in (p for p in parts if p not in ("alt", "ctrl", "win", "shift")):
            vk = NAMED_KEYS.get(k) or ord(k.upper())
            name = {"left": "ArrowLeft", "right": "ArrowRight", "up": "ArrowUp", "down": "ArrowDown",
                    "pageup": "PageUp", "pagedown": "PageDown", "space": " "}.get(k, k.capitalize() if len(k) > 1 else k)
            extra = {"text": "\r"} if k == "enter" else {"text": " "} if k == "space" else {}
            if mods == 2 and k == "a":
                extra["commands"] = ["selectAll"]
            self._cdp("Input.dispatchKeyEvent", type="keyDown", windowsVirtualKeyCode=vk, key=name,
                      modifiers=mods, **extra)
            self._cdp("Input.dispatchKeyEvent", type="keyUp", windowsVirtualKeyCode=vk, key=name, modifiers=mods)

    def differs(self, a, b) -> bool:
        return a.snapshot[0] != b.snapshot[0]        # page changes, not a blinking caret

    def paste_image(self, image, mime, abort) -> None:
        self._js("(() => { const b = Uint8Array.from(atob('" + base64.b64encode(image).decode() + "'), c => c.charCodeAt(0));"
                 " const d = new DataTransfer(); d.items.add(new File([b], 'screenshot', {type: '" + mime + "'}));"
                 " document.activeElement.dispatchEvent(new ClipboardEvent('paste', {clipboardData: d, bubbles: true})); })()")

    def release_all(self) -> None:
        if self._down and self.ws:
            b, x, y = self._down
            self._down = None
            self._mouse("mouseReleased", x, y, button=b, clickCount=1)

    def close(self) -> None:
        if self.ws:
            try:
                with self._lock:
                    self.ws.send(json.dumps({"id": 0, "method": "Browser.close"}))
            except OSError:
                pass
            self.ws.close()
            self.ws = None
        if self.proc:
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                # Only the browser process tree this driver started.
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
            self.proc = None
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None
        if self._tmp:
            for _ in range(10):
                shutil.rmtree(self._tmp, ignore_errors=True)
                if not os.path.exists(self._tmp):
                    break
                time.sleep(0.2)
            self._tmp = None
