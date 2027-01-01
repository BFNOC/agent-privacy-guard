#!/usr/bin/env -S python3 -IB
"""Local Claude Mod. Only Magpie decides which spans are sensitive."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "plugins/claude-code"))
import guard

LIMIT = 64 << 10
IMAGE_LIMIT = 4 << 20  # one $.fs.read or $.prompt.media call
WORD = guard.WORDS
LABEL = re.compile(r"[\w ·-]{1,128}")
TOKEN = re.compile(r"\{\{TEMP_[a-z2-7]{16}\}\}")
TERM = re.compile(r"\{\{TERM_[a-z2-7]{8}\}\}")
engine = runpy.run_path(str(ROOT / "privacy"))
# Exit codes that hooks/register.js turns into fixed text. Any other failure exits with 1.
SIZE, CHANGED, DICTIONARY, ENGINE, FORMAT = 10, 11, 12, 13, 14
# Fixed worker replies with a cause of their own.
CAUSES = {"invalid dictionary": DICTIONARY, "too much recognized text": SIZE, "expected PNG or JPEG": FORMAT,
          "unsupported dimensions": FORMAT, "invalid image": FORMAT}


class Refused(Exception):
    def __init__(self, code):
        self.code = code


def dictionary():
    try:
        if not guard.present(WORD):
            if os.environ.get("APG_REQUIRE_WORDS") == "1":
                raise Refused(DICTIONARY)
            return b""
        data = engine["read_input"](WORD, 256 << 10)
        data.decode("utf-8-sig")
        return data
    except (OSError, UnicodeDecodeError, SystemExit):
        raise Refused(DICTIONARY)


def issue_labels(raw, text, hits, words):
    # Never infer a private value from differences between two strings. Only
    # exact dictionary hits certified by the engine are eligible for display.
    reserved = set(TOKEN.findall(raw)) | set(TOKEN.findall(text))
    replacements, spans, origins = {}, [], {}
    last = 0
    for hit in hits or []:
        marker, start, n = hit["Tag"], hit["Start"], hit["Length"]
        if (type(start) is not int or type(n) is not int or start < last or n <= 0
                or start + n > len(raw) or not TERM.fullmatch(marker) or marker in raw):
            raise ValueError
        last = start + n
        value = raw[start:last]
        if marker in origins and origins[marker][0] != value:
            raise ValueError
        origins.setdefault(marker, [value, start, 0])[2] += 1

    occurrences = {}
    for marker in TERM.findall(text):
        occurrences[marker] = occurrences.get(marker, 0) + 1
    for marker, (value, start, count) in origins.items():
        if occurrences.get(marker) != count:
            raise ValueError
        if (value.casefold() not in words or not LABEL.fullmatch(value) or value.isdecimal()
                or len(spans) >= 1024):
            continue
        for _ in range(4):
            nonce = base64.b32encode(secrets.token_bytes(10)).decode().lower()
            tag = "{{TEMP_" + nonce + "}}"
            if tag not in reserved and not any(w in tag.casefold() for w in words):
                reserved.add(tag)
                replacements[marker] = tag
                spans.append([tag, start, len(value)])
                break
    return [TERM.sub(lambda m: replacements.get(m[0], m[0]), text), spans]


def image_name(words):
    # The id stays in the conversation. Letters only, so no rule reads it as a number or an address, and
    # without any dictionary entry, which would stop every later step.
    for _ in range(100):
        name = "".join(secrets.choice("bcdfghjkmnpqrstvwxz") for _ in range(8))
        if not any(word in name for word in words):
            return name
    raise ValueError


def handle(obj):
    data = dictionary()
    disabled = engine["policy"]()
    signature = hashlib.sha256(data).hexdigest() if data else ""
    if obj.get("dictionary", signature) != signature:
        raise Refused(CHANGED)
    words = {s.strip().casefold() for s in data.decode("utf-8-sig").splitlines()
             if s.strip() and not s.lstrip().startswith("#")}

    def ask(name, *args, **options):
        try:
            result = engine[name](*args, **options)
        except (OSError, EOFError, ValueError, subprocess.SubprocessError, SystemExit) as error:
            # Only look the message up. Never pass it on.
            raise Refused(CAUSES.get(str(error), ENGINE))
        if data != dictionary():
            raise Refused(CHANGED)
        return result

    def scan(texts, model):
        if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
            raise ValueError
        return ask("native_rows", texts, data, model=model, disabled=disabled)

    if "image" in obj:
        image, masked = ask("native_image", base64.b64decode(obj["image"], validate=True), data, disabled)
        if len(image) > IMAGE_LIMIT:
            raise Refused(SIZE)
        folder = Path(f"/tmp/apg-{os.getuid()}")
        engine["private_dir"](folder)
        folder /= "masked"
        engine["private_dir"](folder)
        path = folder / (image_name(words) + ".png")
        with path.open("xb") as file:
            file.write(image)
        return {"path": str(path), "masked": masked}
    if "audit" in obj:
        texts = obj["audit"]
        if not isinstance(texts, list):
            raise ValueError
        prefix = "<system-reminder>\nAttribution for git commits"
        texts = [t.replace("<noreply@anthropic.com>", "<>") if t.startswith(prefix) else t for t in texts]
        rows = scan(texts, False)
        return {"allowed": all(row[0] == t for t, row in zip(texts, rows))}
    if "mention" in obj:
        decision = guard.hook({"hook_event_name": "PreToolUse", "tool_name": "Read",
                               "tool_input": {"file_path": obj["mention"]}})
        path = Path(obj["mention"]).expanduser()
        if decision or not path.is_file() or path.is_symlink() or path.stat().st_size > LIMIT:
            return {"allowed": False}
        with path.open("rb") as file:
            raw = file.read(LIMIT + 1).decode()
        return {"allowed": len(raw.encode()) <= LIMIT and scan([raw], True)[0][0] == raw}
    model = obj.get("model", True)
    limit = LIMIT if model else 512 << 10
    texts = obj["texts"]
    if type(model) is not bool or not isinstance(texts, list):
        raise ValueError
    if len(texts) > 128 or sum(len(t.encode()) for t in texts) > limit:
        raise Refused(SIZE)
    results = scan(texts, model)
    rows = [issue_labels(raw, text, hits, words) for raw, (text, hits) in zip(texts, results)]
    return {"dictionary": signature, "rows": rows, "unmasked": disabled}


def main():
    if sys.argv[1:] == ["--check"]:
        print("words" if handle({"texts": ["APG local check"]})["dictionary"] else "rules")
        return
    payload = sys.stdin.buffer.read((6 << 20) + 1)
    if len(payload) > 6 << 20:
        raise Refused(SIZE)
    obj = json.loads(payload)
    if len(payload) > 2 << 20 and "image" not in obj:
        raise Refused(SIZE)
    print(json.dumps(handle(obj), ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (Exception, SystemExit) as error:
        print("Local privacy check failed.", file=sys.stderr)
        sys.exit(error.code if isinstance(error, Refused) else 1)
