#!/bin/sh
set -eu
set -x
repo=$(git -C "${1:?pass the Higress checkout path}" rev-parse --show-toplevel)
evidence=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
sh "$evidence/build.sh" "$repo" "$scratch"
python3 "$evidence/run_gateway.py" "$scratch" --jobs 2 > "$evidence/runtime.log" 2>&1
python3 "$evidence/summarize.py"
