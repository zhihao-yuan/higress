# Transformer PR #5431 验证记录

上游 [Design #5509](https://github.com/higress-group/higress/issues/5509) 与 [PR #5431](https://github.com/higress-group/higress/pull/5431)。

- 基线：`c4c537f37175befc375e65ba059e8df477dc52a4`，Wasm SHA-256 `185db2f1f157d917c1e6959a208bb8bea78d0ecba9be25e4a624357ad53b1f6e`
- 修复：`bf79dceea8bd02688c95a635c02a5e2a2ee827a5`，Wasm SHA-256 `860ca0cb857009935bdeb979c89b506e0795a6f7975dc179c30187c4fc52c414`
- Go 1.24.4。基线加同一份回归测试文件后，Go/Wasm 都复现缺陷。修复版的两种模式都通过，完整 transformer 套件通过（394.939s）。
- 固定 Higress Gateway v2.2.5 镜像，Envoy V8，1 CPU、单 worker、768 MiB、fail_open=false，合计 36 次请求。各轮用了同一组 fixture，含未挂插件的旁路对照。HTTP 都返回 200，容器、监听端口和 fixture 线程均已清理。

## 复跑

用 Higress 仓库中的上述 Git 提交分别导出 `plugins/wasm-go/extensions/transformer`。在各自 Go 模块目录运行：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^TestRenameThroughPluginConfig$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

基线只执行定向回归，构建 Wasm 后把固定版的 `rename_same_key_test.go` 复制到基线模块。修复版执行前两条命令和全量套件。实际执行入口、环境、时间、返回码见 `go-commands.json`。

运行时验证需要 Docker Desktop。将 Wasm 放在本目录，按变体命名 `transformer-baseline.wasm` / `transformer-fixed.wasm`，用未使用的轮次号运行：

```sh
python3 ../gateway.py . rename baseline 30
python3 ../gateway.py . rename fixed 31
python3 ../gateway.py . rename fixed 32
```

每轮的请求、上游实收内容、响应原始片段、哈希、环境与清理记录在 `runtime/` 中。

请求和响应头只改大小写、请求和响应 JSON 同名、query / form 同名与大小写、以及目标已存在时的追加和覆盖，都通过真实 Envoy 验证。
现有 conformance 用例已加入请求头和 JSON 对照。尝试单独编译 conformance 测试时，源码导出缺少 `external/go-control-plane` 等本地模块。本地的真实 Envoy 验证和集群 conformance 是两项检查。
