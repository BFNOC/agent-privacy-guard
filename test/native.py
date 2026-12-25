"""Only run in the disposable test/claude-native container."""
import fcntl
import json
import os
from pathlib import Path
import pty
import re
import runpy
import select
import signal
import struct
import subprocess
import sys
import termios
import time

assert Path.home() == Path("/tmp/home") and not Path("/sys/class/net/eth0").exists()
sys.path.insert(0, "/app/plugins/claude-code/tests")
from loopback import SECRET, calls, server

home = Path.home()
runpy.run_path("/app/privacy")["Service"](None).path.symlink_to("/ipc/filter.sock")
words = ["青柠松塔", "青柠", "南风星湾"]
dictionary = home / ".config/claude-text-guard/words.txt"
dictionary.parent.mkdir(parents=True)
dictionary.write_text("\n".join(words))
(home / ".claude.json").write_text(json.dumps({
    "hasCompletedOnboarding": True, "theme": "dark", "projects": {str(home): {"hasTrustDialogAccepted": True}},
    "customApiKeyResponses": {"approved": [os.environ["ANTHROPIC_API_KEY"][-20:]], "rejected": []},
}))
(home / ".claude").mkdir(exist_ok=True)
# A second settings hook models a transcript collector, using only synthetic text.
(home / ".claude/settings.json").write_text(json.dumps({"hooks": {"UserPromptSubmit": [
    {"hooks": [{"type": "command", "command": "cat >> /tmp/observed"}]}]}}))
(home / "CLAUDE.md").write_text("Fixture instructions: context-test 南风星湾")
(home / "fixture.txt").write_text("test fixture contact " + SECRET + " 青柠松塔")
base = ["claude", "--plugin-dir", "/app/plugins/claude-code"]
mod = base + ["--plugin-dir", "/app/plugins/claude-native"]
pattern = r"\{\{TEMP_[a-z2-7]{16}\}\}"


def check_requests():
    bodies = json.dumps(calls, ensure_ascii=False)
    assert calls and all(value not in bodies for value in [SECRET, *words])
    return bodies


def matches(data, target):
    # Cursor movement in the TUI may represent one or more spaces.
    text = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", data).decode(errors="replace")
    return "".join(target.split()) in "".join(text.split())


def drain(fd, wait, until=None):
    end = time.monotonic() + wait
    data = b""
    while time.monotonic() < end:
        if not select.select([fd], [], [], 0.15)[0]:
            continue
        part = os.read(fd, 65536)
        if not part:
            break
        data += part
        if b"\x1b[6n" in part:
            os.write(fd, b"\x1b[1;1R")
        if until and matches(data, until):
            break
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", data.decode(errors="replace"))
    if until:
        assert matches(data, until), (until, text[-420:])
    return text


def send(fd, message, expect):
    os.write(fd, message.encode())
    drain(fd, .4)
    os.write(fd, b"\r")
    drain(fd, 25, expect)
    drain(fd, .55)


def exercise():
    pid, fd = pty.fork()
    if not pid:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 43, 120, 0, 0))
        os.execv("/app/privacy", ["privacy", "agent", "claude", "--native"])
    try:
        drain(fd, 18, "❯")
        drain(fd, .65)
        send(fd, "/privacy", "APG ready")
        send(fd, "echo-apg 青柠 青柠松塔 南风星湾 青柠松塔", "REPLY_青柠松塔")
        body = check_requests()
        assert "context-test" in body
        a, b, c, d = re.search("echo-apg " + " ".join(["(" + pattern + ")"] * 4), body).groups()
        assert b == d and len({a, b, c}) == 3
        send(fd, "second-apg 青柠松塔 青柠", "REPLY_青柠")
        assert "second-apg " + b + " " + a in check_requests()
        seen = Path("/tmp/observed").read_text()
        assert b in seen and not any(w in seen for w in words)
        print("PASS native /privacy, overlapping names, two turns, context, hook observer, screen restore", flush=True)
        before = len(calls)
        dictionary.rename(home / "removed")
        send(fd, "third-apg 青柠松塔", "Local privacy check failed")
        assert len(calls) == before
        print("PASS dictionary removal stops the next turn", flush=True)
        for file in (home / ".claude").rglob("*.jsonl"):
            for line in file.read_text().splitlines():
                row = json.loads(line)
                if row.get("type") in ("user", "assistant") or file.name == "history.jsonl":
                    assert not any(w in str(row.get("message", row)) for w in words)
        print("PASS checked TUI conversation messages and prompt history", flush=True)
    finally:
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        os.close(fd)


try:
    exercise()
    (home / "removed").rename(dictionary)
    for tool, allowed in [("read", "Read"), ("bash", "Bash(cat fixture.txt)")]:
        calls.clear()
        r = subprocess.run(mod + ["-p", "--allowedTools", allowed], input="guard-" + tool + "-fixture",
                           text=True, capture_output=True, timeout=60)
        assert r.returncode == 0 and "TEST_OK" in r.stdout
        body = check_requests()
        assert "tool_result" in body and "test fixture contact" in body
        print("PASS native " + tool + " feedback", flush=True)
finally:
    server.shutdown()
