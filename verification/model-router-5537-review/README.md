# model-router 本地 Higress 验证

我把显式 JSON 和 multipart 的模型名拆分也统一用 `strings.Cut`。自动选模本来就用这套写法，三个入口都只按第一个斜线拆分。

- 检出 `00d34f514f8ccba67716bdda22a28773def38fe3`，Go 1.24.7，Wasm SHA-256 `5c5591a8aedd7102892ed315d05def3f1c10f9697478ad52fbdc1f63a79584a6`。
- 本地用 Higress Gateway v2.2.5 / Envoy V8（`sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`），1 worker / 1 CPU / 768 MiB，在 HTTP 回显上游检查网关实际转发的头和正文。
- 两个新实例各 98 次，共 196 次。每轮复跑 90 次路由对照，另外在显式 JSON 和 multipart 各跑 4 次，分别覆盖无斜线、多斜线、空供应商、空模型名。Go/Wasm 完整套件和 vet 也通过。
- 命中规则时，回显收到完整模型头 `acme/coder`，供应商头 `acme`，JSON 里的 `model` 为 `coder`。没命中时用默认 `acme/basic`，保留前缀时正文仍带 `acme/`。多斜线的 `acme/team/coder` 拆成供应商 `acme` 和模型 `team/coder`。未选模、同名头、禁用、已有供应商头和旁路也按用例逐条核对。
- 两轮 Wasm 崩溃及 fail-open 计数均为 0，容器、端口和回显上游已清理。

Go 构建及测试命令见 [build.log](build.log)。进入源代码的 `plugins/wasm-go/extensions/model-router`，保留目录中的 `pkg/jsonbody` 相对依赖，用日志里的命令构建。将结果命名为 `model-router.wasm`，放到含 `verify.py`、`envoy-template.json` 和 `source-sha.txt` 的新目录后运行：

```sh
python3 verify.py round-1
python3 verify.py round-2
```

[第一轮实测](runtime/round-1/results.json) · [第二轮实测](runtime/round-2/results.json) · [原版缺供应商头的对照](https://github.com/zhihao-yuan/higress/blob/52e13016749192671609bfb21cd95ea32985c63f/verification/approved-plugins-20261209/model-router/README.md)
