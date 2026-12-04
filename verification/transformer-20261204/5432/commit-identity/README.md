# #5432 提交身份修正后的核对

把提交身份改回了此前已经关联到 GitHub 的邮箱。原 head `b01ee1f4479217bf12d90060f4817f954691eb1f`，修正后的 head `b6fad1c03a6d68ecdaebc0ccc152ee56afba0fb7`，Git tree 均为 `0aaecb5961f268dbd14b169fab374bf97e4bea37`，源码、测试和配置逐文件一致。

从新 head 导出 transformer Go 模块，用 Go 1.24.4 重建和复跑定向回归：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
cmp "$wasm" "$previous_wasm"
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestJSONDedupeThroughPluginConfig$' -count=1 -v -timeout=5m ./...
```

重建产物与此前完成 Go/Wasm 全套和真实网关验证的模块逐字节一致，Wasm SHA-256 为 `e8b9267d69cd198f5c168413b027e99ff7eb308cbc4a9312c7576a1eee948d40`。本次 Go 和 Wasm 定向回归均通过，见 `targeted.log`。
