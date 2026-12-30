"""Check update boundaries without a network, Docker, or a real repository."""
import json
import subprocess
import tempfile
import os
from pathlib import Path
import runpy

import sys
import unittest
from unittest.mock import patch

tools = runpy.run_path(str(Path(__file__).resolve().parents[1] / "magpie"))
env = tools["main"].__globals__
old = json.loads(tools["LOCK"].read_text())
rev = "a" * 40


class UpdateTests(unittest.TestCase):
    def test_release_tags(self):
        with tempfile.TemporaryDirectory() as d:
            fake = Path(d) / "git"
            fake.write_text('#!/bin/sh\nexit 1\n')
            fake.chmod(0o700)
            cmd = [tools["LOCK"].parent / ".github/next-version.sh"]
            env = dict(os.environ, PATH=d + ":" + os.environ["PATH"])
            p = subprocess.run(cmd, env=env, capture_output=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertFalse(p.stdout)
            fake.write_text('#!/bin/sh\necho "abc refs/tags/v0.2.7"\necho "bad refs/tags/v0.2.88-rc1"\n')
            self.assertEqual(subprocess.check_output(cmd, env=env), b'v0.2.8\n')

    def test_strict_revision(self):
        for value in ("main", "../bad", "0" * 39, "x" * 40):
            with self.assertRaises(ValueError):
                tools["revision"](value)

    def test_source_scope(self):
        up = 'import "github.com/yetone/magpie/internal/%s"\n'
        needed = {
            "internal/pii/guard/guard.go": "package guard\n",
            "internal/ppocr/ocr.go": 'import (\n\t"os"\n\talias "github.com/yetone/magpie/internal/new/direct"\n)\n',
            "internal/redact/redact.go": "// " + up % "comment" + up % "ppocr",
            "internal/new/direct/direct.go": up % "indirect",
            "internal/indirect/indirect.go": up % "redact",
        }
        ignored = {
            "internal/redact/../../outside.go": "",
            "internal/redact/sample_test.go": up % "other",
            "internal/ppocr/testdata/data.go": "",
            "internal/other/other.go": "",
            "internal/comment/comment.go": "",
        }
        tree = {name: text.encode() for name, text in {**needed, **ignored}.items()}
        self.assertEqual(tools["sources"](list(tree), tree.__getitem__),
                         {name: tree[name] for name in needed})
        del tree["internal/indirect/indirect.go"]
        with self.assertRaisesRegex(ValueError, "internal/indirect, imported by internal/new/direct/direct.go"):
            tools["sources"](list(tree), tree.__getitem__)

    def test_reject_notice_or_dictionary_changes(self):
        for new in (dict(old, notices={}), dict(old, files={**old["files"], "internal/redact/zhdict.txt": "changed"})):
            with patch.dict(env, snapshot=lambda *_: (new, {})):
                with self.assertRaises(ValueError):
                    tools["candidate"](old, rev, [])

    def test_unchanged_files_skip_build(self):
        with patch.dict(env, candidate=lambda *_: (dict(old, commit=rev), {}),
                        check_link=lambda *_: None, build=lambda *_: self.fail("unexpected build")), \
                patch.object(sys, "argv", ["magpie", "update", rev]):
            tools["main"]()

    def test_image_requires_local_source(self):
        locks = tools["locks"](tools["ROOT"])
        self.assertIn("SOURCE_LOCK", locks)
        labels = {"io.github.bfnoc.protocol": "APG1"}
        for key, value in locks.items():
            if key != "SOURCE_LOCK":
                labels["io.github.bfnoc." + key.lower().replace("_", "-")] = value
        meta = json.dumps([{"Config": {"Labels": labels}}])
        with patch.object(subprocess, "check_output", return_value=meta), self.assertRaises(ValueError):
            tools["use_image"]("local/agent-privacy-guard:runtime", rev, [])

    def test_failure_preserves_pin(self):
        saved = []
        with patch.dict(env, candidate=lambda *_: (dict(old, commit=rev, files={}), {}),
                        check_link=lambda *_: None, set_pin=saved.append,
                        build=lambda *_: sys.exit(1)), patch.object(sys, "argv", ["magpie", "update", rev]):
            with self.assertRaises(SystemExit):
                tools["main"]()
        self.assertEqual(saved, [])


if __name__ == "__main__":
    unittest.main()
