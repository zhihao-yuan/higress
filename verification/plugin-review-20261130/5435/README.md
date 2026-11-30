# #5435 review 验证（2026-11-30）

工具调用排序只处理实际存在的条目。单条输入直接返回；连续索引最多探测 map 条目数，保留一次结果分配；稀疏输入收集非负索引，用 `slices.Sort` 排序。
不相关的 `isErrorResponse` 注释恢复为基线原样。

## 直接回归

`TestToolCallOrder` 直接断言连续、乱序、逆序、稀疏、混合负数和全负索引；比较完整 ToolCall（ID、类型、函数名、参数及索引），重复 20 次检查 map 迭代顺序影响。
`TestToolCallMaxIndex` 覆盖平台最大 int。空 buffer/空 map 也有覆盖。

## 原生辅助函数基准

同一台 macOS/amd64、Intel i5-1038NG7、Go 1.24.4，原版与修复版**串行**运行，`GOMAXPROCS=1`，每项 5 次、每次 200 ms，以下为中位数。
基准命名直接给出索引，不再使用 dense/sparse 或 `map[bool]string`。

| 索引 | 原版 ns/op | 修复 ns/op | 原版 → 修复 allocs/op |
|---|---:|---:|---:|
| single/index-0 | 167.8 | 125.4 | 1 → 1 |
| single/index-1 | 156.4 | 129.2 | 1 → 1 |
| single/index-10000000 | 55,209,394.0 | 122.0 | 1 → 1 |
| multi/indexes-0-1-2 | 298.8 | 148.9 | 1 → 1 |
| multi/indexes-0-2-10000000 | 64,743,995.0 | 323.9 | 1 → 2 |

单工具都是 80 B/op，连续三工具都是 224 B/op；稀疏三工具由 224 增为 248 B/op（2 次分配，额外索引切片）。
这是有意保留的取舍：普通单工具、连续索引不增加分配，高索引不再让耗时跟最大索引增长。
原始 5 次样本见 `tests/*-final-benchmark.log`，汇总见 `benchmark-summary.json`。宿主短基准有调度波动；这里不作统计显著性或生产 QPS/CPU/成本承诺。

## 真实网关

单工具索引 0、1、10000000；三工具 0/1/2、2/0/1、0/2/10000000。
每组插件/绕过路由各 3 次，原版 36 + 修复 36 = **72 次**。
全部 HTTP 200，客户端收到的 SSE 与上游逐字节相同；日志工具按索引升序，ID、类型、函数名和参数都正确。
Wasm crash/rebuild/fail-open skip 计数为 0，容器/端口/线程清理通过。
高索引是合成边界输入，不声称常见模型会这样返回，也没有测试同 worker 并发影响。

`runtime/*/identity.json` 的源码绑定按模块哈希和提交后重建结果补齐；克隆脚本曾把原版 source_sha 留在修复版元数据里，原值保存在 `original_recorded_source_sha`。
当前 `verify.py` 按 variant 选择源码 SHA，未改变输入、请求、断言或网关配置；证据里的原始 harness hash 对应实验当时脚本。

Go 原生/宿主套件和直接回归通过。此前整个 SDK Wazero 套件超时的情况没有列为通过项；本轮使用真实 Envoy/V8 加载完整 Wasm 验证。

## 复跑条件

macOS/amd64，Go 1.24.4，Python 3.9+，Docker Desktop，可访问 GitHub 和网关镜像仓库。
网关镜像固定为 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`。
单 worker、1 CPU、768 MiB，`fail_open=false`。上游是本地固定 HTTP 服务，没有调用真实模型。

`manifest.json` 记录完整源码 SHA、Go 构建参数及受测 Wasm SHA-256。源码提交后重建的修复模块与实际受测模块逐字节相同。
Wasm 二进制不提交；`build.py` 从个人 fork 按完整源码 SHA 拉取并构建，校验两个模块哈希。
源码历史基线也用 Go 1.24.4 构建，未修改其依赖文件。

下载本目录对应的压缩包和 `.sha256` 文件（PR 中给出固定 commit URL），先运行 `shasum -a256 -c <包名>.sha256`，再解压。
进入解压后的插件目录运行 `shasum -a256 -c SHA256SUMS`，可校验脚本、配置、原始输入输出和日志。
本目录中的相对链接和压缩包均随证据 commit 固定，不需要访问本机路径。

日志中的本机路径前缀已替换为 `<home>` / `<review-lab>`；HTTP `.body` 和控制实验 `.raw` 保持字节不变。
端口、容器名及挂载路径由脚本重新生成，`commands.json` 保留当时执行的命令，不能直接拿脱敏路径执行。
`runtime/*/cleanup.json` 记录容器、端口、HTTP 服务线程的清理结果；Wasm 错误计数见 `stats.txt`。

```sh
python3 build.py
```

用 `GO_BINARY` 可指定 Go 1.24.4 可执行文件路径。每次网关复跑使用全新的 label，避免覆盖历史结果。

```sh
python3 verify.py baseline rerun-baseline
python3 verify.py fixed rerun-fixed
```

源码模块中运行回归和原生基准：

```sh
GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '/go$' -timeout=2m ./...
GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '^TestToolCall(Order|MaxIndex)$' -count=1
GOMAXPROCS=1 GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '^$' -bench '^BenchmarkToolCallOrder$' -benchmem -benchtime=200ms -count=5 -cpu=1
```

复跑原版基准时，将本目录 `tool_call_order_test.go` 复制到基线模块后，仅运行最后一条基准命令。
不要在原版运行 MaxIndex 测试，原版按最大索引扫描可能无法及时结束。

公开的 `build.py` 已实际从 GitHub 按 SHA 拉取两份源码并成功重建、校验两个模块；输出见 `tests/source-fetch-rebuild.log`。版本检查固定 `GOTOOLCHAIN=local`，避免受外层仓库 go.mod 的自动工具链切换影响。
