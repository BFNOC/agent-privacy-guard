# Agent Privacy Guard for Claude Code

Use the [project launcher](../../README.md#claude-code-native-ui) with the full checkout and its local Docker image. Start with fictional names. Check `/privacy` before entering private text. If the command is missing, exit. This directory alone lacks the Python rules and the offline model.

## Where text goes

| Event | Behavior |
|---|---|
| `prompt.submit` and `command.run` | Replace ordinary prompt text. Refuse unscannable attachments and sensitive command arguments. |
| `prompt.mention` and `prompt.attachment` | Check a mentioned file locally before attachment. Withhold the private dictionary, media, oversized or sensitive files. A local read may occur during this check. |
| `prompt.context` and `prompt.compose` | Apply local rules to instruction files, context blocks and sections exposed by Claude Code. |
| `session.append` | Check visible text and nested tool results. Withhold unscanned results on failure. The engine can retain additional fields in local records. |
| `turn.step` | Check the API message view with local rules before each model step. Unreadable messages, visible media, detected raw terms or an oversized helper request (about 2 MiB of JSON) can stop the step. Use `/clear` to start clean. |
| `tool.call` | Refuse unresolved privacy labels in Write, Edit, MultiEdit and NotebookEdit. Other tools, including shell commands, can still write labels. |
| `ui.render` | Restore known dictionary labels only in ordinary local terminal assistant replies. No restoration in commands, files or stored history. An attached client disables display restoration for this process. |

`/clear` resets mappings. Resuming history cannot recover the original display labels. A dictionary entry that conflicts with a generated label can produce a one-way mask. Use plain dictionary names. The filter checks each request under a deadline. Large tool results may be withheld.

The API message view omits parts of the final request. In a local test, directly adding `--append-system-prompt` to the CLI placed the supplied text in the request even with the plugin loaded. The supported launcher refuses that option. Local transcripts, other plugins, machine metadata and existing files can contain originals. Check a sanitized working copy separately.

## Regression cases and upstream projects

Run `node test/native.mjs` and `./test/claude-native` from the repository root. The latter uses the installed CLI without external networking and inspects synthetic requests at a loopback server. It pairs sensitive and clean examples for file mentions, resume and Write. It does not verify hosted services or remote clients.

- [redact-restore](https://github.com/isandrel/redact-restore/blob/124869cc6cc2d3378db87a696b7d57bba4ed94d0/docs/SECURITY.md#L82-L101) documents stale mappings, unfiltered old messages, false positives in reminders and unresolved file edits. We check reminder text even when its prefix looks legitimate. The public Claude attribution address in a matching reminder is excluded from the final rule check. No stored reverse maps or tool restoration.
- [claude-code-redact](https://github.com/karanb192/claude-code-redact/tree/66e80ae112323f0511a7b49c4524984cc1965a2f/plugins/redact/hooks) supplied the adapted failure handler and selected credential patterns. See [notices](../../THIRD_PARTY_NOTICES).
- [transcript-redactor](https://github.com/ray-amjad/claude-code-mods/blob/c9588ed3dd61d8ca3615ee679e877862646a0829/plugins/transcript-redactor/hooks/redact.ts#L311-L366) illustrates separate handling for text attachments and mentioned files.
