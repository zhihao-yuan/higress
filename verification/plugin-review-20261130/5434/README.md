# #5434 review 验证（2026-11-30）

这次修改保留字符串直接编码的做法，恢复 Marshal 错误与长度检查；各编码 case 使用独立 property key。
新增请求回调测试通过 `test.RunTest` 同时运行 Go 宿主和编译后的 Wasm，覆盖空字符串、中文、引号、反斜杠、换行、HTML、无效 UTF-8 和行分隔符。

## 本次网关结果

| 版本 | 请求数 | HTTP 200 / 正文字节匹配 | Envoy 文件日志解码不匹配 | Docker 控制台日志不匹配 |
|---|---:|---:|---:|---:|
| 原版 | 120 | 120 / 120 | 0 | 4 |
| 修复 | 120 | 120 / 120 | 0 | 12 |

每个版本：4 KiB、64 KiB 中文输入 × 插件/绕过两条路由 × 30 次，共 120 次；合计 **240 次**。
插件路由的文件日志 JSON 解码后，property 字符串转回 UTF-8 与上游字节相同；绕过路由的 property 为空。
客户端响应正文在所有路由上均与上游相同。Wasm crash/rebuild/fail-open skip 计数为 0，清理全部通过。
原始证据在 `runtime/baseline-dual`、`runtime/fixed-dual`，汇总在 `summary.json`。

## 64 KiB 中文替换字符的定位

同一次请求、相同 Envoy formatter，同时写 `/lab/access.log` 和 stdout。
文件日志 240 条全部正常，Docker `json-file` 控制台采集出现上述 4/12 条异常；原版、修复版都存在。
所以这里不能把 Docker 控制台损坏当作插件编码失败，也不能声称所有日志采集链路均无损。

`control/reproduce.py` 不运行 Higress、Envoy 或插件，仅用镜像内的 `cat` 输出 `16383` 个 ASCII 字节加一个三字节的“好”和换行。
输入 16387 字节，Docker 捕获为 16393 字节，“好”变成 3 个 U+FFFD；驱动是 `json-file`。
这把复现范围缩到了 Docker stdout 日志在 16 KiB 边界分段后的 UTF-8 处理。此结论限于本机 Docker 日志链路，不能推断所有 Docker 版本或日志驱动都如此。
输入、捕获结果及 driver 信息见 `control/{input.raw,docker.raw,result.json}`。

```sh
python3 control/reproduce.py
```

11 月 25 日的旧记录 360 次是原版 120 + **同一个修复版本**在两个新网关实例上各跑 120，并非两个不同修复版本。
#5418 的 240 次是 11 月 13 日另一轮实验。本次 240 次使用双日志输出，单独记录，不将这些轮次混算。
旧证据仍在 commit `bad04c27ed0941824ff1c2b8217f7226bf18ea07` 的 `verification/plugin-fixes-20261125/5418`。

没有用这些功能回归结果推断 QPS、生产 CPU 或计费成本变化。

## 复跑条件

macOS/amd64，Go 1.24.4，Python 3.9+，Docker Desktop，可访问 GitHub 和网关镜像仓库。
网关镜像固定为 `higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`。
单 worker、1 CPU、768 MiB，`fail_open=false`。上游是本地固定 HTTP 服务，没有调用真实模型。

`manifest.json` 记录完整源码 SHA、Go 构建参数及受测 Wasm SHA-256。源码提交后重建的修复模块与实际受测模块逐字节相同。
Wasm 二进制不提交；`build.py` 从个人 fork 按完整源码 SHA 拉取并构建，校验两个模块哈希。
源码历史基线也用 Go 1.24.4 构建，未修改其依赖文件。

下载本目录对应的压缩包和 `.sha256` 文件（PR 中给出固定 commit URL），先运行 `shasum -a256 -c <包名>.sha256`，再解压。
进入解压后的插件目录运行 `shasum -a256 -c SHA256SUMS`，可校验脚本、配置、原始输入输出和日志。
本目录中的相对链接和压缩包均随证据 commit 固定，不需要访问本机路径。

日志中的本机路径前缀已替换为 `<home>` / `<review-lab>`；HTTP `.body` 和控制实验 `.raw` 保持字节不变。
端口、容器名及挂载路径由脚本重新生成，`commands.json` 保留当时执行的命令，不能直接拿脱敏路径执行。
`runtime/*/cleanup.json` 记录容器、端口、HTTP 服务线程的清理结果；Wasm 错误计数见 `stats.txt`。

```sh
python3 build.py
```

用 `GO_BINARY` 可指定 Go 1.24.4 可执行文件路径。每次网关复跑使用全新的 label，避免覆盖历史结果。

```sh
python3 verify.py logging baseline rerun-baseline
python3 verify.py logging fixed rerun-fixed
```

源码模块中还可运行：

```sh
GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '/go$' -timeout=2m ./...
GOTOOLCHAIN=local GOWORK=off go test -mod=readonly -run '^Test(PropertyStringEncoding|RequestBodyStringEncoding)$' -count=1 -v
```

通过日志在 `tests/`，源码补丁在 `source.patch`。

公开的 `build.py` 已实际从 GitHub 按 SHA 拉取两份源码并成功重建、校验两个模块；输出见 `tests/source-fetch-rebuild.log`。版本检查固定 `GOTOOLCHAIN=local`，避免受外层仓库 go.mod 的自动工具链切换影响。
