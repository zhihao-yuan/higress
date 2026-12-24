# ai-context-limit 阶段日志验证

我按方案 2 把 `body_received` 与 `extract_done` 降到 debug，`encode_done` 和 `blocked:` 留在 info。中英 README 补了怎么查多模态旁路、过滤超限日志，以及怎么临时开关 Wasm debug。[设计确认](https://github.com/higress-group/higress/issues/5574#issuecomment-7934025183)

## 源码和产物

- 基线 `6bfed3cca17398308f2ffda19337a876aa5520af`，插件 `1.0.1`。
- 网关实际挂载的是 `bd6717358d399949a41d44e178781717080b55b8` 构建的插件 `1.0.2`。根据异常结果补了两份 README，PR 最终提交为 `00c8c5284af7f59faa755158d65937816888da0f`。重新构建正常和故障词表两份 Wasm，用 `cmp` 逐字节确认和网关实际挂载的文件一致。[最终产物对照](final-wasm-compare.log)
- Go 1.24.4，macOS / x86_64，Docker Desktop Linux/x86_64。
- Gateway v2.2.5 `sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8，1 worker、1 CPU、768 MiB、`fail_open: false`。

| 模块 | Wasm SHA-256 |
| --- | --- |
| baseline | `2f69db1a66d43fa27cca2e197c09ac0025482b047ab386df7209f08db3002aca` |
| fixed | `af1315b7c8e6cdae3576d02976b279dae64826d586451a3b34d0c684e8062ad2` |
| baseline，故障词表 | `61a8e989ad33464c7273159f3d80ba1f08105bd4af1877a0833f495e10763f9d` |
| fixed，故障词表 | `b6887cbd54e8cc54d706b4c56141a57c48a9870febcf971279902ec1ba659d4a` |

两版 `go test -mod=readonly -count=1 -v ./...`、`go vet -mod=readonly ./...` 和 Wasm 构建均通过。静态对照会检查 `main.go` 只有两处日志级别和注释发生变化，也会检查版本与中英 README 的排障说明。[静态检查](static.log) · [基线构建](baseline-build.log) · [修复版构建](fixed-build.log)

## 网关对照

沿用原版夹具里的短文本、超限文本、48-message 和多模态四组输入，阈值 128、`buffer_ratio=1`。每组走插件、旁路各 3 次，每轮 24 次。两版在 info、warning、warning 加 `wasm:debug` 各跑两轮新实例，共 288 次请求。请求 ID 用于逐请求核对标签和级别。统计的字节数按匹配到的完整日志行和换行符计算，排除访问日志与启动日志。每轮的 VM ID 都相同，便于用同一口径比较本轮字节数。

在 info 下，两版每轮都是 9 条 `encode_done` 和 6 条 `blocked:`。两条诊断各从 12 条变成 0 条，插件阶段行合计 33→9，算上超限行为 39→15。48-message 夹具本身也超限，所以超限文本和 48-message 各贡献 3 条 `blocked:`。多模态在新版 info 下没有阶段日志。在 warning 下，两版都没有这些日志；打开 `wasm:debug` 后，两条诊断和多模态 debug 都可以看到。每个旁路请求的插件日志计数为零。

同一输入在两版三档下的客户端状态、选定响应头、响应字节、上游收到的正文均一致。对照时还核对了可见的 token 估算、阈值、阻断决定与两条诊断的原始字段。日志的耗时数字保留在原始输出里。SDK 的 `LogDebugf` 仍先格式化再交给宿主过滤，本轮结果用于说明日志量。见 [标签和字节汇总](runtime-table.md)、[请求和日志](runtime)。

## 编码器异常

我在两份单独生成的测试模块里用一行无效的 BPE 内容触发初始化失败。正常测试模块与发布源码继续使用原词表。两版都在 warning 和 info 各跑一次、每次 6 个请求，验证请求仍能到上游，以及回调运行时的 `token encoder not initialized` 仍为 error。两版都在 info 档的 stderr 里记录为 `[info][wasm]`，并且在 warning 档没有这条启动提示。它虽然由插件写 stdout，Gateway v2.2.5 实际以 Wasm info 捕获。两档的请求处理仍各有三条 encoder error。

正常和异常对照的网关容器、端口与上游线程都已清理。所有正常及故障夹具的 Wasm crash/fail-open 计数为零。见各轮 `wasm-stats.txt` 和 `cleanup.json`。

## 复跑

将脚本、两个源码 SHA 和模板日志配置复制到可写的新目录。运行脚本时目录中应没有 `runtime/`，Higress checkout 应包含基线和修复提交。全部命令保存在脚本、构建输出和各轮 `commands.json`。

```sh
sh rerun.sh /path/to/higress
```

[执行记录](runtime.log) · [结构化汇总](summary.json) · [证据文件哈希](SHA256SUMS)
