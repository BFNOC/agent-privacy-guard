#!/usr/bin/env -S python3 -IB
"""Process-local development and SSH tasks for the Claude Code Mod (Linux)."""
import errno
import getpass
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import time
import warnings

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parent))
import ssh_task

NAME = re.compile(r"[a-z][a-z0-9_-]{0,47}")
LIMIT = 64 << 10
LIFETIME = 3600
BASE_ENV = ("HOME", "PATH", "LANG", "LC_ALL", "LC_CTYPE")
UNAVAILABLE = {"deny": "Local task unavailable or expired. Restart with --tasks and check /privacy."}
WITHHELD = {"deny": "Task output withheld. Check the filter, dictionary and output size locally."}
NOT_STARTED = {"deny": "Task not started. Check the local filter, dictionary and authorization in /privacy."}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def load(name):
    if not NAME.fullmatch(name):
        raise ValueError
    path = Path.home() / ".config/agent-privacy-guard/tasks" / (name + ".json")
    if path.is_symlink() or Path.cwd() in path.resolve(strict=True).parents:
        raise SystemExit("Use a regular task profile outside the project. The file cannot be a symlink.")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as f:
        info = os.fstat(f.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or info.st_mode & 0o077 or info.st_size > LIMIT):
            raise SystemExit("Check task profile ownership, private permissions (600) and size (64 KiB).")
        profile = json.loads(f.read(LIMIT + 1).decode(), object_pairs_hook=unique)
    if set(profile) != {"project", "tasks"} or profile["project"] != str(Path.cwd()):
        raise SystemExit("Use only project and tasks in the profile. Match project to the current physical directory.")
    tasks = profile["tasks"]
    if not isinstance(tasks, dict) or not 1 <= len(tasks) <= 32:
        raise ValueError
    for label, task in tasks.items():
        if not NAME.fullmatch(label) or set(task) - {"argv", "secrets", "timeout"}:
            raise ValueError
        argv = task["argv"]
        if not isinstance(argv, list) or not argv or not all(
                isinstance(arg, str) and "\0" not in arg for arg in argv):
            raise ValueError
        executable = shutil.which(argv[0])
        if not executable or not os.path.isabs(executable):
            raise SystemExit("Task executable unavailable. Check the absolute path or PATH.")
        argv[0] = executable
        timeout = task.setdefault("timeout", 120)
        if type(timeout) is not int or not 1 <= timeout <= 300:
            raise ValueError
        keys = task.setdefault("secrets", [])
        if not isinstance(keys, list) or len(set(keys)) != len(keys):
            raise ValueError
        for key in keys:
            if (not re.fullmatch(r"[A-Z][A-Z_0-9]{0,63}", key) or key in BASE_ENV
                    or key.startswith(("APG_", "CLAUDE_", "ANTHROPIC_", "LD_", "PYTHON"))):
                raise ValueError
    return tasks


def prepare(name):
    try:
        tasks = load(name)
    except FileNotFoundError:
        raise SystemExit("Missing task profile. Create ~/.config/agent-privacy-guard/tasks/PROFILE.json (mode 600).")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RuntimeError):
        raise SystemExit("Invalid task profile. Check the private file, project directory and commands.")
    keys = sorted({key for t in tasks.values() for key in t["secrets"]})
    if len(keys) > 64:
        raise SystemExit("Too many task credentials.")
    return {"tasks": tasks, "values": {key: os.environ.pop(key, None) for key in keys}, "owner": os.getpid()}


def prompt_values(profile):
    print("Local tasks can run for one hour. Only run trusted project code with development credentials.",
          file=sys.stderr)
    for key, value in profile["values"].items():
        if value is None:
            if not sys.stdin.isatty():
                raise SystemExit("Missing task credentials. Set them locally or start in a terminal.")
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                try:
                    value = getpass.getpass("Local task value for " + key + ": ")
                except (EOFError, getpass.GetPassWarning):
                    raise SystemExit("Cannot read hidden task credentials.")
        if not value or "\0" in value or len(value.encode()) > 4096:
            raise SystemExit("Task credential must contain 1–4096 UTF-8 bytes without NUL.")
        profile["values"][key] = value


def start(profile, env):
    # Send credentials once through a private pipe. Neither the client's nor
    # the broker's initial environment or command line contains these values.
    child_env = {k: env[k] for k in (*BASE_ENV, "APG_REQUIRE_WORDS", "APG_UNMASK") if k in env}
    if profile.get("ssh") and "SSH_AUTH_SOCK" in env:
        child_env["SSH_AUTH_SOCK"] = env["SSH_AUTH_SOCK"]
    child = subprocess.Popen([sys.executable, "-IB", HERE, "serve"], env=child_env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        with child.stdin:
            child.stdin.write(json.dumps(profile).encode())
        with child.stdout:
            if select.select([child.stdout], [], [], 25)[0] and child.stdout.read(1) == b"+":
                return str(child.pid)
        raise SystemExit("Local task broker could not start. Check the filter.")
    except BaseException:
        child.kill()
        child.wait()
        raise


def launch(argv, env):
    options = dict(env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                   stderr=subprocess.STDOUT, start_new_session=True)
    try:
        return subprocess.Popen(argv, **options)
    except OSError as error:
        if error.errno != errno.ENOEXEC:
            raise
        # Some executable shims (including pnpm) omit #!. Like execvp, run
        # the configured file as a script. Never interpret arguments as code.
        return subprocess.Popen(["/bin/sh", *argv], **options)


def ready(profile, conn, scan, dictionary, expires):
    try:
        scan({"texts": ["APG local check"], "dictionary": dictionary, "model": False})
        return (ssh_task.now() < expires and os.getppid() == profile["owner"]
                and not select.select([conn], [], [], 0)[0])
    except (Exception, SystemExit):
        return False


def capture(task, env, conn, owner, askpass=None):
    # Never stream a partial credential. A disconnected helper cancels the job.
    proc = launch(task["argv"], env)
    data = bytearray()
    # Authorization gates starting a command. Only its runtime timeout,
    # cancellation or a lost owner should interrupt an operation in progress.
    deadline = time.monotonic() + task["timeout"]
    streams = [conn, proc.stdout]
    if askpass:
        streams.append(askpass.listener)
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or os.getppid() != owner:
                raise TimeoutError
            ready = select.select(streams, [], [], min(left, 0.25))[0]
            if conn in ready:
                raise ConnectionError
            if askpass and askpass.listener in ready:
                streams.remove(askpass.listener)
                askpass.answer(proc.pid)
            if proc.stdout in ready:
                chunk = os.read(proc.stdout.fileno(), 8192)
                if not chunk:
                    streams.remove(proc.stdout)
                # Drain noisy builds without retaining their output or
                # stopping a deployment halfway through.
                if data is not None:
                    if len(data) + len(chunk) > LIMIT:
                        data = None
                    else:
                        data.extend(chunk)
            if proc.stdout not in streams and proc.poll() is not None:
                return proc.returncode, data
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.stdout.close()
        proc.wait()


def execute(profile, task, conn, scan, dictionary, expires, grants=None):
    if not ready(profile, conn, scan, dictionary, expires):
        return NOT_STARTED
    values = profile["values"]
    env = {k: os.environ[k] for k in BASE_ENV if k in os.environ}
    env.update({k: values[k] for k in task["secrets"]})
    try:
        code, data = capture(task, env, conn, profile["owner"])
    except TimeoutError:
        return {"deny": "Local task timed out. Output withheld."}
    except OSError:
        return {"deny": "Local task could not run. Check the configured executable."}
    literals = list(values.values())
    if grants and grants.active and grants.active[3]:
        literals.append(grants.active[3])
    return filtered(code, data, literals, scan, dictionary)


def filtered(code, data, values, scan, dictionary):
    if data is None:
        return {"deny": f"Exit code {code}. Task output exceeded 64 KiB and was withheld."}
    try:
        text = data.decode()
    except UnicodeDecodeError:
        return {"deny": f"Exit code {code}. Invalid UTF-8 task output withheld."}
    try:
        # Mask even short literals the detector does not recognize. Check again
        # after scanning in case overlapping values or replacements collided.
        for value in sorted(set(values), key=len, reverse=True):
            text = text.replace(value, "[redacted]")
            if len(text) > LIMIT:
                return WITHHELD
        text = scan({"texts": [text], "dictionary": dictionary})["rows"][0][0]
        result = f"Exit code {code}\n{text}"
        if len(result.encode()) > LIMIT or any(v in text for v in values):
            return WITHHELD
        return {"result": result}
    except (Exception, SystemExit):
        return WITHHELD


def address(pid):
    return "\0apg-tasks-" + str(pid)


def peer(sock):
    pid, uid, _ = struct.unpack("3i", sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    if uid != os.getuid():
        raise PermissionError
    return pid


def receive(sock, limit):
    with sock.makefile("rb") as stream:
        line = stream.readline(limit + 1)
    if not line.endswith(b"\n") or len(line) > limit:
        raise ValueError
    return json.loads(line)


def parent_pid(pid):
    status = Path(f"/proc/{pid}/status").read_text()
    return int(re.search(r"^PPid:\s+(\d+)$", status, re.M)[1])


def check_parent(conn, owner):
    if parent_pid(peer(conn)) != owner:
        raise PermissionError


def request(conn, owner):
    conn.settimeout(3)
    pid = peer(conn)
    req = receive(conn, 16384)
    if not isinstance(req, dict):
        raise ValueError
    # These operations can only remove access and still require the paired
    # key in serve(). Honor queued revocations even after the helper exited.
    if set(req) in ({"key", "close"}, {"key", "clear"}, {"key", "revoke"}):
        return req
    parent = parent_pid(pid)
    # Claude can hand the terminal to the approval helper via /bin/sh.
    # Only this helper may use the extra hop, with a one-use approval ticket.
    if parent != owner and not (parent_pid(parent) == owner
                                and Path(f"/proc/{parent}/exe").samefile("/bin/sh")
                                and Path(f"/proc/{pid}/exe").samefile("/usr/bin/python3")):
        raise PermissionError
    if parent != owner and set(req) != {"approval"}:
        raise ValueError
    return req


def remote(grants, req, conn, profile, scan, dictionary):
    try:
        if set(req) == {"key", "ssh"}:
            action = grants.prepare(req["ssh"])
        elif set(req) == {"key", "commit"}:
            action = grants.commit(req["commit"])
        else:
            return ssh_task.DENIED
    except ssh_task.InvalidPlan as error:
        return {"deny": str(error)}
    except (ValueError, TypeError):
        return ssh_task.DENIED
    if isinstance(action, dict):
        return action
    target, argv, password, expires = action
    if not ready(profile, conn, scan, dictionary, expires):
        grants.clear()
        return NOT_STARTED
    askpass = None
    try:
        args, env = ssh_task.connect_args(target, argv, password)
        if password:
            askpass = ssh_task.Askpass(password, env, check_parent)
        code, data = capture({"argv": args, "timeout": 300}, env, conn, profile["owner"], askpass)
        if code == 255:
            grants.clear()
            return ssh_task.FAILED
        values = list(profile["values"].values())
        if password:
            values.append(password)
        return filtered(code, data, values, scan, dictionary)
    except TimeoutError:
        return {"deny": "SSH task timed out. Check remote state before retrying."}
    except (OSError, ValueError):
        return {"deny": "SSH client or local credential channel failed. Verify remote state before retrying."}
    except (Exception, SystemExit):
        grants.clear()
        return {"deny": "SSH task interrupted or check failed. Output withheld. Verify remote state before retrying."}
    finally:
        if askpass:
            askpass.listener.close()


def serve():
    profile = json.load(sys.stdin)
    owner = profile["owner"]
    scan = runpy.run_path(str(HERE.with_name("filter.py")))["handle"]
    dictionary = scan({"texts": ["APG local check"], "model": False})["dictionary"]
    deadline = ssh_task.now() + LIFETIME
    key = None
    grants = ssh_task.Grants() if profile.get("ssh") else None
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(address(os.getpid()))
        listener.listen(8)
        listener.settimeout(0.5)
        sys.stdout.write("+")
        sys.stdout.close()
        while os.getppid() == owner:
            if grants:
                grants.expire()
            if profile["tasks"] and ssh_task.now() >= deadline:
                profile["tasks"].clear()
                profile["values"].clear()
            try:
                conn, _ = listener.accept()
            except TimeoutError:
                continue
            with conn:
                try:
                    req = request(conn, owner)
                    if os.getppid() != owner:
                        return
                    if key is None and req == {"open": True}:
                        # Pair once. Only the Mod needs this key, never Bash.
                        key = secrets.token_hex(32)
                        reply = {"key": key, "tasks": list(profile["tasks"]), "dictionary": dictionary}
                        if grants:
                            reply["ssh"] = True
                    elif grants and key and set(req) == {"approval"}:
                        reply = {"approved": grants.approve(req["approval"], conn, receive)}
                    elif not key or not secrets.compare_digest(req.get("key", ""), key):
                        continue
                    elif req == {"key": key, "close": True}:
                        try:
                            conn.sendall(b'{"closed":true}\n')
                        except OSError:
                            pass
                        return
                    elif grants and req == {"key": key, "clear": True}:
                        grants.clear()
                        profile["tasks"].clear()
                        profile["values"].clear()
                        reply = {"cleared": True}
                    elif req == {"key": key, "status": True}:
                        reply = {"ready": bool(profile["tasks"]) and ssh_task.now() < deadline}
                        if grants:
                            reply["ssh"] = "authorized" if grants.active else "ready"
                    elif grants and req == {"key": key, "revoke": True}:
                        grants.clear()
                        reply = {"revoked": True}
                    elif grants and ("ssh" in req or "commit" in req):
                        reply = remote(grants, req, conn, profile, scan, dictionary)
                    elif (set(req) == {"key", "task"} and req["task"] in profile["tasks"]
                          and ssh_task.now() < deadline):
                        reply = execute(profile, profile["tasks"][req["task"]], conn, scan, dictionary, deadline, grants)
                    else:
                        reply = UNAVAILABLE
                    conn.sendall(json.dumps(reply, ensure_ascii=False).encode() + b"\n")
                except (OSError, ValueError, TypeError):
                    continue


def call(approve=False):
    pid = int(os.environ["APG_TASK_BROKER"])
    with socket.socket(socket.AF_UNIX) as conn:
        conn.settimeout(540)
        conn.connect(address(pid))
        if peer(conn) != pid:
            raise PermissionError
        if approve:
            # This helper owns the local terminal. No password enters a Mod
            # input, return value, command line or process environment.
            ticket = os.environ["APG_SSH_APPROVAL"]
            conn.sendall(json.dumps({"approval": ticket}).encode() + b"\n")
            spec = receive(conn, 16384)
            choice = ssh_task.prompt(spec)
            conn.sendall(json.dumps(choice).encode() + b"\n")
            if receive(conn, 128).get("approved") is not True:
                return 1 if choice else 2
            return 0
        conn.sendall(json.dumps(json.load(sys.stdin)).encode() + b"\n")
        reply = receive(conn, 6 * LIMIT + 256)
        print(json.dumps(reply, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        if sys.argv[1:] == ["serve"]:
            serve()
        elif sys.argv[1:] == ["call"]:
            call()
        elif sys.argv[1:] == ["approve"]:
            sys.exit(call(approve=True))
        else:
            sys.exit(1)
    except (Exception, KeyboardInterrupt):
        sys.exit(1)
