# #5431 同步 main 后的核对

上游 Managed C++ verification 第一次在旧 head 缺少 `tools/hack/cpp-managed-matrix.py`。同步 upstream/main `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51` 后，PR head 是 `292741412e52b52a43d2942139f9836cfcb8b8c8`。

和前一次验证的 `bf79dceea8bd02688c95a635c02a5e2a2ee827a5` 比，transformer 和本 PR 两个 conformance 文件中只有上游的插件 VERSION 更新。Go 源文件、测试和 conformance 用例相同。

从同步后 head 的 transformer 模块执行：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
cmp "$wasm" "$previous_wasm"
shasum -a 256 "$wasm"
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestRenameThroughPluginConfig$' -count=1 -v -timeout=5m ./...
```

重建 Wasm 与此前通过 Go/Wasm 全套和真实 Envoy 的模块逐字节一致。SHA-256 为 `860ca0cb857009935bdeb979c89b506e0795a6f7975dc179c30187c4fc52c414`。同步后的 Go/Wasm 定向回归也都通过，见本目录 `targeted.log`。
