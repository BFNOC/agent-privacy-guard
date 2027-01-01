#!/usr/bin/env -S python3 -I
"""Local, one-way text filtering. No network connections or transcript files."""
import argparse
import json
import os
import runpy
from pathlib import Path
import re
import signal
import subprocess
import sys
import uuid

ROOT = Path(__file__).resolve().parent
WORDS = Path.home() / ".config/claude-text-guard/words.txt"
# Answer before the 120 second limit in hooks.json. Past it Claude Code uses the unfiltered text.
DEADLINE = 110
MEDIA = {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".heic", ".tif", ".tiff", ".pdf"}
# The school rule is deliberately bounded. Prefer explicit terms for short names.
RULES = (
    # claude-code-redact rules.ts (MIT), see THIRD_PARTY_NOTICES. Also mask test values.
    ("密钥", r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z2-7]{16}\b"),
    ("密钥", r"\bglpat-[A-Za-z0-9_-]{20,128}(?:\.[A-Za-z0-9_-]{2,128}){0,3}(?![\w-])"),
    ("密钥", r"\bxox[abprs]-[0-9]{8,14}-[A-Za-z0-9-]{10,250}(?![\w-])"),
    ("密钥", r"\b(?:sk|rk)_live_[A-Za-z0-9]{16,247}\b"),
    ("密钥", r"\bSG\.[A-Za-z0-9_-]{22}\.[A-Za-z0-9_-]{43}(?![\w-])"),
    ("密钥", r"-----BEGIN (?:[A-Z0-9 ]{0,24})PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]{0,24}PRIVATE KEY-----|\Z)"),
    ("凭据", r"""(?i:(?:(?:api[_-]?key|(?:access[_-]?)?token|password|passwd|secret|密码|令牌)["']?\s*[:=：]\s*|bearer[ \t]+))(?:"(?:\\.|[^"\\\r\n])+"|'(?:\\.|[^'\\\r\n])+'|[^\s,，;；。'"{}【】]+)"""),
    ("密钥", r"(?i:(?:sk-(?:ant-|proj-)?|gh[pousr]_|github_pat_)[a-z0-9_-]{12,})"),
    ("邮箱", r"[A-Za-z0-9_.%+-]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,32}(?![A-Za-z0-9])"),
    ("证件", r"(?<!\d)[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)"),
    ("手机", r"(?<!\d)(?:\+?86[ -]?)?1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)"),
)
NAMES = (
    ("姓名", r"(?:教师姓名|学生姓名|姓名|班主任|任课教师|教师|老师)[ \t]*[：:=][ \t]*[\u3400-\u9fff·]{2,8}"),
    ("学校", r"[\u3400-\u9fffA-Za-z0-9·]{2,36}?(?:高级中学|初级中学|中学校|实验学校|中心小学|中学|小学|幼儿园|学校|教育局)"),
    ("称呼", r"(?:(?!给|和|找|问|请|的|是|向|与|由|叫|让|、)[\u3400-\u9fff]){1,4}老师"),
)
BUILTINS = [(label, re.compile(pattern)) for label, pattern in RULES]
PERSONAL = [(label, re.compile(pattern)) for label, pattern in NAMES]
INTRO = re.compile(r"^(?:请|帮我|麻烦|核对|检查|查一下|导入|处理|把|将|比较|给|和|与|及|发给|通知)+")


def present(path):
    # os.path.lexists() is also false without permission. That must not mean "no dictionary".
    try:
        path.lstat()
    except FileNotFoundError:
        return False
    return True


def terms(path=WORDS):
    try:
        data = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        if path.is_symlink():
            raise
        return []
    words = {line.strip() for line in data.splitlines() if line.strip() and not line.lstrip().startswith("#")}
    if not words or len(words) > 4096:
        raise ValueError("Empty or oversized dictionary")
    return [("私密词", re.compile("|".join(map(re.escape, sorted(words, key=len, reverse=True))), re.I))]


class Masker:
    def __init__(self, path=None):
        self.rules = BUILTINS + terms(path or WORDS) + PERSONAL
        self.cache = {}

    def mask(self, text, *, substitute=None):
        for label, pattern in self.rules:
            def replace(match):
                values = self.cache.setdefault(label, {})
                value = match.group()
                prefix = ""
                if label == "学校":
                    start = INTRO.match(value)
                    if start and start.end() < len(value) - 2:
                        prefix, value = start.group(), value[start.end():]
                if substitute is not None:
                    return prefix + substitute(label, value)
                index = values.setdefault(value, len(values) + 1)
                return f"{prefix}【{label}{index}】"
            text = pattern.sub(replace, text)
        return text


def selected_masker(*, model=True):
    # The Python-only rules belong to the separately distributed standalone
    # plugin. Never fall back to them after a full installation fails.
    base = ROOT.parent.parent
    if not (os.environ.get("APG_REQUIRE_ENGINE") or
            ROOT.parent.name == "plugins" and (base / "magpie.lock.json").is_file()):
        return Masker()
    engine = runpy.run_path(str(base / "privacy"))
    words = engine["read_input"](WORDS, 256 << 10) if present(WORDS) else b""
    if not words and os.environ.get("APG_REQUIRE_WORDS") == "1":
        raise ValueError

    class Local:
        def mask(self, text):
            if not text.strip():
                return text
            return engine["native_rows"]([text], words, model=model)[0][0]
    return Local()


def block(message):
    return {"decision": "block", "reason": message, "hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit", "suppressOriginalPrompt": True}}


def images_masked():
    """True only for the client started with --images, whose Mod masks image results.

    The launcher execs Claude, so its PID is the hook's parent, or the shell's parent.
    A client started inside that session inherits the variable but not the Mod.
    """
    owner = os.environ.get("APG_IMAGES", "").partition(":")[2]
    parent = os.getppid()
    if owner == str(parent):
        return True
    try:
        status = Path(f"/proc/{parent}/status").read_text()
    except OSError:  # no /proc on macOS, keep the image blocked
        return False
    return owner == re.search(r"^PPid:\s*(\d+)$", status, re.M)[1]


def hook(event):
    kind = event["hook_event_name"]
    if kind == "PreToolUse":
        if event.get("tool_name") == "Read":
            path = Path(event["tool_input"]["file_path"]).expanduser().resolve()
            suffix = path.suffix.lower()
            masked = suffix in (".png", ".jpg", ".jpeg") and os.environ.get("APG_IMAGES") and images_masked()
            if (suffix in MEDIA and not masked) or path == WORDS.resolve():
                return {"hookSpecificOutput": {"hookEventName": kind, "permissionDecision": "deny",
                    "permissionDecisionReason": "本地隐私规则禁止直接读取该附件或词表。"}}
        return {}
    # The agent adapter / native Mod already ran inference on the prompt.
    # Check the submitted view using Magpie rules, without a second model call.
    masker = selected_masker(model=kind != "UserPromptSubmit")
    if kind == "UserPromptSubmit":
        if event.get("attachments"):
            return block("已阻止附件。请先在本机处理为脱敏文本。")
        if masker.mask(event["prompt"]) != event["prompt"]:
            return block("检测到敏感文字，已拦截。请改用 guard.py chat 或先用 guard.py preview。")
        return {}
    if kind != "PostToolUse":
        raise ValueError
    return tool_output(event, masker.mask)


def tool_output(event, change):
    name = event["tool_name"]
    result = event["tool_response"]
    if not isinstance(result, dict):
        return {}
    before = dict(result)
    if name == "Read" and isinstance(result.get("file"), dict):
        if result.get("type") != "text":
            return {}
        key = "content"
        result = {**result, "file": dict(result["file"])}
        if not isinstance(result["file"].get(key), str):
            raise ValueError("Invalid Read response")
        result["file"][key] = change(result["file"][key])
    elif name in ("Bash", "Grep"):
        fields = ("stdout", "stderr") if name == "Bash" else ("content",)
        for k in fields:
            if isinstance(result.get(k), str):
                result[k] = change(result[k])
    if before != result:
        return {"hookSpecificOutput": {"hookEventName": "PostToolUse", "updatedToolOutput": result}}
    return {}


def withheld(error):
    # Fixed wording only, because the model can read it.
    if isinstance(error, TimeoutError):
        return "[本地隐私检查超时，内容已扣下。请缩小范围后重试。]"
    return "[本地隐私检查失败，内容已扣下。请检查过滤服务、词表和脱敏设置，内容超过 64 KiB 时请缩小范围。]"


def failed(event, error):
    # Claude Code goes on with the original after a failed hook, so replace or block all text
    # that a successful check would scan. Other result types pass either way.
    try:
        if event["hook_event_name"] == "UserPromptSubmit":
            return block(withheld(error))
        if event["hook_event_name"] == "PostToolUse":
            return tool_output(event, lambda text: withheld(error) if text else text)
    except Exception:
        pass
    return {"continue": False, "stopReason": "本地隐私检查异常，已请求终止。"}


def expired(*_):
    raise TimeoutError


def chat():
    # Only sanitized text reaches Claude Code's stdin. Never put user input in argv.
    session = str(uuid.uuid4())
    resume = False
    tty = sys.stdin.isatty()
    masker = selected_masker()
    if tty:
        print("本地文本过滤已启动。每行发送一轮，/exit 退出。", file=sys.stderr)
    while True:
        if tty:
            try:
                text = input("你 > ")
            except EOFError:
                return 0
        else:
            text = sys.stdin.read()
        if tty and not text.strip():
            continue
        if not text.strip() or text.strip() == "/exit":
            return 0
        safe = masker.mask(text)
        if safe != text:
            print("已在本机替换命中的敏感文字。", file=sys.stderr)
        cmd = ["claude", "--plugin-dir", str(ROOT), "-p",
               "--resume" if resume else "--session-id", session]
        code = subprocess.run(cmd, input=safe, encoding="utf-8").returncode
        if code or not tty:
            return code
        resume = True


def main():
    parser = argparse.ArgumentParser(description="本机文本脱敏。preview 离线预览，chat 启动 Claude Code 文字对话。")
    parser.add_argument("mode", choices=["preview", "chat", "hook"])
    mode = parser.parse_args().mode
    event = {}
    try:
        if mode == "hook":
            signal.signal(signal.SIGALRM, expired)
            signal.alarm(DEADLINE)
            event = json.load(sys.stdin)
            answer = hook(event)
            signal.alarm(0)
            print(json.dumps(answer, ensure_ascii=False))
        elif mode == "preview":
            sys.stdout.write(selected_masker().mask(sys.stdin.read()))
        else:
            return chat()
    except KeyboardInterrupt:
        return 130
    except (Exception, SystemExit) as error:
        if mode == "hook":
            signal.alarm(0)
            print(json.dumps(failed(event, error), ensure_ascii=False))
        else:
            print("本地过滤或启动失败，已停止。请检查词表、Python 和 Claude Code。", file=sys.stderr)
        return 1 if mode != "hook" else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
