"""Exercise the real offline filter with disposable CLI stand-ins and a fresh HOME."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(sys.argv[1]).resolve().parent if len(sys.argv) > 1 else ROOT
clients = ("claude", "codex", "pi", "opencode", "grok", "agy")
sample = "demo_42 测试词甲 user@example.test".encode()
os.umask(0o077)
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    app = home / "app"
    app.mkdir()
    for name in ("privacy", "magpie.lock.json"):
        shutil.copy2(BUILD / name, app / name)
    rev = json.loads((app / "magpie.lock.json").read_text())["commit"]
    (app / ".cache").mkdir()
    shutil.copy2(BUILD / ".cache" / ("image-" + rev), app / ".cache")
    if (BUILD / ".cache/models").is_dir():
        (app / ".cache/models").symlink_to(BUILD / ".cache/models")
    for path in ("adapters", "plugins/claude-code"):
        shutil.copytree(ROOT / path, app / path)
    words = home / ".config/claude-text-guard/words.txt"
    words.parent.mkdir(parents=True)
    words.write_text("测试词甲\n")
    stub = home / "client"
    stub.write_text(r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
client = Path(sys.argv[0]).name
flags = sys.argv[1:]
Path("called").write_text(client)
if client == "grok":
    assert flags[0] == "--prompt-file" and flags[1].startswith("/proc/self/fd/")
    data = Path(flags[1]).read_text()
else:
    data = sys.stdin.read()
if client == "agy":
    assert flags == ["--input-format","stream-json","--output-format","stream-json"]
    data = json.loads(data)["message"]["content"]
if client == "claude":
    assert flags[0] == "--plugin-dir" and Path(flags[1], "guard.py").is_file()
    assert flags[2:] == ["-p"]
if client == "pi":
    assert flags[0] == "-e" and Path(flags[1]).is_file()
if client == "opencode":
    assert "--standalone" in flags
    assert Path(json.loads(os.environ["OPENCODE_CONFIG_CONTENT"])["plugins"][0], "index.ts").is_file()
if client in ("pi", "opencode"):
    assert Path(os.environ["APG_PREVIEW"]).is_file()
if client == "codex":
    assert flags == ["exec","--ephemeral","-"]
assert all(x not in str(flags) for x in ("demo_42","测试词甲","user@example"))
assert "测试词甲" not in data and "user@example" not in data and "demo_42" in data
assert "【邮箱" in data and "【私密词" in data
print("internal@example.test", file=sys.stderr)
if os.environ.get("FAIL"):
    print("do not echo this")
    sys.exit(7)
answer = "response_42 answer@example.test"
if client == "agy":
    print(json.dumps({"event":"result","result":{"status":"SUCCESS","response":answer}}))
else:
    print(answer)
''')
    stub.chmod(0o700)
    called = home / "called"
    for name in clients:
        (home / name).symlink_to(stub)

    def run(*args, data=sample, ok=True, launch=False, **env):
        called.unlink(missing_ok=True)
        proc = subprocess.run([app / "privacy", "agent", *args], input=data, cwd=home, timeout=75,
                              env={"PATH": f"{home}:" + os.environ["PATH"], "HOME": str(home), **env},
                              capture_output=True)
        assert (proc.returncode == 0) == ok, (args, proc.returncode, proc.stderr[:200])
        assert called.exists() == launch
        if launch:
            assert called.read_text() == args[0]
        assert b"@example.test" not in proc.stdout + proc.stderr
        if not ok:
            assert not proc.stdout and b"do not echo" not in proc.stderr
        return proc.stdout

    try:
        for name in clients:
            assert b"demo_42" in run(name, "--preview")
            assert b"response_42" in run(name, "--mask-output", launch=True)
        run("claude", data=b"x"*65537, ok=False)
        run("claude", data=b"\0", ok=False)
        run("claude", ok=False, CLAUDE_CODE_SIMPLE="1")
        run("opencode", ok=False, OPENCODE_CONFIG_CONTENT="{}")
        run("claude", "--mask-output", launch=True, ok=False, FAIL="yes")
        for name in ("codex", "grok", "agy"):
            run(name, "--native", ok=False)
        print("PASS six adapters, local preview, response masking, unsupported modes and CLI errors")
        words.unlink()
        words.symlink_to(home / "missing")
        run("claude", ok=False)
        words.unlink()
        (app / ".cache" / ("image-" + rev)).rename(app / "missing-image")
        try:
            run("codex", ok=False)
        finally:
            (app / "missing-image").rename(app / ".cache" / ("image-" + rev))
        print("PASS broken dictionary and missing filter prevent dispatch")
    finally:
        subprocess.run([app / "privacy", "stop"], check=True, stdout=subprocess.DEVNULL)
