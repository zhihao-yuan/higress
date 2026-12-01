# #5371 同步 main 后复核（2026-12-01）

我将 main `1fda0ef603d4180d9cb91d02215a1adcfadcdaa6` 合入已评审分支，得到 `87f6d0373dd077ebcf620e5e99f02e9fedb5e3e1`。合并的两个 parent 分别为原 head `d80e31ac5bc742e3209a33c7ee1379070393279f` 和上述 main。
`lb_policy_test.go` 自动合并成功；我核对了原有采样回归和 main 新增的六个 SDK 测试接口都在。没有未解决的冲突。
`cluster_metrics/lb_policy.go` 与原 head 逐字节一致，SHA-256 为 `8dc0c9cef9fde6b6ea1f352a2f4a225386b0869d0ccf965e9d8a3930069794fc`。

main 将共享 SDK 升级为 v1.2.1，proxy-wasm SDK 升级为 77e9cce339d2。因此本轮重新构建并验证，不将[11月17日的验收](https://github.com/zhihao-yuan/higress/blob/9030a2db8497b650eabd2e077044aae5f62594f9/verification/ai-load-balancer-adaptive-sampling/fixed-20261117/README.md)直接当成新二进制的验收。

## 固定版本与检查

- Go1.24.4，macOS/amd64，GOTOOLCHAIN=local、GOWORK=off。
- 新基线：`1fda0ef603d4180d9cb91d02215a1adcfadcdaa6`；新候选：`87f6d0373dd077ebcf620e5e99f02e9fedb5e3e1`。
- 基线 Wasm：`e24637f6efb29be4e32fb6be07c285aa307870447b5fde5a60c357cc1f026745`。
- 候选 Wasm：`827d7968bb95319e0e904cb3e9e0a797d8a7dd03a74f877bc69e4e2cf13beda2`。
- Gateway v2.2.5 / Envoy V8 固定镜像：`higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299`。
- 每组独立新容器，单 worker、fail_open=false、1CPU、768MiB；固定 HTTP JSON 上游。全局入口只验证真实 Lua 参数构造，未执行真实 Redis，也未调用真实模型。

两版模块全量 native 测试、vet、Wasm 构建通过。将同一份回归放入当前 main 后，局部选择/全局 Lua 参数在两种重复配置下共四个子用例于 sampler 内超时，外层有界回收；兼容过滤/回退用例通过。这里的基线 FAIL 是预期的缺陷复现，见 `check-commands.json` 的 expected=1，不是候选测试失败。

独立 `build.py` 已实际从 GitHub 拉取两个完整 SHA 并重建，模块哈希与本轮受测文件一致；输出见 `standalone-build-check.log`。

## 真实 Gateway 结果

两版 × 四配置 × 三次，共24组：`[a,b,c,d]/3`、`[a,a,b,b]/2`、`[a,a,a,b]/3`、`[a,a,a]/默认2`。

- main 正常配置矩阵共 18 次200；异常配置六组均重现触发请求超时、同 worker 健康请求超时、零上游到达。
- 新候选矩阵共 36 次200，正文与固定上游字节相同，选中服务属于配置。
- 六组 P1 同 worker 并发：6 个触发请求在途时，48 个正常并发请求全部完成，40 次期间/之后健康探测全部200。每组并发上游到达9次，观测ID与请求数吻合。
- Lua 日志确认每组在同一个 worker 线程。正常基线和全部候选的 crash/rebuild/fail-open skip/worker uninitialized 计数均0。
- 24组容器、固定上游线程和动态端口均清理完成。已有本地服务保持原样。

汇总在 `summary.json`，逐组完整配置、请求响应、时序、上游账本、日志、指标和清理在 `runtime/`。`summarize.py` 独立读取保存的材料并断言24组和P1均符合预期。

## 复跑

需要 Git、Python3、Docker Desktop、Go1.24.4。可以用 GO_BINARY 指定 Go 可执行文件；Docker 需在 PATH 中。

```sh
python3 build.py
python3 -u verify_gateway.py --all --jobs 1
python3 summarize.py
```

每次使用新的解压目录，避免覆盖既有 runtime。脚本的所有客户端和清理操作都有超时，异常基线不会留成永久循环；只删除本轮名字下的容器和测试服务。

从插件模块运行本地检查：

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o /tmp/ai-load-balancer.wasm .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH=/tmp/ai-load-balancer.wasm go test -mod=readonly ./... -count=1 -timeout=30m -v
GOTOOLCHAIN=local GOWORK=off go vet -mod=readonly ./...
git diff --check
```

模块测试是 native 测试，完整 Wasm 的运行由上述真实 Gateway 另行验证。

CI 使用新 head 的 [PR checks](https://github.com/higress-group/higress/pull/5371/checks)，不把旧 head 的绿灯当成本轮结果。
原始命令里的本机路径已替换为占位符，复跑脚本会生成实际路径；记录中的端口和容器名不可直接复用。根模板只调整脚本启动前必定覆盖的插件默认名称与配置，逐组实际 Envoy 配置原样保留。时间戳和CPU快照仅为复现辅助，不作为生产性能承诺。
