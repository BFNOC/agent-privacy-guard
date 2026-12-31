"""Exercise the optional Native task broker with a stub client and real filter."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
one, two = "synthetic-test-9ab", "synthetic-test-9ab-extended"

# This stand-in replaces only Claude. The launcher execs it, so the process
# relationships are the same as for the real Mod and its subprocesses.
client = r'''#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
assert "FIRST_VALUE" not in os.environ and "SECOND_VALUE" not in os.environ
if sys.argv[1] == "--version":
    assert "APG_TASK_BROKER" not in os.environ
    print("2.1.354")
    sys.exit()
if sys.argv[1:3] == ["plugin", "validate"]:
    sys.exit()
assert sys.argv.count("--plugin-dir") == 2
helper = Path(sys.argv[-1]) / "tasks.py"
def call(req, ok=True):
    p = subprocess.run([sys.executable, "-IB", helper, "call"], input=json.dumps(req),
                       capture_output=True, text=True, timeout=40)
    assert not p.stderr and bool(p.returncode) != ok
    if ok:
        return json.loads(p.stdout)
    assert not p.stdout

proxy = 'import subprocess, sys; sys.exit(subprocess.call(sys.argv[1:]))'
unrelated = subprocess.run([sys.executable, "-c", proxy, sys.executable, "-IB", helper, "call"],
                           input='{"open":true}', capture_output=True, text=True, timeout=8)
assert unrelated.returncode and not unrelated.stdout
opened = call({"open": True})
key = opened["key"]
assert set(opened) == {"key", "tasks", "dictionary"} and "test" in opened["tasks"]
call({"open": True}, False)
call({"key": "incorrect", "task": "test"}, False)
assert "deny" in call({"key": key, "task": "unknown"})
assert "deny" in call({"key": key, "task": "test", "argv": ["other"]})
assert not Path("ran").exists()
def run(name):
    return call({"key": key, "task": name})
# Editing the configuration after launch cannot change the active task set.
Path.home().joinpath(".config/agent-privacy-guard/tasks/dev.json").write_text("{}")
first = run("test")["result"]
assert first.startswith("Exit code 7") and "task-success" in first
assert first.count("[redacted]") == 2 and "{{EMAIL_" in first
assert "training-sample" not in first and "synthetic-test" not in first
second = run("other")["result"]
assert "second-success" in second and "[redacted]" in second and "synthetic-test" not in second
assert "shim-success" in run("shim")["result"]
assert "timed out" in run("timeout")["deny"]
assert "Invalid UTF-8" in run("binary")["deny"]
assert "64 KiB" in run("huge")["deny"] and Path("finished").exists()
Path("ran").unlink()
Path.home().joinpath(".config/claude-text-guard/words.txt").unlink()
assert "not started" in run("test")["deny"] and not Path("ran").exists()
call({"key": key, "close": True})
call({"key": key, "task": "test"}, False)
print("PASS local tasks, scope, masking, failures, timeout and session close")
'''

with tempfile.TemporaryDirectory() as folder:
    home = Path(folder)
    work = home / "project"
    work.mkdir()
    stub = home / "claude"
    stub.write_text(client)
    stub.chmod(0o700)
    shim = home / "shim"
    shim.write_text('test "$1" = "literal ; exit 1" && echo shim-success\n')
    shim.chmod(0o700)
    (work / "test.py").write_text(f"""
import os, sys
from pathlib import Path
assert os.environ["FIRST_VALUE"] == {one!r}
assert not {{"OTHER_PRIVATE", "APG_TASK_BROKER", "SECOND_VALUE"}}.intersection(os.environ)
assert not sys.stdin.read()
Path("ran").touch()
print("task-success user@training-sample.dev", flush=True)
v = os.environ["FIRST_VALUE"]
os.write(1, v[:6].encode())
os.write(1, v[6:].encode())
os.write(2, (" " + v).encode())
sys.exit(7)
""")
    words = home / ".config/claude-text-guard/words.txt"
    words.parent.mkdir(parents=True)
    words.write_text("SampleDictionaryWord")
    profile = home / ".config/agent-privacy-guard/tasks/dev.json"
    profile.parent.mkdir(parents=True)
    tasks = {
        "test": {"argv": [sys.executable, "test.py"], "secrets": ["FIRST_VALUE"]},
        "other": {"argv": [sys.executable, "-c",
                           'import os; assert "FIRST_VALUE" not in os.environ; '
                           'print("second-success", os.environ["SECOND_VALUE"])'],
                  "secrets": ["SECOND_VALUE"]},
        "shim": {"argv": ["shim", "literal ; exit 1"]},
        "timeout": {"argv": [sys.executable, "-c", "import time; time.sleep(20)"], "timeout": 1},
        "binary": {"argv": [sys.executable, "-c", "import os; os.write(1,bytes([255]))"]},
        "huge": {"argv": [sys.executable, "-c",
                          "import time, pathlib; print('a'*65537, flush=True); time.sleep(.15); pathlib.Path('finished').touch()"]},
    }
    config = json.dumps({"project": str(work), "tasks": tasks})
    profile.write_text(config)
    env = dict(HOME=str(home), PATH=f"{home}:" + os.environ["PATH"], APG_TASK_BROKER="forged",
               OTHER_PRIVATE="do-not-forward", FIRST_VALUE=one, SECOND_VALUE=two)
    def launch(*args, ok=False, environment=env, cwd=work):
        proc = subprocess.run([ROOT / "privacy", "agent", "claude", *args], cwd=cwd, env=environment,
                              input="", capture_output=True, timeout=110, text=True)
        assert not any(x in proc.stdout + proc.stderr for x in (one, two, "do-not-forward"))
        assert bool(proc.returncode) != ok, (proc.returncode, proc.stderr[-240:])
        if not ok:
            assert not proc.stdout and "Traceback" not in proc.stderr
        return proc.stdout
    flags = ("--native", "--tasks", "dev")
    launch("--tasks", "dev")
    launch("--native", "--tasks", "../dev")
    profile.chmod(0o644)
    launch(*flags)
    profile.chmod(0o600)
    launch(*flags, cwd=home)
    (home / "another-project").mkdir()
    launch(*flags, cwd=home / "another-project")
    launch(*flags, environment={k: v for k, v in env.items() if k != "FIRST_VALUE"})
    profile.write_text(config.replace('"test":', '"test": {}, "test":'))
    launch(*flags)
    profile.write_text(config.replace('"FIRST_VALUE"', '"PATH"'))
    launch(*flags)
    profile.write_text(config)
    profile.rename(home / "linked")
    profile.symlink_to(home / "linked")
    launch(*flags)
    profile.unlink()
    (home / "linked").rename(profile)
    print("PASS private profile, directory, duplicate keys, reserved names and missing credentials")
    print(launch(*flags, ok=True).strip())
