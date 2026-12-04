# benchmark 统一入口 `guji bench`

2026-11-28 起（Sheldon 定「每个 benchmark 统一接口、命令接进 guji-manager」）。任何一本书上测任何一个 bench，一条命令，资源自动取。
登记表与结果格式在 cv `open_guji_cv/eval/bench.py`，各 bench 的实现在 cv `eval/benches/`；本仓只管取资源（`guji_manager/bench/resources.py`，GM2 维护）与命令。
分派与接入验收：ai-team `domain/CV/规范/bench统一接口-2026-11-28.md`。

## 命令

| 命令 | 做什么 |
|---|---|
| `guji bench list [--book <书>] [--step <Step>]` | 列 bench；给了书标有没有金标、缺什么环境。末尾列还没接的老评测器和报表类命令 |
| `guji bench fetch <bench> --book <书>` | 只备资源不跑，打印每样资源的路径与版本 |
| `guji bench run <bench|@套> --book <书> [--vol …] [--arg k=v] [--params JSON] [--against <结果目录>]` | 备资源、跑、打分、对照、验护栏、写结果；regressed 时退出码 1 |
| `guji bench ab <bench> --book <书> --params JSON` | A（现行）、B（加覆盖）各跑一次，出 B 对 A 的翻转清单；有变坏退出码 1 |
| `guji bench guard [--heavy] [--legacy]` | 发版护栏：每个有护栏的 bench × 有金标的书（显式表读表，约定式分片看测试集仓里的书目录）；有金标却 skipped／no_gold、或读不到测试集仓，都按不过算；`--legacy` 连老框架 `guji eval guard` 一起验；`--job` 拆成任务库多单并行（见下「发版护栏并行」） |
| `guji bench show <bench> --book <书> [--history]` | 看最近一次 report.md；`--history` 列历次 |
| `guji bench run <bench> --book <书> … --job [--cv <tag／分支／提交>]` | 不在本机跑，交任务库由执行机跑（见下「交执行机」） |

例：`guji bench run cut-2d --book 988g3f0wsu`、`guji bench run decide --book 988g3f0wsu --arg set=small`。

## 资源从哪来

需要中心库读令牌（`eval "$(python3 ~/guji-dev-secret/gsecrets.py export)"`）。缓存根 `$GUJI_DATA_HOME/bench-cache/`（`--cache` 改）。

| needs | 取法 |
|---|---|
| gold | 测试集仓（`--dataset`，缺省 `GUJI_DATASET_DIR` 或 cv 旁边的 open-guji-dataset），记 commit。都没有（干净云会话、执行机）就自动稀疏克隆到 `bench-cache/dataset/`，只检出要的分片与 `guards/`；`--dataset-ref` 钉版本 |
| code | 书仓 guji-workspace/<书id>-*，克隆到 `bench-cache/books/<书>/`。取法同跑批准备（cv `rerun_prep.sh`）：本机有 `~/<书仓名>`（会话挂上的）就从它克隆、更新时先 fetch 它再快进；其次 `GUJI_BOOKS_DIR`（缺省 `~/guji-workspace`）下的书仓；都没有才直连 GitHub，克隆不了（会话没挂、没凭据）退回旧总仓 open-guji/guji-workspace 里这本书的目录。`--ws` 用现成的。更新拉不动报缺资源（`--offline` 才用旧检出） |
| config | `guji db pull --no-glyph`，跳过事件、身份账、待审单、审阅、output（部分副本，bench 不写库）；底库、PUA 表、组配置进 `datahome/main/.borrowed/` |
| glyph_lib | 改成整拉 `guji db pull`（连借库）并重建 `glyph.db`（没钉 glyph_pin 的册用它）；钉了版的册按 `guji glyph-db pin-build` 建 `glyph-g<N>.db` |
| raw | 只取金标涉及的页（bench 的 `plan` 给了页时），否则整册；按册钉的页表版本 |
| products | 各册 main 指针的产物包（`--label` 改），按标签缓存；先取到临时目录、完整了再改名 |
| corpus | 按各册**生效的** `corpus:` 总号（同 `guji job precheck`；不看钉子账最后一行）展开三层清单，缺的按 sha 从 R2 取回（同 `guji corpus fetch`）。`ctx.res["corpus"]`＝`{pin, by_vol, book_corpus: [本书整理本…], general_corpus: [引擎通用语料…]}`，`env.corpus` 记每册总号与清单哈希。没钉 corpus 的册报缺资源 |
| models | cv 运行时按钉子自己取回，这里只核令牌 |
| bench5b | 5b 评测集 `cache/glyph_bench`、`oov_bench`：缺了按钉死的 sha 核对冻结包 `train_bundle.zip` 再解（`eval/bench_bundle.py`，GM4 交来），包不在或 sha 不符报缺资源 |
| torch、gpu、ocr | 只核环境 |

**按步冻结包**（cv #2379，12-01 起；不是 needs 里的一项，按 bench 跑哪一大步自动取）：bench 从上一大步之后的冻结包起跑——`steps` 里最靠前的是切字步（含 `cut_gate` 等出口闸）的用 after-layout，识字步用 after-cut，定字步用 after-read；第一大步的、`mode: read` 的不用。`--arg frozen=<layout|cut|read|none>` 或登记表 `BenchSpec.frozen` 可改。
索引在测试集仓 `testsets/<书>/frozen/after-<大步>/<指纹12>.json`（书按目录名或 pages.yaml 的 `book_id` 认，殿本短工作区 id 先换书 ID），这本书没有就照旧、不报缺。有就按索引的 sha256 经 guji-data Worker 从 R2 取包体（读令牌即可，同模型文件；本机缓存 `GUJI_DATA_CACHE` 有就不下），核 sha 后解到 `bench-cache/frozen/<书>/after-<大步>-<合键>/`（合键＝各包「指纹:包体 sha256」，页表加页后指纹不变、包体变了也换目录），同一组包体复用。取不到、sha 不符、管线环境没装 `zstandard`（执行方领单前自检补装）都报缺资源，不回退到现行产物。
填进 `ctx.res`：`frozen`＝索引目录（cv 框架起跑前据此核缺页、页图 sha，对不上判 failed）、`frozen_root`＝解开的根（下有 `products/<册>/<step>/`）、`frozen_skip`＝索引 `partial_steps` 里的步、没有该步产物的页 `{册: {页: [缺的步…]}}`。**这些页 bench 记 skipped：不计分、不记 0、不算通过**，跳过页数报在 `metrics.skipped_pages`。`env.frozen` 记大步、各指纹与包 sha、出包的 cv、页数、`partial_pages`（冻结包缺步页数）。

**钉子**：各册生效的 cv_version、code、glyph_pin、corpus、model 及来自哪一层（含配置组），与 `guji job precheck` 同一读法（`jobs.precheck.pins_of`），整份记进 `env.pins`。`mode: run` 的 bench 开跑前再核：书仓 `code/` 与钉的 `k<N>` 不一致报缺资源；册钉的 cv_version 与本机 cv 不同只提醒（记 `env.pin_warnings`），因为 bench 本来常拿新 cv 量老书。

同机同书备资源串行（`bench-cache/locks/<书>.lock`），执行机同时领到两张 bench 单不会抢同一缓存。

缺任何一样报 `skipped` 并写明怎么补，不出半截结果；不回退到本机别处的字形库或产物。不写任何正式数据（`--arg update=…` 直接拒）。

## 结果

`./bench-results/<bench>/<书>/<时间>/`（`--out` 改）：`result.json`（schema 1：主指标、全部指标、护栏、对照、`env` 里的 cv／manager／测试集／书仓／中心库 rev／产物包标签）、`items.jsonl`（逐样本，翻转清单用）、`report.md`、`ctx.json`（资源路径）。
status 只有 ok、regressed、skipped、no_gold，跑崩了记 failed（护栏按不过算）。

**缓存上限**（11-30 起）：备资源前两条哪条不满足都淘汰——盘剩余不到 `GUJI_BENCH_FREE_GB`（缺省 15；盘小于它两倍时按盘的 35%，14G 小盘约 4.9G），或 bench-cache 自己占的（硬链进来的图不算，删了也不腾地方）超过 `GUJI_BENCH_CACHE_MAX_GB`（缺省盘的 35%）。按最近使用从旧到新删别的书的 `books/`、`products/`、`frozen/`、`work/*/<书>`、`datahome/<该书工作区>`，以及 `dataset-gc`、没别的书在跑时的语料钉版 `corpus-pins`（都能重取；不动本书、不动别的进程正拿着备资源锁或正在跑的书——跑的全程对书拿 `locks/<书>.use` 共享锁）。`work/<bench>/<书>/` 只留最近 `GUJI_BENCH_KEEP_WORK`（缺省 2）次；`--drop-work`（任务库单与 guard 缺省带）ok／no_gold／skipped 的这次中间文件跑完就删，regressed／failed 的留着查。书仓目录（`~/<书仓名>`）与 `~/.guji-data` 不在 bench-cache 里，不动。执行方领单前盘不够也会整个清掉 bench-cache。

## 交执行机（`--job`）

`guji bench run <bench> --book <书> [--vol …] [--arg k=v] [--params JSON] [--publish] --job [--cv <ref>] [--why …]`
交一张 kind=bench 的单（字段见 `guji_manager/jobs/spec.py` 模块头）。`--cv` 缺省本机 cv 的提交（有没提交的改动就拒）。
执行机照样 `guji bench run`，资源自己备（缓存 `$GUJI_DATA_HOME/bench-cache`，同机同书有锁），把 `result.json`、`report.md`、
`items.jsonl`（前 200 KB）写回任务结果，`guji job show <号>` 看。**不存包、不推库、永不标 main**（单上不收 book、base、
compare_to、run，output.pack 恒 false）；带 `--publish` 才另写 `bench_runs` 一行（用写令牌）。
结局：ok／regressed／no_gold 算成功（结论照实在结果里）；skipped（执行机缺资源）记 blocked，补齐后 `guji job retry`；跑崩记 failed。
不收 `--against`、`--ws`、`--dataset`、`--cache`、`--out`、`--offline`。heavy 级建议这样跑，light 级本机跑更快。
**版本下限**：单上记 `manager_min`（缺省交单机的 manager 版本，`--manager-min` 改）；低于它的执行方不领，单子留在排队等执行方自更新（新版执行方在领单 SQL 里过滤；还没自更新的旧执行方由任务库触发器 `attempt_manager_min` 挡，领单整批回滚）。`guji job submit --manager-min X.Y.Z` 对别的单型同样可用。

## 发版护栏并行（`guard --job`）

`guji bench guard [--heavy] [--book …] --job [--cv <ref>] [--publish] [--wait]`：护栏清单（同本机 guard 的口径）每个 bench×书 拆一张 kind=bench 单，各执行机并行跑；清单写到 `bench-results/guard-jobs/<时间>.json`。同配置（同 cv 提交、同参数）已有排队／在跑／成功的单就指向原单、不另跑（`--again` 强交）。`--dry-run` 只列要交哪些。
`guji bench guard --collect <清单> [--wait] [--wait-timeout 秒]` 收结果判过不过，口径同本机 guard：regressed、failed、护栏指标没出数、登记了金标却 skipped／no_gold、单子结束了却没有 bench 结果，都算不过。退出码 0 过、1 不过、2 还有没跑完的（没给 `--wait`）。`guard --job --wait` 交完就等着收。`--legacy` 老框架护栏不进任务库，本机另跑。
总表初稿另有「有跳过页」一节：bench 报了 `skipped_pages` 的单、以及 bench 没报而冻结包有缺步页（`env.frozen.partial_pages`）的单都列出来，单子本身照五类判。
有跳过页（`metrics.skipped_pages`>0）的结果缺省不当基线：`baseline --promote` 不升、`--publish --baseline` 只写普通结果；确认少测这些页也可当基线再加 `--allow-skipped`。

## 写进中心库（`--publish`）

**只发有结论的**：`ok`、`regressed` 才写；`skipped`（缺资源）、`no_gold`、`failed` 带了 `--publish` 也不写，只打一行说明（CV0 11-29）。

Sheldon 11-28 定：建 `bench_runs` 表，只有带 `--publish` 才写（`run`、`ab` 的 B、`guard` 都认），`--baseline` 标基线、`--note` 写一句。一次 run 一行（主键 `<bench>/<书>/<时间>-<result.json 短 sha>`，重发不重写；`ran_at` 是 UTC），存 result.json 原样与常用列（状态、主指标、cv／manager 版本、测试集、中心库 rev、参数、谁跑的），不存逐样本。跑崩的不发。`guji bench show <bench> --book <书> --central` 看库里历次（缺省只列 ok／regressed，`--all-status` 全列）。**作废**（CV0 11-28 定）：不删行，`guji bench void <run_id>… --note 原因` 把 status 改 `void`、去掉基线标记、note 末尾记原因与 `GUJI_ACTOR`；`show --central` 缺省不列。结果作废了要重跑的，重跑后照常 `--publish --baseline`。要写令牌与 `GUJI_ACTOR`。

### 基线按 cv 版本留（CV0《bench与护栏可信度-2026-11-30》第三节，11-30 起）
- `--baseline` **只收正式版 cv**（三段数字 `X.Y.Z`，rc／dev 的 `X.Y.Z.devN+g…` 拒标），**不再清同 bench＋书的旧基线**：每版一条、互不顶掉。`--job --baseline` 要 `--cv vX.Y.Z`（已发 tag）。
- **护栏取哪条**：跑 rc／dev（cv 记 `X.Y.Z.devN+g…`）时取同 bench＋书、`baseline=1`、未作废、正式版且**低于 X.Y.Z** 的最高一版，同版取 `ran_at` 最新。一条正式版基线都没有时退用最新一条非正式基线，标「过渡基线（非正式版 cv）」，用正式版重标后自然退出。
- **金标比对按分片**：结果 env 记 `gold_tree`（本次各金标分片 rel → git tree／blob sha）；与基线的分片不同 → 「金标变化·待重标」，不算 ok 也不算 regressed，不拦发版。旧行没有 `gold_tree` 的按其 `dataset` 提交在测试集仓现算。`dataset` 列是整个测试集仓 HEAD，不拿来判。
- `guji bench baseline <bench>… --book <书>… [--for vX.Y.Z]`：列基线、指出护栏会取哪条（`→`）。
- **分批写与完成标记**（CV0 12-01）：`--promote` 每批 40 张（`--promote-batch` 改）写，单批遇中心库 overloaded 只重试该批；表 `bench_baseline_sets` 每版一行，开写记 writing、全部写完才改 done 并记 tag 树。护栏取基线跳过 writing 的版本（退回上一完整版）；中途失败照原命令重跑即可补完。
- **发版后升基线**：`guji bench baseline --promote vX.Y.Z --from bench-results/guard-jobs/<时间>.json [--dry-run]`——清单里 ok、金标冻结、cv 提交的树与 tag `vX.Y.Z` 的树相同的单升为该版基线（中心库已有同 bench＋书＋cv_git 的 ok 行就改那行，否则按结果新写；`cv` 列写正式版号，原 rc 版本串记进 note）。不另跑。
- `guard`（本机与 `--collect`）每张单附所比基线（cv、run_id、主指标差）、按五类（ok／regressed／failed·不可信／failed·跑崩／no_gold／金标变化）标；`--collect` 跑齐后在清单旁写 `<清单名>-总表初稿.md`（五类计数、非 ok 明细、差 >1% 或主指标 0／None 的「数值变了但 ok」、比过渡基线的单）。regressed 仍按 cv 护栏阈值判（主指标没登记方向，manager 不按数值自判变坏）。
- **rc 期间冻结金标**（CV0 12-01）：`guard --job` 缺省把交单时测试集仓 HEAD 钉进每张单（清单里 `dataset` 也记），rc 期间合进 dataset 的金标只进下一版；要别的版本用 `--dataset-ref <提交>`。
- 护栏清单（不点名 `--book` 时）：殿本非页面类 bench 只跑书 id `96mid1ogzk`，`siku-zongmu` 只跑页面类（bottom-border、page-type、page-type-special、seal-box、unsupported-layout、page-survey、layout）；脉经 seal-box、脉经 cut-2e-denoise 移出（规范第五节已知项，`bench/cli.py` `GUARD_SKIP`）。

## 发版护栏自动化（12-01 起，用户同意、CV0 定口径）

`scripts/cv_guard_auto.py`，由本仓 Actions `cv-guard-auto.yml` 每 30 分钟跑一次（不用 AI）；状态、清单、总表存本仓 `guard-auto` 分支（`state.json`、`rounds/<版本>/`；`known.json` 已知不过清单（各项 bench、book、status、cls、match_rcls（比对用的原因类，缺省空）、rcls 标签、why、owner、until）、`no_promote.json` 已知不升清单（bench、book、why、owner、until），都由 CV0 维护）。
**护栏不挡发版，只在升 MINOR 时跑**（用户 12-01 定）：rc 上只跑 manager 真全套，绿了就可打 tag；护栏整轮只在 `vX.Y.0` tag 之后跑、分析、升基线，PATCH 版（`vX.Y.Z`，Z>0）不跑护栏；有回归走下一个 PATCH 修。
1. **rc 全套**：cv 有还没打 tag 的 `rc/vX.Y.Z`（≥ `GUARD_AUTO_SINCE`，PATCH 也跑），头稳定 20 分钟后在 rc 头配 manager dev 跑真全套，结果发 CV0（绿＝可打 tag）；rc 换头就在新头上重跑。
2. **交单**：`vX.Y.0` tag 出来后，在 tag 提交上 `guard --job --heavy --cv <tag 头>`（`--manager-min` 取 manager 最新 tag；金标钉交单时测试集仓 HEAD）。
3. **收单**：`guard --collect` 跑齐后出总表初稿和 `<清单>-判定.json`，「同前已知」＝上一轮（较低版本）或 `known.json` 里**同 bench＋书＋状态＋五类＋原因类**的不过（原因类变了不放过，CV0 12-01）。结论发 CV0：没有新不过＝「无新回归」；否则列新不过的单号，请看是不是 cv 引起、要不要下一个 PATCH 修。
3b. **升基线**：出了结论就 `baseline --promote vX.Y.0 --auto`：status ok、trust ok、金标冻结且与基线同、`frozen_config_drift` 空、`score_rev` 与基线同（cv `BenchSpec.score_rev`，改计分口径 +1）、带方向的护栏指标对基线持平或变好（主指标没登记方向时不许变）、不在不升清单（`no_promote.json` 全部，加 `known.json` 里 status=regressed 的、原因类为金标变化或 bench 缺陷的，CV0 12-01），全满足才自动升；首个基线直接升；照 #1548 分批写。没升的（留卡＋不升）列进总表「没升基线的单」并发 CV0。其余写进 `<清单>-升基线.json` 的 held，发 GM2 出卡给用户点，点了执行 `guji bench baseline --promote vX.Y.0 --from <清单> --only-jobs <单号…>`。
4. known.json 里本轮没对上任何不过单的条目，总表末尾列「可撤已知」并随结论告诉 CV0，CV0 确认后再撤（CV0 12-01）。
5. 用户点卡认可变差、带 regressed 升基线的（`baseline --promote --only-jobs … --accept-regressed`），错格按格号登进 known.json，标 `"in_baseline": true`、`cells: [格号…]`：只作记录（谁负责、何时撤），不参与比对、不进不升清单、不列「可撤已知」（GM2 12-02）。
6. **按册分报（CV0 12-03）**：结果 `metrics.by_vol` 为 {册: {指标…, guards: [护栏…]}} 时（一张单跑全书，不拆单），各册按自己的护栏判 regressed（任一册 regressed 即 regressed，总的 status 不再单独作数；不可信／跑崩照旧），升基线也认这个；对基线按册比同册（基线没分册的册不比），任一册主指标差 >1% 进「数值变了」，自动升基线时任一册带方向的指标变差就留卡。总表主指标列加「按册 1:…，2:…」。没有 by_vol 行为不变。bench_runs 不改表，by_vol 在 result JSON 里。
7. **身份账覆盖（CV0／CV4 12-03）**：decide／decide-gate／decide-groups 交单（run、ab、guard、`--job`）的 `strict_uid`：这版缺省不带、`--arg strict_uid=1` 显式开（CV0 12-03；冻结快照切分不在中心账，等 bench 副本里先 advance、cv #2575 strict 不中断打分落地后改回缺省开，开关 `STRICT_UID_DEFAULT`，开了也只在 cv 认时带）。cv 出 `metrics.uid_gap_pages`（现行切分没进字格身份账的页数）与 `uid_gap_strict`；可信门只在带 strict 时判 failed。**promote 拒升与 strict 无关**：`uid_gap_pages > 0` 一律不升（同 human_leak），补法「先 `guji uid advance`，再 `guji db sync`，再重跑 decide」；总表也列这一条。以后重标基线统一带 strict。冻结快照的切分多半早于身份账：decide 三项在 bench 一次性副本上跑时 manager 设 `GUJI_BENCH_UID_ADVANCE=1`，cv decide-bench 两段走：先用现行代码跑 exp，再 `guji uid advance <册> --products <这份产物>` 进**副本**账（不 db sync，下次 `db pull --force` 丢弃；`--ws` 用本机常用副本时不设），只重放 char_decide 再打分（CV0／CV4 12-03）。advance 时旧 u 接不上又挂人裁／AI 裁定／钉子的格记 `uid_gone_ruled`，>0 cv 可信门判 failed、promote 拒升（不分 strict）；`uid_gone_cells`、`uid_new_cells` 只给人看。
8. **A/B、rerun 两臂收尾前补入账（12-03）**：执行机不自动 advance（`hooks._uid_advance` 见 `GUJI_JOB_ID` 跳过），切分变了的页带 u 的人裁会在 char_decide 里丢。单子的步骤段含 char_decide、这册启用了 u 时，runner 拆两段跑：先跑到 char_decide 前一步，`guji uid advance <册> [--pages]` 入本机账，再从 char_decide 跑到底；跑完把本机账文件原样放回（不推中心库，下张单 db pull 不见本地改动）。前半段有失败页就不入账、不跑收尾。入账失败只记 `uid_advance` 结果、不挡单。
4b. 本地看要做什么：`python scripts/cv_guard_auto.py tick --state <guard-auto 检出> --cv <cv 检出> --dry-run`；接入手动交的一轮：`… adopt --state … --ver 0.10.14 --manifest <清单> --head <rc 头>`。
仓库密钥：`JOBSDB_TOKEN`、`GUJI_DATA_TOKEN_PROD`、`CLAUDE_RELAY_TOKEN`。
