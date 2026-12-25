"""Isolated test fixture. No upstream provider and no logging of text."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

assert os.environ.get("HOME") == "/tmp/mock" and not Path("/sys/class/net/eth0").exists()
Path.home().mkdir()
os.chdir(Path.home())
calls = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        calls.append(req)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        def emit(name, **kwargs):
            body = json.dumps({"type":name, **kwargs})
            self.wfile.write(f"event: {name}\ndata: {body}\n\n".encode())
        emit("message_start", message=dict(id="msg_mock", type="message", role="assistant",
             model=req["model"], content=[], stop_reason=None, stop_sequence=None,
             usage=dict(input_tokens=35, output_tokens=1)))
        emit("content_block_start", index=0, content_block=dict(type="text", text=""))
        emit("content_block_delta", index=0, delta=dict(type="text_delta", text="TEST_OK"))
        emit("content_block_stop", index=0)
        emit("message_delta", delta=dict(stop_reason="end_turn", stop_sequence=None), usage=dict(output_tokens=8))
        emit("message_stop")


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
sample = sys.stdin.buffer.read()
assert b"{{TERM_" in sample
client = subprocess.run(["python3", "-I", "/guard/guard.py", "chat"],
    input=sample, capture_output=True, timeout=35,
    env={**os.environ, "ANTHROPIC_BASE_URL":base, "ANTHROPIC_API_KEY":"offline-test-only"})
server.shutdown()
assert client.returncode == 0 and b"TEST_OK" in client.stdout and calls
body = json.dumps(calls, ensure_ascii=False)
for item in ("星灯市", "晨风小学", "林示例", "晨风北校区", "13800000000",
             "dummy-qa92@training-sample.dev", "test@example.test", "sk-proj-A1b2"):
    assert item not in body
for kind in ("TERM", "EMAIL", "PHONE"):
    assert "{{" + kind + "_" in body
assert "把程序计时器从 30 秒改成 60 秒。" in body
print("PASS offline preview -> guard chat -> Claude Code -> loopback mock")
print("Captured requests:", len(calls), "Matching synthetic raw values: 0")
