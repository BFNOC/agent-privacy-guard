# Agent Privacy Guard

[简体中文](README.zh-CN.md) · [Releases](https://github.com/BFNOC/agent-privacy-guard/releases) · [Update workflow](.github/workflows/release.yml) · [Third-party notices](THIRD_PARTY_NOTICES)

Redact text or create a blacked-out copy of a screenshot **before** sharing it with a coding agent. Runs on a Linux CPU. By default a network-disabled container starts on demand, reuses loaded models and exits after 15 idle minutes. You can also run once, keep the container running or explicitly share a trusted host over SSH. Filtering needs no model API key or proxy.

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
| `./claude-preview test/terms.txt < test/prompt.txt` | Preview agent text mode with a sample dictionary. No client starts. |

### Choose what to mask

The default `full` profile preserves the previous behavior. To let an agent use a password while still masking API keys and tokens, use `--profile full --unmask password`. Try a synthetic preview first.

```sh
printf '%s\n' '我在深圳，密码123456，姓名：林示例' | ./privacy agent preview --profile full --unmask password
./privacy agent claude --native --profile personal
./privacy agent codex --profile region
```

| Profile | Masked categories | Categories left visible |
|---|---|---|
| `full` | Standard location, personal data and credential detectors | No extra exceptions |
| `personal` | Locations, addresses and personal data | Passwords, API keys, tokens and generic credentials classified as `SECRET` |
| `region` | Countries, regions, place names and addresses | The same exceptions as `personal`, plus names, schools, IDs, payment details, phone numbers, email and other personal data |

**Unmasked values can reach model providers, history and tool arguments in plaintext.** The same choices apply to prompts, supported tool results and history checks. They do not log into SSH. Dictionary entries and independently detected private keys still apply. Another enabled detector can mask overlapping text. Detection can miss or misclassify values.

Use repeatable `--mask CATEGORY` or `--unmask CATEGORY` with `text`, `image` or `agent`. Available categories are `region` (including country), `address`, `name`, `school`, `identity`, `bank_card` (including accounts), `phone`, `email`, `other_personal` (birthdays, MAC addresses and serial numbers), `password` and `api_key` (including tokens and generic secrets). Image hits cover entire lines. With phone, ID or bank card masking enabled, an unclassified run of six or more digits can also trigger masking. `cover` always masks all recognized text.

Save preferences in `~/.config/agent-privacy-guard/privacy.json` to keep your usual launch command. This example allows passwords only for Claude, including Agent Hub's `claudedp` shortcut. Codex, other clients, standalone text and image filtering keep the `full` profile.

```json
{
  "profile": "full",
  "clients": {
    "claude": {"mask": {"password": false}}
  }
}
```

Top-level `profile` and `mask` settings apply to all clients. Under `clients`, use a client name such as `claude` or `codex`. A client-specific `mask` overrides individual defaults. A client-specific `profile` starts fresh from that preset. Test Claude's settings with `./privacy agent claude --preview` or `claudedp --preview`. The generic `./privacy agent preview` uses only the top-level settings.

Keep credentials out of this file. An explicit `--profile` replaces the saved configuration. Command-line category switches apply last. Restart clients after changing the file. In Claude Native, `/privacy` lists the exceptions. Use a matching filter image and update both ends of a `remote` connection for custom policies.

### Private dictionary

For `text` and `image`, local modes read `~/.config/claude-text-guard/words.txt` if it exists. Use `-w FILE` to choose another file or `--no-words` to skip it. Include full names and aliases. The model alone missed a school name in our synthetic example.

Use a UTF-8 file of at most 256 KiB with **1–4096 entries**, one literal per line. Duplicate entries count toward the limit. Blank lines and lines starting with `#` after trimming are ignored. An empty or comments-only file stops filtering. If you do not need a dictionary, leave the file absent. The standalone Python plugin [counts distinct entries](plugins/claude-code/README.md#填写个人词表).

### Image checks and limits

In image mode, `--require-all -w FILE` requires OCR to find **each listed term within a single OCR line** after normalization, ignoring case. A missing term stops processing. This cannot prove that every occurrence was covered. Limits are 64 KiB of text, or 16 MiB of PNG/JPEG up to 4096 pixels per side and 8 megapixels total. The launcher sets a 2 CPU and 1536 MiB container limit.

## Four ways to run

Each mode works with `text`, `image` and `cover`. These examples use synthetic input.

| Mode | Example | Lifetime |
|---|---|---|
| `auto` (default) | `./privacy text -i test/prompt.txt -w test/terms.txt` | Starts on demand, exits after 15 idle minutes and wakes on the next request. |
| `once` | `./privacy text --mode once -i test/prompt.txt -w test/terms.txt` | Runs in a separate disposable container, leaving any shared service untouched. |
| `resident` | `./privacy text --mode resident -i test/prompt.txt -w test/terms.txt` | Stays up until stopped, the container exits or the host reboots. |
| `remote` | `./privacy text --mode remote --ssh guard-box -i test/prompt.txt -w test/terms.txt` | Connects several clients to the same trusted host over SSH. |

One local service is shared per user, installation directory and image. Text and OCR models load separately on first use. `start` or `--mode resident` promotes an existing service to resident. Subsequent `auto` requests keep it resident. Use `stop` followed by a regular request to restore idle shutdown. Checking status neither starts the service nor resets its timer. After `stop`, the service accepts no new requests. Let active work finish before reusing a busy container name.

```sh
./privacy start
./privacy status
./privacy stop
./privacy text --idle-timeout 5m --text-workers 2 --image-workers 1 --max-queue 64 -w test/terms.txt -i test/prompt.txt
```

Limits take effect at startup. The defaults allow two concurrent text jobs, one image job and 64 additional waiting requests. A full queue or a wait over 120 seconds fails without returning the original. More parallel OCR jobs can exhaust the container's memory. Stop the service before manually rebuilding or changing images. Managed `deploy` switches retire the previous service and carry resident settings across compatible versions.

Shared containers use a private Unix socket with no TCP listener. Each request supplies its own dictionary and gets fresh text placeholders. The filter keeps no request log. Process memory may retain buffers after use. Choose `once` for stronger separation and run only on trusted hosts and accounts.

### Sharing a host over SSH

1. On a trusted Linux server, run `./deploy update` or `./deploy enable` as described below. The server starts on demand. To keep it running, use `~/.local/share/agent-privacy-guard/current/privacy start` on the server.
2. Clients need only the `privacy` script, Python 3.10+ and OpenSSH. Independently verify and save the host key. Configure an SSH alias such as `guard-box` for noninteractive login. Clients using the same server account share the pool.
3. Use the `remote` example above. **The trusted server receives the original text or image and the entire selected dictionary.** Both `text` and `image` require explicit `-w FILE` or `--no-words`. Remote mode never selects your default dictionary automatically. `cover` skips the dictionary. SSH errors stop processing. Only SSH needs to be reachable. Run service management commands on the host.

## Prebuilt image

Each release publishes a Linux amd64 runtime without model weights. Use the matching code checkout. The following commands download the runtime, verify the protocol, upstream, models and runtime source labels, fetch the six pinned model files locally, and enable the image by its local ID.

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

The launcher mounts the six model files read-only. Keep `.cache/models` while using the prebuilt image. Run `./magpie build` to return to a locally built image. Use `./magpie runtime` to build just the weight-free runtime.

## Agent integration

Start with a local preview from the full checkout. These commands use the same sample dictionary and run without a client or login.

```sh
./privacy agent preview --words test/terms.txt < test/prompt.txt
./claude-preview test/terms.txt < test/prompt.txt
```

Among the `privacy agent` commands, only `preview` accepts `--words`. The `--preview` option on a named client uses the default dictionary. The other commands below launch your installed CLI with its existing login and provider configuration. Only the filtering step runs offline.

```sh
./privacy agent claude --preview < test/prompt.txt
./privacy agent claude
./privacy agent claude --mask-output
./privacy agent claude --native
./privacy agent pi --native
```

Claude Code is the primary integration. In a terminal, send one line per turn and type `/exit` to finish. Piped input is one message. The other adapters accept one message on stdin, ending with Ctrl+D in a terminal. Substitute the name from the table. Use the command from your intended work directory, with an absolute path to `privacy` if necessary. Keep sensitive input out of shell arguments.

| Client | Default text mode | `--native` and selected tool results |
|---|---|---|
| `claude` | Prefilter before Claude Code starts. Resume the same session in interactive text mode | Rewrite typed prompts and restore dictionary labels in the native reply display. Both modes handle some Read, Bash and Grep results |
| `codex` | One ephemeral exec in a trusted project | No native support in this launcher |
| `pi` | Print mode with a temporary extension | Extension rewrites prompts and selected text tool results |
| `opencode` | Standalone run with a temporary plugin, session archived locally | Plugin rewrites prompts and selected text tool results. Requires a compatible 2.x client and unset `OPENCODE_CONFIG_CONTENT` |
| `agy` | One streamed JSON request, final successful response only | No native support in this launcher |
| `grok` | One in-memory prompt file on Linux | No native support in this launcher |

Text mode accepts up to 64 KiB of UTF-8. All six adapters pass raw prompts directly to the same local Magpie detector, including AstrLink Guard and the Chinese rule pack. Independent Python credential expressions no longer pre-process or post-process code. Pi and OpenCode reuse only an identical first prefiltered input. Claude rechecks visible history and submissions with rules only. Tool outputs and attachments are separate inputs. Keep credentials out of the dictionary. To keep an SSH password local, use the optional SSH tool below and enter it at the terminal prompt.

### Chinese privacy rules

The local pack uses Magpie's `ExtraModels` interface. It adds school names, teacher titles, labelled names and Chinese place names to the same span selection as upstream rules. Build tests compare with upstream `Preview` under matching options, ignoring random placeholder suffixes. No gateway is installed.

The [public dataset](THIRD_PARTY_NOTICES) supplies 3,545 names and aliases after processing. It includes 中国, common province and city names, and many full district and county names. Ambiguous names may require context. The filter treats `大兴` on its own or in `来自大兴` as a district and in `姓名：大兴` as a person. In `我在朝阳中学上学。` it masks only the school name.

The list can miss aliases, spelling variants and recent changes. Place names in code literals can match. Use a case-insensitive private dictionary for important names. `--no-words` disables only that dictionary. Magpie exempts some examples such as `demo@example.test`.

The OCR path keeps image-specific label checks and handles private terms split across boxes. Use the separate image command and review the result before attaching it.

Use a regular file for the [private dictionary](#private-dictionary). Agent text mode and Claude native mode reject symbolic links. Filter errors stop submission in text mode.

`--mask-output` filters the buffered final reply before printing and accepts up to 64 KiB. It cannot undo earlier provider calls, client logs or tool actions. The client can contact its configured provider, use its own tools and keep local history. No reverse proxy, endpoint override or global hook installation is required.

Native mode skips the outer filter. The raw input can reach local history and other plugins before a hook runs. Extension failures, attachments, tool arguments, project files, metadata and automatic context can escape filtering. Review a sanitized working copy and mask images separately. The [standalone Claude plugin](plugins/claude-code/README.md) also works without Docker using only Python rules.

Earlier local loopback tests used Claude Code 2.1.354, Codex 0.180.0, Pi 1.8.0 and OpenCode 2.6.7. Synthetic signed-in prompts checked text input and displayed replies on agy 1.6.4 and Grok Build 1.0.116. CI runs `python3 -I test/agents.py` with CLI stand-ins and the real offline filter. Recheck after updating your client.

### Claude Code native UI

Create `~/.config/claude-text-guard/words.txt` outside the workspace with mode `600`. Add one name per line, such as the fictional `CitrusTower`. Run `./privacy agent claude --native`, then type `/privacy`. Look for `APG ready · dictionary loaded`. Exit if the command is missing, the check fails or your expected dictionary is absent. Try fictional data first.

For `I am CitrusTower`, the [Claude Code Mod](https://code.claude.com/docs/en/plugins/mods/events#rewrite-or-add-to-a-prompt) submits text like `I am {{TEMP_abcdefghijklmnop}}`. The Mod assigns random labels after the offline scan. The same spelling reuses its label within a session. If a broader redaction covers a name, that occurrence stays masked. When the assistant echoes that alias, the local reply display can show the name. The in-memory mapping is lost on restart, including when resuming history. Tool arguments, file writes and stored messages get no restoration. Replies containing links or markup may retain aliases.

- Startup checks Claude Code (2.1.354 or later), both plugins and the local filter. Without a dictionary only the rules and model apply. If the dictionary becomes unavailable, normal submissions stop. Restart after changes. Model scans are limited to 64 KiB and rule-only context batches to 512 KiB. Each filter call by the Mod can take up to 120 seconds, queueing included. A failure or timeout can block the turn or withhold content. Withheld content and refused prompts [state the reason](plugins/claude-native/README.md#when-content-is-withheld).
- Use plain names in the dictionary. By default, detected credentials and email addresses receive one-way masks. Attachments on the submit event are refused. Selected tool results are filtered and some initial context gets a rules-only pass. `--preview` uses the separate text mode with different placeholders.
- `/clear` discards display aliases. A client attachment disables restoration for the rest of the process. Sensitive command arguments and direct file edits containing placeholders are refused. Shell and external tools can still write literal labels.
- Before each model step, local rules check the visible messages, including resumed history. A detected raw term, visible media, unreadable messages or oversized history can stop the step. Tool arguments, such as Bash commands and Edit content, are not checked. Try `/clear` for a fresh session. The Mod cannot see every field of the final request. Direct CLI additions such as `--append-system-prompt` can bypass it. The launcher refuses this option. See [coverage and limits](plugins/claude-native/README.md).

### Approve SSH tasks in your terminal

The `ssh_task` tool is off by default and independent of both the masking profile and `--tasks`. To use it, verify the server's host key independently and save it in `~/.ssh/known_hosts`. Run `./privacy agent claude --native --ssh-task` in a local terminal. Look for `SSH ready` in `/privacy`. No task profile is needed. Give Claude the full address and keep the password out of chat.

> Use ssh_task as demo on 192.0.2.10 in /srv/app. Check docker compose ps and docker compose logs --tail 5. Propose both commands together.

Claude's own tool permissions apply. In a trusted project, you can choose to remember permission for just this project's `ssh_task`. Check the target, directory and exact commands in the local terminal. Choose `60` to reuse the listed commands for 60 minutes or `1` for the first command only, then enter the password at the hidden prompt. For public-key login choose `k60` or `k1`. Press Enter to decline.

Each call opens a new connection. A new target, directory or command including changed arguments requires approval again. Declining keeps the old approval. Accepting replaces it. Use `/ssh-revoke` to revoke future use. If the broker is busy, SSH stays blocked until revocation succeeds. Retry after the task finishes or exit Claude. After `/clear`, approve SSH again in the same terminal. Restart to re-enable local development tasks. A client attachment or exit closes the broker. Remote programs have the account's access beyond the working directory. Review scripts and deployment changes before approving. See [SSH tasks](plugins/claude-native/README.md#ssh-tasks).

### Run development tests with private environment variables

Create a [local task profile](plugins/claude-native/README.md#local-development-tasks) outside your workspace. From its project root, run `/path/to/privacy agent claude --native --tasks dev`. Check `/privacy` for the task names, then ask Claude to use `run_task` to run `test`. The same tool can run pnpm, Python or Go tasks. The launcher takes declared variables out of Claude's environment and prompts locally for missing values. Ordinary Bash arguments and credential placeholders stay unchanged.

Use only limited development credentials in trusted projects. The task runs current project code on the host, including any edits Claude made. Review changes before approving execution. Project code can read those values, write files and contact the network. Filtering the tool result cannot prevent that.

### Claude Code tests

Run `node test/native.mjs` for event handling. For an offline integration test, install the standalone Linux Claude binary, cache `python:3.11-slim` and run `./test/claude-native`. A loopback server in a network-disabled container checks multi-turn display, an observer hook, `/clear`, resume, file mentions, command arguments, dictionary loss, Write, Read, Bash, Grep and `run_task` using synthetic data. The separate `test/ssh_tasks.py` suite uses a simulated SSH client. These suites do not test a live account or third-party memory plugins.

## Build, test and sync

The [Magpie submodule](third_party/magpie) and [lock file](magpie.lock.json) identify the same revision. A normal clone works. To inspect upstream locally, run `git submodule update --init --depth 1`. Builds select specific packages from that Git object or a pinned GitHub archive and check file hashes before rewriting Go internal imports in a temporary directory.

```sh
# Tests also need Pillow installed for python3.
python3 -I test/test_sync.py
python3 -I test/check.py
python3 -I test/service.py
python3 -I test/agents.py
python3 -I test/tasks.py
python3 -IB test/ssh_tasks.py
python3 -I test/parity.py
python3 -I test/deploy.py
python3 -I plugins/claude-code/tests/test_guard.py

./magpie check
# Set SHA to the full 40-character upstream commit ID.
./magpie trial "$SHA"
./magpie update "$SHA"
git diff --cached --submodule=short
```

When Node.js is available, `./magpie trial`, `./magpie update` and new installations through `./deploy` also run `node test/native.mjs` during testing. Without Node.js they report this test as skipped.

Use a dedicated clean checkout for updates. Trial uses a separate image tag. Update stages the submodule pointer and changed lock files only after the build and tests pass. If you have a submodule checkout, check local edits before refreshing it with `git submodule update`.

Sync logs changes to upstream `THIRD_PARTY_NOTICES` and automatically tests changes to selected code, embedded data and model revisions. For the same model repositories and files, it verifies the new sizes and SHA-256 hashes, then exercises text redaction and OCR with the candidate weights. Incompatible model layouts, a mismatch with the bundled Magpie license, failed integrity checks or failing tests stop the update.

Optional loopback tests `./test/claude-check` and `plugins/claude-code/tests/check-offline.sh` need the standalone Linux Claude binary and a cached `python:3.11-slim` image.

## Releases and deployment

[GitHub Actions](.github/workflows/release.yml) checks the Magpie default branch daily at **19:17 UTC** (03:17 in Singapore). Scheduled and manual checks skip publication when the selected files and model pins are unchanged, including notice-only updates. An upstream tag or release alone does not trigger publication. After the build and synthetic tests pass, an independent job reconstructs both lock files, verifies their digests, updates the pointer and publishes a source archive with SHA-256. Pushes to `main` also test and release, including documentation changes. Pull requests only test. Disable the workflow to pause automatic upstream adoption. Tests cannot establish the safety of every upstream change.

Optional tests include `node test/inputs.mjs` (Node 24) and `python3 -IB test/regions.py` (Noto Sans CJK SC and Pillow). The parity test starts an on-demand worker.

To install a local checkout, place the verified source under `~/.local/share/agent-privacy-guard/releases/local-<commit>`, run `./magpie build` and the tests there, then `./deploy activate-local`. Activation rechecks six previews and the native filter. Automatic updates keep the installed release if the candidate lacks Chinese protection or fails the local regression tests. An incompatible first installation fails. Rollback restores the old updater as well.

On a trusted Linux machine with Git, curl, Bash, flock, Docker, Python and Pillow, choose an installation mode.

```sh
./deploy update     # install the latest published tag once
./deploy enable     # install and enable the optional systemd user timer
~/.local/share/agent-privacy-guard/current/privacy --help
./deploy disable    # stop automatic updates
./deploy rollback   # switch to the previous tested installation, if available
```

The timer checks at 05:17 local time plus up to 15 minutes of jitter while the user manager is running. It builds and tests a new checkout before switching the current symlink. Keep previous images for rollback. If the old service cannot report its status, the switch can proceed without carrying over its worker settings. Enabling this feature trusts future releases to execute locally with your user's Docker access. It does not set up a remote server or change any agent login.

## License

[MIT](LICENSE) for original contributions. Independent project derived in part from [yetone/magpie](https://github.com/yetone/magpie). See [third-party notices](THIRD_PARTY_NOTICES) for Magpie, jieba, Go modules and model attribution. Review upstream terms before redistributing a built image.
