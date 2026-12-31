"""Exercise the actual offline container in a disposable installation."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
import time

base = Path(__file__).resolve().parent
source = Path(sys.argv[1]).resolve().parent if len(sys.argv) == 2 else base.parent
prompt = b"amberrain windflower amberrain windflower"
terms = [b"amberrain", b"windflower"]


def run(*args, data=b"", ok=True):
    result = subprocess.run([launcher, *args], input=data, cwd=root, env=env,
                            capture_output=True, timeout=170)
    assert (result.returncode == 0) == ok, (args, result.returncode, result.stderr[:180])
    if not ok:
        assert not result.stdout
    return result.stdout


def status():
    return json.loads(run("status"))


def wait_for(predicate):
    until = time.monotonic() + 8
    while not predicate(status()):
        assert time.monotonic() < until, "service state timeout"
        time.sleep(0.15)


def sample(i):
    out = run("text", "-w", lists[i % 2], data=prompt)
    assert terms[i % 2] not in out and out.count(terms[1 - i % 2]) == 2
    tags = re.findall(rb"\{\{TERM_[a-z2-7]+\}\}", out)
    assert len(tags) == 2 and tags[0] == tags[1]
    return tags[0]


def exercise():
    assert status() == {"running": False}
    run("text", "--mode", "once", "-w", lists[0], data=prompt)
    assert not status()["running"]
    with ThreadPoolExecutor(6) as pool:
        assert len(set(pool.map(sample, range(12)))) == 12
    s = status()
    assert (s["idle_seconds"], s["text_workers"], s["image_workers"], s["queue_limit"]) == (900, 2, 1, 64)
    print("PASS cold concurrent start, isolated dictionaries and request-local placeholders", flush=True)

    def policy_probe(i):
        full = i % 2 == 0
        args = [] if full else ["--profile", "personal", "--mask", "api_key"]
        data = "我在深圳，密码123456 token=MagicApiKey02767 amberrain".encode()
        out = run("text", "-w", lists[0], *args, data=data)
        assert (b"123456" not in out) == full
        assert b"MagicApiKey" not in out and "深圳".encode() not in out and terms[0] not in out

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(policy_probe, range(8)))
    print("PASS different masking policies share one service without affecting each other", flush=True)

    run("text", "--mode", "resident", "-w", lists[0], data=prompt)
    assert status()["idle_seconds"] == 0
    run("text", "--no-words", data=b"\x00", ok=False)
    output = root / "copy.png"
    run("image", "--no-words", "-o", output, data=b"corrupt", ok=False)
    assert not output.exists()
    sample(1)
    assert status()["idle_seconds"] == 0
    run("stop")
    assert not status()["running"]
    print("PASS resident promotion, bad input recovery and explicit stop", flush=True)

    run("start", "--text-workers", "1", "--max-queue", "1")
    state = status()
    assert state["text_workers"] == state["queue_limit"] == 1 and state["idle_seconds"] == 0
    api = runpy.run_path(str(launcher))
    service = api["Service"](None)
    head = api["HEADER"].pack(b"APG1", b"T", 0, 1)
    with service.connect() as first, service.connect() as pending, service.connect() as overflow:
        first.sendall(head)
        assert first.recv(1) == b"+"
        pending.sendall(head)
        wait_for(lambda state: state["queued"] == 1 and state["active"] == 1)
        overflow.sendall(head)
        assert overflow.recv(1) == b"-"
        first.close()
        assert pending.recv(1) == b"+"
    wait_for(lambda state: state["active"] == state["queued"] == 0)
    run("stop")
    print("PASS bounded admission before payload and recovery after disconnect", flush=True)

    run("text", "--idle-timeout", "1s", "-w", lists[0], data=prompt)
    assert status()["idle_seconds"] == 1
    wait_for(lambda state: not state["running"])
    sample(0)
    assert status()["idle_seconds"] == 900
    print("PASS automatic shutdown, status without restart and wake on demand", flush=True)

    # A loopback substitute for ssh verifies the fixed command and carries real frames.
    ssh = root / "ssh"
    ssh.write_text("""#!/usr/bin/env python3
import os, sys
assert sys.argv[-3:] == ['--', 'demo', 'exec "$HOME/.local/share/agent-privacy-guard/current/privacy" bridge']
assert all(x in sys.argv for x in ('-T', 'BatchMode=yes', 'StrictHostKeyChecking=yes', 'ForwardAgent=no', 'ClearAllForwardings=yes'))
assert 'amberrain' not in str(sys.argv) and 'windflower' not in str(sys.argv)
os.execl('./privacy', './privacy', 'bridge')
""")
    ssh.chmod(0o700)
    remote = ["--mode", "remote", "--ssh", "demo"]
    run("text", *remote, data=prompt, ok=False)
    run("text", "--mode", "remote", "--ssh=-unsafe", "--no-words", data=prompt, ok=False)
    run("text", "--ssh", "demo", "-w", lists[0], data=prompt, ok=False)
    run("bridge", data=api["HEADER"].pack(b"APG1", b"X", 0, 0), ok=False)
    run("bridge", data=head + b"xx", ok=False)
    run("bridge", data=head, ok=False)
    assert status()["running"]
    out = run("text", *remote, "-w", lists[1], data=prompt)
    assert terms[1] not in out and terms[0] in out
    assert run("text", *remote, "--no-words", data=prompt) == prompt
    out = run("text", *remote, "--unmask", "password", "-w", lists[1],
              data="密码123456 深圳 windflower".encode())
    assert b"123456" in out and "深圳".encode() not in out and terms[1] not in out
    for bad in (b"password", b"unknown\n", b"password\n" + b"x" * (api["MAX_WORDS"] + 1)):
        header = api["HEADER"].pack(b"APG2", b"T", len(bad), 1)
        # Invalid settings either close the channel or produce a negative reply.
        result = subprocess.run([launcher, "bridge"], cwd=root, env=env, input=header + bad + b"x",
                                capture_output=True, timeout=10)
        assert not result.stdout or result.stdout.startswith(b"APG1N")
    # Compare with the same engine. A model update may move the boxes by a few pixels.
    local = root / "local.png"
    for args, target in (([], local), (remote, output)):
        run("image", *args, "--require-all", "-w", base / "terms.txt", "-i", base / "sample.png", "-o", target)
    assert output.read_bytes() == local.read_bytes()
    ssh.write_text("#!/bin/sh\necho invalid\nexit 1\n")
    run("text", *remote, "-w", lists[0], data=prompt, ok=False)
    print("PASS SSH command, explicit dictionary, PNG, rejected control frames and relay errors", flush=True)


def install(dest):
    (dest / ".cache").mkdir(parents=True)
    shutil.copy2(source / "privacy", dest)
    shutil.copy2(base.parent / "service.go", dest)
    lock = dest / "magpie.lock.json"
    shutil.copy2(source / lock.name, lock)
    ref = "image-" + json.loads(lock.read_text())["commit"]
    shutil.copy2(source / ".cache" / ref, dest / ".cache")
    (dest / ".cache/models").symlink_to(source / ".cache/models")


def rollback():
    managed = root / ".local/share/agent-privacy-guard"
    old, new = (managed / "releases" / name for name in ("old", "new"))
    install(old)
    install(new)
    (managed / "current").symlink_to(new)
    (managed / "previous").symlink_to(old)

    def control(dest, *args):
        return json.loads(subprocess.check_output([dest / "privacy", *args], env=env, timeout=30))

    try:
        control(new, "start", "--text-workers", "3", "--max-queue", "9")
        subprocess.run([base.parent / "deploy", "rollback"], env=env, check=True, timeout=60,
                       stdout=subprocess.DEVNULL)
        assert (managed / "current").resolve() == old and not control(new, "status")["running"]
        state = control(old, "status")
        assert (state["idle_seconds"], state["text_workers"], state["queue_limit"]) == (0, 3, 9)
        (managed / "current").unlink()
        (managed / "current").symlink_to(new)
        real = (new / "privacy").read_bytes()
        try:
            (new / "privacy").write_text("#!/bin/sh\nexit 1\n")
            subprocess.run([base.parent / "deploy", "rollback"], env=env, check=True, timeout=60,
                           stdout=subprocess.DEVNULL)
            assert (managed / "current").resolve() == old
        finally:
            (new / "privacy").write_bytes(real)
        print("PASS managed switch retires the old pool and preserves resident limits", flush=True)
    finally:
        for dest in (old, new):
            control(dest, "stop")


with tempfile.TemporaryDirectory() as td:
    root = Path(td)
    launcher = root / "privacy"
    env = dict(os.environ, PATH=td + os.pathsep + os.environ["PATH"], HOME=td)
    install(root)
    lists = [root / "a", root / "b"]
    for target, term in zip(lists, terms):
        target.write_bytes(term)
    default = root / ".config/claude-text-guard/words.txt"
    default.parent.mkdir(parents=True)
    default.write_bytes(terms[0])
    try:
        exercise()
    finally:
        run("stop")
    rollback()
