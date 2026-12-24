#!/bin/sh
set -eu
repo=$(git -C "$1" rev-parse --show-toplevel)
scratch=$(CDPATH='' cd -- "$2" && pwd)
evidence=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
plugin=plugins/wasm-go/extensions/ai-context-limit
export GOTOOLCHAIN=go1.24.4 GOWORK=off

build() (
    set -x
    variant=$1
    sha=$2
    broken_encoder=$3
    mkdir "$scratch/$variant"
    git -C "$repo" archive "$sha" "$plugin" > "$scratch/$variant.tar"
    tar -xf "$scratch/$variant.tar" --strip-components=4 -C "$scratch/$variant"
    cd "$scratch/$variant"
    go version
    if [ "$broken_encoder" = yes ]; then
        mkdir -p bpe
        printf '!! 0\n' > bpe/o200k_base.tiktoken
    else
        sh ./prepare.sh
        printf '%s  %s\n' 446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d bpe/o200k_base.tiktoken | shasum -a 256 -c
        go test -mod=readonly -count=1 -v ./...
        go vet -mod=readonly ./...
    fi
    shasum -a 256 bpe/o200k_base.tiktoken
    GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$scratch/$variant.wasm" .
    shasum -a 256 "$scratch/$variant.wasm"
)

baseline=$(cat "$evidence/base-sha.txt")
fixed=$(cat "$evidence/fixed-sha.txt")
build baseline "$baseline" no > "$evidence/baseline-build.log" 2>&1 &
p1=$!
build fixed "$fixed" no > "$evidence/fixed-build.log" 2>&1 &
p2=$!
build baseline-encoder "$baseline" yes > "$evidence/baseline-encoder-build.log" 2>&1 &
p3=$!
build fixed-encoder "$fixed" yes > "$evidence/fixed-encoder-build.log" 2>&1 &
p4=$!
failed=0
for child in "$p1" "$p2" "$p3" "$p4"; do
    wait "$child" || failed=1
done
exit "$failed"
