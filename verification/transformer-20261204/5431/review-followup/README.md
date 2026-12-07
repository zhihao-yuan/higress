# #5431 复审补回归

按[复审意见](https://github.com/higress-group/higress/pull/5431#discussion_r4820326182)补了两条断言。真实插件配置把 `X-Multi` 改成 `x-multi` 后，两个值必须依次保留，Go 和 Wasm 都跑了。同名 JSON 路径单独在 handler 比对原始字节，输入带空白、大整数和转义字符。

- 基线 `c4c537f37175befc375e65ba059e8df477dc52a4`，Wasm SHA-256 `185db2f1f157d917c1e6959a208bb8bea78d0ecba9be25e4a624357ad53b1f6e`。两条都复现，Go 和 Wasm 回调都读不到原来的两个值，handler 把同名 JSON 字段删掉。
- 修复 `831e463597084c691158b40dd293794a63b9ce21`，Wasm SHA-256 `860ca0cb857009935bdeb979c89b506e0795a6f7975dc179c30187c4fc52c414`。两条都通过。此次只更新测试，重建 Wasm 和原来通过 Go/Wasm 全套、真实网关复验的模块逐字节一致。

用 Go 1.24.4 从上述 SHA 导出 `plugins/wasm-go/extensions/transformer`。基线构建后复制修复版的 `rename_same_key_test.go` 过去，再在模块目录跑同一组测试。

```sh
GOTOOLCHAIN=local GOWORK=off GOOS=wasip1 GOARCH=wasm go build -mod=readonly -buildvcs=false -trimpath -buildmode=c-shared -o "$wasm" .
GOTOOLCHAIN=local GOWORK=off WASM_FILE_PATH="$wasm" go test -mod=readonly -run '^(TestRenameThroughPluginConfig|TestJSONRenameSamePathPreservesBytes)$' -count=1 -v -timeout=5m ./...
```

两版的编译、定向测试日志和 SHA 在本目录。基线退出 1，修复版退出 0。
