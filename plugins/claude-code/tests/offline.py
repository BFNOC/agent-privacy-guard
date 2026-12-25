"""Loopback-only integration check. Run in the disposable offline container."""
import gzip
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess
import threading
import uuid

assert Path("/guard/guard.py").is_file() and not Path("/sys/class/net/eth0").exists()
Path.home().mkdir(exist_ok=True)
os.chdir(Path.home())
os.environ["ANTHROPIC_API_KEY"] = "offline-test-only"
SECRET = "privacy-check@example.test"
Path("fixture.txt").write_text("qa contact " + SECRET + " end\n")
calls = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("content-length", 0)))
        if self.headers.get("content-encoding") == "gzip":
            data = gzip.decompress(data)
        req = json.loads(data)
        calls.append(req)
        if "/messages" not in self.path or "count_tokens" in self.path:
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"input_tokens": 30}')
            return
        messages = json.dumps(req.get("messages"), ensure_ascii=False)
        tool = ("guard-read-fixture" in messages or "guard-bash-fixture" in messages) and "tool_result" not in messages
        bash = "guard-bash-fixture" in messages
        block = ({"type": "tool_use", "name": "Bash" if bash else "Read", "id": "toolu_test",
                  "input": {"command": "cat fixture.txt"} if bash else {"file_path": str(Path("fixture.txt").absolute())}}
                 if tool else {"type": "text", "text": "TEST_OK"})
        reason = "tool_use" if tool else "end_turn"
        message = dict(id="msg_" + uuid.uuid4().hex, type="message", role="assistant",
                       model=req["model"], content=[], stop_reason=None, stop_sequence=None,
                       usage=dict(input_tokens=30, output_tokens=1))
        self.send_response(200)
        self.send_header("request-id", "req_" + uuid.uuid4().hex)
        if not req.get("stream"):
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(dict(message, content=[block], stop_reason=reason)).encode())
            return
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()

        def emit(event, **fields):
            obj = json.dumps({"type": event, **fields})
            self.wfile.write(f"event: {event}\ndata: {obj}\n\n".encode())
        emit("message_start", message=message)
        empty = dict(block, input={}) if tool else dict(block, text="")
        delta = (dict(type="input_json_delta", partial_json=json.dumps(block["input"]))
                 if tool else dict(type="text_delta", text=block["text"]))
        emit("content_block_start", index=0, content_block=empty)
        emit("content_block_delta", index=0, delta=delta)
        emit("content_block_stop", index=0)
        emit("message_delta", delta={"stop_reason": reason, "stop_sequence": None}, usage={"output_tokens": 8})
        emit("message_stop")


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
os.environ["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
native = ["claude", "--plugin-dir", "/guard", "-p"]
safe_session = str(uuid.uuid4())
for label, cmd, prompt in [
    ("native block", native, "guard-deny " + SECRET),
    ("chat", ["python3", "/guard/guard.py", "chat"], "guard-chat " + SECRET),
    ("tool", native + ["--allowedTools", "Read"], "guard-read-fixture"),
    ("shell", native + ["--allowedTools", "Bash(cat fixture.txt)"], "guard-bash-fixture"),
    ("first turn", native + ["--session-id", safe_session], "first 【邮箱1】"),
    ("next turn", native + ["--resume", safe_session], "second 【邮箱1】"),
]:
    calls.clear()
    r = subprocess.run(cmd, input=prompt, text=True, capture_output=True, timeout=40)
    bodies = json.dumps(calls, ensure_ascii=False)
    print(label, "exit", r.returncode, "requests", len(calls), "raw", SECRET in bodies,
          "masked", "【邮箱1】" in bodies, "result", r.stdout[:195], r.stderr[:90], flush=True)
    if label == "next turn":
        assert "first 【邮箱1】" in bodies and "second 【邮箱1】" in bodies
    assert SECRET not in bodies
    if label == "native block":
        assert "guard-deny" not in bodies and "拦截" in r.stdout+r.stderr
    else:
        assert "【邮箱1】" in bodies and r.returncode == 0 and "TEST_OK" in r.stdout
server.shutdown()
