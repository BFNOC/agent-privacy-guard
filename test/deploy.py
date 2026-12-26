"""Test local activation, incompatible updates and rollback without a network."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

src = Path(__file__).resolve().parents[1]
prior = Path(sys.argv[1]).resolve() if len(sys.argv) == 2 else src
with tempfile.TemporaryDirectory() as temp:
    home = Path(temp)
    root = home / ".local/share/agent-privacy-guard"
    old, new = [root / "releases" / name for name in ("v0.2.3", "local-trial")]
    for app, release in [(old, prior), (new, src)]:
        (app / ".cache").mkdir(parents=True)
        for part in ("privacy", "magpie.lock.json", "deploy", "service.go"):
            shutil.copy2(release / part, app / part)
        pin = json.loads((app / "magpie.lock.json").read_text())["commit"]
        shutil.copy2(release / ".cache" / ("image-" + pin), app / ".cache")
        if (release / ".cache/models").is_dir():
            (app / ".cache/models").symlink_to(release / ".cache/models")
    for file in ("china.go", "test/parity.py"):
        (new / file).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / file, new / file)
    for tree in ("plugins", "adapters"):
        shutil.copytree(src / tree, new / tree)
    current = root / "current"
    current.symlink_to(old)
    for name, action in {"curl": """echo '{"tag_name":"v0.2.4"}'""", "git": "exit 0"}.items():
        cmd = home / name
        cmd.write_text("#!/bin/sh\n" + action + "\n")
        cmd.chmod(0o700)
    env = dict(HOME=temp, LANG="C.UTF-8", PATH=temp+":"+os.environ["PATH"])

    def run(cmd, *args, success=True):
        proc = subprocess.run([cmd, *args], cwd=home, env=env, capture_output=True, timeout=180)
        assert (proc.returncode == 0) == success, (args, proc.stderr[-320:])
        return proc

    try:
        adapter = new / "adapters/agents.py"
        adapter.rename(home / "removed")
        run(new/"deploy", "activate-local", success=False)
        assert current.resolve() == old and not (root/"previous").exists()
        (home/"removed").rename(adapter)
        for _ in range(2):
            run(new/"deploy", "activate-local")
            assert current.resolve() == new and (root/"previous").resolve() == old
        assert b"Keeping current release" in run(current/"deploy", "update").stderr
        assert current.resolve() == new and not list((root/"releases").glob(".staging.*"))
        run(current/"deploy", "rollback")
        assert current.resolve() == old
        print("PASS rejected broken candidate, repeated activation, incompatible update held and rollback")
    finally:
        for app in (new, old):
            run(app/"privacy", "stop")
