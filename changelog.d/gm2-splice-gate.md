### 新增
- 拼接包标 main 的检查（`ops/splice_gate`）：`products pack splice` 写 `_splice.json`，存包进 manifest.splice；`promote` 对拼接包要求两边 cv 都是正式 tag、底包就是现 ★main、页单外页文件与 ★main 逐字节相同、页单页人裁 u 拼完仍现行；现场取包重算，`--why` 不放行。
