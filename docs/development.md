# Development and tests

[Home](../README.md) · [简体中文](development.zh-CN.md)

Run commands from the repository root. [Build the image](../README.md#try-it-locally) and install Pillow for Python first.

## Regression tests

```sh
python3 -I test/test_sync.py
python3 -I test/check.py
python3 -I test/service.py
python3 -I test/agents.py
python3 -I test/tasks.py
python3 -IB test/ssh_tasks.py
python3 -I test/parity.py
python3 -I test/deploy.py
python3 -I plugins/claude-code/tests/test_guard.py
node test/native.mjs
```

Optional tests include `node test/inputs.mjs` (Node 24) and `python3 -IB test/regions.py` (Noto Sans CJK SC and Pillow). The parity test starts an on-demand worker.

### Claude Code tests

Run `node test/native.mjs` for event handling. For an offline integration test, install the standalone Linux Claude binary, cache `python:3.11-slim` and run `./test/claude-native`. A loopback server in a network-disabled container checks multi-turn display, an observer hook, `/clear`, resume, file mentions, command arguments, dictionary loss, Write, Read, Bash, Grep and `run_task` using synthetic data. Three more containers run beside it and check attached, Read, MCP and subagent images, a client started by Claude and Escape during masking. The separate `test/ssh_tasks.py` suite uses a simulated SSH client. These suites do not test a live account or third-party memory plugins.

Optional loopback tests `./test/claude-check` and `plugins/claude-code/tests/check-offline.sh` need the standalone Linux Claude binary and a cached `python:3.11-slim` image.

Earlier local loopback tests used Claude Code 2.1.354, Codex 0.180.0, Pi 1.8.0 and OpenCode 2.6.7. Synthetic signed-in prompts checked text input and displayed replies on agy 1.6.4 and Grok Build 1.0.116. CI runs `python3 -I test/agents.py` with CLI stand-ins and the real offline filter. Recheck after updating your client.

## Sync Magpie

The [Magpie submodule](../third_party/magpie) and [lock file](../magpie.lock.json) identify the same revision. A normal clone works. To inspect upstream locally, run `git submodule update --init --depth 1`. Builds select specific packages from that Git object or a pinned GitHub archive and check file hashes before rewriting Go internal imports in a temporary directory. The build also inserts a password classification step before Magpie resolves overlapping matches. If the insertion point changes or becomes ambiguous, the build stops. `internal/pii/guard/coreml_first.go` serves only CoreML on macOS, so the build replaces it with an empty implementation.

Use a dedicated clean checkout for updates. Trial uses a separate image tag. Update stages the submodule pointer and changed lock files only after the build and tests pass. If you have a submodule checkout, check local edits before refreshing it with `git submodule update`.

```sh
./magpie check
# Set SHA to the full 40-character upstream commit ID.
./magpie trial "$SHA"
./magpie update "$SHA"
git diff --cached --submodule=short
```

When Node.js is available, `./magpie trial`, `./magpie update` and new installations through `./deploy` also run `node test/native.mjs` during testing. Without Node.js they report this test as skipped.

Sync logs changes to upstream `THIRD_PARTY_NOTICES` and automatically tests changes to selected code, embedded data and model revisions. For the same model repositories and files, it verifies the new sizes and SHA-256 hashes, then exercises text redaction and OCR with the candidate weights. Incompatible model layouts, a Magpie license that differs from the bundled copy in more than its copyright years, failed integrity checks or failing tests stop the update.

The Chinese page lists [known trade-offs](development.zh-CN.md#已知取舍) from the last review.

## Releases

[GitHub Actions](../.github/workflows/release.yml) checks the Magpie default branch every Sunday at **19:17 UTC** (Monday 03:17 in Singapore). Run the workflow manually to sync sooner. Scheduled and manual checks skip publication when the selected files and model pins are unchanged, including notice-only updates. An upstream tag or release alone does not trigger publication. After the build and synthetic tests pass, an independent job reconstructs both lock files, verifies their digests, updates the pointer and publishes a source archive with SHA-256. Pushes to `main` also test and release, including documentation changes. Pull requests only test. Disable the workflow to pause automatic upstream adoption. Tests cannot establish the safety of every upstream change.

The [version script](../.github/next-version.sh) increments the highest remote `v0.2.x` tag. The [Native plugin version](../plugins/claude-native/.claude-plugin/plugin.json) is maintained separately. Wait for the registry job to push the image to GHCR before [upgrading](running.md).

[MIT](../LICENSE) for original contributions. Independent project derived in part from [yetone/magpie](https://github.com/yetone/magpie). See [third-party notices](../THIRD_PARTY_NOTICES) for Magpie, jieba, Go modules and model attribution. Review upstream terms before redistributing a built image.
