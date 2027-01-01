"""Check update boundaries without a network, Docker, or a real repository."""
import io
import json
import subprocess
import tempfile
import os
from pathlib import Path
import runpy

import sys
import unittest
from unittest.mock import patch
from zipfile import ZipFile

tools = runpy.run_path(str(Path(__file__).resolve().parents[1] / "magpie"))
env = tools["main"].__globals__
old = json.loads(tools["LOCK"].read_text())
models = json.loads(tools["MODEL_LOCK"].read_text())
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

    def test_coreml_helper_is_stubbed_only_as_reviewed(self):
        name = tools["COREML"]
        helper = b'package guard\nimport "github.com/yetone/magpie/internal/proc"\n'
        tree = {name: helper, "internal/pii/guard/guard.go": b"package guard\n", "internal/ppocr/ocr.go": b"",
                "internal/redact/redact.go": b"", "internal/proc/proc.go": b"package proc\n"}
        with patch.dict(env, COREML_SHA=tools["sha"](helper)):
            files = tools["sources"](list(tree), tree.__getitem__)
        self.assertEqual(files[name], tools["COREML_STUB"])
        self.assertNotIn("internal/proc/proc.go", files)
        with self.assertRaisesRegex(ValueError, name + ".*" + tools["sha"](helper)):
            tools["sources"](list(tree), tree.__getitem__)

    def test_notice_and_dictionary_changes(self):
        notices = dict(old["notices"], THIRD_PARTY_NOTICES="0" * 64)
        files = {**old["files"], "internal/redact/zhdict.txt": "1" * 64}
        new = dict(old, commit=rev, notices=notices, files=files)
        with patch.dict(env, snapshot=lambda *_: (new, {}, models)), patch("sys.stdout", new=io.StringIO()) as log:
            lock, _, _ = tools["candidate"](old, rev, models)
        self.assertEqual(lock, new)
        self.assertIn("THIRD_PARTY_NOTICES", log.getvalue())
        self.assertIn("zhdict.txt", log.getvalue())
        for invalid in ({}, dict(notices, NOTICE="extra")):
            with patch.dict(env, snapshot=lambda *_: (dict(new, notices=invalid), {}, models)):
                with self.assertRaisesRegex(ValueError, "notice layout"):
                    tools["candidate"](old, rev, models)

    def test_license_may_change_only_its_years(self):
        bundled = (tools["ROOT"] / "licenses/Magpie-MIT.txt").read_bytes()
        line = b"Copyright (c) 2026 yetone"
        self.assertIn(line, bundled)

        def check(license):
            data = io.BytesIO()
            with ZipFile(data, "w") as z:
                z.comment = rev.encode()
                for name, text in (("LICENSE", license), ("THIRD_PARTY_NOTICES", b"notice")):
                    z.writestr("magpie-" + rev + "/" + name, text)
            # Without the embedded files, the next check stops an accepted license.
            with patch.dict(env, archive_for=lambda _: data, sources=lambda *_: {}):
                tools["snapshot"](rev, models)

        for years in (b"2026", b"2027", b"2026-2027", b"2025, 2027"):
            with self.subTest(years=years), self.assertRaisesRegex(ValueError, "embedded data"):
                check(bundled.replace(line, b"Copyright (c) " + years + b" yetone"))
        for changed in (bundled.replace(line, b"Copyright (c) 2027 someone"), bundled.replace(b"free of charge", b"for a fee"),
                        bundled.replace(line + b"\n", b"")):
            with self.subTest(changed=changed[:60]), self.assertRaisesRegex(ValueError, "LICENSE differs"):
                check(changed)

    def test_model_revisions_and_layout(self):
        # Both manifest formats are read as literals. Versions may change independently.
        guard = f'''var guardBase = "https://huggingface.co/org/text/resolve/"
var guardRev = "{rev}"
var guardFiles = []pinned{{
    {{"int8/model.onnx", 123, "{'1' * 64}"}},
}}
'''
        ocr = f'''var ocrFiles = []ocrFile{{
    {{"org/ocr", "{'b' * 40}", "inference.yml", "rec.yml", 456, "{'2' * 64}"}},
}}
'''
        base = [dict(repo="org/text", path="int8/model.onnx", file="model.onnx"),
                dict(repo="org/ocr", path="inference.yml", file="rec.yml")]
        current = [dict(m, rev="c" * 40, size=30, sha256="0" * 64) for m in base]
        expected = [dict(base[0], rev=rev, size=123, sha256="1" * 64),
                    dict(base[1], rev="b" * 40, size=456, sha256="2" * 64)]
        parse = tools["model_pins"]
        self.assertEqual(parse(current, guard, ocr), expected)
        self.assertEqual(parse(expected, guard, ocr), expected)
        self.assertEqual(current[0]["size"], 30)
        for invalid_guard, invalid_ocr in (
            (guard.replace("org/text", "other/text"), ocr),
            (guard.replace(rev, "main"), ocr),
            (guard.replace("123", "999999999"), ocr),
            (guard.replace("1" * 64, "bad"), ocr),
            (guard.replace("123", "124"), ocr),
            (guard, ocr.replace("inference.yml", "other.yml")),
            (guard, ocr.replace("rec.yml", "model.onnx")),
            (guard, ocr.replace("2" * 64, "3" * 64)),
            (guard, ocr + ocr), (guard, ""),
        ):
            with self.subTest(guard=invalid_guard, ocr=invalid_ocr), self.assertRaises(ValueError):
                parse(expected, invalid_guard, invalid_ocr)

    def test_trial_weights_isolated_and_verified(self):
        pin = dict(models[0], size=3, sha256=tools["sha"](b"new"))
        with tempfile.TemporaryDirectory() as directory, patch.dict(env, CACHE=Path(directory)):
            stage = Path(directory) / "stage"
            stage.mkdir()
            cached = Path(directory) / "models" / pin["file"]
            cached.parent.mkdir()
            cached.write_bytes(b"old")
            with patch.dict(env, urlopen=lambda *_a, **_kw: io.BytesIO(b"bad")):
                with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                    tools["model_files"]([pin], stage)
            with patch.dict(env, urlopen=lambda *_a, **_kw: io.BytesIO(b"new")):
                tools["model_files"]([pin], stage)
            self.assertEqual((stage / pin["file"]).read_bytes(), b"new")
            self.assertEqual(cached.read_bytes(), b"old")

    def test_notice_only_skips_build(self):
        notices = dict(old["notices"], THIRD_PARTY_NOTICES="0" * 64)
        new = dict(old, commit=rev, notices=notices)
        with patch.dict(env, snapshot=lambda *_: (new, {}, models),
                        check_link=lambda *_: None, build=lambda *_: self.fail("unexpected build")), \
                patch.object(sys, "argv", ["magpie", "update", rev]):
            tools["main"]()

    def test_model_only_change_runs_tests_before_pinning(self):
        pins = [dict(m, rev=rev) for m in models]
        lock = dict(old, commit=rev)
        with tempfile.TemporaryDirectory() as directory:
            cache = Path(directory)
            (cache / ("image-" + rev)).write_text("test")
            for success in (False, True):
                events = []

                def run(cmd, **kwargs):
                    events.append("test")
                    if not success:
                        raise subprocess.CalledProcessError(1, cmd)

                with patch.dict(env, CACHE=cache, check_link=lambda *_: None,
                                candidate=lambda *_: (lock, {}, pins),
                                build=lambda l, f, p, r: events.append(("build", p)),
                                set_pin=lambda l, p: events.append(("pin", l, p))), \
                        patch.object(sys, "argv", ["magpie", "update", rev]), patch.object(subprocess, "run", run):
                    if success:
                        tools["main"]()
                        self.assertEqual(events[0], ("build", pins))
                        self.assertEqual(events[1], "test")
                        self.assertEqual(events[-1], ("pin", lock, pins))
                    else:
                        with self.assertRaises(subprocess.CalledProcessError):
                            tools["main"]()
                        self.assertEqual(events, [("build", pins), "test"])

    def test_pinned_build_rejects_model_drift(self):
        pins = [dict(m, rev=rev) for m in models]
        with patch.dict(env, snapshot=lambda *_: (old, {}, pins), check_link=lambda *_: None,
                        build=lambda *_: self.fail("unexpected build")), \
                patch.object(sys, "argv", ["magpie", "build"]), self.assertRaisesRegex(ValueError, "checksum"):
            tools["main"]()

    def test_runtime_uses_candidate_model_lock(self):
        pins = [dict(m, rev=rev) for m in models]
        data = (json.dumps(pins, indent=2) + "\n").encode()

        def inspect(cmd, cwd, **kwargs):
            self.assertEqual((cwd / "models.lock.json").read_bytes(), data)
            self.assertIn("MODELS_LOCK=" + tools["sha"](data), cmd)
            self.assertIn("SOURCE_LOCK=" + tools["fingerprint"](cwd), cmd)
            self.assertNotEqual(tools["fingerprint"](cwd), tools["fingerprint"]())

        with patch.object(subprocess, "run", inspect):
            tools["build"](dict(old, commit=rev), {"internal/redact/sample.go": b"package redact"}, pins, runtime=True)

    def test_release_checks_both_locks(self):
        root = tools["ROOT"]
        with tempfile.TemporaryDirectory() as directory:
            for name in ("magpie", "magpie.lock.json", "models.lock.json"):
                (Path(directory) / name).write_bytes((root / name).read_bytes())
            release = [sys.executable, "-IB", root / ".github/repin.py"]
            expected = dict(os.environ, PIN=old["commit"],
                            EXPECTED=tools["sha"](tools["LOCK"].read_bytes()),
                            EXPECTED_MODELS=tools["sha"](tools["MODEL_LOCK"].read_bytes()))
            subprocess.run(release, cwd=directory, env=expected, check=True)
            for key in ("EXPECTED", "EXPECTED_MODELS"):
                result = subprocess.run(release, cwd=directory, env={**expected, key: "0" * 64}, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"Refusing to release", result.stderr)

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
        with patch.dict(env, candidate=lambda *_: (dict(old, commit=rev, files={}), {}, models),
                        check_link=lambda *_: None, set_pin=lambda *args: saved.append(args),
                        build=lambda *_: sys.exit(1)), patch.object(sys, "argv", ["magpie", "update", rev]):
            with self.assertRaises(SystemExit):
                tools["main"]()
        self.assertEqual(saved, [])


if __name__ == "__main__":
    unittest.main()
