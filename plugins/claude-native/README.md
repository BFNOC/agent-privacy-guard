# Agent Privacy Guard for Claude Code

Run `./privacy agent claude --native` from the [full project](../../README.md#claude-code-native-ui) with the local Docker filter and Claude Code 2.1.354 or later. The launcher checks the CLI, both plugins and the filter. Loading this directory alone skips those checks.

## Check the dictionary

1. Put fictional names in `~/.config/claude-text-guard/words.txt` outside the workspace. Use a regular UTF-8 file, at most 256 KiB, with **1–4096 entries**. Each nonblank, noncomment line counts, including duplicates. Use `#` for comments. Symbolic links, empty files, comments-only files and files or folders without access permission fail validation.
2. Run `/privacy` before entering private text. Expect `APG ready · dictionary loaded`. If the command is missing or the check fails, exit. Without a dictionary, only built-in rules and the model apply. Restart after changing the file.
3. Try `I am CitrusTower` with `CitrusTower` in the dictionary. An ordinary prompt can become `I am {{TEMP_abcdefghijklmnop}}`. The reply can show the original name locally if the assistant echoes the exact label. `./privacy agent claude --preview` uses the same detector, with one-way labels, and cannot test display restoration.

The full installation uses the local Magpie detector and the Chinese rule pack. Detected credentials and email addresses receive one-way masks. Keep them out of the dictionary.

## Where text goes

| Event | Behavior |
|---|---|
| `prompt.submit` and `command.run` | Rewrite ordinary prompts. Refuse submissions carrying attachments and commands with sensitive arguments. |
| `prompt.mention` and `prompt.attachment` | Check mentioned files locally before attachment. Withhold the dictionary, recognized media, files over 64 KiB and sensitive files. Filter exposed attachment text separately. |
| `prompt.context` and `prompt.compose` | Apply local rules to instruction files, context blocks and sections exposed by Claude Code. |
| `session.append` | Check visible text and nested tool results. Withhold unscanned results on failure and state the reason. The engine can retain additional fields in local records. |
| `turn.step` | Check the API message view with local rules before each model step. Tool arguments are not checked. Unreadable messages, visible media, detected raw terms or an oversized helper request (about 2 MiB of JSON) can stop the step. Use `/clear` to start clean. |
| `tool.call` | Refuse unresolved privacy labels in Write, Edit, MultiEdit and NotebookEdit. Other tools, including shell commands, can still write labels. |
| `ui.render` | Restore known dictionary labels only in ordinary local terminal assistant replies. No restoration in commands, files or stored history. An attached client disables display restoration for this process. |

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
| `this content format cannot be checked` | Convert images, documents or audio to text locally. |
| `sensitive text in a command or automatic message cannot be masked` | Remove the sensitive text. |
| `an earlier context scan failed, ...` | Fix the reason that follows, then restart. |
| `unknown error` | The cause was not recognized. Run `/privacy`. |

Prompts refused for their attachments, refused command arguments, refused `@file` mentions and stopped model steps keep their general notices.

Known limits:

- The final check before a model step also scans these notices. A dictionary entry that matches their wording, such as `Docker`, stops later steps until `/clear`. The notices are not exempt, because an exemption could hide private text.
- Tool arguments, such as Bash commands and Edit content, are sent as they are. The model wrote them, so its provider already has them. Three cases can still expose text: resuming a session that ran without the Mod sends its old arguments again, changing the provider or relay during a session shows them to the new one, and private text that another hook adds to the arguments is not detected.
- Content blocks of an unknown type pass through unchecked. Only text, tool results, images, documents and audio are recognized.
- A context scan that fails while another check is running stops the next check, not the running one. The failed context itself is already withheld.

The API message view omits parts of the final request. In a local test, directly adding `--append-system-prompt` to the CLI placed the supplied text in the request even with the plugin loaded. The supported launcher refuses that option. Local transcripts, other plugins, machine metadata and existing files can contain originals. Check a sanitized working copy separately.

## Regression cases and upstream projects

From the repository root, run `node test/native.mjs` to check event handling. With the local filter ready, `python3 -I test/agents.py` checks a formerly misclassified label, user-supplied lookalikes and overlapping redactions. For the integration test, install the standalone Linux Claude binary, cache `python:3.11-slim` and run `./test/claude-native`.

The integration test uses synthetic requests and a loopback server without external networking. It checks multi-turn display, an observer hook, `/clear`, dictionary loss, command arguments, Read, Bash and Grep. It pairs sensitive and clean examples for file mentions, resume and Write. It does not verify hosted services, remote clients or third-party memory plugins.

- [redact-restore](https://github.com/isandrel/redact-restore/blob/124869cc6cc2d3378db87a696b7d57bba4ed94d0/docs/SECURITY.md#L82-L101) documents stale mappings, unfiltered old messages, false positives in reminders and unresolved file edits. We check reminder text even when its prefix looks legitimate. The public Claude attribution address in a matching reminder is excluded from the final rule check. No stored reverse maps or tool restoration.
- [claude-code-redact](https://github.com/karanb192/claude-code-redact/tree/66e80ae112323f0511a7b49c4524984cc1965a2f/plugins/redact/hooks) supplied the adapted failure handler and selected credential patterns. See [notices](../../THIRD_PARTY_NOTICES).
- [transcript-redactor](https://github.com/ray-amjad/claude-code-mods/blob/c9588ed3dd61d8ca3615ee679e877862646a0829/plugins/transcript-redactor/hooks/redact.ts#L311-L366) illustrates separate handling for text attachments and mentioned files.
