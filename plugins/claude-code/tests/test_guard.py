import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import guard

# A client session that runs this suite exports its own masking settings.
for name in ("APG_UNMASK", "APG_REQUIRE_ENGINE", "APG_REQUIRE_WORDS", "APG_IMAGES"):
    os.environ.pop(name, None)


class GuardTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.file = Path(self.directory.name) / "words.txt"
        words = patch.object(guard, "WORDS", self.file)
        words.start()
        self.addCleanup(words.stop)
        # This suite targets the separately installed, standalone plugin.
        root = patch.object(guard, "ROOT", Path(self.directory.name) / "standalone")
        root.start()
        self.addCleanup(root.stop)
        self.masker = guard.Masker(self.file)

    def test_school(self):
        s = "把星灯市晨风小学的课表发给王老师"
        self.assertEqual(self.masker.mask(s), "把【学校1】的课表发给【称呼1】")
        self.assertEqual(self.masker.mask("检查星灯市晨风小学和云桥学校"), "检查【学校1】和【学校2】")
        self.assertEqual(self.masker.mask("教师姓名：虚构甲"), "【姓名1】")

    def test_ordinary(self):
        s = "将排课服务中的 timeout 改为 30s，把失败次数记录到日志里。"
        self.assertEqual(self.masker.mask(s), s)

    def test_patterns(self):
        for value in ("AKIA" + "A"*16, "glpat-" + "Z"*24, "rk_live_" + "0"*20,
                      "xoxb-" + "0"*10 + "-" + "1"*16, "SG." + "Z"*22 + "." + "z"*43,
                      "qa+2@example.test", "+86 138-0000-0000", "99000020000101000X",
                      "sk-" + "ant-" + "a" * 16, 'password="abc 123"', "token=abcd",
                      "Bearer qa-token", "-----BEGIN " + "PRIVATE KEY-----\nfake\n-----END PRIVATE KEY-----"):
            result = self.masker.mask(value)
            self.assertNotIn(value, result)
            self.assertEqual(self.masker.mask(result), result)

    def test_nonempty_dictionary(self):
        self.file.write_text("# no usable terms\n")
        with self.assertRaises(ValueError):
            guard.Masker()

    def test_dictionary(self):
        self.file.write_text("# synthetic\n晨风\n晨风北校区\nFoo.bar\n")
        m = guard.Masker(self.file)
        self.assertEqual(m.mask("晨风北校区 晨风 FOO.BAR FooXbar"), "【私密词1】 【私密词2】 【私密词3】 FooXbar")

    def test_block_without_echo(self):
        raw = "not-real@example.test"
        for prompt, attachments in [(raw, []), ("read this", [{"type": "image"}])]:
            data = guard.hook(dict(hook_event_name="UserPromptSubmit", prompt=prompt, attachments=attachments))
            self.assertEqual(data["decision"], "block")
            self.assertTrue(data["hookSpecificOutput"]["suppressOriginalPrompt"])
            self.assertNotIn(raw, json.dumps(data))

    def test_read_denied(self):
        for path in ["/tmp/demo.PNG", "/tmp/demo.pdf", str(guard.WORDS)]:
            result = guard.hook(dict(hook_event_name="PreToolUse", tool_name="Read", tool_input={"file_path": path}))
            self.assertEqual(result["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_read_images_only_for_the_masking_client(self):
        def denied(path, images):
            with patch.dict(os.environ, APG_IMAGES=images):
                return bool(guard.hook(dict(hook_event_name="PreToolUse", tool_name="Read", tool_input={"file_path": path})))
        status = Path(f"/proc/{os.getppid()}/status").read_text()
        shell = next(line.split()[1] for line in status.splitlines() if line.startswith("PPid:"))
        for owner in (str(os.getppid()), shell):
            self.assertFalse(denied("/tmp/demo.PNG", "ask:" + owner))
            self.assertFalse(denied("/tmp/demo.jpeg", "auto:" + owner))
            for path in ("/tmp/demo.pdf", "/tmp/demo.gif", str(guard.WORDS)):
                self.assertTrue(denied(path, "auto:" + owner))
        # An inherited variable names another process, a hand-written one names none.
        for images in (f"auto:{os.getpid()}", "auto:", "auto", ""):
            self.assertTrue(denied("/tmp/demo.png", images), images)
        with patch.object(Path, "read_text", side_effect=FileNotFoundError):
            self.assertTrue(denied("/tmp/demo.png", "auto:" + shell))

    def test_tools(self):
        raw = "demo@example.test"
        for tool, result in (("Read", {"type":"text","file":{"content":raw,"numLines":1}}),
                             ("Bash", {"stdout":raw, "stderr":raw, "interrupted":False}),
                             ("Grep", {"content":raw, "numFiles":1})):
            filtered = guard.hook(dict(hook_event_name="PostToolUse", tool_name=tool, tool_response=result))
            obj = filtered["hookSpecificOutput"]["updatedToolOutput"]
            self.assertEqual(set(obj), set(result))
            self.assertNotIn(raw, json.dumps(obj))
            self.assertIn("【邮箱1】", str(obj))

    def test_failure_and_timeout_withhold(self):
        raw = "demo@example.test"
        tools = (("Read", {"type":"text","file":{"content":raw,"numLines":1}}),
                 ("Bash", {"stdout":raw, "stderr":raw, "interrupted":False}),
                 ("Grep", {"content":raw, "numFiles":1}))
        events = [dict(hook_event_name="PostToolUse", tool_name=tool, tool_response=result) for tool, result in tools]
        events.append(dict(hook_event_name="UserPromptSubmit", prompt=raw))
        for reason, scan in (("失败", ValueError(raw)), ("超时", lambda **_: time.sleep(5))):
            for event in events:
                out = io.StringIO()
                with patch.object(guard, "selected_masker", side_effect=scan), patch.object(guard, "DEADLINE", 1), \
                        patch("sys.argv", ["guard.py", "hook"]), patch("sys.stdin", io.StringIO(json.dumps(event))), \
                        patch("sys.stdout", out):
                    self.assertEqual(guard.main(), 0)
                self.assertNotIn(raw, out.getvalue())
                self.assertIn("本地隐私检查" + reason, out.getvalue())
                answer = json.loads(out.getvalue())
                if "prompt" in event:
                    self.assertEqual(answer["decision"], "block")
                else:
                    self.assertEqual(set(answer["hookSpecificOutput"]["updatedToolOutput"]), set(event["tool_response"]))

    def test_cli_input_only(self):
        with patch("sys.stdin", io.StringIO("contact user@example.test")), patch("subprocess.run") as run:
            guard.chat()
            self.assertNotIn("user@example.test", repr(run.call_args))
            self.assertEqual(run.call_args.kwargs["input"], "contact 【邮箱1】")

    def test_invalid_rules_stop(self):
        with patch.object(guard, "terms", side_effect=ValueError), patch("subprocess.run") as run:
            with self.assertRaises(ValueError):
                guard.chat()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
