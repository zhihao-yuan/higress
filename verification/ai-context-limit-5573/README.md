# ai-context-limit 文本抽取对照

我按 [Design #5573](https://github.com/higress-group/higress/issues/5573#issuecomment-7933003343) 的方案 A 做了字段复用。`tools` 仍在协议判断时读取，`messages` 在首次需要时读取，两条抽取路径共用已读取的结果。`system` 和 `response_format.json_schema` 保留在原来的分支中读取，builder 保持原来的增长方式。

## 原生测试和分配

基线为 `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51`。测试前确认这份基线和 `6bfed3cca17398308f2ffda19337a876aa5520af` 的插件目录相同。修复提交为 `238808a0070c6752bc200b87b65cd84bb599602b`，VERSION 为 `1.0.2`。

Go 1.24.4、gjson 1.18.0，两版使用同一份内嵌词表。模块单测和 vet 均通过。把基线实现复制到测试模块并仅重命名函数，在同一进程对照基线和当前实现。

- 32 组输入的协议判断、抽取文本、多模态结果、token 数和阈值下／等／上判定一致，含缺字段、不同 system 顺序、结构化输出与 Anthropic 各类 block。见 [等价性日志](equivalence.log)。
- 每组两版各 5 次测量，检查修复版最大值不超过该组基线最小值，32 组的 B/op 和 allocs/op 均通过。见 [完整数据](allocation-table.md) 和 [基准原始输出](benchmark.log)。
- 48 条消息、34,957 字节的请求从 257,960 降到 217,000 B/op。1 MiB 纯文本从 3,145,898 降到 2,097,322 B/op。1 MiB 首个 part 是图片的请求从 2,097,481 降到 1,048,905 B/op。
- 同一 Anthropic 工具请求带 512 KiB 的 `response_format` 时仍保持 544→480 B/op，与不带该字段的 Anthropic 用例一致。该字段依旧只在 OpenAI 路径抽取。

## 实际 Gateway Wasm

运行环境为 macOS 15.6.1 / x86_64、Docker client 28.3.3 / server 28.3.2、Higress Gateway v2.2.5 `sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8 1 worker、1 CPU、768 MiB、`fail_open: false`。两版分别新建两轮实例。每轮预热 3 次，31 组输入分别走插件和旁路各 3 次。8 MiB 边界附近的纯文本在原生对照中运行，同尺寸首图请求另外走真实网关验证。

运行脚本固定请求、顺序、配置、上游和断言。每个输入保存请求哈希、上游实际收包大小和哈希，以及客户端状态、类型、正文和哈希。比较时核对访问日志和抽取、token 判定日志，用请求哈希核对转发字节。输入原文可用 `fixtures.py` 生成。

第一次试跑在新版最后一个旁路请求上遇到 Docker 到本地上游的连接超时（Envoy 503，`upstream_reset_before_response_started{connection_timeout}`）。随后把本地 fixture 改为 HTTP/1.1 持久连接，两版从头重跑。发布的网关数据采用这次统一配置的结果。

| Module | SHA-256 |
| --- | --- |
| Baseline | `2f69db1a66d43fa27cca2e197c09ac0025482b047ab386df7209f08db3002aca` |
| Fixed | `1b06f2122602df91a0be348784a38f3cd3081f9beaf80aa715bb50a6e4b99fb6` |

每轮的配置、原始报文对照、容器内存、日志和清理证明在 [runtime](runtime) 中。容器层采样包含 Envoy 及插件运行时的内存，这个环境未导出单插件的 Wasm linear memory。见 [网关汇总](runtime-table.md) 和 [延迟样本](latency.json)。分配对照以上面的原生数据为准。

四轮共 756 个请求，原版和修复版每轮均为 27 个预期的超限 400。两轮的响应状态、选定响应头和正文，以及上游收到的请求字节、抽取与 token 判定日志都一致。Wasm crash 和 fail-open 计数均为零，四轮容器、端口和固定上游都已清理。两版容器峰值都接近 768 MiB 的限额，这组数据没有测出可重复的容器内存或延迟收益。

## 复跑

把证据目录复制到一个可写的新目录，保留脚本、固定源码 SHA、Envoy 配置模板和夹具。运行生成的 `runtime/` 子目录应为空。Higress checkout 需包含基线和修复提交。

```sh
sh rerun.sh /path/to/higress
```

脚本包含两版构建、原生等价性、同进程 benchmark、四轮网关对照和汇总命令。实际执行输出见 [基线构建](baseline-build.log)、[修复版构建](fixed-build.log)、[网关执行](runtime.log)。网关运行与清理的实际 Docker 参数保存在每轮 `commands.json`。所有发布文件的摘要见 [SHA256SUMS](SHA256SUMS)。
