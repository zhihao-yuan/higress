# request-validation 修复对照

基线 `fb29bf5e478dbfab41ae1cb81af0aa338b2dcc51`，修复 `2c5bc33dc892b17e2e84b1cc91181ee82e25de83`。
基线 Wasm SHA-256 `13c9d466f9e552b2e05b90febbbb289371be0aad047de6748e17a967cc4f1766`。
修复 Wasm SHA-256 `0a9168d758c02e3230f1d631b53969cfc154c3c78d104fb9c47f37a997a96579`。
完整 Go/Wasm 套件 ok  	github.com/alibaba/higress/plugins/wasm-go/extensions/request-validation	94.709s。最终提交重建模块与受测模块逐字节一致。网关共 344 次请求，清理通过。

快路径只覆盖已批准的整数系数与负指数子集。最小次正规数、小数系数、整数精度和原有极端指数拒绝均有对照。math/big 接受边界以 Go 1.24.4 src/math/big/ratconv.go 的十进制 exp5 上限 1e6 为依据。1e-1000000 的两轮网关中位耗时从 530/1593 ms 到 2/2 ms。该数据来自本机，宿主调度有波动。其他极端形式仍可能走慢路径。

## 复跑

Go 1.24.4，macOS/amd64。分别进入两版插件 Go 模块。model-router 还需保留相对引用的 pkg/jsonbody。将修复版新增回归测试复制到基线模块，以相同用例验证原版。基线 request-validation 回归通过，另两条的修复预期在原版失败。构建后再运行测试。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^(TestNormalizeJSONNumberCompatibility|TestRequestValidationUnderflowThroughPluginConfig)$' -count=1 -v -timeout=5m ./...
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -count=1 -timeout=15m ./...
```

网关脚本分别为 baseline-gateway.py 和 fixed-gateway.py。分别放入独立目录，将各自 Wasm 按脚本文件名放好，并复制 envoy-template.json。从所在目录运行对应脚本，参数为新的轮次名。request-validation 用 request-validation.wasm，ai-statistics 用 statistics.wasm，model-router 用 model-router.wasm。所有 fixture 及断言随脚本保存。

```sh
python3 baseline-gateway.py rerun-1
python3 fixed-gateway.py rerun-1
```

镜像 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`，Envoy V8，1 worker、1 CPU、768 MiB、fail_open=false。runtime 含实际命令、配置、请求响应、网关日志、错误计数和清理。文件摘要见 SHA256SUMS。
