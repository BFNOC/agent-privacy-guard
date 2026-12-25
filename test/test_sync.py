"""Check update boundaries without a network, Docker, or a real repository."""
import json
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
    def test_strict_revision(self):
        for value in ("main", "../bad", "0" * 39, "x" * 40):
            with self.assertRaises(ValueError):
                tools["revision"](value)

    def test_source_scope(self):
        for path in ("internal/redact/../../outside.go", "internal/other/other.go",
                     "internal/redact/sample_test.go", "internal/ppocr/testdata/data.go"):
            self.assertFalse(tools["selected"](path))
        self.assertTrue(tools["selected"]("internal/redact/redact.go"))

    def test_reject_notice_or_dictionary_changes(self):
        for new in (dict(old, notices={}), dict(old, files={**old["files"], "internal/redact/zhdict.txt": "changed"})):
            with patch.dict(env, snapshot=lambda *_: (new, {})):
                with self.assertRaises(ValueError):
                    tools["candidate"](old, rev, [])

    def test_failure_preserves_pin(self):
        saved = []
        with patch.dict(env, candidate=lambda *_: (dict(old, commit=rev), {}),
                        check_link=lambda *_: None, set_pin=saved.append,
                        build=lambda *_: sys.exit(1)), patch.object(sys, "argv", ["magpie", "update", rev]):
            with self.assertRaises(SystemExit):
                tools["main"]()
        self.assertEqual(saved, [])


if __name__ == "__main__":
    unittest.main()
