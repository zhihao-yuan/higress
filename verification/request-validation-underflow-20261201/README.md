# request-validation 下溢数字处理开销：探索记录（2026-12-01）

当前社区源码 `1fda0ef603d4180d9cb91d02215a1adcfadcdaa6` 的原版插件会接受这些下溢数值并归零，但归零前会先通过 `big.Rat.SetString` 展开较大的分母。
这份记录只确认原版的额外计算开销，尚未实现修复，不作为修复验收。

## 固定环境

- macOS/amd64，Go 1.24.4，SDK v1.2.1；源码和文件哈希见 `manifest.json`。
- 完整 Wasm 加载到 Gateway v2.2.5 / Envoy V8；镜像固定摘要见 manifest。当前 main 对应 v2.2.8 源码，此处没有声称验证完整 v2.2.8 镜像。
- 每轮新建独立网关，单 worker、1 CPU、768 MiB、fail_open=false。本地固定 HTTP 服务回显原始请求字节；没有模型、向量库或 Redis 调用。
- body schema 要求 value 为 number 且 minimum=0；被测正常请求全部200，客户端收到上游原始请求字节。负数 -1 在插件路由被422拒绝，未到达上游；旁路返回200。

## 两轮结果

每种数据、每条路由每轮5次，下面是 Envoy访问日志 duration 的中位数，单位毫秒：

| value | 第1轮旁路 | 第1轮插件 | 第2轮旁路 | 第2轮插件 |
|---|---:|---:|---:|---:|
| 0 | 4 | 6 | 2 | 3 |
| 1e-400 | 2 | 3 | 1 | 2 |
| 1e-100000 | 2 | 32 | 1 | 26 |
| 1e-1000000 | 3 | 1389 | 1 | 830 |

`{"value":1e-1000000}` 仅20字节。两轮共84次正式请求，另4次预热；总计88次中86次200、2次预期422。
正式请求包含80次正常数字对照，以及4次负数 schema 控制。所有200响应正文与上游账本逐字节一致；两轮 Wasm crash/rebuild/fail-open skip 均0，清理均通过。
绝对耗时受宿主调度影响；这里只说明相同小请求增加负指数后出现额外开销，不把 duration 直接当纯CPU时间或生产QPS，也没有验证同worker并发影响。

## 原生探针

`native_probe.go` 直接提取原版 decodeJSON、normalizeJSONNumbers、normalizeJSONNumber，函数体哈希与来源见 manifest；没有替换函数逻辑。
每组5次，以 runtime.MemStats.TotalAlloc 的差值观察孤立进程的平均总分配。`numeric-cost.json` 中，1e-1000000 约5.5MiB/次，最后仍为0；不是网关峰值内存或RSS测量，也不是严格性能基准的统计显著性结论。

```sh
GO111MODULE=off GOTOOLCHAIN=local GOWORK=off go run native_probe.go
```

## 复跑

Python3、Docker Desktop、Git、Go1.24.4；本机 Docker 可执行文件为 /usr/local/bin/docker，脚本显式使用该路径。使用 GO_BINARY 可以指定 Go1.24.4。
Wasm不提交，先从固定官方源码重建并校验哈希：

```sh
python3 build.py
python3 -u verify_gateway.py recheck-1
python3 -u verify_gateway.py recheck-2
```

每轮使用新 label。脚本使用新容器名和动态端口，只清理自己创建的容器、固定上游线程和端口；已有服务不在清理范围。
`runtime/*/envoy.json` 保存实际受测配置，`plugin-config.json` 保存schema，`.body` 保存原始字节，`results.json` 与 `fixture-events.json` 是请求/上游账本，`stats.txt` 和 `envoy.log` 是指标及完整日志，`cleanup.json` 是清理结果。
公开根模板仅把脚本每次必定覆盖的插件默认名称和配置改为 request-validation 示例；受测实际配置未变。原生探针保留原文件许可头。文本日志中的本机路径已脱敏，HTTP body文件未做文本换行处理。

## 计划边界

这是合成边界输入的性能优化机会，不声称线上常见请求已经故障。
已有对异常指数、溢出数值的拒绝策略保持原样；不以此要求接受原先被拒绝的超限数字。后续设计需兼顾这些边界、精度与各类schema行为，避免仅为提前归零绕过原有保护。
需求和设计获确认后再实施修复；当前只有原版与旁路对照。
