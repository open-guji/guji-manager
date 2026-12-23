# 第二步　自动化流程（pipeline）

多册分批（一般 10 册一批），一轮一轮跑 CV 管线、修切分、补少见字、处理形近字，把人审率压到本书目标线；本批判停后标 **v0.1**、导入 book-text、上网站。
怎么做见 Wiki [第二步-自动化流程](../../wiki/第二步-自动化流程.md)（主文 [迭代流程](../../wiki/自动化流程/迭代流程.md)）。命令前缀 `guji pipeline`（[命令速查](../00-总览/命令速查.md)）；小步表「命令」列每条都能在 `guji pipeline commands` 里找到，跨步命令写所属步前缀（如 2e 的 `guji feedback launch`），由 `tests/test_step2_readme.py` 守着。

## 第二步与 4a 的关系（sheldon 12-03）

1. **原则**：尽量在第二步一轮处理完，发 v0.1。
2. **现实**：现在一轮下来人审率约 0.5–1%，仍偏高，所以需要 **4a 待审压缩**：v0.1 已出、人在网站上审的同时，按第二步同一顺序（切分 → 字形库 → 形近字 → AI 判字）对待审条目再迭代几遍，只改待审单、尽量不重跑。
3. **长期**：4a 里修好的问题逐步前移进第二步（见「前移登记」，GM4 记、GM2 收进第二步流程），第二步越来越简单，目标是新书拍定方案跑一遍就近乎完美。
4. **节奏**：这是慢流程，边迭代边积累，不追一次到位。

## 小步

2a 里跑的是 cv 管线（cv 有自己独立的步号：layout、cut、read、decide 四大步，各小步的准入看 `guji bench`，见 cv `doc/bench登记表.md`）；本页的 2a–2e 与 cv 的步号互不影响。

| 小步 | 输入 | 输出 | 命令 | 教程 |
|---|---|---|---|---|
| 2a 跑一轮 | 上一轮 2b–2d 的修复（cv PR、书仓 `k`、字形库 `g`、册 yaml／钉子／裁定） | 新 ★main 产物包；本轮人审率进后台；待审按 `pending_reason` 归层的派活表；时间账 | `guji pipeline <管线> <册>`、`job precheck／submit／show`、`status`、`rerun`、`products pack／diff`、`round-check`（含 0 页空跑闸）、`close-check`、`iterate` | [跑CV管线](../../wiki/自动化流程/跑CV管线.md) |
| 2b 切分 | `seg check／gate` 的结构列清单；下游报回的切分错 | 修好的切分（cv PR、书仓 `k`、册配置、`manual-cells`）；根因台账、本书尺子 | `guji pipeline seg check／gate／premain／pin／pins-stale／pins-lint／check-pins／ruler`；升 cv／升钉后重切前先跑 `guji feedback recut-precheck`（缺 geom 整列钉、大印页 stain_fit、新旧产物目录并存；前移登记 F-GM4-1206a／h） | [切分检查与优化](../../wiki/自动化流程/切分检查与优化.md) |
| 2c 少见字入库 | L 类待审（`lib_missing`、`lib_sparse_*`、`lib_unrecognized`…）；回库候选 | 字形库快照 `g<N>` 并钉住；回库与库文一致报告 | `guji review-pages build char_grid`、`triage`、`guji events route`、`glyph-db snapshot／pin-verify`、`recheck` | [少见字入库与OCR候选](../../wiki/自动化流程/少见字入库与OCR候选.md) |
| 2d 形近字 | Z（字组）、N（形近护栏）、V（异体）类待审；反复出现的字对 | 每组判法（刻形模板／CNN、码位归一、书级形近表，或交 3a）；金标；码位口径 | `guji pipeline groups`、`promote mine`、`pair-attr`、`model` | [形近字处理](../../wiki/自动化流程/形近字处理.md) |
| 2e 出 v0.1 | 本批 2b–2d 判停 | 收口单、R1–R6 验收、book-text 文本线 0.1.0、交接单（首发待审条目上线算 4a） | `guji pipeline close-check --tier rough`、`guji feedback launch prepare --gate-only`；页级体检看 `guji pipeline round-check` 包里的 pages.tsv（页内正文待审 ≥5 格的页整页回 2b／1d 复核，不逐格送审；前移登记 F-GM4-1206f）；脚本 `tools/开书/出v01.py` | [出v0.1](../../wiki/自动化流程/出v0.1.md)；规格 [出v0.1与导入book-text](出v0.1与导入book-text.md) |

**人审以网站为终局**（sheldon 12-03）：第二步只留两类人点——2c 第一次进库的字、2d 金标与码位口径；其余要人看的格都留到 v0.1 之后在网站上点（第四步）。**待审条目上线一律算 4a（待审压缩）**（含 v0.1 首发；第四步 12-03 重编为 4a–4f），第二步到「标 main、book-text 0.1.0、交接单」为止。人审进库（裁定事件 harvest、落字形库）在 2c 做。本步不用 AI；靠文意才能定的字留给 [3a 文意判字](../3-文意与知识/)。

## 规格与事实

- [冻结基线与重跑分级](冻结基线与重跑分级.md)：L0–L3；**已出 v0.1 的册默认不整册重跑**，改待审单出裁定事件、`feedback collect` 落 book-text（第零节，用户 11-25 定）
- [出v0.1与导入book-text](出v0.1与导入book-text.md)：判停三问、R1–R6
- [bench统一入口](bench统一入口.md)：`guji bench`，任何一本书上测任何一个 benchmark，资源自动取
- [形近字族命令](形近字族命令.md)：`guji family`，2d 形近字族流水的薄包装
- 待审原因：[参考/待审原因](../参考/待审原因/)；5a／5b 模型、形近字对归属表：[参考](../参考/)

## 入口条件

- 第一步出口已过（1f）。
- 册在中心库、原图在 R2；册 yaml 钉好 `cv_version`、`code`、`corpus`、`glyph_pin`；没跑过的册钉最新 cv 版本。

## 出口

2e：本批判停三问都是「是」（见 [迭代流程](../../wiki/自动化流程/迭代流程.md)），标 v0.1、导入 book-text。人审率目标 <1%（不卡出口，写原因）；自动放行错放目标 0。

## 初期人多、后期人少

| 小步 | 初期人做的 | 换成机器的条件 |
|---|---|---|
| 2b | 看新页型叠图 | 本书尺子覆盖已知根因；`seg gate`／`seg premain` 不挡；首跑出口 `seg audit` 一次扫完截字／并格／宽列／拼缝／T3／cut-gate（P0-G） |
| 2c | 第一次进库的字人裁 | 自动入库闸：分层盲读 ≥100 格 0 错 |
| 2d | 金标、码位口径、新放行类别上线 | 金标放行子集 0 错，独立盲读抽样 0 错 |

用户一轮花的时间超过 30 分钟，说明上游预选或金标没做好。

## 谁做

各书线掌握节奏（殿本 ZM、全唐文 QTW、史記 SJ）；GM2 流程与工具（原 A31）；CV2 切分、CV3 字库、CV4 判定字（形近字）；对位原 A34 已归档，暂归 GM2。派活表见 [跑CV管线](../../wiki/自动化流程/跑CV管线.md)。
