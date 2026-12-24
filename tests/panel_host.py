"""A stand-in for Claude's window: shows the panel in a sandboxed frame and passes its messages to the real server.
Usage: python tests/panel_host.py [port]   then open http://localhost:PORT  (practice mode, headless page)"""
import http.server, json, sys, tempfile, threading
from mcp_client import Client
c = Client(env={"SKYDIVE_HEADLESS": "true", "SKYDIVE_STATE_DIR": tempfile.mkdtemp(prefix="slip-"), "SKYDIVE_TEST_LEASE": "-host"}); c.init(ui=True); lock = threading.Lock()
HTML = c.rpc("resources/read", {"uri": "ui://slipstream/panel.html"})["result"]["contents"][0]["text"]
CSP = "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; media-src 'self' data:; connect-src 'none'"
HOST = """<!doctype html><body style="margin:20px;background:#1b1d1e;color:#ccc;font:13px sans-serif">Stand-in for a Claude chat<br><iframe id=f sandbox="allow-scripts" src="/panel" style="width:100%;max-width:640px;border:0;border-radius:12px;height:200px;margin-top:10px"></iframe><pre id=log></pre><script>
window.messages=[];const f=document.getElementById('f'),out=m=>f.contentWindow.postMessage({jsonrpc:'2.0',...m},'*');
addEventListener('message',async e=>{const m=e.data;if(e.source!==f.contentWindow)return;
 if(m.method==='ui/initialize')out({id:m.id,result:{protocolVersion:'2026-01-26',hostInfo:{name:'stand-in',version:'1'},hostCapabilities:{},hostContext:{displayMode:'inline',availableDisplayModes:['inline','fullscreen']}}});
 else if(m.method==='ui/notifications/initialized'){out({method:'ui/notifications/tool-input',params:{arguments:{}}});out({method:'ui/notifications/tool-result',params:{content:[]}})}
 else if(m.method==='tools/call'){const r=await(await fetch('/call',{method:'POST',body:JSON.stringify(m.params)})).json();out({id:m.id,...(r.error?{error:r.error}:{result:r.result})})}
 else if(m.method==='ui/message'){messages.push(m.params.content[0].text);document.getElementById('log').textContent=messages.join('\\n');out({id:m.id,result:{}})}
 else if(m.method==='ui/request-display-mode')out({id:m.id,result:{mode:'fullscreen'}});
 else if(m.method==='ui/notifications/size-changed')f.style.height=m.params.height+'px'})</script>"""


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def out(self, body, kind="text/html; charset=utf-8", csp=""):
        self.send_response(200); self.send_header("Content-Type", kind); csp and self.send_header("Content-Security-Policy", csp); self.end_headers(); self.wfile.write(body.encode())
    def do_GET(self): self.out(HTML, csp=CSP) if self.path == "/panel" else self.out(HOST)
    def do_POST(self):
        p = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        with lock: r = c.rpc("tools/call", p)
        self.out(json.dumps(r), "application/json")


port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791; print(f"http://localhost:{port}", flush=True)
try: http.server.ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()
finally: c.close()
