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
    limit = LIMIT if model else 512 << 10
    if chr(0) in raw or len(raw.encode()) > limit:
        raise ValueError
    # Offset pairs reference the original Unicode code points in the Mod.
    # Raw credentials and model-only findings never enter its lookup table.
    spans = {}
    def replace(label, value):
        if label != "私密词" or not LABEL.fullmatch(value) or value.isdecimal():
            marker = "【" + label + "】"
            return marker if masker.mask(marker) == marker else "【…】"
        if value not in spans:
            if len(spans) >= 1024:
                raise ValueError
            start = raw.index(value)
            # Check only labels minted here. Never exempt token-shaped raw input.
            for _ in range(4):
                nonce = base64.b32encode(secrets.token_bytes(10)).decode().lower()
                tag = "{{TEMP_" + nonce + "}}"
                if tag not in raw and masker.mask(tag) == tag:
                    spans[value] = [tag, start, len(value)]
                    break
            else:
                return "【…】"
        return spans[value][0]

    prepared = masker.mask(raw, substitute=replace)
    opts = ["-w", str(WORD)] if with_words else ["--no-words"]
    text = prepared
    if model:
        proc = subprocess.run([ROOT / "privacy", "text", *opts], input=prepared.encode(),
                              timeout=18, capture_output=True, check=True)
        text = proc.stdout.decode()
    if not text.strip() or len(text.encode()) > limit or masker.mask(text) != text:
        raise ValueError
    present = set(TOKEN.findall(text))
    # The model can replace a label with a stricter one-way mask.
    return [text, [entry for entry in spans.values() if entry[0] in present]]


def main():
    sample = sys.argv[1:] == ["--check"]
    obj = {"texts": ["APG local check"]} if sample else json.loads(sys.stdin.buffer.read((2 << 20) + 1))
    if "audit" in obj:
        signature = dictionary()
        texts = obj["audit"]
        if obj.get("dictionary", signature) != signature or not isinstance(texts, list):
            raise ValueError
        masker = guard.Masker()
        # Use the local rules only. Do not re-run inference on old messages.
        def clean(t):
            # The API view can include the original attribution reminder even
            # when the sent rendering was filtered. No blanket reminder skip.
            if t.startswith("<system-reminder>\nAttribution for git commits"):
                t = t.replace("<noreply@anthropic.com>", "<>")
            return masker.mask(t) == t
        allowed = all(isinstance(t, str) and clean(t) for t in texts)
        print(json.dumps({"allowed": allowed and dictionary() == signature}))
        return
    if "mention" in obj:
        decision = guard.hook({"hook_event_name": "PreToolUse", "tool_name": "Read",
                               "tool_input": {"file_path": obj["mention"]}})
        path = Path(obj["mention"]).expanduser()
        allowed = False
        if not decision and path.is_file() and path.stat().st_size <= LIMIT:
            signature = dictionary()
            if obj.get("dictionary", signature) != signature:
                raise ValueError
            # Mentions can be attached before a tool hook runs. Withhold
            # sensitive files and let the user request a filtered Read.
            with path.open("rb") as file:
                raw = file.read(LIMIT + 1).decode()
            allowed = (len(raw.encode()) <= LIMIT and not chr(0) in raw and
                       filtered(raw, guard.Masker(), bool(signature), True)[0] == raw and
                       dictionary() == signature)
        print(json.dumps({"allowed": allowed}))
        return
    limit = LIMIT if obj.get("model", True) else 512 << 10
    texts = obj["texts"]
    if not isinstance(texts, list) or len(texts) > 128 or sum(len(t.encode()) for t in texts) > limit:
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
