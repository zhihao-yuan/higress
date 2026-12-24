#!/bin/sh
set -eu
repo=$(git -C "$1" rev-parse --show-toplevel)
scratch=$(CDPATH='' cd -- "$2" && pwd)
evidence=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
export GOTOOLCHAIN=go1.24.4 GOWORK=off

build() (
    set -x
    variant=$1
    sha=$2
    plugin=$3
    mkdir "$scratch/$variant"
    git -C "$repo" archive "$sha" "plugins/wasm-go/extensions/$plugin" > "$scratch/$variant.tar"
    tar -xf "$scratch/$variant.tar" --strip-components=4 -C "$scratch/$variant"
    cd "$scratch/$variant"
    go version
    GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$scratch/$variant.wasm" .
    shasum -a 256 "$scratch/$variant.wasm"
    if [ "$variant" != formatter ]; then
        WASM_FILE_PATH="$scratch/$variant.wasm" go test -mod=readonly -count=1 -v ./...
        go vet -mod=readonly ./...
    fi
)

baseline=$(cat "$evidence/base-sha.txt")
fixed=$(cat "$evidence/fixed-sha.txt")
if [ "${3:-}" = fixed ]; then
    build fixed "$fixed" ai-prompt-template > "$evidence/fixed-build.log" 2>&1
    exit
fi
build baseline "$baseline" ai-prompt-template > "$evidence/baseline-build.log" 2>&1 &
p1=$!
build fixed "$fixed" ai-prompt-template > "$evidence/fixed-build.log" 2>&1 &
p2=$!
build formatter "$baseline" gw-error-format > "$evidence/formatter-build.log" 2>&1 &
p3=$!
failed=0
for child in "$p1" "$p2" "$p3"; do
    wait "$child" || failed=1
done
exit "$failed"
