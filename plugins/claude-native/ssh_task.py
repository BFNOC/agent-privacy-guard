#!/usr/bin/python3 -IB
"""Native SSH tasks. Only the local terminal can approve a concrete command set."""
import getpass
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import shlex
import socket
import struct
import sys
import time
import warnings

CLIENT = "/usr/bin/ssh"
HERE = Path(__file__).resolve()
DENIED = {"deny": "SSH task refused or expired. Check the target and command list locally."}
FAILED = {"deny": "SSH or the remote command exited with 255. Authorization cleared. Check remote state, host key, connectivity and login before retrying."}


def now():
    # A laptop's suspended time counts towards a credential's lifetime.
    return time.clock_gettime(time.CLOCK_BOOTTIME)


class InvalidPlan(ValueError):
    """Fixed messages only. Never echo a supplied value."""


def command(args):
    # Never accept a line of shell syntax. The same strings are shown at the
    # local prompt, compared on reuse and quoted for the remote POSIX shell.
    if not isinstance(args, list) or not 1 <= len(args) <= 32:
        raise InvalidPlan("Use 1 to 32 arguments per SSH command.")
    if not all(isinstance(a, str) and re.fullmatch(r"[ -~]{1,320}", a)
               and not re.search(r"\{\{[A-Z_]+_[a-z2-7]{8,16}\}\}", a) for a in args):
        raise InvalidPlan("Use nonempty printable ASCII arguments, at most 320 characters, without privacy labels.")
    if not re.fullmatch(r"(?:\.?/)?[A-Za-z0-9_][A-Za-z0-9_./+-]*", args[0]):
        raise InvalidPlan("Use a simple executable name or path as the first argument.")
    if len(shlex.join(args)) > 320:
        raise InvalidPlan("SSH commands are limited to 320 characters including quoting.")
    return tuple(args)


def plan(spec):
    if not isinstance(spec, dict) or set(spec) - {"host", "port", "user", "project", "argv", "also"}:
        raise InvalidPlan("Supply only host, port, user, project, argv and also.")
    host, user, project = (spec.get(k) for k in ("host", "user", "project"))
    port = spec.get("port", 22)
    bad_host = "Use a full IP address or DNS name without a port or SSH alias."
    if not isinstance(host, str) or not host or len(host) > 253 or "%" in host:
        raise InvalidPlan(bad_host)
    if ":" in host or re.fullmatch("[0-9.]+", host):
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            raise InvalidPlan(bad_host) from None
    elif not all(re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
                 for label in host.split(".")):
        raise InvalidPlan(bad_host)
    if (type(port) is not int or not 1 <= port <= 65535 or not isinstance(user, str)
            or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}", user)):
        raise InvalidPlan("Use a simple SSH username and an integer port between 1 and 65535.")
    if (not isinstance(project, str) or not re.fullmatch(r"/[A-Za-z0-9_./+-]{0,180}", project)
            or any(part in (".", "..") for part in project.split("/")) or "//" in project):
        raise InvalidPlan("Use an absolute remote directory without spaces, dot segments or repeated slashes.")
    also = spec.get("also", [])
    if not isinstance(also, list) or len(also) > 7:
        raise InvalidPlan("Supply at most seven additional commands in also.")
    cmds = tuple(dict.fromkeys(command(a) for a in [spec.get("argv"), *also]))
    return (host, port, user, project), cmds


def prompt(spec):
    """Direct TTY only. Never return the value via a Mod process result."""
    (host, port, user, project), commands = plan(spec)
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise ValueError
    print("\nAgent Privacy Guard  ·  SSH 任务授权", file=sys.stderr)
    print(f"目标 {user}@{host}   端口 {port}   工作目录 {project}", file=sys.stderr)
    print("请检查完整命令及参数。远端程序拥有该账号的权限，工作目录不限制文件访问。", file=sys.stderr)
    for index, argv in enumerate(commands):
        print("  " + ("本次执行  " if not index else "允许后续  ") + shlex.join(argv), file=sys.stderr)
    print("1 仅本次    60 整组命令可重复执行 60 分钟    回车拒绝", file=sys.stderr)
    print("使用 SSH 密钥请选 k1 或 k60，使用密码请选 1 或 60 > ", end="", flush=True, file=sys.stderr)
    answer = sys.stdin.readline().strip().lower()
    if answer not in ("1", "60", "k1", "k60"):
        return {}
    password = None
    if not answer.startswith("k"):
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("SSH 密码（隐藏输入，留空取消）> ")
        if not password:
            return {}
        if len(password.encode()) > 512 or any(c in password for c in "\r\n\0"):
            print("密码超出 512 字节或包含不支持的字符，已取消。", file=sys.stderr)
            return {}
    return {"reuse": answer.endswith("60"), "password": password}


class Grants:
    """One reviewed plan per session. A ticket cannot authorize a different call."""
    def __init__(self):
        self.clear()

    def clear(self):
        self.pending = self.active = self.confirmed = None

    def expire(self):
        current = now()
        for name in ("pending", "active", "confirmed"):
            entry = getattr(self, name)
            if entry and current >= entry[0]:
                setattr(self, name, None)

    def prepare(self, spec):
        self.expire()
        target, cmds = plan(spec)
        # The Mod admits one call at a time. Invalidate an abandoned ticket
        # on retry, without discarding the last approved set on a refusal.
        self.pending = self.confirmed = None
        if self.active:
            until, approved, allowed, password = self.active
            if target == approved and set(cmds).issubset(allowed):
                return target, cmds[0], password, until
        ticket = secrets.token_hex(32)
        self.pending = (now() + 120, ticket, spec)
        return {"approval": ticket}

    def approve(self, ticket, conn, receive):
        self.expire()
        if not self.pending or not secrets.compare_digest(self.pending[1], ticket):
            return False
        deadline, _, spec = self.pending
        self.pending = None
        conn.sendall(json.dumps(spec).encode() + b"\n")
        conn.settimeout(max(0.1, deadline - now()))
        choice = receive(conn, 32768)
        if (not isinstance(choice, dict) or set(choice) != {"reuse", "password"}
                or type(choice["reuse"]) is not bool or now() >= deadline):
            return False
        password = choice["password"]
        if password is not None and (not isinstance(password, str) or not password
                or len(password.encode()) > 512 or any(c in password for c in "\r\n\0")):
            return False
        self.confirmed = (now() + 10, ticket, spec, password, choice["reuse"])
        return True

    def commit(self, ticket):
        self.expire()
        if not self.confirmed or not secrets.compare_digest(self.confirmed[1], ticket):
            return DENIED
        _, _, spec, password, reuse = self.confirmed
        self.confirmed = None
        target, cmds = plan(spec)
        until = now() + 3600
        self.active = (until, target, cmds, password) if reuse else None
        return target, cmds[0], password, until


def connect_args(target, argv, password):
    host, port, user, project = target
    remote = "cd " + shlex.quote(project) + " && exec " + shlex.join(argv)
    # Do not run local ProxyCommand, Match exec, host aliases or an existing
    # multiplexed connection derived from the user's SSH configuration.
    known_hosts = str(Path.home() / ".ssh/known_hosts")
    if not os.path.isabs(known_hosts) or "\n" in known_hosts or "\r" in known_hosts or "${" in known_hosts:
        raise ValueError
    known_hosts = known_hosts.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%")
    cmd = [CLIENT, "-F", "/dev/null", "-nT", "-o", "StrictHostKeyChecking=yes",
           "-o", f'UserKnownHostsFile="{known_hosts}"', "-o", "GlobalKnownHostsFile=/dev/null",
           "-o", "UpdateHostKeys=no", "-o", "ConnectTimeout=12",
           "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no",
           "-o", "NumberOfPasswordPrompts=1", "-o", "PreferredAuthentications=" +
           ("password" if password else "publickey"), "-p", str(port), "-l", user, "--", host, remote]
    env = {"PATH": "/usr/bin:/bin", "LC_ALL": "C"}
    if password is None:
        cmd[1:1] = ["-o", "BatchMode=yes"]
        if "SSH_AUTH_SOCK" in os.environ:
            env["SSH_AUTH_SOCK"] = os.environ["SSH_AUTH_SOCK"]
    return cmd, env


class Askpass:
    """A one-use channel from the broker to its OpenSSH child's askpass process."""
    def __init__(self, password, env, check_parent):
        self.password = password
        self.check_parent = check_parent
        self.listener = socket.socket(socket.AF_UNIX)
        name = "apg-ask-" + secrets.token_hex(16)
        self.listener.bind("\0" + name)
        self.listener.listen(1)
        env.update(SSH_ASKPASS=str(HERE), SSH_ASKPASS_REQUIRE="force", APG_ASK_SOCKET=name,
                   APG_ASK_OWNER=str(os.getpid()))

    def answer(self, pid):
        with self.listener.accept()[0] as conn:
            self.check_parent(conn, pid)
            conn.sendall(self.password.encode() + b"\n")
        self.listener.close()


if __name__ == "__main__":
    # OpenSSH provides the prompt as argv[1]. Never answer other questions.
    try:
        if (len(sys.argv) != 2 or not sys.argv[1].rstrip().endswith("'s password:")
                or os.getenv("SSH_ASKPASS_PROMPT")):
            sys.exit(1)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(3)
            client.connect("\0" + os.environ["APG_ASK_SOCKET"])
            pid, uid, _ = struct.unpack("3i", client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != os.getuid() or pid != int(os.environ["APG_ASK_OWNER"]):
                sys.exit(1)
            with client.makefile("rb") as stream:
                value = stream.readline(514)
            if not value.endswith(b"\n"):
                sys.exit(1)
            sys.stdout.buffer.write(value)
    except Exception:
        sys.exit(1)
