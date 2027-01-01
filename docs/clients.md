# Clients and optional tasks

[Home](../README.md) · [简体中文](clients.zh-CN.md)

Preview the sample from the repository root. Neither command starts a client.

```sh
./privacy agent preview --words test/terms.txt < test/prompt.txt
./privacy agent claude --preview < test/prompt.txt
```

Only the generic preview accepts `--words`. The first command is equivalent to `./claude-preview test/terms.txt < test/prompt.txt`. The second uses the default dictionary and [Claude’s settings](privacy.md#save-settings-by-client).

## Choose a client

| Client | Default text mode | `--native` and selected tool results |
|---|---|---|
| `claude` | Prefilter before Claude Code starts. Resume the same session in interactive text mode | Rewrite typed prompts and restore dictionary labels in the native reply display. Both modes handle some Read, Bash and Grep results |
| `codex` | One ephemeral exec in a trusted project | No native support in this launcher |
| `pi` | Print mode with a temporary extension | Extension rewrites prompts and selected text tool results |
| `opencode` | Standalone run with a temporary plugin, session archived locally | Plugin rewrites prompts and selected text tool results. Requires a compatible 2.x client and unset `OPENCODE_CONFIG_CONTENT` |
| `agy` | One streamed JSON request, final successful response only | No native support in this launcher |
| `grok` | One in-memory prompt file on Linux | No native support in this launcher |

Launch the client in your project directory, using an absolute path to `privacy` if needed. Your client keeps its login, permissions and provider. Only filtering runs offline.

Text mode filters up to 64 KiB of UTF-8 locally before submission and stops on errors. In `./privacy agent claude`, enter one line per turn and type `/exit` to finish. Piped input is one message. The other clients take a single message on stdin. Press Ctrl+D in a terminal. Keep sensitive text out of shell arguments. Pi and OpenCode recheck any change to the first prefiltered input.

`--mask-output` buffers the final reply, up to 64 KiB, and filters it before printing. It cannot undo provider calls, logs or tool actions.

Native mode uses extension hooks. The raw input can reach local history and other plugins before a hook runs. Extension failures, attachments, tool arguments, project files, metadata and automatic context can escape filtering. Review a sanitized working copy and mask images separately. The [standalone Claude plugin](../plugins/claude-code/README.md) also works without Docker using only Python rules.

## Claude Code native UI

Run `./privacy agent claude --native` with Claude Code 2.1.354 or later. Agent Hub users can also run `claudedp`. Type `/privacy` to check the filter and active exceptions.

To see names restored in replies, add a fictional name such as `CitrusTower` to the [private dictionary](privacy.md#private-dictionary). Restart and look for `APG ready · dictionary loaded`. Without a dictionary, rules and the model still apply. Exit if the command is missing, the filter is unavailable or an expected dictionary is missing.

For `I am CitrusTower`, the [Claude Code Mod](https://code.claude.com/docs/en/plugins/mods/events#rewrite-or-add-to-a-prompt) submits text like `I am {{TEMP_abcdefghijklmnop}}`. The Mod assigns random labels after the offline scan. The same spelling reuses its label within a session. If a broader redaction covers a name, that occurrence stays masked. When the assistant echoes that alias, the local reply display can show the name. The in-memory mapping is lost on restart, including when resuming history. Tool arguments, file writes and stored messages get no restoration. Replies containing links or markup may retain aliases.

- Startup checks Claude Code (2.1.354 or later), both plugins and the local filter. Without a dictionary only the rules and model apply. If the dictionary becomes unavailable, normal submissions stop. Restart after changes. Model scans are limited to 64 KiB and rule-only context batches to 512 KiB. Each filter call by the Mod can take up to 120 seconds, queueing included. A failure or timeout can block the turn or withhold content. Withheld content and refused prompts [state the reason](../plugins/claude-native/README.md#when-content-is-withheld).
- Use plain names in the dictionary. By default, detected credentials and email addresses receive one-way masks. Attachments on the submit event are refused, masked copies included. Add `--images` to [mask attached images and images Claude reads](../plugins/claude-native/README.md#masked-images) and confirm each copy. `--images auto` sends the copies without asking, including anything OCR missed. Selected tool results are filtered and some initial context gets a rules-only pass. `--preview` uses the separate text mode with different placeholders.
- `/clear` discards display aliases. A client attachment disables restoration for the rest of the process. Sensitive command arguments and direct file edits containing placeholders are refused. Shell and external tools can still write literal labels.
- Before each model step, local rules check the visible messages, including resumed history. A detected raw term, visible media, unreadable messages or oversized history can stop the step. Tool arguments, such as Bash commands and Edit content, are not checked. Try `/clear` for a fresh session. The Mod cannot see every field of the final request. Direct CLI additions such as `--append-system-prompt` can bypass it. The launcher refuses this option. See [coverage and limits](../plugins/claude-native/README.md).

## Approve SSH tasks in your terminal

The `ssh_task` tool is off by default and independent of both the masking profile and `--tasks`. To use it, verify the server's host key independently and save it in `~/.ssh/known_hosts`. Run `./privacy agent claude --native --ssh-task` in a local terminal. Look for `SSH ready` in `/privacy`. No task profile is needed. Give Claude the full address and keep the password out of chat.

> Use ssh_task as demo on 192.0.2.10 in /srv/app. Check docker compose ps and docker compose logs --tail 5. Propose both commands together.

Claude's own tool permissions apply. In a trusted project, you can choose to remember permission for just this project's `ssh_task`. Check the target, directory and exact commands in the local terminal. Choose `60` to reuse the listed commands for 60 minutes or `1` for the first command only, then enter the password at the hidden prompt. For public-key login choose `k60` or `k1`. Press Enter to decline.

Each call opens a new connection. A new target, directory or command including changed arguments requires approval again. Declining keeps the old approval. Accepting replaces it. Use `/ssh-revoke` to revoke future use. If the broker is busy, SSH stays blocked until revocation succeeds. Retry after the task finishes or exit Claude. After `/clear`, approve SSH again in the same terminal. Restart to re-enable local development tasks. A client attachment or exit closes the broker. Remote programs have the account's access beyond the working directory. Review scripts and deployment changes before approving. See [SSH tasks](../plugins/claude-native/README.md#ssh-tasks).

## Run tests with private environment variables

Create a [local task profile](../plugins/claude-native/README.md#local-development-tasks) outside your workspace. From its project root, run `/path/to/privacy agent claude --native --tasks dev`. Check `/privacy` for the task names, then ask Claude to use `run_task` to run `test`. The same tool can run pnpm, Python or Go tasks. The launcher takes declared variables out of Claude's environment and prompts locally for missing values. Ordinary Bash arguments and credential placeholders stay unchanged.

Use only limited development credentials in trusted projects. The task runs current project code on the host, including any edits Claude made. Review changes before approving execution. Project code can read those values, write files and contact the network. Filtering the tool result cannot prevent that.
