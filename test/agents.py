"""Exercise the real offline filter with disposable CLI stand-ins and a fresh HOME."""
import base64
import io
import json
import os
from pathlib import Path
import pty
import random
import re
import runpy
import shutil
import subprocess
import sys
import tempfile
from unittest.mock import Mock, patch

from PIL import Image
from PIL.PngImagePlugin import PngInfo

# A client session that runs this suite exports its own masking settings.
for name in ("APG_UNMASK", "APG_REQUIRE_ENGINE", "APG_REQUIRE_WORDS", "APG_IMAGES", "APG_IMAGES_PID"):
    os.environ.pop(name, None)

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(sys.argv[1]).resolve().parent if len(sys.argv) > 1 else ROOT
clients = ("claude", "codex", "pi", "opencode", "grok", "agy")
sample = "demo_42 测试词甲 user@training-sample.dev".encode()


def check_native_labels(native, home, words):
    # This particular generated suffix was classified as a secret in a short
    # prompt. Force it deterministically without changing the production RNG.
    words.write_text("青柠松塔\n青柠\n南风星湾\n")
    nonce = "ajbalid3vsd2r7mz"
    tag = "{{TEMP_" + nonce + "}}"
    with patch.dict(os.environ, HOME=str(home)):
        helper = runpy.run_path(str(native / "filter.py"))
        def scan(text):
            return helper["handle"]({"texts": [text]})["rows"][0]

        with patch("secrets.token_bytes", return_value=base64.b32decode(nonce.upper())):
            assert scan("echo-apg 青柠松塔") == ["echo-apg " + tag, [[tag, 9, 4]]]
            assert scan("我是青柠松塔")[0] == "我是" + tag
            # Force a collision. The existing tag cannot acquire a private value.
            content, spans = scan(tag + " 青柠")
            assert not spans and "青柠" not in content and "{{TERM_" in content

        # An unexpected bug must not be reported as an engine failure.
        with patch.dict(helper["engine"], {"native_rows": Mock(side_effect=KeyError)}):
            try:
                scan("x")
            except KeyError:
                pass
            else:
                raise AssertionError("accepted a failed scan")
        raw = "\ue000 {{TEMP_abcdefghijklmnop}} 🚲 青柠松塔 青柠松塔 user@training-sample.dev"
        engine = helper["engine"]
        with patch.dict(engine, {"native_rows": Mock(
                wraps=engine["native_rows"])}):
            text, spans = scan(raw)
            engine["native_rows"].assert_called_once()
            assert engine["native_rows"].call_args.args[0] == [raw]
        [(generated, start, length)] = spans
        assert raw[start:start+length] == "青柠松塔" and generated not in raw
        assert text.startswith("\ue000 ") and text.count(generated) == 2 and "{{EMAIL_" in text
        assert "青柠" not in text and "user@training-sample" not in text
        issue = helper["issue_labels"]
        marker = "{{TERM_abcdefgh}}"
        hit = dict(Tag=marker, Start=0, Length=2)
        for original, result, hits in (("青柠", marker + marker, [hit]),
                                       ("青柠" + marker, marker, [hit]),
                                       ("青柠松塔", marker*2, [hit, dict(hit, Start=2)])):
            try:
                issue(original, result, hits, {"青柠", "松塔"})
            except ValueError:
                continue
            raise AssertionError("accepted forged labels")
        assert issue("青柠", "withheld", None, {"青柠"}) == ["withheld", []]
    print("PASS native generated labels survive a secret-like suffix, raw lookalikes scanned")


os.umask(0o077)
with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp)
    app = home / "app"
    app.mkdir()
    for name in ("privacy", "magpie.lock.json"):
        shutil.copy2(BUILD / name, app / name)
    shutil.copy2(ROOT / "claude-preview", app / "claude-preview")
    rev = json.loads((app / "magpie.lock.json").read_text())["commit"]
    (app / ".cache").mkdir()
    shutil.copy2(BUILD / ".cache" / ("image-" + rev), app / ".cache")
    if (BUILD / ".cache/models").is_dir():
        (app / ".cache/models").symlink_to(BUILD / ".cache/models")
    for path in ("adapters", "plugins/claude-code", "plugins/claude-native"):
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
if client == "claude" and flags == ["--version"]:
    print(os.getenv("TEST_VERSION", "2.1.354"))
    sys.exit(0)
if client == "claude" and flags[:2] == ["plugin", "validate"]:
    assert Path(flags[2], ".claude-plugin/plugin.json").is_file()
    sys.exit(1 if os.getenv("INVALID_MOD") else 0)
Path("called").write_text(client)
if client == "claude" and flags.count("--plugin-dir") == 2:
    assert Path(flags[-1], "hooks/register.js").is_file()
    assert os.environ["APG_REQUIRE_WORDS"] == "1"
    assert "APG_PREPARED_SHA256" not in os.environ
    assert ("APG_TASK_BROKER" in os.environ) == ("EXPECT_SSH" in os.environ)
    mode = os.environ.get("EXPECT_IMAGES")
    assert os.environ.get("APG_IMAGES") == (mode and f"{mode}:{os.getpid()}") and "APG_IMAGES_PID" not in os.environ
    if "EXPECT_SSH" in os.environ:
        import subprocess
        def call(body):
            return json.loads(subprocess.check_output([sys.executable, "-IB", Path(flags[-1]) / "tasks.py", "call"],
                                                      input=json.dumps(body).encode()))
        opened = call({"open": True})
        assert opened["ssh"] and not opened["tasks"]
        assert call({"key": opened["key"], "close": True})["closed"]
    print("native")
    sys.exit(0)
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
    import hashlib
    assert Path(os.environ["APG_PREVIEW"]).is_file()
    assert os.environ["APG_PREPARED_SHA256"] == hashlib.sha256(data.encode()).hexdigest()
if client == "codex":
    assert flags == ["exec","--ephemeral","-"]
assert all(x not in str(flags) for x in ("demo_42","测试词甲","user@training-sample"))
assert "测试词甲" not in data and "user@training-sample" not in data and "demo_42" in data
assert "{{EMAIL_" in data and "{{TERM_" in data
print("internal@training-sample.dev", file=sys.stderr)
if os.environ.get("FAIL"):
    print("do not echo this")
    sys.exit(7)
answer = "response_42 answer@training-sample.dev"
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
        assert b"@training-sample.dev" not in proc.stdout + proc.stderr
        if not ok:
            assert not proc.stdout and b"do not echo" not in proc.stderr
        return proc.stdout

    try:
        # Exercise the actual launcher in a terminal, where the SSH broker
        # used to start even without the user requesting it.
        master, slave = pty.openpty()
        try:
            for extra in ([], ["--ssh-task"], ["--images"], ["--images", "ask"], ["--images", "auto"]):
                # An inherited APG_IMAGES must not enable the feature.
                env = dict(os.environ, HOME=str(home), PATH=f"{home}:" + os.environ["PATH"], APG_IMAGES="auto:1", APG_IMAGES_PID="1")
                if extra == ["--ssh-task"]:
                    env["EXPECT_SSH"] = "1"
                elif extra:
                    env["EXPECT_IMAGES"] = extra[1] if len(extra) > 1 else "ask"
                proc = subprocess.run([app / "privacy", "agent", "claude", "--native", *extra], cwd=home,
                                      env=env, stdin=slave, stdout=slave, stderr=slave, timeout=50)
                assert proc.returncode == 0 and called.read_text() == "claude"
                called.unlink()
        finally:
            os.close(slave)
            os.close(master)
        run("claude", "--ssh-task", ok=False)
        run("claude", "--native", "--ssh-task", ok=False)
        run("pi", "--native", "--ssh-task", ok=False)
        for args in (("claude", "--images"), ("claude", "--native", "--images"), ("pi", "--native", "--images"),
                     ("claude", "--native", "--images", "always")):
            run(*args, ok=False)
        print("PASS SSH broker and image masking require explicit opt-in and a Claude Native terminal")

        fixture = "demo_42 测试词甲 深圳 姓名：林示例 密码123456 token=MagicApiKey02767".encode()
        for name in clients:
            masked = run(name, "--preview", "--profile", "personal", "--mask", "api_key", data=fixture).decode()
            assert "密码123456" in masked and not any(s in masked for s in ("测试词甲", "深圳", "林示例", "MagicApiKey"))
        config = home / ".config/agent-privacy-guard/privacy.json"
        config.parent.mkdir(parents=True)
        config.write_text('{"profile":"region","mask":{"api_key":true}}')
        masked = run("preview", data=fixture).decode()
        assert "密码123456" in masked and "林示例" in masked and "MagicApiKey" not in masked
        assert "深圳" not in masked and "测试词甲" not in masked
        assert "123456" not in run("preview", "--mask", "password", data=fixture).decode()
        assert "林示例" not in run("preview", "--profile", "full", data=fixture).decode()
        config.write_text('{"clients":{"claude":{"mask":{"password":false}}}}')
        for name in clients:
            masked = run(name, "--preview", data=fixture, APG_UNMASK="password").decode()
            assert ("密码123456" in masked) == (name == "claude")
            assert not any(s in masked for s in ("深圳", "林示例", "MagicApiKey", "测试词甲"))
        assert b"123456" not in run("preview", data=fixture)
        # An agent can run the standalone command inside a client that lets passwords through.
        base_env = {"PATH": os.environ["PATH"], "HOME": str(home)}
        assert b"123456" not in subprocess.check_output([app / "privacy", "text"], input=fixture, timeout=75,
                                                        env={**base_env, "APG_UNMASK": "password"})
        # Without the launcher, the Claude hook still follows the saved Claude settings.
        event = {"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_response": {"stdout": fixture.decode()}}
        answer = subprocess.check_output([sys.executable, "-I", app / "plugins/claude-code/guard.py", "hook"],
                                         input=json.dumps(event).encode(), env=base_env, timeout=75).decode()
        assert "密码123456" in answer and "MagicApiKey" not in answer and "测试词甲" not in answer
        assert b"123456" not in run("claude", "--preview", "--mask", "password", data=fixture)
        assert b"123456" not in run("claude", "--preview", "--profile", "full", data=fixture)
        config.write_text('{"profile":"personal","clients":{"claude":{"mask":{"api_key":true}},'
                          '"codex":{"profile":"full"}}}')
        masked = run("claude", "--preview", data=fixture)
        assert b"123456" in masked and b"MagicApiKey" not in masked
        assert b"123456" not in run("codex", "--preview", data=fixture)
        assert b"MagicApiKey" in run("preview", data=fixture)
        print("PASS client-specific defaults, inheritance, CLI precedence and client isolation")
        for invalid in ('{"profile":"custom"}', '{"mask":{"password":"false"}}', '{"mask":{"typo":true}}',
                        '{"clients":{"claudedp":{}}}', '{"clients":[]}', '{"clients":{"claude":null}}',
                        '{"clients":{"claude":{"mask":{"password":0}}}}', '{"clients":{"pi":{"clients":{}}}}',
                        '{"mask":{},"mask":{}}', '{"unknown":true}', '[]', 'broken'):
            config.write_text(invalid)
            run("codex", ok=False)
            run("claude", "--native", ok=False)
        config.parent.chmod(0)
        try:
            proc = subprocess.run([app / "privacy", "text"], input=fixture, env=base_env, capture_output=True, timeout=75)
            assert proc.returncode and not proc.stdout and b"privacy.json" in proc.stderr
        finally:
            config.parent.chmod(0o700)
        config.unlink()
        assert b"123456" not in run("preview", data=fixture, APG_UNMASK="password")
        run("preview", "--mask", "password", "--unmask", "password", ok=False)
        run("preview", "--unmask", "unknown", ok=False)
        print("PASS six client policies, dictionary priority, config precedence and invalid settings")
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
        assert b"native" in run("claude", "--native", data=b"", launch=True, APG_PREPARED_SHA256="ignored")
        run("claude", "--native", ok=False, INVALID_MOD="1")
        run("claude", "--native", ok=False, TEST_VERSION="2.1.200")
        settings = home / ".claude/settings.json"
        settings.parent.mkdir()
        for invalid in ('{"disableAllHooks":true}', '{"env":{"APG_UNMASK":"password"}}', '{"env":{"APG_IMAGES":"auto:1"}}',
                        '{"env":{"APG_IMAGES_PID":"1"}}', '{"env":1}'):
            settings.write_text(invalid)
            run("claude", ok=False)
            run("claude", "--native", ok=False)
        settings.unlink()
        native = app / "plugins/claude-native"
        module = native / "hooks/register.js"
        module.rename(home / "paused")
        run("claude", "--native", ok=False)
        (home / "paused").rename(module)
        print("PASS native launch stops on rejected or missing plugin, old CLI and disabled hooks")
        check_native_labels(native, home, words)
        env = dict(os.environ, HOME=str(home))
        def bridge(obj, code=0, **extra):
            proc = subprocess.run([sys.executable, "-IB", native / "filter.py"], env={**env, **extra}, cwd=home,
                                  input=json.dumps(obj).encode(), capture_output=True, timeout=40)
            assert proc.returncode == code, (proc.returncode, code)
            assert not code or proc.stderr == b"Local privacy check failed.\n"
            assert b"training-sample.dev" not in proc.stdout + proc.stderr and b"private-value" not in proc.stdout
            if not code:
                return json.loads(proc.stdout)
            assert not proc.stdout
        words.write_text("测试词甲\n测试词\nabc-portal\n")
        raw = "🚲 测试词甲 和 测试词甲，测试词 ABC-portal user@training-sample.dev password=private-value"
        result = bridge({"texts":[raw]})
        filtered, offsets = result["rows"][0]
        assert len(offsets)==3 and "测试词" not in filtered and "ABC-portal" not in filtered
        assert "{{EMAIL_" in filtered and "{{SECRET_" in filtered
        assert [raw[i:i+n] for tag,i,n in offsets] == ["测试词甲","测试词","ABC-portal"]
        assert filtered.count(offsets[0][0]) == 2
        other = home / "custom words"
        other.write_text("专用词条\n")
        result = subprocess.check_output([app / "claude-preview", other],
                                         input="专用词条".encode(), env=env, cwd=home)
        assert "{{TERM_" in result.decode() and "专用词条" not in result.decode()
        assert not bridge({"mention":str(words)})["allowed"]
        other.write_text("测试词甲")
        assert not bridge({"mention":str(other)})["allowed"]
        other.write_text("plain text")
        assert bridge({"mention":str(other)})["allowed"]
        large = "x"*70000
        assert bridge({"texts":[large],"model":False})["rows"][0][0] == large
        # hooks/register.js maps these exit codes to the reason in the notice.
        bridge({"texts":["a"*65537]}, code=10)
        bridge({"texts":["x"]*129}, code=10)
        bridge({"texts":["x"*(3 << 20)]}, code=10)
        bridge({"texts":["x"],"dictionary":"changed"}, code=11)
        words.rename(home / "removed")
        bridge({"texts":["x"]}, code=12, APG_REQUIRE_WORDS="1")
        for invalid in ("# comments only\n".encode(), "测试词甲".encode("gbk")):
            words.write_bytes(invalid)
            bridge({"texts":["x"]}, code=12)
        (home / "removed").replace(words)
        bridge({"texts":["\0"]}, code=13)
        bridge({"texts":[1]}, code=1)
        # A copy for review is always a new PNG. It says whether anything was masked.
        sample_png = (ROOT / "test/sample.png").read_bytes()
        original = Image.open(io.BytesIO(sample_png)).convert("RGB")
        plain = io.BytesIO()
        info = PngInfo()
        info.add_text("Comment", "{{EMAIL_prfmxlhr}}")
        original.crop((36, 295, 1035, 630)).save(plain, "PNG", pnginfo=info)
        blank = io.BytesIO()
        Image.new("RGB", (180, 100), "white").save(blank, "JPEG")
        copies = []
        for picture, masked in ((sample_png, True), (plain.getvalue(), False), (blank.getvalue(), False)):
            reply = bridge({"image": base64.b64encode(picture).decode()})
            copies.append(Path(reply["path"]))
            assert reply["masked"] is masked and copies[-1].stat().st_mode & 0o777 == 0o600
            before, after = Image.open(io.BytesIO(picture)).convert("RGB"), Image.open(copies[-1])
            assert after.format == "PNG" and not after.info and after.size == before.size
            assert (after.convert("RGB").tobytes() == before.tobytes()) is not masked
        boxes = json.loads((ROOT / "test/rects.json").read_text())
        review = Image.open(copies[0]).convert("RGB")
        for field, box in boxes.items():
            if field != "neutral":
                assert review.crop(tuple(box)).getextrema() == ((0, 0),) * 3, field
        for copy in copies:
            copy.unlink()
        # A wrong format or size is not an engine failure.
        for size, kind in (((180, 100), "GIF"), ((16, 16), "PNG"), ((4097, 40), "PNG")):
            wrong = io.BytesIO()
            Image.new("RGB", size, "white").save(wrong, kind)
            bridge({"image": base64.b64encode(wrong.getvalue()).decode()}, code=14)
        bridge({"image": base64.b64encode(b"corrupt").decode()}, code=14)
        bridge({"image": "not base64!"}, code=1)
        bridge({"image": "A" * (7 << 20)}, code=10)
        bridge({"image": base64.b64encode(sample_png).decode(), "dictionary": "changed"}, code=11)
        ids = ["".join(random.choices("bcdfghjkmnpqrstvwxz", k=8)) for _ in range(200)]
        assert bridge({"audit": ["before answering: " + name + ", " + name + "]" for name in ids]})["allowed"]
        # An id that contains a dictionary entry would stop every later step.
        short = {a + b for a in "bcd" for b in "bcdfghjkmnpqrstvwxz"}
        image_name = runpy.run_path(str(module.parents[1] / "filter.py"))["image_name"]
        assert not any(w in name for name in [image_name(short) for _ in range(200)] for w in short)
        print("PASS image copies for review, masked and unmasked, metadata removed, invalid input refused")
        # A notice stays in the history. If the rules flagged it, every later step would stop.
        notices = re.findall(r'^  \w+: "(.+)",$', module.read_text(), re.M)
        assert notices and bridge({"audit":["[Local privacy check failed. Content withheld. Reason: " + text + ".]"
                                            for text in notices]})["allowed"]
        print("PASS native dictionary offsets, overlap, one-way credentials and limit checks")
        words.write_text("temp\n邮箱\n")
        text, spans = bridge({"texts":["TEMP user@training-sample.dev"]})["rows"][0]
        assert not spans and "TEMP" not in text and "邮箱" not in text
        words.write_text("测试词甲\n")
        adjacent = "{{TEMP_abcdefghijklmnop}}测试词甲"
        protected, spans = bridge({"texts":[adjacent]})["rows"][0]
        assert "测试词甲" not in protected and len(spans) == 1
        assert not bridge({"audit": ["测试词甲"]})["allowed"]
        assert bridge({"audit": [protected]})["allowed"]
        reminder = "<system-reminder>\nAttribution for git commits\n<noreply@anthropic.com>"
        assert bridge({"audit":[reminder]})["allowed"]
        for private in ("测试词甲", "user@training-sample.dev"):
            assert not bridge({"audit":[reminder+" "+private]})["allowed"]
        run("claude", "--native", "--append-system-prompt", "private", ok=False)
        # Without access to its folder the dictionary looks missing. That must stop every entry point.
        def refused(*command, data):
            return subprocess.run(command, env=env, cwd=home, input=data, capture_output=True, timeout=40)
        prompt = json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": "测试词甲"}).encode()
        words.parent.chmod(0)
        try:
            bridge({"texts":["测试词甲"]}, code=12)
            assert b'"decision": "block"' in refused(sys.executable, "-I", app / "plugins/claude-code/guard.py", "hook", data=prompt).stdout
            assert refused(app / "privacy", "text", data="测试词甲".encode()).returncode
            run("claude", ok=False)
            run("claude", "--native", ok=False)
        finally:
            words.parent.chmod(0o700)
        words.unlink()
        words.symlink_to(home / "missing")
        run("claude", ok=False)
        words.unlink()
        (app / ".cache" / ("image-" + rev)).rename(app / "missing-image")
        try:
            run("codex", ok=False)
            run("claude", "--native", ok=False)
            bridge({"texts":["x"]}, code=13)
        finally:
            (app / "missing-image").rename(app / ".cache" / ("image-" + rev))
        print("PASS broken dictionary and missing filter prevent dispatch")
    finally:
        subprocess.run([app / "privacy", "stop"], check=True, stdout=subprocess.DEVNULL)
