#!/bin/bash
# Run only after verifying the offline build, in a disposable CI checkout.
set -euo pipefail
tag="ghcr.io/bfnoc/agent-privacy-guard:v0.1.${GITHUB_RUN_NUMBER:?}"
./magpie runtime
docker tag local/agent-privacy-guard:runtime "$tag"
cid=$(docker create "$tag")
trap 'docker rm "$cid" >/dev/null' EXIT
# Scratch must contain just the Go executable and notices. Models have
# never been in the runtime build context or its layers.
docker export "$cid" | tar -tf - > "$RUNNER_TEMP/contents"
if grep -Ev '^(filter|licenses/.*|\.dockerenv|dev/.*|etc/.*|proc/.*|sys/.*)$' "$RUNNER_TEMP/contents"; then
    echo "Unexpected file in runtime image" >&2
    exit 1
fi
./magpie use-image "$tag"
trap './privacy stop >/dev/null || true; docker rm "$cid" >/dev/null' EXIT
./privacy text -w test/terms.txt -i test/prompt.txt | grep -q '{{TERM_'
./privacy image --require-all -w test/terms.txt -i test/sample.png -o "$RUNNER_TEMP/out.png"
docker save "$tag" | gzip -n > "agent-privacy-guard-linux-amd64.tar.gz"
