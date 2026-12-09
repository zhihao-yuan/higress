# model-router 修复对照

基线 `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51`，修复 `763c97e09500800f8cdc277ba42259d4778aca2d`。
基线 Wasm SHA-256 `b9ca96b4dcad7f7899fc3902cb3fa7a111b834764aefe631ae6772aa2a9026df`。
修复 Wasm SHA-256 `b408f086ca20a0faa5542752cb4e70e13288113430915a666193331d7788e39b`。
完整 Go/Wasm 套件 ok  	model-router	128.221s。最终提交重建模块与受测模块逐字节一致。网关共 270 次请求，清理通过。

原版自动选模缺少供应商头，修复版应用配置。10 条路由配置乘 3 种输入，覆盖已有头、同名头后写 provider、默认头、无前缀、多斜线、未选模及禁用。JSON 构造或宿主更新失败时的尽力处理和不回滚行为见中英 README。

## 复跑

Go 1.24.7，macOS/amd64。分别进入两版插件 Go 模块。model-router 还需保留相对引用的 pkg/jsonbody。将修复版新增回归测试复制到基线模块，以相同用例验证原版。基线 request-validation 回归通过，另两条的修复预期在原版失败。构建后再运行测试。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestAutoRoutingProviderThroughPluginConfig$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

网关脚本分别为 baseline-gateway.py 和 fixed-gateway.py。分别放入独立目录，将各自 Wasm 按脚本文件名放好，并复制 envoy-template.json。从所在目录运行对应脚本，参数为新的轮次名。request-validation 用 request-validation.wasm，ai-statistics 用 statistics.wasm，model-router 用 model-router.wasm。所有 fixture 及断言随脚本保存。

```sh
python3 baseline-gateway.py rerun-1
python3 fixed-gateway.py rerun-1
```

镜像 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8，1 worker、1 CPU、768 MiB、fail_open=false。runtime 含实际命令、配置、请求响应、网关日志、错误计数和清理。文件摘要见 SHA256SUMS。
