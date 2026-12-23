#!/bin/sh
# Run from a fresh copy of the evidence directory and a checkout containing both commits.
set -eu
set -x
repo=$(git -C "${1:?pass the Higress checkout path}" rev-parse --show-toplevel)
evidence=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
module=plugins/wasm-go/extensions/ai-context-limit
baseline=fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51
fixed=$(cat "$evidence/fixed-sha.txt")
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export GOTOOLCHAIN=go1.24.4 GOWORK=off

for version in baseline fixed; do
    revision=$baseline
    if [ "$version" = fixed ]; then revision=$fixed; fi
    mkdir "$scratch/$version"
    git -C "$repo" archive "$revision" "$module" > "$scratch/$version.tar"
    tar -x -C "$scratch/$version" --strip-components=4 -f "$scratch/$version.tar"
    (
        cd "$scratch/$version"
        sh ./prepare.sh
        printf '%s  %s\n' 446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d bpe/o200k_base.tiktoken | shasum -a 256 -c
        go version
        go test -mod=readonly -count=1 -v ./...
        go vet -mod=readonly ./...
        GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$scratch/$version.wasm" .
        shasum -a 256 "$scratch/$version.wasm"
    ) > "$evidence/$version-build.log" 2>&1
done

mkdir "$scratch/probe"
for file in go.mod go.sum config.go main.go tokenizer.go extract.go; do
    cp "$scratch/fixed/$file" "$scratch/probe/"
done
cp -R "$scratch/fixed/bpe" "$scratch/probe/"
cp "$evidence/extraction_comparison_test.go" "$scratch/probe/"
python3 "$evidence/prepare_probe.py" "$scratch/baseline/extract.go" "$scratch/probe/baseline_extract_test.go"
python3 "$evidence/fixtures.py" "$scratch/probe/fixtures.json"
(
    cd "$scratch/probe"
    go test -mod=readonly -run '^TestExtractionEquivalence$' -count=1 -v
) > "$evidence/equivalence.log" 2>&1
(
    cd "$scratch/probe"
    go test -mod=readonly -run '^$' -bench '^BenchmarkExtract$' -benchmem -benchtime=150ms -count=5
) > "$evidence/benchmark.log" 2>&1
python3 "$evidence/run_gateway.py" "$scratch/baseline.wasm" "$scratch/fixed.wasm" > "$evidence/runtime.log" 2>&1
python3 "$evidence/summarize.py"
