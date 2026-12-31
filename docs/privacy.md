# Choose what to mask

[Home](../README.md) · [简体中文](privacy.zh-CN.md)

The default profile is `full`. To let an agent see passwords while keeping API key and token masking, try a local preview with synthetic input.

```sh
printf '%s\n' 'DB_PASSWORD=aBx3WUv8!6c4 token=MagicApiKey02767' | ./privacy agent preview --profile full --unmask password
```

**Unmasked values can reach model providers, history and tool arguments in plaintext.**

## Save settings by client

Save preferences in `~/.config/agent-privacy-guard/privacy.json` to keep your usual launch command. This example allows passwords only for Claude, including Agent Hub's `claudedp` shortcut. Codex, other clients, standalone text and image filtering keep the `full` profile.

```json
{
  "profile": "full",
  "clients": {
    "claude": {"mask": {"password": false}}
  }
}
```

In Claude Native, `/privacy` should list `unmasked: password` for this example. To temporarily restore full masking, run `./privacy agent claude --native --profile full`. Start a new session after tightening the settings. In a resumed session, text that was let through before stops the next step, and old tool arguments are still sent as they are.

1. Top-level `profile` and `mask` settings provide defaults.
2. Under `clients`, use a [client name](clients.md) such as `claude` or `codex`. A client-specific `mask` overrides individual defaults. A client-specific `profile` starts fresh from that preset.
3. An explicit `--profile` skips the saved settings. Command-line category switches apply last. Repeat them for different categories. Conflicting switches for the same category fail.

Preview Claude’s settings with `./privacy agent claude --preview` or `claudedp --preview`. The generic `./privacy agent preview` uses only the top-level settings. Keep credentials out of the file and restart clients after edits. Update both ends of a `remote` connection for custom policies.

## Profiles and categories

| Profile | Masked categories | Categories left visible |
|---|---|---|
| `full` | Standard location, personal data and credential detectors | No extra exceptions |
| `personal` | Locations, addresses and personal data | Passwords, API keys, tokens and generic credentials classified as `SECRET` |
| `region` | China, its provinces, cities and districts, and addresses | The same exceptions as `personal`, plus names, schools, IDs, payment details, phone numbers, email and other personal data |

Use `--mask` to protect a category or `--unmask` to allow it with `text`, `image` or `agent`. For example, `--profile region --mask phone` adds phone masking.

| Scope | Categories |
|---|---|
| Location | `region` (China, its provinces, cities and districts, not foreign countries), `address` |
| Personal details | `name`, `school`, `identity`, `bank_card` (including accounts), `phone`, `email`, `other_personal` (birthdays, MAC addresses and serial numbers) |
| Credentials | `password` (including PINs, security codes, passphrases and the password in a `user:password@host` URL), `api_key` (including tokens and generic secrets) |

Settings apply to prompts, supported tool results and history checks. Dictionary entries and independently detected private keys remain protected. Other enabled detectors can mask overlapping values. Allowing a password does not log you into SSH. A token stored in a Git remote URL counts as a password, so `git remote -v` can then expose it.

## Private dictionary

For `text` and `image`, local modes read `~/.config/claude-text-guard/words.txt` if it exists. Use `-w FILE` to choose another file or `--no-words` to skip it. Include full names and aliases. The model alone missed a school name in our synthetic example.

Use a UTF-8 file of at most 256 KiB with **1–4096 entries**, one literal per line. Duplicate entries count toward the limit. Blank lines and lines starting with `#` after trimming are ignored. An empty or comments-only file stops filtering. If you do not need a dictionary, leave the file absent. The standalone Python plugin [counts distinct entries](../plugins/claude-code/README.md#填写个人词表).

Use a regular file outside the workspace, preferably with mode `600`. Agent text mode and Claude Native reject symbolic links. Keep credentials out of the dictionary.

## Chinese privacy rules

The local pack uses Magpie's `ExtraModels` interface. It adds school names, teacher titles, labelled names and Chinese place names to the same span selection as upstream rules. Build tests compare with upstream `Preview` under matching options, ignoring random placeholder suffixes. No gateway is installed.

The [public dataset](../THIRD_PARTY_NOTICES) supplies 3,545 names and aliases after processing. It includes 中国, common province and city names, and many full district and county names. Ambiguous names may require context. The filter treats `大兴` on its own or in `来自大兴` as a district and in `姓名：大兴` as a person. In `我在朝阳中学上学。` it masks only the school name.

The list can miss aliases, spelling variants and recent changes. Place names in code literals can match. Use a case-insensitive private dictionary for important names. `--no-words` disables only that dictionary. Magpie exempts some examples such as `demo@example.test`.

## Text and images

Run these examples from the repository root. Choose a new output path each time.

```sh
./privacy text -w test/terms.txt -i test/prompt.txt
./privacy image -w test/terms.txt --require-all -i test/sample.png -o /tmp/preview.png
./privacy cover -i test/sample.png -o /tmp/layout.png
```

- `text` accepts up to 64 KiB of UTF-8 and writes to stdout or a new file with `-o`. To avoid putting input in shell history, run `./privacy text`, paste text and press Ctrl+D. Terminal scrollback and the clipboard can retain the original.
- `image` uses PP-OCRv6 to black out matching lines and re-encodes an opaque PNG. It checks dictionary terms split across boxes. With phone, ID or bank card masking enabled, six or more unclassified digits can trigger masking too.
- `cover` always blacks out all recognized text boxes. Both image commands accept PNG or JPEG up to 16 MiB, 4096 pixels per side and 8 megapixels total.

With `image --require-all -w FILE`, OCR must find each listed term in a single line after normalization, ignoring case. A missing term stops processing. Repeated occurrences can still be missed.

Keep originals outside the agent’s workspace. Check the copy for small print, faces, QR codes and stamps before sharing it.
