# #5431 提交身份修正后的核对

把提交身份改回了此前已经关联到 GitHub 的邮箱。原 head `292741412e52b52a43d2942139f9836cfcb8b8c8`，修正后的 head `2f248bca7f44987dfd1d6be78cbc9bddcfd6f96a`，Git tree 均为 `28fc6bea7ffb8a5110293941180ce25612a3aaa7`，源码、测试和配置逐文件一致。

从新 head 导出 transformer Go 模块，用 Go 1.24.4 重建和复跑定向回归：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
cmp "$wasm" "$previous_wasm"
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestRenameThroughPluginConfig$' -count=1 -v -timeout=5m ./...
```

重建产物与此前完成 Go/Wasm 全套和真实网关验证的模块逐字节一致，Wasm SHA-256 为 `860ca0cb857009935bdeb979c89b506e0795a6f7975dc179c30187c4fc52c414`。本次 Go 和 Wasm 定向回归均通过，见 `targeted.log`。
