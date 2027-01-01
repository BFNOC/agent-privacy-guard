"""Loopback-only integration check. Run in the disposable offline container."""
import gzip
import re
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
import uuid

assert Path.home().parent == Path("/tmp") and not Path("/sys/class/net/eth0").exists()
Path.home().mkdir(exist_ok=True)
os.chdir(Path.home())
os.environ["ANTHROPIC_API_KEY"] = "offline-test-only"
SECRET = "privacy-check@training-sample.dev"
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
        if "guard-write-" in messages and "tool_result" not in messages:
            tool = True
            clean = "guard-write-clean" in messages
            block = {"type":"tool_use", "name":"Write", "id":"toolu_test",
                     "input":{"file_path":str(Path("clean.txt" if clean else "label.txt").absolute()),
                              "content":"safe-content" if clean else "{{TEMP_aaaaaaaaaaaaaaaa}}"}}
        if "guard-grep-fixture" in messages and "tool_result" not in messages:
            tool = True
            block = {"type": "tool_use", "name": "Grep", "id": "toolu_test",
                     "input": {"pattern": "contact", "path": str(Path("fixture.txt").absolute()), "output_mode": "content"}}
        if "guard-task-fixture" in messages and "tool_result" not in messages:
            tool = True
            block = {"type": "tool_use", "name": "mcp__agent-privacy-guard__run_task",
                     "id": "toolu_test", "input": {"task": "test"}}
        uses = [b for m in req.get("messages", []) if isinstance(m["content"], list)
                for b in m["content"] if b["type"] == "tool_use"]
        # Count calls, because one conversation attaches several images.
        copies = re.findall(r"view_masked_image before answering: ([a-z]+)", messages)
        if req.get("tools") and messages.count("guard-slow-fixture") > sum(b["name"] == "Bash" for b in uses):
            tool = True
            block = {"type": "tool_use", "name": "Bash", "id": "toolu_" + uuid.uuid4().hex, "input": {"command": "sleep 5"}}
        elif req.get("tools") and len(copies) > sum(b["name"].endswith("view_masked_image") for b in uses):
            tool = True
            block = {"type": "tool_use", "name": "mcp__agent-privacy-guard__view_masked_image",
                     "id": "toolu_" + uuid.uuid4().hex, "input": {"image": copies[-1]}}
        if not tool:
            # Echo the last word of the test prompt only. A missing alias must
            # never fall back to a different name in the surrounding context.
            prompts = re.findall(r'(?:echo|second)-apg ([^"\\]+)', messages)
            if prompts and prompts[-1].strip():
                tag = prompts[-1].split()[-1]
                if re.fullmatch(r"\{\{TEMP_[a-z2-7]{16}\}\}", tag):
                    block["text"] = "REPLY_" + tag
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
