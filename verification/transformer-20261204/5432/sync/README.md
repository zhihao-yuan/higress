# #5432 同步 main 后的核对

旧 head 的发布校验缺少上游已有的 `plugins/release/snapshots/2.2.7.json`。我将上游 main `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51` 合入 PR。旧 head 为 `b6fad1c03a6d68ecdaebc0ccc152ee56afba0fb7`，新 head 为 `0b050c2255050ab4b376b68ad88757b60bb0f542`。

在 transformer 插件目录里，两版只有上游的 `VERSION` 有变化。当前 PR 相对 main 的文件见 `pr-paths.txt`。

用 Go 1.24.4 重建 Wasm，再跑定向回归：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
cmp "$wasm" "$previous_wasm"
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestJSONDedupe' -count=1 -v -timeout=5m ./...
```

新模块和之前完成 Go/Wasm 全套和真实 Envoy 验证的模块逐字节一致，SHA-256 为 `e8b9267d69cd198f5c168413b027e99ff7eb308cbc4a9312c7576a1eee948d40`。同步后 Go/Wasm 定向回归和精确比较的两个 Go 用例均通过，见 `targeted.log`。
