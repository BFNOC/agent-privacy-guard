"""Test SSH approvals, terminal handoff and askpass locally, without network access."""
import json
import os
from pathlib import Path
import pty
import select
import socket
import subprocess
import sys
import tempfile
import termios
import time
import traceback
from unittest.mock import patch

MOD = Path(__file__).resolve().parents[1] / "plugins/claude-native"
sys.path.insert(0, str(MOD))
import ssh_task
import tasks

spec = dict(host="example.test", user="demo", project="/srv/demo", argv=["docker", "compose", "ps"])
logs = ["docker", "compose", "logs", "--tail", "5"]
first = dict(spec, also=[logs])
second = dict(spec, argv=logs)
secret = "synthetic-test-123"
grants = ssh_task.Grants()


def approve(reuse=True, password=secret):
    grants.clear()
    ticket = grants.prepare(first)["approval"]
    assert "deny" in grants.commit(ticket)
    a, b = socket.socketpair()
    with a, b:
        b.sendall(json.dumps(dict(reuse=reuse, password=password)).encode() + b"\n")
        assert not grants.approve("wrong", a, tasks.receive)
        assert grants.approve(ticket, a, tasks.receive)
        assert tasks.receive(b, 4096) == first
        assert not grants.approve(ticket, a, tasks.receive)
    assert "deny" in grants.commit("wrong")
    return ticket


for change in (
    dict(host="-oProxyCommand=bad"), dict(host="5.113"), dict(user="demo@other"), dict(port=True),
    dict(port=65536), dict(project="relative"), dict(project="/srv/../prod"), dict(project="//srv"),
    dict(password=secret), dict(argv=["ps\n"]), dict(argv=["-x"]), dict(argv=["echo", "\x1b[2J"]),
    dict(argv=["echo", "{{PASSWORD_abcdefgh}}"]), dict(argv="ps"), dict(also=[logs] * 8), dict(also=[[]]),
):
    try:
        ssh_task.plan(dict(spec, **change))
    except ValueError:
        continue
    raise AssertionError("invalid SSH plan accepted")

target, commands = ssh_task.plan(dict(spec, argv=["/usr/bin/printf", "%s", "literal ; exit 1"]))
args, env = ssh_task.connect_args(target, commands[0], None)
assert args[-1] == "cd /srv/demo && exec /usr/bin/printf %s 'literal ; exit 1'"
assert "BatchMode=yes" in args and "PreferredAuthentications=publickey" in args
assert "SSH_ASKPASS" not in env
with patch.dict(os.environ, HOME="/tmp/demo's %home"):
    known_args, _ = ssh_task.connect_args(target, commands[0], None)
    assert "UserKnownHostsFile=\"/tmp/demo's %%home/.ssh/known_hosts\"" in known_args
pending = grants.prepare(first)["approval"]
assert grants.prepare(first)["approval"] != pending
assert grants.commit(pending) == ssh_task.DENIED
for change in (dict(host="other.test"), dict(user="other"), dict(port=2222), dict(project="/srv/other"),
               dict(argv=logs + ["--follow"]), dict(also=[["docker", "compose", "restart"]])):
    ticket = approve()
    original = grants.commit(ticket)
    assert original[1] == tuple(spec["argv"])
    assert "deny" in grants.commit(ticket)
    assert grants.prepare(second) == (original[0], tuple(logs), secret, original[3])
    assert grants.prepare(spec) == original
    abandoned = grants.prepare(dict(spec, **change))["approval"]
    assert grants.prepare(spec) == original
    assert "deny" in grants.commit(abandoned)

assert grants.commit(approve(False, None))[2] is None and not grants.active
assert "approval" in grants.prepare(spec)
ticket = approve()
with patch.object(ssh_task, "now", return_value=ssh_task.now() + 11):
    assert "deny" in grants.commit(ticket)
grants.commit(approve())
with patch.object(ssh_task, "now", return_value=ssh_task.now() + 3601):
    assert "approval" in grants.prepare(first) and not grants.active
print("PASS SSH target, exact arguments, one-use tickets, scope changes and expiry")


def terminal(answer):
    grants.clear()
    ticket = grants.prepare(first)["approval"]
    master, slave = pty.openpty()
    seen = bytearray()

    def wait_for(label):
        start = time.monotonic()
        while label.encode() not in seen:
            assert time.monotonic() - start < 5, "terminal prompt timed out"
            if select.select([master], [], [], .1)[0]:
                seen.extend(os.read(master, 4096))

    with socket.socket(socket.AF_UNIX) as server:
        server.settimeout(5)
        server.bind(tasks.address(os.getpid()))
        server.listen()
        # Claude's terminal mode can use a shell between the host and helper.
        env = dict(APG_TASK_BROKER=str(os.getpid()), APG_SSH_APPROVAL=ticket, LANG="C.UTF-8")
        proc = subprocess.Popen(['/bin/sh', '-c', '"$@"; exit $?', 'sh', '/usr/bin/python3',
                                 '-IB', MOD / 'tasks.py', 'approve'], env=env, start_new_session=True,
                                stdin=slave, stdout=slave, stderr=slave)
        try:
            with server.accept()[0] as conn:
                assert tasks.request(conn, os.getpid()) == {"approval": ticket}

                def respond(channel, limit):
                    wait_for("k60")
                    assert b"demo@example.test" in seen and b"docker compose logs --tail 5" in seen
                    os.write(master, answer.encode() + b"\n")
                    if answer == "60":
                        wait_for("SSH 密码")
                        assert not termios.tcgetattr(slave)[3] & termios.ECHO
                        os.write(master, secret.encode() + b"\n")
                    channel.settimeout(5)
                    return tasks.receive(channel, limit)

                approved = grants.approve(ticket, conn, respond)
                conn.sendall(json.dumps(dict(approved=approved)).encode() + b"\n")
                assert (proc.wait(timeout=5) == 0) == approved == bool(answer)
            while select.select([master], [], [], 0)[0]:
                seen.extend(os.read(master, 4096))
            assert secret.encode() not in seen
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            os.close(master)
            os.close(slave)
    return ticket


assert "deny" in grants.commit(terminal(""))
assert grants.commit(terminal("k1"))[2] is None and not grants.active
ticket = terminal("60")
print("PASS local terminal, hidden input, key mode and refusal")

# Stand in only for OpenSSH. Exercise the actual one-use askpass subprocess,
# including peer checks. Echo the synthetic value to check output masking.
client = """#!/usr/bin/python3 -IB
import os, subprocess, sys
assert sys.argv[1:3] == ["-F", "/dev/null"]
assert "StrictHostKeyChecking=yes" in sys.argv and "PreferredAuthentications=password" in sys.argv
assert "GlobalKnownHostsFile=/dev/null" in sys.argv
assert "ForwardAgent=no" in sys.argv and "SSH_AUTH_SOCK" not in os.environ
helper = os.environ["SSH_ASKPASS"]
assert subprocess.run([helper, "other question"], capture_output=True).returncode
value = subprocess.check_output([helper, "demo@example.test's password: "]).decode().rstrip()
assert value and value not in str(sys.argv) + str(os.environ)
assert subprocess.run([helper, "demo@example.test's password: "], capture_output=True).returncode
print("done", value)
"""


def scan(req):
    text = req["texts"][0]
    assert secret not in text
    return {"rows": [[text, []]]}


assert tasks.filtered(1, b"ok", ["1"], scan, "") == {"result": "Exit code 1\nok"}
assert "deny" in tasks.filtered(0, b"x" * tasks.LIMIT, [], scan, "")
assert "Exit code 0" in tasks.filtered(0, None, [], scan, "")["deny"]
a, b = socket.socketpair()
with tempfile.TemporaryDirectory() as folder, a, b:
    path = Path(folder) / "ssh"
    path.write_text(client)
    path.chmod(0o700)
    profile = dict(owner=os.getppid(), values={})
    with patch.object(ssh_task, "CLIENT", str(path)):
        def execute(**req):
            return tasks.remote(grants, dict(key="test", **req), a, profile, scan, "")

        for reply in [execute(commit=ticket), execute(ssh=second)]:
            assert reply == {"result": "Exit code 0\ndone [redacted]\n"}
        path.write_text("#!/bin/sh\nexit 255\n")
        assert execute(ssh=spec) == ssh_task.FAILED and not grants.active
        grants.commit(approve())
        with patch.object(tasks, "capture") as capture:
            reply = tasks.remote(grants, dict(key="test", ssh=spec), a, profile, lambda req: 1/0, "")
            assert "deny" in reply and not grants.active
            capture.assert_not_called()
print("PASS SSH askpass, credential masking, failed login and filter failure")

# Exercise the real broker loop. A mock client and a pass-through filter keep
# this offline. Queue control requests while the broker is serving another
# call, then close their sockets before it can acknowledge them.
broker_code = """
import sys
sys.path.insert(0, sys.argv[1])
import tasks
tasks.ssh_task.CLIENT = sys.argv[2]
def scan(req):
    return {"dictionary": "", "rows": [[req["texts"][0], []]]}
tasks.runpy.run_path = lambda path: {"handle": scan}
tasks.serve()
"""


def connect(**body):
    conn = socket.socket(socket.AF_UNIX)
    conn.settimeout(5)
    conn.connect(tasks.address(broker.pid))
    conn.sendall(json.dumps(body).encode() + b"\n")
    return conn


def call(**body):
    with connect(key=key, **body) as conn:
        return tasks.receive(conn, 4096)


def authorize():
    ticket = call(ssh=first)["approval"]
    with connect(approval=ticket) as conn:
        assert tasks.receive(conn, 4096) == first
        conn.sendall(json.dumps(dict(reuse=True, password=secret)).encode() + b"\n")
        assert tasks.receive(conn, 128)["approved"]
    assert "[redacted]" in call(commit=ticket)["result"]
    assert call(status=True)["ssh"] == "authorized"


def queue_control(**body):
    # Hold the broker in an interactive approval until the control helper
    # has already disconnected, just as it would on a timeout.
    ticket = call(ssh=dict(spec, project="/other"))["approval"]
    with connect(approval=ticket) as conn:
        assert tasks.receive(conn, 4096)["project"] == "/other"
        with connect(key=key, **body):
            pass
        conn.sendall(b"{}\n")
        assert not tasks.receive(conn, 128)["approved"]


def exercise_broker():
    global key
    with connect(open=True) as conn:
        opened = tasks.receive(conn, 4096)
    key = opened["key"]
    assert opened["ssh"] and opened["tasks"] == ["check"]
    authorize()
    assert "[redacted]" in call(task="check")["result"]
    assert "[redacted]" in call(ssh=second)["result"]
    queue_control(revoke=True)
    assert call(status=True)["ssh"] == "ready"
    authorize()
    assert call(clear=True)["cleared"]
    assert "deny" in call(task="check") and call(status=True)["ssh"] == "ready"
    authorize()
    queue_control(close=True)


with tempfile.TemporaryDirectory() as folder:
    path = Path(folder) / "ssh"
    path.write_text(client)
    path.chmod(0o700)
    profile = {"owner": os.getpid(), "values": {}, "ssh": True,
               "tasks": {"check": {"argv": ["/bin/echo", secret], "timeout": 5, "secrets": []}}}
    broker = subprocess.Popen([sys.executable, "-IB", "-c", broker_code, MOD, path],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={"HOME": folder})
    try:
        with broker.stdin:
            broker.stdin.write(json.dumps(profile).encode())
        with broker.stdout:
            assert select.select([broker.stdout], [], [], 5)[0] and broker.stdout.read(1) == b"+"
        # Broker and caller must be siblings, both children of the CLI.
        caller = os.fork()
        if not caller:
            try:
                exercise_broker()
            except Exception:
                traceback.print_exc()
                os._exit(1)
            os._exit(0)
        assert os.waitpid(caller, 0)[1] == 0
        assert broker.wait(timeout=5) == 0
    finally:
        if broker.poll() is None:
            broker.kill()
            broker.wait()
print("PASS mixed broker, queued revocation, clear, reapproval and shutdown without a reader")
