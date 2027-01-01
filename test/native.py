"""Only run in the disposable test/claude-native container."""
import base64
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
    "mcpServers": {"shots": {"command": "python3", "args": ["-IB", str(home / "shots.py")]}},
    "customApiKeyResponses": {"approved": [os.environ["ANTHROPIC_API_KEY"][-20:]], "rejected": []},
}))
(home / ".claude").mkdir(exist_ok=True)
# A second settings hook models a transcript collector, using only synthetic text.
(home / ".claude/settings.json").write_text(json.dumps({"permissions": {"allow": ["Bash(sleep 5)", "mcp__shots__take"]}, "hooks": {"UserPromptSubmit": [
    {"hooks": [{"type": "command", "command": "cat >> /tmp/observed"}]}]}}))
# A minimal MCP server whose only tool returns the same picture as a screenshot.
(home / "shots.py").write_text('''import base64, json, sys
for line in sys.stdin:
    request = json.loads(line)
    result = {"initialize": lambda: {"protocolVersion": request["params"]["protocolVersion"], "capabilities": {"tools": {}},
                                     "serverInfo": {"name": "shots", "version": "1"}},
              "tools/list": lambda: {"tools": [{"name": "take", "description": "Take a screenshot", "inputSchema": {"type": "object"}}]},
              "tools/call": lambda: {"content": [{"type": "text", "text": "screenshot taken"}, {"type": "image", "mimeType": "image/png",
                                     "data": base64.b64encode(open("/app/sample.png", "rb").read()).decode()}]},
              }.get(request["method"], dict)()
    if "id" in request:
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
''')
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
    drain(fd, 90, expect)  # parallel parts share one OCR engine
    drain(fd, .55)


def exercise():
    policy = home / ".config/agent-privacy-guard/privacy.json"
    policy.parent.mkdir(parents=True)
    policy.write_text('{"clients":{"claude":{"mask":{"password":false}}}}')
    pid, fd = pty.fork()
    if not pid:
        fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 43, 120, 0, 0))
        os.execv("/app/privacy", ["privacy", "agent", "claude", "--native"])
    try:
        drain(fd, 18, "❯")
        drain(fd, .65)
        send(fd, "/privacy", "unmasked: password")
        send(fd, "profile-fixture 密码123456 深圳 token=MagicApiKey02767", "TEST_OK")
        body = check_requests()
        assert "密码123456" in body and "深圳" not in body and "MagicApiKey02767" not in body
        assert "mcp__agent-privacy-guard__ssh_task" not in body
        print("PASS saved Claude password opt-out, region and token masking, SSH off by default", flush=True)
        code = 'const apiKey = process.env.API_KEY; password = os.getenv("APP_PASSWORD"); const h = `Bearer ${token}`'
        send(fd, code + " 13800000000 广东 深圳 星灯市晨风小学 林老师", "TEST_OK")
        payload = json.dumps(calls, ensure_ascii=False)
        assert code.replace('"', '\\"') in payload and not any(w in payload for w in ("13800000000", "广东", "深圳", "星灯", "林老师"))
        print("PASS real prompt keeps code, masks phone before transport", flush=True)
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
        os.write(fd, b"/clear")
        drain(fd, .6)
        os.write(fd, b"\r")
        drain(fd, 1.5)
        calls.clear()
        send(fd, "echo-apg 青柠松塔", "REPLY_青柠松塔")
        fresh = re.search("echo-apg (" + pattern + ")", check_requests()).group(1)
        assert fresh != b
        print("PASS /clear discards aliases", flush=True)
        before = len(calls)
        send(fd, "/compact 青柠松塔", "refused command arguments")
        assert len(calls) == before
        dictionary.rename(home / "removed")
        send(fd, "third-apg 青柠松塔", "Reason: the private dictionary is missing")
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
        policy.unlink()


def sent_images():
    found = []
    def walk(value):
        if isinstance(value, dict):
            if value.get("type") in ("image", "document"):
                found.append(value["source"]["data"])
            value = list(value.values())
        if isinstance(value, list):
            for item in value:
                walk(item)
    walk(calls)
    return found


def images(part):
    """Use real images in the real TUI. The original must never reach the service or the transcript."""
    original = Path("/app/sample.png").read_bytes()
    (home / "shot.png").write_bytes(original)
    folder = Path(f"/tmp/apg-{os.getuid()}/masked")
    # The automatic permission mode asks the model to judge the Agent tool, which the loopback cannot do.
    settings = home / ".claude/settings.json"
    config = json.loads(settings.read_text())
    config["permissions"]["defaultMode"] = "default"
    settings.write_text(json.dumps(config))

    def start(*flags):
        pid, fd = pty.fork()
        if not pid:
            fcntl.ioctl(0, termios.TIOCSWINSZ, struct.pack("HHHH", 43, 120, 0, 0))
            os.execv("/app/privacy", ["privacy", "agent", "claude", "--native", *flags])
        drain(fd, 18, "❯")
        drain(fd, .65)
        return pid, fd

    def paste(fd, text, expect):
        os.write(fd, b"\x1b[200~" + str(home / "shot.png").encode() + b"\x1b[201~")
        drain(fd, 5, "[Image #")
        send(fd, " " + text, expect)

    def settle(fd, name, done):
        # Closing a dialog redraws older replies, so wait for the request instead of the screen.
        end, screen = time.monotonic() + 90, ""
        while not done():
            assert time.monotonic() < end, (name, screen[-500:], [[
                b.get("name") or b["type"] for m in call.get("messages", []) if isinstance(m["content"], list)
                for b in m["content"] if b["type"] != "text"] for call in calls])
            screen += re.sub(r"[\s─]+", " ", drain(fd, .3))
        drain(fd, 1.5)

    def viewed():
        # Every offered copy has come back as an image, at least one of them since this step began.
        bodies = [json.dumps(call["messages"]) for call in calls if call.get("tools")]
        shown = [body.count('"type": "image"') for body in bodies]
        offered = [len(re.findall(r"view_masked_image(?: before answering)?: [a-z]+", body)) for body in bodies]
        return any(n == m and n > shown[0] for n, m in zip(shown, offered))

    def subagent():
        # The main conversation always holds the agent fixture, so this is the subagent's own request.
        bodies = [json.dumps(call["messages"]) for call in calls if call.get("tools")]
        return any('"type": "image"' in body and "guard-agent-fixture" not in body for body in bodies)

    def declined():
        return "was not shared" in json.dumps(calls)

    def stop(pid, fd):
        os.kill(pid, signal.SIGTERM)
        time.sleep(.3)
        os.close(fd)

    if part != "paste":
        # Masking is deterministic, so this is the only picture that may leave.
        made = json.loads(subprocess.run(["python3", "-IB", "/app/plugins/claude-native/filter.py"], capture_output=True, check=True,
                                         text=True, input=json.dumps({"image": base64.b64encode(original).decode()})).stdout)
        approved = {base64.b64encode(Path(made["path"]).read_bytes()).decode()}
        Path(made["path"]).unlink()
    else:
        approved = set()
        calls.clear()
        pid, fd = start()
        paste(fd, "image-off", "started with --images")
        assert not calls
        stop(pid, fd)
    pid, fd = start("--images", "auto" if part == "auto" else "ask")
    try:
        if part == "auto":
            send(fd, "/privacy", "sent without review")
            calls.clear()
            # Claude itself starts another client with exec. That client inherits the variables, but its Read stays blocked.
            send(fd, "guard-nested-fixture", "Do you want to proceed")
            os.write(fd, b"\r")
            def nested():
                return [call for call in calls if "guard-nested-fixture" not in json.dumps(call["messages"]) and call.get("tools")]
            settle(fd, "nested", lambda: len(nested()) == 2)
            assert "tool_result" in json.dumps(nested()[1]["messages"]) and not sent_images()
            print("PASS inherited setting does not open Read in a client started by Claude", flush=True)
            # Interrupting while an image is being masked sends nothing, now or later.
            for name in ("paste", "shot"):
                calls.clear()
                if name == "paste":
                    os.write(fd, b"\x1b[200~" + str(home / "shot.png").encode() + b"\x1b[201~")
                    drain(fd, 5, "[Image #")
                os.write(fd, b" interrupted" if name == "paste" else b"guard-shot-fixture")
                drain(fd, .4)
                os.write(fd, b"\r")
                drain(fd, 2)
                os.write(fd, b"\x1b")
                drain(fd, 10)
                os.write(fd, b"\x15")  # the interrupted prompt returns to the input box
                drain(fd, .5)
                assert not sent_images() and not list(folder.iterdir()), name
            print("PASS Escape while masking sends no image", flush=True)
            for name in ("paste", "shot", "screen", "pair", "agent"):
                calls.clear()
                if name == "paste":
                    paste(fd, "auto-fixture", "Image sent without review: masked")
                else:
                    send(fd, "guard-" + name + "-fixture", "Image sent without review: masked")
                settle(fd, name, subagent if name == "agent" else viewed)
                check_requests()
                assert set(sent_images()) == approved and not list(folder.iterdir()), (name, len(sent_images()))
            print("PASS auto mode sends masked copies of pasted, Read, parallel Read, MCP and subagent images", flush=True)
        elif part == "paste":
            send(fd, "/privacy", "image masking on")
            for name, text in (("idle", "first 青柠松塔"), ("during a reply", "second 青柠松塔")):
                calls.clear()
                if name != "idle":
                    os.write(fd, b"guard-slow-fixture")
                    drain(fd, .4)
                    os.write(fd, b"\r")
                    drain(fd, 1.5)
                paste(fd, text, "Send this copy")
                copy, = folder.iterdir()
                assert copy.read_bytes() != original and set(sent_images()) <= approved
                approved.add(base64.b64encode(copy.read_bytes()).decode())
                copy.write_bytes(original)  # a change after the check must not be sent
                os.write(fd, b"2")
                drain(fd, 25, "TEST_OK")
                drain(fd, 2)
                assert calls, name
                body = check_requests()
                assert text.split()[0] in body and set(sent_images()) == approved, (name, len(sent_images()))
                assert not list(folder.iterdir())
                print("PASS real image paste " + name + ", only the checked copy sent", flush=True)
            for key in (b"\r", b"\x1b"):  # Enter picks Cancel
                calls.clear()
                paste(fd, "cancelled", "Send this copy")
                os.write(fd, key)
                drain(fd, 6, "Image not sent")
                drain(fd, 2)
                os.write(fd, b"\x15")  # a cancelled prompt returns to the input box
                drain(fd, .5)
                assert not calls and not list(folder.iterdir())
            print("PASS image refused by default, on cancel and on Escape", flush=True)
        else:
            for name in ("shot", "screen"):
                calls.clear()
                send(fd, "guard-" + name + "-fixture", "Send this copy")
                copy, = folder.iterdir()
                assert base64.b64encode(copy.read_bytes()).decode() in approved and set(sent_images()) <= approved
                os.write(fd, b"2")
                settle(fd, name, viewed)
                assert "view_masked_image: " in check_requests() and set(sent_images()) == approved, name
                calls.clear()
                send(fd, "guard-" + name + "-fixture", "Send this copy")
                os.write(fd, b"1")
                settle(fd, name, declined)
                check_requests()
                assert set(sent_images()) == approved, name
            # Two parallel Read calls: each copy gets its own question, and the answers stay apart.
            calls.clear()
            send(fd, "guard-pair-fixture", "Send this copy")
            os.write(fd, b"2")
            drain(fd, 90, "Send this copy")
            drain(fd, .55)
            os.write(fd, b"1")
            settle(fd, "pair", lambda: viewed() and declined())
            check_requests()
            bodies = [json.dumps(call["messages"]) for call in calls if call.get("tools")]
            for mark in ("was not shared", '"type": "image"'):
                assert bodies[-1].count(mark) == bodies[0].count(mark) + 1, mark
            assert set(sent_images()) == approved and not list(folder.iterdir())
            calls.clear()
            send(fd, "guard-agent-fixture", "Send this copy")
            assert set(sent_images()) <= approved
            os.write(fd, b"2")
            settle(fd, "agent", subagent)
            check_requests()
            assert set(sent_images()) == approved
            print("PASS Read, parallel Read, MCP and subagent images ask first, a declined image stays local", flush=True)
        # Claude Code caches every pasted image in its own folders before any hook runs.
        stored = b"".join(f.read_bytes() for f in (home / ".claude").rglob("*.jsonl"))
        assert original not in stored and base64.b64encode(original) not in stored
        print("PASS original image absent from the transcript, " + part, flush=True)
    finally:
        stop(pid, fd)


try:
    if sys.argv[1] != "text":
        images(sys.argv[1])
        sys.exit()
    exercise()
    (home / "removed").rename(dictionary)
    # A non-Mod session really sent the fixture. Resuming it with the Mod
    # must not send the old value to the loopback service a second time.
    (home / "CLAUDE.md").write_text("Clean old project instructions")
    for index, prompt in enumerate(("historic 青柠松塔", "historic harmless")):
        session = "cab45576-1765-4594-81f8-290b4c12af6" + str(index)
        calls.clear()
        created = subprocess.run(["claude", "-p", "--session-id", session], input=prompt, text=True,
                                 capture_output=True, timeout=50)
        assert created.returncode == 0 and prompt in json.dumps(calls, ensure_ascii=False)
        assert ("青柠松塔" in json.dumps(calls, ensure_ascii=False)) == (index == 0)
        assert "南风星湾" not in json.dumps(calls, ensure_ascii=False)
        calls.clear()
        resumed = subprocess.run(mod + ["-p", "--resume", session], input="continue session",
                                 text=True, capture_output=True, timeout=50)
        if index == 0:
            assert not calls
        else:
            assert resumed.returncode == 0 and "TEST_OK" in resumed.stdout, (resumed.returncode, len(calls), resumed.stderr[-180:])
            assert prompt in check_requests()
    print("PASS resume refused raw history and continued clean history", flush=True)
    (home / "plain.txt").write_text("PLAIN_FIXTURE_ATTACHED")
    (home / "hidden.txt").write_text("HIDDEN_FIXTURE_ATTACHED 青柠松塔 " + SECRET)
    # Include a positive control so that a CLI that ignores @mentions can't pass.
    for path in ("plain.txt", "hidden.txt", ".config/claude-text-guard/words.txt"):
        calls.clear()
        r = subprocess.run(mod + ["-p"], input="mention-fixture @" + path,
                           text=True, capture_output=True, timeout=60)
        assert r.returncode == 0 and "TEST_OK" in r.stdout, (path, r.returncode, r.stderr[-260:])
        body = check_requests()
        assert "mention-fixture" in body
        assert ("PLAIN_FIXTURE_ATTACHED" in body) == (path == "plain.txt"), path
        assert "HIDDEN_FIXTURE_ATTACHED" not in body
    print("PASS real @file mentions, clean control, sensitive file and dictionary withheld", flush=True)
    for variant in ("clean", "label"):
        calls.clear()
        target = home / (variant + ".txt")
        r = subprocess.run(mod + ["-p", "--allowedTools", "Write"], input="guard-write-" + variant,
                           text=True, capture_output=True, timeout=60)
        assert r.returncode == 0 and "TEST_OK" in r.stdout
        body = check_requests()
        assert "tool_result" in body
        if variant == "clean":
            assert target.read_text().strip() == "safe-content"
        else:
            assert not target.exists() and "Privacy placeholders" in body
    print("PASS clean Write permitted and unresolved label write refused", flush=True)
    for tool, allowed in [("read", "Read"), ("bash", "Bash(cat fixture.txt)"), ("grep", "Grep")]:
        calls.clear()
        # Also exercise the Mod without the classic PostToolUse fallback.
        client = mod if tool != "grep" else ["claude", "--plugin-dir", "/app/plugins/claude-native"]
        r = subprocess.run(client + ["-p", "--allowedTools", allowed], input="guard-" + tool + "-fixture",
                           text=True, capture_output=True, timeout=60)
        assert r.returncode == 0 and "TEST_OK" in r.stdout
        body = check_requests()
        assert "tool_result" in body and "test fixture contact" in body
        print("PASS native " + tool + " feedback", flush=True)
    project = home / "task-project"
    project.mkdir()
    profile = home / ".config/agent-privacy-guard/tasks/dev.json"
    profile.parent.mkdir(parents=True)
    profile.write_text(json.dumps({"project": str(project), "tasks": {
        "test": {"argv": ["python3", "-IB", "fixture.py"], "secrets": ["FIXTURE_VALUE"]}}}))
    profile.chmod(0o600)
    (project / "fixture.py").write_text(
        'import os\nprint("LOCAL_TASK_DONE", os.environ["FIXTURE_VALUE"], "青柠松塔")\n')
    settings = home / ".claude/settings.json"
    config = json.loads(settings.read_text())
    config["permissions"] = {"allow": ["mcp__agent-privacy-guard__run_task"]}
    settings.write_text(json.dumps(config))
    calls.clear()
    secret = "fixture-private-4387"
    r = subprocess.run(["/app/privacy", "agent", "claude", "--native", "--tasks", "dev"],
                       input="guard-task-fixture", text=True, cwd=project, env=dict(os.environ, FIXTURE_VALUE=secret),
                       capture_output=True, timeout=60)
    body = check_requests()
    assert r.returncode == 0 and "TEST_OK" in r.stdout and "LOCAL_TASK_DONE" in body
    assert secret not in body + r.stdout + r.stderr and "[redacted]" in body
    print("PASS real Native task registration, execution and result masking", flush=True)
finally:
    server.shutdown()
