#!/bin/bash
# The workflow serializes main builds. Never reuse an existing release tag.
set -euo pipefail
tags=$(git ls-remote --tags --refs origin 'refs/tags/v0.2.*')
awk -F'v0[.]2[.]' '/refs\/tags\/v0[.]2[.][0-9]+$/ { if ($2+1>n) n=$2+1 }
        END { printf "v0.2.%d\n", n }' <<< "$tags"
