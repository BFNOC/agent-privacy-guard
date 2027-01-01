# Agent Privacy Guard

[简体中文](README.zh-CN.md) · [Download](https://github.com/BFNOC/agent-privacy-guard/releases/latest) · [Install and upgrade](docs/running.md)

Mask place names, personal details and credentials in prompts for Claude Code, Codex and other coding agents. [Magpie](https://github.com/yetone/magpie) runs locally in a container with networking disabled. You can keep your existing model endpoint without running a gateway.

## Try it locally

Use Linux x86-64, Python 3.10+, Git and Docker. The first build needs internet access. The last command previews the filtered prompt locally without a Claude installation or account.

```sh
git clone https://github.com/BFNOC/agent-privacy-guard.git
cd agent-privacy-guard
./magpie build
printf '%s\n' 'Email the report to alex@training-sample.dev.' | ./privacy agent claude --preview --profile full
```

The preview uses a fresh random suffix each time.

```text
Email the report to {{EMAIL_zf66e3xn}}.
```

## Everyday use

| Task | Command |
|---|---|
| Open the Claude Code native UI | `./privacy agent claude --native`, then check `/privacy` |
| Send one prompt to Codex | `./privacy agent codex < test/prompt.txt` |
| Filter a text file locally | `./privacy text -i test/prompt.txt` |
| Redact a screenshot by hand | `./privacy image -i test/sample.png -o review.png` |

The default `full` profile masks detected locations, personal data and credentials. You can [change masking by client](docs/privacy.md), for example to allow passwords only in Claude. **Unmasked values can reach model providers, history and tool arguments in plaintext.**

| Sample timetable | Redacted PNG |
|---|---|
| ![Fictional school timetable](test/sample.png) | ![School, campus, teacher, phone and email blacked out](test/masked.png) |

**Review before sharing.** Native hooks cover selected events. Images and PDFs attached in a client are not masked by default. Claude native mode refuses every attachment. Add `--images` to [mask attached images and images Claude reads, then confirm each copy](plugins/claude-native/README.md#masked-images). Other modes can send the original, so redact screenshots with the command above first. Always check for small print, faces and QR codes.

[Six clients and optional tasks](docs/clients.md) · [Dictionaries and images](docs/privacy.md#private-dictionary) · [Development and tests](docs/development.md) · [MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES)
