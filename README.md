# Agent Privacy Guard

[简体中文](README.zh-CN.md) · [Releases](https://github.com/BFNOC/agent-privacy-guard/releases) · [Update workflow](.github/workflows/release.yml) · [Third-party notices](THIRD_PARTY_NOTICES)

Redact text or create a blacked-out copy of a screenshot **before** sharing it with a coding agent. Runs on a Linux CPU. Each filter invocation starts one network-disabled Docker container. No model API key, proxy, or persistent service is required for filtering.

| Synthetic input | Redacted PNG |
|---|---|
| ![Fictional school timetable](test/sample.png) | ![School, campus, teacher, phone and email blacked out](test/masked.png) |

**Review every output.** A missed OCR box, repeated name, face, QR code or unrecognized identifier can survive. Keep originals, private dictionaries and credentials outside the agent's workspace. This tool cannot retract past uploads or intercept every request.

## Try it

Use Linux x86-64, Python 3.10+, Git and a local Docker Engine accessible through `/var/run/docker.sock`. The first build uses the internet to fetch pinned Magpie sources, about 67 MiB of model data, the Go builder image and Go modules. Release archives work without Git metadata. Model files stay out of Git and release assets.

```sh
git clone https://github.com/BFNOC/agent-privacy-guard.git
cd agent-privacy-guard
./magpie build
./privacy text -w test/terms.txt -i test/prompt.txt
./privacy image -w test/terms.txt --require-all -i test/sample.png -o /tmp/preview.png
```

Use a **new** output path. The launcher refuses to overwrite files. To keep sensitive input out of shell history, run `./privacy text`, paste text on stdin, and finish with Ctrl+D. Terminal scrollback and clipboard history may still contain the original.

| Command | Behavior |
|---|---|
| `./privacy text -w /path/to/words.txt` | Apply rules, literal terms and AstrLink Guard. Write UTF-8 text to stdout or a new file with `-o`. |
| `./privacy image -i input.jpg -o review.png` | Detect text with PP-OCRv6, black out matching lines and re-encode as an opaque PNG. |
| `./privacy cover -i input.png -o layout.png` | Black out all **recognized** text boxes. |
| `./claude-preview test/terms.txt < test/prompt.txt` | Run the CPU filter and a second local rules pass. No chat request. |

Use a private UTF-8 word list with one literal per line. Blank lines and comments starting with `#` are skipped. The CLI defaults to `~/.config/claude-text-guard/words.txt` if present. Pass `--no-words` to ignore it. Include full names and aliases. The model alone missed a school name in our synthetic example.

In image mode, `--require-all -w FILE` requires OCR to find **each listed term at least once** after normalization. A missing term stops processing. This cannot prove that every occurrence was covered. Limits are 64 KiB of text, or 16 MiB of PNG/JPEG up to 4096 pixels per side and 8 megapixels total. The launcher sets a 2 CPU and 1536 MiB container limit.

## Prebuilt image

Each release publishes a Linux amd64 runtime without model weights. Use the matching code checkout. The following commands download the runtime, verify matching lock labels, fetch the six pinned model files locally, and enable the image by its local ID.

```sh
image=ghcr.io/bfnoc/agent-privacy-guard:latest
docker pull "$image"
./magpie use-image "$image"
./privacy text -w test/terms.txt -i test/prompt.txt
```

If GitHub Packages requires login, download the matching image archive and checksums from [Releases](https://github.com/BFNOC/agent-privacy-guard/releases/latest). Check the SHA-256 and set `VERSION` to that release's tag including the leading `v`.

```sh
docker load -i agent-privacy-guard-linux-amd64.tar.gz
./magpie use-image "ghcr.io/bfnoc/agent-privacy-guard:$VERSION"
```

The launcher mounts only the six model files read-only. Keep `.cache/models` while using the prebuilt image. Run `./magpie build` to return to a locally built image. Use `./magpie runtime` to build just the weight-free runtime.

## Agent integration

Use reviewed copies with any client. The separate [Claude Code plugin](plugins/claude-code/README.md) can block matching prompts and filter selected text tool results. Its Python rules work without Docker. The plugin does not automatically OCR attachments. `plugins/claude-code/guard.py chat` starts Claude Code and can send filtered text to your configured provider. The CLI's offline guarantee applies to filtering only.

## Build, test and sync

The [Magpie submodule](third_party/magpie) and [lock file](magpie.lock.json) identify the same revision. A normal clone works. To inspect upstream locally, run `git submodule update --init --depth 1`. Builds select specific packages from that Git object or a pinned GitHub archive and check file hashes before rewriting Go internal imports in a temporary directory.

```sh
# Tests also need Pillow installed for python3.
python3 -I test/test_sync.py
python3 -I test/check.py
python3 -I plugins/claude-code/tests/test_guard.py

./magpie check
# Review the comparison, then substitute a full 40-character SHA.
./magpie trial "$SHA"
./magpie update "$SHA"
git diff --cached --submodule=short
```

Trial uses a separate image tag. Update stages the tested lock and Git pointer. If a submodule checkout exists, refresh it with `git submodule update` after reviewing local edits. Model pins, embedded data and license changes require manual review. Use a dedicated clean checkout for updates. Optional loopback tests `./test/claude-check` and `plugins/claude-code/tests/check-offline.sh` need the standalone Linux Claude binary and a cached `python:3.11-slim` image.

## Releases and deployment

GitHub Actions checks the Magpie default branch daily at **19:17 UTC**. Changes to the selected packages trigger a build and synthetic tests. An independent job reconstructs the lock, verifies its digest, updates the pointer and publishes a source archive with SHA-256. Pushes to main also test and release. Pull requests only test. Disable the workflow to pause automatic upstream adoption. Tests cannot establish the safety of every upstream change.

On a trusted Linux machine with Git, curl, Bash, flock, Docker, Python and Pillow, choose an installation mode.

```sh
./deploy update     # install the latest published tag once
./deploy enable     # install and enable the optional systemd user timer
~/.local/share/agent-privacy-guard/current/privacy --help
./deploy disable    # stop automatic updates
./deploy rollback   # switch to the previous tested installation, if available
```

The timer checks at 05:17 local time plus up to 15 minutes of jitter while the user manager is running. It builds and tests a new checkout before switching the current symlink. Keep previous images for rollback. Enabling this feature trusts future releases to execute locally with your user's Docker access. It does not set up a remote server or change any agent login.

## License

[MIT](LICENSE) for original contributions. Independent project derived in part from [yetone/magpie](https://github.com/yetone/magpie). See [third-party notices](THIRD_PARTY_NOTICES) for Magpie, jieba, Go modules and model attribution. Review upstream terms before redistributing a built image.
