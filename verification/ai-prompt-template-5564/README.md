# ai-prompt-template 未知模板验证

我把缺失键判断放在原来的模板展开分支内。请求同时带 `template` 和 `properties` 且键未命中时，网关直接回 400，不再把空正文发给上游。缺 `properties` 或关闭模板时继续按原规则处理。已配置的对象、数组和空名键也保留原来的 `String()` 查找方式。[Proposal 批准](https://github.com/higress-group/higress/issues/5533#issuecomment-7933000259) · [Design 批准](https://github.com/higress-group/higress/issues/5564#issuecomment-7933007984)

## 测试条件

- 基线 `6bfed3cca17398308f2ffda19337a876aa5520af`，版本 `2.0.4`。修复 `2eaabbc236a978caaaec21fd0e788f57f0ad5694`，版本 `2.0.5`。
- Go 1.24.4，gjson 1.18.0，proxy-wasm-go-sdk `v0.0.0-20251103120604-77e9cce339d2`。
- macOS／x86_64 上的 Docker Desktop，Gateway v2.2.5 镜像 `sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8、1 worker、1 CPU、768 MiB，`fail_open: false`。
- `gw-error-format` 来自同一基线提交，两版串联用的都是同一份 formatter Wasm。

| 模块 | Wasm SHA-256 |
| --- | --- |
| Baseline | `a0f468f82e9ca7acdad4c585a2cd6af3cdc503766c6c85d229ff167bae6c4a60` |
| Fixed | `822c85235476ba024d602ade546bcca19ee367d7ceb6f452ec136ac1b41dc8a2` |
| Formatter | `af10c93f931e195d6d514ce4c2da0bd10b2b114667aa131bd6a199a19144a538` |

`WASM_FILE_PATH=<module.wasm> go test -mod=readonly -count=1 -v ./...` 及 `go vet -mod=readonly ./...` 两版均通过。新版的 23 个边界用例分别在 Go 宿主和编译 Wasm 上运行，校验 Action、原始正文、固定响应和 detail、告警转义及每请求计数。用例同时用于真实网关，插件配置按紧凑 JSON 传给网关，便于比较实际字节。[输入](template_lookup.json) · [基线输出](baseline-build.log) · [修复版输出](fixed-build.log)

## 真实网关结果

两版各跑两轮新实例。每轮 23 组模板请求分别走插件和旁路，加上 8 次 formatter 对照，共 54 次。四轮共 216 次请求。

- 原版独立运行时，10 组进入展开且查不到键的请求均带空正文到上游，由夹具返回 422。新版每组直接回 HTTP 400、`application/json`，固定正文 138 字节，末尾没有换行，SHA-256 为 `7246169ab4f15504f6630f6443e108bc3ef91648a700d3e6a843886595b80891`，上游收包数为零。
- 已配置的名字、未带 `properties`、关掉模板处理、普通请求，以及旁路的响应和上游收到的字节均与原版一致。显式配置但展开为空的请求仍原样走原分支，由上游夹具返回 422。
- 新版每轮的 `wasmcustom.ai_prompt_template_unknown_template_total` 均从 0 到 14，其中 10 个是独立用例、4 个来自串联。记录了每次请求前后计数，只有未命中请求加 1。告警中的引号、反斜杠和换行都经过转义，计数器不按模板名分标签。
- Envoy 访问日志记录的原始 detail 后缀为 `ai-prompt-template.unknown_template`。Gateway 会给它加 `via_wasm::<filter-name>::` 前缀，原始日志保留了完整值。四轮 Wasm crash/fail-open 计数为零，容器、端口和测试上游均已清理。

## gw-error-format 串联

匹配规则使用 400 和该固定正文，把状态改成 409、正文改为 `{"formatted":"fixture"}`。不匹配规则使用 418。模板插件返回的本地响应在 formatter 排在前面时可被匹配规则改写；顺序反过来时，客户端仍收到原样 400。两种顺序都没有上游请求，原始 detail 都保留。另用路由器直接返回 400 做正向对照，两种顺序的 formatter 都可改写这条响应，确认它确实在运行。[串联汇总](formatter-table.md)

## 复跑

将脚本、输入、Envoy 模板和 SHA 文件复制到可写的新目录，运行时目录内应没有 `runtime/`，Higress checkout 应包含两个提交。

```sh
sh rerun.sh /path/to/higress
```

每轮的 `results.json` 含实际请求、上游收包、响应状态、相关头、正文和哈希。`filter-order.json` 记录滤镜顺序，`commands.json`、`envoy-*.log`、`wasm-stats.txt`、`counter.json` 和 `cleanup.json` 保留实际执行和清理记录。[运行目录](runtime) · [汇总](summary.json) · [证据文件哈希](SHA256SUMS)
