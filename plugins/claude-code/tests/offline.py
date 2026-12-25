"""Run only via check-offline.sh with a disposable home."""
import json
import subprocess
import uuid
from loopback import calls, SECRET, server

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
