# 兼容矩阵

| guji-manager | 支持的 pipeline 契约 | 对应 open-guji-cv |
|---|---|---|
| v0.8.0 | v1 | 与 **cv v0.11.0** 同期发（cv 的册名统一读口要 manager 同期）；契约不变，下限不提高。 |
| 含 #1251 的版本（须 ≥ v0.7.6） | v1 | 事件 `target.step` 新写 `char_decide`（`products_io.RULING_STEP`）。配 **cv ≥ v0.9.16**（cv 收尾改名版，产物写 char_decide，旧名仍认）；旧册升版后先 `guji-cv decide migrate-name <册>`（不重跑），已出 v0.1 的册不追新版。读端两名并认，旧事件不改。 |
| v0.7.6（首个含 #1224／#1225 的版本） | v1 | **下限不提高**。收尾 seed_admit→char_decide 两名并认的读口 manager 自带（`products_io`，旧 cv 上退回本地实现），已出 v0.1 的书留在 0.7.x／0.9.2 patch 线照常用。只有两件要新 cv：原地改名 `guji-cv decide migrate-name` 与 cv 读口 `read_final` 等要 cv ≥ 0.9.14（v0.9.13＋#2008）；cv 写新名那一版（改名版）出来后，manager 必须 ≥ v0.7.6 才读得到。 |

契约正文：open-guji-cv `doc/参考/契约.md`。pipeline 讲的契约超出范围，`guji-manager check` 与所有跑批入口拒跑。
旧版 pipeline（没有 `version` 子命令）按契约 0 处理，不支持。

更早的版本（0.6.x 及以前）见 git 历史。
