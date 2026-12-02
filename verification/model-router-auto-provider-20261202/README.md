# model-router 自动选模与供应商头组合配置复现（2026-12-02）

官方main源码1fda0ef603d4180d9cb91d02215a1adcfadcdaa6，生产源码未改。使用模块声明的Go1.24.7，GOOS=wasip1/GOARCH=wasm，-mod=readonly -buildvcs=false -trimpath -buildmode=c-shared。受测Wasm SHA-256为b9ca96b4dcad7f7899fc3902cb3fa7a111b834764aefe631ae6772aa2a9026df。独立build.py从官方GitHub按完整SHA抓取源码，已实际重建并校验相同哈希，见public-build-check.log。

两个全新Higress Gateway v2.2.5 / Envoy V8，macOS/amd64 Docker Desktop，单worker、1CPU、768MiB、fail_open=false。固定镜像higress-registry.cn-hangzhou.cr.aliyuncs.com/higress/gateway@sha256:a82de493902012ce6b555ecb2244156f3c73824474d67549144a7efa334d0299。固定HTTP回显上游，不调用真实模型或实际供应商API。

## 配置与输入

两个插件listener均配置addProviderHeader=x-test-provider、modelToHeader=x-test-model，以及autoRouting.enable=true、defaultModel=acme/basic、code正则规则指向acme/coder。分别设置keepOriginalModelName=false与true；另有不加载插件的旁路listener。

输入为直接指定acme/basic，或model=higress/auto且问题为code please（规则命中）、hello（默认回退）。每个新网关3种输入×3条路由×3次=27次，共54次。输入不带上述自定义模型/供应商头。

| 输入 | keepOriginalModelName | 上游provider头 | 上游body.model |
|---|---|---|---|
| 直接acme/basic | false | acme | basic |
| 自动规则命中 | false | 缺失 | acme/coder |
| 自动默认回退 | false | 缺失 | acme/basic |
| 直接acme/basic | true | acme | acme/basic |
| 自动规则命中 | true | 缺失 | acme/coder |
| 自动默认回退 | true | 缺失 | acme/basic |

24次自动选模均缺少供应商头，其中keep=false时未执行原有去前缀逻辑；12次直接指定对照正常，18次旁路保持原始请求。所有HTTP200，上游收到的messages保持不变，回显与上游账本按观察ID逐一对应。两组crash/rebuild/fail-open skip均0，临时容器、服务线程、动态端口全部清理。

原因是handleJsonBody的自动选模分支写入model头和请求body后直接return，后面的addProviderHeader与keepOriginalModelName处理没有机会执行。本次只证明配置组合结果不一致；未用真实供应商请求测算失败率、费用或生产影响，也未宣称存在安全绕过。尚未实现修复，这是问题发现材料，不是修复验收。

## 复跑

需Git、Python3、Docker Desktop、Go1.24.7，Docker在PATH中。可用GO_BINARY指定Go。

```sh
python3 build.py
python3 verify.py fresh-1
python3 verify.py fresh-2
```

每次使用新label。脚本对请求与Docker操作设置超时，在finally中保存日志并清理本轮容器/线程/端口，不操作其他服务。

`python3 summarize.py`可独立核对已保存的discovery-1/2，包括54次请求、上游账本、源码/模块绑定、错误指标与清理。`shasum -a256 -c SHA256SUMS`检查文件完整性。原始请求、回显响应、上游记录、配置、日志和指标均在runtime/。

Wasm二进制不提交；只有本机路径被替换为占位符，HTTP .body字节保留。当前未增加配置、未更改官方/公司生产代码、未修改线上网关。
