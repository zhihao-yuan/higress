# #5430 JSON 数值与片段保留复验

按[扩大后获批的 Proposal](https://github.com/higress-group/higress/issues/5381#issuecomment-7475413367)和[Design](https://github.com/higress-group/higress/issues/5510#issuecomment-7475418442)验证 rename、从 JSON body 取值的 map 和 append。

- 基线 `c4c537f37175befc375e65ba059e8df477dc52a4`，Wasm SHA-256 `185db2f1f157d917c1e6959a208bb8bea78d0ecba9be25e4a624357ad53b1f6e`。
- 修复 `5fc4a8b2f3f4e0a41d78e065b0d820e630706094`，Wasm SHA-256 `ad8dc543f467472612a4be3055b7499159377e0bb953cf4c4cd57ea3f9f157d8`。
- 固定镜像 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8，1 CPU、768 MiB、单 worker、fail_open=false。

## 实际结果

相同定向用例在基线的 Go 和 Wasm 都复现（退出 1），修复版两种模式都通过。在 `e81ef91b02aa8cba8ae11e73363c5aaa0ec255a2` 跑的完整 Go/Wasm 套件通过（274.996s）。到最终 head 只有中英 README 调整位置，模块和测试代码相同。最终 head 重建 Wasm 逐字节一致，定向回归重新跑过。

真实 Envoy 共 126 次请求。基线 30 次，修复版两轮共 60 次，与 #5432 的组合版 36 次。每轮都包含不挂插件的旁路，检查上游收到的请求和客户端收到的响应。两侧的精确数值、数字原文、键序、重复键、字符串转义以及缺失/空数组等对照均符合各自预期。新配置数值仍保留原转换行为，`9007199254740993` 在配置侧会舍入。所有请求 HTTP 200，网关异常计数为零，容器、端口和 fixture 线程都已清理。

和 #5432 的合成树是 `11a40499c2a43fc9d6bc10433cac4fc20505882e`。分别用 `5fc4a8b2f3f4e0a41d78e065b0d820e630706094` 和 `0b050c2255050ab4b376b68ad88757b60bb0f542` 生成，Git 合并无冲突，Wasm SHA-256 `7560e6e55343246336fa43e78e358655f7acc35322c87b016190356c6f300c70`。两份 Go/Wasm 定向回归通过，网关也验证了同一份配置里的 append、大数 dedupe 和 `null` 写回。

## 复跑

分别从以上源码 SHA 导出 `plugins/wasm-go/extensions/transformer`，使用 Go 1.24.4。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestJSONBodyPreservesSourceFragments$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

基线先构建模块，再把修复版 `json_number_test.go` 复制到基线模块，运行定向用例。用 `git merge-tree --write-tree "$precision_head" "$dedupe_head"` 得到组合树，以及相同的构建命令。组合版定向正则为 `^(TestJSONBodyPreservesSourceFragments|TestJSONDedupeThroughPluginConfig)$`。

把构建产物命名为 `transformer-baseline.wasm`、`transformer-fixed.wasm`、`transformer-combined.wasm`，放在此目录。使用 Docker Desktop 和新轮次号：

```sh
python3 ../gateway.py . precision baseline 30
python3 ../gateway.py . precision fixed 31
python3 ../gateway.py . precision fixed 32
python3 ../gateway.py . precision combined 33
```

`go-commands.json` 和各轮 `runtime/` 保存实际命令、原始报文、输出哈希、fixture、计数与清理。文件哈希见上一级的 `SHA256SUMS`。
