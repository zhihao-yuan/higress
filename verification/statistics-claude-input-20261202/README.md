# ai-statistics Claude工具参数日志复现（2026-12-02）

社区源码1fda0ef603d4180d9cb91d02215a1adcfadcdaa6，未修改生产实现。使用插件声明的Go1.24.4、GOOS=wasip1、GOARCH=wasm、buildmode=c-shared，完整参数见build-command.json。Wasm SHA-256为01badfcda1f2de445f593484f4a1a689629e94cb4a6883a4d4280badba4246e4。
独立build.py已从官方GitHub按完整SHA拉源码并重建出相同模块，输出在public-build-check.log。

真实Higress Gateway v2.2.5 / Envoy V8，镜像固定为higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299。macOS/amd64 Docker Desktop，单worker、1CPU、768MiB、fail_open=false。固定HTTP SSE上游，没有调用真实模型。

## 输入与结果

Claude content_block_start工具input={}，随后两个input_json_delta依次给出`{"city":`和`"Beijing"}`。正确参数应为`{"city":"Beijing"}`，日志却为`{}{"city":"Beijing"}`，无法解析成单个JSON值。输入模式参见[Claude官方流式文档](https://platform.claude.com/docs/en/build-with-claude/streaming#input-json-delta)。

七组输入：empty-standard、empty-fragmented（每17字节发送）、empty-dataonly、missing-standard（诊断）、complete-standard（完整input且无delta）、openai-standard、noop-standard（input={}且无delta）。每个新网关每组插件/旁路各3次，共42次；两轮总计84次。

- 18次带初始空input及后续参数delta的插件请求全部复现错误日志。
- 24次正常插件对照均正确，其中无参工具仍记为{}，不能简单删除所有初始input来修复。
- 42次旁路不生成ai_log；84次HTTP200，客户端SSE与上游逐字节一致。
- 两轮crash/rebuild/fail-open skip均0；容器、动态端口和上游线程均清理完毕。

源码将initial input序列化追加到ArgumentsBuffer，随后继续追加partial_json，混合了初始对象和增量字符串。本次只证实工具参数日志错误，未证实客户端参数丢失、Agent停止或消息截断。没有实现修复；这是Proposal前的问题发现记录，不是修复验收。

## 独立复跑

需要Git、Python3、Docker Desktop和Go1.24.4，Docker在PATH中。可用GO_BINARY指定Go。

```sh
python3 build.py
python3 verify.py statistics baseline fresh-1
python3 verify.py statistics baseline fresh-2
```

每次用新label。所有请求和Docker命令有超时，finally清理本轮容器/上游线程/端口。不会清理其他服务。原始输入响应、访问日志、配置、指标、上游事件账本及cleanup在runtime/。
保存的discovery-1/2可用`python3 summarize.py`独立核对，`shasum -a256 -c SHA256SUMS`校验材料。断言通过表示旧版缺陷按预期复现，不表示已修好。

Wasm二进制不提交。只将日志中的本机路径替换为占位符，HTTP .body字节保持原样。时间数据仅辅助复现，不作为性能压测或生产影响承诺。没有修改公司代码或线上配置。
