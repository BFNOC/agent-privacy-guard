#!/usr/bin/env -S python3 -IB
"""Local stdin helper for the native Mod. Never return a plaintext lookup table."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "plugins/claude-code"))
import guard

LIMIT = 64 << 10
MAX_WORDS = 256 << 10
WORD = guard.WORDS
# Only plain dictionary labels can be drawn locally. No markup, control
# characters, URLs or arbitrary tool input in the restoration path.
LABEL = re.compile(r"[\w ·-]{1,128}")
TOKEN = re.compile(r"\{\{TEMP_[a-z2-7]{16}\}\}")


def dictionary():
    if WORD.is_symlink():
        raise ValueError
    if not WORD.exists():
        if os.environ.get("APG_REQUIRE_WORDS") == "1":
            raise ValueError
        return ""
    if not WORD.is_file() or not 0 < WORD.stat().st_size <= MAX_WORDS:
        raise ValueError
    data = WORD.read_bytes()
    entries = [s for s in data.decode("utf-8-sig").splitlines() if s.strip() and not s.lstrip().startswith("#")]
    if not 1 <= len(entries) <= 4096:
        raise ValueError
    return hashlib.sha256(data).hexdigest()


def filtered(raw, masker, with_words, model):
    if not raw.strip():
        return [raw, []]
    if chr(0) in raw or len(raw.encode()) > LIMIT:
        raise ValueError
    # Offset pairs reference the original Unicode code points in the Mod.
    # Raw credentials and model-only findings never enter its lookup table.
    spans = {}
    def replace(label, value):
        if label != "私密词" or not LABEL.fullmatch(value) or value.isdecimal():
            return "【" + label + "】"
        if value not in spans:
            if len(spans) >= 1024:
                raise ValueError
            start = raw.index(value)
            nonce = base64.b32encode(secrets.token_bytes(10)).decode().lower()
            spans[value] = ["{{TEMP_" + nonce + "}}", start, len(value)]
        return spans[value][0]

    prepared = masker.mask(raw, substitute=replace)
    opts = ["-w", str(WORD)] if with_words else ["--no-words"]
    text = prepared
    if model:
        proc = subprocess.run([ROOT / "privacy", "text", *opts], input=prepared.encode(),
                              timeout=18, capture_output=True, check=True)
        text = proc.stdout.decode()
    if not text.strip() or len(text.encode()) > LIMIT or masker.mask(text) != text:
        raise ValueError
    present = set(TOKEN.findall(text))
    if any(tag not in present or tag in raw for tag, _, _ in spans.values()):
        raise ValueError
    return [text, list(spans.values())]


def main():
    sample = sys.argv[1:] == ["--check"]
    obj = {"texts": ["APG local check"]} if sample else json.loads(sys.stdin.buffer.read((512 << 10) + 1))
    texts = obj["texts"]
    if not isinstance(texts, list) or len(texts) > 64 or sum(len(t.encode()) for t in texts) > LIMIT:
        raise ValueError
    signature = dictionary()
    if obj.get("dictionary", signature) != signature:
        raise ValueError
    masker = guard.Masker()
    rows = [filtered(text, masker, bool(signature), obj.get("model", True)) for text in texts]
    if dictionary() != signature:
        raise ValueError
    if sample:
        print("words" if signature else "rules")
    else:
        print(json.dumps({"dictionary": signature, "rows": rows}, ensure_ascii=False))


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except Exception:
        sys.exit("Local privacy check failed.")
