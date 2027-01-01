# Agent Privacy Guard for Claude Code

Run `./privacy agent claude --native` from the [full project](../../docs/clients.md#claude-code-native-ui) with the local Docker filter and Claude Code 2.1.354 or later. The launcher checks the CLI, both plugins and the filter. Loading this directory alone skips those checks.

## Check the dictionary

1. Put fictional names in `~/.config/claude-text-guard/words.txt` outside the workspace. Use a regular UTF-8 file, at most 256 KiB, with **1–4096 entries**. Each nonblank, noncomment line counts, including duplicates. Use `#` for comments. Symbolic links, empty files, comments-only files and files or folders without access permission fail validation.
2. Run `/privacy` before entering private text. Expect `APG ready · dictionary loaded`. If the command is missing or the check fails, exit. Without a dictionary, only built-in rules and the model apply. Restart after changing the file.
3. Try `I am CitrusTower` with `CitrusTower` in the dictionary. An ordinary prompt can become `I am {{TEMP_abcdefghijklmnop}}`. The reply can show the original name locally if the assistant echoes the exact label. `./privacy agent claude --preview` uses the same detector, with one-way labels, and cannot test display restoration.

The full installation uses the local Magpie detector and the Chinese rule pack. By default, detected credentials and email addresses receive one-way masks. Keep them out of the dictionary.

## Choose a masking profile

Run `./privacy agent claude --native --profile full --unmask password` to allow passwords while keeping token and API key masking. The broader `personal` and `region` profiles also pass API keys and tokens. **Unmasked content can reach the model provider and local history in plaintext.** Check `/privacy` for the active exceptions. The launcher shares these choices with prompt handling, tool results, history checks and the optional broker. Restart after editing [saved masking settings](../../docs/privacy.md#save-settings-by-client).

## Where text goes

| Event | Behavior |
|---|---|
| `prompt.submit` and `command.run` | Rewrite ordinary prompts. Refuse commands with sensitive arguments and submissions carrying attachments, except images under [`--images`](#masked-images). |
| `prompt.mention` and `prompt.attachment` | Check mentioned files locally before attachment. Withhold the dictionary, recognized media, files over 64 KiB and sensitive files. Filter exposed attachment text separately. |
| `prompt.context` and `prompt.compose` | Apply local rules to instruction files, context blocks and sections exposed by Claude Code. |
| `session.append` | Check visible text and nested tool results. Replace images in tool results with masked copies under [`--images`](#masked-images), otherwise withhold them. Withhold unscanned results on failure and state the reason. The engine can retain additional fields in local records. |
| `turn.step` | Check the API message view with local rules before each model step. Tool arguments are not checked. Unreadable messages, visible media, detected raw terms or an oversized helper request (about 2 MiB of JSON) can stop the step. Use `/clear` to start clean. |
| `tool.call` | Refuse unresolved privacy labels in Write, Edit, MultiEdit and NotebookEdit. Other tools, including shell commands, can still write labels. |
| `tool.run` | After Claude's permission check, handle terminal-approved SSH commands and named local tasks enabled by `--tasks PROFILE`. |
| `ui.render` | Restore known dictionary labels only in ordinary local terminal assistant replies. No restoration in commands, files or stored history. An attached client disables display restoration for this process. |

## Masked images

Images are refused by default, masked copies included. Start Claude from a local terminal with one of these flags to mask PNG and JPEG images. Both cover images you attach and images returned by tools, such as Read, MCP screenshots and the tools of a subagent.

| Flag | `/privacy` shows | Before sending |
|---|---|---|
| `--images` | `image masking on` | Asks you to check every copy. |
| `--images auto` | `image masking on, sent without review` | Sends the copy at once. One line on screen says `masked` or `NOTHING MASKED`. |

**With `auto`, whatever OCR misses reaches the provider.** It cannot recognize faces, QR codes or unclear small print, and a `NOTHING MASKED` image goes out with everything it shows. Use it only for images you could share as they are.

With `--images`:

1. Attach an image and press Enter, or let Claude read one. Local OCR takes several seconds per image.
2. Open the PNG path shown in the question. Check for missed text, small print, faces and QR codes. Edits to this file are not sent. To cover more, cancel and attach your own edited image. `NOTHING MASKED` means no sensitive text was recognized or your [masking settings](#choose-a-masking-profile) allow it, so the copy shows everything in the original.
3. Choose `Send this copy`. Enter picks `Cancel`, which sends nothing. So does any other answer. An attached image returns to the input box with its prompt. For a tool result, Claude is told that you declined and keeps the text beside the image.

Claude Code lets a hook read an attached image but not replace it. The Mod drops the original prompt, then sends its masked text with an image id. Claude reads the checked copy through `view_masked_image`. This also works while Claude is replying. In a tool result, the Mod replaces the image with such an id. The copy is a new PNG without the source metadata. The Mod deletes its file after your answer, or at once with `auto`, and keeps the last 64 sent copies in memory. After a restart or `/clear`, attach an image again if Claude needs another look. Copies already in a conversation stay there. Resuming it sends them again, even without `--images`. A custom subagent with a fixed tool list also needs `mcp__agent-privacy-guard__view_masked_image`. In a prompt with an image, `@file` mentions are not expanded.

Claude Code stores the original in its own local folders as soon as you paste it or a tool returns it, before any hook runs. The Mod cannot prevent or remove that file. **Other plugins with a `PostToolUse` hook receive the original of an image that Claude reads**, because masking happens after those hooks. Check that such plugins do not send images elsewhere.

PDFs, other image formats and `@file` mentions of images remain refused. So do images under 32 or over 4096 pixels on a side, over 8 megapixels or over 4 MiB, sessions without a local terminal and sessions with an attached client. A photo saved as JPEG can exceed 4 MiB once it is masked and stored as PNG.

## SSH tasks

SSH tasks are off by default. Start `./privacy agent claude --native --ssh-task` from a local Linux terminal. Check `/privacy` for `SSH ready`. This feature needs `/usr/bin/ssh`, `/usr/bin/python3` and the executable `ssh_task.py` included with the Mod. It is unavailable in piped, shared and subagent sessions. Launch Claude directly or through an `exec` wrapper. The broker verifies the invoking process and allows a `/bin/sh` intermediary for terminal approval only. No task profile or network listener is needed. The separate `--tasks` flag alone enables only named development tasks.

1. Verify the host key independently and save it in `~/.ssh/known_hosts`. Use a full IP address or DNS name, an account name and an absolute remote working directory. Only this user file is consulted. Unknown or changed host keys prevent login. A hostname masked by the dictionary cannot be used as a target. The client ignores SSH configuration files, aliases, jump hosts and existing multiplexed sessions. Agent forwarding and port forwarding are disabled.
2. Ask Claude to “Use ssh_task on 192.0.2.10 as demo in /srv/app. Check docker compose ps, then docker compose logs --tail 5. Propose both up front.” The provider sees the target and arguments. **Keep passwords out of prompts and commands.** A one-way password mask cannot be used to log in. The tool never restores secrets in Bash.
3. Claude checks permission for `mcp__agent-privacy-guard__ssh_task`. If offered, remembering permission for this tool in a trusted project leaves the separate local approval in place. Review the target, port, directory and full command list when the terminal changes hands. Enter a password only at the local hidden prompt marked `SSH 密码`. Blank input declines. The approval ticket expires after two minutes. Finish the input line or press Ctrl+C to return control to Claude.

| Password | Public key | Scope |
|---|---|---|
| `1` | `k1` | Run only the first command once. |
| `60` | `k60` | Run the first command. Allow any listed command, in any order and any number of times, for 60 minutes. |

Claude supplies an argument array in `argv` and up to seven more arrays in `also`. Only `argv` runs on this call. Each call starts a fresh, noninteractive SSH connection, changes to the reviewed directory and executes the quoted arguments via the account's POSIX shell. No shell state carries over. Use printable ASCII arguments, up to 32 per command and 320 characters after quoting. Use an absolute directory of up to 181 characters with ASCII letters, digits, underscores, dots, slashes, plus signs or hyphens. Avoid repeated slashes and dot segments. Key mode uses default identities or the local SSH agent without prompting for a passphrase. Password mode requires OpenSSH with `SSH_ASKPASS_REQUIRE` support (use 8.4 or later) and accepts 1–512 UTF-8 bytes on one line. A one-use askpass helper provides it to the SSH client. Keyboard-interactive login is unsupported.

`/privacy` shows `SSH authorized` while a reusable approval is active. The broker keeps one approval in memory. A change of host, port, user or directory, or any unlisted command or argument, requires a fresh decision. Declining preserves the old grant. Approving replaces it, even for a single use. A failed preflight or exit code 255 clears the grant. This code may also come from the remote command. Use `/ssh-revoke` to block future calls. If the broker cannot confirm revocation, SSH stays blocked. Retry after the task finishes or exit Claude. Exit or a client attachment ends broker access. `/clear` discards all credentials and keeps SSH available for fresh approvals once the broker confirms the reset.

The broker checks the filter before starting SSH, masks exact password matches in combined output and scans the result locally. It withholds invalid UTF-8 and output over 64 KiB. An approval must be valid when the command starts. Each command has a separate five-minute runtime limit. The broker admits one task at a time. Check remote state before retrying an interrupted call. Disconnecting, revoking permission or losing output cannot undo remote changes.

**Review every listed command and trust the remote account.** The working directory does not confine programs. Scripts, shell interpreters, builds and deployments can change between calls, access files elsewhere and send data over the network. Only use trusted local software and servers. This feature does not protect against malicious processes running as your user, modified helpers, other tools, terminal recording or a server that logs passwords. Encoded or split credentials can evade output filtering.

## Local development tasks

This opt-in Linux feature uses one tool for all configured tasks. Create a private regular file at `~/.config/agent-privacy-guard/tasks/dev.json`, outside the project, owned by you with no group or other permissions (recommended mode `600`). The file itself cannot be a symlink. Set `project` to the project's absolute path as printed by `pwd -P`.

```json
{
  "project": "/home/me/projects/demo",
  "tasks": {
    "test": {"argv": ["pnpm", "test"], "secrets": ["DATABASE_URL", "API_KEY"], "timeout": 120},
    "lint": {"argv": ["pnpm", "run", "lint"]}
  }
}
```

From that directory, run `/path/to/privacy agent claude --native --tasks dev`. The launcher reads the declared variables once and removes them from the environment before any Claude preflight. It asks for missing values with hidden terminal input. Piped sessions require the variables to be present. Keep values out of prompts, project files, the dictionary, arguments and this profile. The launcher does not load `.env` files or remove variables you did not declare. Avoid exporting credentials in shell startup files, which can restore them in a child shell.

Check `/privacy` for `tasks: test, lint`. Ask Claude to “Use run_task to run test and explain failures.” The tool `mcp__agent-privacy-guard__run_task` exposes the names to the provider. Choose non-sensitive names. Claude's normal permissions apply. Only the task name crosses from the model into the broker. There are no command, argument, directory or environment overrides. Changes to the profile take effect on restart.

- Profile and task names start with a lowercase ASCII letter and may contain lowercase letters, digits, hyphens and underscores, up to 48 characters. A profile allows 1–32 tasks and 64 different credential names. Each `argv` is a fixed array of strings. Use an absolute executable path or a command on a trusted absolute PATH. Executable scripts without a shebang run as files under `/bin/sh`. The broker never builds a shell command from tool input.
- Each task inherits only `HOME`, `PATH`, `LANG`, `LC_ALL`, `LC_CTYPE` and its declared variables. Use uppercase environment names up to 64 characters starting with a letter. The base names and prefixes `APG_`, `CLAUDE_`, `ANTHROPIC_`, `LD_` and `PYTHON` are reserved. Values must be nonempty and at most 4096 UTF-8 bytes. Standard input is closed. Timeout is 1–300 seconds, default 120.
- The launcher passes values to a per-session broker through a pipe. It uses a Linux Unix socket, checks the caller's user and parent process, and pairs once with the Mod. A task may start for one hour after launch, including time spent suspended. Tasks already in progress can finish under their normal timeout. Exit, `/clear` or an attached client ends local task access. Restart to enable tasks again. There is no credential lookup tool. Prompts, shell arguments and one-way masks keep their existing behavior.
- Output includes the exit code and combined stdout and stderr. The broker checks the filter before starting a task, masks exact values of current credentials in its output and scans it locally. Both raw output and the final result with the exit code are limited to 64 KiB. For noisy commands the broker drains and discards excess output while the process finishes. Invalid UTF-8, excess output, timeout and scan failure withhold output. Dictionary labels produced by the broker stay masked on screen. The host checks tool results again when adding them to the session.
- Local tasks inherit a private file creation mask (`077`). Use foreground commands. The broker cleans up the process group even on successful completion. Detached processes are outside its control.

**Trust the code that runs.** Tasks execute on the host with your user's permissions. Review project changes, scripts and dependencies before each approval, including edits the agent just made. Code can read the values and send them elsewhere. Encoded or split values, other tools, logs, detached processes, files and other processes under your account are outside this protection. Use short-lived, limited development credentials. This feature provides no sandbox or transparent SSH password handling.

## When a name stays masked

Only plain dictionary matches of 1–128 characters are eligible for display restoration. Use letters, numbers, spaces, underscores, hyphens or middle dots. All-decimal matches stay masked. If a generated label conflicts with a dictionary entry or an existing label, the filter retries and can fall back to a one-way mask.

The local engine scans the original text, including user-supplied lookalikes. It returns character offsets for confirmed dictionary hits. Only those hits can receive temporary display labels. A broader redaction takes priority over display restoration. Inconsistent positions or occurrence counts fail the check.

`/clear` resets mappings. Resuming history cannot recover the original display labels. The Mod accepts at most 4096 distinct display aliases per session. Model scans are limited to 64 KiB per batch, and rule-only context scans to 512 KiB. Each filter call by the Mod can take up to 120 seconds, including the wait for a free worker. The prompt and tool-result hooks of the classic plugin also have 120 seconds. The startup check has 24 seconds. A timeout or a large tool result can stop a turn or withhold content.

## When content is withheld

A failed check never passes the original on. Withheld content and refused prompts state one of these fixed reasons. They never quote the content, dictionary entries, file paths or error messages.

| Reason | What to do |
|---|---|
| `the privacy check timed out or the filter could not start` | Retry with fewer parallel tool calls or smaller output. Check that `python3` runs. Claude Code reports both cases the same way. |
| `the content is too large or has too many parts for one check` | Read a smaller part. |
| `the private dictionary changed during this session` | Restart. |
| `the private dictionary is missing, unreadable or invalid` | Check the file, then restart. |
| `the filter engine, its queue or Docker failed or rejected the request` | Check Docker and the installed image. |
| `this session has too many display labels, use /clear` | Run `/clear`. |
| `this content format cannot be checked` | Convert documents or audio to text locally. For images, see the [supported formats and sizes](#masked-images). |
| `sensitive text in a command or automatic message cannot be masked` | Remove the sensitive text. |
| `an earlier context scan failed, ...` | Fix the reason that follows, then restart. |
| `unknown error` | The cause was not recognized. Run `/privacy`. |

Prompts refused for their attachments, refused command arguments, refused `@file` mentions and stopped model steps keep their general notices.

Known limits:

- The final check before a model step also scans these notices. A dictionary entry that matches their wording, such as `Docker`, stops later steps until `/clear`. The notices are not exempt, because an exemption could hide private text.
- Tool arguments, such as Bash commands and Edit content, are sent as they are. The model wrote them, so its provider already has them. Three cases can still expose text: resuming a session that ran without the Mod or with wider masking settings sends its old arguments again, changing the provider or relay during a session shows them to the new one, and private text that another hook adds to the arguments is not detected.
- Content blocks of an unknown type pass through unchecked. Only text, tool results, images, documents and audio are recognized.
- A context scan that fails while another check is running stops the next check, not the running one. The failed context itself is already withheld.

The API message view omits parts of the final request. In a local test, directly adding `--append-system-prompt` to the CLI placed the supplied text in the request even with the plugin loaded. The supported launcher refuses that option. Local transcripts, other plugins, machine metadata and existing files can contain originals. Check a sanitized working copy separately.

## Regression cases and upstream projects

From the repository root, run `node test/native.mjs` to check event handling. Run `python3 -IB test/ssh_tasks.py` for SSH approval, expiration, hidden terminal input and askpass tests with a simulated SSH client. With the local filter ready, `python3 -I test/tasks.py` checks named development tasks and `python3 -I test/agents.py` checks a formerly misclassified label, user-supplied lookalikes and overlapping redactions. For the integration test, install the standalone Linux Claude binary, cache `python:3.11-slim` and run `./test/claude-native`.

The integration test uses synthetic requests and a loopback server without external networking. It checks multi-turn display, an observer hook, `/clear`, dictionary loss, command arguments, Read, Bash, Grep and `run_task`. It also sends attached, Read, MCP and subagent images in both image modes. It pairs sensitive and clean examples for file mentions, resume and Write. It does not verify hosted services, remote clients or third-party memory plugins.

- [redact-restore](https://github.com/isandrel/redact-restore/blob/124869cc6cc2d3378db87a696b7d57bba4ed94d0/docs/SECURITY.md#L82-L101) documents stale mappings, unfiltered old messages, false positives in reminders and unresolved file edits. We check reminder text even when its prefix looks legitimate. The public Claude attribution address in a matching reminder is excluded from the final rule check. No stored reverse maps or tool restoration.
- [claude-code-redact](https://github.com/karanb192/claude-code-redact/tree/66e80ae112323f0511a7b49c4524984cc1965a2f/plugins/redact/hooks) supplied the adapted failure handler and selected credential patterns. See [notices](../../THIRD_PARTY_NOTICES).
- [transcript-redactor](https://github.com/ray-amjad/claude-code-mods/blob/c9588ed3dd61d8ca3615ee679e877862646a0829/plugins/transcript-redactor/hooks/redact.ts#L311-L366) illustrates separate handling for text attachments and mentioned files.
