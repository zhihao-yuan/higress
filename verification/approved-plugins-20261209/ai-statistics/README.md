# ai-statistics 修复对照

基线 `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51`，修复 `c9b576e6e098bd6a5af88fe40d1aad1dcfedc1d7`。
基线 Wasm SHA-256 `1c78482d564c665171b780856cbcb1c88c6a9190c6eb2a4e400dd48ee070b746`。
修复 Wasm SHA-256 `6c5f38cb9ad481297ca263352b82710ddadf5ecdb3537d5f76d4cc85b9b045d4`。
完整 Go/Wasm 套件 ok  	ai-statistics	285.515s。最终提交重建模块与受测模块逐字节一致。网关共 216 次请求，清理通过。

原版复现初始对象与 delta 拼接。修复版用完整有效对象分片优先，无有效对象分片回退初始对象。12 类网关 fixture 包含两工具块、17 字节切分、初始 input 有无及异常分片、无参数工具和 OpenAI 对照。所有客户端 SSE 均与上游逐字节一致。初始 {} 的异常分片与无参数工具在 arguments 上无法区分。

## 复跑

Go 1.24.4，macOS/amd64。分别进入两版插件 Go 模块。model-router 还需保留相对引用的 pkg/jsonbody。将修复版新增回归测试复制到基线模块，以相同用例验证原版。基线 request-validation 回归通过，另两条的修复预期在原版失败。构建后再运行测试。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestClaudeStreamingToolArgumentsThroughPluginConfig$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

网关脚本分别为 baseline-gateway.py 和 fixed-gateway.py。分别放入独立目录，将各自 Wasm 按脚本文件名放好，并复制 envoy-template.json。从所在目录运行对应脚本，参数为新的轮次名。request-validation 用 request-validation.wasm，ai-statistics 用 statistics.wasm，model-router 用 model-router.wasm。所有 fixture 及断言随脚本保存。

```sh
python3 baseline-gateway.py rerun-1
python3 fixed-gateway.py rerun-1
```

镜像 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8，1 worker、1 CPU、768 MiB、fail_open=false。runtime 含实际命令、配置、请求响应、网关日志、错误计数和清理。文件摘要见 SHA256SUMS。
