"""Regression gate for the full installation, using only synthetic data."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

clients = {"claudedp": "claude", "codexp": "codex", "agyp": "agy",
           "grokp": "grok", "pi-p": "pi", "opencodep": "opencode"}
code = ('const apiKey = process.env.API_KEY; password = os.getenv("APP_PASSWORD"); '
        'const h = `Bearer ${token}`')
ui = "请调整账户、密码、验证码和学校名称输入框。"
private = ("中国", "广东", "深圳", "朝阳区", "星灯市晨风小学", "林老师", "13800000000",
           "qa@training-sample.dev")
raw = "\n".join([code, ui, " / ".join(private), "demo@example.test"])
marker = re.compile(r"\{\{([A-Z0-9_]+)_[a-z2-7]{8}\}\}")


def canonical(value):
    return marker.sub(r"{{\1}}", value)


def verify(release, shortcuts=None):
    launcher = release / "privacy"
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp)
        env = dict(HOME=temp, PATH=os.environ["PATH"], LANG="C.UTF-8", APG_REQUIRE_ENGINE="1")
        link = home / ".local/share/agent-privacy-guard/current"
        link.parent.mkdir(parents=True)
        link.symlink_to(release)
        def run(*args, data=raw):
            return subprocess.check_output(args, env=env, cwd=home, input=data, text=True,
                                           stderr=subprocess.PIPE, timeout=160)
        def event(path, payload):
            return json.loads(run(sys.executable, "-IB", release / path,
                                  *(["hook"] if path.endswith("/guard.py") else []),
                                  data=json.dumps(payload, ensure_ascii=False)))

        expected = canonical(run(launcher, "text", "--no-words"))
        assert code in expected and ui in expected and "demo@example.test" in expected
        assert "{{" in expected and not any(term in expected for term in private)
        for name, client in clients.items():
            cmd = [shortcuts / name] if shortcuts else [launcher, "agent", client]
            assert canonical(run(*cmd, "--preview")) == expected, name
        if shortcuts:
            assert canonical(run(shortcuts / "agent-privacy-guard", "text", "--no-words")) == expected
        mod = "plugins/claude-native/filter.py"
        hook = "plugins/claude-code/guard.py"
        assert canonical(event(mod, {"texts": [raw]})["rows"][0][0]) == expected
        assert event(mod, {"audit": [code]}) == {"allowed": True}
        assert event(mod, {"audit": ["深圳"]}) == {"allowed": False}
        assert event(hook, {"hook_event_name": "UserPromptSubmit", "prompt": code}) == {}
        assert event(hook, {"hook_event_name": "UserPromptSubmit", "prompt": "深圳"})["decision"] == "block"
        result = event(hook, {"hook_event_name": "PostToolUse", "tool_name": "Bash",
                              "tool_response": {"stdout": raw, "stderr": ""}})
        assert canonical(result["hookSpecificOutput"]["updatedToolOutput"]["stdout"]) == expected
        print("PASS six previews, Claude Mod, hook and tool result agree with local Magpie + CN rules")
        words = home / ".config/claude-text-guard/words.txt"
        words.parent.mkdir(parents=True)
        words.write_text("SyntheticTerm\n")
        for name, client in clients.items():
            cmd = [shortcuts / name] if shortcuts else [launcher, "agent", client]
            value = run(*cmd, "--preview", data="syntheticterm " + code)
            assert canonical(value) == "{{TERM}} " + code, name
        print("PASS six previews with private dictionary, code preserved")


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run without optimization")
    release = Path(sys.argv[1]).absolute() if len(sys.argv) > 1 else Path(__file__).resolve().parents[1]
    verify(release, Path(sys.argv[2]).absolute() if len(sys.argv) > 2 else None)
