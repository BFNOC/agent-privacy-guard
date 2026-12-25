#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
binary="$(readlink -f "$(command -v claude)")"
unset DOCKER_CONTEXT DOCKER_HOST
export DOCKER_HOST=unix:///var/run/docker.sock
exec docker run --rm --pull=never --network none --read-only --cap-drop ALL \
  --security-opt no-new-privileges --tmpfs /tmp:rw,exec,mode=1777 \
  -v "$binary:/usr/local/bin/claude:ro" -v "$PWD:/guard:ro" -w /tmp \
  --user "$(id -u):$(id -g)" -e HOME=/tmp/home -e DISABLE_AUTOUPDATER=1 \
  -e CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 -e PYTHONDONTWRITEBYTECODE=1 \
  python:3.11-slim python3 /guard/tests/offline.py
