# ai-statistics Design 批准后复核（2026-12-01）

[Design #5474 已获批准](https://github.com/higress-group/higress/issues/5474#issuecomment-7310274525)，我随后登记 [TASK-5474001](https://github.com/higress-group/higress/issues/5474#issuecomment-7310478127) 和 [TASK-5474002](https://github.com/higress-group/higress/issues/5474#issuecomment-7310480442)，再执行本轮复核。实现和原有实验早于这次批准；这份记录不将其认定为事前授权。

源码没有新增修改。当前 head `b8f4bcd796df84e8ea419b6a55c9c943198ceacf`；原版基线 `c4c537f37175befc375e65ba059e8df477dc52a4`。
[11月30日记录](https://github.com/zhihao-yuan/higress/blob/a78da0326e67489f234917bcc4b948cb9efbd3f7/verification/plugin-review-20261130/5435/README.md) 单独保留，不与本轮请求数相加。

## 工具链与构建

Go1.24.4，macOS/amd64，GOTOOLCHAIN=local、GOWORK=off。源码构建使用 `-mod=readonly -buildvcs=false -trimpath -buildmode=c-shared`，GOOS=wasip1、GOARCH=wasm。

- 原版 Wasm SHA-256：`01badfcda1f2de445f593484f4a1a689629e94cb4a6883a4d4280badba4246e4`。
- 当前 head Wasm SHA-256：`1c78482d564c665171b780856cbcb1c88c6a9190c6eb2a4e400dd48ee070b746`，与11月30日受测修复模块一致。
- `build.py` 本轮已实际按两份完整 SHA 从 GitHub 拉源码、构建并校验哈希；本地源码归档独立重建当前 head 也得到同一哈希。日志见 source-fetch-build.log 与 exact-head-build.json。
- Gateway 固定镜像：`higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`；单worker、1CPU、768MiB、fail_open=false、macOS Docker Desktop。

## 测试与原生基准

宿主套件、直接回归及构建通过。`single_negative` 已覆盖单元素负索引快路径，目标函数 `getToolCallsFromBuffer` 语句覆盖率100%。nil/空、负索引、混合索引、连续/乱序/逆序、稀疏与最大 int 回归见 candidate-direct-coverage.log。没有把整个 SDK Wazero 套件列为通过项，实际 Wasm 运行由下面的 Envoy/V8 测试单独检查。

原版和候选串行执行；GOMAXPROCS=1，每项5次、200ms，以下是本轮中位数，原始25+25个样本全部保留。

| 索引 | 原版 ns/op | 当前 head ns/op | B/op（原→新） | allocs/op（原→新） |
|---|---:|---:|---:|---:|
| single/index-0 | 150.0 | 287.4 | 80→80 | 1→1 |
| single/index-1 | 162.5 | 255.7 | 80→80 | 1→1 |
| single/index-10000000 | 40,952,559.0 | 196.3 | 80→80 | 1→1 |
| multi/indexes-0-1-2 | 245.8 | 359.9 | 224→224 | 1→1 |
| multi/indexes-0-2-10000000 | 67,480,883.0 | 572.9 | 224→248 | 1→2 |

常见索引分配次数保持一次；稀疏三工具增加索引切片，Go1.24.4 下为248B/op、2allocs/op。不同 Go 版本可能改变逃逸分析和分配结果。
本轮常见索引耗时高于原版，不能据此写成所有场景都更快；大索引不再扫描千万个空位这一结论由源码边界及对应样本支持。短基准有调度和主机负载波动，本轮不作统计显著性、生产吞吐或成本承诺。

## 新增72次真实 Gateway 请求

六组固定输入：单工具0、1、10000000；多工具0/1/2、2/0/1、0/2/10000000。每组插件/旁路各3次，原版36+候选36=72次。

全部HTTP200；客户端SSE与固定上游逐字节一致。工具日志按索引升序，index、ID、type、函数名和完整参数一致（index0依现有omitempty省略）。每版上游到达36次，与发出请求ID逐一吻合。两版crash/rebuild/fail-open skip计数均0。临时容器、服务线程与端口清理全部通过。

这是固定HTTP SSE上游，不是实际模型调用；未验证Redis、同worker并发或生产性能。逐组请求、响应样本、访问日志、配置、指标与清理记录在 runtime/，独立核对脚本是 verify_recorded.py。

## 复跑

需要 Git、Python3、Docker Desktop、Go1.24.4。Docker需在PATH，可用GO_BINARY指定Go。

```sh
python3 build.py
python3 verify.py baseline fresh-baseline
python3 verify.py fixed fresh-fixed
```

这会使用新label并另存结果；已保存的 approved-recheck-* 不覆盖。脚本对请求和Docker命令设置超时，并在finally中清理本轮资源。

在当前源码的插件模块中执行（命令退出码与实际时间见 check-commands.json）：

```sh
GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '/go$' -count=1 -timeout=2m ./...
GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '^TestToolCall(Order|MaxIndex)$' -count=1 -coverprofile=/tmp/ai-statistics-tool-order.cover -v
GOTOOLCHAIN=local go tool cover -func=/tmp/ai-statistics-tool-order.cover
GOMAXPROCS=1 GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '^$' -bench '^BenchmarkToolCallOrder$' -benchmem -benchtime=200ms -count=5 -cpu=1
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o /tmp/ai-statistics-review.wasm .
git diff --check
```

原版只复制 tool_call_order_test.go 后运行最后的benchmark命令，**不要在原版运行MaxIndex回归**。
保存记录可用 `python3 verify_recorded.py` 复核72个请求、完整工具信息、模块绑定、覆盖率、5次基准及清理，`shasum -a256 -c SHA256SUMS` 校验文件完整性。
Wasm二进制不提交。日志中仅本机路径替换为占位符，HTTP .body字节不修改；端口和容器名按运行动态生成。
