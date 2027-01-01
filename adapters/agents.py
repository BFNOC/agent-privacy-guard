#!/usr/bin/env -S python3 -IB
"""Filter prompts locally, then invoke a chosen CLI."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import shutil
import subprocess
import sys
import uuid
from types import SimpleNamespace

HERE = Path(__file__).resolve()
ADAPTERS = HERE.parent
ROOT = ADAPTERS.parent
PLUGIN = ROOT / "plugins/claude-code"
LIMIT = 64 << 10


class Filter:
    def __init__(self, words=None):
        sys.path.insert(0, str(PLUGIN))
        import guard
        self.words = words or guard.WORDS
        if words is not None and not words.is_file():
            raise SystemExit("Dictionary not found.")
        try:
            found = guard.present(self.words)
        except OSError:
            raise SystemExit("Cannot access the private dictionary.")
        if found and (self.words.is_symlink() or not self.words.is_file() or self.words.stat().st_size > 262144):
            raise SystemExit("Invalid private dictionary.")
        # Older Hub launchers clear this between exports. No plaintext, labels
        # or mappings are retained by the adapter.
        self.masker = SimpleNamespace(cache={})
        self.dictionary = ["-w", self.words] if found else ["--no-words"]
        if not found:
            print("No private dictionary. Names and places may be missed.", file=sys.stderr)

    def text(self, text):
        if not text.strip() or chr(0) in text or len(text.encode()) > LIMIT:
            raise SystemExit("Expected non-empty UTF-8 text of at most 64 KiB.")
        # The command ignores an inherited APG_UNMASK, so pass the resolved choices.
        unmask = os.environ.get("APG_UNMASK")
        policy = [] if unmask is None else ["--profile", "full", *("--unmask=" + c for c in unmask.split(",") if c)]
        proc = subprocess.run([ROOT / "privacy", "text", "--mode", "auto", *policy, *self.dictionary],
                              input=text.encode(), capture_output=True, timeout=320)
        if proc.returncode or not proc.stdout.strip():
            raise SystemExit("Local filtering failed. Text withheld.")
        return proc.stdout.decode("utf-8")


def check_settings(env):
    """Claude Code settings must not turn off the hooks or replace the launcher's masking choices."""
    config = Path(env.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    for settings in (config / "settings.json", Path.cwd() / ".claude/settings.json",
                     Path.cwd() / ".claude/settings.local.json"):
        if settings.is_file():
            try:
                config_data = json.loads(settings.read_text(encoding="utf-8-sig"))
                if {"APG_UNMASK", "APG_IMAGES", "APG_IMAGES_PID"} & set(config_data.get("env") or {}):
                    raise SystemExit("Set masking options in privacy.json or the launcher, outside Claude settings.")
                disabled = config_data.get("disableAllHooks")
            except (AttributeError, TypeError, ValueError):
                raise SystemExit("Could not verify hook settings. Check Claude Code's settings.json.")
            if disabled is not None and disabled is not False:
                raise SystemExit("Hooks are disabled. The privacy filter requires active plugins.")


def setup(agent, plugin, preview):
    env = os.environ.copy()
    env.pop("APG_PREPARED_SHA256", None)
    env.pop("APG_TASK_BROKER", None)
    env.pop("APG_IMAGES", None)
    env.pop("APG_IMAGES_PID", None)
    cmd = [agent]
    if agent == "claude":
        for path in ("guard.py", "hooks/hooks.json", ".claude-plugin/plugin.json"):
            if not (plugin / path).is_file():
                raise SystemExit("Claude Code plugin missing.")
        if env.get("CLAUDE_CODE_SIMPLE"):
            raise SystemExit("Simple mode can disable plugins.")
        check_settings(env)
        env["APG_REQUIRE_ENGINE"] = "1"
        cmd += ["--plugin-dir", str(plugin)]
    elif agent in ("pi", "opencode"):
        env["APG_PREVIEW"] = str(preview)
        extension = ADAPTERS / ("pi.ts" if agent == "pi" else "opencode/index.ts")
        if not extension.is_file() or not os.access(preview, os.X_OK):
            raise SystemExit("Missing local extension or preview helper.")
        if agent == "pi":
            cmd += ["-e", str(extension)]
        else:
            if "OPENCODE_CONFIG_CONTENT" in env:
                raise SystemExit("Existing OPENCODE_CONFIG_CONTENT would conflict with the local plugin.")
            env["OPENCODE_CONFIG_CONTENT"] = json.dumps({"plugins": [str(extension.parent)]})
    return cmd, env


def claude_mod(plugin, env):
    """Validate the installed CLI, module registration and local model before opening the TUI."""
    mod = plugin.parent / "claude-native"
    for name in ("filter.py", "hooks/register.js", "hooks/hooks.json", ".claude-plugin/plugin.json"):
        if not (mod / name).is_file():
            raise SystemExit("Incomplete Claude Code Mod. Use text mode.")
    def check(command, timeout=15):
        try:
            return subprocess.run(command, stdin=subprocess.DEVNULL, env=env, timeout=timeout,
                                  capture_output=True, text=True, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            raise SystemExit("Native preflight failed. Check Claude Code, plugin validation, Docker and dictionary.")

    version = re.search(r"(\d+)\.(\d+)\.(\d+)", check(["claude", "--version"]))
    if not version or tuple(map(int, version.groups())) < (2, 1, 354):
        raise SystemExit("Use Claude Code 2.1.354+ or text mode.")
    for target in (plugin, mod):
        check(["claude", "plugin", "validate", str(target)])
    mode = check([sys.executable, "-IB", str(mod / "filter.py"), "--check"], 24).strip()
    if mode not in ("words", "rules"):
        raise SystemExit("Filter preflight failed.")
    if mode == "words":
        env["APG_REQUIRE_WORDS"] = "1"
    else:
        print("No private dictionary. Configure ~/.config/claude-text-guard/words.txt for names.", file=sys.stderr)
    print("Check /privacy in the TUI before entering private text. Only selected events are filtered.", file=sys.stderr)
    return ["--plugin-dir", str(mod)]


def native(agent, plugin=PLUGIN, preview=HERE, tasks=None, ssh=False, images=None):
    if agent not in ("claude", "pi", "opencode"):
        raise SystemExit("Native integration unavailable. Use the default text mode.")
    mod = plugin.parent / "claude-native"
    terminal = agent == "claude" and sys.stdin.isatty() and sys.stdout.isatty() and sys.stderr.isatty()
    helpers = all((mod / f).is_file() for f in ("tasks.py", "ssh_task.py"))
    if tasks is not None and not helpers:
        raise SystemExit("Missing local task helper. Check the Claude Native installation.")
    if ssh and not (terminal and helpers and all(os.access(path, os.X_OK)
                   for path in ("/usr/bin/ssh", "/usr/bin/python3", mod / "ssh_task.py"))):
        raise SystemExit("--ssh-task needs a local terminal, OpenSSH, /usr/bin/python3 and the task helpers.")
    if images and not terminal:
        raise SystemExit("--images needs a local terminal.")
    if tasks is not None or ssh:
        # Remove task credentials before the first client version/validation probe.
        broker = runpy.run_path(str(mod / "tasks.py"))
        profile = (broker["prepare"](tasks) if tasks is not None else
                   {"tasks": {}, "values": {}, "owner": os.getpid()})
        profile["ssh"] = ssh
    cmd, env = setup(agent, plugin, preview)
    if agent == "opencode":
        cmd.append("--standalone")
    if agent == "claude":
        cmd += claude_mod(plugin, env)
        if tasks is not None:
            broker["prompt_values"](profile)
        if tasks is not None or ssh:
            env["APG_TASK_BROKER"] = broker["start"](profile, env)
        if images:
            # exec keeps this PID. The Mod hands it to guard.py as APG_IMAGES_PID once it masks images.
            env["APG_IMAGES"] = f"{images}:{os.getpid()}"
    print("Only selected native events are covered. Local history may keep the original.", file=sys.stderr)
    os.execvpe(cmd[0], cmd, env)


def dispatch(agent, text, plugin=PLUGIN, preview=HERE, session=None, resume=False):
    cmd, env = setup(agent, plugin, preview)
    data = text.encode()
    if agent in ("pi", "opencode"):
        # dispatch receives the filtered prompt. Match it exactly once at
        # the extension boundary. Never trust a marker from a parent shell.
        env["APG_PREPARED_SHA256"] = hashlib.sha256(data).hexdigest()
    if agent == "claude":
        cmd += ["-p"]
        if session:
            cmd += ["--resume" if resume else "--session-id", session]
    elif agent == "codex":
        cmd += ["exec", "--ephemeral", "-"]
    elif agent == "pi":
        cmd += ["--no-session", "-p"]
    elif agent == "opencode":
        cmd += ["run", "--standalone", "--archived"]
    elif agent == "grok":
        # Pass an anonymous in-memory file instead of exposing prompts in argv.
        with os.fdopen(os.memfd_create("prompt"), "w+b") as f:
            f.write(data)
            f.seek(0)
            fd = f.fileno()
            return subprocess.run([*cmd, "--prompt-file", f"/proc/self/fd/{fd}"],
                                  stdin=subprocess.DEVNULL, pass_fds=(fd,), capture_output=True, env=env)
    elif agent == "agy":
        cmd += ["--input-format", "stream-json", "--output-format", "stream-json"]
        data = (json.dumps({"event": "user", "message": {"content": text}}) + "\n").encode()
    else:
        raise SystemExit("Unknown agent.")
    return subprocess.run(cmd, input=data, capture_output=True, env=env)


def reply(agent, result):
    if result.returncode:
        raise SystemExit(f"{agent} failed ({result.returncode}). Check client configuration and login.")
    text = result.stdout.decode("utf-8")
    if agent == "agy":
        events = (json.loads(line) for line in text.splitlines() if line.strip())
        parts = [e["result"]["response"] for e in events if e.get("event") == "result"
                 and e.get("result", {}).get("status") == "SUCCESS"]
        if len(parts) != 1 or not isinstance(parts[0], str):
            raise SystemExit("Missing successful agy response.")
        text = parts[0]
    text = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*\x07)", "", text).strip()
    if not text:
        raise SystemExit("Empty client response.")
    return text


def main():
    engine = runpy.run_path(str(ROOT / "privacy"))
    p = argparse.ArgumentParser(prog="privacy agent", description=__doc__, allow_abbrev=False)
    p.add_argument("client", choices=(*engine["CLIENTS"], "preview"))
    group = p.add_mutually_exclusive_group()
    group.add_argument("--preview", action="store_true", help="local text preview only, no client needed")
    group.add_argument("--native", action="store_true", help="selected hooks only, Claude Code, Pi or OpenCode")
    group.add_argument("--mask-output", action="store_true", help="filter final stdout locally before display")
    p.add_argument("--tasks", metavar="PROFILE", help="enable local named tasks for claude --native")
    p.add_argument("--ssh-task", action="store_true", help="enable the optional SSH tool for claude --native")
    p.add_argument("--images", nargs="?", const="ask", choices=("ask", "auto"),
                   help="mask images for claude --native. ask (default) confirms each copy, auto sends without review")
    p.add_argument("--words", type=Path, help="override the dictionary for local preview")
    engine["policy_options"](p)
    args = p.parse_args()
    if args.words is not None and args.client != "preview":
        p.error("--words is for local preview only")
    client = args.client
    if args.tasks is not None and (client != "claude" or not args.native):
        p.error("--tasks requires claude --native")
    if args.ssh_task and (client != "claude" or not args.native):
        p.error("--ssh-task requires claude --native")
    if args.images and (client != "claude" or not args.native):
        p.error("--images requires claude --native")
    if client == "preview" and (args.native or args.mask_output):
        p.error("preview only reads stdin")
    preview = args.preview or client == "preview"
    if not preview and not shutil.which(client):
        raise SystemExit(f"Install {client} first or use --preview.")
    disabled = engine["policy"](args)
    os.environ["APG_UNMASK"] = disabled
    if disabled:
        print("Masking disabled for " + disabled + ". Plaintext may reach the provider and history.", file=sys.stderr)
    if args.native:
        return native(client, tasks=args.tasks, ssh=args.ssh_task, images=args.images)
    guard = Filter(args.words)
    chat = sys.stdin.isatty() and client == "claude" and not preview
    session = str(uuid.uuid4()) if chat else None
    resume = False
    if chat:
        print("Claude Code. One line per turn. /exit to finish.", file=sys.stderr)
    elif sys.stdin.isatty():
        print("Paste one message and press Ctrl+D.", file=sys.stderr)
    while True:
        if chat:
            print("> ", end="", flush=True, file=sys.stderr)
            raw = sys.stdin.readline()
            if not raw or raw.strip() == "/exit":
                return
            if not raw.strip():
                continue
        else:
            raw = sys.stdin.buffer.read(LIMIT + 1).decode("utf-8")
        safe = guard.text(raw)
        if preview:
            sys.stdout.write(safe)
            return
        answer = reply(client, dispatch(client, safe, session=session, resume=resume))
        print(guard.text(answer) if args.mask_output else answer, flush=True)
        if not chat:
            return
        resume = True


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, ImportError, KeyError, TypeError, AttributeError, subprocess.SubprocessError):
        sys.exit("Unable to prepare text or run the client. Check local dependencies and settings.")
