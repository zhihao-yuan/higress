# 三条 Proposal 的补充核对（2026-12-15）

这里只放原版复现、局部试验和待审核规划，没有插件修复版，也没有把试验算作实现验证。

基线源码 `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51`，相关三个文件与本次核对的 main `6bfed3cca17398308f2ffda19337a876aa5520af` 无差异。固定 Go 1.24.4 / macOS amd64 / gjson 1.18.0。沿用上轮构建的原版 Wasm，哈希在各轮 identity.json。Gateway 镜像固定为 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8、1 worker、1 CPU、768 MiB，fail_open=false。

## #5531

48-message 输入 34,957 B。Go 基准每项 5 次，表中为中位数（B 的一次采样多 5 B/op，原值保留）；ns/op 有明显噪声，不拿它承诺 Wasm 延迟收益。

| 试验 | B/op | allocs/op |
| --- | ---: | ---: |
| 原版 | 257960 | 30 |
| A：每字段一次 GetBytes，下传 Result | 217000 | 29 |
| B：仅两个 builder Grow(len(body)+512) | 146656 | 17 |
| C：A+B | 105696 | 16 |

A 的分配字节减少 15.88%，B 减少 43.15%，C 减少 59.03%。没有把单独协议识别的整个开销当作可消除收益。额外试过复用已物化的 Array，结果见 exploratory-array-reuse.log；它与 A 不是同一种写法，不混进上表。

14 个输入逐字节比较三种候选与原版：协议、Text、HasMultimodal、token 数和阈值两侧决定一致。覆盖工具/schema、两种 system 顺序、Anthropic 各 block、嵌套多模态、早期 image_url + 后期 tool_use。当前代码遇多模态提前返回时 Text 是空串，夹具锁定这个实际行为；不把它改成已写入 builder 的前缀。

真实原版 Wasm 的 48-message 日志：

| 新实例 | extract_ms | encode_ms | total_ms | extract/total |
| --- | ---: | ---: | ---: | ---: |
| info-1 / 1 | 7 | 146 | 153 | 4.58% |
| info-1 / 2 | 12 | 446 | 458 | 2.62% |
| info-1 / 3 | 23 | 326 | 349 | 6.59% |
| info-2 / 1 | 1 | 51 | 52 | 1.92% |
| info-2 / 2 | 2 | 80 | 82 | 2.44% |
| info-2 / 3 | 4 | 130 | 134 | 2.99% |

这里 total_ms 只是插件日志定义的 extract_ms+encode_ms，不含网络或整条请求耗时。info-1 启动期间运行过原生试验，info-2 未同时跑原生基准；本机负载和 JIT 噪声存在，按轮保留原值，不把它包装成受控性能对比。占比约 1.9%～6.6%，只能支持“抽取占比较小、先减少分配”，不支持整条请求有同幅度加速。候选 Wasm 的行为和性能还要在审批后同口径验证。

## #5532

原版每轮 24 次请求：短文本、超限文本、48-message、多模态，各含插件/旁路三次。两轮 info 的请求窗口各有 39 行容器日志，其中阶段日志 33 行（84.6%），另有 6 行 blocked。两轮 `[aicl]` 阶段行分别为 10074 / 10064 字节。普通/超限文本各三条阶段日志，多模态两条。若只把前两条降为 debug，预计这组输入的阶段行从 33 降到 9；这是按拟议级别推算，尚非修复版实测。

warning 轮次阶段日志 0 行；全局 warning + `wasm:debug` 轮次阶段日志 33 行，另有 3 条多模态 debug。每轮状态、上游正文、超限错误体与其他级别一致，超限不转发。清理记录均通过。

这个 fixture 只加载一个插件，未配置访问日志；39 行是排除启动日志后的容器输出，不代表生产整体日志占比。我没有生产日志级别或账单证据。默认 warning 不输出这几条 info，优化只适用于启用 info 的部署。`wasm:debug` 会打开所有 Wasm 插件的 debug；`[aicl]` 可筛阶段日志，现有 `blocked:` 没这个前缀，需要另行筛选。

## #5533

原版跑两轮，每轮 66 次请求，共 132 次，均核对上游收包。包含未知名、空串、null，在有/无 properties 时的对照，以及 properties:null、缺 template、已知名、禁用和普通请求。

没有 properties 时，未知名/空串/null 都原样透传；两个字段都存在且查不到键时，原版转发空 body，本地测试上游返回 422。properties:null 也进入展开分支。后续 400 只限定在这条查找失败路径，其他路径保持原状。未运行任何修复版。

## 复跑

先按基线提交导出 ai-context-limit 模块到 probe/，执行 prepare.sh 下载词表，SHA-256 应为 `446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d`。将这里的 review_comparison_test.go 放到模块中；prepare_probe.py 生成其余试验函数和夹具。

```sh
python3 prepare_probe.py
cd probe
GOTOOLCHAIN=local go test -run '^TestReviewEquivalence$' -v ./...
GOTOOLCHAIN=local go test -run '^$' -bench '^BenchmarkReviewComparison$' -benchmem -benchtime=250ms -count=5 ./...
```

网关 runner 沿用前一份证据目录的 artifacts/ 与 envoy-template.json，原版模块构建命令也在前一份 README。当前目录放在其子目录中，保持 ROOT.parent 路径关系；Wasm 二进制不入库。

```sh
python3 prepare_runtime.py
python3 observe-review.py ai-context-limit new-info-1
python3 observe-review.py ai-context-limit new-info-2
python3 observe-review.py ai-context-limit new-warning --level warning
python3 observe-review.py ai-context-limit new-wasm-debug --level warning --component wasm:debug
python3 observe-review.py ai-prompt-template new-boundaries-1
python3 observe-review.py ai-prompt-template new-boundaries-2
```

runtime/ 保留配置、每次发送和上游收到的正文、状态/body、日志、stats、命令和清理记录。所有样本共 228 次请求，6 个实例均已删除，监听端口关闭。SPEC 和 Design 是待确认草稿，不能当作维护者批准记录。
