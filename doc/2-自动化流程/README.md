# 第二步　自动化流程（pipeline）

多册分批（一般 10 册一批），2a 跑 CV 管线、跑完自动标 main，再由 AI 做 2b 切分验收检查修复、2c 少见字生僻字、2d 形近字看图各一轮；4a 碰到的问题尽量前移到 2a 解决。第二步不出 v0.1。本批判停（2d 出口）后以 **★main 包**入字格身份账 `u`，交第三步完成 3a–3c 后由 **3d** 一次性落 **book-text v0.1** 并待审上网（2026-12-30 用户定：2e 取消，整体挪到 3d；判停闸留在 2d 出口）。
怎么做见 Wiki [第二步-自动化流程](../../wiki/第二步-自动化流程.md)（主文 [迭代流程](../../wiki/自动化流程/迭代流程.md)）。命令前缀 `guji pipeline`（[命令速查](../00-总览/命令速查.md)）；小步表「命令」列每条都能在 `guji pipeline commands` 里找到，跨步命令写所属步前缀（如 2d 判停的 `guji text launch prepare --gate-only`），由 `tests/test_step2_readme.py` 守着。

## 第二步与第三步／4a 的关系

1. **原则**：第二步把切分（2b）、字形库新字（2c）、字形可判的形近字（2d）处理完并判停、标 ★main、落字格身份账 `u`；**不落 book-text、不开 D1 待审条目**。
2. **接第三步**：靠文意才能定的形近字（3a）与标点（3b）、专名（3c）全部在本地 staging（`guji text stage-export`）上完成，3a 结束后仅重跑末步 `char_decide` 出新 ★main，最后由 **3d** 一次性落 `book-text v0.1` 并首次 `guji land` 开精简待审卡（大幅减少 D1 待审行数）。
3. **接 4a 待审压缩**：3d 上网后，对残余待审条目继续按 切分 → 字形库 → 形近字 → AI 判字 迭代压缩，只改待审条目、尽量不整册重跑；4a 里修好的问题逐步前移进第二步（前移登记）。
4. **节奏**：这是慢流程，边迭代边积累，不追一次到位。

## 小步

2a 里跑的是 cv 管线（cv 有自己独立的步号：layout、cut、read、decide 四大步，各小步的准入看 `guji bench`，见 cv `doc/bench登记表.md`）；本页的 2a–2d 与 cv 的步号互不影响。

| 小步 | 输入 | 输出 | 命令 | 教程 |
|---|---|---|---|---|
| 2a 跑 pipeline | 上一轮 2b–2d 的修复（cv PR、书仓 `k`、字形库 `g`、册 yaml／钉子／裁定） | 新 ★main 产物包；本轮人审率进后台；待审按 `pending_reason` 归层的派活表；时间账 | `guji pipeline <管线> <册>`、`job precheck／submit／show`、`status`、`rerun`、`products pack／diff`、`round-check`（含 0 页空跑闸）、`close-check`、`iterate` | [跑CV管线](../../wiki/自动化流程/跑CV管线.md) |
| 2b 切分验收修复（AI） | `seg check／gate` 的结构列清单；下游报回的切分错 | 修好的切分（cv PR、书仓 `k`、册配置、`manual-cells`）；根因台账、本书尺子 | `guji pipeline seg check／gate／premain／pin／pins-stale／pins-lint／ruler`；升 cv／升钉后重切前先跑 `guji feedback recut-precheck`（缺 geom 整列钉、大印页 stain_fit、新旧产物目录并存；前移登记 F-GM4-1206a／h） | [切分检查与优化](../../wiki/自动化流程/切分检查与优化.md) |
| 2c 少见字生僻字（AI） | L 类待审（`lib_missing`、`lib_sparse_*`、`lib_unrecognized`…）；回库候选 | 字形库快照 `g<N>` 并钉住；回库与库文一致报告 | `guji review-pages build char_grid`、`triage`、`guji events route`、`glyph-db snapshot／pin-verify`、`recheck` | [少见字入库与OCR候选](../../wiki/自动化流程/少见字入库与OCR候选.md) |
| 2d 形近字看图（AI）与判停 | Z（字组）、N（形近护栏）、V（异体）类待审；本批 2b–2d 判停收口 | 每组判法（刻形模板／CNN、码位归一、书级形近表，或交 3a）；金标；码位口径；过判停闸（`algo=0`、`first_entry=0`）的 ★main 包与字格身份账 `u`（不落 book-text、不开待审） | `guji pipeline groups`、`promote mine`、`pair-attr`、`model`、`guji pipeline close-check --tier rough`、`guji text launch prepare --gate-only`；页级体检看 `guji pipeline round-check` 包里的 pages.tsv（页内正文待审 ≥5 格的页整页回 2b／1d 复核）；`guji uid sync` | [形近字处理](../../wiki/自动化流程/形近字处理.md)；3d 出 v0.1 规格 [3-文意与知识/出v0.1与导入book-text](../3-文意与知识/出v0.1与导入book-text.md) |

**人审以网站为终局**（sheldon 12-03）：第二步只留两类人点——2c 第一次进库的字、2d 金标与码位口径；其余要人看的格留给 [3a 文意判字](../3-文意与知识/) 先判，判不了的随 **3d** 落 `book-text v0.1` 后上网站（第四步）。第二步到「2d 判停过闸、标 ★main、入 `uid` 账」为止，**本步不写 book-text、不往 D1 开待审条目**。人审进库（裁定事件 harvest、落字形库）在 2c 做。

## 验收数据

每步过不过看数据。2b–2d 用 guji-agent `plugins/guji/scripts/step2_accept.py` 出表，标准见 skill `guji-step2-pipeline` 的「每步验收」。看图认字不单独作为放行依据。

## 规格与事实

- [冻结基线与重跑分级](冻结基线与重跑分级.md)：L0–L3；**已出 v0.1（3d）的册默认不整册重跑**，改待审单出裁定事件、`feedback collect` 落 book-text（第零节，用户 11-25 定）
- [3-文意与知识/出v0.1与导入book-text](../3-文意与知识/出v0.1与导入book-text.md)：2d 判停三问、3d 落 v0.1、R1–R6（原 2e 规格已迁至 3d）
- [bench统一入口](bench统一入口.md)：`guji bench`，任何一本书上测任何一个 benchmark，资源自动取
- [形近字族命令](形近字族命令.md)：`guji family`，2d 形近字族流水的薄包装
- 待审原因：[参考/待审原因](../参考/待审原因/)；5a／5b 模型、形近字对归属表：[参考](../参考/)

## 入口条件

- 第一步出口已过（1f）。
- 册在中心库、原图在 R2；册 yaml 钉好 `cv_version`、`code`、`corpus`、`glyph_pin`；没跑过的册钉最新 cv 版本。

## 出口

2d 判停：本批判停三问都是「是」（`algo == 0`、`first_entry == 0`，`guji text launch prepare --gate-only` 通过）。闸里另查两项，缺了判停：2b 本册有切分硬闸证据、复核通过、量的就是这次的包（`guji pipeline seg hardgate`；越过给 `--allow-no-hardgate 理由`），2d 生效配置挂了按对分类器（`glyph_match.stages.pair.model`；确实不做给 `--allow-no-pair 理由`）。过闸后标 ★main、字格身份账 `u` 入账并推中心库，交第三步 3a–3d。不落 book-text、不向网站开待审。自动放行错放目标 0。

## 初期人多、后期人少

| 小步 | 初期人做的 | 换成机器的条件 |
|---|---|---|
| 2b | 看新页型叠图 | 本书尺子覆盖已知根因；`seg gate`／`seg premain` 不挡；首跑出口 `seg audit` 一次扫完截字／漏框／整页错半列／并格／宽列／拼缝／T3／cut-gate（P0-G） |
| 2c | 第一次进库的字人裁 | 自动入库闸：分层盲读 ≥100 格 0 错 |
| 2d | 金标、码位口径、新放行类别上线 | 金标放行子集 0 错，独立盲读抽样 0 错 |

用户一轮花的时间超过 30 分钟，说明上游预选或金标没做好。

## 谁做

各书线掌握节奏（殿本 ZM、全唐文 QTW、史記 SJ）；GM2 流程与工具（原 A31）；CV2 切分、CV3 字库、CV4 判定字（形近字）；对位原 A34 已归档，暂归 GM2。派活表见 [跑CV管线](../../wiki/自动化流程/跑CV管线.md)。
