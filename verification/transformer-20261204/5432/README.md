# Transformer PR #5432 验证记录

上游 [Design #5511](https://github.com/higress-group/higress/issues/5511) 与 [PR #5432](https://github.com/higress-group/higress/pull/5432)。

- 基线：`c4c537f37175befc375e65ba059e8df477dc52a4`，Wasm SHA-256 `185db2f1f157d917c1e6959a208bb8bea78d0ecba9be25e4a624357ad53b1f6e`
- 修复：`b01ee1f4479217bf12d90060f4817f954691eb1f`，Wasm SHA-256 `e8b9267d69cd198f5c168413b027e99ff7eb308cbc4a9312c7576a1eee948d40`
- Go 1.24.4。基线加同一份回归测试文件后，Go/Wasm 都复现缺陷。修复版的两种模式都通过，完整 transformer 套件通过（399.232s）。
- 固定 Higress Gateway v2.2.5 镜像，Envoy V8，1 CPU、单 worker、768 MiB、fail_open=false，合计 312 次请求。各轮用了同一组 fixture，含未挂插件的旁路对照。HTTP 都返回 200，容器、监听端口和 fixture 线程均已清理。

## 复跑

用 Higress 仓库中的上述 Git 提交分别导出 `plugins/wasm-go/extensions/transformer`。在各自 Go 模块目录运行：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestJSONDedupeThroughPluginConfig$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

基线只执行定向回归，构建 Wasm 后把固定版的 `dedupe_types_test.go` 复制到基线模块。修复版执行前两条命令和全量套件。实际执行入口、环境、时间、返回码见 `go-commands.json`。

运行时验证需要 Docker Desktop。将 Wasm 放在本目录，按变体命名 `transformer-baseline.wasm` / `transformer-fixed.wasm`，用未使用的轮次号运行：

```sh
python3 ../gateway.py . dedupe baseline 30
python3 ../gateway.py . dedupe fixed 31
python3 ../gateway.py . dedupe fixed 32
```

每轮的请求、上游实收内容、响应原始片段、哈希、环境与清理记录在 `runtime/` 中。

另外把 #5432 相对共同基线的插件改动与 #5430 既有 rename/map head 组合复验。组合 Wasm SHA-256 `cfce3703bb7058c322bbef8a3c1c282b87fd68619e0662b9238f2f2855186554`。
使用 #5430 的源提交 `3c0c536915f0d16706939936fc901cc52ca180dc` 导出模块，在导出根目录应用 `combined-dedupe.patch`，用同一条 build 命令生成 `transformer-combined.wasm`。运行 `python3 ../gateway.py . dedupe combined 33`。实际复验 78 个请求，确认 rename/map 和这一版 dedupe 能共存。这里的 #5430 是已有两条路径，append 仍待确认。

基线在巨大指数用例中实测输出 `+Inf`，相邻大整数在写回过程中被舍入。修复版请求和响应里的数字字面量、对象键序、嵌套重复成员、`null` 与三种策略结果均按用例逐项比较。
