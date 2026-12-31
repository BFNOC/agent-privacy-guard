# Install, run and upgrade

[Home](../README.md) · [简体中文](running.zh-CN.md)

For an existing Agent Hub installation, use the [managed upgrade](#agent-hub-upgrades). For a standalone installation, choose a [local build](#local-build), [prebuilt image](#prebuilt-image) or [user-level deployment](#standalone-deployment).

## Agent Hub upgrades

Run these commands from the **Agent Hub repository** once the release workflow has pushed the image to GHCR. The installer requests sudo authentication and updates the system service, CLI and bundled plugins, including Claude Native.

```sh
bash setup.sh --upgrade-guard
systemctl is-active "agent-hub-guard-$(id -u).service"
agent-privacy-guard status
```

Check for `active` and `"running": true`. Restart `claudedp` and check `/privacy` for the plugin status and masking exceptions. To roll back, run `bash setup.sh --rollback-guard` from the same directory.

**Avoid `./deploy` and manual changes to `current` on Hub-managed machines.** The boot service checks the installed version and can fail to restart if the CLI changes independently. The installation, service and timer commands below apply to standalone setups.

## Local build

Use Linux x86-64, Python 3.10+, Git and a local Docker Engine accessible through `/var/run/docker.sock`. The first build uses the internet to fetch pinned Magpie sources, about 67 MiB of model data, the Go builder image and Go modules. Release archives work without Git metadata. Model files stay out of Git and release assets.

Run `./magpie build` from the repository root and test it with `./privacy text -w test/terms.txt -i test/prompt.txt`. Filtering needs no GPU or model API key. The container is limited to 2 CPUs and 1536 MiB of memory.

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

1. On a trusted Linux server, run `./deploy update` or `./deploy enable` as described under [standalone deployment](#standalone-deployment). The server starts on demand. To keep it running, use `~/.local/share/agent-privacy-guard/current/privacy start` on the server.
2. Clients need only the `privacy` script, Python 3.10+ and OpenSSH. Independently verify and save the host key. Configure an SSH alias such as `guard-box` for noninteractive login. Clients using the same server account share the pool.
3. Use the `remote` example above. **The trusted server receives the original text or image and the entire selected dictionary.** Both `text` and `image` require explicit `-w FILE` or `--no-words`. Remote mode never selects your default dictionary automatically. `cover` skips the dictionary. SSH errors stop processing. Only SSH needs to be reachable. Run service management commands on the host.

## Standalone deployment

On a trusted Linux machine with Git, curl, Bash, flock, Docker, Python and Pillow, choose an installation mode.

```sh
./deploy update     # install the latest published tag once
./deploy enable     # install and enable the optional systemd user timer
~/.local/share/agent-privacy-guard/current/privacy --help
./deploy disable    # stop automatic updates
./deploy rollback   # switch to the previous tested installation, if available
```

The timer checks at 05:17 local time plus up to 15 minutes of jitter while the user manager is running. It builds and tests a new checkout before switching the current symlink. Keep previous images for rollback. If the old service cannot report its status, the switch can proceed without carrying over its worker settings. Enabling this feature trusts future releases to execute locally with your user's Docker access. It does not set up a remote server or change any agent login.

### Local development build

To install a local checkout, place the verified source under `~/.local/share/agent-privacy-guard/releases/local-<commit>`, run `./magpie build` and the [regression tests](development.md#regression-tests) there, then `./deploy activate-local`. Activation rechecks six previews and the native filter. Automatic updates keep the installed release if the candidate lacks Chinese protection or fails the local regression tests. An incompatible first installation fails. Rollback restores the old updater as well.
