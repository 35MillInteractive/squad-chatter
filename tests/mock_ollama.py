"""Tiny stand-in for Ollama (/api/tags, /api/chat) used by the tests."""
import json, re, sys, threading
from http.server import BaseHTTPRequestHandler, HTTPServer

REQUESTS = []

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
    def do_GET(self):
        if self.path == "/api/tags":
            self._send(200, {"models": [{"name": "mock:latest"}, {"name": "llama3.1:8b"}]})
        else:
            self._send(404, {})
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(n) or b"{}")
        REQUESTS.append(body)
        if self.path != "/api/chat":
            return self._send(404, {})
        msgs = body["messages"]
        user = msgs[-1]["content"]
        if "recap" in msgs[0]["content"].lower() and "story recaps" in msgs[0]["content"]:
            return self._send(200, {"message": {"role": "assistant", "content": "Cassidy and Kade talked about the road ahead."}})
        m = re.search(r"Reply as (\w+):", user)
        who = m.group(1) if m else "Someone"
        if who == "Kade":
            text = "(Kade) Hmph. Stay behind me, Cassidy. I'll handle it."
        else:
            text = "Sounds good to me."
        self._send(200, {"message": {"role": "assistant", "content": text}})

def start(port=0):
    srv = HTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv

if __name__ == "__main__":
    s = start(int(sys.argv[1]) if len(sys.argv) > 1 else 11999)
    print("mock ollama on", s.server_address); threading.Event().wait()
