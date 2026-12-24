#!/bin/sh
set -eu
set -x
repo=$(git -C "${1:?pass the Higress checkout path}" rev-parse --show-toplevel)
evidence=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
python3 "$evidence/check_diff.py" "$repo" > "$evidence/static.log"
sh "$evidence/build.sh" "$repo" "$scratch"
python3 "$evidence/run_gateway.py" "$scratch" --jobs 3 > "$evidence/runtime.log" 2>&1
python3 "$evidence/summarize.py"
