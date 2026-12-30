# 第三步　文意与知识（text）

2d 判停标 ★main 包并入字格身份账 `u` 后（**尚未落 book-text、尚未开 D1 待审**），AI 读整段文意，在本地暂存书文（`guji text stage-export`）上做三件事：**3a 文意判字**（靠文意才能定的形近字：日曰、己已巳、千干…；写完裁定后仅重跑末步 `char_decide` 出定字后 ★main 并刷新 staging）、**3b 标点**、**3c 专名**；全部做完后由 **3d** 一次性落 `book-text v0.1`（文本＋标点＋专名）并首次 `guji feedback land` 开精简待审卡上网，交[第四步 反馈迭代](../4-反馈迭代/)人审（2026-12-30 用户定：原 2e 取消、整体挪到 3d）。
怎么做见 Wiki [第三步-文意与知识](../../wiki/第三步-文意与知识.md)。命令前缀 `guji text`。

**教程主文：[文意判字、标点、专名合并判定](../../wiki/文意与知识/文意判字标点专名合并判定.md)**（11-20 现行）。

**AI 判字放行规则（算法规格，现行）**：[AI放行规则](AI放行规则.md)（12-03；放行要有第二个独立证据；benchmark 为 `tools/dianjiao/release_bench.py`）。其他页里的放行口径只留摘要，以此为准。

**AI 分析的两层做法（L2 浅层、L3 联网深层）与待审格摘要**：[AI分析两层做法与待审格摘要](../../wiki/文意与知识/AI分析两层做法与待审格摘要.md)（11-27 现行）。

```
2d ★main + uid ─▶ stage-export（本地暂存 char.json + umap）
                      │
                      ▼
               3a 文意判字（near-wenyi --from-pack / wenyi-batch --staging）
                      │  写 confirm(level=ai) + ctx_ruling + ai_notes
                      ▼
               仅重跑末步 char_decide 标新 ★main ─▶ 刷新 stage-export
                      │
                      ▼
               3b 标点 + 3c 专名（本地 staging 抽样与机检）
                      │
                      ▼
               3d 出 v0.1（guji text launch prepare）：一次落 book-text v0.1 + 首次 land 开精简待审上网 ─▶ 4a
```

| 小步 | 做什么 | 文档 | 命令 |
|---|---|---|---|
| 3a 文意判字 | 从 ★main 包＋本地 staging 挑格判字（已上网存量册照旧支持读线上待审）；写 `confirm`、`ctx_ruling`、`ai_notes`；仅重跑末步 `char_decide` 出新 ★main | [合并判定](../../wiki/文意与知识/文意判字标点专名合并判定.md) 第四、八节 | `guji text stage-export`、`guji text near-wenyi scan --from-pack／prep --staging`、`guji text wenyi-batch prep --staging`、`guji text final-review build／batches／status／finalize／write`、`guji text ctx-ruling write`、`guji text rulings-hits`、`guji text crops`、`guji review-pages ctx2-export／ctx2-import` |
| 3b 标点 | 在 3a 定字后的 staging 上标点，每个点号记 `(anchor, mark, pos)`＋`u`，书名号、引号成对 | [步骤](../../wiki/文意与知识/标点与专名-步骤.md)、[验收标准](验收标准.md) | `guji text punct sample／record／check`、book-text `local_check.py` |
| 3b 殿本与维基分歧 | 殿本参校（4d）里我方标点与维基文库的分歧，剩余待判按规则自动判（Y 改、N 我方是、查证、留人） | [殿本标点分歧自动判口径](../../wiki/文意与知识/殿本标点分歧自动判口径.md) | `tools/dianjiao/punct_autojudge.py`（只判不改，改由 ZM 落） |
| 3c 专名 | 人名、书名、官名、地名、朝代年号等，匹配中心库实体 | [步骤](../../wiki/文意与知识/标点与专名-步骤.md) | `guji text entity sample／record／check`、book-index 实体库 |
| 3d 出 v0.1 与上网 | 复过判停与 AI／`pair_clf`／人裁闸；校验并一次性把 `char`/`cord`/`norm`＋`punct`＋`entity` 落 `book-text` 0.1.0（特殊书可 `--skip-punct-entity`）；首次 `land` 开精简待审卡（自带 `ai_notes`、`sent`）上网 | [出v0.1与导入book-text](出v0.1与导入book-text.md)、[Wiki 出v0.1](../../wiki/文意与知识/出v0.1.md) | `guji text launch prepare`、`guji pipeline close-check --tier rough`、`guji feedback land`；脚本 `tools/开书/出v01.py` |
| 3a 与 3b、3c 的先后 | 默认 **3a 先行定字重放再做 3b/3c**（减少标点重投影）；特殊情况可同遍 | [合并判定](../../wiki/文意与知识/文意判字标点专名合并判定.md) 第九节 | — |

## ai_notes：归属与字段（Book 12-03 定）

- **产物与字段 schema 归 3a，GM3 负责写入和定义字段**；挂卡展示和上线归 3d／4a，GM4 只读、不改字段。字段要变，先通知 GM4。
- 一格一轮一行，键（册，u）；存中心库 `ai_notes` 表，本地镜像 `feedback/notes/<册>.jsonl`。字段：`s` 一句话（≤40 字）、`d` 详情（≤300 字）、`log` 检索记录（每条「来源｜结果｜说明」，没查到的也写）、AI 判字、置信、状态（`released`／`pending`／`unsure`，`released` 只在放行事件已进库时写）、出处（≤5 条）、候选外标记 `out_of_cands`。TSV 列与写法见 wiki [AI分析两层做法与待审格摘要](../../wiki/文意与知识/AI分析两层做法与待审格摘要.md)、`tools/dianjiao/write_notes.py`。
- 放行与不放行的格都必须写（用户 11-26）。

## 入口条件

- 第二步 2d 判停已过（`guji text launch prepare --gate-only` 通过：`algo=0`、`first_entry=0`），已标 ★main 包，字格身份账 `u` 已入账推中心库（`guji uid sync`），册配置冻结。
- 页序正确。页序乱的册先出读序表，按读序拼正文，缺页接缝处硬断句。
- 字符线之后若有改字：单字替换只修锚点；增删字、整句改须重标，见 [步骤](../../wiki/文意与知识/标点与专名-步骤.md)。

为什么 3a–3c 排在落 `book-text v0.1` 和网站人审之前（2026-12-30 定）：AI 读文意能先判掉大量形近字，避免先往 D1 写入几千上万条无谓的待审条目再逐条结案；3d 首次开卡时待审数已大幅压缩，且卡片一步带齐标点专名句子（`sent`）和文意摘要（`ai_notes`）。

## 不做什么

- 3b、3c 不改字；改字只经 3a 写裁定库。
- **人裁高于 AI**：AI 结果不覆盖已有人裁和手改格，冲突逐格报（史記出过 19 格「AI 盖过人裁」，都出在批量修复批次，不是放行闸）。
- 不建大批量实体：小批量可直接在 book-index 建，大批量交实体库项目；地名暂不建，留 `new_candidate`。
- 不改 guji-format 规范（谁需要谁直接改，改格式前先通知网站与搜索侧项目）。

## 出口

3d：待裁问全判过、3a 裁定入库并重放末步 `char_decide` 出新 ★main、`rulings-hits` 无未命中；punct、entity 机检六项与抽样验收过（[验收标准](验收标准.md)，特殊书可显式 `--skip-punct-entity`）；`book-text` 文本／标点／专名 0.1.0 一次入库，R1–R6 过关，精简待审条目首次上网交 4a／4b。

## 产出

裁定库新裁定与定字后 ★main 包；`ai_notes`；`book-text` 每册 `char`/`cord`/`norm`＋`punct`＋`entity` 0.1.0；精简待审条目；库无清单交实体库；本批经验写进 各册经验汇总。

## 常踩

- **裁定推了却不命中**：裁定键按出包后的窗口算，重放时邻格放行状态变了、窗口就不同。每批写完裁定跑 `guji text rulings-hits` 查「仍在问、却有裁定没命中」的格，`--rekey` 按产物窗口补写。
- 文意判当人裁质检用时，金标不进提示词；两路独立会话的结果先过机器校验再写库，见主文第四节第 3 条。

## 规格

- [验收标准](验收标准.md)：机检六项、抽样验收
- [bench登记表](bench登记表.md)：第三步 benchmark 登记（3a 放行方案 A 定稿）
- [接口定义](接口定义.md)：第三步 text 的接口（稿）

## 谁做

各书线自己做（ZM、QTW、SJ）；框架与工具 GM3（原 A33）。经验不成熟，边做边记。
