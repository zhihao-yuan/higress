#!/bin/sh
set -eu
set -x
repo=$(git -C "$1" rev-parse --show-toplevel)
tested=$(CDPATH='' cd -- "$2" && pwd)
evidence=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
observed=$(cat "$evidence/observed-fixed-sha.txt")
final=$(cat "$evidence/fixed-sha.txt")
test "$(git -C "$repo" diff --name-only "$observed" "$final")" = "$(printf 'plugins/wasm-go/extensions/ai-context-limit/README.md\nplugins/wasm-go/extensions/ai-context-limit/README_EN.md')"
plugin=plugins/wasm-go/extensions/ai-context-limit
git -C "$repo" archive "$final" "$plugin" > "$scratch/plugin.tar"
tar -xf "$scratch/plugin.tar" --strip-components=4 -C "$scratch"
cd "$scratch"
export GOTOOLCHAIN=go1.24.4 GOWORK=off
sh ./prepare.sh
GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$scratch/fixed.wasm" .
cmp "$tested/fixed.wasm" "$scratch/fixed.wasm"
shasum -a 256 "$scratch/fixed.wasm"
printf '!! 0\n' > bpe/o200k_base.tiktoken
GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$scratch/fixed-encoder.wasm" .
cmp "$tested/fixed-encoder.wasm" "$scratch/fixed-encoder.wasm"
shasum -a 256 "$scratch/fixed-encoder.wasm"
printf 'Both final Wasm modules match the bytes mounted during gateway verification.\n'
