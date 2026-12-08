# Higress 插件探索记录

源码固定为 higress-group/higress @ fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51。Go 1.24.4，macOS/amd64。网关用 Higress v2.2.5 的固定镜像 digest，Envoy V8，1 worker、1 CPU、768 MiB、fail_open=false。上游是本地 HTTP fixture。

## 复跑

从上面的提交导出两份模块，分别进入 `plugins/wasm-go/extensions/ai-context-limit` 和 `plugins/wasm-go/extensions/ai-prompt-template`。前者先按该模块的 `prepare.sh` 准备词表，并核对 `build-SHA256SUMS`。把各自产物放进证据目录的 `artifacts/<插件名>.wasm`。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
```

把 `exploration_test.go` 临时复制到 `ai-context-limit` 模块目录，测量原样的抽取与协议识别函数。

```sh
GOTOOLCHAIN=local GOWORK=off GOARCH=amd64 go test -mod=readonly -run '^$' -bench '^BenchmarkExplorePromptExtraction$' -benchmem -benchtime=250ms -count=5 .
```

在证据目录运行相同 fixture。轮次名要未被使用。

```sh
python3 observe.py ai-prompt-template rerun-1
python3 observe.py ai-prompt-template rerun-2
python3 observe.py ai-context-limit rerun-1
python3 observe.py ai-context-limit rerun-2
```

`runtime/` 包含实际配置、输入、上游收到的正文、响应、网关原始日志、stats 和清理结果。阶段日志只统计 `[aicl]` 行。字节数是 Envoy 容器日志文本大小，用于说明日志量。

模板共 48 次请求，6 次未知模板转发空请求体。上下文插件共 24 次请求，两轮合计 36 条阶段日志，原始日志共 11,088 字节。原生抽取基准见 extraction-bench.log。
