"""Recreate metadata only in the publishing job. No upstream code runs here."""
import hashlib
import json
import os
from pathlib import Path
import runpy

tools = runpy.run_path("magpie")
old = json.loads(Path("magpie.lock.json").read_text())
tools["check_link"](old["commit"])
pin = tools["revision"](os.environ["PIN"])
if old["commit"] != pin:
    models = json.loads(Path("models.lock.json").read_text())
    lock, _, pins = tools["candidate"](old, pin, models)
    tools["set_pin"](lock, pins)
for filename, expected in (("magpie.lock.json", "EXPECTED"), ("models.lock.json", "EXPECTED_MODELS")):
    actual = hashlib.sha256(Path(filename).read_bytes()).hexdigest()
    if actual != os.environ[expected]:
        raise SystemExit("Refusing to release an untested " + filename)
