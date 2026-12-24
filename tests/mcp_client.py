"""Small MCP client that launches a server exactly as Claude would: a command over stdio."""
import json, os, queue, subprocess, sys, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]


class Client:
    def __init__(self, command=None, env=None, cwd=None):
        self.p = subprocess.Popen(command or [sys.executable, str(ROOT / "server.py")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={**os.environ, **(env or {})}, cwd=cwd)
        self.q, self.n, self.replies = queue.Queue(), 0, {}
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.p.stdout: self.q.put(json.loads(line))      # any non-JSON line fails loudly
        self.q.put(None)

    def send(self, method, params=None, notify=False):
        m = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        if not notify:
            self.n += 1; m["id"] = self.n
        self.p.stdin.write((json.dumps(m) + "\n").encode()); self.p.stdin.flush()
        return self.n

    def result(self, i, timeout=40):
        while i not in self.replies:
            m = self.q.get(timeout=timeout)
            if m is None: raise RuntimeError(self.p.stderr.read().decode())
            self.replies[m["id"]] = m
        return self.replies.pop(i)

    def rpc(self, method, params=None): return self.result(self.send(method, params))

    def init(self, version="2025-06-18", ui=False):
        r = self.rpc("initialize", {"protocolVersion": version, "capabilities": {"extensions": {"io.modelcontextprotocol/ui": {"mimeTypes": ["text/html;profile=mcp-app"]}}} if ui else {}, "clientInfo": {"name": "t", "version": "0"}})
        self.send("notifications/initialized", notify=True)
        return r["result"]

    def call(self, tool, **args):
        r = self.rpc("tools/call", {"name": "skydive_" + tool, "arguments": args})["result"]
        return json.loads(r["content"][0]["text"]), r

    def close(self):
        self.p.stdin.close(); self.p.wait(15); self.p.stdout.close(); self.p.stderr.close()
        return self.p.returncode
