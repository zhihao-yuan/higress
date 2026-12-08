# #5430 两条 LOW 建议的复验

按 [Design #5510](https://github.com/higress-group/higress/issues/5510) 和 12 月 8 日的两条行内建议，补已有字符串 append 回归，以及数组写回前的 JSON 合法性检查。

- 原 head `5fc4a8b2f3f4e0a41d78e065b0d820e630706094`，Wasm SHA-256 `ad8dc543f467472612a4be3055b7499159377e0bb953cf4c4cd57ea3f9f157d8`。
- 新 head `fc3ece97198fad7181590e58259cf8de1f2897b1`，Wasm SHA-256 `fa885d9d336ebb188b5b091289316c378325b4162fc497c2b37895e3bd873004`。

同一份新增回归放到两版，Go 和 Wasm 均通过。原 head 的字符串处理已有正确结果。新 head 的完整插件套件通过（296.165s）。真实 Envoy 两轮共 72 次请求，包含字符串、数组、对象、大数、空数组、null 及缺失键。每轮都检查请求和响应的精确片段，另有旁路对照。新增字符串用例要求 `{"obj":"abc"}` 追加后为 `["abc","1"]`。全部 HTTP 200，运行时错误计数和资源清理见日志。

Go 1.24.4。分别从两版导出插件模块，在原 head 上覆盖同一份新 `json_number_test.go`。在模块目录执行以下命令，`$wasm` 指向各自的模块绝对路径。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestJSONBodyPreservesSourceFragments$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

完整实际命令、退出码和运行时间见 `commands.json`。把新模块命名为 `transformer-fixed.wasm` 放到本目录后复跑网关，选择新的轮次号。

```sh
python3 gateway.py . precision fixed 60
python3 gateway.py . precision fixed 61
```

镜像按 digest 固定为 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8，1 CPU、768 MiB、单 worker、fail_open=false。原始报文、配置、错误计数和清理在 `runtime/`。文件摘要见 `SHA256SUMS`。
