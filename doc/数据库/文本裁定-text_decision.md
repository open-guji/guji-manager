# 文本裁定：text_decision 表与落地流程

> 2026-12-13 定稿（Web 线，Sheldon 12-12 定方案、12-13 切换完成）。**单字决定（原 `events` 里 `kind=confirm` 等）和网站读者投票都在这张表**。
> 「谁算人裁、什么算落定」的规则只在 Worker `worker/src/service/decision.ts` 一处（guji-workspace-data 仓）；manager／cv 里一律经 `guji_manager/decisions_client.py`，不要再写 `FROM events`、`kind='confirm'`、`level IN (...)`。
> 待审条目（问题）仍是 `pending_items`，见 [待审条目与裁定事件](待审条目与裁定事件.md)；本页讲「答案」那一半的现行存法。两页冲突，单字决定的部分以本页为准。

## 一、为什么搬

原来单字决定是 `events` 表里 `kind=confirm` 的行（32 万行，占 events 大头），events 还混着别的 stream 与一堆已不用的列，读者票另走 `web_inbox`。三处各有一套「什么算人裁」的写法，改一处要改几十个读口。12-12 定：

1. 单字决定搬进专门的表 `text_decision`（machine 级也搬），沿用原事件 id，只留有用的列。
2. 规则只写一份（Worker 里的 `DecisionService`／`TextDecisionService`，代码文件而不是独立服务），读写口全部走它，有 lint 测试守着（`service/` 外不许写落定 SQL）。
3. 会员票（读者、editor）也直接写这张表，用 `confirmed`／`confirmed_by` 表达「editor 确认过才落地」；不再镜像本机 jsonl，不再双写。
4. 迁移不双写：建新表、读写一起切、核一致后才删旧行。

## 二、表结构

主键 `(ws, id)`；`ws`＝中心库工作区，`id`＝决定 id（搬来的沿用原事件 id；网站票见第四节）。隐含 rowid 当 `seq`（按落库先后增量翻页）。

| 列 | 含义 |
|---|---|
| `book` | **册名**（`003`、`02`…，不是书 id） |
| `unit` | `cell` 单字｜`gap`／`span` 一段类（表已支持，一段类的网站投票未做） |
| `u`／`u2` | 字格永久编号（册内唯一）；单字 `u` 可空（老数据没有），但必须带 `cell_key`；一段类 `u` 起、`u2` 止 |
| `cell_key` | 格号 `册:页:列:序`，单字必带（Worker v0.1.33 起不带回 400） |
| `sub` | 一段类子类（标点、分段、专名…） |
| `kind` | 单字：`confirm`（定字，`value`＝字）、`not_a_char`、`seg_defect`、`damaged`、`figure`、`unrec`、`nochar_ack`、`skip`；一段类：`adopt`／`keep`／`other` |
| `value` | 定的字（单字一个字；一段类可多字；`keep` 不带） |
| `item`／`item_ver` | 对应的待审条目 id 与版本（可空） |
| `level` | `human`（editor 以上）／`ai`／`machine`／`model`／`reader`（会员、匿名） |
| `submitted_by` | 提交人：`member:<会员号>`、`anon:<voter>`、脚本名 |
| `source`／`batch`／`ts`／`note` | 来源标签、批次、时间（ISO，写入时校验）、备注 |
| `extra` | JSON。搬来的行有 `_ev` 信封（`actor/seq/reviewer/source_format/target/p`，cv 往返还原用，键集固定）；网站票有 `_vote`（整张票）与 `_key`（原键） |
| `confirmed`／`confirmed_by`／`confirmed_at` | 是否已确定；`confirmed_by`＝会员号或 `auto`（脚本、模型、reviewer 以上自己写的自动确定） |
| `consumed`／`consumed_ver`／`consumed_at` | 是否已落到 book-text dev（**只有落到 dev 之后才写**，且只能标已确定的 human／reader 行）。新写的 human／reader 行起初 `consumed=0`（待落地）；ai／machine／model 行为空（它们只是候选，不落地）；存量搬来的行为空＝按旧口径逐格比对。`consumed_ver` 的取值见第五节 |
| `ingested_at` | 入库墙钟时间（12-13 加，GM2 auto_pages 按它找「新进来的人裁」） |

索引：`text_decision_ws_u (ws,u)`（12-13 补，pending-live-index 靠它）、`text_decision_to_land`（已确定未落地）、`text_decision_to_confirm`（未确定的读者票）、`_cell`、`_item`、`_by (submitted_by,ts)`、`_ingested (ws,ingested_at)`。建表与迁移文件在 guji-workspace-data `d1/migrations/2026-12-12-text-decision*.sql`、`2026-12-13-*.sql`；表由 `d1-migrate` 工作流建（正式库 DDL 要用户点头）。

## 三、谁算落定（读口径，只在 Worker 一处）

- **落定**＝`kind` 属于落定类（confirm、seg_defect、not_a_char、damaged、figure、unrec、nochar_ack）且 `unit=cell`，并且是人裁：`level='human'`，或 `level='reader' AND confirmed=1`（会员票被 editor 确认后按 human 算）。`ai`／`machine`／`model` 只是候选，不算落定。
- 网站待审页（Worker `pending-live`／`pending-doc`／`pending-live-index`）、manager 的 `human_by_u`／`pending_stats`／`majority_gold`／`settle_sync`、cv 的 char_decide 读人裁，口径都是它。
- 12-13 把落定读口切到 text_decision 前后，新旧口径逐行对账 0 差异。

## 四、写入：三条路径

| 谁 | 怎么写 | 写成什么 |
|---|---|---|
| **网站读者／会员** | 边缘函数 `/api/cellreview` → Worker `POST /v1/web/vote` | 一票一行**未确定读者行**：`level=reader`、`confirmed=0`、`source=web_ballot`；整张票在 `extra._vote`（含 `role`、`voter`、`ts`、`item`、`ver`、`choice`…），原键在 `extra._key`，id＝`<原键>~<ts 毫秒>`（同票重发幂等；同人同条目再投＝新一行，读的人按原键取最新）。**连 reviewer／editor／admin 的票也先这样记**，会员角色只记在 `_vote.role` |
| **manager／cv（脚本、模型）** | `guji db push/sync`（`decisions/pending/*.jsonl` → `POST /v1/decision/submit-many`）、`land-web`、`pick2`／`refvotes` 等直接 `submit_events` | 带 `by`／`level`／`confirmed` 如实写：人裁 `level=human`，脚本 `machine`，模型 `ai`；只有 main 令牌能带这几个字段；单字必带 `cell_key`，≤500 条一批，同 id 幂等 |
| **editor 确认读者票** | `POST /v1/decision/confirm`（caller 为会员且角色够） | 把读者行 `confirmed=1`；不新写行 |

令牌：网站边缘（webinbox 令牌）只能 `POST /v1/web/vote`；web 令牌可 `submit`／`confirm`（只报会员／匿名身份）；main 令牌（manager）才能 `submit-many`、`consumed`、`void`、`to-land`、批量回填。所有写只落 main 分支，且要 main 开着写。

**「磨损、污渍」勾选（12-15）**：精校页字框图下的可选复选框＝票里 `no_glyph_lib: true`（整张票在 `extra._vote`）。`land-web`／`cellvotes` 落人裁事件时写进 `payload.no_glyph_lib`（只对 confirm／seg_defect／damaged；figure、unrec、nochar_ack 本来不进库不写），随 `extra` 原样进 text_decision。字形库消费者（`glyphdb_admit`、cv `book_lib_sync`、重放）认它：照常算已裁、不进字形库；book-text 里的字照常。已有同字人裁没标、新票勾了，算不同票、补写一条带标记的人裁；新票没勾不撤旧标记。

**「异体字形」勾选（12-25，Sheldon）**：字认得出，但这个写法 Unicode 未收，所选的是最相近的字。票里 `approx: true`（edge 只认布尔 true）；`land-web`／`cellvotes` 落人裁事件时写 `payload.approx`（只对 confirm／seg_defect），即既有的「近似字」标记（overview#276）：书文里照填所选的字，近似说明出在侧表（`render.approx`），字形库 `consumers._apply_approx` 记近似标注（像某字但不是，不当该字的标准刻例）。与「磨损、污渍」可同时勾，互相独立。已有同字人裁没标而新票勾了，算不同票、补写。**book-text**：两个勾选同时由 `guji fmt-land` 落进标注层 `type=glyph`（`kind=variant`／`worn`，spec 11），一格一条，书文字不变。

会员票规则（Sheldon 12-12）：匿名与 reader 的票**不自动落字**；reviewer／editor／admin 的票自动落——「自动」由 manager `land-web` 核完再做（见下），不是网站写入时直接当人裁。

## 五、落地流程（票 → 文本）

```
读者在精校页点一票
  → 边缘函数 → Worker /v1/web/vote → text_decision（reader、未确定、consumed=0）
  → 网站待审页：这格仍待审（读者行不算落定）
  → manager land-web（云端 Action 每 10 分钟一轮，按书；游标合并看 web_inbox 与 text_decision）：
       web_inbox.fetch("cellreview") 读票 = web_inbox 旧行 + text_decision 的 web_ballot 行，同键取新
       分流：role 为 reviewer/editor/admin 才进快道（may_land）；匿名/reader 留着
       核：条目现行（ver 对得上、未撤下）、册有身份账、u 属于这册、u 在 book-text 现文本、册不是 1.x（1.x 要点头）、
            库里同 u 已有不早于票的人裁则让位
       过 → 确认这一票本身（`POST /v1/decision/confirm-many`，confirmed_by＝投票人会员号；level 仍是 reader，
            reader＋confirmed 按 human 算落定）——不再另写一行人裁（老 web_inbox 票没有 text_decision 行，才另写）
            → 按 u 改 book-text（每册一个提交，`do_book`，推 dev）
            → 落完当场标 consumed
       不过 → 留给定时 collect，理由进 `留给collect.tsv`
  → 读者票要落字：editor 确认（`confirm` 或以自己名义投同一票）
```

**consumed 怎么管（12-13 起）**：已确定的人裁落进 book-text dev 后才标 `consumed=1`，`consumed_ver` 记落在哪：

| consumed_ver | 意思 |
|---|---|
| `<text_version>`（如 `0.1.16`） | 这格 book-text 里就是这个字（落了，或本来就一致）；书 ID、册号决定行上已有，不重复记 |
| `superseded` | 这格后来有更新的人裁，这条不用落了 |
| `no-text` | 不改文本的决定（认不出、破损、确认无字、切坏…），文本等重放 |

谁标：`land-web` 落完当场标（改字的格要这册推成功才标；1.x 的 PR 没合不标）；别的路径落的字（收单、console、cv 重放）靠 `guji decision consumed-sweep <书ID> [--apply] [--vols] [--legacy]` 补标——待落地（consumed=0）的决定逐格同 book-text 现文本比，一致才标，不一致留着等落；云端 land-web 每轮跑通后顺手跑一次（`LAND_WEB_SWEEP=0` 关）。兜底 `guji decision consumed-audit <书ID> [--reset]`：核标了 consumed 的格 book-text 里是不是真是那个字，不是就报，`--reset` 撤回标记重新待落地，偶尔跑一次即可。`GET /v1/decision/to-land` 因此就是「已确定、还没落进文本」的真待办清单（存量行 consumed 为空，不在内）。

脚本侧的决定（cv 重放、字形、对校、pick2 等）直接 `submit-many` 写 human／ai／machine 行；落地后同样靠上面的 sweep 标 consumed。

本机缓存：`guji db pull` 把 text_decision 按 rowid 增量落成 `<数据目录>/feedback/decisions/<册>.jsonl`（cv 读的只读缓存；未确认的读者票每次整刷）；pull 到 `decisions/` 目录就是 cv 切到新读法的开关。cv 写的新决定先进 `decisions/pending/*.jsonl`，`db push/sync` 成功才并进并删 pending。

## 六、Worker 接口速查（guji-data，`data.open-guji.com`）

| 接口 | 谁 | 说明 |
|---|---|---|
| `POST /v1/web/vote` | webinbox／web／main | 网站精校票（见第四节）；main 令牌可 `{votes:[…≤100]}` 批量回填，幂等 |
| `POST /v1/decision/submit` | web／main | 写一条；级别由身份定，web 令牌不能自带 level／confirmed／by／id／ts |
| `POST /v1/decision/submit-many` | main | ≤500 条，请求体 ≤2 MiB，坏一条整批不写，同 id 幂等 |
| `POST /v1/decision/confirm` | web／main | reviewer 以上确认读者行；已确认回 409 |
| `POST /v1/decision/confirm-many` | main | 脚本替会员确认读者行：`{ws, items:[{id, by}]}`，`by`＝投票人会员号；land-web 核过管理员以上的票后用 |
| `GET /v1/decision/list` | 非 webinbox／exp | 条件：`ws`、`book`、`u`、`item`、`by`、`level`、`confirmed`、`consumed`；翻页 `after=<ts>\|<id>`、`since_seq`、`since_ingested`（回 `next_ingested`）；`format=row` 回原始表行（带 `seq`，`db pull` 用） |
| `GET /v1/decision/to-land`、`POST /v1/decision/consumed` | main | 待落地清单与标记；`consumed` 带 `reset:true` 撤回标记（兜底核对用） |
| `POST /v1/decision/void` | main | **硬删**撤销（`ids` 或 `book/keys/us/batch`，≤5000 行，缺省先 `dry_run`）；撤 confirm 走 `ruling_void`（两边一起撤） |
| `GET /v1/web/my-history` | web | 会员的判字投票历史，读 text_decision（同键取最新，盖过 web_inbox 旧票） |

manager 一律用 `guji_manager/decisions_client.py`（`DecisionsClient`：`iter`／`list_page`／`rows_page`／`iter_ballots`／`to_land`／`submit`／`submit_many`／`confirm`／`mark_consumed`／`void`）与 `decisions_sync.py`；命令 `guji decision list|count|to-land|consumed|submit|pull|push`。

## 七、没迁的与已知缺口

- **仍在 `web_inbox`**：放行错判（`released_wrong`）、参校复核（`ref_review`）、字形簇投票（`cluster_vote`）、二选一卡（`pick2`）、补描述（`cellreview` 里 `ud:` 键）、老按批号票（`cr:<rev>:`，986 行）；改字意见／一段类（`charfix`）归「一段类」线。其余票种迁移时照第四节的做法各定 `kind` 与 `_vote` 封装。
- **旧行保留**：`events` 里 `stream=events, kind=confirm` 的 32 万旧行还在，作备份；删除前要对账、做私有备份并请用户点头（Sheldon 12-13：稳定运行一段时间后再议）。期间撤销一律走 `ruling_void`。
- **回填工具**：`guji-workspace-data/scripts/backfill_text_decision.py`（events→text_decision，`--apply --allow-main`，≤2 个并行进程，D1 3 个以上并行写会让网站接口 503）、`backfill_web_ballots.py`（web_inbox 精校票→读者行，`--apply`，可重跑）。
- **consumed 现状**：只有 12-13 之后新落的（land-web 标的、sweep 补标的）有标记；12-12 前搬来的存量行仍为空，要补标可 `consumed-sweep --legacy`（逐格比，只标对得上的）。
- **孤儿「已取代」标记（0.8.200，GM4 12-28 定）**：`consumed-sweep --orphans` 只读、只数；**`--reset-orphans` 目前不许用**（撤标后旧票会重新待落字，要有人先定范围和备份）。runbook：只跑 `--orphans`。
- **未做**：editor「确认」按钮与待确认队列；读者票硬删入口；一段类（gap／span）的网站投票与表；`auto_pages` 重开自动重算要执行机升版并 `db pull`。
- **D1 限制**：一条语句最多 100 个绑定参数（列表用 JSON 数组参数加 `json_each`）；大表查询要有索引（12-13 复测：缺 `(ws,u)` 索引时大书整本待审计数 36 秒超时）；UPDATE…FROM 会物化来源行，要分批用子查询限量。

## 八、相关文档

- 设计过程与决定记录：ai-team `domain/网站与运维/规范/text_decision切换与接口-1212.md`；网站仓 `docs/` 的读者反馈、讨论区整合方案。
- 往返比对：ai-team `domain/CV/CV0/text_decision往返比对-1212.py`。
- 待审条目：[待审条目与裁定事件](待审条目与裁定事件.md)；网站收件箱：[网站收件箱](网站收件箱.md)；中心库总表：[中心库](中心库.md)。
