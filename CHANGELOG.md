# Changelog

版本号规矩见 `doc/版本号规矩.md`（2026-11-03 起，同 open-guji-cv）。本文件记录**全部**版本（含 PATCH）；动代码的 PR 投 `dev`，在 `## [未发版]` 下加一行、写明档位；切 rc 时改成 `## [X.Y.Z] - 测试中`，发版时改成日期。

## [未发版]

- PATCH（12-06，GM4，用户定「认不出」拆出来）：无法识别字事件从 `v=figure`＋`unk` 拆成独立 `v=unrec`，**第一期只改读口**，两种写法都认：`levels.SETTLED_VS`／`lint.CONFIRM_V`／`pack_stats`／`cellvotes.EXCLUDE_VS` 加 `unrec`；新 `levels.unk_of`（unrec 缺描述取「无法识别」）；`figures.figure_cells`、`crop_exclude` 消费者、`collect.figure_want`／`current_figures` 认 `unrec`。写口（`payload_of("unrec")`）不变，等 cv 读口与 Worker `pendinglive.ts` 的 `HUMAN_VS` 镜像也认 `unrec` 后再改（第二期）。

## [0.7.106] - 2026-12-06

- PATCH（12-06，GM3）：`guji text crops` 的实现从 `tools/dianjiao/crops.py` 移进包内 `guji_manager/text_crops.py`，装包后可用（原先装包会报「要在源码仓里用」）；新增 `--per-sheet N` 把拼图按 N 格分页（3b 看图包常用 18），`items.tsv` 加「拼图页」列。新增 wiki「看图出图」与命令速查一行。不改行为（缺省仍出一张拼图.png）。
- PATCH（12-06，GM4）：①`guji close-check` 缺 `--pages` 且本机没有书影缓存时，改按 `products/<册>/glyph_match` 列页，仍为 0 页就报错退出（原先显示「0 页」、全部项空过）；②`guji export` 遇「产物切分不是账上现行那份」时打印 uid sync 的完整步骤（先 `--local --no-push` 演练、再入账推库、写库前读写库锁）；③`guji db push/sync` 写前读 ai-team 写库锁（全唐文/殿本，复用 scripts/vol_gate.py）：缺省只提醒，`GUJI_LOCK_ENFORCE=1` 硬拦，锁里「谁：」等于 GUJI_ACTOR 的持锁人放行，`GUJI_LOCK_SKIP=1` 跳过；④`guji pending add` 手挂卡自动带 `alt`（取本机 `products/<册>/glyph_match` 的 3a 候选，网站读 alt 不读 cands；没取包会提示，land 的 audit alt 仍会按图重算覆盖）；⑤新增 `guji publish-batch <书ID> <册…> [--from-file F] [--min-gap-hours 3]`：带节流、幂等、册号可放文件，发成功才清，退出码 3＝节流未到，供常驻定时任务每轮调用（容器重启不丢请求）。
- PATCH（12-06，GM4，GM2 事后审 #2052 的跟进）：①写库锁判定挪进包内 `guji_manager/write_lock.py`（pip 装 tag 时 scripts/ 不在包里，原先从 scripts/vol_gate.py 加载会被异常吞掉、检查静默失效）；②持锁人放行改为 GUJI_ACTOR 与锁里「谁：」相等（或「谁：」按 - 切首段相等），不再做前缀匹配（GUJI_ACTOR=GM 不放行 GM4 的锁）；③`guji publish-batch --from-file` 整行 `#` 注释跳过（原按空白切词会把注释里的字当册号），发成功清空时保留注释行。
- MINOR（12-06，GM3）：`guji text ctx-ruling write` 的 `--cells` 加第 5、6 列（独立看图路的字与把握），写成 `ab`／`conf_ab`／`ev=["vision"]`，放行闸按两路核（不同字或非 high 就 `admit_ok=false`）；新增 `--require-second`（缺第二路一律不放）。没给第二路照旧写，只提示「只有一路」。文档：`AI放行规则.md` 第 16 节；`验收标准.md` 加 3b/3c 错率线（暂定，Wilson 上界，标点 ≤5%、专名每类 ≤10%）。
- PATCH（12-06，GM3）：`AI放行规则.md` 第 16 节更正依据并加一条：看图路必须盲看（非盲看图 5 格支持 AI，盲看只剩 1 格）。
- PATCH（12-06，GM2）：执行方领单前自检：读不了缺省书（四库总目）私仓时，不再整机不领单，只跳过那部书的单（`claim(skip_books=…)`），全唐文、脉经等其余书照领；说明写进 worker.note（12-06 w2-2/4/15 空转 11 小时）
- `guji text crops`：产物包缓存按 --ws 分目录，修不同书同册号串包（朱楓林／脈經册 1、史記／殿本册 04）。
- PATCH（12-06，GM1）：1d 折口闸并入开书流程：新书进度表 `steps.1d.page_edges`；`guji start book-check` 在页钉位已 done 而折口闸仍 pending 时报缺项（老进度表无此项只提示）；doc 1d 出口与 wiki「整理本与页钉位」写明用 `guji start page-edges` 扫页首末列（该命令见 #2030）。
- PATCH（12-06，GM1）：doc/1-新书启动 写入通用规矩——自家文本整理一律用 Book id（书仓、book-text 目录、位置表），Work id 只用于作品层；并列出本仓现有 Work id 用法。纯文档。
- PATCH（12-06，GM1）：文档：第一步 README 1d 行补 page-edges、pins-sample／ingest；wiki 折口闸一节写明小注页照常比。
- PATCH（12-06，GM1，sheldon 12-06 定）：`guji start book-check`：体检单第二节写了「无整理本」的册，要有 M2／M3 机检结论（M3 偏离列逐列看图未解释偏离＝0；M2 ≥0.9 全看图真错＝0、超 1% 先查漂移），缺则报缺项；有整理本的册不受影响。体检单模板加「无整理本册的机检出口」一节（含 30 页按目标错率定页数）。
- PATCH（12-06，GM1）：`guji start page-edges`：首／末列含双行小注的页不再整页跳过，改为小注一段按「先右行 a、后左行 b」排序后照常比（与整理本 `<a|b>` 一致）。汉书册 01 扫页 98→189（跳过 11 页是表格列），候选仍是原来 2 个、无新增假报；史記 01／11／24 册 0 候选。「含小注列」计数改为「已比」。
- PATCH（12-06，GM1）：`guji start page-edges` 适配汉书等非全唐文的书：整理本头键兼认「首词」与「整行」（汉书页钉 head 为整行），册 yaml 无 references 时读 `config/book_defaults.yaml`，册号按数值认（用 cv same_number，`01`／`001`／`1` 同册）（原先汉书扫 0 页）。
- PATCH（12-06，GM1）：`guji start page-edges`：首／末列恰等于整理本半叶首／末整行（≥2 字的短列，如考證末行）不再假报折口（史記 24 册 p162 原报末差 6）。
- PATCH（12-06，GM1）：`guji start page-edges` 读册 yaml `page_kinds.table_cols`（及产物里 table_column 拒因）：首／末列是表格列（不切、没字）的页不比，不再假报「整理本末行多出」（史記 11 p166）。
- PATCH（12-06，GM1）：新增 `guji start page-edges`（只读）：页首末列对整理本半叶首尾字级比对，分整页错位／整行偏移／折口(短列)／折口候选；产物 seed_admit 或 char_decide 都认，首末列含小注的页不比。061–120 抽 30 页看图全真错（全唐文）。
- PATCH（12-06，GM2）：`guji launch prepare` 的 `chapter_for` 不再写死三位：章号走 `swap.chapter_of`（cv `core.volume_id`，按全书册数位数；脉经第 2 册应为 `2` 而非 `002`）；`--chapter` 能读到册配置就补到配置位数，读不到原样用。
- MINOR（12-06，GM2）：新增 `guji bench release-sample count|sample|summary`：形近字放行抽样查准率（GM4 的 C 与 GM2 P3 方案 A 合一）。按「组类型×放行通道」分层、固定种子逐位可复跑、--ledger 去重；summary 按层算累计 n、错数、95% 上界（0 错=3/n），每层累计 300 格 0 错证 ≤1%，错放>0 退出 3；只收 level=human，AI 银标不进。只读中心库。
- PATCH（12-06，GM2）：`guji_manager.ops.renumber --apply` 末尾提示「先 git add -A 并 commit 再跑 local_check」（改名未提交时锚点漂移检查误报）。
- PATCH（12-06，GM2）：护栏判单（`_guard_bad`）加严格口径断言：metrics.lib=heldout（cv #2706 起）时要求 lib_holdout.removed>0 且 human_leak==0，否则不过；旧 cv 不报这些键不判。形近字 benchmark A。
- PATCH（12-06，Book）：`guji start v01`（launch/v01.py）认书仓 `workspace.yaml` 的目录模式 `text_layout`（guji-format spec/07 §3.3a）：写进 book-text index.json 镜像；套书 `vol-collection-juan` 的册条目 `juan` 写 `[{collection, juan:[首,末]}]`，必须给 `--juan shang:12-16,qin:1`（卷号不从章题猜），开头就验。没写 text_layout 的书行为不变。

## [0.7.105] - 测试中

- PATCH（12-06，GM2）：**升这版 manager 必须同时升 cv 到 0.10.35**（册名数值认法改调 cv `core.volume_alias`，#2035；旧 cv 有兜底但不保证）。
- PATCH（12-06，CV0/GM4）：recompute：候选包与铺底逐格相同不交书线（nochange，#2040）。- PATCH：文档 AI放行规则 第 15 节：人名、号、地名、书名里的混用字（己已巳、日曰、未末、戍戌、千干）一律不放行，留网站待审；代码闸另排。
- PATCH（12-06，GM2）：collect-all 的 CV_TAG 退回 v0.10.34（#2035 顺带升了；它归 GM4 管，要先在史記／朱楓／脉经 dry 试跑再升 v0.10.35）；land-web／recompute 仍是 v0.10.35。
- PATCH（12-06，GM1）：新增 `guji start pins-sample <书id> <册> <corpus目录> <整理本文件名> <输出json> [-n 30] [--seed]` 与 `guji start pins-ingest <样本json> <结果目录>`。前者固定种子抽 30 页出 `gm1-page-pins-sample/1` 样本（键 page_sha256＋pin.head，同种子同结果）；后者读回人标结果（`p<页>.json`），核对页号／sha／head／遗漏／多出与样本一致，再按《边界字问题的量级估计与全量复核口径》判读（x=0 报错页率上界，x≥1 整册全量复核并估折口数）。退出码 0 通过／1 读回不一致／2 有错页。原 ai-team 临时脚本 `make_page_pins_sample.py` 收入。
- PATCH（12-06，GM4）：collect-all 的 CV_TAG 升到 v0.10.35（dry 试跑史記/朱楓林集/脉经全绿；dev 要求 cv ≥0.10.35）。
- PATCH（12-06，GM4）：`guji glyph-db ncc-check` 缺省门槛 `--ncc-thr` 由 0.9 收紧到 0.8（CV3 key_drift 校准：0.9 报了 75% 的负例，0.8 召回 66%/误报 38%）；只是抽查口径，不拦、不改字，drift_iou 0.25 不动。**取舍**：殿本已知错位的「審」ncc=0.89，门槛改 0.8 后会漏报（召回 6/7→5/7），换来误报从 75% 降到 38%；要找全就手动加 `--ncc-thr 0.9`。
- PATCH（12-06，GM4）：land-web 对账前再查一次写库闸（落票一趟最长 30 分钟，窗口／锁可能已变），闸挡下就跳过下轮补。
- PATCH（12-06，CV3，MJ 复测）：`text-check --probe-keys` 同一格给了多种册号写法（`01:x` 与 `1:x`）时，报告里各写法都记同一个值（原先后者覆盖、前者 None）。
- FIX（12-06，GM4，SJ 回放反馈）：`guji recut-precheck` 读不到册配置不再吞错（✗ 并说明 stain_fit 没查）；有 ✗ 时命令 sys.exit(1)（外层 guji 不取子命令返回值，原退出码实为 0）；`guji live-check` 同样改。
- PATCH（12-06，GM2）：`jobs/book_check.resolve_name` 在 cv <0.10.35（没有 resolve_volume，collect-all 仍装 0.10.34）时退回同口径的过渡兜底，不崩；cv 下限抬到 0.10.35 后删兜底。
- PATCH（12-06，GM2）：测试修正：tests/review_pages 不带 GUJI_WORKSPACE（切分硬闸 #2014 在设了工作区时才查，cv 仓 manager-suite 环境里设了，夹具册没有切分证据，四条 test_cli_build_* 误红）；只改测试，不改行为。
- PATCH（12-06，GM2，汉书 01 round-check 被挡核查）：`guji seg gate`／round-check 没带台账时不再写「其中未挂台账 N 列」，改写「没带台账、没比根因」（台账只影响登记、不影响挡不挡）；gate.json 加 `ledger_used`。回退列里有「钉子未生效」时 gate.md 提示「钉子比候选包新，先按钉子重跑再比，不算算法回退」。不改挡不挡的判法。
- PATCH（12-06，GM2，CV0 放行 cv #2700）：册名按数值认的猜法只留 cv 一份（`core.volume_alias`，cv v0.10.35）：`jobs/book_check.resolve_name` 改调 cv `resolve_volume`（经 `_cv` 门面），`u_migrate.vol_conflicts` 改用 cv `same_number`；`books_table` 本来就由 cv `alias_map` 生成；`uid check-vol` 留作护栏。collect-all／land-web／recompute 三个 workflow 的 CV_TAG 升到 v0.10.35（出过 v0.1 的册 context_decide／align_ref 显示过期属正常，不重跑）。**manager 现在要 cv ≥0.10.35**。

## [0.7.104] - 2026-12-06

- PATCH（12-06，GM4）：本人白名单加会员号 KPMPK8HK（Sheldon 12-06 确认）：`voter.is_owner_by`，己已巳金标按来源统计里 member:KPMPK8HK 归「用户本人」。
- PATCH（12-06，GM4）：己已巳金标按来源分列细分为用户本人｜member｜线自判（anon:<线名>）｜其他匿名（anon:<hex>）｜来源不明（Book 12-06 更正口径）。
- PATCH（12-06，GM3）：新增 `tools/dianjiao/collocation_guard.py`（干支搭配、千干词例表、日曰），`collect.release_gate` 在放行前按裁定 ctx（或 `ctx=` 参数）做前后字搭配硬检查，只拦不放；千干 395 格上 0 误拦。
- PATCH（12-06，GM3）：`guji ctx-ruling write --nochar`（AI 判无字写 nochar_ack／level=ai／basis=ai_nochar，自查 ai_notes 与人裁）；`collect.release_gate` 并入 M 档「文意多数」（`majority_gate`），`feedback.majority.plan` 过此闸。
- PATCH（12-06，GM3）：新增 `tools/dianjiao/release_baseline.py`：读 dataset 千干金标（#383）与 ref_gap（#384）按规则版本算放行／放错／覆盖率。
- PATCH（12-06，GM4）：`voter.is_owner_by` 改精确匹配（sheldon、anon:sheldon、member:KPMPK8HK、anon:010088dcf43c462b），不做子串、匿名号比完整 16 位（GM2 补审）。
- PATCH（12-06，CV3，Sheldon 同意校 key_drift 阈值）：`guji glyph-db text-check --probe-keys 文件` 只量不改类——给定格键不管分到哪类都量库图与现格字块的 drift_iou，写进报告 `drift_probe`（量不出记 None，单格异常不拖垮整批）；分类与处置不变；不能和 `--apply` 同给。用来校 `DRIFT_IOU` 阈值。
- PATCH（12-06，GM4）：`guji land-web --allow-1x [册…] --merge-1x`：1.x 册按册放行，上一个 swap/<册>-1x PR 没合就跳过，过 local_check 自合进 dev；定时轮 `LAND_WEB_ALLOW_1X` 对殿本 01、02、03、05 开启（Book 12-06：land-web 为唯一通道）。
- PATCH（12-06，GM4）：land-web 1.x 查 PR 失败与没有 PR 分开（失败本轮跳过），只删分支头是已合 PR 的 swap/<册>-1x，转正未合的 PR 下轮补合（GM2 审 #2004）。
- PATCH（12-06，GM1）：`guji start book-check` 遇到 `开书进度.yaml` 顶层或 `vols` 不是键值表、或 yaml 读不了时报缺项，不再崩（GM2 审 #1988 建议）。
- PATCH（12-06，GM1，GM2 代改档位：manager 一律 PATCH，新增只读子命令按 PATCH）：新增 `guji start book-check -w <书仓>`（只读）：核对开书体检单的六节有没有缺／空，并核「体检单写完当天补三处」——`开书进度.yaml` 的 `vols`、`经验/开书经验.md` 是否仍是空模板、`ws_repo` 与 `WS_REPOS` 登记；有缺项退出码 1。原因：二十四史 24 部里 7 部只有体检单、开书经验空模板、`vols` 为 null。
- PATCH（12-06，GM2，Book 派单 2）：`guji pending withdraw／restore／note／set／resolve` 的条目引用除了条目 id、格号，新增 `u<号>`（如 `u72`）：重切后格号变了按字格永久编号找条目；`--dry-run` 与 `--sync`（推库并触发网站发布）早已有，撤下一向写 withdraw 版本不删事件。
- PATCH（12-06，GM2，Book 派单 5）：`pending-stats` 报告开头并列三种待审数：网站口径（扣已落定，报数只认它）、条目表 open（`pending ls` 的 open，多出的是已有裁定条目未关的格）、包口径（本命令不算，指向 `guji round-check`）；summary.json 加 `n_site_cells`／`n_open_all`。「分差<0.01 标机器无证据」本 PR 不做：待审卡 `lib_top` 里没有分数字段，要 cv 先带分。
- PATCH（12-06，GM2，sheldon 08:03Z 同意只读读单个 corpus 文件）：`guji db pull --only <路径>` 在全新工作区（只有 workspace.yaml、没整库拉过）也能用：自动补 `.central.json`（取 workspace.yaml 的 id）和一个空基准状态，只拉这些路径；状态记 `exclude: ["(only-pull)"]`，之后整体 push／sync 会按「部分副本」拒绝，要整库用 `guji db pull`。汉书整库拉约 9 分钟、全唐文取图 8 万多张的场景不用再整拉。只读，不写库。API 侧（只读 API 按路径取 corpus 文件）由 CV0 做。
- PATCH（12-06，GM2，Book 派单 1，反馈清单 A2）：`guji land`／`guji collect` 没给 `--text-id` 又取不到书 ID（workspace.yaml 无 text_id、目录名不带书 id）且工作区不是殿本时，不再悄悄按殿本，改为报错要求 `--text-id`（以前非殿本书看着像「没有 text_version」书没入库）。另核：`events route` 缺省只演练（`--all-batches` 才真路由）、`GUJI_NO_UID_ADVANCE=1` 试跑不入账、`seg pin --move 7a.x1=…` 夹注半边写法早已有，本 PR 不动。
- PATCH（12-06，GM2，CV0 Worker 新接口 workspace-data #85，兼容旧 Worker）：①`guji db branch create … --ws` 建库带 `indexes:false`，灌完数据再 `POST /v1/branches/indexes` 一次补建二级索引（D1 写入计费）；建库返回里没有 `indexes` 字段（旧 Worker）就不补建；新增 `guji db branch indexes <名>` 手动补建、可重跑。②`guji db pull --only corpus/<文件>`（只给具体文件）走 `GET /v1/files?ws=&src_path=`（read 令牌，返回 text/sha256/bytes/rev，校验 sha256），出错（旧 Worker、413 超 30MB）回落原来的签名下载；corpus 不开写。
- PATCH（12-06，GM2，Book 派单 3）：`guji pending-settle --apply` 加写库窗口闸：殿本每小时 :16–:21／:46–:51、全唐文 :45–:05 窗口内拒绝（防和 ZM／QTW 推库相撞），`--force-window` 越过并记 stderr 与 `~/.guji/force_window.log`（`GUJI_WRITE_WINDOW_LOG` 可改）；新增 `guji_manager/write_window.py`，其他写库命令可同样接入。「排成收单后的定时步骤」不在本 PR（执行机已有 GUJI_PENDING_SETTLE_S 定时，收单 workflow 接入另议）。
- PATCH（12-06，GM3）：`carve_pairs/全唐文.tsv` 登记 4 对按刻形记的字对（惸𢞛、爪𤓰、異巽、鉞龯），Sheldon 12-06 批。
- PATCH（12-06，GM2）：新增 `guji pending remap <册>`：重切后按字格身份账 u 反查老待审条目的新格，默认只列计划（要挪／冲突／u 已作废／无 u），`--apply` 撤老（closed）开新（同 u、doc 原样、撤下状态沿用），不动已裁条目、不绕 u 闸、幂等。
- PATCH（12-06，GM2）：新增 `guji uid check-vol`：册名自检——同书两册 yaml 数值相同又互无 aliases、事件册段对不上册 yaml、manager 与 cv 对同一册段认作不同册、账名无册 yaml（有则退出码 1，并印读了哪些表）；check-u 里的并存／悬空提示保留。
- PATCH（12-06，GM2）：出字审页前的切分硬闸：新增 `guji pipeline seg hardgate <册> [--record …]`（按最终产物证据：未钉列 col_exact≥0.95、钉列 pinned_exact=100%、seg check 无未处置列、≥1 倍放大复核写明倍率），`review-pages build char_card／char_grid` 出页前自动查（工作区 seg-hardgate/<册>.json），不过拒出并写「读了」哪份证据；确要越过 `--skip-seg-gate "理由"`（记 skipped.log）。没设 GUJI_WORKSPACE 不查只提示。
- PATCH（12-06，GM2）：闸报错写「读了什么」＋读空即拒：`seg premain`／`seg align-gate` 开头印读了哪个目录／包、几页（格），一页（格）都没读到退出 2、不再当「0 命中＝通过」（读错包根、册名对不上、包没取下来）；补最小夹具测试（tests/test_seg_premain.py、test_seg_align_gate.py）。
- PATCH（12-06，GM3，Book 派单）：新增 `guji text crops 清单.tsv -o 目录 --ws <库名>`：按（册,u）清单出单字图（目标字框红框、上下各带一邻格、外扩 4px、1 倍）＋`拼图.png`＋`items.tsv`（含 key、机器首选、ref、页图 sha、bbox、字框外墨自检）。u 经中心库字格身份账换成现行同格 key 再取包内字框，账里退役／不在账的 u 剔出并写备注。入口 `tools/dianjiao/crops.py`，只在源码仓里可用。
- PATCH（12-06，GM2）：标 main 后（`on_promote`）多两条只提示：这册 land 过的包落后于新 main（按序 uid advance → db sync → land）；收尾 char_decide/seed_admit 新旧目录并存（读写已按页并认 #1868，提示 migrate-name）。
- PATCH（12-06，GM2）：新增 `guji glyph-db ncc-check --books … [--ncc-thr 0.9] [--human-only] [--sample N] [--report x.tsv]`（`ops/glyph_ncc.py`），重切后字形库例图错位自查：库图与现行包同格字块（二值→裁墨框→补方→48px→高斯→NCC，史記已验口径）NCC<0.9 的列清单；只读，不改库、不进指纹。
- PATCH（12-06，GM1）：`guji start book-check` 认 `经验/实验记录/*体检单*.md`（二十四史体检单在那里，原来整批报「还没有体检单」）；章名认老写法（书与册／先行册与页闸／目标人审率／待用户定）；`vols` 填 `pilot`（只试跑未登记的先行册）也算已填。
- PATCH（12-06，GM4，Book 派单「已上站」自检）：新增 `guji live-check <text_id> [--vol N …]`（`guji_manager/live_check.py`）：book-text main 上有该册 char/cord 且 index.json 登记、IIIF manifest 200 且 canvas 数够、网站待审接口读得回，三项不齐退出码 1 并写明读了哪个分支／URL；只读。出 v0.1 后说「已上站」前必跑（脉经 2 册只在 dev 被说成已上站的事故）。
- PATCH（12-06，GM2，Book 派单 3 后半）：收单 workflow（collect-all）加「待审对账」步骤，新增 `scripts/settle_step.py`：对该书每个中心库工作区先 `pending-settle` 演练、再 `--apply --sync`，要求实标明细与演练一致、写后重算剩 0，不符则退出码 1 报出、不重试不补写；窗口闸沿用 #1997（窗口内拒绝则本轮跳过、下轮补）；收单 dry_run 只演练、collect_dry 不跑。窗口闸本身（#1997）核过覆盖 pending-settle --apply，其余写库命令（land-web 有 vol_gate、db sync 是各线自己的推库）不另加。
- PATCH（12-06，GM2，Book 派单 10）：①`jobs.spec.ws_repo_of(book, discover=)` 统一找书仓入口：先查 `WS_REPOS`，没登记再按本机书仓 origin／gh 搜索（`job submit`、bench `_find_repo`/`_local_repo`、执行方 `resolve_ws_repo`、`guji book-check` 都走它）；新书不用再手工补 WS_REPOS，bench 在没登记的书上也先走 discover（多个候选报 Missing 并列出）。②公共函数 `land_web.human_by_book_u(db, ws, us=None, names=None)`：每（册,u）取最新一条人裁，键＝（册名,u）；us 缺省取全部、names 缺省读库；旧名 `human_by_u` 保留为别名。各线统计/核对人裁调它，不要自写按 u 联接。
- PATCH（12-06，CV3，MJ 反馈）：`text-check --probe-keys` 的键按数值册号归一匹配（`v2:01:…`、`01:…`、`1:…` 同一格），报告 `drift_probe` 仍按调用方给的写法。
- DOC（12-06，GM1）：「没有整理本的书」补回收金标的步骤与脚本指引（dataset recover_ungolded.py）、册 1 M5 结果；仅文档。
- PATCH（12-06，GM1，GM2 提示）：`book-check` 第五节关键词不再用裸「先行册」（「先行册与页闸」会同时满足第一、五节而放过真缺的第五节），改认「先行册试跑／先行册抽页试跑／先行册建议／首跑」。
- PATCH（12-06，GM4）：land-web 每轮落了新人裁事件的书，当场跑待审对账（复用 #2009 的 settle_step：演练→--apply --sync→明细须等演练、写后剩 0）；收单那五本之外的书（只走 land-web 的 1.x 册等）也不再等收单；`LAND_WEB_SETTLE=0` 关。
- PATCH（12-06，GM4，Book 派单 #3）：新增只读 `guji recut-precheck -w <工作区> [--books …]`（`guji_manager/recut_precheck.py`）：升 cv／升钉后重切前查三类坑——缺 geom 的整列钉（cv #2696 起拒切）、大印页 `stain_fit`（殿本须显式 false）、旧 `seed_admit/` 与新 `char_decide/` 产物目录并存；有 ✗ 退出码 1。
- PATCH（12-06，GM1 T7）：`guji start suggest` 补三类信号覆盖待审大头：「三者同字仍待审」（ref_gap／同字 hard_pair／刻例少且 ref＝top）、「刻例太少」（按字合并，格数→字数）、「非正文页待审」（名册等 kind≠body 的格不再被丢）。只出 action，不产 patch、不改任何判定；汉书册 01：建议 3 条→6 条。

## [0.7.103] - 2026-12-06

- PATCH（12-06，GM4）：land-web 定时轮每轮只读一次各书最大票号，没变的书整本跳过（状态经 actions/cache 接力，`LAND_WEB_FULL_HOURS` 缺省 6 小时照跑一次），省中心库读量（Book 12-06）。
- PATCH（12-06，GM1）：文档：新增 `doc/1-新书启动/体检单模板.md`（含体检单写完当天要补的三处）；`wiki/新书启动/整理本与页钉位.md` 加「核对时从中心库读整理本、页钉位」：`guji db pull --exclude output/ review/ feedback/ config/corpus-pack` 全唐文实测 32 秒（原整库约 9 分钟）。
- PATCH（12-06，GM1）：`guji pipeline job submit` 在书没登记 `WS_REPOS` 时，按本机 `~/<书ID>-*` 书仓的 origin、再按 gh 在 guji-workspace 组织下搜仓名，自动把 `ws_repo` 补进单子（只认唯一命中）；找不到才警告并提示加 `--ws-repo`。新增 `jobs/book_repo.discover`；开书进度模板 `jobs_registry` 的说明同步。原因：`WS_REPOS` 手工登记 16 天补登 5 次，老总仓兜底去掉后漏登记就找不到仓。
- PATCH（12-06，GM2）：新增 `guji family cluster／name-page／train／register`（形近字族流水的薄包装，调 guji-agent 的 family_flow.py；spec 四项必填、聚类与名页一致检查、退档 exit 1；可选依赖 `[family]`；doc/2-自动化流程/形近字族命令.md）。

## [0.7.102] - 2026-12-06

- PATCH（12-06，GM2）：自动重算按配方 cv 版本给续跑步名：cv <0.9.16 的配方收尾步叫 `seed_admit`，`--from char_decide` 会报「没有步骤」（全唐文 057–059 单 #22483–22485）；`recompute.plan.step_for`。
- PATCH（12-06，GM4）：pending-stats「ai 级无字」栏剔除 AI 判无字之后同格最新人裁给了字的格（按同册 u 或格号认）。
- PATCH（12-06，WYG）：修 `guji glyph-db text-check --apply` 把 `glyph_store/admissions.jsonl` 清空（db sync 缩水闸拦下）：库里实例的来源（如 `v2`）在 sources 表无行时 cv `export_store` 把 admissions／instances 写成 0 行；`ops/glyph_export.export_store` 导出前给缺来源行的实例补 sources 行（edition 取 book_edition）。
- **`guji db branch create` 缺省不再复制 changes 历史与 imports，新增 `--with-changes`（带历史）与 `--reuse`（已有分支只补差异）**（Cloudflare D1 写入计费，Book 12-06）：缺省只复制工作区各表的行，另写每个工作区一条占位 changes 记录（pk `{"bulk_rows":0}`）让库版本对齐 main，推库守卫照常；本机副本遇占位记录整拉（拿旧副本直接对分支 sync 不会漏改）。`guji db branch create exp/名 --ws <ws> --reuse` 只补 main 上复制点（db_meta.branch_copy_rev）之后 rev 更大的行与 main 上删掉的行；分支上推过库（库版本≠复制点）会拒绝，要重开。已有的分支不受影响。**一般实验改用本机 SQLite，必须上 D1 才用 --reuse，不要每次整份灌**（整份约 1370 万行写）。
- PATCH（12-06，Cloudflare 用量）：jobs 看板查询改走索引（新增 job_status／job_finished／attempt_succeeded），去掉每周约 2 B 行的全表扫描读。
- **字形库四表（glyphs／glyph_exemplars／glyph_admissions／glyph_evictions）加 key_ordered**（GM4 评估 12-06，Book 批准）：文件按主键升序时，中间插删行不再整批 UPDATE src_line（实测 7 天约 351 万行写）；文件不按主键升序的自动回旧做法；库里已有 src_line 不动。
- PATCH（12-06，GM2，审 #1965）：「ai 级无字」剔除后来人裁时，有 u 的格只按（册,u）配，没有 u 才按格号兜底（原写法 OR 并列，格号平移后同号的另一格人裁会误剔）。

## [0.7.101] - 2026-12-06

- 说明（12-06，GM2）：main 曾被 #1959（GM3 误把 base 选成 main）直接带进未发版内容——#1952、#1953、#1954、#1955、#1956、#1957 的代码，后由 #1962 合回 dev；本版把 tag 与 main 对齐。
- PATCH（12-06，GM4）：`guji feedback pending-stats` 加「ai 级无字」栏（`basis=ai_nochar` 的 AI 判无字结案格，按 u 去重；不进待审数、n_net、人审率、放行数）；补单测确认 AI 判无字不写 □、不进排除名单。
- PATCH（12-06，GM2）：`guji pending-stats` 连库时必须给 `--ws` 与 `--text`，缺省不再静默指向殿本（漏给会把殿本数当本书的）；报错写明殿本该怎么写。离线 `--from-dir` 不受影响。
- PATCH（12-06，GM2）：land-web 快道 `classify` 加 u 属册核对：票的 u 不在该册身份账发过的 u 里＝跨册串号，留给 collect（`ledger_u_sets` 读中心库 events 里 feedback/uid/<册>.jsonl，读不到账的册不核）。
- PATCH（12-06，GM2）：`guji uid check-u` 加册名并存／悬空提示（只报不计入退出码）：两册 yaml 数值相同（02／2）而互无 aliases、事件册段对不上任何册 yaml；`u_migrate.vol_conflicts`。
- PATCH：collect-all 的 CV_TAG 升到 v0.10.34（试跑史記/朱楓林集/脉经干净；7 步指纹变更，出过 v0.1 的册显示过期属正常，不重跑）。
- PATCH（12-06，GM1）：文档：第一步「没有整理本的书」的出口按 CV2 无金标机检口径（暂定）改为：全册机检 M1–M5（M2、M3 阈值待用户认可）＋抽 30 页人看图（随机 15＋难例 15）0 错才过，看过的列当天回收成金标；不再用 col_exact≥0.95。写入 doc/1-新书启动/README.md 与 wiki/新书启动/开书体检.md。
- PATCH（12-06，GM2）：新增 `guji bench rebaseline <bench…> --book … --cv vX.Y.Z --dataset-ref <40位> --manager-min X [--control-ref <40位>]`：重标一条命令，按 bench×书交单（同 --job 路径）、写手拼 promote 用的 manifest（{jobs:[{id,bench,book,gold}]}）、可选交旧金标对照臂；短 sha／缺 manager-min／非正式 cv／带 --publish --baseline 一律拒；不 promote。
- PATCH（12-06，GM2，Book 同意）：CHANGELOG 改片段制：PR 在 `changelog.d/<PR号>.md` 写一行，切 rc 时 `scripts/changelog_collect.py --write` 并入「未发版」；规矩见 doc/版本号规矩.md、changelog.d/README.md。旧的直接写在「未发版」下的行继续有效。
- PATCH（12-06，GM2，GM3 转 sheldon：AI 判无字直接写库 level=ai，basis=ai_nochar）：①新增 `guji uid nochar-list [册] -o tsv`（`u_migrate.nochar_cells`）：列判无字格并把来源分开标（ai_nochar／human_ack／ai_other），供 2b 补空位钉与抽查；②`web_votes.latest_human`：level≠human 的 nochar_ack 不压同格已有的 level=human 人裁（晚到也不压），人点确认无字（level=human）照旧覆盖。nochar_ack 本就不写文本、不进排除名单，写库后文本不动。

## [0.7.100] - 2026-12-06

- PATCH（12-06，GM2，Book 统一目标 cv v0.10.34＋manager v0.7.100）：recompute／collect-all／land-web 三个 workflow 的 CV_TAG 升到 v0.10.34。
- PATCH（12-06，CV4）：终审 `final_review` 读册 yaml 的 `ruling_glyph_min_score／margin`，册里两键都没写时补通用缺省 0.98／0.02（A23 11-05 三书标定，错放殿本 1.0%、史記 0.2%、全唐文 0.19%）。**没写 `ruling_glyph_min_*` 的册终审由旧口径（前五且 ≥0.95）改为 0.98/0.02，会比以前少放行、多留人审**；写了的册（殿本 0.98、全唐文 0.95）不变。

- PATCH（12-05，CV3，Sheldon 要把回放脚本收进 eval）：新增 `guji groups replay --prod --rulings --pairs --out`（`eval/group_replay.py`）：人裁表 × 一轮产物，逐对列 3a 对分类器倾向与人裁字是否一致、反例、全册倾向≠终字的盲区格；只读，不跑管线，不改任何产物与指纹。
- PATCH（12-06，GM2）：bench 对基线比较认计分口径换代：`compare` 新增 `score_rev`（基线与本次 `score_rev` 不同时给 (旧, 新)），护栏总表「基线」列注「口径变化，不可与基线直比」、原因类标「口径变化」，不再只看数值差（cut-gate 朱楓林集 cv #2566 口径换代 1→0.2 被当回退的教训）。
- PATCH（12-05，GM2）：自动重算加试点范围与触发类开关：`GUJI_RECOMPUTE_VOLS`（如 `995ejelvk0:001-060`，范围外的册不出单、游标照走）、`GUJI_RECOMPUTE_KINDS`（空＝钉子／钉状态／册 yaml，`all`＝连人裁、AI 裁定）；新 workflow `recompute.yml`（workflow_dispatch，level A／B，由云端定时任务每 30 分触发；只用已有密钥）。
- PATCH（12-05，GM2）：`dian_trace` 兜住手写 notes 的脏数据——evidence 里的裸字符串当网址收（非网址跳过）、trace 里的非字典元素跳过，不再 `AttributeError: 'str' object has no attribute 'get'`（脉经第 2 册 `guji land` 出待审单崩溃）。
- PATCH（12-05，GM2）：自动重算 B 级接线（`guji_manager.recompute.loop --live`，开关 `GUJI_RECOMPUTE_LEVEL=B` 才生效，缺省 off 逐字节不变）：可交的单写重算账→走 `guji job submit` 同一段代码交单→submitted；配方不过／交单被拒写 stopped 进余项；下一趟跟单：成功记候选包后转交书线（stop_gate=handoff，B 级不标 main），环境类失败重交 ≤2 次；游标只越过处理掉的事件（静默未过、在跑的册留给下一趟）。`--repo 工作区=书仓路径` 让 k 号定到书仓提交、交单时设 GUJI_WORKSPACE 核铺底包。C 级仍未做（开了直接报错）。
- PATCH（12-05，GM4，总管批）：vol_gate 全唐文也读写库锁 ai-team domain/全唐文/写库锁.md（格式同殿本「状态：锁定，至 HH:MM」），QTW 临时长窗口（如 15:06–15:44Z）靠它自动让出，不再手动取消 run。
- PATCH（12-05，GM2，GM4 报）：`anchor-fill`（`u_anchor_fill`）本机没有这页产物包（取不到产物戳）时报「本机没有本页产物包，先 `guji products pack fetch <册> --to <根>` 或设 GUJI_PRODUCTS_DIR」，不再一律报「账里没有本页现行切分（先 guji uid sync）」误导去跑 uid sync；有戳但账没这行才报后者。
- PATCH（12-05，GM4，总管批）：collect-all 的 GUJI_COLLECT_SKIP_VOLS 加殿本 1.x 册 01/02/03/05——1.x 收单推 swap/<书>-1x 分支无人开 PR，每轮被陈旧分支挡住（册01 12-05）；这几册网站票只走 land-web。
- PATCH（12-05，GM2，MJ 问脉经 02.yaml／2.yaml 并存）：uid 认册段时**先认 yaml aliases**（同 cv 读事件换名：旧名册 yaml 还在也换，#1884 原先是现名优先）；`guji uid migrate-plan --old-name <老册名>` 把老册名格号的人裁当本册的配 u，但只配「账上这格某一版的字＝人裁字」的，其余进清单、留在老册名下；不改册 yaml、不影响 cv 读法。脉经册 2 `--old-name 02` 演练：462 格里 401 可配、61 不配。
- PATCH（12-05，GM4，ZM 同意）：collect-all 把殿本移出 COLLECT_EXCLUDE（现为空）：定时轮含殿本，每册开收前查 ZM 写库锁并避 :16–:21／:46–:51 窗口，跳过键 38:66:5:-1／38:66:5:6b；试跑册 01/03/05/18/19/20/28/38 均 synced。
- PATCH（12-05，GM2，CV2 核 051:39:7 误拦）：`seg align-gate` 把空位格（seed_admit `context_blank_cell`，列尾空白只有版框线墨）算好证据，整段都是空位格的页列判「空位格·非切分」。
- PATCH（12-05，GM2，CV2 核 053:76 误拦）：`seg align-gate` 缺省改读各册 ★main 包（不给 `--products` 时按 `-w`／GUJI_WORKSPACE 取包到临时目录）；`--pack <标签>` 才读老包（一次一册，复现用）。
- PATCH（12-05，GM2，Book 全唐文人审规律前移③）：round-check 摘要加 `glyph_selfcheck`（none／fresh／stale／unknown，比体检 summary.json 的 db_fp 与当前库指纹），没做过或早于最近入库时结论行尾提示「库自检…」；只提示不挡。wiki 迭代流程（2b 加 align-gate 一条、2c／2d 前加库自检顺序）、出v0.1 顺序加第 0 步。
- PATCH（12-05，GM4，ZM 要）：collect-all 殿本跳过键加 38:66:5:6b（旧切分格，重切后在 5:7b u40930）。
- PATCH（12-05，GM2，Book 全唐文人审规律前移①）：新增 `guji pipeline seg align-gate <册…>`（`seg_align_gate.py`）：对命中 seg_page_unaligned／seg_col_unaligned 的页列再看切分证据（机器字＝库首位且分≥0.96、无 frag／bleed／seg_kind；页内占比≥0.8），分「对位缺·切分无恙」与「疑切分」。缺省只报告不挡，`--block` 才对疑切分退出 3；纯读，不改任何产物，不影响现有命令。
- PATCH（12-05，GM3）：文意判字提示词（`tools/dianjiao/prompt_wenyi.md`、`prompt_A.md`）加三条：干支搭配校验（癸巳不是癸己、地支序列用巳、邻近己丑己巳不带偏）、人名号里的己已巳无可核信息写 low 留待审、几票一致不等于正确。来自全唐文己已巳 49 格对金标 6 错（ai-team domain/GM/GM3/己已巳多数票错6格-原因分析-1205.md）。版本名不动（仍 wy-1／ctx-m1，不自造）。
- PATCH（12-05，GM4，总管批）：逐册闸 `vol_gate.py` 加全唐文——每册开收前避开 QTW 写库窗口 :45–:05（无锁文件）；collect-all 全唐文 job 也接上。
- PATCH（12-05，CV3，Book 反馈清单 B5）：库文一致加 `key_drift` 类——库图与现格字块墨点交并比 < `DRIFT_IOU`(0.25) 判键漂，只报不动库，先于字体模板判定；取不到现格图时不查（同旧）。阈值待用 Book 的 46 格校。
- PATCH（12-05，GM4，QTW 通知）：collect-all 的 GUJI_COLLECT_SKIP_VOLS 清空（全唐文 060 册 QTW 已解冻；殿本 38 此前已移出）。
- PATCH（12-05，GM4，CV0 通知）：collect-all 的 CV_TAG 升到 v0.10.33（朱楓林集、脉经 dry-run 各一轮干净）。升后 cell_shrink/cell_state/char_decide/group_decision 显示过期属正常，不重跑。
- PATCH（12-05，Book 要求）：去掉 12-03 留的步前缀兼容层 `LEGACY_PREFIX`：`guji pipeline uid／events／bench／eval／exp／perf／check／gold／review-pages／pending-stats` 不再能跑，直接写 `guji <命令>`（`pending-stats` 写 `guji feedback pending-stats`）。guji-agent 里的旧写法已改（guji-agent#119）。
- PATCH（12-05，GM4，ZM 要）：collect-all 殿本 job 设 `GUJI_CELLVOTES_SKIP_KEYS=38:66:5:-1`（旧切分插入格票，ZM 处理后删）。
- PATCH（12-05，GM4，ZM 要）：`cellvotes write` 认环境变量 `GUJI_CELLVOTES_SKIP_KEYS`（逗号分隔格号），只丢这几张票、其余照写；殿本册38 的旧切分插入格票 38:66:5:-1 账里没有，原先让整批写不进。
- PATCH（12-05，GM3，混用字组 v3 第 5.1 节，Book 批）：放行 A 档表按 cv 混用字组登记表派生——`collect.context_pairs(book, series)` 在缺省表＋书表之上，加本书 `wenyi_kind=mixed` 的组（如文渊阁戍戌）、**减**本书 partial 组（如全唐文日曰，覆盖在 cv wenyi.json）；书 id 经 `WENYI_BOOK_NAMES`（全唐文、史記）或环境变量 `GUJI_WENYI_BOOK`／`GUJI_WENYI_SERIES` 对到登记表书名，取不到名只用全书通用组；`admit_gate`／收单／`glyph_audit_ai` 把书传进来；`GUJI_CONTEXT_PAIRS` 整表覆盖时不叠登记表；cv 读不到时退回缺省表。千干从缺省表去掉（Book 12-05 定走 G 档，不再 A 档；已落的不动，退回走 ruling_void）。测试 `tests/test_context_pairs_derive.py`。
- PATCH（12-05，GM4）：push-fail 诊断再加跟踪分支／FETCH_HEAD／父提交／推送地址／push 报错开头（殿本册01 仍败：rebase 后只领先 1 提交却被拒）。
- PATCH（12-05，Book 要求，文档）：`doc/参考/待审原因/` 删一次性分析脚本（group_conflict／ref_lacuna／occluded_with_ref／variant_pair）与「第6轮库相关梳理」报告，断链改纯文字；规范页、各原因 README、金标 tsv、图保留。
- PATCH（12-05，GM4）：push-fail 的 why 再带本地／远端提交号、是否浅克隆（殿本册01 推 dev 14 次仍败，rebase 无报错，原因待查）。
- PATCH（12-05，Book 要求，文档）：Wiki、doc 按五步新流程（第四步 4a–4f）整理：删已归档与已迁 guji-agent 的指针页、doc/archive、doc/案例、doc/经验、第一步文档清单；重画「五步」「第四步循环」图；Wiki 首页、侧栏、各步总览、命令速查、README、COMPAT 去旧写法；删无人引用的 `eval/v2cols.py`。`guji pipeline <旧前缀命令>` 兼容层暂留（guji-agent 的 skill 还在用，改完再删）。
- PATCH（12-05，GM4）：book-text push-fail 的 why 带上最后一次 rebase 失败原因（台账 json 里能直接看到，不用翻日志）。
## [0.7.99] - 测试中

- 从 dev cbd82ba0 切（Book 反馈清单 A 段第一批 #1888；uid 认册名别名 #1884；#1878 后 GM4 book-text 推 dev rebase 修；#1886 land-web 切分档票）。配 cv v0.10.32 用。

- PATCH（12-05，GM2，Book 反馈清单 A 段第一批）：①A1 `guji events route` 不给批次名缺省只演练（以前会把全部待回流批次真路由、消费掉别人的批），确要全部加 `--all-batches`；②A2 `default_text_id` 认不出书 id 退到殿本时在 stderr 报警并提示 `--text-id`；③A3 `guji pending ls` 与 `events list` 输出加 u 列（u 只在条目／anchor 里，不在事件顶层）；④A10 `GUJI_NO_UID_ADVANCE=1` 让本机试跑不入字格身份账（管线收尾提示里点明）。
- PATCH（12-05，GM4）：book-text 推 dev 前 `pull --rebase --autostash`，rebase 失败时打印原因并 abort（殿本册01 重试 14 次仍推不上，疑 rebase 被未提交改动拒绝，原先吞了错误）。
- PATCH（12-05，GM2，审 GM4 #1878）：`guji uid check-u`／`migrate-plan` 认事件格号册段改按**册 yaml**（`books/*.yaml` 现名＋`aliases`，与 cv 读事件换名 `core.volume_alias`、交单核册名 `jobs.book_check.resolve_name` 同一口径），不再按数字猜：①本身是某册 yaml 名的不并进别册（脉经 `books/02.yaml` 与 `books/2.yaml` 并存，02 的 11-18 人裁是旧跑次格号，cv 也不读进 2，#1878 会把 462 条并进册 2）；②`v2`／`v1`（字形库实例前缀）不再当成第 2 册；③北行 `bxgb`（非数字旧名，`aliases: [bxgb]`）现在也认到册 1。殿本 vol01–99、朱楓林集 01–05、脉经 01 照旧归到现名。网站票册号（`land_web`）仍用 `vol_aliases`。

## [0.7.98] - 2026-12-05

- 从 dev e1eedf24 切（#1874 推包／重算闸／实验快照跳过 `_` 开头留档目录，cv #2669 并存册 migrate-name 合并后可正常推包；#1875 人裁已在文本里不算账不平，SJ 史記 15 册；另 GM4 #1869／#1870／collect 逐册闸）。
- PATCH（12-05，GM2，SJ 史記 15 册、Book 定）：换包落 book-text（`remap_in_repo` merge 路径，`land --text-apply`／`swap book-text`）**人裁晚于包**不再算账不平：新包是机器旧字、人裁字已在 book-text 现行里（落字＝人裁＝现行，文本不动）的 protected_conflict 改记 notes「新包旧字、人裁已在文本里 N 格」，不拦；落字或现行字与人裁不同的冲突、人裁格在新包里没了，照旧拦。史記 15 册 6 格（10:6:19a 等，sheldon 12-04 ref3 批）就是这种。
- PATCH（12-05，GM2，CV4 问 cv #2669）：册级 `_` 开头的目录是留档不是步，推包（`datastore/packs._tar_book`）、重算闸纯净核对（`recompute/gates._step_dirs`）、实验快照戳（`exp/runner.snapshot_stamp`）都不再当步枚举——cv #2669 `migrate-name` 逐页合并后旧目录残余挪到 `<册>/_seed_admit_pre_merge/` 留档，以前会被打进包、闸报「只在 main 里有」。同 `snap/pack` 早有的口径。册级文件 `_migrate_char_decide.json` 照旧随包。
- PATCH（12-05，GM4，ZM/CV0 要）：collect 加逐册闸 `GUJI_COLLECT_VOL_GATE`（串行时每册开收前跑命令，非 0 跳过该册、记 skipped、票留游标欠收）；collect-all 殿本接 `scripts/vol_gate.py`——每册现读 ai-team 写库锁.md（「状态：锁定，至 HH:MM」未过期跳过）并避开 ZM 写库窗口 :16–:21／:46–:51；殿本 38 册移出 GUJI_COLLECT_SKIP_VOLS；殿本仍在 COLLECT_EXCLUDE，试跑干净后再移。
- PATCH（12-05，GM4）：book-text 推 dev 的重试从 6 次加到 14 次、单次等待上限 25 秒（按书并行 job 同时推 dev，12-05 殿本试跑 6 次仍被抢先，推送失败）。
- PATCH（12-05，GM4，总管批）：collect-all 把全唐文移出 COLLECT_EXCLUDE（按书拆分后单独 job，试跑成功）；殿本继续排除，等 ZM 点头；全唐文 060 册继续 SKIP。

## [0.7.97] - 2026-12-05

- 从 dev e6f51430 切（#1868 收尾产物 char_decide／seed_admit 并存按页并认＋落文本整页缺页闸，SJ 史記 15 册落文本要）。
- PATCH（12-05，GM2，SJ 报史記 15 册 `land --text` 被 guard-stop 拦）：收尾产物 `char_decide/` 与 `seed_admit/` **并存时按页并认**（同一页新名优先，新目录没有的页取旧目录；同 cv `read_final_store` 逐页口径）。以前 `products_io.decide_pages` 只认 `decide_dir` 选中的一个目录：老册没 `migrate-name` 就在改名版 cv 上局部重跑几页，`char_decide/` 只有重跑页，导出、collect、审阅等全只看见这几页（史記 15 册 7/247 页）。新增 `decide_page_dir`（这一页所在目录；导出取 manifest 行、collect／备选切法／裁图按页名开文件改走它）、`mixed_dirs`（导出遇并存打一行提示）。只有一个目录时逐字不变。另：落文本 `u_handoff`（`land --text` 计划与 `--text-apply`、`swap book-text`、`collect` 共用）加**整页缺页闸**：现行有格、新包整页一格都没有的页（扣除 `text_skip_pages`）≥3 页就拦（以前会把这些页的旧 u 全补记 gone、人裁账对不上，史記 15 册 48120 个），1–2 页只提示；应急 `GUJI_ALLOW_PAGE_DROP=1`。

## [0.7.96] - 2026-12-05

- 从 dev 0c52233d 切（#1846 glyph.db 原子重建；#1862 版本号规矩 3a；#1863 取最后人裁跳过 u_void 作废；#1865 events route 作废逐条明细与册名前导零归一（02↔2，脉经 route 要）；#1864 round-check 两次 seg check 各用空列图缓存，防 main 旧几何列图被候选包复用出假结构列，QTW 要）。
- PATCH（12-05，GM2，MJ／CV0 问脉经 7 批 route 作废范围、GM4 核 keep-human-20261204 批）：`events route` 的 `product_invalidate` 结果加 `details`，逐条列册、步、页、触发事件、u、本机哪步有产物（`has_product`，空＝这台机器没跑过这页、真跑算 skipped）、是否已整页失效；dry-run 也列，只读不写。另：对 manifest 前把纯数字册名的前导零归一到本机产物库实际目录（key 写 `02`、目录是 `2` 时标到 `2` 上，`02`／`2` 两批同页只算一次）；只在原名目录不存在、且恰有一个数值相等的纯数字目录时才换，带字母册名、`102`／`02`、`7`／`07` 并存都不动。product_invalidate 本身只在本机该步 `_manifest.jsonl` 追加整页 `invalidated`，不动产物文件、中心库、已存包（含 main）、book-text 与人裁（文档写进 docstring）。
- PATCH（12-05，GM2，核 QTW 059:153:4:20 时补）：`glyph-db ai-audit`／`keep-human` 与 glyph_audit 消费器取「最后人裁」时跳过 `lists/u_void` 里现行作废的事件（只追加作废行、原事件没删的那种；`u_unvoid` 撤销后照算），同 cv `voided_event_ids` 口径。删原事件的作废（`ruling_void`）本来就读不到，不受影响。
- PATCH（12-04，GM2，CV0／MJ 要）：`db pull／sync` 重建 glyph.db 改成先建到旁边的临时文件、自检过再换上（同时清掉旧库留下的 -journal／-wal，以及上次被 SIGKILL 留下的 .glyph.db.rebuild* 旧临时库）；以前 cv 重建先删旧库再往新空库里装，半途被打断（带 timeout 的 db sync 超时杀进程）就留下只有表结构的空库，之后每次 sync／pull 都导出全 0、撞缩水闸（脉经 12-04 15:17Z）。另：导出前本机 glyph.db 是 0 实例而字形账本有内容时直接报「本机 glyph.db 是空库」并停下，不再先导出再靠缩水闸拦（那样 exemplars 因悬空范本原样并回看不出少，报错也不点明是空库）。

## [0.7.95] - 2026-12-05

- 从 dev 2d5dbea4 切（#1852 pending-stats 文意待审／多数票两栏；#1853 文意多数票写入器；#1854 collect --max-books；#1855 多数键透传待审卡；#1856 cellvotes 补描述卡；#1857 bench corpus_book；#1858 collect-all 按书并行；#1859 PUA 候选单）。
- PATCH（12-05，GM4，用户批混用字组 v3 第 10 节）：新增 `guji_manager/feedback/majority.py`（`python -m guji_manager.feedback.majority`）：文意多数票写入器，默认干跑、`--apply` 才写、不推库。入档条件：组在授权名单（现只有 jys）、≥3 次独立判断且 ≥2/3 同字（码位不折叠）、有人裁或 AI 钉的格不盖；事件 `kind=confirm`、step char_decide，payload `release=majority／admit_ok=false／low_conf=true／group／votes`，level=ai、channel=llm、不写 source。
- PATCH（12-05，GM4）：待审卡 `ai` 块透传 ai_notes 的文意多数键 `release／low_conf／group／votes／basis`（`dian_trace._ai_block`，键名同事件 payload，GM3 定）；`notes_merge` 按 ai 整块换，不用另改。

- PATCH（12-05，GM4，CV0／总管批）：collect-all workflow 按书拆并行 job（plan 列书，matrix 每书一个 job、一个 runner，fail-fast 关）；并发组按书；跨轮缓存键改 `collect-all-v2-<书ID>-<run_id>`（不带 CV_TAG）；只改 workflow，不动代码。COLLECT_EXCLUDE 里的殿本、全唐文待手动试跑通过后移出。
- PATCH（12-05，GM4，PUA 流程）：新增只读脚本 `tools/pua_candidates.py <book-text 仓根> [输出tsv]`：扫 book-text `Book/` 的认不出格（`unk`），分「缺描述／可候选／矛盾:c非□带unk／无标记□」输出候选单并打印分类计数；不写库、不改 book-text，供 collect-all 每轮报告引用。

- PATCH（12-05，GM4，PUA 流程）：`cellvotes` 读网站「补描述」卡的票（web_inbox kind=cellreview、键 `ud:<书>:<册三位>:<u>:<voter>`、value.kind=unk_desc，Web #1022/#1023）：`_unk_desc_votes` 转成带 `u` 的票（`unk_desc`），choice unrec（带 unk 描述）／figure（带 alt）／damaged 走原有 payload；unrec 在已有「无法识别」的格上**更新描述**（不再算「与已有人裁一致」跳过）；u 对不上同放行不一致票拒收。只读票、不改 book-text 规则。

- PATCH（12-05，GM2，GM4 问定时收单合并）：`guji collect --books auto` 新参数 `--max-books N`：一趟最多收 N 册，先收上趟欠的再收有新票的；余下的记进读票游标 `pending`（新字段 `fresh` 标还没开做、下趟从头做的册），游标 seq 不前移，票不丢；推到下趟不算失败。collect-all 给殿本、全唐文配 `-j 1 --max-books 6／8`（COLLECT_BOOK_ARGS，两本仍在 COLLECT_EXCLUDE，纳回前先手动试一轮），收单步骤每分钟打一行内存／磁盘快照（定位 runner 被回收 exit 143）。缺省 0＝不限，行为不变。
- PATCH（12-05，GM2，Book 批）：bench 副本改钉加 `--arg corpus_book=N`，在缓存副本里连书层一起换成书库 `v<N>`（可与 `corpus_global` 同给或单给，只改副本、跑完放回，中心库不动）。cv #2656 后 bench 不再放过语料漂移，要显式指定书库层时用（如 `--arg corpus_global=37 --arg corpus_book=97`）。只给 `corpus_global` 时书层沿用钉子账最后一行（不一定是现行总号那行：全唐文 004 现行 82＝b32＋v89，副本改钉后是 b37＋v93），结果 env.corpus_copy_pin 现在每册都记实际用的 `book`，看得出书层换没换。
- PATCH：`pending-stats` 单列「文意待审」（还开着、字落在本书不出看图页的文意字组的格，含在待审数里）和「文意多数票（低置信）」（GM4 多数票落定事件 confirm `payload.release=majority`，按 u 去重，不进待审数）两栏，按组分；新增 `--book`／`--series` 按书取混用字组（cv ≥#2613），cells.tsv 加 `wenyi` 列（混用字组 v3 第 5.6／10.3 节，Book 派 GM2）。不给 `--book` 时只用全书通用组。summary.json 加 `n_net`（待审数＋多数票落定数），带 `--prev` 报待审净变化：算 4b 门槛净降幅时多数票落定不算待审下降（Book 12-05）。

## [0.7.94] - 2026-12-04

- 从 dev a71c449c 切（#1849 glyph-db rekey-list＋--dedup；#1796 领单前补装 onnxruntime；#1842 collect-all CV_TAG v0.10.32；#1847 seg pin --kind N=solo；#1845 land --text 计划按 u 配格；#1844 collect 人裁 □ 按阙文落；#1843 collect 没落分三类报；#1840 pending add 重开已撤条目）。不含 #1846（待 CV0 审）。配 cv v0.10.32 用。
- PATCH（12-04，GM2，CV3 知会 cv #2614）：执行方领单前 ML 自检（`_ml_env_gate`）把 `onnxruntime` 也算进去，缺了照 torch 那样用 uv 补装（`onnxruntime>=1.17`），能力串加 `ort<版本>`（如 `ml:torch2.5.1,tf4.46.3,ort1.20.1,enc:bb25260d`）。cv 3f glyph_ocr 缺省关，册配置开了（全唐文 12-04 要开）而执行机没装时 cv 起跑预检拒跑、单白失败；模型 kind `glyph_ocr_unicode` 走 cv 模型表，pipeline 起跑前自动取，manager 不用另认。开机清单补 `onnx` extra。
- PATCH（12-04，GM2，殿本 rekey 用户卡批）：新入口 `guji glyph-db rekey-list --specs <批准清单.tsv> [--apply] [--limit N] [--report out.tsv]`，按 `glyph-db stale --rekey` 出的逐实例清单把旧键刻例（`vol01:页:列:格`、`qiefen-*-evicted:v2:…`、`v2~r2~…`）改成 `v2:<册>:页:列:格`；只改清单上 rekey＝rekey 且有尺寸的行，字头或页列格不符整张拒做，新键在库已有实例的单列 clash 不改；加 `--dedup`（用户卡批后）按「一格一例」去重（比人裁、是范本、现行键，高者留；撤走走 evict_instance），可分批、可重跑。同时修 #1829：导出并回悬空范本时，本机在该范本加入之后撤过（evict_instance、改键）的不再并回。

- PATCH（12-04，GM4，总管批）：collect-all 的 CV_TAG 从 v0.10.22 升到 v0.10.32（史記 27 条已发站完）；定时增量暂把全唐文拆出（COLLECT_EXCLUDE 加 995ejelvk0，单独 only= 跑，手动要带 exclude=none）。
- PATCH（12-04，GM2，MJ 要）：`guji seg pin --kind N=solo` 把正文格改成單行小注（`jiazhu_solo`，sub 空；`--kind N=char` 改回；夹注半边不能直接改 solo）。起稿自 row_segment 时算法切出的 `jiazhu_solo` 照原样带上（以前一律写成 char，脉经 2:6:1 第 8 格「木」）。要 cv manual-cells 认 jiazhu_solo（cv #2664）；旧 cv 出草稿报「不认识」不写，`pins-lint` 对 blank／jiazhu_solo 只提示不算错。
- PATCH（12-04，GM2，CV0／GM4 要）：`guji land --text` 的计划（text-plan.tsv）改按 u 配格（同 `--text-apply` 走的 swap `cell_table`）：book-text 与包都带 u 时按 u 对，不再按格号自对自；包有格没 u 而 book-text 带 u 时计划拦下（同 `u_handoff`）；老册（无 u）照旧按格号。text-plan.tsv 加末列「book-text格」，「格号与 book-text 不同」改按对照表非「同格」行计数。史記 15:238 重切后段首多一空格位、格号 +1，以前计划报 15 格 machine_change（假的），现 0 格。`--text-apply` 本来就按 u 配格，落文本结果不变。
- PATCH（12-04，GM2，CV0 要）：`guji collect` 没落的格按原因分开报：人跳过（v=skip，无字可落，等重放退回待审）／占位字人裁（□〓▣，collect 不落占位字，要落 □ 须记图片格）／其余才是「现行没有生效的定字人裁（绑不上、rev 不符或撤库）」。以前三种都报后一句，史記 15 册 9 格（3 格 skip、188 页 6 格 □）被当成绑定问题去查。只改说明文字，落不落不变；cv 没有 `human_chars(skipped=…)` 时跳过的格照旧报后一句。
- PATCH（12-04，GM2，ZM 提）：`guji pending add` 落在已撤下条目的格上时一并重开（沿用旧 id，op 记 restore）并提示「已重开」；以前悄悄并进去仍是撤下，网站看不到。机器加格（`add` 缺省）仍不翻人撤的。

## [0.7.93] - 2026-12-04

- 从 dev e6950f7a 切，rc 上另合 #1829 #1830 #1831 #1833 #1835（含 #1682、#1828）#1836 #1839；dev 积压 #1764 #1767 #1780 #1789 #1793 #1817–#1827 随基点带入。配 cv v0.10.32 用（decide bench 两段走、lib=heldout 要这版）。
- PATCH（12-04，GM2）：修 #1798 回归——殿本 workspace.yaml 的 `id: siku-zongmu` 不是书 id，`guji pending add` 却把待审条目写进 `pending/siku-zongmu/`，网站看不到（01:56:8:-1、38:126:1:10a 两条）。现在书 id 先按册配置（`online_lists.ident`），再取 workspace.yaml 的 `book_id`／`id`、目录名第一段，**只认 10 位书 id**；都推不出时 `pending add` 报错要 `--text-id`，字形库文本核对（lib_text_check）跳过不写。
- PATCH（12-03，GM2，CV0／CV4 定）：decide／decide-gate／decide-groups 在 bench 一次性副本上跑时设 `GUJI_BENCH_UID_ADVANCE=1`，cv decide-bench 两段走（现行代码跑 exp→副本账 advance→只重放 char_decide；只写副本、不 db sync；`--ws` 本机副本不设；旧 cv 不认，行为不变）；`untrusted_reason`／promote 认 `uid_gone_ruled`>0 拒升（不分 strict）。
- PATCH（12-04，GM2，CV0 查出）：修 `glyph-db ai-audit`／`keep-human` 与 glyph_audit 消费器取「这格最后一条人裁」的口径——以前带字的 confirm 都算（AI 钉、`LEVEL_BATCH_OVERRIDES` 里的 ai 批如 `ZM-cmpqc-*` 也当人裁），且只按 key 字面比（新名 `01:` 下的人裁与旧名 `vol01:` 对不上）。殿本 u9384（01:56:8:-1）现行人裁 12-02「大」被读成 11-12 ZM-cmpqc 的「天」。现只认 `levels.event_level`=human 的 confirm（`is_human_shape_event`），册名 vol01／01／1 视同一格（`norm_cell`，文意裁定同）。也影响普通 glyph_audit 撤例／改标「作废人裁」的判定（按真人裁定比），推库作废闸照旧把关。
- PATCH（12-04，QTW 总览定是 bug）：`cellvotes draft` 的「票早于人裁，让位」（`_yield_to_newer_human`）只对比票新的**人裁**（`levels.counts_as_human`）让位；比票新的 AI 钉不让位，票照常走一致跳过／推翻。此前 AI 钉（confirm-ya-1128-a「柳」）会盖过更早的人裁票「栁」，落了 AI 字（全唐文 001:55:7:22、001:61:1:7、002:204:6:3）。只改让位判据，不改 `latest_human`。
- PATCH（12-04，GM2，CV0 要）：`guji glyph-db stale` 旧键（`qiefen-*-evicted:v2:…`、`vol01:页:列:格`、`v1~r2~…`／`bare~r3~…`）解析成格号照常按账核，框没动的记 `old_key`，认不出的记 `old_key_unparsed`；新 `--rekey 清单.tsv`（只读）：建账框对该页现格算 IoU，恰好一格 ≥ 门槛的列目标 u／格（带库图尺寸偏差 size_diff），对不上的写 `.unmatched.tsv` 只打标记；硬条件还要目标格现行字（book-text 现行 char.json，按 u；`--book-text` 指检出）＝库图字，目标格没字记 `target_blank`、异字记 `char_diff`、取不到文本记 `no_text`（ZM 抽 20 条 9 条不对，12-04）。批量改键要总管出卡、用户批准。
- PATCH（12-04，CV0 定进 rc）：`ruling_void --kind confirm` 把 actor=model 且 `payload.source` 属模型判断来源（auto／knn_infer／llm／vision）或 `level=machine` 的放行事件当**非人裁**，可直接撤（旧判据「非 ai 一律当人裁」把史記 SJ-backfill-r79、SJ-auto-backfill-1119 等自动回填挡在 `--approve-voids` 后面）；actor=user 的照旧走红线。只改撤销闸，不改任何读口与落定口径。
- PATCH（12-04，CV0 定）：`ruling_void` 单次作废超过 100 格（去重格号）时，`--apply` 须带演练给的 `--confirm-bulk <格数-指纹>` 才实删，清单变一行令牌就失效；不超过 100 格照旧。
- PATCH（12-04，GM2，全唐文 5,693 条悬空范本）：manager 里所有 `export_store`（`_cv._LOCAL` 指到 `ops/glyph_export.py`）导出后把数据目录原 exemplars.jsonl 里「实例不在本库、导出里也没有」的范本行原样并回。cv 重建时悬空范本不装（12-01 闸 b），原先拉库后本机任何回库／撤例／补备注一导出，`db push --with-glyph` 就会把中心库里这些行删掉（被缩水闸拦下）；只是原样过路，不复活已删的行，要删悬空范本仍走 `datastore.dangling_exemplars`。
- 收单：殿本重新移回 COLLECT_EXCLUDE（纳回后定时增量连两轮 runner 被杀 exit 143，查清前只手动 only= 跑）。
- 收单：殿本移出 COLLECT_EXCLUDE 纳回定时收单（令牌恢复、21–40 首轮已收），38 册因 UidMissing 临时进 GUJI_COLLECT_SKIP_VOLS（等 ZM uid advance）。
- 收单：全唐文 060 临时排除（GUJI_COLLECT_SKIP_VOLS=995ejelvk0:060，QTW 12-04 定，待解冻通知）。
- PATCH（12-04，GM2，CV0 转总管；殿本 38 册 p66 无 u 格拖住整册挂待审）：`guji pending add` 只按命令里给的这几格查现行身份账盖 u（逐格宽松查，不碰本册别的格／别页）；账里有就盖现行 u（与 #1701 PendingUidRefused 同口径，推库过闸），账里没有的格照旧不盖 u、只提示，条目照开。原先 add 一律不盖 u。
- PATCH（12-04，GM2，脉经 1:18:12 钉出「輕」「璧墨」）：`guji seg pin` 起稿时，本列在收尾 `alt_cols`（seed_admit／char_decide，退 align_ref）里就从备选切法那份（按 alt_id）起稿，并在「起稿自」里注明；原先只读主切法，钉上后整列 manual、备选列不再出，下游退回主切法格线（脉经 1 的 12:12、18:12 钉都中招）。已有 active 钉子的列照旧从钉子起稿。
- PATCH（12-04，GM2，脉经 1:12 别名行）：身份账主行同一份切分重入账换了号时，旧别名行（alt_base/alt_cand）里主行已没有的 u 不再沿用、重登一行盖过（脉经 1:12 切回原切分后 alt_cand 仍指 1125/1126，uid verify 报「别名行有主行没有的 u」，12-04）；mark-restored／ai-audit 的提示改成 `db push --with-glyph`（字形库账本缺省不推）。
- PATCH（12-04，CV0 cv 深度清理 B7，GM2 接）：cv `scripts/zhengli/` 整理脚本（22 个，`ensure_manager.py` 不带：manager 已装着，`zl.py` 去掉开工自检）和它们的测试（14 个 `test_zhengli_*`、`test_backfill_event_reason`，外加 cv `test_bench_decide_context` 里 wave_report 读 bench 结果的一条）搬进本仓 `tools/zhengli/`、`tests/tools/zhengli/`；读 cv 仓的东西（`doc/formats/samples`、`.venv`、git 版本号、`doc/exp`、cv `tests/helpers.py`）一律按 `open_guji_cv.cv_root.cv_root()` 找，同目录脚本按本目录找。`swap` 刷看板先找 `tools/zhengli/progress_report.py`，找不到再退回旧 cv 路径。`tests/from_cv` 4 个按路径读脚本的测试改指本仓。**须先于 cv 换转发脚本的 PR 合**。不改产物、不改指纹。
- PATCH 收单：`--auto-h-batches` 也带 `H-web-` 网站人裁批（写事件那趟没落上的网站人裁一直留库里：史記 36:23:2:13 等 23 格、朱楓林集／脉经各十余格）；`GUJI_AUTO_H_SKIP_WEB=1` 退回旧行为。
- PATCH（12-04，CV0 转总管）：`guji glyph-db mark-restored --specs <tsv> --basis … [--apply]`：撤后原样补回的刻例在最后一条撤例的 reason 补 `| restored <时间>: <依据>`（审计备注；只补撤例之后已有准入的，没补回的整单拒；已标的跳过）。
- PATCH（12-04，CV0 转总管）：字形库「撤没撤」统一判法 `ops/glyph_evicted.py`：撤例之后又有准入（admitted_at ≥ 撤例 at）、或撤例带 `restored` 标记（jsonl 字段或 reason 里含 restored）的算在库；`lib_backfill`、`lib_round_audit`、`glyphlib.select_auto` 改用它（QTW 字形线 12-04 补回 6 条刻例不再被算成撤了）。
- PATCH（12-04，CV0 转总管）：`guji seg pin` 加 `--kind 格=char|blank|jiazhu`（如 `5=blank`、`7-9=blank`、`7a=blank`），改格种类不再手改 manual-cells 分片；正文格只认 char／blank，夹注半边只认 jiazhu／blank。
- PATCH（12-04，CV3 报）：bench 取资源在实验分支（`exp/GUJI-…`）上拼数据目录时把分支名里的 `/` 转成 `__`（同 cv `central_data_dir`），不再把书配置判成缺失；拉库复用本机副本（`GUJI_PULL_REUSE_HOME`）同修。
- PATCH（只动测试；cv 深度清理 B6，CV0 2026-12-04）：去掉 `tests/test_console_api.py::test_cv_facade_names_are_a_subset`——cv 的转发门面 `open_guji_cv.console_api` 要退役（guji-console 早已 import `guji_manager.console_api`，org 内再无引用），本包门面自身的名字检查照留。
- PATCH（12-04，u 迁移清扫）：`guji uid check-u` 对「有人裁事件却没有同名身份账」的册不再静默跳过，末尾加一行 ⓘ 列出册名与条数（只报，不计入退出码；例：北行日錄事件册名 `bxgb`、账名 `1`，此前一直没被查到）。
- PATCH（12-04，CV0 转总管定）：新增 `guji glyph-db ai-audit --level ai`（`ops/glyph_audit_ai.py`）——**AI 定的字形库改标／撤库**入口，事件记 AI 级（`payload.level=ai`、`actor=model`、`by`＝AI 名、`channel=script`），不写人裁 confirm、不作废人裁、不改 book-text。撤库：机器来路照撤，人裁来路只许撤库保留字（`keep_text`，这格最后一条人裁正是这份的字）；改标：只改机器来路、改完仍是 `auto`，过 `collect.release_gate`（机器首选＝库里现字，整理本字读本机 `align_ref`，与清单 `ref` 不一致拒，没产物才用清单 `ref`）。只吃显式清单（≤200 行，认 jsonl、事件草稿、CV3 `decisions.json`），`--decided-by` 须是 AI 名，一行不合格整张不做，不加 `--apply` 只报告。消费器 `glyph_audit` 对 `level=ai` 的事件同核（`_ai_level_error`，重算放行闸）。只影响带 `payload.level=ai` 的 glyph_audit 事件，旧路径不变。
- swap 人裁／手改守卫（`human_ledger`）：旧 cord 里没框（旧包排除过）、对照表旧侧没有的受保护格，新包有同键格且没被别的旧格认走时按同键认，不再误报「在新包里没有对应格」而 guard-stop；删、格号平移仍走对照表（PATCH，ZM 11-12，殿本 vol02 125:8:7 於、98:4:17 此，#539）。
- PATCH（12-04，GM2，CV0 转总管定：脉经几根钉局部落、不手工做对照表）：`guji land --text／--text-apply --only-pages` 认「页:列」（如 `12:12,13:8,54:6`、`12:3-5`，可与整页混写）：这页只有这几列（char 列、cord 列框／格／记号）取包，其余列与别页按 book-text 现行，列序随现行页。拼完核 u：重复（包把格挪进范围）或包里还在却拼没了（包把格挪出范围，整页口径也一并补上）都停，要范围带上两边。
- PATCH（12-04，GM2，CV3 在实验分支复制三个工作区近一小时后撞外键错）：① 实验分支里没复制的只读借库（借字形库含钉号快照、`corpus-base` 底库、PUA 码表、配置组）自动改从 main 只读（图取正式桶，本机副本目录不变），开实验分支只需 `--ws` 本书工作区；分支里复制了的仍读分支。② `branch create` 复制 changes 只到开工时 main 的库版本为止，不追着别人的推库尾巴读；每批 imports 复制后核对，缺了报清楚的错。
- PATCH（12-04，CV4，GM3 要求）：新增可选旁证报表 `tools/dianjiao/release_bench/second_evidence_report.py`（回放 G 档第二证据试案 v1205，输入案例表＋信号表）；不改 `release_bench.py` 放行判定与退出码，默认不跑、不进 CI。
- PATCH（12-04，GM2，混用字组 v2 第 3 步 manager 部分；**须 cv #2613 先合**）：`review-pages build／layer` 的 `--skip-groups` 按书取混用字组——cv 有 `wenyi_groups_for`（#2613 起）时用 `--book`（build 本来就有，layer 新加）和新参数 `--series`（书配置里的系列，如 wenyuange）取这本书 `human_page=false` 的组，文渊阁系列多出戍戌；没给系列的书结果与改前相同（己已巳、日曰、未末），cv 早于 #2613 照旧用全书通用组。`_cv._FALLBACK` 加 `wenyi_groups_for`、`wenyi_mixed_pairs_for`。放行 A 档从登记表派生（context_pairs／collect）不在本 PR。
- PATCH（12-04，GM2，CV3 问）：`guji db branch create` 的用法与 `--ws` 说明写明可重复、一次带多个工作区；对已有（非空）分支给 `--ws` 时不再静默，提示删了重开（补复制会和分支自推的 rev／import_id 撞号）。只改提示文字，行为不变。
- PATCH（12-04，GM2）：bench 自动取测试集仓的稀疏检出总带 `splits/`（cv #2600 decide `--arg lib=heldout` 读 `splits/testset.yaml` 定留出范围；缺了执行机整跑崩、没写出 result.json，#21982/#21983/#21985）。已有缓存按缺目录 `sparse-checkout add` 补上。
- PATCH（12-04，GM2，GM4 在全唐文 059 p86–87 干跑 #1764 时 bump punct 被 148 处锚点拦）：落文本 `remap_in_repo` 遇 `text_skip_pages` 上整页离开文本的页，先把挂在这几页上的标点（句读、断段、标题…，按 u 认格）和首或尾在这几页上的专名随页删，再挪锚、守卫（删前删后同口径，守卫不报条数变）；清单写 `text_skip_dropped_vol<NN>.tsv`、结果 `text_skip_dropped`、notes 计数。首尾都不在这几页却整段跨过的专名不删、列「跨页专名」交人看。punct／entity 格式没有作废表，删掉的只记清单。
- PATCH（12-04，GM2，GM4 转 QTW 提，#1763，前移登记 F-QTW-1204d）：册配置新键 `text_skip_pages:`（`[{pages: "94-97", dup_of: "059:181-184", why: …}]`，册层或书层，cv 不读、不进指纹）＝「留格不出正文」：图、切分、识别、身份账照留，① 导出（`guji_format_export`，land --text 与 v0.1 首发都走）这几页不进 char／cord，book-text 现行版这几页的 u 照旧记 u_retired（gone）；② `guji land` 这几页的格不开待审，开着的机器条目按对账关掉（人工／手加不动）；③ 落文本 `remap_in_repo` 这几页上的人裁／手改随页离开文本不算「人裁账不平」（人裁事件不动）。写错（缺 why、不认识的键、一页两次）报错不静默。导出加 `--no-text-skip` 排查用。已出 v0.1 的册只按页补跑：`guji land <册> --text --text-apply --only-pages 94-97`。用于全唐文重装重复页（060 p94–97 等 5 组 48 页）。
- 收单 W5：collect_all.py 每本书收单前按 `guji recompute status` 跳过 busy（submitted～landed）的册，excluded 照收只记一行（经 GUJI_COLLECT_SKIP_VOLS），摘要列册与原因；读不到账退化为不排除并警告，静态 COLLECT_EXCLUDE 保留。
- PATCH（12-04，GM2，自动重算 W3）：`recompute.gates` 七道闸实装（设计 4.3）：纯净（重跑页＝要求页、别的页逐字节同、版本按配方比；整册索引去掉 mtime／页表 key 再比）、钉子生效（basis_status＋effective，unknown 放行）、切分不回退（roundcheck 单的 seg gate／空跑＋本机两包各扫 premain，**新增命中＝挡**，老命中照报不挡；全唐文 029:133:1 FEWER 回放判停）、改动范围（格号或字变的列 ⊆ 钉子列）、身份账（advance 演练 stale_shrink、人裁掉格、有人裁的 u 变 gone）、作废（推库演练 voids 条数，不看放行标记）、待审增量（每页 ≤max(5, 5%)、每册 ≤30）；`roundcheck_argv` 对照包写 main 的标签不写 main；`prepare` 过闸前 db pull --force、删受影响页列缓存。只加模块，不改现有命令。全唐文批 7–9 共 22 册候选包回放：029 判停（premain 新增 133:1 FEWER）、001 判停（待审 p74 +25、p161 +14，配方 corpus 84→87 整页重判），其余 20 册各闸与当天人判一致（标 main）。
- PATCH（12-04，GM4，用户 12-03 17:21 定，文档与描述文字）：第四步换新编号 4a 待审压缩、4b 待审归零、4c 字形库自检、4d 参校本对照、4e 反馈、4f 质量控制，**旧 4a–4e 废止**（旧 4d 升 1.0→新 4f；旧 4b/4c 并入 4a，参校本对比查漏→4d）。改：`steps.py` 第四步描述、doc/README、doc/4-反馈迭代 README 与 1.0* 标题、命令速查、wiki 第四步页／侧栏／一部书怎么走完／反馈迭代各页标题。命令名不变。第二步四页由 GM2 #1728 改。映射表：ai-team `domain/GM/GM4/第四步新旧编号映射-1204.md`。
- PATCH（12-04，GM2，用户 12-02 定 C 级、12-03 定开工；自动重算 W0 骨架）：新包 `guji_manager/recompute/` 与 `guji recompute`（归第二步）：`status <工作区> <册>`（idle／busy＋起始时间／excluded＋原因，读不到账退出 2 打 `unknown`，给 GM4 collect-all）、`exclude add|rm|list`（册级排除名单，到期或撤销后从 resume_rev 起算）、`level`、`plan`（A 级，W1／W2 做完前报未实现）；`recompute.ledger` 重算账 `recompute_runs`（八态 CHECK、(ws, vol) 部分唯一索引兜一册一单、推到 gated／promoted 要实算 voids_cells＝0）、`recompute_exclude`、`recompute_cursor` 三表的建表语句（CV0 12-03 审查要点；**本模块不自动建表**，`python -m guji_manager.recompute.ledger --ddl` 打印，用户点头后 CV0 建）；triggers／recipe／plan／gates／loop 为签名桩，由并行会话实现。开关 `GUJI_RECOMPUTE_LEVEL` 缺省 off，各书升 cv v0.10.32 前不在任何书开 B／C（Book 12-03）。单测守住 recompute/ 源码不出现带作废指纹的路径。设计与实施方案：ai-team `domain/GM/GM2/设计-裁定落库后自动重算-2026-12-02.md`、`实施方案-自动重算-2026-12-03.md`。
- PATCH（12-04，CV3，已知问题 B6）：审阅页 lib_audit 1.4.0 加「并列繁体」：tile 可带 `sug_trad`（建议字的繁体，出页方 s2t 算好），≠`sug` 时「改成」并列出简／繁两个按钮；字头项可带 `trad`｛简:繁｝，手填字落在表里（连同各 tile 的 sug→sug_trad）就出「繁「X」」一点即改。只加字段，旧 items 照出；结果文档、`pair_audit` 事件不变（relabel 的 to 就是所点之字）。起因：史記自检 relabel 时点了简体（匿→隐，应为隱）。

## [0.7.92] - 2026-12-04

- 从 dev 1e4b022b 切（#1718 写裁定的路径 admit_ok 先过放行闸＋只读扫描；#1720 AI 放行闸补洞：网站全 AI 票挂起、keep_human 拒 AI 名、回库只收机器通道；#1709 ruling_void --kind confirm；#1715 纯文意字组加千干；#1725 char_card 1.6.8 点选随格写 u；#1723 swap 标点迁锚 ⑩；#1727 收单字形库缩水自动强拉；#1724 全唐文 013、030 解除临时排除；#1716 文档）。不含 #1682（未合，v0.7.90 号仍留给它）。配 cv v0.10.31 用。
- PATCH（12-04，#1727）：收单：collect 被「字形库缩水」保护挡下时，collect_all.py 自动 `db pull --force` 一次再重跑（12-03 全唐文增量连红 10 轮的修法）。
- PATCH（12-04，GM2，CV3 提、CV0／Book 定）：人审页 char_card 1.6.8 点选随格写 u：逐格文档 `c_<格号>`、页文档 `items` 带 `u`，卡头改字文档 `k_<字>` 带 `u_of`，`cards.build_cards` 卡上记 `u_of`、`expand_card_result` 每格结果带 `u`；格号照写。`review-pages build char_card` 对没带 u 的格按字格身份账补 u（册没账照旧不带）；册有账却查不到 u 缺省拒出页，`--allow-missing-u` 照出（殿本无 u 四格这类），结果 `with_u`／`missing_u`。收单侧暂不改（只多一个字段）。单测＋浏览器测试各 1 例。

- PATCH（12-04，GM4）：collect-all 移出全唐文 013、030 册临时排除（QTW：已解冻，几页人裁已落库 013:21e78e140、030:494425a85/c4fc2cd1e）；`GUJI_COLLECT_SKIP_VOLS` 留空。
- PATCH（12-04，GM2，CV0／GM3 定 AI 来路要过放行闸）：堵三处绕过 `release_gate` 的写 confirm 路径：① `cellvotes draft` 投票人全是 AI 名的格一律挂起（kind=`ai`，不回网站复审），只认 `--ai-exempt 码位归一|乱码修复 --ai-exempt-basis …` 豁免照写（payload 记 `exempt`／`exempt_basis`，须登 ai-team 豁免表）；人与 AI 混投照旧按人写；② `glyph-db keep-human` 的 `--decided-by` 是 AI 名直接拒；③ 放行格回库通道只能是机器通道 `CHANNELS` 的子集，书层或 `--channels` 写进文意通道报错。核查全文 ai-team `domain/GM/GM2/AI放行闸绕过核查-…-2026-12-03.md`。

## [0.7.91] - 2026-12-04

- 从 dev 切（#1702 `guji refvotes`；v0.7.90 号留给 #1682）。

- PATCH（12-03，GM4，SJ 转）：新增 `guji refvotes`：参校本复核页点选（读回目录＋page_items.json）→ 人裁事件 jsonl，由 guji-agent `templates/ref-compare/votes_to_events.py` 命令化。定字写 confirm（level=human、by、channel=console，payload 不写 source），看不清／别字写 skip+retract 放回待审；同格取最晚；册 yaml 有 source_rev 的册 anchor 带 source_rev，取不到册 yaml 就停；`--dry-run` 只报数；只写文件不推库。Wiki 参校本对比查漏加「第二遍」一节。单测 4 例。

## [0.7.89] - 2026-12-03

- 从 dev fe81a35d 切（#1699 AI 放行要第二个独立证据＋规则文档＋release_bench；#1701 待审条目格号闸；#1710 seg pin --move 只动夹注一边＋seg pins-lint；#1713 round-check --body；#1685–#1691 换包／swap／collect 修；#1687 land --only-pages；#1694 guji pending notes；#1697 charnorm unrec≡□；#1698 kanripo_errata；#1708 collect 册级临时排除；collect-all 若干；第一、二、四步文档清理）。不含 #1682（bench 身份账两段走，随 cv v0.10.32 下一版发）。配 cv v0.10.30 用。
- PATCH（12-03，GM3，用户定「放行要有第二个独立证据」）：`collect.second_evidence` 新增；`release_gate` 的 G 档（与机器首选、整理本都不同但同形近字组）须有看图路或检索出处才放；新增 doc `3-文意与知识/AI放行规则.md` 与 `tools/dianjiao/release_bench.py`（放行规则 benchmark，种子殿本 22 格看图页）。

- PATCH（12-03，GM4）：collect-all `reset_ws` 改为对缓存里已有的本地副本做 `guji db pull --force`（只增量、丢本地未推、重建字形库），不再整目录删了重下（全唐文整库冷拉 11 分钟后 runner 被关停）。

- PATCH（12-03，GM2，Book 定）：`guji pipeline round-check` 新增 `--body [册YAML]`（交单 `--rc-body`）：按册配置 `page_kinds` 扣非正文页（roster／table／cover），summary 另出 `pending_body`（正文格、正文待审、正文放行率、扣掉的页），收轮汇总多「正文格」「正文待审」两列；缺省口径 `pending` 不变，不带 `--body` 的单子指纹不变。给 1f 放行率、2e 人审率出正文口径（此前 GM1 手工扣）。
- 文档（12-03，GM2）：按 sheldon 12-03 定论改第二步文档——待审条目上线（含 v0.1 首发）一律算 4a，2e 到 book-text 0.1.0 与交接单为止；人审以网站为终局，第二步只留 2c 第一次进库字、2d 金标与码位口径两类人点页。不动代码。
- PATCH（12-03，GM2，ZM 报、CV0／CV2 转）：`seg pin --move` 的格号可带范围和夹注半边（`7a`、`7-11a`、`7-11b`），只动 a 或 b 一半，另一半不动；不带半边仍整组挪。新增 `guji pipeline seg pins-lint [册|册:页:列…] [--items 文件]`：手改 manual-cells items.jsonl 后、推库前查，cv `check_manual_cells` 格式＋结构（a 在 b 右、格号自上而下、坐标是数为错，退出 3；格框叠上、没记上游底为提示；空位钉 kind=blank 的 cv 格式报错降为提示）；`seg pin` 出草稿时也照查（只提示）。口径按中心库四书 860 条现有钉子校准，全过。起因：殿本 35:165:8 夹注右行 7a–11a 被列窗截半，`--move` 只能 a／b 一起动，ZM 只好 `--write` 后手改 a 格 x1；用新写法 `--move 7-11a.x1=190` 重做与手改结果逐格一致。
- PATCH（12-03，GM4，协调者／Book 定）：`collect --books auto` 认环境变量 `GUJI_COLLECT_SKIP_VOLS`（`书ID:册,册;书ID:册`）临时排除册，collect-all.yml 设 `995ejelvk0:013,030`（全唐文 013、030 册：旧 u23252 并入 u23251，旧人裁「白」会把「百」落成「白」，QTW 要求暂停，等用户点完零散页、新人裁落库后移出）。注意增量游标会越过该册的票，移出后须跑一次 full 补收。

- PATCH（12-03，GM4，仅文档，P1 清理）：命令速查第四步补 `pending notes／pending-parity／pinstate／human-conflicts／launch`、`collect --new-votes-only／--auto-h-batches`、`land --only-pages`、`db history`；一次性审计两篇移入 `doc/archive/`；`全流程与覆盖优先级`、`1.0发布标准` 加现状注；步骤页旧代号改 GM3／GM2。
- 文档（12-03，GM2，GM 线 P1）：第二步文档清理——过期 7 页（降人审迭代框架、逐轮降人审节奏、配置爬降、决策层漏斗、两档轮与交单检查、重跑需求与执行规范、受控重跑方法论）归档到 `doc/archive/第二步-*.md`，wiki 原位留指针；迭代流程主文去掉过期说法（`python -m guji_manager.jobs`、按 IoU 迁人裁键、`tools/seg_check`），补人审率口径、两档轮、出过 v0.1 不整册重跑；README 小步表 2e 跨步命令写 `guji feedback` 前缀，新测试 `tests/test_step2_readme.py` 守小步表命令属对步；命令速查 2e 行整理。不动代码。
- PATCH（12-03，GM4）：`ruling_void` 加 `--kind confirm --batch <批>`：按格号／u 作废**落定钉**（`feedback/events/`），只限 level=ai；命中 human 的照例拒做、要 `--approve-voids`。留档走 `u_void`（`stream=events`，带原事件可恢复）。起因：追加 `v=skip` 事件让不了旧 confirm 失效（`pending-settle` 仍按旧 confirm 结案），001 夹注半格 4 格要撤 AI 放行。缺省（kind=ctx_ruling）行为不变。
- PATCH（12-03，GM2，ZM 要）：待审条目格号闸：`db push／sync`（含 `--only`、git 导入）新推的开着的待审条目带 u 的，u 要在该册字格身份账里（同推的账文件，否则中心库的账）且格号现指这个 u，否则拒推（`PendingUidRefused`，`--dry-run` 报 `pending_u`）；`guji land --apply` 存条目前按中心账先核（连不上退本机账），不过整册不写不推。不带 u 的条目（殿本无 u 四格挂 bbox）、非 open、没账的册、库里旧行不拦；应急 `GUJI_ALLOW_PENDING_U_GAP=1`。起因：12-02 land 带没入账的 p66 试跑切分给殿本 38:66 开了 4 条错位待审。
- PATCH（12-03，GM4）：collect-all 手动档加 `reset_ws`（须配 only）：先清该书缓存里的工作区与数据目录再重拉，解决推 book-text 失败留下的脏缓存挡 db pull（殿本 07/15/20）。中心库为准，未推的本地 consumed 丢弃，对应票在中心库仍未消费，会重收。

- PATCH（12-03，GM2，GM4 报）：AI 分析摘要（ai_notes）挂待审条目补洞：新增 `guji pending notes <册>`，按（册，u）把这册最新一行 notes 的 `ai`／`dnote`／`dout`／`refs`（及点校倾向 ctx）重挂到开着的条目，不重跑不换包，幂等；land 的人工／脚本条目原只补缺的 AI 键，现在新一批 notes 有不同值也换新；`land_enrich.load_dian` 读 notes 改按册名归一（`012`／`12`／`vol12` 同册），不再只认 `<册>.jsonl`。起因：GM3 批 gm3-wenyi-20261203 的 83 条 notes 推库后没再 land，条目上一条也没挂上（挂着的 22 条都是 11-27 supp 旧批）。
- PATCH（12-03，GM4）：collect-all 缓存键退回 `collect-all-v1-`（#1668 升 v2 后冷启动一轮收不完，06:47Z 起定时收单事实上停摆；v1 里 05:16Z 前成功轮存的暖缓存仍在）。殿本仍在 COLLECT_EXCLUDE，v1 里殿本工作区是脏的，纳回前须先清。

- PATCH（12-03，GM2，GM4 报）：collect 落人裁撞上 `NNN.char-edits.json` 已登记的手改格：人裁高于手改，同一提交把清单那条 new 改成人裁字（old 不动、ref 记覆盖；改回原字的去掉这条，清空删文件）；AI 裁定撞手改清单不落（手改高于 AI）。起因：全唐文 040:162:9:14、047:123:8:21、047:124:3:17 人裁「龯」撞 QTW 手改「鉞」，book-text local_check F-OV-15 报清单过期拦下。
- PATCH（12-04，GM2，GM4 报）：swap 标点锚自动迁加 ⑩：被删格与读序紧挨的前一旧格在新包并成一格、新格号正好沿用被删格的旧格号（旧 NN 删、旧 NN−1 改号成 NN）时，被删格上的 after 标点锚键不变、校验字与 u 刷成新格的（断段直接迁，同格已有断段的重复去掉；句读要被删格的 u 并入那格，否则留人工）。起因：全唐文 013 #25 断段，2:5:4 文 u136＋2:5:5 乂 u137 → 2:5:5 文 u136，bump 拦「校验字应为 乂，文本现为 文」。
- PATCH（12-03，GM2，GM4 报）：swap 标点锚自动迁加 ⑨：被删格上的 after 句读，这格的 u 在身份账上并进了前一真格（残片并入，retire-into）且两者间旧格全被删 → 挂到那格之后（前一格已有句读的留人工）；读序键 `_cell_key` 带劈格后缀（NN<NNa<NNb），⑤⑦ 不再越过还活着的 NNa。起因：全唐文 047 #5029「。」、#5030 断段挂 140:8:11b（u27663 into 27661 麄）。
- PATCH（12-03，GM4）：swap 落文本时标点锚点的自动迁移加一条（`_retarget_left_punct` ⑧）：旧锚是劈开的 NNa／NNb、新包合回一格 NN，对照表（按 u）已把它指到 NN、只是校验字变了（申→神，原因码 ANCHOR_MISS），标点挂到 NN 并刷新校验字；同格改字等其他 ANCHOR_MISS 仍留人工清单。起因：全唐文 039 #704（21:3:14a 申＋才→神）卡在 bump punct，整册落不了。单测 2 例。

- PATCH（12-03，GM2，GM4 要）：`land --text/--text-apply` 加 `--only-pages`（如 `176`、`47,80`；一次一册）：另出一份导出，范围外整页（char＋cord）换回 book-text dev 现行，计划和落文本只含这几页的差异；范围外页旧 u 从 `u_retired` 拿掉，同一 u 跨页就停。缺省不开，行为不变。起因：全唐文 10 册 107 格对齐 main 切分，整包落会带上范围外异体来回（升/𦫵、真/眞 等）。
- PATCH（12-03，GM2，GM4 报）：swap/land 不再把「条目已是新包、book-text 没跟上」记成 fresh：`land_text.text_plan` 多报 `structure`（book-text 与包格号不同的格数），`land --text-apply` 计划 0 格但格号不同也走 `do_book`（格级对照表）落；land 末行 JSON 加 `text_left`（有字要改或格号不同却没落成的册），`swap run` 遇到记 `text-pending`（下次 run 重做），不再记 fresh。起因：全唐文 030 b14 第一次 swap 推完条目后撞 StaleBase，重跑条目已一致判 fresh，文本停在旧包。
- PATCH（12-03，GM2，GM4 报）：换包删格后挂在被删格上的 after 断段，前一真格后还没有断段时挂到前一真格之后（两者间旧格须全被删、同页，读序位置不变）；已有断段的仍按 #1675 去掉。起因：全唐文 030 b14 包 92:2:1–3 人工钉空位删格，断段 #2760（原在 92:1:9 后、12-03 换包挪到 92:2:3）锚落空；153:1:10 #4443 同类。

## [0.7.88] - 2026-12-03

- 从 dev 14c91dcf 切（#1667 strict_uid 显式开、promote 遇 uid_gap_pages>0 一律拒升、A/B 与 rerun 两臂收尾前本机入账；#1673 换包去掉人工钉空位上导出的字格；#1675 删格后重复断段去掉；#1676 换包缺工作区不再静默降级；#1677／#1678 换包标题锚挪新首格、孤立被删格标题去掉；#1679 collect --auto-h-batches；#1680 db history；#1681 branchcopy 逐页带 imports）。配 cv v0.10.29 用。

- PATCH（12-03，GM2，CV0／CV4 定）：身份账覆盖接入 bench 与任务库：① decide／decide-gate／decide-groups 的 `strict_uid`：这版缺省不带、`--arg strict_uid=1` 显式开（CV0 12-03；bench 副本 advance 与 cv #2575 落地后改回缺省开，开关 `STRICT_UID_DEFAULT`，开了也只在 cv 认时带；`--arg strict_uid=0` 关）；② `bench baseline --promote` 与 `_promote_stmts` 认 `metrics.uid_gap_pages`：>0 不论带没带 strict 一律拒升（promote 拒升与 strict 无关，同 human_leak），报错写补法「先 guji uid advance，再 db sync，再重跑 decide」；护栏总表列身份账缺口；可信判定抽成 `baseline.untrusted_reason`；③ rerun／ab 单步骤段含 char_decide 且册启用了 u：拆两段跑，中间 `guji uid advance` 只写本机账、跑完原样还原（执行机原本不入账，切分变了的页带 u 人裁会在收尾悄悄丢）。
- PATCH（12-03，GM2，CV0 要）：`guji db branch create` 从 main 复制工作区时不再先 `SELECT DISTINCT import_id FROM changes WHERE ws IN (…)` 单独扫一遍（changes.import_id 无索引，12-02 起 24 次读约 1300 万行）；改成复制 changes 时逐页带出本页用到的 imports，changes 只读一遍。
- PATCH（12-03，GM2，CV0／CV3 报）：新增只读 `guji db history (-w <工作区> | --ws <id>) <文件>…`：查中心库里某文件谁、哪一次改过（changes 按 `tbl, ws` 走 `changes_tbl_ws` 索引、在范围内比 pk 第一列，回 imports 取 actor）。起因：手写 `pk LIKE` 或只按 pk／import_id 查 changes 会扫整个工作区或整表（约 200 万行），高峰撞 D1 资源窗口回 500（12-02 起 503）。缺省查 files、source_files，`--tables` 可加 events 等逐行表。
- PATCH（12-03，GM4，GM2 同意）：`guji collect --auto-h-batches`：每册自动把 H- 前缀的手写人裁批并进 `--batch`（只认 level=human 的格级 confirm，不含网站票 H-web-；`H-orphan-` 和环境变量 `GUJI_AUTO_H_EXCLUDE` 黑名单只列不落，orphan 批里有误裁）；落法同 `--batch`（绑定表 by_u=prefer、每格取最新、更晚人裁让位、绑不上只列不落、本轮网站票优先、票账照写）。`scripts/collect_all.py` 定时收单默认带它；`--batch` 的 `batch_cells` 同时改成只认 level=human。增量收单（--new-votes-only）只到有新票的册，没新票的册由每日 full 兜。不改版本号。

- PATCH（12-03，GM2，CV4／CV0 要）：换包（`swap book-text` 的 `do_book`）认「人工钉空位上导出的字格」：本机 row_segment 里 `kind=blank`、`flags` 含 `manual` 的格（`manual_blank_cells`），新包若在这些位上仍有字格（cv #2565 前 cell_shrink roster 路径把版框认成字），从新包 char／cord 去掉（`drop_manual_blank`），旧文本该格按对照表删、u 记 gone；有人裁照旧停。只限人工钉空位（#1673）。起因：全唐文 040:86:9:1 版框认成「卜」。
- PATCH（12-03，GM4）：换包删格后，挂在被删格上的断段若前一真格已有断段，去掉重复的（#1675，040:86:9:1）。
- PATCH（12-03，GM2，GM4 报）：换包不再静默降级：没设 `GUJI_WORKSPACE` 时按 `-w` 工作区补上（原先人裁事件、产物都读不到，人工钉空位不核、0.x 册人裁账也不核）；换包（merge）一律要读到人裁事件，读不到就停（原先只 1.x 册停）；读不到本机产物（产物库取不到或给的页一页都读不到）就停。查过 11-19 以来 book-text 换包提交都核过人裁账（「人裁／手改受保护 N 格，账平」），没有漏的。

## [0.7.87] - 2026-12-03

- 从 dev ec77ad0a 切（#1656 AI 放行 G 档、release_tier、release_gate carve 参数；#1665 collect 图片格人裁写 □；#1666 导出器拦单边整段阙文夹注；#1670 layout 闸不算空白墨点格；#1671 空位格回 □；#1663 cellvotes 旧单比字按码位表归一；#1668 collect-all 推 book-text 失败整轮标红、缓存键 v2；#1662 collect-all 上传收单记录 artifact；#1660 swap 列末删格后标点迁新末格）。配 cv v0.10.29 用。
- PATCH（12-03，GM2）：导出器遇到切分把整格切成半格、单边整段阙文的夹注（`<[[]]>`）报错，不再静默包（#1666）。
- PATCH（12-03，GM4）：swap book-text 列末删格后，挂在被删格上的标点前移迁到新末格（#1660）。
- PATCH（12-03，GM4）：collect-all 上传收单记录 artifact（runs json／ledger.tsv／草稿小表，保留 14 天）（#1662）。
- PATCH（12-02，GM3）：AI 放行口径重定（12-03 用户定：A 纯文意组、B 等于机器首选或整理本字、G 与二者之一同属形近字组均放，C 组外不放）：`collect.release_tier` 新增，`release_gate` 加 `carve` 参数（按刻形记字对，缺省读 `GUJI_CARVE_PAIRS`，纯文意组不受限）；wiki 合并判定 5a 重写；不改 12-01 以来的放行结果。

- PATCH（12-03，GM4，CV0 定）：collect-all 某册推 book-text 失败（输出含 `book-text-push-fail`，非演练）时整轮标红，工作区不进跨轮缓存；缓存键 `collect-all-v1-` → `v2-`，丢掉带本地未推 consumed 的脏缓存（殿本 07/15/20 db pull 被挡）。令牌 403 本身待用户核。

- PATCH（12-03，GM2，GM4 报）：换包／land 落文本认「包钉成空位的格」：新包 cord 里与空位记号（`marks` kind=blank）同列、交并比 ≥0.6 的格（`swap.booktext.blank_seat_cells`），新包 □、无人裁／手改、没有开着的待审时文本回 □（报告 `blank_seat`，标点 pre_char／专名 text 跟改），不再走 return_to_blank 留现字；真阙文不在空位上，照旧。`fill_pending_blanks` 对疑问码含 `context_blank_cell` 或空位格的待审条目不再写参照首选字。起因：全唐文 030 92:2:1–3 包切出列首缩进三格（同时钉成空位），待审参照字「隧前小」被当首选字写进 book-text（e224a344e0）。现 book-text 全部 cord 里此类格只有 030 这 3 格和 040 86:9:1、054 84:9:1（这两格包里是字，不受影响）。
- PATCH（12-03，GM2，GM4 报）：格位核对（`cellvotes` 的 `_box_checker`，collect 的 layout 闸同用）不再把定字判 blank_ink、cord 里本就没有的格算进现行列：有空白墨点格的列原先一律报「本列格位变了」。起因：殿本 19:157:9:14 图片格人裁被挡（包 20 格含 9:16、9:18 两个 blank_ink，cord 18 格，9:14 框差 1px）；19 册全册此类差异 8 列 20 格，全是 blank_ink。
- PATCH（12-03，GM2，CV0 定）：`collect` 补图片格人裁落地路径：本轮 `v=figure` 票与 `--batch` 点名批次里的图形人裁，经 cv `human_chars(nochar=…)` 按 u 绑到现格（无更晚定字人裁）后，book-text 该格直接写 □（去 lacuna／guess／guess_c／zi），不等重放；无法识别字（unk）、非字只列说明不落；cv 无 `nochar` 参数时照旧不落。起因：殿本 19:157:9:14、19:158:4:4/10/12/15/17 用户判图片格，★main 包 Step7 仍当字，19 册出过 v0.1 不重跑。
- PATCH（12-03，GM4，协调者要）：`cellvotes draft` 旧单条目票的「页面显示字≠book-text 现格字」与「票字已是现格字」两处比字改用 `charnorm.same`（按书码位表归一，读数据目录码位表兜底），只差码位的不再当格号对不上挡下。起因：殿本 19:114:3:3 票面「妃」与现格「𡚱」（cp_fei1，码位表 妃→𡚱）被旧单挡下。单测覆盖 妃/𡚱、胄/冑、巿/市；缺省无码位表时仍按字面比，行为不变。

## [0.7.86] - 2026-12-03

- 从 dev 93eb370b 切（#1644 身份账入账两处修；#1649 @alt 别名行（修法 A）；#1648 推库读回 PushNotLanded；#1643 bench --promote 可信门兜底；#1657 bench 按册分报 by_vol；#1641 人审页取图走 cv to_tl_box（旧 cv 本地同口径兜底 x→W−1−x）；#1195 eval guard 未验证分因；collect-all 若干）。配 cv v0.10.27（D）用。
- PATCH（12-03，GM2，CV0 定）：bench 按册分报：结果有 `metrics.by_vol`（cv 出，各册带 guards）时护栏按册判 regressed、按册比基线同册（`compare` 多 `by_vol`、任一册差 >1% 算数值变了）、自动升基线任一册变差留卡、promote 认按册状态、总表列各册主指标；没有 by_vol 照旧。
- PATCH：collect-all 手动派发（指定 only）时可用 exclude 输入越过 COLLECT_EXCLUDE、book_args 输入覆盖 COLLECT_BOOK_ARGS（如殿本分批 `96mid1ogzk=--books 01,02,03`）；定时增量不受影响（GM4）。
- PATCH：collect-all 的 CV_TAG v0.10.7→v0.10.22，殿本（96mid1ogzk）移出 COLLECT_EXCLUDE（用户 12-02 22:36Z 批，GM4）。
- PATCH：scripts/collect_all.py 真收摘要加票账（逐册＋合计，七项：收件箱票｜旧单挡下｜有效票｜让位｜写人裁｜已一致｜写book-text），只加输出不改逻辑（GM4）。

- PATCH（11-27，GM2，GM4 报史記护栏补跑 17 条只过 2）：`guji eval guard` 的「未验证」按原因分开报（缺脚本／超时／缺库／缺权重或索引／前提不齐／报错），总表下给各类补法；cv 仓没有评测脚本时直接说「请用 cv ≥0.9.2（建议 v0.9.10）检出」（下限与建议版本可用 `GUJI_EVAL_CV_MIN`／`GUJI_EVAL_CV_SUGGEST` 盖）；输出像缺模型权重或稀见字向量包时提示先 `guji pipeline model fetch`／`guji cache pull-rare-index`；超时可配置：评测器自带默认（rare_* 2700s，其余 900s），`--timeout` 统一盖，`--timeout-for rare_=3600`（id 或前缀，可重复）与环境变量 `GUJI_EVAL_TIMEOUT_FOR`／`GUJI_EVAL_TIMEOUT` 按评测器盖。`EvalReport.fail_kind`、护栏结论 `why` 新字段。
- PATCH（12-02，GM2，CV0 修法 A）：身份账给有备选切法列的页登记别名行：主切法（无 `@alt`）、候选列全换（`@alt<alt_cand>`）两种状态各一行（`view`、`for_sha`），格按框配回定字后主行的 u、配不上的不给 u、不发新号；`latest`／`page_pair`／`verify` 链跳过别名行，`verify` 核别名行的 u 都在主行。修脉经第 2 册定字步内查账 sha 不带 `@alt`、人裁退回按框绑（37:1:3 等 13 格）。`_cv` 登记 `alt_override`。
- PATCH（12-02，GM2，CV0 要）：`bench baseline --promote` 加可信门兜底：结果 `trust.ok` 为 false 或 `metrics.human_leak` > 0 一律不升（`--accept-regressed` 也不豁免；cv trust_check 本已把这类判 failed，这里防老单／状态被改过的）。
- PATCH（12-02，GM2，Book 全员规矩）：推库读回：`importer.import_scans` 实推后读回这次 `imports` 行（import_id＋label 在、已收尾、`rev_to` 一致），有改动再核 `max(changes.rev) ≥ rev_to`；对不上抛 `PushNotLanded`（`guji db push`／`sync`／`--only` 都非零退出），按 StaleBase 流程 sync 后重推。起因：全唐文批 8 撞 Stale 却没报错。
- PATCH（12-02，GM4）：`collect-all` job 超时放到 330 分钟、全量/演练的 collect 超时 18000 秒（全唐文全量约 95 分钟，原 3300/6000 秒会超时）；手动指定 only 的真收单独并发组，不挡 30 分钟档。
- PATCH（12-02，GM2，CV0 要）：身份账入账两处修（脉经第 2 册 p17：拆格后 pipeline 末尾钩子与推包 9 秒内各入账一次，旧 7a/7b/8a/8b 记 gone、没动的新 9a–10b 另发新号）。① `uid.source.from_products`：cell_shrink 不是在现行切分上跑的（manifest 上游 `cells` sha ≠ 现行 Step3）这页先不入账（字框按格号取会张冠李戴），`advance` 结果列 `stale_shrink`，标 main 钩子遇到不记「已对过」；② `uid.enter_page`：同一份切分（`cells_sha` 「+」前相同）再入账时以上一份不同的切分为底，前次发的号按格号沿用、错记 gone 的配回记 `revived`，不再以错行为底另发新号。测试用真账第 1 列做例。
- PATCH（12-02，GM4）：`collect_all.py` 给 git 补缺省身份（GIT_AUTHOR/COMMITTER_NAME/EMAIL）：Actions runner 上 book-text worktree 里 commit 报 exit 128「Author identity unknown」，殿本册04 演练 blocked 即此；之前真收没撞到只因没有要提交的 book-text 改动。
- PATCH（12-02，GM2，CV0 群发）：人审页按格号取图统一走 cv 取图入口 `feedback.cell_image.to_tl_box`：`review_pages/crop.py` 新 `tl_box`（`to_image_box`、`crop-cells`、ref_check 都经它；取整由 int 截断改 floor／ceil，同 cv），`col_ab` 列图由 `W−x` 改 `W−1−x`（原来偏 1 像素）。cv 还没 `cell_image` 时本地同口径兜底。其余取图（overlay、products_diff）已走 cv `x_tr_to_tl`／`bbox_tr_to_tl`；char_grid／lib_audit 用字形库图与 char_patch，不涉页坐标。
## [0.7.85] - 2026-12-02

- 从 dev f7267b59 切（#1630 source_rebase 认 source_rev_compat／exclude_pages；#1634 dryguard 补闸；#1636 _FALLBACK 补登；#1638 dryguard scope 可还原；#1627 bench --accept-regressed；#1635 collect-all --no-publish）。配 cv ≥v0.10.22 才有 compat 两项，旧 cv 退回空。
- PATCH（12-02，GM4）：dryguard 改成可还原（`scope` 上下文管理器）：`--dry-run` 命令和 `cmd_collect` 出块还原 `GUJI_DRY_RUN`，同一进程先演练后真写不再被闸误拦（#1622 漏给后续测试）。
- PATCH（12-02，GM2，发版线要）：`_cv._FALLBACK` 补登 cv #2515 新增的 `book_source_rev_compat`、`book_source_rev_compat_exclude_pages`（`core.event_files`），免得 cv 合 #2515 后 `test_cv_surface::test_fallback_matches_cv_facade` 红。
- PATCH（12-02，GM4）：`collect-all` 收单加 `--no-publish`：只推 book-text dev 就结束，不再触发 kaiyuanguji-web 的发站（发站有单独的 action；用户 12-02 定。也免得 GH_TOKEN_WEB 寿命策略拒绝让收单标红）。
- PATCH（12-02，GM4）：dryguard 补闸：snap 推分支、snap watch、部署记录 git push、uid promote → db push 在演练下直接报错。
- PATCH（12-02，GM2）：`guji cellvotes rebase`（`feedback/source_rebase`）认册 yaml 的 `source_rev_compat` 与 `source_rev_compat_exclude_pages`（cv #2515，经 `_cv` 取；旧 cv 没有就当空）：锚里 rev 在兼容表里、且页不在排除页的事件读口已采信，不再抄 `~r`、单列「兼容 rev 已采信」；排除页上照常迁。缺省没有兼容 rev，行为不变。

## [0.7.84] - 2026-12-02

- 从 dev df90c957 切（#1626 job submit --book-code；#1628 u 回填排除名单；#1623 铺底包混版本也拦按页补跑；#1629 do_book git 报错带 stderr 并脱敏；#1622 dryguard 演练总闸；#1631 等 collect-all）。
- PATCH（12-02，GM2，CV0 定，抄 CV4）：u 回填排除名单 `guji_manager/u_exclude.py`：殿本 01 册（vol01）批次 `ZM-vol01-roster-renum-rehuman*`（及其一切派生件）、87–129 页 ~q~r~r 迁移件所出 14 个根批次的 `~q`／`~q~r`／`~q~r~r` 迁移件（中间件锚 rev 3／4，册写 source_rev_compat 后会重新过闸）一律不补 u——manager 写入前盖 u（`stamp_human`，名单内的整批拒写并点名）、`guji uid stamp`、`guji uid migrate-plan`（不迁不救、收尾不作废不转待审）、`guji uid anchor-fill` 都跳过。按根批次（去掉 `~q／~r／~u` 后缀，没批次从 id 取）＋迁移后缀＋册／页匹配；另含 87–129 页锚 rev 4 的两批网站票原件（`H-web-vol01-001-r6-2026-11-08`、`-r9-2026-11-09`，48 条）及其派生件（协调者 12-02 定）；ZM 12-02 的 `ZM-remig-330-01~q` 不在内。起因：部分重绑错位，补 u 会让约 28 格错字进 book-text。解除等 CV0 通知。
- PATCH（12-02，GM4）：`collect-all` 演练并发组按「书＋cv 版本」分，不同书／版本的演练可并行（原来同组只留一个排队、互相顶掉）。
- PATCH（12-02，GM4）：`do_book` 的 `git commit` 失败时把 git 的 stderr 带进异常（原来只剩「exit 128」，殿本册04 查不出原因）。
- PATCH（12-02，GM2，CV0 定）：`guji job submit --book-code k<N>[@<书仓提交>]`（spec `book_code: {k, rev}`，进指纹）：执行方准备段后只把书仓 `code/` 换成该提交里的样子（`git restore --source`，浅克隆按提交号浅取），按 `releases/k<N>.json` 逐文件核一致（*.md 不算）再跑，不一致不跑；结果记用的书仓提交；单子收尾（成功失败都）还原回 HEAD，不把旧 code 留在执行机。只写 k<N> 时交单机在本机书仓历史里找与清单一致的最新提交（`--book-repo`，缺省 $GUJI_WORKSPACE、~/<书仓名>；浅克隆拒）。起因：全唐文 001–009 main 包是 cv 0.7.104＋k11，书仓已升 k13，按页补跑报代码漂移。
- PATCH（12-02，GM4）：`collect_all.py` 演练的 collect 输出末尾留 400 行、每行 500 字（原 60 行×120 字截掉了 blocked／不采信的原因）。
- PATCH（12-02，GM4）：`collect-all` 脉经 99k3i35yww 移出排除名单（MJ 同意；v0.10.7 整书 dry-run：册1 收件箱票 56、有效 6、写人裁 6、定字 5 格，无推翻人裁；按书传 --text-id）。
- PATCH（12-02，GM2，CV0 要）：按页补跑（`--from` 中间步＋部分页）的铺底版本闸（#1578）加一项：铺底包标签 cv 版本对得上、但存包时纯净性记了混版本（`purity.code_mixed` 非空，如铺旧 main 只重跑几页存的并页包）也拒，提示改用 `--fresh` 或整册重跑；只图源不纯、老包没记纯净性的不拦，`--no-base-check` 照旧可放行。
- PATCH（12-02，GM4）：新增 `dryguard` 演练总闸：`--dry-run`（collect 及各命令）一进来设 `GUJI_DRY_RUN=1`，此后中心库写、jobs 库写、包／R2／COS 上传、book-text 推送、网站发布、收单游标、交项目确认 git push、写类子命令一律直接抛错而不是悄悄跳过；带测试。
- PATCH（12-02，GM4）：`collect_all.py` 演练（COLLECT_DRY）不再触发 proofing-sync 发站（史記演练台账里的计划数被当成已落格，差点发站）。
- PATCH（12-02，GM2）：`bench baseline --promote` 加 `--accept-regressed`：只配 `--only-jobs`，点名的 regressed 单也升基线（用户点卡认可变差后用，note 记「变差经用户点卡认可」；错格另登 known）；不配 `--auto`，不带时行为不变。known.json 项标 `in_baseline: true`（已随基线升进去的错格记录，带 cells）不参与同前已知比对、不进不升清单、不列可撤已知。
## [0.7.83] - 2026-12-02

- 从 dev 切（#1616 seg check clip_end_low；#1615 job submit --fresh；#1617 修 dev 红；#1613 crop_exclude 撤排除；#1606–#1612 collect-all）。
- PATCH（12-02，CV2，ZM 要）：`seg check` 加书层开关 `seg_check.clip_end_low`（缺省关）：末格 CLIP 且边线压墨 0 的记 CLIP_LOW、降成「提示／末格切笔·边线无墨」；开时 seg_defect 文字带「端末／端首」后缀，关着输出逐字节不变。起因：殿本 85 册 12 处末格 CLIP 看图全误报。要用的书升到 manager ≥0.7.83 后在书层 yaml 打开。
- PATCH（12-02，GM2）：修 dev 红（#1613 后）：`crop_exclude` 撤排除改走 `_cv` 门面取 `ai_may_override_human`（兜底表登记；cv #2510 门面同步登记）。
- PATCH（12-02，GM2，CV0 要）：`guji job submit --fresh`：整页从头跑、不用旧包铺底（spec `base: null`、不从中间步起），配 `--pages` 只跑这几页、包只含这几页；不能和 `--from`／`--base` 同给。起因：史記五页 main 包是旧 cv，按页补跑被 #1578 的铺底版本闸拒。
- PATCH（12-02，GM4）：`crop_exclude` 消费者新增「后来的有字裁定撤排除行」：同格 `confirm`（`payload.v=confirm` 有 `shape`）若晚于排除行的来源事件，且是人裁、或 AI 带 `override_human=true`，就把 `config/crop_exclusions.jsonl` 里那条人裁排除（figure／damaged／not_a_char）撤进同目录 `crop_exclusions_retired.jsonl`（`retired_by=consume:char_confirm`），那格回到正常流程；计入 `withdrawn`。无 override 的 AI 字不撤。（CV0 12-02：史記 25:114:8:20。）
- PATCH（12-02，GM4）：`collect-all` 演练（collect_dry）单独一个并发组，且 collect 超时放到 100 分钟（史記全量演练 55 分钟不够）；不再把每 30 分钟的正式收单挤掉。
- PATCH（12-02，GM4）：`collect-all` 手动触发加 `exclude` 输入（只在 collect_dry 时生效，覆盖排除名单，给被排除的书做演练）。
- PATCH（12-02，GM4）：`collect-all` 殿本 96mid1ogzk 暂仍排除（避免 v0.10.7 与手动 v0.10.19 两版交替收），等 v0.10.19 各书演练出结果、CV_TAG 由用户定后一起纳回。
- PATCH（12-02，GM4）：`collect-all` 手动触发加 `cv_tag`（覆盖 cv 版本）和 `collect_dry`（collect --dry-run＋全量，不写库、不动游标）两个输入，用来在换 CV_TAG 前比较各书会变多少格。
- PATCH（12-02，GM4）：`collect-all` 史記 988g3f0wsu 移出排除名单，恢复定时收单（CV_TAG 保持 v0.10.7，升 v0.10.19 要先各书 dry-run 再等用户点卡）。
## [0.7.82] - 2026-12-02

- PATCH（12-02，GM2，用户 11:21Z 点卡定）：`levels.LEVEL_BATCH_OVERRIDES` 加 `SJ-cmp-1201-`、`SJ-歸一-1127`、`SJ-tail-1201-`（史記 SJ 自判／模型写却记成 human 的批）改判 ai；cv、中心库同表（guji-workspace-data `2026-12-02-events-level-sj-cmp-1201.sql`）。

- PATCH（12-02，GM2，SJ／Sheldon 要「标注页选择落地自动化」，取 guji-agent `lib_audit_collect.py` 的做法）：`review-pages pair-events lib_audit` ①`--apply` 每条事件都带人裁来源（level=human、by=审查人、channel=console；原来只 confirm 带）；②翻过的页（s_ 文档列了 ids）上没点的刻例出 `glyph_audit ok`（`--no-ok` 关；没翻到的页不出）；③「撤库保留字」（evict_keep）不再进事件，单列 `<out>.keep_human.jsonl`（keep_text 清单），`--apply` 时自动跑 keep-human（批 `<批名>-keep`，人裁不作废；`--no-keep-human` 关）；「改成…」没填不同的字单列 relabel_bad 计数、不出事件。
- PATCH（12-02，GM2，CV3／SJ 要，配 cv #2504 lib_selfcheck）：glyph_audit 消费器写 `glyph_selfcheck/decisions.jsonl` 的记录加 `char_self`（裁决当时库里这份的字），自检据此「标签变了就重新标出」。

## [0.7.81] - 2026-12-02

- PATCH（12-02，GM2，CV0 定）：bench 副本改钉 `--arg corpus_global=N`：老册钉的语料里引擎文件与新 cv 不符（全唐文 corpus 82、脉经 corpus 1 遇 #2473 variants.json）时，在 bench 缓存副本里给这几册追加一行钉子账（底库 bN，书层册层沿用）、册 yaml 改新总号，跑完（含失败、崩后下张单）原样放回；中心库不动、不推回；该参数不传给 cv、不进结果 args，结果 env 记 `corpus_copy_pin`。

## [0.7.80] - 2026-12-02

- PATCH（12-02，GM4，CV4／QTW／GM3 要）：`first_choice` 不取〓▣（同 □）：待审候选 stale／ref／lib_top／alt／ctx 里遇占位字就跳到下一个来源，全是占位字返回 (None,"none")；`fill_pending_blanks` 与 `apply_pending` 共用此函数，候选只剩占位字时格保持 □、仍留待审。起因：全唐文 18 册 30 个裸〓格。

- PATCH（12-02，GM4）：`scripts/collect_all.py` 摘要里每本书多打 collect 输出末 12 行（查「票 280 落格 0」是没新票还是被挡）。
## [0.7.79] - 2026-12-02

- 从 dev 7ecb6de9 切（#1590 collect 批次人裁按 u 绑格；#1589 撤库保留字不作废人裁；#1586 cellvotes AI 写票人名闸；#1584 推库 actor=model 配 level=human 拒推；#1587、#1585 collect-all；#1588 测试）。

- PATCH（12-02，CV4，CV0 定）：`guji collect` 落批次人裁（`--batch`）与票的 u 核对按 u 绑格：`batch_cells`、`current_human`（cv `human_chars`）、u 冲突核对三处调 cv 时传 `by_u="prefer"`（旧 cv 不认该参数就退回老调法）。原因：殿本 210 格人裁因「图指纹对不上」被绑定表判 review、collect 全不落（含 19:158:7:12a 額、15:130:2:8 注、20:170:9:20 聱、15:44:6:2 國、01:1:5:2 策）；cv v0.10.16 缺省开的 `human_by_u` 只管 seed_admit，collect 这条路读不到。dry-run（殿本 01／15／19／20 册）5 格全落到原格；史記 140、全唐文 13 格 B 臂全绑上；朱楓林集 1 册 87 格 unanchored/review→valid（同格，无换格）、脉经 1 册 5 格按 u 换到票上格号（与 11-30 rebound_u_mismatch 清单一致）、脉经 2 册 10 格 unanchored→valid、其余册 0 差异。
- PATCH（12-02，GM2，SJ／CV3／协调者要）：「撤库保留字」不再作废人裁。审阅页 `evict_keep`（撤刻例、格里的字不动）以前经 `pair_audit.to_specs` 只出普通 evict，撤的是人裁刻例时会把这格人裁作废；现在带 `keep_human`＋`keep_text`（`--apply` 时按审查人补 `decided_by`）。`guji glyph-db keep-human` 清单认 `{"v":"evict","instance_id":…,"keep_text":true,"old_char":…}`（不带 twin）。口子只开给不带 twin 的 keep_text 撤库：人裁刻例要这格最后一条人裁正是这份刻例的字，对不上或读不了事件日志就拒；机器来路的照撤（本来就不作废）。起因：史記自检批 1 的 10 条 evict_keep 被写成普通 evict（SJ-selfcheck-b1-1202b）。

- PATCH（12-02，GM2，CV0／协调者定）：`guji cellvotes write` 加写票硬闸：AI 会话（`CLAUDECODE`／`CLAUDE_CODE_SESSION_ID`）从离线票文件（`--from`）写票时，投票人名不带 `-AI` 的（会被记成人裁）整次拒写；票来自中心库网站收件箱的不查。应急 `GUJI_CELLVOTES_ALLOW_HUMAN_FILE=1`（用户亲手给的票文件）。起因：史記 SJ-cmp-1201 26 条、SJ-wiki-1130 18 条 SJ 自判被记成人裁。

- PATCH（12-02，GM2，CV4 要）：推库事件校验（`datastore.event_check`）加来源组合：`actor=model` 配 `payload.level=human` 拒推（史記 SJ-歸一-1127 2,138 条就是这样进库的）；只查这次新写／改写的行，库里旧行与读取侧（`lenient_events`）不拦。`swap.rulings_migrate` 迁人判裁定时照抄来源写 `actor=user`＋`reviewer`（同 ruling_anchor），免得被新规则拒。

- PATCH（12-02，GM4，SJ 要）：`collect-all` 排除名单暂加史記 988g3f0wsu（中心库有重复 glyph_audit 批，SJ 先作废旧批）；SJ 通知做完后移出。
- PATCH（12-02，GM4）：`collect-all` workflow 撤掉 GitHub schedule 两条 cron（本仓 schedule 实测延迟 7–14 小时），改由云端定时任务调 workflow_dispatch（增量档每 2 小时、全量档每天 UTC 11:00）。

## [0.7.78] - 2026-12-01

- 从 dev feb9fba0 切（#1580 bench 单逐条结果存全量）。
- PATCH（12-02，GM2，CV0 要）：bench 单逐条结果超 200 KB 时整份 gzip＋base64 存进任务结果 `items_gz`（压缩后 ≤1.2 MB），`items_truncated` 改为只在整份也放不下时为真；新增 `guji job show <号> --items <文件|->` 取全量逐条结果；`job show` 文字版不再把整段 items 打出来。原来只存前 200 KB（史記 decide 2951 行只回 1527 行），metrics 一直按全量在执行方算，不受影响。

## [0.7.77] - 2026-12-01

- 从 dev b280d898 切（#1572 拉库整读期间有写入改增量补读到一致 rev；#1571 collect --new-votes-only 读票游标、collect-all 跨轮缓存与每日全量档）。
- PATCH（12-02，GM2，GM4 要，定时收单提速：史記一轮约 55 分钟）：`guji collect --books auto` 加 `--new-votes-only`：读票游标（`reports/_collect/inbox_cursor/<书ID>.json`；`seq` 只在一整趟全收完后前移，读票／拉库失败、中途退出都不动，有册没收完时 seq 不动、另记欠收的册和已挑册到的 `held`，CV0 12-02 要）之后有新票的册才收（同键改票换新 seq 也算），加上上趟欠收的册；没有新票也没有欠收的，不拉库、秒结束。有新票的册从头做（旧进度可能停在新票之前），欠收的册接着上趟进度；游标没有、读坏或字段不对（缓存半截）回全量并重记；演练不动游标。写人裁仍靠草稿幂等键（同草稿重跑不重写）和「与已有人裁一致」跳过，重复处理安全。`scripts/collect_all.py` 缺省改用 `--new-votes-only`、不再 `--fresh`（`COLLECT_FULL=1` 回全量）；`collect-all` workflow 加跨轮缓存（`~/ws`、`~/.guji-data`、book-text 检出；有缓存时 db pull 只增量、book-text 只取 dev，令牌不写进 .git/config）。只有 AI 裁定变了、没有新票的册不会被增量挑中：`collect-all` 加全量档，每天 UTC 11:00 定时跑一次 `COLLECT_FULL=1`（手动触发可勾 `full`），专落这类册；与增量档同一 concurrency 组排队。增量档 cron 仍每 2 小时（中心库稳定后由 GM4 改 30 分钟，改前告 CV0）。
- PATCH（12-02，GM2，CV0／GM4 定）：`guji db pull`／`sync`（含 bench 拉库）整读期间有新写入不再整读重来：以开读 rev r0 为准，读时没对上的文件记下不写，读完只把 r0 之后改过的和这些文件按增量补读（几秒），补到某轮读的过程中没有新写入为止（最多 8 轮），装的是一致的 rev rN（bench env.central 照记 rN）；8 轮还不一致明确报错、列出一直在变的文件，不装不一致的库。补读后库里清单按本机 sha 记，免得下次拉把 rN 之后的写入当成本机没推的改动。起因：殿本整读约 9 分钟，GM4 定时写一来 bench 拉库就连败（v0.10.15 decide #21069）。

## [0.7.76] - 2026-12-01

- 从 dev 8e7381e6 切（#1568 推库事件模型校验＋collect 坏事件跳过，有意收紧；#1567 中心库 5xx 读重试与带守卫写重发；另带 GM4 collect_all 两条）。

- PATCH（12-01，GM2，CV0 要／GM4 要，**有意收紧行为**）：①推库前按事件模型校验（`datastore/event_check.py`，`import_scans` 里，`db push`／`db sync`／`--only`／git 导入都过）：`feedback/{events,vision,rulings,vis_glyph,wenyi}/*.jsonl` 里这次新写或改写的行按 cv `Event` 模型校验（`actor` 只收 user／model／align，`kind` 按枚举，`target`、`ts` 必填），`payload.level`／`channel` 写了须在枚举里；不合规整次拒推（`InvalidEventRefused`，演练也报），列出文件:行、事件 id、批次、原因。**别的线不合枚举的写法（如 actor 写线名）会开始被拒**：人还是 AI 写在 `payload.level／by`。库里已有、这次没动的行不查；应急放行 `GUJI_ALLOW_INVALID_EVENTS=1`。起因：MJ 6 条 actor=MJ 事件进库。②`guji collect` 读事件遇坏行跳过（`feedback/lenient_events.py`，collect 自动设 `GUJI_EVENTS_SKIP_INVALID=1`，cellvotes 子步、并行子册继承）：不合 Event 模型的行当不存在（不落 book-text、不算落定），整册照收；趟末醒目汇总，清单存 `reports/_collect/runs/<本趟>.skipped_events.tsv`（批名、格号、u、事件 id、文件:行、原因），退出码规则不变。
- PATCH（12-01，GM2，GM4 报 D1 随机 5xx 约 57%）：中心库读（`d1conn.HttpBackend.read`）遇 5xx／429／断连重试改为 6 次、退避 3/6/12/24/48 秒；带守卫的写（`import_scans`／`db push`／`db sync` 每段）遇 5xx／断连先读库版本，没动就带同一守卫重发（最多 6 次），动了照旧报错、重跑差分补齐；没守卫的写仍不重试。
- PATCH（12-01，GM4）：`scripts/collect_all.py` 每条外部命令打印用时，看一轮 50 分钟慢在哪一步。
- PATCH（12-01，GM4）：`collect-all` workflow 开定时，每 2 小时一次（concurrency 防重叠）；一轮约 50 分钟，提速后再缩到 30 分钟。

## [0.7.75] - 2026-12-01

- 从 dev（#1561）切。
- PATCH（12-01，GM4）：网站收件箱读取（`feedback/web_inbox.fetch`）遇 5xx／429／超时／断连重试 6 次（间隔 3 秒×次数）；`scripts/collect_all.py` 的 db pull 最多试 6 次、出错摘要保留末尾、单本失败或发站失败时退出码非 0（workflow 标红）。12-01 Worker 访问 D1 随机 500，约一半请求失败。
- PATCH（12-01，GM2，用户定）：`scripts/cv_guard_auto.py` 护栏改为**不挡发版、只在升 MINOR 时跑**：rc 上只跑 manager 真全套（绿＝可打 tag，发 CV0）；护栏整轮只在 `vX.Y.0` tag 提交上交单、收单出结论、自动升基线，PATCH tag 不跑；结论措辞改为「无新回归／有 N 张新不过，要不要下一个 PATCH 修」。自动升基线另按 CV0 12-01：不升清单＝`no_promote.json` 加 `known.json` 里 regressed／金标变化／bench 缺陷的项（`--hold-list` 现带原因）；没升的单列进总表并发 CV0。
- PATCH（12-01，GM2）：`ai_ctx_backfill` 逐文件取字节改成只按这个文件读 events／source_files 行，不再每个文件整表读一遍工作区 events（v0.7.74 起逐文件写时全唐文一个文件要读几分钟，压 D1）。

## [0.7.74] - 2026-12-01

- 从 dev 9b76a18 切（#1555 import_scans 按文件同批写库、ai_ctx_backfill 逐文件写）。

- PATCH（12-01，GM2，CV0 定缺省）：`import_scans` 改按文件同批写库：一个文件的数据行和它的文件登记（source_files 等）同组提交、组按文件顺次（文件太大分段时登记跟在最后一段），中途断了最多一个文件「行改了、登记没跟上」，别人 db pull 也最多碰上这一个文件；首灌整批（first import）与外键父表 workspaces／books 照旧。起因：12-01 殿本回填 level 写到一半 D1 过载，events 已改、两个文件登记没跟上约 13 分钟，db pull 报 sha 不符。`ai_ctx_backfill` 同时改成一个文件一次写，遇登记 sha 不符（上次写了一半）按 events 现状重建续写。

## [0.7.73] - 2026-12-01

- 从 dev f8e10565 切（#1551 collect AI 裁定放行闸；另带 #1548）。

- PATCH（12-01，GM2，用户 12-01 定、GM3 更正口径，GM4 查出缺口）：**有意收紧行为**——`guji collect` 的 AI 裁定直接落文本（`collect.ai_ruling_chars`，GM4 定时 `feedback collect` 同走这里）加放行闸 `release_gate`：文意（按窗口、改版重键、按格三路）和看图（group=O）裁定落字前，AI 字须等于机器首选字（出单版包里这格的字）或整理本对位字，双高也不例外；唯一例外是纯文意字组（己已巳、日曰，读 `tools/dianjiao/context_pairs`，所有书）；整理本无字且 AI 字非机器首选（ref_gap）不放。裁定带两路记录（`ab`／`conf_ab`）的另须两路同字且都 high。挡下的格不落、留网站待审，`落文本.json` 的 notes 记原因；这格在 `feedback/notes/<册>.jsonl` 没有 ai_notes 行的另记「缺 ai_notes 行」，命令行打计数。比字先按书码位表归一（`charnorm`，宫／宮 算同字，GM3 验收时提）；命令行分开打文意路、看图路挡下数（看图路过几天看数再定是否放宽）。已落的不回撤。依据：殿本 21–99 册抽样 42 格看图 5/8 判错。
- PATCH（12-01，GM2，CV0 要在 v0.10.15 自动护栏前上）：`guji bench baseline --promote` 改分批写（`--promote-batch`，缺省 `GUJI_PROMOTE_BATCH` 或 40 张一批），单批遇中心库 overloaded（5xx／429）只重试该批（退避 5→120 秒，最多 5 次），语句可重放不写重；新表 `bench_baseline_sets` 记每版 writing／done，全部写完才落 done 与 tag 树，护栏取基线跳过 writing 的版本（半批不当完整基线，没标记的旧版本按完整算）。

## [0.7.72] - 2026-12-01

- 从 dev 2006ffce 切（#1547 人审页缺字体只标真生僻字；另带 #1541–#1545）。

- PATCH（12-01，GM2，ZM 报）：人审页（char_grid 1.4.2、char_card 1.6.7）出页机没装 CJK 字体时不再把几乎全页的字标成 nofont、显成码位（U+5BAE 等）。原因：找不到 cv `fonts/` 时只剩自带 Jigmo3（只有扩展 G–J），常用字全不在内嵌字体里；没装 fonttools 时更是全页都标。现在 `nofont` 只收内嵌字体都没有的**真生僻字**（扩展 A、第二三平面，`build.is_rare`），常用字交给看页机器的系统字体；显码位的字占本页 ≥20% 且 ≥5 个时页顶挂红条（`font_warn`）叫出页方装字体重出。另把 `review_pages/fonts/*`（自带 Jigmo3）补进 package-data，wheel 安装也带上。
- PATCH（12-01，GM2，用户 12-01 在 GM2 卡片上选「降为 AI（按 T1 做法）」）：`levels.LEVEL_BATCH_OVERRIDES` 加 `ZM-cmpqc-`（殿本 01／02 册 ZM 会话对校质检写的 88 条＝45 条裁定＋43 条 ~u，actor=user 没写 level 被推成 human，5 格盖掉了用户更早人裁）改判 ai；cv `events.LEVEL_BATCH_OVERRIDES`、中心库 `events.level`（guji-workspace-data `d1/migrations/2026-12-01-events-level-zm-cmpqc.sql`）同表，`tests/test_event_levels.py` 对拍改读新迁移。
- PATCH（12-01，GM2，CV0 要，接 cv #2461）：新入口 `python -m guji_manager.datastore.ai_ctx_backfill [--apply] [--revert]`，把 12-01 前没写 level 的老文意裁定按 T1 对账口径回填 `payload.level=ai／machine`（加 `by`、`level_backfill`，actor 不动），评测口径（只读 ai／machine）才能重新读到老 AI 裁定。`claude-*`／`session*`／`ZM-wenyi-AI`＝ai，`src-text-text_layer／text_blank／text_ref`、`src-2` 私用码记录＝machine；人判来路、码表类（code_table／code_conflict）、依据分不清会话看图还是人看图的批（jian-ref-gap、seg-defect）与认不出的 model 留 unknown。写库同 human_ctx_backfill 按 only_paths 差分并核 events 只 update 恰好这些行；`--revert` 按 level_backfill 撤回、逐字节还原。
- PATCH（12-01，GM2，CV4 来信、CV0 定口径）：文意裁定写端对齐 cv #2461 评测口径（只读 level=ai／machine，人判与 level 缺失／unknown 一律跳）。`guji ctx-ruling write` 模型判的 payload 明写 `level=ai`、`by=<model>`（同 cv `RulingStore.put`；以前不写，新写的 AI 裁定会被评测当来源不明跳掉）；`ruling-hits --rekey` 换键另写与裁定锚点回填照抄原条来源级别：人判的仍记 actor=user／level=human，来源不明的不借换键洗成 ai。manager 无自己的评测判据（强制开 `vis_ruling_skip_human` 在 cv `eval/decide_bench/eval_block.py`）。
- PATCH（12-01，GM2，用户同意、CV0 定口径）：cv 发版护栏自动化。`scripts/cv_guard_auto.py` 配 `.github/workflows/cv-guard-auto.yml`（先只手动触发）：盯 cv rc 头→跑 manager 真全套＋`guard --job --heavy` 交整轮→收单出总表、按「同 bench＋书＋状态＋五类＋原因类」认同前已知、结论发 CV0→打 tag 后自动升基线、其余发 GM2 出卡；状态与总表存本仓 `guard-auto` 分支。`guard --collect` 另写 `<清单>-判定.json`；`baseline --promote` 加 `--auto`（只升 trust ok、金标未变、无冻结包漂移、score_rev 未变、带方向的护栏指标持平或变好、不在 `--hold-list` 的）、`--only-jobs`、`--promote-out`。判定逻辑在 `bench/autoguard.py`。

## [0.7.71] - 2026-12-01

- 从 dev 88b033d5 切（#1538 bench guard 测试集仓缺 guards/ 时报错）。

- PATCH（12-01，GM2，CV0 要在 v0.10.15 护栏前发）：`guji bench guard` 排清单时测试集仓没有 `guards/`（如 `--no-checkout` 克隆）就报错停下，不再静默当成「没登记护栏」、漏排只在 dataset `guards/*.yaml` 登记的 bench（v0.10.14 护栏漏排 read-3a-nearform·全唐文，事后补交）。

## [0.7.70] - 2026-12-01

- 从 dev 46546371 切（#1535 rename_volume 认负数补格号）。

- PATCH（12-01，GM2，GM4 查出、CV0 定治本）：`ops/rename_volume` 的格号正则认负数列／格：seed_admit 补格 idx `-1`／`-2`… 的格号（`vol40:34:9:-1`）以前漏改前缀，dev cv `pending_cells` 读到报 ValueError（殿本 vol40 有 68 个，别的册也有）。已经改过名的产物目录（有 `_renamed.json`、旧名目录不在）照同一命令就地补改：只改还带旧名的文件，各步 `_manifest.jsonl` 的 sha 跟着换，改名标记的 `shamap` 接着续（改名前 sha、上次改名后 sha 都指到最新 sha），记一条 `refix`；`--rollback` 照常还原。

## [0.7.69] - 2026-12-01

- 从 dev 4f093ada 切（#1532 按 key／u 单条作废文意裁定入口）。

- PATCH（12-01，GM2，CV0 要、给 CV4 用）：新定点入口 `python -m guji_manager.datastore.ruling_void --ws <工作区> (--key 格号 | --u 册:u)… [--char 字] --by <人> --reason <原因> [--apply]`，按格号或字格永久编号单条作废文意裁定（`ctx_ruling`）：从 `feedback/rulings/*.jsonl` 删掉命中行及其同源件（`<id>`／`<id>~u`），原事件整行留档进 `feedback/lists/u_void/<册>.jsonl`（`stream=rulings`、`via=ruling_void`，可恢复）。按 `only_paths` 差分写库，写前核 events 只删 n 行、list_rows 只增 n 行、别的表不动；不加 `--apply` 只演练。**红线**：缺省只作废模型裁定，命中人判裁定（`is_human_ctx_ruling`）整次拒做，用户点头后带演练给的 `--approve-voids <指纹>`（或 `GUJI_APPROVE_VOIDS`）才删。史記演练：`--u 04:25860 --u 06:479 --char 已` 命中 4 行（两条「已」裁定＋各自 ~u 件），全是模型裁定。

## [0.7.68] - 2026-12-01

- 从 dev a5514fb3 切（#1529 人判文意裁定按批名认）。

- PATCH（12-01，GM2，CV0 同意 T1 对账结果）：人判文意裁定再认一批：`glyph_audit.HUMAN_CTX_BATCHES`（按批名 `~` 前部分认，现只有全唐文 `wang-sheldon-20261127`，model=claude-session、依据「Sheldon 11-27 看图定」），作废判定、keep-human 与回填入口 `human_ctx_backfill` 都认；12-01 已实回填 54 行（import 5782），重跑 0，这 54 格在作废表、撤例账 0 命中。

## [0.7.67] - 2026-12-01

- 从 dev 22fcc114 切（#1525 读册配置的 bench 也补模型）。

- PATCH（12-01，GM2）：`guji bench run` 要读册配置／跑步骤的 bench（needs 含 config 或 code）也先补模型表里缺的文件（以前只有声明了 models 的才补）；顺带补的取不到不拦，记 `env.models_error`。起因：v0.10.12 护栏 #20468 seal-box·史記在执行机 w2-13 跑崩——cv 校验 glyph_match 参数时要算 sim_model 权重 sha，史記／汉书组配置 12-01 起钉 glyph_sim_wyg，那台机器没这份文件。

## [0.7.66] - 2026-12-01

- 从 dev eeb59149 切（#1522 实验分支取包回落读 main 桶）。

- PATCH（12-01，GM2，CV0 定）：实验分支（`GUJI_DATA_BRANCH=exp/…`）取产物包时，实验桶找不到就回落读 main 桶（只读，打一行「读自 main 桶」；写仍只写实验桶，回落读到的不回写）。`products pack fetch`、`fetch_file`、按页重放读铺底包清单都走这条。起因：GUJI-780 vis_ruling 回放在实验分支上用 decide-bench 冻结包铺底，执行方取包 404。

- 文档（12-01，GM2，Book 问出处）：`doc/参考/待审原因/待审分类规范.md` 补成因码 F0 与细项 L0（随 v0.7.53 #1462 漏写），L1 改成现名、判定顺序与 `causes.py` 对齐；注明小类 L0 与重跑分级 L0 同名不同义。

- PATCH（12-01，GM2，CV0 定）：`guji bench run` 给了 `--label`、没写 `--arg frozen=…`，而这个 bench 缺省从测试集冻结包起跑（切字、识字类）时直接报错，不再让冻结包静默顶掉 `--label` 的上游（要量包的上游加 `--arg frozen=none`，要用冻结包就别给 `--label`）。`guji bench guard --collect` 总表各类与「数值变了但 ok」加「上游」列：结果 `env.layout_from`，没记就看 `env.frozen`／`env.products`。起因：vline_track 六书 A/B 首批切字 bench（#19990–20031）给了两臂各自的包，实际都量冻结包，两臂一样，作废重交。

## [0.7.65] - 2026-12-01

- 从 dev 29b10971 切（#1514 bench 记字形库、总表单列书层换钉；#1516 单子层参数未入书层提示；#1515 收单落字标点／专名随改）。

- PATCH（12-01，#1515）：收单落字改字的格（含 〓→字）标点 pre_char／专名 text 随改，免 ANCHOR_MISS 卡 F-OV-02。
- PATCH（12-01，GM2，CV0 定）：单子 params 覆盖了书层没写的键时提示（不拦）。交单（`guji job submit --params`）交单机读得到书层就打一行警告；执行方跑 rerun／ab 前按本单 cv 读书层（组、基础配置、册 yaml，不含运行覆盖）核一遍，有就记结果 `check/params_not_in_book`、事件打警告、存包说明加「单子层参数未入书层：步.键」（新模块 `jobs/params_note.py`）。起因：全唐文 031–060 补跑单 `cell_shrink.manual_ink_fit` 只写在单子 params，书层复现不出产物，status 判过期、冻结包与 bench 对不上。
- PATCH（12-01，GM2，CV0 定）：`guji bench guard --collect` 总表另列「单子层开关未入书层」：冻结包漂移（`env.frozen_config_drift`）的步出自来源产物包那张单子的 params（包说明里的标记，老单按「（任务 #N）」查 params），归这一类、不归「书层换钉·需重冻」，不拦。bench 结果 `env.frozen` 加 `sources`（各册冻结包的来源产物包）。

- PATCH（12-01，GM2，CV0 定、CV3 字段方案）：bench 结果记所用字形库。要字形库（或现跑管线且册钉了库）的 bench，备资源时在 `res["glyph_lib"]` 给 `{pin: N|None, db: 库文件绝对路径}`（按 plan 第一册；多册钉不同另给 `by_vol`），cv 读它写结果 `env.glyph_lib`；manager 另记 `env.glyph_lib_files`＝{库文件名: sha256 前 16 位}。以后护栏基线注记从结果 env 抄库号。
- PATCH（12-01，GM2，CV0 定，配 cv #2424）：`guji bench guard --collect` 总表把结果 `env.frozen_config_drift` 非空（冻结包上游参数指纹与现行书层不符）的单单列「书层换钉·需重冻」，原因类填这一项；不算 rc 变化、regressed 也不拦，重冻后重跑再判。

## [0.7.64] - 2026-12-01

- 从 dev 93b4c018 切（#1511 人判的文意裁定当人裁；另带 #1424 GM4 collect-all Action 工作流，CHANGELOG 行误落在旧节）。

- PATCH（12-01，GM2，CV3 cv #2415）：3a 库外反证降档格的 `evidence.guard` 由复用 never_match 改成独立值 `open_set` 后，待审原因（`review/reasons.py`，`LIB_GUARDS`）与人审拆类（`eval/review_breakdown.py`）照旧归形近护栏 N。现无书开 `glyph_match.open_set`，缺省行为不变。
- PATCH（12-01，GM2，CV0 要、CV3 核查）：人判的文意裁定当人裁。①`guji ctx-ruling write --human-by <人>`：记 `actor=user`、`reviewer`、`payload.level=human`、`by`（同 cv #2412 `RulingStore.put(human_by=)`，不给逐字节同）。②撤例／改标的作废判定（`glyph_audit`）与 `glyph-db keep-human` 把这格有人判文意裁定（`kind=ctx_ruling` 且 `actor=user`／`payload.level=human`／旧来路 `payload.model` ∈ {`user-quick-page`、`人看图核(形近字线)`}）算人裁来路：普通撤改会写作废标记、推库红线闸拦下；keep-human 照它的格写人裁 confirm。`levels.event_level` 对 ctx_ruling 仍给 None（不当钉，读法不变）。③回填入口 `python -m guji_manager.datastore.human_ctx_backfill --by <人> [--apply]`（只改 rulings 里这两类行的 actor／reviewer／level／by，加 `level_backfill`）；12-01 已实回填 28 行（殿本 26、史記 2 含 ~u 副本，import 5710／5711）。

## [0.7.63] - 2026-12-01

- 从 dev d0c6463 切（#1504 人审页没开 db 时页顶红条）。

- PATCH（12-01，GM2，CV0 标注页新规矩「裁决一律存 db」）：人审页模板 `_common.js` 的 `initDB` 连不上 db（发布没带 `capabilities {"db":{}}`、`claude.use("db")` 抛错或为空）时，页顶挂红条「本页没连上后台存档，点了只存在本浏览器、收不回，请先别标」，不再只在角落小字写「只存在本浏览器」。全部页型共用，存法不变（各页型本来就逐条写 db），不升模板版本号。起因：史記印框页没开 db，用户点完读回为空。

## [0.7.62] - 2026-12-01

- 从 dev e15a6c87 切（#1503 推库人裁作废硬闸与悬空范本闸 a；另含 #1501 只动测试）。

- PATCH（12-01，GM2，CV0 要）：推库两道闸（`datastore/importer.import_scans`，`db push`／`sync`／`--only`／git 导入都过）。①人裁作废硬闸：推库让 `feedback/lists/stale_verdicts.tsv` 多出行（作废人裁）缺省拒推（`HumanVoidRefused`）；`--dry-run` 演练在结果 `voids` 里列格与指纹，用户点头后 `guji db push --approve-voids <指纹>`（或 `GUJI_APPROVE_VOIDS`）实推，清单变了指纹不认；该留人裁的走 `glyph-db keep-human`。②悬空范本闸 a：删实例、同 id 范本还在又无撤例记录拒推（`DanglingExemplarRefused`，`--allow-delete` 不放行，应急 `GUJI_ALLOW_DANGLING_EXEMPLARS=1`）；正常 `evict_instance` 照推。

## [0.7.61] - 2026-12-01

- 从 dev 60ac04dc 切（#1495 字形库悬空范本定点删除入口）。

- PATCH（12-01，GM2，接 cv #2402 第四步多备选挑路：收尾 `alt_cols` 可记 `{列: alt_id}`，落盘键是串）：`alt_cut.alt_cols_map`／`AltCols` 认两种形状；`page_alt_cols` 带各列 alt_id，`pick_columns` 按 alt_id 取那一份备选（审页裁图、排除名单改绑、ref_check）；`review.reasons.align_for_seed` 改用 `alt_cols_map`（原 `set(dict)` 得串键、列号对不上），挑了 a2 起的列读 align_ref `alt_more[alt_id].draft`。旧形状 `[列]` 行为不变。
- PATCH（12-01，GM2，CV0 派、抄 CV3）：新定点入口 `python -m guji_manager.datastore.dangling_exemplars --ws <工作区> [--list 清单.json] [--apply]`，删中心库字形库里的悬空范本行（`glyph_exemplars` 有、实例与入库都没有）。只按 `only_paths` 改 `exemplars.jsonl`，写库前核差分只有这几行删除、别的表不动；册号换名（vol01↔01）能对上的单列不删；不加 `--apply` 只演练。殿本演练：清单 75 行全是真悬空。

## [0.7.60] - 2026-12-01

- 从 dev 3755374a 切（#1492 库文一致／回库／人裁计数认册旧名；#1491 测试）。

- PATCH（12-01，GM2，用户要 cv PR 自动跑 manager 测试）：测试加 `--cv-core` 开关，跳过 `tests/cv_independent.txt` 列的与 cv 无关的测试文件（coverage 实测不执行 open_guji_cv、也不直接引用 `_cv`），供 cv 仓 PR 上的 manager-suite 作业用；名单由 `scripts/cv_core_split.py` 重算，新测试文件缺省算核心。只动测试，不影响发版产物。
- PATCH（12-01，GM2，CV0 要）：库文一致（`ops/lib_text_check`）、回库（`ops/lib_backfill`）、人裁计数（`eval/rate_history`）认册旧名，与 #1485 同一张 alias_map／rename_key：`lib_rows` 现名旧名都查、格键统一成现名、真实实例号记 `iid`，撤／改事件用 `db_id_for` 拿库里真实号；`lib_state` 在库／撤过集合两种写法都放，免得旧名下已有的格按现名再进一份；`rate_history` 人裁数各名合计。新 `glyph_audit.book_names`／`renamed_iid`。

## [0.7.59] - 2026-12-01

- 从 dev 20ddb916 切（v0.7.58 之后只有 #1488）。

- PATCH（12-01，GM2，CV2 报）：bench 冻结包解包缓存键带上各包体 sha256（原来只按指纹，页表加页后指纹不变、包体变了仍用旧目录，新页全当缺页；朱楓林集跳过 7 页）；旧 `.done` 没记包体 sha 的自动重解。有跳过页（`metrics.skipped_pages`>0）的结果缺省不升基线／不标基线，`--allow-skipped` 放行。

## [0.7.58] - 2026-12-01

- 从 dev 02d0f07a 切（#1485 实例号册段换新名再比事件 key；另含 #1484 bench 跳过页列表，未写 CHANGELOG 行）。

- PATCH（12-01，GM2，CV3 演练 v0.7.57 查出）：库实例号与事件 key 比对前，册段过一遍册旧名→新名（`core.volume_alias`，册 yaml `aliases`；事件读出来已是新名）。殿本库里 `v2:vol01:193:3:4`、事件读出来 `01:193:3:4`，以前只去 `v2:` 比永远对不上：keep-human 报「没有人裁 confirm」，普通 glyph_audit 撤／改人裁刻例一律作废（且作废标记按旧名写、cv 也认不上）。`glyph_audit.event_key`／`db_id_for`：`_latest_human_shapes`、作废标记、keep_human 闸与 `ops/keep_human` 一起改；人裁进库／撤回／回库重放的消费器（`feedback/consumers.py` 四处 `v2:{key}`）改用 `db_id_for`——库里这格挂在旧册名下就认旧号，不再在旁边另进一份（朱楓林集 9 格 `v2:01`／`v2:1` 重复即此）。

## [0.7.57] - 2026-12-01

- 从 dev 5227fb5b 切（#1480 keep-human 入口；#1479 测试）。

- PATCH（12-01，GM2，配 cv #2395）：bench 结果与护栏总表「有跳过页」一节带出 `metrics.skipped_pages_list` 的前 8 个「册:页」。
- 测试（12-01，GM2）：cv #2387 已合 dev（33085ae），删 `PENDING_CV` 里 seg.lattice 那行。
- PATCH（12-01，GM2，CV0 要）：人裁刻例改标／撤重复、不作废人裁的入口 `guji glyph-db keep-human --specs <jsonl> --decided-by <人> --basis <依据> [--apply]`（`ops/keep_human.py`）：只吃显式清单（≤200 行、不收通配），任一行不合格整张不做；改标先写同格人裁 confirm（照抄最后一条人裁的 target、换新字，reviewer＝定的人，来源三字段 human/script），再写 `keep_human` 改标事件；撤重复要给 `twin`（同格、同字、同图块、人裁来路）。消费器 `glyph_audit` 对 `keep_human` 再核一遍，不满足就不做；依据、定的人、清单 sha 记进事件与入库 evidence。另：实例号统一归一（`cell_key`：`v2:`／`<来源>:` 前缀、停放号 `v2~r2~…`、`*-evicted:`），停放号以前查不到 confirm；旧切分留档的号不写作废标记（以前写的是原样停放号，实际谁也不中）；读不了事件日志不再当「没人裁」。测试 `test_glyph_audit_voids_human` 的 confirm 补来源三字段（与别的测试同跑时会撞严格模式）。

## [0.7.56] - 2026-12-01

- 从 dev 3937c02a 切（#1475 脉经册 2 取原图回落）。

- 测试（12-01，GM2，跑 cv #2387 全套）：code_deps 覆盖测试登记 `row_segment → seg.lattice`（cv #2387 逐线候选影子键，缺省关；开着时经 `lattice_rev` 判过期），先挂 `PENDING_CV`，cv 合进 dev 后删。
- PATCH（12-01，GM2，CV2 报脉经册 2 取不到原图）：`guji source`／bench 取原图找 R2 指针时，现名和册 yaml `aliases` 都没有就按册序数值换位数找（`2`→`02`、`002`，`01`→`vol01` 等）；册配置位数在 R2 没有页表时以指针的册号为准（脉经 R2 页表在 `02` 下）。不补 R2 指针。

## [0.7.55] - 2026-12-01

- 从 dev 8c94aeac 切（v0.7.54 之后：#1468、#1469、#1472）。

- PATCH（12-01，GM2，CV2 托）：bench 接按步冻结包（cv #2379）——按 bench 跑哪一大步自动取测试集仓 `testsets/<书>/frozen/after-<大步>/` 的索引，按 sha256 从 R2 取包体、核 sha、解到 `bench-cache/frozen/`；`ctx.res` 填 `frozen`（索引目录，cv 框架起跑前核缺页）、`frozen_root`、`frozen_skip`（partial_steps 缺步页，bench 记 skipped：不计分、不记 0、不算通过）；`--arg frozen=<大步|none>` 可改；护栏总表加「有跳过页」一节；执行方领单前自检补装 zstandard。cv 早于 #2379（没有 eval.frozen_pack）时不取包、不填 res，照旧跑。（#1469、#1472）

## [0.7.54] - 2026-12-01

- 从 dev ca9b537 切（v0.7.53 之后只有 #1465）。

- PATCH（12-01，GM2，Sheldon 12-01 经 SJ 定「所有书的己已巳都是混刻、按文意判，日曰一样」）：`tools/dianjiao/context_pairs` 新缺省表 `缺省.tsv`（己已、已巳、己巳、日曰），`load(book=…)` 所有书都并缺省表、书表只加；`confuse_guard` 因此对史記等所有书都放过这四对（原来只有殿本、全唐文）；归属表 `attr: context` 可由 `GUJI_PAIR_ATTRIBUTION` 缺省并入；改掉「史记全开」旧注释。

## [0.7.53] - 2026-11-30

- 从 dev 356be35a 切（v0.7.52 之后只有 #1462）。

- 测试（12-01，GM2，跑 cv #2381 全套）：code_deps 覆盖测试登记 `glyph_match → glyph_openset`（cv #2381 open_set 库外反证，缺省关；开着时经 `openset_sha` 进参数指纹），先挂 `PENDING_CV`，cv 合进 dev 后删。
- PATCH（12-01，GM2，CV0 据 CV3《殿本F类评估》）：待审成因码 F 改显示名「图不像库里任何字（整理本字库里有）」（触发条件是 glyph_match 判 diff，不是库里没有这个字；码值不变、旧单不迁移）；新码 **F0**「整理本字库内 0 例（真缺字）」——给了字形库时，lib_miss 格的整理本字在本书库、借来库都 0 例（不算字体）才记 F0。分类细项加 L0（F0），L1 改名并改派看图；卡片类别 lib_miss 显示「图不像库」；`guji land` 出单按工作区 `output/glyph.db` 分 F0／F（只用于成因，不改待审原因口径）；`pending_reasons.yaml` lib_missing 的旧码映射加 F0／L0。

## [0.7.52] - 2026-11-30

- 从 dev 1be25cc9 切（v0.7.51 之后只有 #1460）。

- PATCH（12-01，GM2，用户反映异体组页、歲系页字太小）：人审页显示字形库存图（256 画布、只缩不放）时按墨迹外框裁出放大撑满，角上标「原 NN%」原始墨迹高比例；码位、字对、快审、形近、库审等页型缺省开，切线／整列／字块质量／切分归因不开；`build --ink-fit/--no-ink-fit`。存图不动。相关页型模板升 patch。（#1460）

## [0.7.51] - 2026-12-01

- 从 dev 0e0cf47 切（v0.7.50 之后：#1451、#1453–#1458）。

- PATCH（12-01，cv #2375 配套）：vis_ruling 窗口键新口径——写端产物有 `evidence.vis_ctx_stable` 时取它并在 ctx 记 `src`，读命中新旧窗口并查；产物没有该键时行为不变。（#1458）

- PATCH（12-01，GM2，CV0 规范三·附第 5 条「rc 期间冻结金标」）：`guji bench guard --job` 缺省把交单这一刻测试集仓（open-guji-dataset）HEAD 钉进每张单（`bench.dataset`）并记进清单，rc 期间合进 dataset 的金标只进下一版；`--dataset-ref` 指定别的版本；读不到 HEAD 拒交并提示用 `--dataset-ref`。

- PATCH（12-01，GM4，朱楓林集反馈 `guji land --apply` 发站后「不退」）：`guji land` 发站前打印排队说明，`verify_live` 每次轮询没读到时打印剩余等待，只加 stderr 输出，不改行为。

- 测试（12-01，GM2，跑 cv #2359 全套）：code_deps 覆盖测试登记 `glyph_match → glyph_agree`（经 `agree_sha` 进参数指纹）；新 `PENDING_CV` 让 cv 未合前的条目不报「已不 import」。

- PATCH（12-01，GM2，cv #2352 `row_segment.alt_k` 一列可出多份备选）：`alt_cut.pick_columns`（审页裁图、排除名单改绑、hard-items 等离线读者）一列多份备选时只认 a1（旧产物没有 `alt_id` 读作 a1），与 cv `PageCells.with_alt`、cell_shrink 只给 a1 出字块一致；原来按 dict 覆盖会取到最后一份。现产物（没书开 alt_k）行为不变。

- PATCH（12-01，GM2，CV3 答一致度口径：CNN 嵌入对整个刻本库取前 `agree.k`，与 `knn_k` 无关）：`guji recheck --glyph-diff` 的 `agree` 理由改为刻本库（不含 `font:`）任一刻例变了就点名有一致度的格（原按 `agree.cands` 字头比，别的字新刻例挤进前 k 时会漏）。

## [0.7.50] - 2026-11-30

- 从 dev 8f0d3af 切（v0.7.49 之后只有 #1447）。

- PATCH（12-01，GM2，CV0/CV4 报全唐文 char_grid 按「本页没问题」后 75 格只写成 50 份）：人审页翻页快照——`s_` 文档一次带 `page_ok` 列表和本页各项完整文档（`page_items`），保存失败重试；翻页按钮旁显示「还有 N 格未存后台，请稍等」、有未存时关页提示；`results.expand` 用快照补齐丢尾（flatten、col/cut_check 等 labels_from_docs、char pull、ledger 都先过它）；新命令 `review-pages tail-gaps` 列旧页疑似丢尾。用 `_store.js` 的页型模板升 minor（char_grid 1.4.0、col_check 1.3.0、cut_check 1.5.0 等）。（#1447）

## [0.7.49] - 2026-11-30

- 从 dev 6227a52d 切（v0.7.48 之后只有 #1446）。

- PATCH（12-01，GM2，CV0 知会 cv 3a `MatchRec.via` 新前缀 `agree:<一致度>` 与可选键 `MatchRec.agree`，cv #2341 登记）：`guji recheck --glyph-diff`（换库点名）按 via 前缀认通道（新 `ops.glyph_diff.via_kind`），有一致度升档或一致度记录的格，`agree.cands` 里任一字刻例变了就点名重算（理由 `agree`）；不改任何 Step 指纹。

## [0.7.48] - 2026-11-30

- 从 dev db3b0208 切（v0.7.47 之后只有 #1443）。

- PATCH（12-01，GM2，CV0 报全唐文 001 code_equiv 后本机字格身份账多 195 行）：pipeline 收尾钩子认试跑——产物目录不是工作区缺省 products（`GUJI_PRODUCTS_DIR` 指别处，如 cv `scripts/code_equiv.py` 每臂的临时目录）时不存包、不回库、不做库文核对、不入字格身份账，只印一行；`GUJI_SCRATCH_RUN=1/0` 明说试跑／正式产物。（#1443）

## [0.7.47] - 2026-11-30

- 从 dev 49d0617 切（v0.7.46 之后：#1440、#1439）。

- PATCH（12-01，GM2，cv rc/v0.10.10 护栏 cut 类整批 failed「测试页集不存在：testsets/<书>/pages.yaml」）：bench 自动稀疏克隆测试集仓时总检出 `testsets/`（cv #2316 起金标 `pages_ref` 指共用测试页集），旧缓存缺它也自动 add。（#1439）
- 测试（12-01）：papercuts 两条跑真页的用例关掉 cut_gate 字框质量模型（cv #2332 起缺省开，CI 无 torch／权重）。（#1440）

## [0.7.46] - 2026-11-30

- 从 dev 2efbcc2 切（v0.7.45 之后：#1433、#1434、#1338、#1436）。

- PATCH（11-30，配 cv #2150，ZM 出 PUA 码表 v2 前执行方须到本版）：PUA 码表共享层按版本选工作区——v1 用 pua-wyg，v2 起用 pua-wenyuange（`ops/pua_table`、`datastore/workcopy`、`guji glyph`）。（#1338）
- PATCH（11-30，GM2，CV0《bench与护栏可信度》第三～五节）：bench 基线按 cv 版本留——`--baseline` 只收正式版 cv、不再清旧基线；护栏取「比 rc 低的最新正式版基线」（没有就退用最新非正式基线，标过渡）；结果 env 新记 `gold_tree`，金标分片与基线不同判「金标变化·待重标」（不拦）；新 `guji bench baseline`（看取哪条、`--promote vX.Y.Z --from <guard 清单>` 发版后把同树 rc 护栏结果升为该版基线）；guard／collect 附所比基线与主指标差、按五类标并写总表初稿；护栏清单去掉脉经 seal-box、脉经 cut-2e-denoise、siku-zongmu 与 96mid1ogzk 重复的非页面类单。
- PATCH（11-30，GM4）：中心库同步认 feedback/wenyi/*.jsonl（文意判字证据缓存，CV3；cv #2319 第八节），进 events 表；lint／levels／GATE_EXEMPT 登记由 GM3 另提。
- PATCH（11-30，GM3，CV3 文意判字缓存，CV0 定稿 cv #2319 第八节）：`<feedback>/wenyi/*.jsonl`（kind `wenyi_glyph`，仿 vis_glyph）：scope 归类由 GM4 #1433 做；`schema_d1.sql` events.level 虚拟列把 stream=wenyi 并入 'ai'（线上 D1 的 level 列要另迁，同 vis_glyph，先问 sheldon）；`feedback/lint` 扫该目录；`levels.event_level` 给 None（不算钉）；`source_rebase.GATE_EXEMPT_KINDS` 加入。键含 u，不进 `U_EXEMPT_KINDS`。只是证据缓存：放行仍走 `char_decide`（11-27 口径），人裁>AI>pipeline 不变。kind 名以 cv doc 为准，改了再补。

## [0.7.45] - 2026-11-30

- 从 dev 2076a8c 切（v0.7.44 之后只有 #1430）。

- PATCH（11-30，GM2，CV3 要；Sheldon「己已巳我也不会判」）：`guji review-pages`——cv `manager_api.wenyi_no_human_groups()`（cv #2291 起，现为 jys 己已巳）里的组**不论 `--skip-groups` 怎么给都不上任何认字人工页**：layer 分到 llm 层（原因 `wenyi_no_human`），`build()` 本身撤这些项（char_review、cold-pages 也兜住），review_triage 快审页按参校字撤；格仍待审、manager 不放行。旧 cv 当空集。（#1430）

## [0.7.44] - 2026-11-30

- 从 dev c1215bf3 切（v0.7.43 之后的全部改动）。

- PATCH（11-30，GM2，用户定缺省开）：`guji review-pages --skip-groups`——按文意判的字组（cv `config/near_groups/wenyi.json`，读口 `manager_api.wenyi_groups`，cv #2278 起才有）不上人工页：layer 命中的格分到 llm 层（不出页、仍待审），build 撤掉自拼 items 里这些组的项。**缺省开（wenyi）**，`--skip-groups none` 回到旧行为；cv 没有读口（如 v0.10.7 及以前）时提示不生效、照旧出页。版本号规矩：开关改缺省照常按 PATCH 发。（#1422、#1423）

- PATCH（11-30，CV3，cv #2289 删 `glyph_match.shape_pair_rerank`）：`ops/glyph_diff` 改 `getattr(p, "shape_pair_rerank", False)`，新旧 cv 都能跑。**cv #2289 合进 dev 前执行方须升到本版**。（#1427）

- 测试（11-30，GM2）：`test_cv_surface` 兜底表多出 cv 门面没有的名字时允许取不到（patch 线 cv 不带 dev 新模块的假红，#1425）；`test_glyph_diff` 共识跨门槛用例钉门槛 3，不跟 cv 缺省走（cv #2285，#1426）。
- PATCH（11-30，GM4）：加 .github/workflows/collect-all.yml，GitHub Action 手动触发跑 scripts/collect_all.py（定时注释待开；需 secrets GUJI_DATA_TOKEN_PROD、GH_FULL_ACCESS_TOKEN）。服务器收单已撤，改走 Action。

## [0.7.43] - 2026-11-30

- PATCH（11-30，GM2，cv rc/v0.10.7 护栏 #18734、#18736 取资源没跑成）：① bench 拉中心库到自己的一次性副本（bench-cache/datahome，与本机常用副本不同）时 `guji db pull` 带 `--force`，副本里有残留改动（汉书 workspace.yaml）不再整单缺资源；`--ws` 用本机副本时不加。② bench 现跑管线（mode=run、needs 含 code）而册钉了字形库（殿本 g24）时，登记没写 glyph_lib 也整拉并建 `glyph-g<N>.db`（env.glyph_pin_auto），不再靠缓存里上次留下的库、低盘淘汰后 GlyphPinMissing。

## [0.7.42] - 2026-11-30

- PATCH（11-30，GM2，#18598 第二关）：bench 找书仓时把短工作区 id 换成书 ID（`jobs.spec.WS_SHORT_IDS`／`repo_book_id`：siku-zongmu→96mid1ogzk、beixing-guben→988g7gsqhd），殿本 bench 不再报「guji-workspace 下书仓 siku-zongmu-* 找到 0 个」。

## [0.7.41] - 2026-11-30

- 从 dev a7203d93 切（dev 上 v0.7.40 之后的全部改动；#1166、#1393 已随 0.7.40 发）。

- PATCH（11-30，GM2，CV4／A20 要）：`_cv.cv_repo()` 先认环境变量 `GUJI_CV_ROOT`（与 cv `cv_root.py` 同口径，cv #2263），没设或为空退回 `open_guji_cv/` 上一级。Deploy 服务器 cv 非可编辑安装时配它，执行方取 models、`RUNNER_ROOT`、freeze／release_gates／snap 索引等按它找 cv 仓根；模块级常量在 import 时取值，要在进程启动前设。（#1413）

- 测试（11-30，GM2，#1411）：code_deps 覆盖守卫把 `open_guji_cv.cv_root` 算框架层（cv #2263），不动代码。

- PATCH（11-30，GM2，#18598 bench bottom-border 被拦）：bench 自动稀疏取测试集仓时，金标登记成单个文件（如 `border-detection/bottom-offset/frozen_current.jsonl`）改取它所在目录（`_sparse_dirs`），cone 模式 `sparse-checkout set` 不再报 not a directory、整单缺资源。（#1412）

- PATCH（11-30，GM4，CV4 查实脉经 u969）：`guji collect` 落字前核「绑到本格的人裁事件 u ≟ book-text 本格 u」（`u_conflicts`）：网站旧票的 key/u 是新 char 的、框是旧切分的，按框绑进别格时 u 对不上，这格不落、列进报告、仍待审。（#1410）

- PATCH（11-30，GM2，CV4/A20 要）：执行方 ML 能力探针——领单前自检（`_ml_env_gate`）通过后把 `ml:torch<版本>,tf<版本>,enc:<L2 权重 revision 前 8 位>` 追加进 `worker.runner`，`guji job workers --all` 一眼看各机有无 torch／transformers／SIKU-BERT；低盘清 `~/.cache/huggingface`／`torch` 时作废 30 分钟免查，下次领单前重查重拉（原来这期间领的单 ctx_l2 会悄悄全部 `abstain:no_encoder`）。（#1409）

- PATCH（11-30，GM4，CV4 复现脉经 1 册 p11）：`guji collect` 备选切法列（row_segment `alt_cut`，收尾 `alt_cols`）不自动落——包里这一列有主、备两套格网，同号格不是同一格，人裁按框绑到的包格号换算成 book-text 格号会错位；这类列的格走「格框对不上，等重放」（`_box_problem_fn` 包一层 `page_alt_cols`）。（#1407）

- PATCH（11-30，CV2，CV0 要）：`guji seg check` 报告加「弹性 DP 无解（空栏列）」节：本册 row_segment 产物有列级「弹性 DP 无解」、而册配置没写 `row_segment.blank_column_grid: true` 时提示（cv #2253 缺省开但不让没写键的册过期，旧产物不会自动重切）。

- PATCH（11-30，GM1，MBJ 朱楓林集／WYG 汉书开书复盘）：新增 `guji start new <书id> --title …`（`cli_new.py`，归 start 步 1b）——新书仓一次出齐 workspace.yaml、.gitignore（含 `_packs/ reports/ perf/`）、README（含「新会话怎么起」）、开书进度.yaml（1a–1f）、layout_profile.yaml、`经验/`（README、开书经验、决定记录、实验记录/）、tools/；已有文件不覆盖（`--force` 覆盖，`--dry-run` 只列）。文档：doc/1-新书启动 入口条件（repo_create、`start new`）、出口（按页行款、cut_gate）、命令速查。踩坑写在 guji-agent `1-新书启动/常见坑.md`。未做：`source fetch`（Actions 取件）、`source split-vols`、db init 自动写 book_edition（在 cv）、book-text 条目骨架命令。（原写 MINOR；按 `doc/版本号规矩.md` 第二节「新增命令、参数或入口」属 PATCH，已有命令不变，随 0.7.41 发。）

- PATCH（11-30，GM4，Deploy 报）：`scripts/collect_all.py` 工作区 id 不再假设等于书 ID：新 `ws_index()` 从中心库 workspaces（工作区 id 本身／目录名前缀／yaml text_id）认书 ID，殿本 `siku-zongmu`、北行 `beixing-guben` 这类短 id 也能收；collect、book-text 路径仍用书 ID。

- PATCH（11-30，GM4）：`guji collect`：本轮票落在某格、而 `human_chars` 给出的人裁字与票不同（别格人裁按格框绑到本格，脉经 11:12:2 每轮被写回「第」）时按本轮票，并写进报告。

- PATCH（11-30，GM4，殿本服务器报，#1404）：`guji collect` 前的 `db pull` 被挡、且不一致的只有 glyph_store 文件时，先备份再 `--force` 拉，不再整轮停。

- PATCH（11-30，GM4，#1398）：`cellvotes draft` 读旧单票作废名单 `lists/old_sheet_discard/<站上书id>.tsv`（朱楓林集 43 条）。

- PATCH（11-30，#1400）：`guji db branch create` 按工作区复制只取两边都有的列（main 上的旧列 `events.payload_old` 让开分支整批失败）。

- 文档（11-30，GM4，不动代码）：第 4 步 wiki／doc 对齐现状——负责人与代号（A32→GM4、A34 并入 GM4）、`CELLREVIEW_TOKEN`／`--from-kv`（KV 已退役）、`seed_admit`→`char_decide`、`guji eval`→`guji bench`；第四步页加指向 guji-agent 经验仓的一行。

- 文档（11-30，GM2，不动代码）：第二步拆页里的坑小节去重，只留 guji-agent `knowledge/2-自动化流程/常见坑.md` 一处：切分检查与优化、少见字入库与OCR候选、形近字处理、跑CV管线、逐轮降人审节奏、印章遮挡格-校对处理、按组看图定夺-细则、字形快速入库、放行格回库、两档轮与交单检查（留 precheck 一条）的坑小节改成指针，节号不变；切分快筛只留第九节（改写成 `guji pipeline seg check`）与第十二节不回退闸，其余经验节只在 guji-agent。

## [0.7.40] - 2026-11-30

- 热修线：从 v0.7.39 切，只带下列 PATCH（#1399 应 GM2 另一线请求一并带；dev 上 #1390 `guji start new` 是 MINOR，不进本版）。

- PATCH（11-30，GM2，CV0 要；史記钉语料 12＋cv 0.10.3、#2241 A/B 在 char_decide 撞 CorpusDrift）：新增 `ops/corpus_repo_drift.py`——册钉了 `corpus: N` 时，取该总号清单里 `root: repo` 的条目（cv 仓内的异体表、never_group、字组规则、字表……），按 sha256 跟**所钉 cv** 的同名文件比（本机装的就是那版读工作树；不是则读本机 cv 仓 `v<版本>` 标签；都取不到退回比装着的并写明）。对不上（改了／缺了）就提示「钉的语料号早于该 cv 的仓内语料文件，读语料的步开跑会撞 CorpusDrift，请本书重出语料号」，列出文件名；cv 新增未登记的顺带报个数。`guji job precheck` 进 ⚠ 提示（同一批差异多册合一行，`--cv` 给了按它比，不改退出码）；`guji status` 多一个报告项 `corpus_repo_drift`（只提示不拦）。

- PATCH（11-30，GM2，ZM 报）：`progress-sync` 看板册号→cv 册名改查中心库 `books` 表（现名、yaml `aliases`、按数值认，与交单核册名同口径），不再写死殿本 `vol{N}`——殿本 99 册改名 01–99 后包口径重算找 `vol86` 失败；新增 `--vol`（按数值认、可重复、须配 `--book`），只补这几册，给了就不收整书的迭代轮次。

- PATCH（11-30，GM4，#1393）：`guji collect` AI 路径读 `GUJI_AI_EXCLUDE` 排除名单（殿本 hardpair 与看图批重合格先不落）。

- PATCH（11-30，GM4，#1166）：新增 `scripts/collect_all.py` 定时收单脚本与部署文档 `doc/collect-all-部署.md`；按书附加参数 `COLLECT_BOOK_ARGS`（#1394）。

- PATCH（11-30，GM4）：`scripts/collect_all.py`（定时收单脚本，不需 AI，部署见 `doc/collect-all-部署.md`）：发站时册号照收单台账原样（中心库现行写法：脉经、朱楓林集、北行 1，史記 01–42），不再硬拼三位（服务器上脉经发站 only=99k3i35yww/001 一章没匹配）；每轮 `--fresh`、`db pull` 被挡时强拉、没出新台账时不读旧台账也不发站。

## [0.7.39] - 2026-11-30

- PATCH（11-30，GM2）：`guji pending-stats` 连网读条目表时 `grp` 是 `{"id","m"}`、`ref` 套两层字典就崩（TypeError unhashable dict，朱楓林集报）；`taxonomy` 一律剥到字符串，字组取 id。
- 文档（11-30，不动代码）：踩坑、各书案例和实战经验搬到 guji-agent 的 `plugins/guji/knowledge/`；本仓对应 26 页改成指向新位置的指针页（旧链接不断），doc／wiki 入口加指引。拆页里的坑小节暂留原处，后续去重。

## [0.7.38] - 2026-11-30

- PATCH（11-30，GM2，CV4 对账 #18516／#18519 执行机 central 段仍 225–323 秒、#18517／#18518 记成 no_gold）：bench 结果 `env.central_pull` 记这次拉库冷热与复用命中（`bench_copy`／`home_copy` 有没有现成副本，`scan`、`reused`、`fetched`、`image_cache` 含 `seeded`），materialize 统计不再丢 `seeded`；bench 点的册号与金标写法不同（殿本 `--vol vol01`、金标 `01`）时按册序数值认，记 `env.vol_pick`，不再报 no_gold。bench 拉库重建 glyph.db 时 cv 派生特征缓存改放 `~/.cache/guji-bench-pull`（`GUJI_CACHE_DIR`，只给这一次 `guji db pull`；`GUJI_BENCH_PULL_CACHE` 可改），不再随 bench-cache 被低盘清理连带清掉，只留最近 2 份 cv 代码键（全唐文 4 核实测：命中 61 秒、不命中 160 秒）。

## [0.7.37] - 2026-11-30

- PATCH（11-30，GM2，CV0 定：guard 串行慢、执行机小盘被 bench-cache 写满）：`guji bench guard --job` 把护栏清单每个 bench×书 拆成一张任务库 kind=bench 单并行跑，清单落 `bench-results/guard-jobs/`，`guard --collect <清单> [--wait]` 按本机 guard 同一口径收结果判过不过（没结果、有金标没跑成都算不过）；同配置复用原单。bench-cache 淘汰：盘小于 30G 时盘剩余门槛按盘的 35%、另设自身占用上限 `GUJI_BENCH_CACHE_MAX_GB`（缺省盘的 35%，硬链不计）、别的书的 `work/` 与 `corpus-pins` 一起淘汰、正在跑的书（`locks/<书>.use` 共享锁）不动；`bench run --drop-work`（任务库单与 guard 缺省带）有结论的这次中间文件跑完就删。书仓目录、`~/.guji-data` 不动。
- 同版另带 dev 上：#1373（金标不是 open-guji-dataset 已提交版本时 bench 结果不写中心库）、#1377（rename_volume 模型文件只报不改）、#1371／#1372（文档与帮助文字统一小步号）。

## [0.7.36] - 2026-11-30

- PATCH（11-30，GM2，CV0／CV4 报执行机 bench 冷拉中心库是 decide-groups 冷机耗时大头）：`guji db pull` 新认环境变量 `GUJI_PULL_REUSE_HOME`（另一个数据根）：该根下同一工作区副本里整文件 sha 与库里一致的文本直接用，图核 sha 后硬链进按 sha 的图缓存（只读原副本），不再向库与 R2 全量要；bench 拉自己的 `bench-cache/datahome` 时自动给本机 `~/.guji-data`，有现成副本时不下也不存快照（`GUJI_DATA_SNAPSHOT=0`）。全唐文实测：8.2 万张图 0 张再下、文本 1565/1613 复用，冷拉 245 秒→79 秒。同 PR 修三处：bench 金标册号按册 yaml `aliases` 认（殿本 vol0N→01，guard 殿本全 skipped）；`WS_REPOS` 登记脉经书仓 `guji-workspace/mai-jing`；`pending-stats --from-dir`／`--legacy-files` 按文件名数字取册号（朱楓林集 `1.pending.json` 报 ValueError）。
- 热修，从 v0.7.35 切，另带 dev 上来源三字段两条（bbc9c8f、63a7bf3：cv dev 严格模式缺省开后 manager 的 CI 依赖它们）；dev 上其余不带。
- PATCH（11-30，用户定「严格直接开」「具体 human 还是 ai 不重要，不要再改」）：cv 的来源三字段**严格模式缺省开**（cv `EventLog.append` 写定字类 confirm 缺 `level／by／channel` 或取值非法→`ValueError`；`GUJI_PROVENANCE_STRICT=0` 才关；`~u`／`~r` 抄件批次豁免；**只查字段在不在、取值合不合法，不拦 human／ai**）。manager 侧的写入路径（`write_events`／`fill_provenance`、`cellvotes write`、`u_migrate` 抄件、`lib_backfill`）经全套测试核对不受影响；**需要 cv 带这条改动的版本（cv dev `cdc341a1` 起，未发版）才生效**，旧 cv 仍是只告警。manager 测试里 3 处直接造裸事件的夹具补了来源三字段（`test_u_migrate`、`test_u_stamp`）。直写不带三字段的外部脚本（SJ／GM4 线 `GM4-human-1129-*`、`SJ-ai-release-1129`）会被拒，要改用 `provenance()`，应急可设 `GUJI_PROVENANCE_STRICT=0`。
- PATCH（11-30，清理审计 C1，用户拍板）：**来源三字段口径定案——`level` 以 `by` 为准**：真人账号点按钮（**含「AI 判字、真人点按钮确认」**，`by` 记点按钮的人）＝human，`by` 是 AI 名（`feedback/levels.is_ai_by`：含 `claude`、以 `-AI` 结尾、等于 `model`）＝ai。
  ①`levels.LEVEL_BATCH_OVERRIDES` 批次覆盖表（冻结）：`SJ-settle-1127-*`（含 `-ai2`）、`SJ-circle-1127-*`、`SJ-lac-1129-*`、`SJ-pua-1129-*` 四族共 402 条改判 ai（reviewer／by／voter 全是 AI 名）；与 cv `events.LEVEL_BATCH_OVERRIDES`、中心库 `events.level` 虚拟列（guji-workspace-data `d1/migrations/2026-11-30-events-level-batch-override.sql`，**迁移要单独执行**）三处同表，`tests/test_event_levels.py` 逐条对拍。
  ②`provenance("human", by, …)` 在 `by` 是 AI 名时拒写；`write_events` 的兜底 `fill_provenance` 缺省 level 按 `by` 定（AI 名→ai，否则 human），显式 `level=human` 而 `by` 是 AI 名拒写；`web_votes.Draft.row` 不再硬编码 human：投票人里有真人（会员／匿名读者）＝human，全是 AI 名＝ai（修 `SJ-lac／pua-1129` 的 13 条误标）。
  ③`HUMAN_MODEL_BATCHES` 冻结（注释），不再增项。④文档：基准页、中心库、book-text格子、settle_sync 注释统一成上述口径（原先 `book-text格子.md` 第 85 行与第 89 行互相矛盾）。
  不改产物、不改指纹。库迁移执行前：落定对 human／ai 一视同仁，网站待审数不变；执行后库里 human 少 402、ai 多 402，统计真值（《史記人裁真值表》）随之变干净。
- PATCH（11-30，GM3 流程梳理）：`guji <步> -h` 的一句话改用统一小步号（1a 元数据、1b 开仓、1c 原图与书影、1d 整理本与页钉位、1e 版式与参数、1f 先行册试跑与冷启动；2a–2e；3a–3c；4a–4e；5a–5b），只改 `steps.py` 的说明文字，命令分组与行为不变。

## [0.7.35] - 2026-11-30

- PATCH（11-29～11-30，清理审计，用户定「manager 发 patch」；理由：网站 KV 11-27 起不再写入，被删的读法读到的是死数据，同类删除 0.7.25 已按 PATCH 发（`pending --kv`）。**注意不兼容**：`--from-kv`／`GUJI_VOTES_FROM=kv` 由可用变报错，`cellvotes reconcile` 子命令与 `--token-env` 参数被删，`land` 缺省改为自动现算候选字）：
  ①`guji land` 候选字 cands/1 缺省自动现算（`maybe_ensure_cands`）：字块缓存、cv 候选字模块、CNN 权重与全字表向量索引齐了才跑，缺了跳过并在 stderr 说明、条目里原有 cands 保留；`--audit-cands` 强制跑（不查前置条件），新增 `--no-audit-cands` 关。齐环境的机器每册最长多等 40 分钟。需 cv 提供 `manager_api.cands_prereq_missing`（cv v0.10.0 起有）；旧 cv 没有该名字时当缺环境跳过。
  ②退役网站 KV 读法：`cellvotes draft --from-kv` 与 `GUJI_VOTES_FROM=kv`（cellvotes、opinions ingest、collect）现在报错，票一律读中心库收件箱（`--from-inbox`，缺省）；`cellvotes draft --token-env` 参数删除；`collect --books auto` 不再要 `CELLREVIEW_TOKEN`；`guji swap doctor` 不再提示 `CELLREVIEW_TOKEN`。
  ③删按单版（`cr:<rev>:`）读旧票：`cellvotes draft` 现一律按条目（`cr:i:`）读；`opinions ingest` 读收件箱不再取按单版精校票（旧票 986 张已逐张核对，21 张未落地的认定作废并在 `u_void` 记档，票留库里只读）；离线 `--from`／`--from-dir` 文件照读。
  ④删 `guji cellvotes reconcile`（KV 双写对账）与 `web_inbox.diff_votes`、`rev_votes`、`rev_files`。
  ⑤`ops/release_gates.resolve_pending` 读待审单先由条目现拼（`sheet_from_items`，写系统临时目录），没有条目文件才退回旧的 `feedback/lists/proofing/<书>/<章>.pending.json`。
  ⑥`land.human_deduct` 取**并集**（A1，用户 11-30 定「先走并集，后续要修复」）：「有人裁」按格号或（册,u）任一命中，「已有条目」按格号或 u 认——条目停在旧格号、同 u 时不再被当「没条目」误扣（扣了 reconcile 会把它关掉）。不传 u／册没有身份账时与旧口径逐位相同。**后续要修复**：事件和条目的 u 补齐后，把按格号那把键退成兜底。
  ⑦文档：`doc/数据库/待审条目与裁定事件.md` 加列名语义提示（book／uid）。
  契约范围不变（`COMPAT.md` 不改）。**没做的验证**：`guji bench guard` 护栏要有 glyph.db 的机器，本次没跑；全套测试 2,973 通过。

## [0.7.34] - 2026-11-29

- PATCH（11-28）：`guji-manager check` 找不到 cv 或 cv 跑不起来（如只装了 wheel、没解资源包）时不再抛异常，给出提示、退出码 3（不兼容仍是 1）；`--json` 保留 `manager`／`pipeline`／`ok`／`why`，新增 `status`（`ok`／`incompatible`／`not_installed`／`cannot_run`），只输出 ASCII，Windows 上接管道不再抛 UnicodeEncodeError；`GUJI_CV_BIN` 为空串当作没设。cv 仍不声明为依赖（用户 11-28 定：没上包索引，且会换掉册钉的 cv），README 与 Wiki 写明分开装的步骤。契约范围不变。新测 `tests/test_cli_check.py`。
- PATCH（11-28）：新命令 `guji-manager api <操作> --input request.json --json`（新子包 `guji_manager/api/`），给插件调用的只读 JSON 接口：`describe`、`volume_status`、`pack_list`、`pack_get`、`pending_stats`、`pending_list`、`job_list`、`job_get`。只认专用只读变量 `GUJI_DATA_TOKEN_READ`／`JOBSDB_TOKEN_RO` 并向 Worker `whoami` 核角色，不回退到可写令牌。为此 `packs` 加 `main_pointer`／`pack_labels`／`pack_manifest`（读 main 分支不再问 cv），`pending_stats.load_items` 可传连接；现有命令行为不变。见 `doc/参考/api只读接口.md`。
- 热修，从 v0.7.33 切，只带 #1343、#1359；dev 上其余未发的改动（清理审计、land 候选字缺省现算等）不带。护栏（`guji bench guard`）不涉及，未跑（不算通过）。

## [0.7.33] - 2026-11-29

- PATCH（11-29，CV4／CV0 要看全唐文 decide-groups 冷机取资源约 690 秒花在哪）：`guji bench` 取资源各段（dataset、book_ws、central、corpus、glyph_pins、raw、products、models）分段计时，写进结果 `env.prep_s`（秒）；只加计时，不改取资源行为与顺序；`--publish` 进 bench_runs 只多在 `result` 列 JSON 里，表列不变（#1365）。
- PATCH（11-29，GM2，执行方总管报 worker-39 剩 4.8G 不领单、df 9.0G）：口径本就相同（`~/.guji-jobs` 所在盘 statvfs f_bavail＝df 可用），只改提示：拒单信息写明路径、口径与每轮重查，「自检通过，开始领单」后带当前剩余（#1363）。
- 文档：册配置登记 frame_declared（版式组）与 seg_impl（切分共用实现）（#1364）。
- 热修，从 v0.7.32 切；dev 上其余未发的改动（清理审计、land 候选字缺省现算、check 提示等）不带。

## [0.7.32] - 2026-11-29

- PATCH（11-29，GM2，MJ 报 脉经第2册 20 格裁不出图）：审页裁图认 row_segment `alt_cut` 备选切法——`review-pages crop`／`hard-items`／`ref_check` 取框时，收尾 `alt_cols` 里的列读 `char_index.alt_columns` 那份，主切法找不到的格号（如 `2:19:11:12a`）退到备选那份；`crop` 新增 `--pack-dir`（按包里 char_decide／align_ref 的 `alt_cols` 换列）与 `--white`（白底：3×3 模糊后 Otsu 定墨掩膜、去 <12 像素斑点，掩膜外置白、墨迹留原灰度，同 MJ 口径）。同口径修排除名单改绑 `exclusion_rebind.page_boxes` 与 cellvotes 框核对（改读 cv `read_view`，与出单 cord 同口径，免得备选格误报框变了）（#1360；热修，从 v0.7.31 切，dev 上其余未带）。新模块 `alt_cut.py`、新测 `tests/review_pages/test_crop_alt.py`。

## [0.7.31] - 2026-11-29

- PATCH（11-29，GM2，执行方总管报 worker-7 清 bench-cache 后仍剩 4.8G 不领单）：领单前低盘清理在 uv／guji-data／bench-cache 之后再清 `~/.cache` 其余可重下的（pip、huggingface 等，大的先，够了就停，不跟符号链接）；书仓目录与 `.guji-data` 中心库副本仍按原规则（#1356；热修，从 v0.7.30 切）。

## [0.7.30] - 2026-11-29

- PATCH（11-29，GM2，CV4／执行方总管报 史記 bench #18437：worker-7 m0.7.29「缓存书仓 HEAD 002d5c326e 不是远端 main c993545def」）：不是凭据／网络（远端 main 已取到），是本机书仓 HEAD 不在 main 上、缓存快进「已是最新」仍不在 main；缓存（bench 自己的副本）取到远端 main 后改 `reset --hard` 对齐，不再快进（#1353；热修，从 v0.7.29 切）。

## [0.7.29] - 2026-11-29

- PATCH（11-29，GM2，CV4／执行方总管报 史記 bench #18436：worker-34 m0.7.28 仍报书仓没有 k28）：bench 缓存被清后从本机书仓重克隆，克隆完不更新——本机书仓停旧缓存就跟着旧；克隆完照更新路径取远端 main 并核远端。核远端不再只认 https://：云会话执行方的 origin 是会话 git 代理（http://…@127.0.0.1/git/…），之前这步被跳过（#1350；热修，从 v0.7.28 切，dev 上其余未带）。

## [0.7.28] - 2026-11-29

- PATCH（11-29，GM2，执行方总管／WYG 报 漢書 #18431：worker-39 缺书仓、手动克隆被拦）：跑批准备在准备脚本之前先取书仓（新模块 `jobs/book_repo.py`，bench 取资源同用）：缺仓浅克隆 main，已有按显式引用取远端 main 并 `ls-remote` 核对，落后就报错、不拿旧检出冒充最新；私有仓读不了明确报「缺凭据」、停在「取书仓」段等人定（本机旧总仓有这部书时照旧退回）。取准备脚本副本也改用显式引用取 cv dev。

## [0.7.27] - 2026-11-29

- PATCH（11-29，GM2，WYG 报 漢書 01 #18431）：任务单书仓表 `WS_REPOS` 补漢書文淵閣本 `988g89tszv` 与朱楓林集 `98y6h42f41`；原先缺表 ws_repo 落空、prep 退回旧总仓找不到 `988g89tszv-*`（#1344）。

## [0.7.26] - 2026-11-29

- PATCH（11-29，GM2，CV4／CV0 报 史記 #18425）：bench 取资源更新缓存书仓按显式 `+refs/heads/main:refs/remotes/origin/main` 取远端 main，快进后 HEAD 不等远端 main 就报缺资源（执行机本机书仓跟踪引用停旧时，缓存曾停在 k27 当成最新）；kind=bench 没给 ws_glob 时跟 `bench.book`，不再落成殿本缺省（#1339）；快进后再 `ls-remote` 问远端 main，缓存落后就报缺资源、写明查执行机网络／凭据（#1341，worker-34 fetch 没报错却没拿到新提交）。
- PATCH（11-29，GM2）：测试每次开跑前清 `_cv` 门面上残留的模块全局（#1336，原直投 main，本版合回 dev）。

## [0.7.25] - 2026-11-29

- PATCH（11-29，GM2，SJ 转用户「通用护栏」）：0 页产物护栏（#1334）。pipeline 各步都是「0 页」一律判单子失败，不再只限 `--pages all`；整册存包 manifest 记 `digest`，`products pack promote` 发现与现 main 摘要相同（空跑换名、换机器取包记号没了）就拒，`--why` 放行；`guji round-check` 候选包与 main 各步产物 manifest 一字不差 → `summary.unchanged`、不能标 main，汇总表加「空跑」列（取代史記书仓 jobs/README 收轮手查「每步页数非 0」）。
- PATCH（11-29）：配置组改名表，引旧名 wyg／wyd 警告改名、publish 拒旧名（#1333）。
- PATCH（11-29）：land 只有 cands/1 变了也算网站看得见的变化；清理审计第 3 步删 `pending --kv` 与 missing_sprites／kv_put；基准页与收件箱页文档去掉整张单过渡说法。

## [0.7.24] - 2026-11-29

- PATCH（11-29，GM2，CV0 报）：`guji bench … --publish` 只写有结论的结果（ok／regressed）；skipped（缺资源）、no_gold、failed 不再进 `bench_runs`（原先 skipped／no_gold 也会写，CV1 误发的已作废）。

## [0.7.23] - 2026-11-28

- PATCH（11-28，GM2，执行机连着 5 台盘满）：执行方领单前盘剩余低于 8 GB（`GUJI_JOBS_SWEEP_GB`）时，清完各册目录还不够就清 bench-cache，再清**没有本地改动**的中心库本机副本（`$GUJI_DATA_HOME/<分支>/<工作区>` 与该工作区 glyph.db；有没推改动、glyph.db 有没导出改动、判不清的都不动；按最久没动的先删，够了就停，下次 db pull 拉回）；不领单的下限 `GUJI_JOBS_MIN_FREE_GB` 缺省由 3 提到 5。

## [0.7.22] - 2026-11-28

- PATCH（11-28，CV4 #1323，GM2 审）：bench 语料资源——册钉旧版语料而工作区文件已是新版时，按清单 sha 从 R2 取钉版文件到 bench 私有目录用，不读不改工作区；repo 根文件不符照旧报缺资源。

## [0.7.21] - 2026-11-28

- PATCH（11-28，GM2）：执行方自更新的循环保护改成先拉新、再拿拉新后的目标（runner HEAD + manager HEAD）比本进程 exec 时的目标；原来拉新前比，自更新起来的进程磁盘没动就永远判成「已更新过」，上游再发版也不 exec（v0.7.19 发后 13 台停在 0.7.18）。L0。

## [0.7.20] - 2026-11-28

- PATCH（11-28，GM2，#18391 执行机磁盘满）：bench-cache 加淘汰——备资源前盘剩余不到 15 GB（`GUJI_BENCH_FREE_GB`）就按最近使用删别的书的书仓检出、产物包、中心库副本（不动本书、不动正拿着锁的书）；`work/<bench>/<书>/` 只留最近 2 次（`GUJI_BENCH_KEEP_WORK`）；执行方领单前盘不够时也清 bench-cache。

## [0.7.19] - 2026-11-28

- PATCH（11-28，CV2/CV0，GM2 发）：`guji bench` 兄弟分片的 gold_extra 随金标一起稀疏检出，needs 含 models 时先 `guji model fetch`（#1313）；金标册号按数值对中心库册配置（01／1 同册，#1314）。修 #18402–#18404 缺 char-clustering crops。L0。

## [0.7.18] - 2026-11-28

- PATCH（11-28，CV0，册号位数统一）：`ops/rename_volume` 连语料钉子账 `config/corpus-pack/pins/<册>.json` 一起挪（只挪不改内容）；漏挪时 cv 找不到账、语料指纹退回 `corpus-vN`，殿本 vol01 演练 align_ref 起整串误判过期（glyph_match 202 页「上游产物变了」、seed_admit 八个 *_fingerprint）。挪过后改名前后 status 逐步逐页一致，不用 rename-seal。册层语料目录（`config/corpus-pack/vol/<册>`、`config/corpus-vol/<册>`，清单路径带册名）有就列为冲突、拒改。新测 1 条。
- PATCH（11-28，GM2）：`schema_d1.sql` 触发器 `attempt_manager_min` 改成 `guji job init` 切得开的写法（注释挪进语句、BEGIN…END 一行）；正式任务库已于 11-28 19:2xZ 经用户同意单独建好该触发器。

## [0.7.17] - 2026-11-28

- PATCH（11-28，GM2，CV4 报 #18377/#18378）：执行方自更新改比「本进程载入的 manager 代码」与 origin/main，不再只比磁盘检出——准备脚本里的 ensure_manager 先把磁盘切到 main，旧判法看着一样就不 exec，worker-6 进程停在 0.7.14 近 3 小时，不认 manager_min 照领带下限的单、跑缺 -w 的旧收尾改名。run.log 开头加 `[runner] 执行方进程 guji-manager <版本>`（准备段那行是磁盘的）。收尾改名没工作区时直接判失败、不再传空 -w；补各单子形状（带 --pages、带书 id、无 pipeline）的 -w 测试。L0。

## [0.7.16] - 2026-11-28

- PATCH（11-28，GM2，执行方报 #18364）：跑批收尾改名护栏补 `-w <工作区>`（cv 带册命令必须显式给，不读 GUJI_WORKSPACE）和 `--pipeline <本单管线>`（指纹按同一条换算）。v0.7.13–0.7.15 的护栏一触发就退出码 2。L0。

## [0.7.15] - 2026-11-28

- PATCH（11-28，GM2，#18365 第 4 次＋CV0 提）：任务单可带执行方 manager 版本下限 `manager_min`（`guji job submit --manager-min`；`guji bench run --job` 缺省填交单机版本）；新版执行方领单 SQL 按自己版本过滤，旧执行方由 D1 触发器 `attempt_manager_min` 挡（schema_d1.sql，`guji job init` 才建）。不给就不写进单子，旧单指纹不变。

## [0.7.14] - 2026-11-28

- PATCH（11-28，GM2，CV4 报 #18365 第 2 次）：`guji bench` 取书仓改成与跑批准备同一取法——先用本机 `~/<书仓名>`（会话挂上的私仓，更新也经它 fetch），直连 GitHub 克隆不了再退回旧总仓目录；不再在没凭据的执行机上直接克隆私有书仓报 could not read Username。

## [0.7.13] - 2026-11-28

- PATCH（11-28，GM2，执行方报 #18361）：跑批收尾改名护栏改用 `python -m open_guji_cv decide migrate-name`。执行方 venv 的 `bin/guji-cv` 是装种子 cv 时生成的、切 cv 不重装，旧脚本指向 `open_guji_cv.__main__:main`，新 cv 没这个名，迁移 ImportError、整单失败。L0。
- PATCH（11-28，GM2，CV4 急）：`central-gc` 加第 7 条保留规则——测试集仓各 bench 分片 `bench.yaml` 点名的冻结包（`snapshot_packs` 三种写法、decide-bench 的 `books[].pack`）一律保留；读不了测试集仓时 `--apply` 拒删。本机没测试集仓就无内容克隆、只取 bench.yaml。起因：rough-bench 冻结包（冻结当时的 main 包）换两次 main 后被清。现网核过 17 份 bench 冻结包都在 R2、都判保留。

- PATCH（11-28，#1290）：`guji bench void` 作废中心库结果（不删行，status=void、去基线、记原因）。
- PATCH（11-28，GM2）：执行方遇到不认的单型记 blocked 并说明「交单方 manager 更新、等自更新后 retry」，不再掉进 command 分支报 `TypeError: 'NoneType' object is not iterable`（CV4 #18365：kind=bench 落到还没更新的执行方）。

## [0.7.12] - 2026-11-28

- PATCH（11-28，CV4 #1288，GM2 审改）：`products_io.active_step()` 改问 cv `decide_names.ADMIT_STEP_ACTIVE`。原先查 `STEPS`，步模块没导入时是空注册表、恒判旧名 seed_admit：`guji exp`／`guji bench` 在改名版 cv（v0.9.16 起、cv dev #2033 起）上把 `eval: use_human_verdicts: false` 挂在旧键 `seed_admit:`，引擎忽略，**评测带着人裁在跑**（殿本 vol01 decide 1114 格有 1024 格走 admit:human）。v0.7.6–v0.7.11 配改名版 cv 跑出的 exp/bench 收尾类结果要复核。L0。
- PATCH（11-28，#1287）：`guji bench` cost 按书取（cost_of）；只在 dataset guards/ 登记护栏的 bench 也进 guard。

## [0.7.11] - 2026-11-28

- PATCH（11-28，GM4，册号位数统一后收单被挡）：`swap.chapter_of(book)` 不再写死三位，按册 yaml 的生效配置取章号（`volume_width`，迁移期间没改号的书仍写着 `chapter_width` 的照旧）；找不到册 yaml 时 `volNN` 老规矩三位、纯数字册名按名字位数。史記改号后（`17.char.json`）collect 找不到字表、20 册落 0 格的根因。另加 `swap.chapter_variants`。新测 `tests/test_swap.py::test_chapter_of_follows_book_yaml_width`。

- PATCH（CV0 11-28，CV2／CV4 审 bench 后）：`guji bench guard` 护栏没验到（指标没出数）或登记了金标却 skipped／no_gold 时按不过算、退出码 1；翻转类护栏不带对照时记 n/a，不再打印。`--publish --baseline` 同一 bench＋书只留最新一条基线（旧的自动取消）。

- 新命令 `guji bench list|fetch|run|ab|guard|show`（CV0 2026-11-28，Sheldon 定「每个 benchmark 统一接口、命令接进 guji-manager」；要求 cv 含 `eval/bench.py`）：任何书上测任何 bench 一条命令，按 bench 登记的 needs 自动备资源（测试集仓、书仓克隆、中心库还原册配置／组配置、只取金标涉及页的原图、main 产物包、整拉字形库），缺什么报 skipped 并说怎么补；结果统一落 `bench-results/<bench>/<书>/<时间>/`（result.json schema 1、items.jsonl、report.md）；`ab` 出 B 对 A 翻转清单；老评测器经 `guji bench run <id>` 照旧跑（`bench/legacy.py`）。`--publish` 把结果写进中心库新表 `bench_runs`（Sheldon 11-28 定建表、只有 --publish 才写；`bench/publish.py`，首次发布自建表，schema_d1.sql 同步加），`show --central` 看库里历次。文档 `doc/2-自动化流程/bench统一入口.md`，新测 `tests/test_bench_cli.py`。
- PATCH（11-28，GM2，执行方总管报北行 #18319）：`guji job submit` 交单前核册名（新模块 `jobs/book_check.py`）：按 ws_glob 在中心库 `workspaces`／`books` 表找到这部书，册名是现名放过；是册 yaml `aliases` 里的旧名、或按数值相等（`1`／`01`／`001`）就换成现名并提示；都不是就拒，列出同数字的册名（殿本交 `01` 提示 `vol01`）。连不上库只提示不挡；`--no-book-check` 跳过。执行方：准备脚本拉完库还 `ls books/<册>.yaml` 找不到，判配置错、不再当环境问题连领三次，失败原因带「册名写错或已改名」提示。起因：北行 bxgb 11-28 按册号位数统一改名为 1，CV2 仍按 bxgb 交（#18319）；CV4 交殿本 `01` 而殿本仍是 vol01（#18292）。
- PATCH（11-28，GM2，执行方报 #18346）：改册名漏了 R2 原图登记（`source/by-ws/<ws>/<册>.json` 只有旧名），取原图 404。`ops.rename_volume --apply` 末尾给新名补指针（指向旧名同一书同一册，旧的不删；`--no-r2` 不补）；新 `--r2-only --ws <工作区> --map 旧=新 … [--apply]` 给已改名的书补。`guji source pull` 找不到新名指针时按册 yaml `aliases` 用旧名指针取并提示。已给北行 1、幼學 1、脉经 1、朱楓林集 1–5 补登记。

- PATCH（11-28，CV3，bench 统一接口 P1）：评测套 `@read-3b` 改名 `@read-rare`（量的是旧生僻字候选 rare_*；「3b」11-26 起指形近字组分析 glyph_near，套名 `@near`），`@read-3b` 留作别名到 P2 收口。原生 bench 在 cv `eval/benches/read.py`（read-3a-advset、read-3a-damaged、read-3b-near、read-rare、read-rare-firstseen）。L0。

- DOC（11-28，GM4，bench 统一接口，CV0）：`doc/版本号规矩.md` 第三节 rc 测试一条的发版护栏命令写成 `guji bench guard`（取代 `guji eval guard`，旧命令留别名；`skipped`／`no_gold` 不算过）。L0。

- PATCH（11-28，GM3，CV3 vis_glyph）：`schema_d1.sql` events.level 虚拟列把 stream=vis_glyph 并入 'ai' 一档（原先 actor=user 的离线看图导入会落 human）。**线上 D1 的 level 列要另迁**（SQLite 不能改生成列表达式，需 drop 再 add，先问 sheldon）。下游取人裁都按 stream='events'、kind='confirm'、unit='cell' 过滤，不受 vis_glyph 影响。

## [0.7.10] - 2026-11-28

基于 v0.7.9，只带 #1272（dev 上的 bench MINOR 不在本版）。

- PATCH（11-28，GM2，修 #1255）：执行方跑批前的收尾改名护栏从没触发过——探针查 `core.step.STEPS`，可那是步模块导入前的空注册表，恒判「旧 cv」。改问 `decide_names.ADMIT_STEP_ACTIVE`（cv ≥0.9.14 有，更老的当 seed_admit）；探针本身报错时记一条 warn 不再静默。实测：殿本 vol01 配 v0.9.16 跑 #18302，铺底包有 seed_admit 205 页却没迁。L0。

## [0.7.9] - 2026-11-28

基于 v0.7.8，只带 #1271（dev 上的 MINOR 与 #1268–#1270 不在本版）。

- PATCH（11-28，GM2，执行方总管报北行 #18319）：`guji job submit` 交单前核册名（新模块 `jobs/book_check.py`）：按 ws_glob 在中心库 `workspaces`／`books` 表找到这部书，册名是现名放过；是册 yaml `aliases` 里的旧名、或按数值相等（`1`／`01`／`001`）就换成现名并提示；都不是就拒，列出同数字的册名（殿本交 `01` 提示 `vol01`）。连不上库只提示不挡；`--no-book-check` 跳过。执行方：准备脚本拉完库还 `ls books/<册>.yaml` 找不到，判配置错、不再当环境问题连领三次，失败原因带「册名写错或已改名」提示。起因：北行 bxgb 11-28 按册号位数统一改名为 1，CV2 仍按 bxgb 交（#18319）；CV4 交殿本 `01` 而殿本仍是 vol01（#18292）。
- PATCH（11-28，GM2，执行方报 #18346）：改册名漏了 R2 原图登记（`source/by-ws/<ws>/<册>.json` 只有旧名），取原图 404。`ops.rename_volume --apply` 末尾给新名补指针（指向旧名同一书同一册，旧的不删；`--no-r2` 不补）；新 `--r2-only --ws <工作区> --map 旧=新 … [--apply]` 给已改名的书补。`guji source pull` 找不到新名指针时按册 yaml `aliases` 用旧名指针取并提示。已给北行 1、幼學 1、脉经 1、朱楓林集 1–5 补登记。

## [0.7.8] - 2026-11-28
- PATCH（11-28，GM3 #1251，接 cv #2033／v0.9.16）：人裁／AI 裁定事件写端 `products_io.RULING_STEP` 切到 `char_decide`；读端两名永久并认，旧事件不改写。配 cv ≥ v0.9.16（改名版）；manager 自身读口 v0.7.6 起已两名并认。L0。

## [0.7.7] - 2026-11-28

PATCH：配置组层（配 cv #2064，cv 下一版带出）。**书在 book_defaults 写 `groups:` 之前，它的执行方要先升到本版**：老 manager 拉不到组配置，新 cv 会拒跑。本版对老 cv（0.7.x）照常可用，读不到组层时退回读书层。
- PATCH（11-28，GM2，配 cv 组层 #2064，CV0 提）：`guji job precheck` 表里加一列「配置组」（取 cv 合层里的「组 wyg@1」层，没引组显示 —）；组里禁写钉子，钉子来源照旧只来自基础配置／册 yaml／运行覆盖。L0。

- PATCH（11-28，GM4，接配置组层 cv #2064／manager #1260，L0）：`final_review` 读册 yaml 的 `params.char_decide|seed_admit.ruling_override_groups／ruling_*` 时先垫 cv `effective_defaults`（组∪书）再让册 yaml 盖过——键挪进组配置后不会读成空名单（一律不许越过参校本）；cv 没有这个读口或读不到时退回只看册 yaml。GM4 名下其余直读 yaml 处不用改：codepoints／pua_table_pin／src_w／cos_iou_min 组里禁写，仍只在书层；exp/config 读的是实验 yaml 不是书配置。

- PATCH（CV0 2026-11-28，配 cv #2064 组层）：配置组共享层 `group-<组>`。`is_shared_ws` 认 `group-` 前缀（普通 push／sync 拒写），新 `versioned_prefix`：`config/group/v<N>.yaml` 已发布不可改不可删；新命令 `guji config-group publish <组> --from <yaml> [--note]`（`ops/group_config.py`，升级脚本身份出新版 v<N>，禁写检查用 cv `check_group_layer`，cv 没有组层就拒绝出版）；`guji db pull／sync` 在书的 `book_defaults.yaml` 写了 `groups.config: <组>@<版>` 时把组拉成只读副本（`refresh_group_configs`），库里没有该组或没有那一版报错、不当成没组。`config/group/` 走 `scope.classify` 现有的 `config/ → files`。新测 `tests/test_group_config_shared.py`。
- PATCH（CV0 2026-11-28，GM2 审 #1258 的两条建议）：`pipeline_for` 改按 `inspect.signature` 判老 cv，不再吞 TypeError；`exp` 跑裸 `guji_default` 时各册版式不一致报错（要分开跑或写死 `guji_default@版式`）。

- PATCH（CV0 2026-11-28，配 cv #2055 三链合一）：新模块 `pipeline_ref`——`pipeline_for(book, pid)` 按册展开管线（裸 `guji_default` 要带册才知道版式；老 cv 不收 `book=` 时退回 `load_pipeline(pid)`），`norm_pipeline` 把旧链 id 归一成 `guji_default@<版式>`。`cache warm`／`cache push-patches`／`ops.cache_warm`／`exp` 改用 `pipeline_for`（GM2 审 #2055 时点出）；耗时统计入库与 `guji perf` 显示的 pipeline 归一。任务库缺省仍是 `keben_body_v2`（GM2：旧 cv 不认新 id，各书升新 cv 后再换）。
- PATCH（11-28，GM2，cv P3 跑批护栏，CV4 提）：执行方 `run_pipeline` 跑前查本机产物：cv 已是改名版（STEPS 有 char_decide）而本册只有 `seed_admit/`，先 `guji-cv decide migrate-name <册>` 原地改名换指纹再跑，免得收尾判缺失整册重算（出过 v0.1 的册等于违规重跑）；旧 cv 或已迁移不动。L0。

- PATCH（11-28，GM2）：借库同号放开——装的 cv 已含 #1989（`admit_instance` 遇借来同号先摘借来那份、本书例照本格图进；v0.9.13 起）时，回库选格／admit、consumers 回库重放与 glyphdb_admit 不再「同号一律不进」（#1209），按 cv 有没有 `_drop_borrowed_instance` 判；旧 cv 照旧跳过。#1212（取库旧图不认借来的同号）保留。

## [0.7.6] - 2026-11-28
- PATCH（11-28，GM2，cv P3 改名版读空复查收尾）：全仓复查拿 cv `ADMIT_STEP` 或字面 `seed_admit/` 拼定字产物路径的地方（改名版 cv 下老册会静默读空）：快审页 `review_pages/char_review.load` 写死 `seed_admit/` 改走 `decide_pages`；看板 `report/progress` 不再从 cv 取 ADMIT_STEP（缺页提示用 `products_io.active_step()`）；删 `render/reading_layout` 未用的 ADMIT_STEP／ADMIT_KIND 死常量；`tools/seg_check` 两个脚本两名并认；几处帮助文字改写两名。加护栏测试 `tests/test_decide_name_guard.py`：包里再出现这两种拼法就红。GM3 点的 vision／verdict_view／approx／reading_layout 读口 #1224、#1246 已修。L0。

- PATCH（11-28，GM2）：跟上 cv dev 两处改动，dev CI 复绿（只动测试；报告读 accuracy 见 #1242）——cv #2030 `Witness.quality` 改名 `accuracy`：三个搬来的测试改传 accuracy；cv #2032 借组库缺省跳过本书自己的例：glyphlib 借法测试显式传空 `self_ids`，另加一条缺省跳过的断言。

- PATCH（11-28，GM2，文渊阁组库 glyphlib-wyg，WYG 提）：`guji glyphlib build` 扩成多来源——`-w` 可多次，实例 id 各带来源前缀；`--with-auto`／`--auto-from <工作区>` 另收放行格回库例（证据带 backfill 与 verify），出库前再过一遍字体模板核验，`label_status` 保留 auto；`--per-char` 为多来源合计、人裁在前；`--diverse` 按 5a 底座向量挑互相不像的；`--suspect-ids 工作区:清单`（认 CV3 带 ws、instance 列的 tsv）、`--suspect-chars`、`--suspect-since` 标记疑点，`--drop-suspect` 剔除，库里留着疑点的拒推。来源书真源缺来源行（借库书首次回库后的汉书）时补一条最小来源行，并核对「选了多少、装进多少」，不一致拒出。单来源用法与输出不变。

- PATCH（11-28，GM2，cv P3 seed_admit→char_decide 两名并认，GM2 名下；读口用 `products_io`）：冻结比对 `ops/freeze.compare_products` 把快照里的 `seed_admit/` 路径映射到 `char_decide/`（`guji-cv decide migrate-name` 后不误报缺文件）；包导入降级检查 `snap/importer.downgraded_steps` 跨两名取新鲜数；`jobs/auto_pages.REPLAY_FROM`、`ruling_hits.FETCH_STEPS`、取包 `datastore/packs.fetch_products` 的 steps 过滤两名都认；`lib_text_check` 失效两名都打、整册钩子认两名；`cli_perf` 历史 perf 行 seed_admit 归「4 定字」，本机 cv 有 `steps.char_decide*` 时同样挂分段钩子；close-check 1a 在 char_decide 缺页而 seed_admit/ 还在时提示先跑 migrate-name。写端（事件 target.step、suggest 补丁键）仍写旧名，等 CV4 切换通知。L0。

- PATCH（11-28，GM4，cv P3 第一版：seed_admit／char_decide 两名并认读口，L0 不改行为）：新增 `products_io`（`decide_dir／decide_pages／layer／read_decide／exists_decide／RULING_STEP`…）；产物目录、页顶层键、manifest、`product_invalidate`（同时失效两名）、`STEPS` 取参、`reasons._load_layer` 等读口先新后旧，新旧目录并存以 `char_decide/` 为准；事件 `target.step` 读端两名并认（永久），写端经 `RULING_STEP`，现仍写旧名，cv 读口上线且各读端全认新名后再切。pending_reason 读产物与回退差异表留下一个 PR。GM2 的 close-check／perf／freeze 等另 PR。

- PATCH（11-28，GM4，接 CV3 第三步 `glyph_vis`，L0）：新事件种类 `vis_glyph`（`<feedback>/vis_glyph/*.jsonl`，单开目录，按图指纹缓存的看图结果；`target.unit=glyph_img`、`key=img_sha`）manager 侧不当人裁：`levels.event_level` 给 None（不算钉）、`u_stamp`（盖 u／`require_u`／推库闸 `lacks_u`）跳过、`source_rebase.GATE_EXEMPT_KINDS` 加入（换图源闸不管）。`datastore/scope.classify` 把 `feedback/vis_glyph/*.jsonl` 归进 events 表（随中心库同步）。

- PATCH（11-28，GM3，CV3 vis_glyph 缓存）：`datastore/scope.classify` 认 `feedback/vis_glyph/*.jsonl`（进 events 表，随中心库同步）；`feedback/lint` 体检加扫该目录。kind／levels／u／rev 闸豁免见 GM4 #1239。

- PATCH（11-28，GM4）：修 #1238 让 dev CI 红的两条：`launch/v01.py` 的 `chapter_of` 改走 `_cv` 门面；`launch` 归进步骤表第四步（feedback）。L0。

- MINOR（11-28，GM4）：新增 `guji launch prepare <册> --label <main 包> -w <工作区> …`＝原 `tools/开书/出v01.py` 搬进包（`guji_manager/launch/v01.py`，tools 里留薄壳）：判停→交接单→第五步产物→导出→book-text 本地加章→local_check，不推任何东西；册已有 `_land/landed.json` 拒绝（非首发）。能进任务库 command 单并行。后续加 ship 段。L0。

- PATCH（CV0 11-28，GM2 问）：`datastore/schema_d1.sql` 对齐线上 guji-data-main——events 的 payload／target 改为由 raw 现算的虚拟列，加 u／level 虚拟列（与线上同式），pending_items 加 reason 虚拟列，补线上早已手加的 7 条索引与 voids 视图。线上不变（导入按 pragma_table_info 取列，本来就不写虚拟列）；只影响本机 SQLite（测试、备份还原），`settle_sync` 按 `e.u` 查在本机也能跑了。
- PATCH（11-28，待审清理）：去掉 `progress_volume.pending_rev`：`progress-sync` 不再读写它，`datastore/progress.py` 的 `VOLUME_FIELDS` 与 `schema_d1.sql` 删列；D1 上的 `DROP COLUMN` 在本版发布后执行。`cellvotes draft` 不再读整张单（`--sheet`）。

- PATCH（11-28，CV0）：待审原因：cv align_ref 产物的 `none_cols`（reference_profile 列级无参照，CV0 11-28，脉经第 2 册缺文小注）里的格算「参照缺是设计」（`ref_by_design`），不再判 seg_page_unaligned／seg_col_unaligned／ref_gap。
- PATCH（11-28，GM4，MJ 脉经 2 册提）：`online_lists.on_promote` 标 main 时，册从没上过站（无 `_land/landed.json`）就不自动起 `guji land --apply`，只打一行提示；首发由 `guji launch` 或人显式 land。要老行为设 `GUJI_AUTO_LAND_FIRST=1`。已上过站的册不变。L0。

- PATCH（11-28，GM2）：`_cv._FALLBACK` 登记 cv #2008（收尾改名兼容读口）在 `manager_api` 新导出的 12 个名字（ADMIT_STEPS、read_final、final_dir、invalidate_final 等），修 `tests/test_cv_surface.py` 对 cv dev 变红。只登记，不改行为。L0。

- PATCH（11-28，GM2，接 cv #2005，CV4 通报）：接 cv 第四步出口检查 `decide_gate`（挂 seed_admit 出口，只检测不判断）。新增 `ops/decide_gate_check`（按 fail 汇总 step_error／ref_shift／char_not_in_evidence／admit_blank_cell，flag 只计数）；`close-check` 加 **2e 第四步出口检查**：终校档有 fail 判未过，粗校档只报数（不挡 v0.1），gate 自己的页级指纹过期（上游重跑过）的页旧结果不计、单列页数，没有可用产物记 skip。只检测的步「没跑」（cv 升级后老册未补跑，status 多一行全 missing）不再算进 close-check 1a、看板过期数（`report/progress`）、部署检查过期表。补跑：先看 status 确认 seed_admit 新鲜，再 `guji pipeline <管线> <册> --from seed_admit`（只补跑 gate）；seed_admit 过期时这条会连它重算，出过 v0.1 的册别这样补。L0。

- PATCH（11-28，CV3 W1 第二期，L0：N01 判法逐对不变）：`review/reasons._near_pairs`（N01 形近护栏的手工形近对）改读 cv 形近字组登记表 `src=hand` 的对（cv `manager_api.near_registry_pairs`，open-guji-cv#2001）；cv 没有这个读口（旧版）就退回 `NEVER_MATCH_FAMILIES`。两者逐对相等（cv `tests/test_near_registry_readers.py`；本仓 `tests/from_cv/test_review_reasons.py` 新测两条）。`_cv._FALLBACK` 登记 `near_registry_pairs`。

- PATCH（11-28，GM2，接 #1209，CV3 提）：`glyphdb_admit` 人裁落库字块缓存缺图、改用库里同 id 旧图时，排除 `borrowed` 表里的 id（那是借来的别书刻例、图是别书那格）。与 #1209 的「同号不进」分开挡：cv #1989（本书优先、先摘借来那份再写）发版后放开同号时，这一处仍不会取到别书的图。

- PATCH（11-28，GM2，汉书文渊阁 01 首次回库查出）：借库的书与被借的书册号相同时（汉书 01 借史記 g30 人裁刻例，史記也有 01 册），实例 id `v2:<册>:页:列:格` 不带书、两书同号：回库照常进会把借来那例的字改成汉书的字、图仍是史記那格（贴错图），汉书这例又因 id 在 `borrowed` 表里导不出去（3,415 格撞 68 格）。现在 `glyph-db backfill` 选格时跳过同号格（摘要「与借来的刻例同号 N」）、`admit` 再挡一道；`glyphdb_admit` 的人裁与回库重放遇同号不取图、不进库（`ConsumeResult.borrowed_clash`）。另：新书第一次回库本书字形库没有 `meta.book_edition` 时，原先 `admit_instance` 在事件写完后才拒写、留下半截；现在写事件前按 `workspace.yaml` 的 `id` 只补 meta 一行（不用 `set-edition`，它会把借来的别书字形行一并改归本书）。`db sync` 末尾「人裁事件还没被消费者处理」不再把回库批次的 gold_add／crop_exclude／product_invalidate 报成漏（入库时已直接进库，这几处故意不走，route 了反倒会把整册 seed_admit 判过期）。

- PATCH（11-28，GM4，仅文档，L0）：清理 manager 文档里整张换单、rev、人裁事件、批号的旧说法。「人裁事件」统一改称「裁定事件」（总纲文件改名为 `doc/00-总览/待审条目-裁定事件-book-text格子.md`）；第四步 wiki／doc（待审条目上线〔原出单上线〕、收单、收单落票、反馈迭代-步骤、常见坑、1.0 发布／验收标准、命令速查等）按 `guji land`＋`guji collect`＋`guji pending-settle` 重写；整张换单时代的页移入 `doc/archive/`（换线上人审单、精校流程自动化方案、设计-待审单进KV、设计-待审条目化）并建索引；`doc/数据库/中心库.md`、`网站收件箱.md`、`wiki/数据库表一览.md` 按 11-28 线上 D1（32 张表＋4 视图）对齐；`doc/数据库/待审条目与裁定事件.md` 为现行基准页。

## [0.7.5] - 2026-11-28

- PATCH（11-28，网站会员身份提交，挑拣自 dev #1198／#1201／#1204，只带这三个 PR）：①网站票落裁定的 `payload.by` 区分会员与匿名：会员＝`member:<会员号>`（`voter.is_member_code` 按网站同算法验校验位，`is_member` 同时认会员号与旧 uid），匿名＝`anon:<voter 前 16 位>`；事件另带 `payload.voters={member,anon}`；level 仍 human、channel 仍 web_vote。②`feedback/landing_policy` 加 `rules` 策略（缺省仍 auto，行为不变）：身份（`Standing`＝等级＋负责的 ID，名册 `GUJI_MEMBER_ROSTER` JSON）、规则（`Rules`，可由 `GUJI_LANDING_RULES`／`rules:<文件>` 盖）、策略三步分开，`decide(cell, votes, book)`；editor 以上与负责人一票即落，匿名永远不直接落地。③负责范围写 ID（版本／作品／丛编，不加前缀），归属读 book-index（`BookIndexLineage`，`GUJI_BOOK_INDEX`）。

## [0.7.4] - 2026-11-28

基于 v0.7.3，只带 #1206、#1219（候选字线，CV3；dev 上另有 MINOR 待发，不在本版），外加跟 cv dev 的守卫修复（manager CI 检出 cv dev，cv #1998、#2001 让 4 条测试报红）。

- PATCH（11-28，CV3，候选字线，L0：缺省不变）：`guji land` 把 `guji audit cands` 的输出并进条目 doc——`land_enrich.load_cards` 读 `reports/<册>/<册>.cards.cands.json`，按裸格号把 `cands`（cands/1）并进 alt 卡里已有的格，`pending_fields` 原样带出，网站（kaiyuanguji-web #965）先读它；`keep_old_alt` 这次没现算 cands 就保留条目里原有的；新参数 `land --audit-cands`（缺省关）先跑 `guji audit cands`，失败只告警。没有 `cards.cands.json`、不带参数时行为不变（此前 audit cands 的输出没人读，cands 到不了 Worker／网站）。
- PATCH（11-28，CV3，候选字线，L0）：`review/cands_field.pick_fields` 返回键 `pick_src` 改名 `pick_from`，避开网站票里同名但意思不同的 `pick_src`（候选／相似字／机器字…）；没有别处调用。
- PATCH（11-28，CV3，仅测试与计时钩子名，L0）：`cli_perf.PERF_HOOKS` 里 `_symbol_ref_blank_pass` 改挂 `seed_admit_cell_state`；`tests/from_cv/test_code_deps_coverage.py` 删掉 seed_admit 已不缺的 9 条存量缺口和已不 import 的 `keben_counts` 登记；`_cv._FALLBACK` 补 `near_registry_pairs`（与 dev 上 #1220 的同名改动逐行一致）。

## [0.7.3] - 2026-11-28

基于 v0.7.2，只带 #1177（执行机热修；dev 上另有 MINOR 待发，不在本版）。

- PATCH（11-27，GM2，执行方总管报）：runner 自更新也走 `safe_checkout`——执行方 cv 检出的 `merge --ff-only origin/dev` 和退一步的 `checkout --detach origin/dev` 遇未跟踪文件冲突（worker-24、worker-7 被未跟踪 `config/groups/wu/rules.yaml` 挡住、反复退出），同 `Job.checkout`：只备份、移走报出的那几个到工作区外再试，日志记 `[safe_checkout]` 行。`safe_checkout` 新增通用 `run()`，认 merge 的报错说法；`checkout()` 行为不变。manager 自更新到 main 在先、不受影响，发版后卡住的机器重起即生效。L0。

## [0.7.2] - 2026-11-28

基于 v0.7.1，只带 #1211（dev 上另有 MINOR 待发，不在本版）。

- PATCH（11-28，CV0，册号位数统一，L0：只改迁移工具）：`ops/rename_volume` 补全数据目录：按册目录 `feedback/anchor_patches/<册>/` 跟着改名；`feedback/rulings/`、`config/groups/`、`review/batches/` 等其余 json／jsonl 里的格号换新名、内容里的产物 sha（`cells_sha`）按改写前后对照表换；`corpus/`（钉 sha）与 `feedback/lists/pending/`（归 renumber）仍只报不改。新增 `--repair <备份目录> --data-dir … [--apply]`：已用 ≤0.7.1 改过名的书按当时的 rename-log 与 shamap 补做（脉经第 1 册演练数据：只需搬 anchor_patches/01）。新测 2 条。

## [0.7.1] - 2026-11-27

- PATCH（11-27，GM2，跟 cv #1974 退役整张换单脚本）：`tools/开书/出v01.py` 不再子进程跑 cv `scripts/zhengli/republish.py from-pack`（含 cv #1974 的 cv 版本上这个文件已删，出 v0.1 会在导出那步失败）。导出改用 `land_text.export_meta`＋`export_cmd`（与 `guji land` 收尾同参数：char-cord、`--keys cv`、四庫拆页表），出到 `reports/<册>/_land/export/`；首发时 book-text dev 上还没有这一章，文本版本仍取本机检出、不带 `--prev-char`。末尾打印的推单命令由 `republish.py push` 改成 `guji land <册> … --export-char … --text-vdir …`（先计划、再 `--apply`）。只出 v0.1 的工具与 wiki/doc 第二步那几处文案改，不动 land／online_lists／swap 逻辑。
- PATCH（11-27，GM4，仅文档，L0）：第四步文档里的 cv `republish.py`／`proof_cycle.py`／`auto_cycle.py` 命令全部改为 `guji land`／`guji swap run`（cv #1974 已删这些脚本）。涉及 wiki/反馈迭代（步骤、换线上人审单、收单、换包落 book-text、1.x 册精校票处理、标 main 后收尾、全流程与覆盖优先级、精校流程自动化方案加历史标注）、wiki/新书启动、wiki/自动化流程、doc/4-反馈迭代、doc/参考/待审原因、doc/案例、doc/00-总览（环境与令牌、总纲）。notes 摘要接入已核：`land.py` 经 `land_enrich.load_dian`／`merge_cards` 按（册，u）挂（GM3 #1115），republish 路径作废。
- PATCH（11-28，CV3，候选字线，L0：新增命令与模块，不改已有路径）：①新命令 `guji audit cands <册>`：给已发册的待审卡现算候选列表 `cands/1`（不重跑整册）——卡上 3a 候选＋r5 向量对全字表的 3c 候选（异体族展开）当池，前后文取本页 `glyph_match`／`context_decision` 产物，填空模型重排（与 cv 产线新步骤 `glyph_candidate`／`context_rank` 同一份算法），挂成卡上 `cands`，`--cards` 可接 `audit alt` 的输出。新增 `review/cands_attach.py`，`_cv` 登记 `glyph_candidate_mod`／`context_rank_mod`／`ctx_fill_mod`（要 cv 含这三个名字的版本）。②`cands_field`：带校准 `p`（第三步收尾 `p_src` 非空，现在只有殿本宫官）的字排在整理本字之后、按 p，`p` 原样抄；收尾 `p_map` 有就原样抄进 `cands.p_map`（不当 `p_other`，`p_other` 仍 null）。口径与第三步重构线对过（见 ai-team domain/CV/经验.md）。新增 `tests/test_cands_attach.py`。
- PATCH（11-27，CV3，候选字线，L0：只新增模块、卡上没有 `cands` 时行为不变）：新增 `review/cands_field`——待审格候选列表 `cands/1`：每格一份，字带各来源原始分（`a` 库相似度、`c` 图像余弦、`b` 形近组方法分、`ctx` 填空 logp、`ref` 参校字）、异体族键，卡片按钮就是前几个；`build_cands(final, rank, ref)` 由 cv 收尾 `glyph_analyzer` 与 `context_rank` 的格记录出表，`pick_fields()` 出人点选时要记的 `pick_src`／`pick_rank`／`pick_shown`。`proof_fields.pending_fields` 卡上有 `cands` 就原样带进待审单（旧字段 ref／lib_top／alt 照出，网站先读 `cands`）。规格 Claude Doc「候选字线：待审格格式、3c／4b 接口与 benchmark」。新增 `tests/test_cands_field.py`。
- PATCH（11-27，CV0，册号位数统一）：`review/pending_items.items_path`／`sheet_path` 按数值认册号——字面路径不在时找同目录数值相同的那份（改号后旧单 rev `001-r3` 仍指向 `1.items.jsonl`）；字面在的照旧，行为不变。

## [0.7.0] - 2026-11-27

- PATCH（11-27，待审清理计划 2.7）：后台看板待审数改由条目现算：`progress-sync` 把每册 `pending_review` 写成 `pending_current` 的 open 条目数、`pending_at` 写成最后一次条目变更时间，`pending_rev` 写空；不再比线上单 rev、不再调 cv `progress_report.py`。册号 `01`／`001` 视为同一册。新增 `--pending-only`；执行方开了 `GUJI_PENDING_SETTLE_S` 的，待审条目对账后顺手跑它。

- MINOR（11-27，清理计划 2.3／2.4，**写入口行为变：`--reviewer` 现为必填**）：裁定事件（`confirm`＋`unit=cell`）新写入口必填顶层册和来源三字段。①`review/event_write.write_events`：解析不出册时（章号前缀 `01:11:6:10`）取格号第一段写进 `target.book/page/col/slot`，取不到拒写；`payload.level／by／channel` 兜底补 `human／reviewer／console`，调用方传了的优先，`by` 取不到或取值越界拒写（400）。②各写入口：网站票落裁定 `human／投票人／web_vote`；意见采纳补 `by／channel=opinion`；**`review-pages char ingest` 与 `pair-events --apply` 现在必须带 `--reviewer <账号>`（各书线脚本会撞到，原来可以不带）**。③`datastore/scope._event_book`：`events.book` 拆列同规则兜底（Worker `eventColumns` 同改，guji-workspace-data#49）。「AI 判字、人点按钮确认」仍算 human，`levels.py` 口径不动。
- MINOR（11-27，待审清理计划 2.2，新命令）：`guji pending-settle`——待审条目对账。格已落定（同册同 u 有 `levels.settles_cell` 够格的裁定事件）而条目还 open 的，追加 resolved 版本并记 `event` id；按 `(书, 册, u)` 配，不会跨册误配；**复审格（`doc.recheck`）要裁定晚于复审开出才关**；撤下／已关／已裁的不碰；缺省只算不写，`--apply` 写、`--sync` 推回中心库、`--roots` 扫一个目录下各工作区。执行方定时：`GUJI_PENDING_SETTLE_S`（秒，缺省 0＝不跑，只在一台机器上开）。库里 open 数与网站（Worker 读时现算）一致；唯一的差是复审格——网站现在连复审格有旧裁定的也藏掉（11-27 约 128 格），按设计应显示到有更晚的裁定。新增 `review/settle_sync.py`、`cli_settle.py`、`tests/test_settle_sync.py`。L0（只新增命令，不改已有路径）。

- MINOR（11-27，GM4，待审清理计划 1.7，**改出单行为**）：出单入口从 cv 的整张换单脚本迁到 `guji land`。①`online_lists`（标 main 后 `post_promote` 钩子）：不再子进程跑 cv `republish.py issue`／`proof_cycle.py status`，改成「★main 包与 `_land/landed.json` 记的包不同 → 取 main 包 → `guji land <册> --apply`」（land 自己推库、只发有变的册）；去掉「旧单已有票就不自动换」「线上单没存 rev 包也照换」两套 rev 判断，`--audit` 改比 landed 包；book-text 默认不动，`GUJI_AUTO_LAND_TEXT=1` 才加 `--book-text --text-apply`；不再要求 cv 仓。②`guji swap run`：不再调 cv `auto_cycle.py`，每批每册取 main 包后一次 `guji land <这批> --apply`（带 `--book-text` 时 `--text-apply`，`--no-text-apply` 关），册结论 verified／fresh／publish-mismatch／blocked／land-failed；`--ack-unlanded-votes`、`--land-votes`、`--hand-cells`、`--no-single-sync`、`--publish-batch` 保留但不起作用（打印提示）；删 `parse_cycle_log`、`expected_rev`、`wait_live_rev`、`apply_hand_cells`、`_cv_supports_defer_sync`。③`guji swap doctor`：不再要 cv `auto_cycle.py`、不再查各册引擎 worktree，只认 cv 检出里有 `open_guji_cv` 包。cv 侧 `republish.py`／`proof_cycle.py`／`auto_cycle.py` 已标 DEPRECATED（open-guji-cv#1963），本 PR 合入、cv 保留一个版本后可删。

- PATCH（11-27，CV0，册号位数统一第二步）：新工具 `python -m guji_manager.ops.renumber`：一部书的册号改位数（book-text cv 版本的章文件按前缀通配改名、`fig/<章>/`、`index.json` 的 `file` 与全部 `*_file`；数据目录 `feedback/lists/**/<书>/<章>.*` 改名；基础配置 `volume_width` 改、`chapter_width` 删）。缺省只出清单，`--apply` 写回滚清单，`--rollback` 还原；新旧并存算冲突整书不动；已发待审单 rev 不改写。不改任何已有代码路径，L0。脉经 dry-run：5 个改名、2 处编辑、无冲突。

- PATCH（11-27，CV0，册号位数统一第一步）：用户 11-27 定册号位数按全书册数（1–9 册 1 位、10–99 两位、100 起三位），迁移前后 1、01、001 并存，比对册号处改按数值认：`ops/exit_check.find_chapter`（字面没对上再按数值／`n`）、`pending_stats` 非正文页表（`_nonbody_for`，先字面再数值）、`review/vis_review` 取单（`_by_number`）。原来对得上的照旧先认字面，行为不变；`swap.chapter_of` 暂不动，随迁移工具一起改。L0，不碰 cv 指纹。方案：https://claude.ai/artifact/GFATExpvckttdKaHSHRuTz
- PATCH（11-27）：放行格回库事件（`ops/lib_backfill.admit`）的 OCR 通道从 `payload.channel` 改叫 `payload.ocr_channel`，给裁定事件来源 `channel` 腾位置，并写 `level=machine／by=lib_backfill／channel=script`（仍不算钉）；`feedback/consumers._admit_backfills` 重放先读 `ocr_channel`、没有再读老事件的 `channel`，库内证据格式不变。

## [0.6.50] - 2026-11-27

- 发版说明：护栏 `guji eval guard` 云端会话没有书的字形库，**未验证**，已请有真工作区的书线补跑。

- PATCH（11-27，GM4，SJ 报）：点校 AI 摘要对位 `dian_trace.load_notes`／`find_note` 按（册，u）建键并**归一册标签**（去 `vol` 前缀、前导 0：037／37、vol35／035 同册），老行没有 `book` 就用文件名 `<册>.jsonl`；`released_list` 每条加 `book`（u 是册内编号，跨册会撞号，页面合并多册时据此区分）。网站现算侧（Worker pending-live）已同步按（册，u）匹配，见 guji-workspace-data#45。
- PATCH（11-27，CV0）：`guji glyph-db rebind-audit --show-rows` 把非 keep 的行打到输出，任务库 command 单只留 6000 字输出尾巴、拿不到 TSV 时用（只读，行为不变）。

- PATCH（11-27，CV0 线程，清理计划 1.6／1.8／1.4；行为不变，只多 `machine` 一档与新函数）：「算落定」口径只在 `feedback/levels.py` 定义一处——新增 `settles_cell`（confirm＋格＋`SETTLED_VS`＋算钉）、`SETTLED_VS`、`provenance()`（裁定事件来源三字段 `payload.level／by／channel` 的统一取法，校验取值）；`payload.level=machine` 明确不算钉；`web_votes.HUMAN_VS` 改引用 `SETTLED_VS`、`latest_human` 改调 `settles_cell`。`tests/test_event_levels.py` 加四处一致性矩阵（manager／cv／中心库 `events.level` 表达式／Worker `HUMAN_VS`），登记 3 类已知分歧。新文档 `doc/4-反馈迭代/裁定事件写入点清单-2026-11-27.md`（各写入点现不写三字段，只列不改）、`按u配事件审计-2026-11-27.md`（只按 u 配的地方，只列不修）。

- PATCH（11-27，GM3，SJ 报）：`write_notes.py` 状态 released 必须带 `--release-batch`（放行事件批名），摘要文字写「已放行」而状态不是 released 也拦；模板与 wiki 加「放行事件没进库不写已放行」。

- PATCH（11-27，GM3，sheldon 反馈）：AI 判字摘要给用户看的字样一律白话——`dian_trace` 加 `plain_zh`／`jargon_hits`，`dian.why` 不再产出「L2 已(mid)」改「浅层文意判『已』（把握中等）」，`ai` 块 s／d／log 兜底换白话；`tools/dianjiao/write_notes.py` 写入前换、剩内部词报错；新增统一提示词模板 `tools/dianjiao/prompt_ai_analysis.md`（禁内部代号英文、禁自相矛盾、不套别组提醒）。

- PATCH（11-27，GM3，QTW 提）：新增 `tools/dianjiao/carve_pairs.py` 与 `carve_pairs/全唐文.tsv`——各书「按刻形记」的字对不走 AI 放行（按对拦，各书可挂自己的表）。

- PATCH（11-27，GM3，文档）：wiki「AI分析两层做法与待审格摘要」第三节放行标准改为「两次独立判断一致且都高置信即放行」（Sheldon 11-27 晚定，高置信 56/56 对），取代 11-26 易混字组阈值。

- PATCH（11-27，GM2，CV0 采纳执行方建议）：执行方切 cv（`Job.checkout`，eval／command 单）遇「未跟踪文件会被新版本跟踪」时自动让路：只处理 checkout 报出的那几个文件，先带时间戳备份到工作区外（缺省 `~/.guji-jobs/checkout-bak/<UTC 时间>-<pid>/<仓名>/`，`GUJI_CHECKOUT_BAK` 可改），再移走、重切，备份路径进单子事件和 run.log；不整仓 clean，清单里有仓外／已跟踪／不存在的路径就一个都不动、照原错失败。新模块 `guji_manager.jobs.safe_checkout`（也可 `python -m` 用）。准备脚本 rerun_prep.sh 同一规则在 cv 仓。

## [0.6.49] - 2026-11-27

- PATCH（11-27，GM4）：`guji collect --batch` 在「没票、`--no-ai`、批次事件全是只给 u 锚的」时不再算全书绑定表（`current_human`，QTW 004 要 30 多分钟，一格也用不上）。

- PATCH（11-27，GM4）：`guji collect --batch` 对「只给 u 锚、page/col/slot 空」的人裁事件（全唐文寇/𡨥 213、市 98）改按 u 直接在 book-text `*.char.json` 里查格落字（同 u 取批次内最新，查不到或多于一格不落并列出，不用产物核格框）；之前这类事件绑定表判 unanchored 落不进去。新增 `collect.batch_u_cells`。

## [0.6.48] - 2026-11-27

- 发版缘由：网站会员号迁移（voter 36 位 uid → 8 位会员号，旧票带 voter_prev），manager 要先认 voter_prev 网站才能真跑迁移。
- PATCH（CV0 11-27，网站会员号迁移）：网站把会员 voter 从 36 位 uid 换成 8 位会员号，迁移过的票带 `voter_prev`＝原 uid；新增 `voter.voter_ident`（有 `voter_prev` 按它认），同格同人去重、人裁事件「意见来源」、u 回填配票都改用它，迁移前后同一会员的票认成同一人，旧键清掉前不会算两票。
- PATCH（11-27，GM2，汉书 WYG 报）：`cos-check`／close-check 第 15 项抽页时另算摆位分（两边墨迹各落在对方膨胀一格内的比例取小，≥0.95，不放宽），墨迹 IoU 线可由书配置 `cos_iou_min`（或 `--iou-min`）放宽，缺省仍 0.9。汉书小注密的页 1600 宽 IoU 0.88–0.90 是笔画偏粗、摆位 ≥0.986，不是错位。
- PATCH（11-27，CV2）：review-pages `cut_check` 1.4.0：折线卡（项带 `poly`）加「这条线不对」按钮，不拖线也能标错，记 `label=bad`、`bad:["poly"]`；Sheldon 审史記折线页时反映 1.3.0 折线卡只有「看不出」、没法点错。旧项不受影响。

## [0.6.47] - 2026-11-27

- 发版缘由：清退 files——feedback/lists 下 tsv／json 小清单按块进 `file_chunks`（#1130），带上 #1134 与 wiki 更新（#1133–#1140）。PATCH。
- PATCH（11-27，GM2，WYG 请求；用户 11-26 定上 COS 必须是压缩版、压缩是流程一步）：新增 `guji start source cos-tier <书id> <册>`——读页表＋旁车，每张源图出 1-bit 无损 WebP（宽＝`--width`＞书配置 `src_w`＞缺省：文淵閣 1600、其他 3840），过闸（VP8L、只有 0/255、尺寸对）才传 COS `srcbw`，传完记只增不改的账 `r<NNN>.cos.v<K>.json`（实际宽度、对象 md5、每页 `bim:cos`）；`--adopt` 给网站仓脚本已传的册补账。新增 `guji start source cos-check`（账、对象数、线上抽查、墨迹 IoU≥0.9），并进 close-check 第 15 项（两档都计；没有页表指针的册 skip）。代码 `datastore/cos_tier.py`，原网站仓 `ops/iiif/src_bw_tier.py` 等三支脚本的逻辑搬进来。
- PATCH（11-27，GM4，清退 files）：`feedback/lists/` 下的 `.tsv`／`.json` 小清单（stale_verdicts.tsv、known-errors.tsv、opinions 老的 text_versions.json）按块进 `file_chunks`，往返逐字节同，不再占 files；本机文件照旧，cv 读法不变。

## [0.6.46] - 2026-11-27

- 发版缘由：`guji land --text` 刷新导出参数错误（MJ 11-27 报，非殿本都会碰到）。

- PATCH（11-27，GM2，MJ 报）：`guji land --text` 刷新导出改调本包 `output/guji_format_export`，参数同 cv `republish.py from-pack`（char-cord、`--keys cv`、book-text dev 现行 `--text-version`、`--meta`、`--prev-char`）。原拼 `guji export format <册> -w …` 在 cv 0.9.7 吃不到册后参数、非殿本无 meta 退出、也不出 char.json。

## [0.6.45] - 2026-11-27

- 发版缘由：补 0.6.44 漏收的一张 proofing 单，让 files 里 proofing 行清零。
- PATCH（11-27，GM4，清退 files）：`proofing/**.pending.json` 逐行进不了 `list_rows` 的（缩进多行、单行超限）一律进 `file_chunks`，不再按大小判（原先只收 ≥0.9 MB，北行古本、99k3i35yww 三张里漏了 633 KB 那张）。

## [0.6.44] - 2026-11-27

- 发版缘由：史記 11-26 回库贴错图的防再犯与补救（#1105）；带上清退 files 的 #1120、#1122、#1124（含新表 `file_chunks`，库与 Worker 已先上线）与 #1123。
- PATCH（11-27，CV3，史記回库贴错图 #1105）：`glyphdb_admit` 本机没有该页现行切分产物时不再按事件原键取字块缓存（缓存是现行切分、事件键是裁决当时的，换过切分的页取到邻格）：`_bindings_lookup` 返回 None，默认不取图不进库、计 `res.no_products`，`GUJI_ADMIT_NO_PRODUCTS_OK=1` 放行旧行为。新增 `guji glyph-db rebind-audit`：窗口内人裁回库例按 cv `book_bindings` 分 keep／rebind／withdraw（默认只读出 TSV；`--apply` 缺省只执行 withdraw，rebind 须 `--include-rebind`，须 `--confirmed-by` 与 `--undo-file`，`--undo` 回退）。
- PATCH（11-27，GM4，清退 files）：`feedback/candidates/*.jsonl` 与 `feedback/*.jsonl`（promote、抽样裁定等零散台账）逐行进 `list_rows`（dataset=candidates／feedback_misc）；非 jsonl（tsv、json）仍整文件。

- PATCH（GM3 11-27）：放行格也能在网页看 AI 分析——`dian_trace.released_list` 取 notes 里最后一轮 `status=released` 的格，出 `[{u, ai}]`；`dian_attach` 加第 4 个参数写出该文件，ai-team `pending_list.py --released` 并进待审单顶层 `released`。顺带修 `dian_for` 没把分析状态 `st` 带进 `ai` 块的缺口。
- PATCH（11-27，GM4，清退 files）：新表 `file_chunks`——超过 D1 单行上限的整张待审单（`proofing/<册>/<章>.pending.json`，目前北行古本两张）按 30 万字符切块进库，`source_files.tbl='file_chunks'`，还原直接拼块；不再占 files。需先建表（guji-workspace-data 迁移 2026-11-27-file-chunks.sql）、部署 Worker，再发版。
- PATCH（11-27，CV0，参校本 D 块）：人审原因 `_ref_by_design` 认册配置 `reference_profile` 声明 none 的页（align_ref `ref_kind: none`／备注「本页无参照（配置）」）——这些页没有对位字是设计，不再判 S01 seg_page_unaligned／S02／R02 ref_gap，落字形类；声明 text 的页不变。
- PATCH（11-27，GM4，清退 files）：意见池 `text_versions.json` 改存 `text_versions.jsonl`（一行紧凑 json，进 `list_rows`）；读时老名字仍认，写时换新名。

## [0.6.43] - 2026-11-26

- 发版缘由：AI 分析摘要进新表 ai_notes（#1103），待审单带 ai 对象；notes 按 册+u 挂。

- PATCH（CV0 11-27，网站 #924 会员票）：登录会员的 voter 是 36 位成员 uid（UUIDv7），开头是毫秒时间戳，前 6 位同一阵注册的会员会撞；新增 `guji_manager/voter.py` 的 `voter_tag`：UUID 形取去连字符后的后 16 位随机段，匿名 16 位原样。意见 id 尾巴、刷票同源、去重、人裁事件「意见来源」、u 回填配票都改用它；隐藏单对公开短标识也认。匿名票的 id 与事件文字不变。网站公开 `who` 要用同一规则（`voter_tag(voter)[:6]`）。
- PATCH（11-27，CV1，QTW 报误报）：`seg pins-stale` 对有 geom 的钉子，几何字段变了时改按钉子框在新旧列图间的实际最大位移判（用 cv ColumnMapper 换算，cv ≥ v0.9.6），≤3px 记 ok（同 cv 换算送人核门槛），stale 说明里带位移。全唐文 ms4→ms5（outer_bar 开→关）4 列误报（032:69:1、046:87:1、053:76:8、060:3:3）属此类。旧 cv 退回只比字段。

- PATCH（GM3 11-27，新表 ai_notes，同 pending_items 先例按 PATCH）：AI 分析摘要（`feedback/notes/<册>.jsonl`，浅层、深搜、放行与不确定都写）逐行进中心库新表 `ai_notes`（原归 `files`），模式同 `pending_items`／`list_rows`：book 取行里的册、u／batch／char／conf／st（trace 最后一轮 status）等是由 raw 现算的虚拟列（schema 与 CV0 迁移一致），索引 `ai_notes_u`；非 json 行的文件退回 files。**D1 要先建表（schema_d1.sql 的 ai_notes），再升 manager。** notes 行加顶层 `st`（released／pending／unsure）；摘要三层：一句话 `s`（≤40 字）、详情 `why`（≤300 字）、检索记录 `log`（[{src,r,t}]，检索过的都写，含查无）；`summarize_trace` 出 `ai` 对象，待审单卡 `ai` 字段（网站折叠显示）；`write_notes.py` 新列（一句话、详情、检索）。
- PATCH（CV2 2026-11-26）：`review-pages ab-items`：切分 A/B（两份 row_segment 产物）只收切法变了的列，出 col_check items——框＝新切法、红线＝旧切法被换掉的线；`--flag boundary_net` 只收判官改过的列。原是 ai-team 一次性脚本（字间判官 72 列审查页）。

## [0.6.42] - 2026-11-27

- 发版缘由：身份账切回旧切分的页入账 id 撞旧行、推库被拦（全唐文 031–060 首发卡住）。PATCH（CV0 11-27）：`Ledger.append` 撞号自动加 `-r<n>`；`uid sync` 推库前把本地已写出的重复 id 改名再推；新增 `guji uid dedup-ids <册> [--write]`。从 main（v0.6.41）切出、只收这一个修复（dev 上未发版的含一个要先建 D1 表的 MINOR，不夹带）。

## [0.6.41] - 2026-11-27

- 发版缘由：整张待审单进 list_rows，清退 files。PATCH（11-27，GM4，清退 files）：整张待审单 `feedback/lists/proofing/<册>/<页>.pending.json` 改进 `list_rows`（dataset=proofing，一行一个 json 对象，逐字节还原）；单行超 1.8MB 的整份仍留 files（正文走 R2）。

## [0.6.40] - 2026-11-26

- 发版缘由：铺底后清人裁绑定缓存改按本单环境下 cv 解析的产物根／人裁根（#1095）——中心库工作区的绑定缓存在 `~/.guji-data/<分支>/<ws>/feedback/`，v0.6.39 按 `<工作区>/feedback` 清会扑空（史記 03 worker-46 疑案）。PATCH。

## [0.6.39] - 2026-11-26

- 发版缘由：执行方铺底清本册人裁绑定缓存与切分旧备份（#1088，11-26 史記 03 #17918 在 worker-46 上把 16 格没锚框的旧人裁落成 human）；cancel 收 blocked。均 PATCH。

- PATCH（11-26，GM2）：执行方铺底后清这一册的本机派生物——`feedback/bindings/<册>/`（人裁绑定缓存，只按切分 sha＋事件签名判新鲜、不含算法版本）、`products/<册>/<步>.bak-*` 与 `<步>/_prev`（绑定拿它们找旧框）；存包不再打进 `<步>.bak-*`。缘由：11-26 史記 03 #17918 在 worker-46 上把 16 格没锚框的旧人裁落成 human，别处复算是 unanchored（本机残留）。绑定缓存本就不进中心库（scope 不收），清本机即可。不动 cv 产物，L0。
- PATCH（11-26，GM2）：`guji_jobs cancel` 也收 blocked 的单（依赖没成功、等人处理），照常记事件和操作人；原先只收 queued／running，CV0 撤钉弃用 cv 60ec7603 的 6 张 blocked 单只能直接改库。L0。

## [0.6.38] - 2026-11-26

- 发版缘由：钉子护栏收尾——`seg pins-recheck` 无几何底老钉子批量重核补 geom、`pins-stale` 报「未生效」（#1085，CV1）；新待审原因 `manual_cells_remapped`（S05，读 row_segment 列旗出卡）与 wiki（#1086，GM2）。配 cv ≥ v0.9.6。均 PATCH。

- PATCH（11-26，GM2，配 cv v0.9.6 钉子护栏）：wiki 切分检查与优化补「标 main 前跑 pins-stale」「升级后跑一次 pins-backfill-geom」；新待审原因 `manual_cells_remapped`（S05，钉子换算待核，一定人审，ui=confirm，priority 9）。cv row_segment 列旗 `manual_cells_remapped`（钉子按 geom 换算、角点位移 >3px）的列：出卡（`review.cards`）与按包现算（`reasons.book_cells`）都把这一列的格捞回待审（放行了也算），挂 doubt `manual_cells_remapped`。网站按 `pending_reason` 显示，不用改。不动 cv 产物，L0。
- PATCH（11-26，CV1，CV0 批）：新命令 `seg pins-recheck <册…> [--write]`——没记几何底的老钉子在现行列图上逐条核（生效、在图内、不压墨、不跨两字、格外无墨、cell_shrink 同号字格；判据复用 cv seg_pins_check），全过补 geom，不过的列清单人核／重钉（退出 3）。`seg pins-stale` 另报「未生效」（钉子改了而该页 row_segment 没重跑，按格比，不比时间；GM2 提）。全唐文 053 实测 30 条：通过 15、不过 4（正是 outer_bar 错位的 76:4、76:5 等）、11 条本机没产物没核。不动 cv 产物，L0。

## [0.6.37] - 2026-11-26

- 发版缘由：钉状态流写入口 `guji pinstate`（#1082，配 cv #1930 的 pin_removed）。
- PATCH（GM4 11-26，待审与裁定整理）：新命令 `guji pinstate remove|expire|reactivate`（`pin_state.py`）：写 `feedback/pins/<册>.state.jsonl`（事件形状，payload 带 v／pin_id／book／reason／level／by／at／events），cv #1930 的 pin_removed 读它；`datastore/scope.py` 把这类文件归入 events 表（stream=pin_state）、随 db sync 进中心库（`voids` 视图并入）。

## [0.6.36] - 2026-11-26

- 发版缘由：拉取还原逐行文件时行号空洞＋超出 n_lines 但紧排 sha 对上就还原（#1079，殿本 vol01 卡住 ZM 推库）。PATCH。

- PATCH（11-26，GM2）：拉取还原逐行文件时，库里行号有空洞、末尾又超出 `n_lines`（导入删行不重排行号），但行数对上的，按行号紧排、sha 对上就用，不再报「库里有超出 n_lines 的行」（殿本 `instances/vol01.jsonl` 11-26 卡住 ZM 推库：空洞 8789／12708／12709，超出 14658–14660，紧排后与登记逐字节相同，库里数据没坏）。紧排对不上仍报错。L0。

## [0.6.35] - 2026-11-26

- 发版缘由：待审单给形近字组的组内全部字出选择按钮（#1075，配 cv #1921）；GM3 AI 分析摘要进待审单（#1072）；钉子几何底 geom（#1071）；layer_u 并账后重盖（#1073）。均 PATCH。

- PATCH（11-26，GM2，CV4 cv #1921 配套）：待审单给形近字组的组内全部字出选择按钮。卡上新增 `grp`（`{id, m:[字…]}`，读 Step7 `evidence.group.members`，`review/group_members.group_of`），`proof_fields` 写进 pending.json 新字段 `grp`；相似字 `alt` 把组员当近似字、并保证每个组员都在 alt 里（缺的补进去，`src=grp`，照旧按图排序，超 30 个从尾部丢非组员）；点校摘要把组员算作候选（判出的组员字当倾向字），仍在候选外的高／中把握字写成新字段 `dout`（网页当可选按钮、不预选；GM3 11-26 定候选外的字人审可直接选）；终审页 final_review 先读产物 members、没有再退回字组注册表，有 members 时每个组员都出按钮。旧产物没有 members：不出 `grp`、alt 与点校候选照旧。网站显示 `grp`／`dout` 由 Web 接，不接也能从 alt 点到组员。不动 cv 产物，L0。
- PATCH（GM3 11-26，AI 分析摘要进待审单）：点校旁路 notes 的查证摘要 `dian.why` 上限 200→400 字（`dian_trace.WHY_MAX`、`proof_fields.CTX_WHY_MAX`），notes 新增按（册，u）挂（`load_notes`／`find_note`／`dian_for` 加 `book`、`u`，`dian_attach` 读卡上的 `book`、`u`）；新脚本 `tools/dianjiao/write_notes.py`（TSV→notes，放行、未放行、判不了都写）。新规：无论浅层或深搜、确定或不确定，AI 分析（判为何字、理由、出处、置信）都要写进 notes 并随待审单出；裁定库 `why`（cv 限 60 字）只作一句话。网站显示 `ctx.why`／`dnote` 不变，只是可能更长（已知会 Web）。
- PATCH（11-26，CV1，CV0 批的钉子护栏第一步）：整列钉子写入时在 `input.column_basis` 另记几何底 `geom`（页宽、左右边线六项、矫正上下界、ruled，即 cv ColumnMapper 的全部入参；见 doc/参考/钉子上游底.md）；`seg pins-stale` 对有 geom 的钉子只比 geom。新命令 `seg pins-backfill-geom [册…] [--write]` 一次性给老钉子补 geom（只补现行列窗与当时 col_sha 一致的）。缘由：全唐文 031–060 outer_bar 把直线页变三段、列图挪了 10–32px，人钉坐标照旧套用切偏，pins-stale 不在管线里且比整条记录会误报。不动 cv 产物，L0。

## [0.6.34] - 2026-11-26

- 发版缘由：意见采纳写裁定事件（`opinions revise --write-events`，#1062／#1065）；db push 缺省不推字形库、全量扫描 --allow-delete 删得掉本地删掉的文件（#1061）。

- PATCH（CV0 11-26，配 GM4 意见采纳写事件 #1062）：意见采纳写的裁定事件改用现成的 `payload.no_glyph_lib`（审查卡「这张图不建库」的老标记，`glyphdb_admit` 与重建后重放都认：算已裁、不进库），不另造 `no_glyph`。原 `no_glyph` 没有任何消费者认，重建后重放还只认 `book_lib_sync gated` 记账，会把这类事件重放进库。
- PATCH（GM4 11-26，待审与裁定整理第 6 步）：`opinions revise --write-events`（缺省关）：真写 book-text 后对每个改字／新增格写 confirm 裁定事件（payload.level 明写：用户采纳 human／规则自动采纳 ai；锚直接带 u、bbox、cells_sha、有则 content_sha；B′ 新格 u 不在现行切分账里就只留文本不写事件；payload.no_glyph_lib 让字形库重放跳过；batch `opinion-<册>-<章>-<日期>` 不带「~」）。另修：revise 改 A／B 类格时 CELL_KEYS 漏了 `u`，会把 v0.6 char 格的 u 丢掉。

## [0.6.33] - 2026-11-26

- 发版缘由：`guji uid retire-into` 并账（#1059，ZM 殿本列末切矮格）。
- PATCH（11-26，CV0，ZM 殿本列末切矮格）：新命令 `guji uid retire-into <册> 旧u:新u … [--why …] [--write]` 并账——重切后旧 u 记了 gone、新格另发了号，看图确认是同一格时，把旧 u 改记为并入新 u（册级一行 page=0，不动各页上一份／当前一份）。换单对照表（账内 `u_table`、book-text `cell_table_by_u`）把并进去的旧格当同格／改号接到新格，人裁、标点、专名跟过去，不再报「在新包里没有对应格」。新包 char 要在并账后重新导出（`u_retired` 才带 into）。

## [0.6.32] - 2026-11-26

- 发版缘由：执行方 0 页记成功修复（#1056，11-26 全唐文 055 #17657 空跑存假包、#17802 因此全册上游缺失），要执行机尽快跟上；标 main 拦空跑包（#1058）；#1055 一并发。均 PATCH。

- PATCH（11-26，GM2，#1056）：任务库执行方——`--pages all` 而各步全是「0 页」判失败、不存包（原先记成功并把底包原样换名存包）；同会话跳过准备前先核本机原图 `data_full/<册>` 还在，没了就重新准备；各步第一条失败／阻塞页原文写进日志、任务结果 `first_failures` 并带进 job.error（全页失败时日志尾巴只剩最后一步的阻塞行）；被叫停的单 error 写明谁叫停（取最近 cancel 事件，如「QTW 要求停下」）。不动 cv 产物，L0。
- PATCH（11-26，GM2，#1058）：存包时本册产物与上次取的铺底包摘要一致（取包后一页没跑）就在 manifest 记 `unchanged_from`，`pack promote`／`push --main` 见到它拒标 main（给 `--why` 照标并记进指针）。缘由：执行方空跑 0 页仍存包，旧包换名后被标 main（11-26 全唐文 055、史記 11/28/31/34）。只拦新存的包，已有包不受影响。不动 cv 产物，L0。
- PATCH（11-26，ZM，#1055）：swap booktext：换过图源的书 fig.json 的框跟 cord 对齐（F-OV-13，殿本 vol19）。

## [0.6.31] - 2026-11-26

- 发版缘由：corpus 缺省号认运行覆盖（#1051，修 #1006 回归：执行机 rerun 单带 corpus 覆盖时语料校验读裸册 yaml）；待审清单 jsonl 逐行进 list_rows（#1052）。按用户「先升 PATCH」，cut_check 1.3.0（#1050）一并按 PATCH 发。

- PATCH（11-26，GM4，files 清退路线第 1 步，ai-team `domain/GM/GM4/files表清退路线-2026-11-26.md`）：`feedback/lists/{web,opinions,freeze,ledger,u_void}/…jsonl` 不再整文件进 `files`，改逐行进新表 `list_rows`（主键 (ws, src_path, src_line)；列 dataset、book、name，id、u 由 raw 现算）。清单里有不是 json 对象的行，整文件仍进 `files`（scan 报问题）。拉取、`db verify` 照旧逐字节还原／核对（verify 认 `source_files.tbl`）。`central_gc` 读冻结登记改为 files 与 list_rows 都读（迁移期两处都可能有）。线上要先建表、Worker `/v1/files` 要认新表（guji-workspace-data 另一 PR）；各机升级后全量推一次把已有文件挪过来。L0。

- PATCH（11-26，GM2）：`guji corpus verify／upload／fetch` 不写 `--version` 时，缺省号改读册的**生效配置**（合基础配置与运行覆盖 `GUJI_BOOK_OVERRIDE`），原先只读裸册 yaml（#1006 引入）——rerun_prep 换语料号走覆盖不改 yaml，「语料校验」便核成 yaml 里的旧号（11-26 #17727 殿本 vol03：覆盖 20、核成 19，报 CorpusDrift）。合不出生效配置才退回裸 yaml、再退回钉子账末行。不动 cv 产物，L0。
- MINOR（11-26，CV2）：review-pages `cut_check` 1.3.0：项可带 `poly`（图内像素折线），卡片上画可改的折线——拖点、点空白加点、双击删点，改过记 `label=fix` 并存 `poly`，`cutcheck-apply` 导出带 `poly`；用于 L3 折线金标人直接改线。旧项不受影响。
- PATCH（11-26，GM2）：`guji db status／sync／push` 不再把本机不存在的 `workspace.yaml` 当成「未推」改动（SJ 报：它是工作区仓里的身份文件，base 里有、本机缺时原先算成删除）；推送扫描时缺它直接说明「-w 指对了吗、先在工作区仓 git pull」，不再 FileNotFoundError。不动 cv 产物，L0。

- PATCH（11-26，GM2）：任务库 `reap` 修——在跑的单已被要求停下（cancel_requested）后执行会话失联、租约过期，原先退回排队、又被别的执行机领走白跑；现在记 **cancelled**（D1 与 PG 两种写法同改，事件「失联，已有人要求停下，记取消」）。11-26 全唐文 061–120 撤单后 #17696／#17701／#17704 又回到 queued 即此。另：`guji job submit／cancel／bump／retry` 没设 `GUJI_JOBS_WHO` 时提醒一句（否则署名记成主机名，云会话都是「vm」，事后查不出是谁）。不动 cv 产物，L0。

## [0.6.30] - 2026-11-26

- 发版缘由：待审条目逐行进 pending_items 表（#1045）。

- PATCH（11-26，GM4，待审与裁定整理方案第 4 步）：待审条目 `feedback/lists/pending/<书>/<章>.items.jsonl` 不再整文件进 `files`，改逐行进新表 `pending_items`（一行一个版本，主键 (ws, src_path, src_line)；列 item_id、ver、book、vol、cell、state、op、src、actor、at、why、recheck，u 由 raw 现算）；视图 `pending_current` 取每条最后一行。拉取按 `source_files.tbl` 逐行拼回，文件逐字节不变，工具不用改。`source_files` 对改归 pending_items 的文件指纹带表名，内容没变的文件推一次也会改归。线上要先建表（guji-workspace-data 迁移），各机升级后首推会把已有整文件行挪过来。L0。

## [0.6.29] - 2026-11-26

- 发版缘由：事件级别统一口径 feedback.levels（#1042）。
- PATCH（11-26，CV0）：事件级别统一口径（GM4 批量规则）。新模块 `feedback.levels`：`event_level`（先认 `payload.level`；无则 actor≠model 算 human，actor=model 按批次名 `~` 前缀查 9 个人授意批次，其余算 ai）、`counts_as_pin`（human 或 ai＝原 cv `counts_as_human` 的集合）、`counts_as_human`（只认 human）。字形库入库、已裁、对勘状态、近似字、插图、冻结计数、人裁冲突、u 迁移改用 `counts_as_pin`，行为不变；llm 在线准确率真值、rough_bench 标签改用严格的 `counts_as_human`，AI 钉不再当人裁真值。不经 `_cv`，钉 0.7.x 的执行机同口径。L0。

## [0.6.28] - 2026-11-26

- 发版缘由：换单开待审条目自动盖 u、uid items-u、check-u 报活条目没 u（#1039）。
- PATCH（11-26，CV0）：`guji pending reconcile／import` 换单开条目时按字格身份账自动盖 u（`u_stamp.u_map_lenient`，账里缺格的不挡、报一行）；史記第二轮复审 r2 换单开的 304 条、总目 9 条原先没 u。新命令 `guji uid items-u [册…] [--write]`：活条目没 u 的按账补（追加 op=u-fill 一版）。`guji uid check-u` 加报「活条目没 u」（只报，不计入退出码）。

- PATCH（11-26，CV2）：review-pages `cut_check` 1.2.0：`build --box N` 定卡片图高（px，缺省仍 220），一屏多放几格（Sheldon 看 L3 折线页 11-26 要卡片小些）。旧页、旧结果不变，L0。

## [0.6.27] - 2026-11-26

- 发版缘由：`db --only` 多路径（#1035）。
- PATCH（11-26，CV0）：`db pull/push/sync --only` 一个 `--only` 后可跟多个路径（原先 `--only A B C` 只认 A，B、C 落进位置参数被静默丢掉，全唐文救回人裁的 ~u 抄件因此漏推）；pull/push/sync/status/diff/migrate/init 收到多余位置参数直接报错。

## [0.6.26] - 2026-11-26

- 发版缘由：推库闸（#1031）与 u 收口先用 cv 绑定认格、u_void 撤销（#1032）；救回全唐文 56、史記 5 格误作废人裁。
- PATCH（11-26，CV0）：推库闸拦「册有字格身份账却没带 u」的新事件（格级人裁 `anchor.u`、按格裁定 `payload.u`；不经 manager 写的会绕过 append 前盖 u，史記「歲暫歸一」批 22 条）；`GUJI_DB_ALLOW_NO_U=1` 放行。新命令 `guji uid stamp <事件文件> [--write]`：按身份账给锚在同一份切分上的行就地补 u。`uid migrate-plan` 不再把 u_void 里记过作废的裁定、人裁抄回来。
- PATCH（11-26，CV0）：u 收口误作废了「整列平移」的人裁（cv 按锚框顺移绑对了格、字与 book-text 同；全唐文 56、史記 5 格，T3 核出）。`uid migrate-plan --close` 先用 cv 绑定认格（`book_bindings`→`usable`，valid／rebound 的现格号在账、字同或异体、u 没被占 → 认这格 u），认不上才走异体／列内近邻／作废；`--bind-products` 指现行 main 包产物，`--no-bind` 关。u_void 新记档 `kind=u_unvoid` 撤销同 id 之前的作废／转待审（`u_migrate.unvoid`：抄 `~u` 件带锚档、记撤销、撤下这些人裁转出的 recheck 条目）。

## [0.6.25] - 2026-11-26

- 发版缘由：只动文档，合 main 让 Wiki 同步（#1028）。`doc/参考/字格身份账.md` 按 v0.6.24 重写；Wiki「字格永久编号 u 与身份账」重写（加史記 18 截图、常见问题），全流程、换单、收单、投票页改讲 u。

- PATCH（11-25，CV0「字块随包存 R2」，用户 11-25 定；要 cv 带 `core.derived.PAGE_FETCHER`（cv #1899），旧 cv 不装、照旧现算）：新 `datastore/patch_packs.py`。一页 `char_patch` 打一个 tar 存 `derived/patch/<ws>/<册>/<页>.<链指纹>.<日>.tar`（链指纹＝cell_shrink 及全部上游这一页指纹的合哈希，切分变了才换键、只重打变了的页）；`guji cache push-patches`（执行机 rerun／ab 单存产物包后自动跑，`GUJI_PATCH_PUSH=0` 关，失败不挡单）；启动时注册取件器，识字、定字缓存缺页时整页取回、逐文件核 sha 与戳（`GUJI_PATCH_FETCH=0` 关）；`guji cache gc-patches` 每页留最新那天＋7 天内，缺省只列、`--apply` 才删。
- PATCH（11-26，GM2）：步内分段计时跟上 cv #1911（seed_admit 拆出 seed_admit_common／lanes／shapes，纯搬家）：`PERF_HOOKS` 加 `seed_admit_common._page_patch`，否则字块读取一段计不到（各处改经 `_C._page_patch` 调）。旧 cv 没这模块自动跳过。`tests/from_cv/test_code_deps_coverage` 的 NOT_IN_FP 死条目检查认 import 搬进 seed_admit helper 的（stroke_veto／wu_shape 等，新 cv 上 dev CI 原先红）。不动 cv 产物，L0。
- PATCH（11-26，GM2）：步内分段计时跟上 cv #1911（seed_admit 拆出 seed_admit_common／lanes／shapes，纯搬家）：`PERF_HOOKS` 加 `seed_admit_common._page_patch`，否则字块读取一段计不到（各处改经 `_C._page_patch` 调）。旧 cv 没这模块自动跳过。不动 cv 产物，L0。

## [0.6.24] - 2026-11-26

- 发版缘由：身份账有字旧格不配给空格（#1018，主线程 11-26 定）。
- PATCH（11-26，CV0）：身份账入账时有字旧格不配给空格（`uid.match` 第 0 条；`source.from_products` 把字块里没墨的格标 `c=""`，book-text 认领同口径）。只影响以后的 advance，已发出的 u 不改。史記 18 p2 旧「唐」u33 曾按框配给列首新切出的空格。

- PATCH（11-26，GM2）：`guji corpus verify／upload／fetch --vol` 不给 `--version` 时，总号缺省取**册 yaml 现钉的 `corpus:`**，yaml 没写才退回钉子账末行。钉子账只追加，末行可能是撤掉没用的号（W1 试跑后殿本、史記各册账末行 b35、yaml 已指回原号），原先会核／传错版本。COMPAT.md 记 0.6.22–0.6.23：cv 下限不因 W1 提高（原 #1006 想提到 0.9.2，用户 11-25 16:31 定已出 v0.1 的书不重跑、留在旧 patch 线，故撤）。不动 cv 产物，L0。

## [0.6.23] - 2026-11-26

- 发版缘由：char-cord 导出保 u 连续（#1015，史記 18 卡 local_check 丢 u33）。
- PATCH（11-26，CV0，W1 冻结期修复）：char-cord 导出保 u 连续——参考 book-text 现行同章 char（缺省自动找，`--prev-char` 指定、`--no-prev-char` 关），旧版格里有、本次没导出、作废表也没有的 u 补进 `u_retired`（gone，不复用），旧版作废的照抄；本次格里又出现旧作废 u 时警告。史記 18 卡 local_check：p2 列首新切出空格，身份账把旧「唐」u33 按框给了空格、导出丢格，u33 悬空。`uid.booktext` 加 `load_raw`。

## [0.6.22] - 2026-11-25

- PATCH（11-25，CV0，W1 冻结期修复）：`seg_pin.column_basis` 改读 `colview.merged_windows`——cv 切字五小步后 band／trim 在 2b／2c，原先只读 column_warp 的 `column_windows`，换到新 cv 后全部人工指定格钉子的 col_sha 都变、`basis_status` 误报 stale（全唐文切分 11-25 问）。拼回后 sha 与拆步前整份记录相同；column_warp 指纹变仍报 maybe。
- 发版缘由：swap R1 闸放过身份账已作废格的刻例（#1010，W1 重切后换单带 --glyph-db 不再被拦）。

- PATCH（11-25，CV0 u T1）：`guji swap book-text --glyph-db` 的 R1 闸不再把**身份账已作废格**（旧包 u 在新包 `u_retired` 里，gone／into）的刻例算 orphan，只计数（`retired`，写进 R1 说明）。重切删掉的格本来就是库 id 留原键、读时由 cv `bindings.rebind_library_shapes` 按裁决事件换现格，不该改键；原先 W1 重切后带 --glyph-db 换单会被 r1-stop 拦。没作废却不在新包的格照旧拦。
- PATCH（11-25，CV0）：耗时统计跟上新步骤。`guji perf top`（本机与 `--remote`）按 cv 四大步（版面／切字／识字／定字，取自管线骨架 `stages:`，闸归它挂的那一步）分组；`--remote` 先列任务阶段（prep／run／push／uid／recheck…，取自任务库 event），prep 再拆分段（执行方从准备脚本「== 准备耗时」解析，记进事件 `data.prep_parts`）。新 `guji perf spans <步> [--remote]` 看一步的分段排行。步内分段名单 `PERF_HOOKS` 补第三轮：row_segment（segment_column、U-Net 判官各方法、layout_for）、column_band（band_strip）、cell_shrink、rare_candidates（rare_for_batch、CNN 批量、笔画重排）、`RunContext.image`／`raw_page`，另按 STEPS 自动给每个有 `render` 的步套壳，冷缓存再生（`<Step类>.render`）单独可见并在 top／spans 里小计。跑测试时不再往正式任务库推耗时（11-18 起有 cv／manager 测试的合成步 t_step_a 等进了 D1）。不动 cv 产物与指纹，L0。
- 文档（11-25，GM4）：wiki「换线上人审单」加第零节现行口径——`guji pipeline … --text-id` 默认收尾并写回（#1004），出包不再单独换包／换单；裁定键放宽与 `u`、`ruling_anchor_loose`、收单自动、仍要手工的兜底。只改文档（L0）。

- PATCH（11-25，CV0）：跟上 cv 切字五小步（cv #1869／#1872）的产物布局。新 `guji_manager/colview.py`：`merged_windows` 把 2b `column_bands`、2c `column_ends` 拼回列窗口（列端分档批 `label-batch column-end` 原先读 `column_warp` 拿不到 trim 直接崩）；`read_gate`／`read_gate_raw` 出口闸先读 `cut_gate` 再退回 `column_gate`／`row_segment_gate`（border_cards、页型对账 table_cols、seg_causes、overlay 用）。页型对账的 `table_cols` 也认 `column_geometry:` 下的写法。测试：四条 from_cv 用例按新步列表改；`test_code_deps_coverage` 登记 cut_gate 借常量的两处 import（另两处由 cv #1882 补进 code_deps）。不动 cv 产物，L0。

## [0.6.21] - 2026-11-25

- 发版缘由：char 导出作废号 into 目标不在本章时降成 gone（#998，史記 01 换单被 book-text 拦）。

- PATCH（11-25，CV0 u T1）：char 导出时作废号 `into` 的目标 u 不在本次 char 里（身份账有、产物没出这格：空列、插图块占掉等）→ 降成 `{u, gone}`，char 对外不留悬空引用，号照样退役不复用；降了几条打到导出日志（报告 `u_retired_dangling`）。史記 01 8 条（如 01:12:4:1–8:1 空列）在 book-text bump_original 被拦，修后实测通过。按本地产物粗扫，殿本 vol01／14／20、史記 02／09／14／23／27／30／35／41 也会碰到，下次导出自动降级；book-text 现有 char 无悬空。L0。

## [0.6.20] - 2026-11-25

- 发版缘由：史記线上待审单换新卡点（#995）：导出器配老 cv 不崩、带 u 的 char 保持 v0.6、无 rev 包旧单照换；配 cv 史記线 v0.7.107。

- PATCH（11-25，CV0 u T1）：史記线上待审单换新三处卡点。① 导出器 `guji_manager.output.guji_format_export` 配老 cv（史記 0.7.103 patch 线，没有册 yaml `gaps:`）不再崩在最后写缺页文件那步（char／cord 已写完、u 都盖了）；cv 史記线 republish 改用本导出器后 char 带 u，book-text local_check 不再报标点／专名 u 对不上。② 标 main 自动重出（`online_lists.follow_main`）遇线上单没存 rev 包（手工出的旧单，史記 001–042）不再拒，按用户 11-25「线上单总是换最新的」照换，换完存 rev 包。③ `char_schema_for` 遇带 u 的 char 写 v0.6（republish 写待审首选字后以前降成 v0.1，book-text 升版拦）。④ 章号宽度：史記中心库基础配置补 `chapter_width: 3`（配置，不是代码；`chapter_of('12')` 现给 `012`）。L0。

## [0.6.19] - 2026-11-25

- 发版缘由：同包重标 main 记「已对过」（#991）；`guji uid check-u-report` 定时只报（#992）；uid 自检按册选 cv、--only 推库撞 Stale 重推（GM2 #990）。

- PATCH（11-25，CV0 u T1）：新命令 `guji uid check-u-report [--notify]`，在本机找得到的各工作区跑 `check-u`（先 `db pull --only` 拉人裁、补锚档、身份账、作废记档）；结果非 0 而且和上次不同，就通知 CV0 和该书项目（`GUJI_UID_CHECKU_TO`／`GUJI_UID_CHECKU_PROJECTS`）。只报，不改人裁。执行方空闲时按 `GUJI_UID_CHECKU_S` 定时跑，缺省 0＝不跑，只在一台机器上开。check-u 的补锚档两项不再算已记作废的抄件。L0。

- PATCH（11-25，CV0 u T1）：同一个包撤回又重标 main（殿本 9 册撤回 r15frame）时，账里已有这份切分，`uid sync` 判「unchanged」不写也不推。但 main 指针比账里最晚一行新，自检就一直报缺、一直交 uidsync 单。修法：标 main 钩子和 uidsync 单（`--reconfirm`）遇到已对过的包，再记一笔带时间的「已对过」并推。执行机开跑前的 uid 步不变。L0。

- PATCH（11-25，GM2）：uid 自检交单与推库两处修补（A30 看 uidsync 自检单失败后提出）：① `guji uid audit --submit` 交的 uidsync 单不再一律钉 cv main，按册依次取册 yaml 钉的 `cv_version` → 产出 main 包的那版（标签 `cv0.7.104-…` → `v0.7.104`）→ main（`--cv` 给了照旧一律用它）；全唐文 052／054 的 `page_kinds: table_cols`、042 的 `glyph_sim_qtw_v2` 只有 v0.7.104 与 dev 认，钉 main 必败（#17404、#17467、#17402、#17392）。② `db push|sync --only` 提交时撞整库版本守卫（`d1conn.Stale`，多机同推一个工作区）重读重推，最多 5 次（`GUJI_DB_STALE_TRIES`）；重读时范围内文件已被别人改照旧报 StaleBase，不覆盖（#17374 等）。③ 执行方准备段报 `BookConfigError` 不再算环境类（不再换会话空重试）。L0。

## [0.6.18] - 2026-11-25

- 发版缘由：~u 人裁抄件补锚档＋`guji uid anchor-fill`＋check-u 两项（#987）；跑完通知带 warn（#985）。

- PATCH（11-25，CV0 u T1）：u 存量迁移抄人裁 `~u` 件时，把原件的补锚档（`feedback/anchors/<册>.jsonl`）也抄一行给抄件。cv 按事件 id 查补锚档，抄件查不到框，老人裁判 unanchored、seed_admit 报 human_unbound（全唐文 vj1 004 册 2,036 格）。新函数 `u_migrate.copy_anchor_patches`。新命令 `guji uid anchor-fill [册…] [--write]`：原件有档的照抄；原件也无框无档的（锚点只有 `{source_rev, u}`）按身份账取 u 在现行切分里的格框（cv `_cells_versions`＋`_cell_index` 同口径）补一行 `source: backfill:u`。`guji uid check-u` 加两项：~u 抄件缺补锚档、~u 抄件无框无档（都应为 0）。11-25 全库存量已补推：原件有档照抄 全唐文 9,935／史記 8,629／北行 1,323／殿本 377；按 u 补框 殿本 5,310／脈經 1,500／史記 264／全唐文 190（殿本 vol28 两条 u 已作废补不了）。L0。

- PATCH（11-25，GM2）：跑完通知每条单带上 warn 提醒（重试成功前那次的失败原因、失联退回、不挡单的补入账失败等），成功的单也列（只 D1 任务库）。11-25 #17277 第 1 次失败、第 2 次成功，通知里看不到，提交人以为「失败没写原因」。L0。

## [0.6.17] - 2026-11-25

- 发版缘由：执行机部分副本上补身份账 push_failed（#983）。

- PATCH（11-25，CV0 u T1）：部分副本（`db pull --exclude`，执行机缺省排除 `feedback/lists/proofing/`）也能 `db push|sync --only`，只要范围和没拉的前缀不相交（相交、整体 push／sync 照旧拒）。执行机铺底后补身份账 `guji uid sync` 不再 push_failed（ZM／GM2 报 #17277 等 20 单）。L0。

## [0.6.16] - 2026-11-25

- 发版缘由：字格身份账入账兜底（#980）：执行机铺 main 底后入账、空闲执行方定时自检交 uidsync 单、main 指针记 manager 版本。

- PATCH（11-25，CV0 u T1）：字格身份账入账兜底，不再只靠标 main 那台机器（ZM 用旧 manager 给殿本 vol01–20 标 main 没入账）：新 `guji uid sync`（拉账 → main 包入账 → 推库；切分没变写一笔 page 0「已对过」记号）；执行机铺 main 底后先 sync（`uid` 步，失败不挡）；`guji uid audit [--submit]` 自检，空闲执行方每 4 小时跑（`GUJI_UID_AUDIT_S`，0 关），缺的交新任务类型 `uidsync`；标 main 指针记 `manager_version`，自检报出旧 manager 标的。账行记 `label`。L0。

## [0.6.15] - 2026-11-25

- 发版缘由：身份账行分得出谁写的（#974：`by`、钩子 `src: promote`）。

- PATCH（11-25，CV0 u T1）：身份账行加 `by`（`GUJI_ACTOR`，没有就机器名）；标 main 钩子写的行 `src: "promote"`（手跑／本机 pipeline 仍是 `advance`）。不进行 id，老行不变。L0。

## [0.6.14] - 2026-11-25

- 发版缘由：标 main 入账的机器不用另配 book-text（#970：本机没仓就从 GitHub raw 取这一章，带缓存）。

- PATCH（11-25，CV0 u T1）：`uid advance`／标 main 入账参考 book-text 时，本机没有 book-text 仓（没设 `GUJI_BOOK_TEXT`、缺省目录也没有）就从 GitHub raw（main 分支）只取这一章的 char＋cord，缓存在 `~/.cache/guji/book-text`（`GUJI_BOOK_TEXT_CACHE`），取不到网时用缓存；仍取不到才按 v0.6.13 报错／提示。标 main 的机器不用另配 book-text。L0。

## [0.6.13] - 2026-11-25

- 发版缘由：标 main 自动入账首次实测（史記 v0.2 42 册）全挂，修 #966：旧 cv 同口径自算 cells_sha、book-text 章号两位三位都找。

- PATCH（11-25，CV0 u T1）：标 main 自动入账不挑 cv 版本：`uid.source.page_cells_sha` 先用 cv 的（≥0.7.103），旧 cv 没有时按 `bindings.page_state` 同口径自算（史記 0.7.98 线 42 册首次实测全挂「cannot import page_cells_sha」）。`uid advance` 找 book-text 时章号两位、三位、不补零都试（史記册配置没写 chapter_width，给 `01`，book-text 是 `001.char.json`，原来静默不参考）；账是从 book-text 建的册找不到 book-text 时报错（`--no-book-text` 明说不参考才放行），本机 pipeline 与标 main 的钩子只打提示不挡。L0。

## [0.6.12] - 2026-11-25

- 发版缘由：字格 u 收尾补漏与读端（#959 migrate-plan 读原样事件、check-u 全库自检；#962 转待审条目同格合并带候选字、tidy-recheck；GM2 读端 #956–#958；GM4 land／audit alt #955 #961）。版本说明：这批先误合进 main 时仍标 0.6.11（main 5411bd2，与已发的 v0.6.11 tag 7f56a81 重号），改发 0.6.12。

- PATCH（11-25，CV0 u 收尾，QTW 反馈）：u 迁移转待审的条目同格并成一条（这格已有活条目就并进去，prior 同时留人裁字、票字），并带候选字 `alt`（现行字＋旧人裁字＋票字，去重、不收占位符）。新命令 `guji uid tidy-recheck <册> --items … [--write]` 就地整理已写出的（同格多条留最早一条、其余撤下写明并入谁，补候选）。
- PATCH（11-25，CV0 u 收尾补漏）：`guji uid migrate-plan` 改读原样事件：被 cv 页表 rev 闸挡掉的换图源前旧事件（cv 本就不采信、换算件另挂新格号），每格最新是它又没 u 的，`--close` 记档作废（此前漏了，GM2 核出殿本 8,180 格）。新命令 `guji uid check-u [册…]`：有账册每格最新人裁没 u、也没记作废／转待审的（GM2 口径：confirm、unit=cell、v∈HUMAN_VS、source 非 auto／llm／vision／knn_infer），应为 0，有则退出码 1。
- PATCH（11-25，GM2 u 读端）：第二步读 book-text 伴生层改按字格永久编号 u 对格（punct／entity v0.4 以 u 为准）。新模块 `formats/layer_u.py`；出单句 `sent_export`、收口锚点现算 `closeout/derive`（u 不在 char＝锚点失效，不回退格号）按 u 找格；收口写回 `closeout/writeback`、换包挪锚（`swap/booktext` 表挪锚后、□识出字／劈格／专名伸长／分段符跟标题）挪了格位 key 就把 u 跟到新格，免得 key 与 u 打架（F-OV-18）。顺手修：分段符跟标题后重排标点不再按已删的 `char_offset`（全 0 会把所有 before 排到 after 前）。char 没上 u 的册行为不变。L0。
- PATCH（11-25，GM4）：audit alt：没卡片的格按格图算、缺模型或书影源报错；land 给手加格补 alt（只补这一个键，#955）；卡片按裸格号对上（id 去册号）、新判没 alt 保留旧 alt、手加格不再只认来源前缀、每册收完清盘（#961）。
- PATCH（11-25，GM2）：点校工具按 u：write_go 裁定带 u、to_punct 写 v0.4（#956）；collect 按页绑格时键不是「页:列:格」（册启用 u）就整册绑，不把 u 当页号（#957）。

## [0.6.11] - 2026-11-25

- 发版缘由：字格 u 收尾（CV0 T1）：#951 标 main 给书已启用 u 的没账册首次入账；#952 中心库导入文件登记最后写（推一半重推补齐）、migrate-plan --close 缺条目文件写前报错。

- PATCH（11-25，CV0 u T1）：中心库导入把「文件登记」（`source_files`、整文件 blob 表）放到最后写（删也最后）。大批 `db push` 分段提交时中途断了（Stale 等），文件还没登记，下次 push 照旧认为有改动、差分补齐；原来文件先登记、事件只进一半，再推以为没改动（11-25 全唐文账实例，复现测试 `test_push_only_cut_midway_retries_cleanly`）。L0。
- PATCH（11-25，CV0 u T1）：`guji uid migrate-plan --close --write` 有人裁要转待审却没给条目文件时，在任何写入之前就报错（`u_migrate.check_close_inputs`），不再写了 ~u 抄件、作废记档才报。L0。

- PATCH（11-25，CV0 u T1）：标 main 自动入账（`uid/promote.py`）对**这部书已启用 u、本册还没账**的册（没 book-text 的册，如全唐文 031 起）按 main 包首次入账（读序发号）并推库；书是否启用看账目录里有没有任一册账（`uid.book_enabled`）。整部书没账的照旧不碰。L0。

## [0.6.10] - 2026-11-25

- PATCH（11-25，CV0 u 收尾）：`guji uid migrate-plan --close`：清单上的人裁按高置信异体、列内近邻唯一同字再救 u；其余裁定、没字或格已不在的人裁作废（不删原事件，记 `feedback/lists/u_void/<册>.jsonl`），字不同的人裁转待审条目（recheck），格号不在账的条目撤下；出 `收口.tsv`／`收口.json`。双写期收尾：`u_stamp.current_cell` 对有账册里没 u 的记录返回 None（`latest_human`、`rulings-hits` 不再按格号认），六个写入点改 `stamp_strict`（盖不上整批报错）。`_cv` 加 `variant_group`。
- PATCH（11-25，GM4）：中心库 events 的 payload、target 已改成由 raw 算的虚拟列（线上已迁；Worker 与 importer 不写，旧版 manager 不受影响），`doc/数据库/中心库.md` 同步。文档改动，L0。
## [0.6.9] - 2026-11-25

- 发版缘由：字格永久编号 u（CV0 T1／T2）全库推完，写入以 u 为准；标 main 时自动入账（执行机跟 main 才生效）。Wiki 已补改（原拟 0.7.0，用户 11-25 定「不要总是升级 minor，先升 patch」改发 0.6.9）。
- 版本号：原拟 0.7.0 改发 0.6.9（PATCH）；`scripts/check_release_tags.py` 登记作废的 0.7.0（main 上已有 rc/v0.7.0 合并提交，不打 tag）。
- T1 #940：`guji uid advance` 参考 book-text 已发的号（`uid/booktext.py`）：新号从 `max(账 u_max, char u_max, char 最大 u, char 作废号)` 之上发，绝不发 book-text 改字工具（char_edits、意见修订 B′）已用过的号；本页要发新号的格若与 book-text 里账上还没有的 u 框对得上（IoU≥0.5，或中心距近且同字），就认领那个 u，谱系记 `src: "book-text"`。book-text 按 `GUJI_BOOK_TEXT`＋册配置找，找不到照旧只看账；`--book-text <仓>` 指定、`--no-book-text` 关。L0。

- PATCH（11-25，CV0 u：book-text 全库 cord 已删 `cells[].id`，fa159dfb）：导出有身份账时 cord 不再写 CV 格 id；意见修订 B′ 在 char v0.6 上插新格发新 u（u_max＋1）、cord 新格不带 id、`$schema` 不再降成 v0.2。manager 别处读 cord 都按格位 `a`，不读 id。
- PATCH（11-25，CV0 u T2，Sheldon「不要双写太久了，激进一点」）：**写入以 u 为准**。manager 里 `from ._cv import EventLog／RulingLog` 改拿 `u_stamp` 的子类，append 前统一盖字格永久编号 u（人裁 `target.anchor.u`、裁定 `payload.u`）；册有字格身份账而写不出 u 的（账上没这一格、格号不全）整批报错，不再静默只写格号。没账的册不变。
- PATCH（11-25，CV0 u T2）：`guji uid migrate-plan` 存量迁移口径按全库实测补齐（#925 #929 #931 本 PR）：窗口按本书归一表比；人裁比字形或读作、先认锚里 cells_sha；没记窗口的裁定按字同／各版同格；`--write` 只追加（`~u` 抄件，ts、seq 不变）。殿本 99 册、全唐文 30 册、脈經、北行、史記 41 册已迁并推库。
- PATCH（11-24／25，CV0 u T2）：裁定、人裁、待审条目、网站票、book-text 导出挂 u（#921 #924）：`u_stamp`、待审条目按 u 认、`cellvotes` 按 u 认票、`rulings-hits` 按 u 跟现格、`guji uid table`、swap 按 u 出表、导出 char v0.6／norm v0.3。没账的册逐字节同。
- PATCH（11-25，CV0 u 推全库）：字格身份账改在**标 main 时**入账：新插件 `guji.post_promote` → `uid/promote.py`，有账的册标 main 后先 `db pull --only` 拉这册的账、取回该 main 包 `advance`、有新行就 `db push --only` 推回中心库（`GUJI_UID_ON_PROMOTE=0` 关、`GUJI_UID_AUTO_PUSH=0` 只入本机）。执行机（有 `GUJI_JOB_ID`）跑完不再在 `hooks.finished` 入账：执行机不推数据回库，入了也丢，还会弄脏下张单的 db pull。没账的册不变，L0。
- PATCH（11-25，CV0 u 试点）：`guji uid advance` 只在本页 seed_admit 是在现行字块上跑的（manifest 上游 `char_index` sha＝现行 `cell_shrink` sha）时才取字；只重切到 cell_shrink、没重跑识字时旧字按格号会整列错位，误导拆格时谁沿用 u（试点 vol28 p3「業」格）。这时只按框对照。L0。
- PATCH（11-25，CV0 u 试点）：`guji uid advance` 从产物取框改成与 book-text cord 同口径（`cell_shrink` 字框 `bbox_page` 优先，空格才用格四角外接框）。原先只用格框，与 book-text 建的账对照时 vol31 有 4,518 格 IoU 不够、靠中心距才配上；改后 32,611 格全按 IoU 对上。账里已有的行不受影响，L0。
- PATCH（11-24，CV0「字格永久编号 u」T1）：字格身份账 `guji_manager/uid/`＋命令 `guji uid advance|init|show|verify`：每册 `feedback/uid/<册>.jsonl`（只追加，进中心库 events 表 stream=uid），切字后按框 IoU→中心距→拆→并→字序列对照继承 u；`guji pipeline` 跑完、该册有账时自动入账；`cell_ref()` 对有账的册返回 u（查不到报 `UidMissing`，不回退格号），没账的册照旧恒等。格式见 `doc/参考/字格身份账.md`。没账的册行为不变，cv 产物不动，L0。
- PATCH（11-24，GM4 整理第四步数据库表）：中心库 `files.doc`、`anchors.doc` 与 `raw` 同内容，importer 不再写（files 写 NULL、anchors 写空串，因该列 NOT NULL 且 D1 删不掉列）；`central_gc._file_rows` 改从 `raw` 解析。配套 cv#1845、workspace-data#35。旧版 manager 照写不报错，只是库里多存一份。L0。
- MINOR：页型 `col_check` 1.2.0：items 可带 `compact: true`＋`show_w`，列图是压缩过的矮条时按原宽显示、一屏自动换行排多列（上下压缩看左右切线用；Sheldon 11-24）。
- MINOR：页型 `cut_check` 1.1.0：items 可带 `noline: true`，不画蓝色平均切线（折线已烧在图里时只留红折线；Sheldon 11-24）。
- MINOR：页型 `col_check` 1.1.0：items 可带 `screen`（分屏键），给了就按它分屏、保持输入顺序，一屏可混放不同页的列（每列标「册·页·列」）；不给照旧一页书一屏（Sheldon 11-23：全唐文这类分得清的书整列看、一屏多放几列）。
- PATCH：`ctx-ruling write`／`rulings-hits --rekey-vis` 对齐 cv #1837 写前校验：试跑就预检（版本 seed_admit 不认的逐条列出，退出码 2）；真写遇 cv 拒写不抛栈，打原因、提示登记 `ver_equiv.yaml`，退出码 2、一条不落。`_cv` 加 `ruling_validate`（旧 cv 没有则跳过预检）。

## [0.6.8] - 2026-11-24

- PATCH：`guji db pull|push|sync --only <路径>`（可多次；目录以 / 结尾）：只拉、只推、只合这些路径，范围外库里本机都不动；不扫整个数据目录、不整表读 source_files（Worker `prefix=`，旧 Worker 自动退回整表筛）、不碰字形库、不重建 glyph.db。新鲜度按路径记在状态文件 `only_revs`；不加 `--only` 行为不变（换包按条目对账，GM4 11-24）。

## [0.6.7] - 2026-11-24

- PATCH：新命令 `guji feedback human-conflicts --books … [--batches r1,r2]`：推库前查跨批次人裁冲突，同一现格（过绑定表）几批定成不同字的列出历次与生效字（生效字取 cv `human_chars`，口径同 seed_admit／collect）；绑不上现格的单列；有冲突退出码 3（SJ 11-21）。
- PATCH：新命令 `guji text ctx-ruling write`：按「格号＋字」写终审文意裁定（group O、ctx-m1），键按 seed_admit 5c 窗口（`key_windows`，有 `evidence.vis_ctx` 就用），越过整理本、取不到窗口逐行提示；收进 ZM 会话脚本 `write_ctx_ruling_by_cell.py`（ZM 11-21）。
- PATCH：`rulings-hits --fetch`：各册并行取产物包、只解 seed_admit／align_ref；`products pack fetch --steps` 同（整包仍要下载，省解包落盘）（ZM 11-21）。
- PATCH：`rulings-hits` 开了码位表的书、产物没有 `vis_ctx` 时，窗口里有码位目标字的格原因直接写「多半是码位归一」（QTW 11-21，全唐文 陜／戸／勲）；`--data-dir` 指定读码位表的数据目录。
- PATCH：中心库收 `feedback/rulings/ver_equiv.yaml`（裁定版本等价登记表，GM4 方案②、CV4 实现，cv 读）：原先 `feedback/rulings/` 下只收 `.jsonl`，这张表推库时会被静默跳过、各机拿不到。

## [0.6.6] - 2026-11-23

- **PATCH**（11-23，GM1，中心库第一步表精简）：`files` 里 kind=config 的 `.json` 不再解析进 `doc`（无读者；kind=list 等不变，`row_sha` 只由 raw 算，不触发重推）；`workcopy` 推库前的 corpus-pack／glyph-pack manifest 保护查询由 `LIKE … OR LIKE` 改成主键区间查询，不再扫整个 ws 的 files。生产库已把 config 的 doc 置空。L0。
- **PATCH**（11-23，Sheldon「写中心库不用我同意，可以改 manager 文档」）：文档里「写中心库、推库、传 R2 要用户点头／先报条数等点头」改为：推前 `db pull`＋`push --dry-run`，常规推库不用问用户（与 ai-team 项目管理指南 11-20 白名单一致）；删数据、批量撤除、换正式库、字形账本缩水等仍先停下问。只改文档（L0）。

- **PATCH**（11-23，GM4；格式瘦身 A＋B 读端补充，guji-format #33）：`revise.dump_like`（revise／revert 写盘共用）认 v0.3 punct／entity「每条一行」写法并原样写回，改一条只动一行；v0.1／v0.2 旧写法不变。用 GM3 三册样本（殿本050、全唐文010、史記003）验往返逐字节一致、旧新格式 `plan_fixes` 结果相同；加 3 条测试。swap 写盘仍走 book-text `original_version.dump_json`，其对 v0.3 的保排版需 GM3／CV0 另核。（来源判定与换单守卫已由 GM2 #878 做。）
- **PATCH**（11-23，GM2，格式瘦身 punct／entity v0.3 读端）：`closeout` 写回（`fix-misplaced`）判人改改读 `effective_source`（条目省 source 时取 `default_source`），`char_offset` 有才更新、不新增；换单 `swap` 守卫按有效 source 比标点条目，v0.2→v0.3 迁移不误报。book-text 侧 `check_anchor_drift`／`remap_anchors`／`char_edits` 同口径（book-text #501）。L0。
## [0.6.5] - 2026-11-23

- **PATCH**（11-23，#848 直接进 main，随本版回到 dev）：runner 自更新循环修复——manager 切换（checkout）失败不再当成功；自更新后仍判过期就不再 exec，避免空闲 runner 反复「已拉新代码，重新 exec」不领单。L0。
- **PATCH**（11-23，GM2 版本普查）：执行方上线时 worker 表的 `runner` 一栏带上本机 manager 版本（如 `36f1e242 m0.6.4`），`guji job workers` 直接看全部执行机版本，不用逐台问。L0。
- **PATCH**（11-23，CV0 转用户数据库分工：字形库归 GM2）：`guji db push`／`sync` 核「库里已有哪些图」不再按工作区整表读 `glyph_instances.patch_sha`（殿本 18 万行，中心库读量大户）：要推的图 ≤2000 张时按 sha 问（`= ANY`），多了才整表读；锚图、整理本表同理。增量 pull 本来就按改动的实例取 patch_sha，全量 pull 要还原全部刻例图、仍整表读。L0。

- **PATCH**（11-23，CV3，Sheldon 定护栏按书按集、放 dataset）：新增 `guji eval guard`，读 open-guji-dataset `guards/*.yaml`（每条＝评测器＋指标＋max/min＋放宽后的门，要库的写 `lib: <书id>`、用 `--lib 书id=glyph.db` 给），逐条比、出总表，越线或未验证以 1 退出；`guji eval run` 跑到有护栏的评测器也自动比，越线记 regressed。`doc/版本号规矩.md` rc 步骤加「护栏必须全过」。新增 `eval/guards.py`、测试 `test_eval_guards.py`。
- **PATCH**（11-23，SJ／CV0 问）：COMPAT.md 写明 manager 0.6 只硬核契约 v1，cv 0.7.x／0.8.x 也能用，只是 `pipeline` 步骤前缀要 cv ≥ 0.9.0（旧 cv 写 `guji job …` 等老写法）；`swap doctor` 的 cv 版本提示改成同一口径。L0。
- **MINOR**（11-23，CV2 cut-bench L2）：新页型 `cut_check`（逐格切线审查）1.0.0——一屏原书一列，一格一张小图（上下各带半个邻格）画上、下切线，点图上半／下半标那条切线不准；列首尾与边框之间不画不审。结果 `guji review-pages cutcheck-apply`。L0。
- **PATCH**（11-23，GM4／A32，GM2 转全唐文 006–008 实测；L0）：①`guji collect` 多册串行时某册 `SystemExit`／异常不再把后面几册一起带走：记成该册 blocked 并继续，开头打印「本趟收 N 册：…」，结尾照旧列没收完的册（`--books 006,007,008`、`007-008` 本就能展开，`parse_books` 已有测试）。②`swap doctor` 加版本检查：manager < 0.5.0、cv < 0.9.0 只提示不挡；`CELLREVIEW_TOKEN` 由必需改为可选（0.5.0 起缺省读收件箱，用 `GUJI_DATA_TOKEN_READ`）。未动落票口径。

## [0.6.4] - 2026-11-23

- 发版说明：0.6.2、0.6.3 号已被别的发版占用（tag v0.6.2 在 f96528b），本版号 0.6.4。

- **PATCH**（11-23，GUJI-776 新机首次 db sync 168 秒、moved 61,251）：`glyph_instances` 标为按主键排的表（`TableSpec.key_ordered`）。cv 导出 `instances/*.jsonl` 按 instance_id 排，中间新增几行后面的行号全变；导入时文件严格按主键升序就不再逐行推「只是行号变了」（`importer.key_sorted_paths`），还原时按主键排回、整文件 sha 核对（`materialize`）。没按主键排的文件照旧。测试 `test_glyph_key_order.py`。L0。
- **PATCH**（11-23，ZM #16511／#16520 报）：任务库执行方缺省按需拉（部分副本），整册跑完的自动回库每单都报「⚠ 放行格回库失败」。部分副本推不上中心库本是预期，改成一行 ⓘ 说明（这里不回库；结果要进库，标 main 后在完整副本上 `guji db pull` 再 `guji glyph-db backfill --books … --apply`），不再去跑回库、不报失败；整拉的机器照旧回库。L0。

## [0.6.2] - 2026-11-23

- **PATCH**（11-23，QTW 报：v0.6.1 标 main 必挂）：#818 用 ruff 删「未用 import」时误删 `ops/pack_purity.py` 末尾的再导出 `describe`，`guji products pack promote`（标 main）与存包打印纯净性时 `ImportError`／`AttributeError`。补回（标 `noqa: F401`）。新测试 `tests/test_import_names.py`：静态列出本包全部相对导入（含函数里的），逐条核对目标模块真有这个名字；另把 `_warn_impure`、`_purity` 两条路径真跑一遍。#818 其余删掉的 import 逐个查过，没有别的被外部引用。L0。
- **PATCH**（11-23，CV2 修格确认页）：`col_check` 1.0.3——item 带 `focus: true` 的列加橙色粗描边、标「请确认」，同页其余列照常显示作对照（修完错格后出确认页用：整页看、刚修的列突出）。L0。

## [0.6.1] - 2026-11-23

- 发版缘由：执行机跟 manager main，任务库切 D1（#811）要发版才生效。

- **PATCH**（11-23，GM2 清理第二批：三层迭代到出 v0.1 的命令、人审页、文档）：`close-check`、`collate`、`progress` 帮助与 `tools/开书/出v01.py` 的「Step9」改称第五步产物（原 Step9），出v01 提示改写 `guji output export md`；`review-pages` 帮助与 `seg_cause` 页型说明里「A22 seg_causes」改指本仓 `review/seg_causes.py`。Wiki「人审页模板」：页型表补 `col_check`、编号去重，第七节版本列按 `registry.py` 更新并补 `ref_check`／`variant_compare`／`seg_cut`／`col_check` 四行，旧路径 `doc/01-粗校/…`、旧名改掉；另修 4 处指向旧路径的文档（无法识别字、exp_framework、切分代码结构、spreads.py）。页型版本不变，不动产物（L0）。
- **PATCH**（11-23，CV2 收 cut-bench 第 4 轮）：审阅页存档 `_store.js` 修丢标注——后台正在写时新的 flush 直接返回、不再补写，快速翻页（每页 1–2 秒）时最后几页的「本页没问题」标注没进后台（全唐文 3 页、史記 1 页、殿本 1 页）；改成写时记一笔、写完再补一轮。本机 localStorage 里仍有，重开页面会补写。所有用 `makeStore` 的页型都受益。`col_check` 1.0.2：说明改为「这一轮只确认格数与大致切分，连接处切点、框线不用细看」。L0。
- **PATCH**（11-23，Sheldon「清理照做」）：中心库删五张一直为空的表 `cv_versions`、`freeze_baselines`、`snapshots`、`glyph_pairs`、`glyph_events`（schema、`scope.py` 的表定义与行解析都去掉；`pairs.jsonl`、`events/*.jsonl` 若出现改当整文件进 `files`）。文档与发布标准里「三张登记表各一行」改为查 `feedback/lists/freeze/<册>.jsonl`。删前整库已备份。L0。
- **PATCH**（11-23，GM2 全面清理）：去掉中心库迁 D1 后的 Neon 残留——删 `datastore/neonapi.py` 空壳（`cli_db`、任务库看板直接按分支名连），`jobs.store.connect_neon` 改名 `connect_central`（旧名留别名），各命令帮助与注释里的「写 Neon 正式库」等改成中心库；`pending-stats` 报告里码表、分类规则、跟进方的出处从 cv／ai-team 旧路径改成本仓路径；待审原因 yaml 的 `owner`、`taxonomy` 的跟进方、`diagnose`／`machine_audit`／`seg_causes` 等输出里给人看的去向、`iterate freeze` 的通知名单换成 11-23 新 Project 名（CV0–CV4、GM2–GM4；进度看板的写入人 `WHO` 不动）；`guji iterate --help` 返回 0。删未用的 import 与变量、`_cv` 里三个重复键。文档：待审原因规范从 cv `doc/design/` 搬来成 `doc/参考/待审原因/规范-PendingReason.md`（补 11-09「book-text 只录首选字」后的写法）；`环境与令牌` 去掉 Neon／KV 令牌、补密钥仓取法与任务库令牌；`待审分类规范`、`按码现算.py`、两篇 Wiki 的 Neon 连法改成 D1；doc／Wiki 里「报／交／找 A2x／A3x」一类去向换新名；修 `doc/参考` 两处指向 `中心库.md` 的断链。不动产物（L0）。
- **PATCH**（11-23，Sheldon「任务库也搬到 D1」「随时切」）：**任务库缺省改连 D1 `guji-jobs`**（`databases.toml` 的 `[jobs]` → `d1-worker`，`env_url` 改 `GUJI_JOBS_URL`）；旧美国机 Postgres 挪到 `[jobs_pg]`，`jobsdb` 在 `[jobs]` 不是 pg-tunnel 时读它（搬家脚本用）。执行方空闲时自更新即改连 D1；交接期 `scripts/jobs_pg_to_d1.py sync` 反复把 Postgres 的变动同步过来。`guji_jobs` 等提交端要更新到含此改动的 manager。L1（存放位置变，命令不变）。
- **PATCH**（11-23，A31 查中心库迁 D1 后遗留）：`central-gc` 查「排队／在跑任务点名的包」原来在**中心库**连接上查 `jobs.job`，任务库 11-03 起就是单独的库，一直静默读不到、不按任务保留；改按 `databases.toml` 的 `[jobs]` 连任务库，读不了时 `--apply` 拒删。`central-gc`、`progress-sync` 读线上单／冻结清单时补上大文件（`files.body_r2=1`，原文在 R2）：原先这类行 raw／doc 为空被漏掉（北行日录 001 线上单）。`guji datastore` 入口指错模块（KeyError 'main'）修正。测试 `test_central_gc.py` 加两条。只读改动，不动产物（L0）。
- **PATCH**（11-23，Sheldon 11-22「任务库也搬到 D1」）：任务库支持 Cloudflare D1（独立库 `guji-jobs`，经 guji-data Worker `/v1/sql?db=jobs`），按 `databases.toml` 的 `[jobs].driver` 选，**缺省仍是美国机 Postgres**，数据搬完再发版改缺省。新 `jobs/schema_d1.sql`、`jobs/d1.py`（连接：一批一事务、结果按列名还原类型；`sqlite` 驱动连本机文件）、`jobs/store_d1.py`（D1 写法：一次请求一批语句，`mark` 标记找刚改的行，条件分支用 `UPDATE … RETURNING`），`store` 各函数按连接分派。执行方空闲轮询在 D1 上 60 秒一次、领单与报到并成一次请求，收回过期与通知每 5 轮一次（`GUJI_JOBS_IDLE_EVERY`）；心跳续租与报到并成一次（`heartbeat(seen=…)`）。看板、耗时推送/汇总有 D1 分支。搬家脚本 `scripts/jobs_pg_to_d1.py`（dump／check）。文档 `doc/数据库/任务库.md` 加 D1 连法、写法要点、搬家步骤。测试 `tests/test_jobs_d1.py`。Postgres 路径行为不变（L0）。
- **PATCH**（11-22，Sheldon「所有数据库尽量抽象，可随时通过配置文件改链接方式」）：连库配置 `databases.toml`（包内 `guji_manager/config/databases.toml` → `~/.config/guji/databases.toml` → `GUJI_DB_CONFIG` → 老环境变量），`guji_manager/dbconfig.py` 按库名（`central`、`webinbox`、`jobs`、`catalog`）取连法；中心库连接、网站收件箱读、R2 上传、任务库隧道改从配置取，缺省值与原来一致，老环境变量照旧能盖。新命令 `guji db where` 列各库解析出的连法（不打印令牌）。装载时若 `GUJI_DATA_URL` 没设，按配置给 cv 设上。文档 `doc/数据库/`：README（四库一览＋配置说明）、中心库（原 `doc/参考/中心库.md` 移来并按 D1 改写，含全部表）、网站收件箱、任务库、目录库。测试 `tests/test_dbconfig.py`。不动产物（L0）。
- **PATCH**（11-23，A23 识字 benchmark 第 2 期 d）：`guji eval run @read`（另有 `@read-3a`／`@read-3b`）一次跑齐识字子基准；`--save-dir` 存各评测器 JSON 与报告，`--against <旧目录>` 逐项比指标、列误认／错例清单的新增与消失，钉版不同先提示（`eval/compare.py`）；rare_* 的钉版记字表与模型而不是 glyph.db。测试 `test_eval_compare_read.py`。L0。
- **PATCH**（11-23，A23 识字 benchmark 第 2 期）：`guji eval run` 的识字评测器按 `--out` JSON 取数（`eval/extract.py`）——match_pairs*／sim_bench 不再报「跑不起来」，match_bench 报 same 精度／覆盖／novel 误放／rank1／auroc，rare_* 头条改为生产用的 emb 路与 unseen top10，**emb top10 为 0（缺向量包）判失败**不再静默报 ok；报告加 `lock`（cv、dataset 提交、glyph.db sha16），命令行打「钉版」一行。测试 `test_eval_extract_read.py`。另登记 3a 库外拒识 `advset`／`advset_shiji`／`advset_qtw`（cv `eval_advset.py`，dataset `glyph-match/advset-*`）与 3a 退化 `match_pool`／`match_pool_shiji`（cv `eval_match_pool.py`，dataset `glyph-match/damaged-*`）、3b 首次字头格 `rare_qtw_firstseen`（dataset `007-qtw-firstseen`）。只动评测，不动产物（L0）。
- **PATCH**（11-23，Sheldon 点抽查页反馈）：`col_check` 1.0.1——第 1 列排到最右（原先反了），页面说明补「格框带框线不算错，这一轮只看字间切点」。
- **PATCH**（11-23，A22 切字 benchmark 银标抽查）：审阅页加页型 `col_check`「整列切分抽查」——一页书一屏、各列从右到左叠格框，点并字／劈字／框歪的格标红，整列没问题翻页记全对；结果 `review-pages colcheck-apply` 导出（`review_pages/col_check.py`）。测试 `test_col_check_screens_and_labels`。只加页型，不动产物（L0）。
- **PATCH**（11-23，史记 2 册 8:2:13b 待审格在网站显示成阙字）：`close-check` 2c「□ 有去向」加一条——待审单上、非人裁、有首选字（`first_choice`）的格，导出里若仍是 □ 就报错（`pending_blank`）。原先「在待审单上」即算有去向，v0.1 首发单没带候选，1,332 个待审格落成 □＋lacuna 也过了关。`release_gates.load_pending_blank_cells`，测试 `test_pending_blank_with_first_choice_flagged`。L0。

## [0.6.0] - 2026-11-22

- 要求 open-guji-cv ≥ 0.9.0（cv 那边删了原 Step9 代码与 `guji export`，由本版 `guji output` 接手）。Wiki 已按 v0.6 重改。

- **MINOR**（删命令，用户 11-22 定）：`guji` 命令按五步加前缀 `guji <步> <命令>`，步为 `start` 新书启动／`pipeline` 自动化流程／`text` 文意与知识／`feedback` 反馈迭代／`output` 排版输出（`guji_manager/steps.py`）；不带前缀的老写法照旧能用，`guji <步> commands` 列本步命令。前缀经 cv 新钩子时点 `route` 去掉（cv #1786）；cv 旧版没有该时点时 `start`／`text`／`feedback`／`output` 靠同名子命令兜底，`pipeline` 前缀不可用。原只能 `guji-manager <命令>`／`python -m` 调的 `pending-stats`、`central-gc`、`triage`、`review-pages`、`progress-sync`、`iterate`、`suggest`、`pair-attr`、`final-review`、`online-lists`、`datastore` 并进 `guji`。**删除** `guji release`、`deploy`、`batch`、`label-batch`、`cards`、`store`（及 `ops/release_check.py`）。
- **MINOR**（用户 11-23 定「cv 原第 9 步的代码整个搬进 manager」）：第五步排版输出的代码从 cv 搬进 `guji_manager/output/`：cv `report/` 的 collate、collation_grade、same_char、absent、tiers、strips 六个模块，`scripts/` 的 render_guji_markdown、export_guji_format、export_guji_page、convert_pages_to_char_cord、reflow_md、export_wikisource、build_collation_report 七个脚本改成模块（`python -m guji_manager.output.<模块>`）。命令 `guji output export md／format／wikisource／reflow`（原 cv `guji export md／format`，改为同进程调用，口径不变）、新增 `guji output collation-report`。cv 的 `report/slots.py`、`report/witness.py` 管线要用，留在 cv。只读产物，不动产物与指纹（L0）。要求 cv ≥ 0.9.0（cv 那边删掉这些代码）。
- 文档：doc 只留规格与事实，教程、做法、坑搬进 Wiki（`wiki/<步名>/`）；四步改名新书启动／自动化流程／文意与知识／反馈迭代，加第五步排版输出（cv 原 Step9 移来）。

## [0.5.0] - 2026-11-21

- **MINOR**：网站票、改字意见缺省改读中心库 `web_inbox`（D1 为真源，网站 KV 已淘汰，A20 11-22；缺省变了所以升 MINOR）：`cellvotes draft`、`opinions ingest`、收单 `votes_from_flag()` 不带参数即读收件箱；`--from`/`--from-dir` 文件离线读不变；应急读旧 KV 用 `--from-kv` 或 `GUJI_VOTES_FROM=kv`（网站已不再写 KV）。

- PATCH：`cellvotes reconcile` 的 KV 管理读改为读 3 遍取并集（按票身份）：两次读条数相同、缺的却是不同的票（995ejelvk0 条目票 372／373），只比条数会误报「只在收件箱」。

- PATCH：`cellvotes reconcile` 加 `--rev all`（收件箱里出现过的每张单都比）；KV 管理读失败重试，并再读一遍取条数多的那次（11-21 殿本首轮对账 3 票「只在收件箱」、2 张单 500，都是 KV 管理读不稳，重读即一致）。

## [0.4.82] - 2026-11-20

- PATCH：`guji collect` 落按格写的文意裁定（ZM 11-21 batch5 兩/雨 3 格、閔 1 格 landed 0 且无提示）：`ai_ruling_chars` 加第三路，seed_admit 没有 ask（字组没进）或 ask 同组同版本但窗口小变的格，按格号取最新一条非 O 文意裁定，conf=high、字是整理本字／库前五／组员、窗口紧邻 2 字相同且相似度 ≥0.8 才落，来源 `AI文意/<组>/按格`；对不上、终审裁定把握不够／admit_ok 假的都写进 notes，不再静默跳过。待审分类 V01 不再把 兩雨 味未 玉王 傅傳 箸著 住往 奕弈 寥𡚶 算异体（字典边实为形近，`review.reasons.NOT_VARIANT_PAIRS`）（#778）。

## [0.4.81] - 2026-11-20

- PATCH：`guji collect` 提速（ZM 11-21 性能反馈）：`--jobs N` 多册并行（子进程各用 `<检出>-collect-<册>` worktree，拉库／推库／发站各一次，推 dev 被抢先 rebase 重推）；产物包分段并发取，每册收完删解出的包（`--keep-pack` 留）；开头显式更新 origin/dev（单分支检出 `local_check --dev` 不再因旧引用整册不过）；提示词版本／字组改名、窗口没变的文意裁定照落并按现行版本补键；失败原因带出报错行（含格号），每趟结果记 `reports/_collect/runs/`（#769）。
- PATCH：网站票、改字意见可改读中心库网站收件箱 `web_inbox`（A20 11-21：网站 KV 与 D1 双写，之后淘汰 KV）。`cellvotes draft --from-inbox`（按单版、按条目两种键都认，按键名排序，产出与 `--from-kv` 逐字节相同；`--allow-empty` 也认它）、`opinions ingest --from-inbox`（改字意见与按单版精校票读收件箱，hidden.txt 照读中心库）、`guji collect` 设 `GUJI_VOTES_FROM=inbox` 改读收件箱、新增 `cellvotes reconcile` 双写对账（KV vs 收件箱逐票比）。缺省仍读 KV，对账通过后再改。忽略 `probe:` 探测条目；墓碑（`value.deleted: true`，网站删了 KV 键）读到跳过、对账算一致；`web_inbox.by_prefix` 按键前缀不按书读（thread 等无 book 的）。

## [0.4.80] - 2026-11-20

- PATCH：`rulings-hits` 终审裁定未放行的兜底原因不再断言「产物早于裁定」（QTW 11-20：裁定 11-19、包 11-20 仍报这条），改写裁定时间并列两种可能（产物早于推库／5c 时邻格字被码位归一、pair_form 改过 manager 看不出），产物有 `evidence.vis_ctx` 时另说；新增可核原因：裁定库按窗口键取到的是同窗口更晚的另一条、裁定没写 `ctx.hash`（可补键）、这页 align_ref 没锚定（同 cv 不认整理本字，窗口也按此算）（#765）。

## [0.4.79] - 2026-11-20

- PATCH：裁定键窗口按 seed_admit 5c（`_vis_ruling_pass`）当时的状态算：5c 之后才放行（consensus_lib、near_knn gap、symbol_ref_blank、textlayer_ref、vis_ruling）的邻格退成未放，之后才降审（stroke_veto、evict_review、symbol_review、human_unbound、jiazhu_uneven、src_code_conflict）的邻格退成放行字；产物带 cv 记的 `evidence.vis_ctx` 时直接用它。影响终审 `final-review` 写键、`vis_review export`、`rulings-hits` 判因与 `--rekey`（全唐文 001–030 26 格裁定 6 格因此不命中，例 027:59:4:7）。`rulings-hits` 清单加「差在」列，写出窗口差在哪几个字（#761）。

## [0.4.78] - 2026-11-20

- PATCH：`guji job submit` 纯重放不再缺省按页（`--pages auto` 按事件 ts 比铺底包生成时间，判定早于铺底包、推库晚于它的裁定会漏页，全唐文「閒」14 条）；显式 `--pages auto` 先打警告（#753）。

## [0.4.77] - 2026-11-20

- PATCH：`rulings-hits` 改走 `_cv` 门面（修 #746 起 dev 测试红）（#750）。
- PATCH：`datastore.r2.upload_files` 本机缺的图不先 stat，R2 已有就跳过，真要传才记 missing_local（ZM vol28 出单读旧单字块图 FileNotFoundError）（#751）。

## [0.4.76] - 2026-11-20

- PATCH：`guji rulings-hits` 越过整理本按 `--override-groups`（书级白名单）真核，不再误报；放行后又被后面一遍降审的格单列原因（#748）。

## [0.4.75] - 2026-11-20

- PATCH：`guji rulings-hits` 终审看图裁定未放行逐格给具体原因（已人裁／疑点／子类不收／对位字变／窗口变／半格／越过整理本／产物旧），`--vis-subclasses` 按书级子类算；`--rekey` 也给只是窗口变了的终审裁定补键（#746）。

## [0.4.74] - 2026-11-20

- PATCH：`guji round-check` 收轮检查加两项：人裁掉格（新包比 main 多出的人裁解绑，有就不过）、放行字变（旧字是人裁或等于参校本的标可疑）（#739）。
- PATCH：新命令 `guji rulings-hits`：AI 文意裁定按格有、按窗口没命中的格（窗口变了／提示词版本）列出来，`--rekey --batch` 按产物窗口补写；终审看图裁定可放行却仍待审的也列出（#740、#741）。
- PATCH：新命令 `guji seg pins-stale`：钉子记下钉时的列窗依据，换切分包后判过期／可能／未知，有过期退出码 3（#742）。
- PATCH：`guji collect` 缺省把 AI 裁定一起直接落 book-text（文意按窗口命中且 high、字在组内；终审看图 high＋admit_ok、对位字没变、非半格）；人裁优先，AI 落的格不在单上结案；`--no-ai` 关（#743）。
- PATCH：`guji job submit` 新增 `--pages auto`，纯重放（从 context_decide／seed_admit 起、cv 同铺底包、没改配置）缺省只跑铺底包之后有新人裁／AI 裁定的页；没新反馈拒交；`--pages all` 整册（#744）。

## [0.4.73] - 2026-11-20

- PATCH：`guji swap run` 状态按「册＋主包」记：现在的 ★main 与上次记下的不同，上次的 verified／done 作废、重做（全唐文 11-20 d2 29 册假 verified）；新增 `--land-votes` 透传 auto_cycle（缺省关）（#735）。配套 cv #1754（auto_cycle 自己的状态文件同改，只改 scripts/zhengli）。
- PATCH：`guji job show` 失败单直接列「日志要点」（✗、⚠、XxxError／Drift 行）；`guji job submit` 核 base 包在 R2 在不在，没有就拒（`--no-base-check` 跳过）（#736）。
- PATCH：`guji db sync` 结尾报近 7 天还没被消费者处理的人裁事件（漏 route、本机缺包没消费），按批次×消费者列条数并给补跑命令（`GUJI_SYNC_UNCONSUMED_DAYS`）（#737）。

## [0.4.72] - 2026-11-20

- PATCH：roundcheck 单可按单覆盖分层配置：`guji job submit --rc-set seg_defect=true`（可多次；键 order／cov_min／lib_min／seg_defect），进 spec `roundcheck.config`（进指纹；不给不出键，老指纹不变）；`guji round-check` 加 `--set`；summary.json 记 `layer_overrides`。起因史記 #5968：执行机 `db pull` 用中心库的 workspace.yaml 盖掉书仓检出的那份，书仓里开的 seg_defect 没生效。

## [0.4.71] - 2026-11-20

- PATCH：修 roundcheck 单（及只给 `--book-id` 的单）在新执行机上备不了工作区（QTW 11-20 首批 #5944–#5965 全挂 prep「更新工作区」）：`WS_REPOS` 补全唐文 `995ejelvk0 → guji-workspace/995ejelvk0-quan-tang-wen`，`guji job submit` 加 `--ws-repo`。ws_repo 不进指纹，失败的单直接重交即可。
- 文档（不动代码）：`doc/01-粗校/无法识别字.md` 补「route 归谁」——每书固定一条线（全唐文＝字形线），别的线只报不补，route 前先升 manager ≥ v0.4.45。

- 文档（不动代码）：`doc/01-粗校/无法识别字.md` 加「落库以后必须过消费（谁落谁 route）」——手写事件批次落库后由落库的人当场 `guji events route`，附自查三样与全唐文 007:77:9:15 实例。

## [0.4.70] - 2026-11-19

- 发版说明（A31 11-19）：dev 头，PATCH。为带上 #722（单子体检 overturn_empty 只提示、照常上单，Sheldon 11-19 定）。

- PATCH：单子体检 `overturn_empty`（新包把人裁格判成 □／无字）从「拦」改成「提示」，缺省照常上单复审，不用再 `--ack-sheet-audit`（Sheldon 11-19：「一切以新包、新结果为准。不要用命令，直接默认」；殿本 vol02、vol16 换单曾被整册拦下）。
## [0.4.69] - 2026-11-20

- PATCH：任务库新单型 `roundcheck`（收轮检查，只读，QTW 11-20 要）＋命令 `guji round-check`：执行机上取 main 与候选包各 `seg check`（缺省 `--no-defect`）→ `seg gate`（切分根因台账交单时从 ai-team main 取最新、只留本书行随单带上，执行机不连 ai-team）→ `products diff` 翻转数 → `seg premain` → 待审格分四层（QTW cls36 口径，判序与阈值 workspace.yaml `round_check:` 书级可配）＋按 `pending_reason` 计数；结果写回任务结果，`guji round-check --collect <号段>` 收成一份汇总 tsv。交单 `guji job submit --kind roundcheck --rc-pack … --rc-ledger-book …`。文档 doc/01-粗校/收轮检查单.md。老单型的指纹不变。
- PATCH：Neon 项目 11-19 已删：任务库不再在测试分支或 `GUJI_REQUIRE_JOBSDB=0` 时退回 Neon（没有 JOBSDB_TOKEN 一律报错）；几处连库说明改成 D1 口径。

## [0.4.68] - 2026-11-19

- PATCH：`cellvotes draft --items` 不再把旧单上投的条目票按条目现格写新事件（ZM 11-19 复测 v0.4.67：vol01 r9／r15／r16 单上的票拿现行包同号格的字框写，88:1:12a 写成「領」、18a 写成「武」）。条目票的投票单 `rev` 不是现行单的，拿出来列进 `old_sheet.tsv`（当年落过的人裁由绑定表跟着改绑；没落过的要用当年出单包另落），只报不写；`guji collect` 的落文本跟着不再带这些格。

## [0.4.67] - 2026-11-19

- PATCH：修 v0.4.66 `guji collect` 落错格（ZM vol01 演练 11-19：88:1:12a 領 应改绑到 13a、88:1:18a 武 是迁移前旧格）：要落的字一律取 cv `feedback.lookup.human_chars`（seed_admit 人裁通道同一口径：过绑定表，只认现格 valid／rebound、按改绑后的格号），不再按事件原格号取字；`--batch` 也过绑定表取改绑后的格；`human_chars` 算不出（缺缓存等）就停、不落 book-text。
- PATCH：`cellvotes draft` 判「与已有人裁一致」只认在出单包上绑定有效、且现行 `human_chars` 就是这个字的人裁：迁移锚、改绑、作废、被撤的旧人裁不再让新票被跳过（ZM 11-19：vol02 75:7:11、vol18 33:4:7a、70:6:16），这些格的票照写新事件；`--no-bind-check` 关掉。

## [0.4.66] - 2026-11-19

- PATCH：新命令 `guji collect`（`guji_manager/collect.py`，收单快路，ZM 第一册线要的「一条命令收一张单」）：没换包时，读票（`cellvotes draft --from-kv --items --pack rev-<rev>`）→ 写人裁 → 定字票逐格对 book-text dev 现文、不同就直接写人裁的字（格框对不上、以图代字格不写，等重放），标点专名校验字跟改、升 patch、`local_check --dev`、推 dev（1.x 推分支开草稿 PR）→ 条目结案 → `db sync` 一次 → 只发这一章并核线上单。不重放 seed_admit、不重出单；`--batch` 另把库里早先写下、还没进 book-text 的人裁批次也落了（过绑定表、每格取最新）；断点续跑（`reports/<册>/_collect/<rev>/state.json`）；`--dry-run` 演练；`--books auto` 读一遍网站条目票挑有新票的册；「与已有人裁一致」跳过的票也落（早先落库、book-text 没跟上的）；拉库／读票／落票／推库遇网络超时在单步内重试；多册一起发站一次（ZM 11-19 B 轮时间账四点）。`swap.booktext.do_book` 加 `merge`／`title`／`store_lineage` 参数（缺省行为不变）。
- PATCH：修 `cellvotes write`（`--items` 草稿）落票后从没把条目标已裁：草稿行只有 `id`（`vol04:15:8:20`）没有 `a`，按 `a` 找条目一条都找不到（ZM 收单一直手工 `pending resolve`）。
- PATCH：放行格回库 `lib_backfill.select` 与 `--from-pool` 跳过定字时字形对照判「异」的格（`evidence.verdict == "diff"`，统计项「对照判异」）：史记 11-19 全书 42 册回库报告里这类 11 格看图全是切坏、带框线或邻字的格。不动产物、指纹（L0）。

## [0.4.65] - 2026-11-19

- 发版说明（A31 11-19，PATCH）：#704（QTW variant_compare）11-19 从 dev 分支直接合进 main，把下列 dev 上未发版的改动一并带进了 main；本版在此基础上加 #705，下列条目都随 v0.4.65 发出。
- PATCH：`tools/开书/出v01.py` 调 republish from-pack 透传 `--chapter`／`--text-id`（SJ 11-19：工作区目录名不是 `<书id>-…` 时，史記 `sjws`，plan.json 落成 text_id=sjws、chapter=01，push 写到 proofing/sjws/01.pending.json、雪碧图按 sjws 命名；book-text 章文件成 01.char.json）。text_id 只从 workspace.yaml `id` 取（缺就停）；章号先认新参数 `--chapter`，再按 cv 册配置 volume 推，再退到册号数字，统一三位；收尾提示的 push 命令也带上这两个参数。

- PATCH：放行格回库 `lib_backfill.select` 跳过夹注半格看图放行的格（cv `vis_ruling_half` 写的 `evidence.half`，统计项「半格看图放行」）：半格字块切偏多，没有人裁的不入库、不当可信刻例，有人裁走人裁入库（A23，Sheldon 11-19 同意；口径见 ai-team domain/CV/字形领域/格号后移评估-殿本row_segment与史記半格-2026-11-19.md）。不动产物、指纹（L0）。

- 库文一致（`glyph_lib.text_check`）缺省由只报告改为自动处理（Sheldon 11-18 定，全唐文 d1 实跑验证改标进文本后）：整册跑完能确定的改库标、撤机器例，其余进待审；只想报告写 `text_check: report`。这台机器过不了改库护栏（借库跑批、部分副本、本机库比账本旧）时自动退回只报告并说明。
- PATCH：形近字对归属表加可选字段 `variant: true`（标同字异形的对，如淸清；cv #1700 第 7 步 `pair_form` 只对它自动改字，异字对只记证据进复审，Sheldon 11-18 同意）。

- PATCH：缺页（cv #1696 册 yaml `gaps:`，Sheldon 11-18 定只按图片页号记）：`guji collate` 的 JSON 报告加 `gaps`（落在这批页的缺页），命令行列出「第 N 页之后缺…，整理本在此断档属正常」；cv 还不认 `gaps` 时给空表。文档：`doc/参考/册配置.md` 字段表、`开书全流程.md` S7 加「查缺页」一步与经验 E7-6。

- PATCH：新增形近字对归属表（`guji_manager/pair_attribution.py`，数据目录 `config/groups/pair_attribution.yaml`）：一对字按刻形（缺省）、按文意还是暂归一，写在一张书级表里（Sheldon 11-18 同意的第 5／7 步统一方案第 1 步）。新命令 `guji-manager pair-attr show <两个字>`、`pair-attr check`（与码位表、按对分类器的归文意名单与档位、第 7 步只挂文意的组、暂归一兜底对一遍，只报不改）。还没有任何步骤读这张表，产物不变。文档 `doc/参考/形近字对归属表.md`。

- PATCH：新命令 `guji glyph-db backfill-audit`（`ops/lib_round_audit.py`）回库事后核（Sheldon 11-18 定「回库闸关着，做按轮事后核」）：给前后两轮产物根，逐格比 `seed_admit`／`glyph_match`，新增待审格按后一轮库首位（或新进前 5 名）归到回库字（害），新放行格按放行字或库首位归到回库字（帮），列出只害不帮的回库字；`--apply` 对这些字的全部回库刻例追加 `glyph_audit` 撤库事件、直接处理并导出账本（人裁刻例不动）。史記 r79→r80 全书实测：只害不帮 407 字 967 例，与 SJ 手工 g27 剔除单 403 字重合 396 字。文档 `doc/01-粗校/开书/回库事后核.md`；顺带补上 `放行格回库.md` 里 #679 漏填的实测占位（STEAL_VALIDATION）。

- MINOR：放行格回库规矩重定（Sheldon 11-18：确定了的格都该入库，每字上限 20，不录重复字形，人审与自动区别对待）。原来只收 `rare_ref`、`witness3`、每字补到 3 例，全唐文库 64% 的字头只有 3 例或更少，占放行格 91% 的 `match_ref` 一格不回库。现在：①通道分档，乙档（`match_ref`、`rare_ref`）补到 `cap`（缺省 20），丙档（`witness3`、`ref_lib`、`match_replace`、`match_margin`、`coord_fallback`）只补不足 `thin`（3）例的字，文意通道与库自证通道不进；②`match_ref` 的格放行字领先别的候选字不到 0.003 不进；己已巳、日曰 不进；③挑有区别的例：用 5a 跨书通用底座 `glyph_sim_base_v1` 的向量，与已有例相似度 ≥0.975 算重复不进，每次挑离已有例最远的，每册每字最多 2 例，已有 ≥3 例而都不像（<0.75）的算离群不进；④证据记 `tier`；⑤一次性补历史册分两步，`--pool <目录>` 各册并行出候选、`--from-pool <目录>` 统一挑并入库（`run_pools`）。字体模板核验（首位＝放行字）照旧。`workspace.yaml` `glyph_lib.auto_backfill` 新认 `tier_c`、`thin`、`per_book`、`dup_sim`、`far_sim`、`match_ref_gap`；写死了 `cap: 3` 或 `channels` 的书不会自动换成新缺省。整册跑完的自动回库每册要多取几千格字块（缓存热时约 10 分钟）。依据（各通道入库后改标率、上限与挑例实验）见 `doc/01-粗校/开书/放行格回库.md` 第九节；粗校验收线不再把「3 例」当够了。没做：满额置换、人审入库的图像体检、5a.3 分类器同意。

- PATCH：放行格回库加抢首位核验（可选，缺省关；史記 r80：g26 回库 9,678 例后多出 987 格待审，482 格是常用字格的库首位被回库进来的形近少见字／异体抢走，SJ 事后剔 403 字出 g27）。开了以后，字体模板核验过的候选按册整批模拟进库（cv #1679 `BackfillProbe.steal_check`，A22），用本册已放行格回放：库首位被新字抢走、又没有格被它救回的字整字不进，报告记 `near_common`，同一次跑后面的册不再选。开法：`workspace.yaml` `glyph_lib.auto_backfill: {steal_check: true, steal_cells_max: 8000}`（0＝全部）；手动 `--steal-check`／`--steal-cells-max`。缺省关的理由：史記第 02 册真放行格全册回放（5 万格，40 分钟）只拦下已知害字 17/68，同时拦下已知帮字 8/47；只看形状的门槛（形近常用字进前 3、分差 <0.01）A22 与 A31 各自标定也分不开。cv 没有 `BackfillProbe`（早于 #1679）或核验出错时不挡回库，摘要行带「⚠ 没做抢首位核验」；没开时带「（抢首位核验未开）」。`_cv` 登记 `BackfillProbe`（OCR 半成品漏了这条，闸会永远走「cv 太旧」）。文档 `doc/01-粗校/开书/放行格回库.md` 第三节补「抢首位核验」与实测，建议改按轮事后核（SJ g27 的做法）。

- PATCH：执行方领单前的各册目录清扫（`GUJI_JOBS_SWEEP_GB`，缺省 8 GB）加冷却：扫一遍后 10 分钟内（`GUJI_JOBS_SWEEP_COOLDOWN_S`）不再重扫，清不出东西时只打一行说明。原来剩余空间在 3–8 GB 之间且没有可清的册目录时，空闲执行方每个轮询周期都重扫、重打日志（worker-34 剩 7.9G 的空转）。高于领单门槛（3 GB）一直照常领单。

- 修：字形库体检撤库／改标（`glyph_audit evict`／`relabel`）作废人裁事件的范围收窄（殿本 vol01，11-18）。作废标记按格号记在 `feedback/lists/stale_verdicts.tsv`，会作废该格此刻以前的全部人裁；库例挂着旧格号、或库文一致按文本的人裁改库标时，这格现行的人裁定的是另一个字，被一并作废后下一轮掉回机器字（vol01 `ZM-vol01-libfix-20261118` 26 条里 21 格）。现在只在这格最后一条人裁定的就是被撤／被改的旧字时才作废，否则不动事件、`decisions.jsonl` 记 `kept_human_event`；查不到人裁事件的照旧作废。
- PATCH：执行方整机暂停醒来后不再续跑已被收回的单（11-18 同一单被两台同时报在跑：#5450／5421／5458／5431）：①每个步骤（含存包）开跑前用心跳结果查租约，已被 reap 收回（lost）或有人叫停就不开跑、不存包；②心跳线程先续租查归属，再写 worker 状态和看板（原来先写看板，中心库慢时迟迟发现不了租约已失，还会先报「我在跑这单」）；租约已失就不再写 busy。

- PATCH：执行方自更新（`_refresh_runner`）ff 失败时，若 runner 检出是 detached HEAD 且工作区干净（准备脚本把它切到了单上钉的 cv：tag、rc 头、功能分支提交，HEAD 不在 origin/dev 线上），改为 `checkout --detach origin/dev`，不再「拉不动」自退；有未提交改动仍不动并写日志。

- PATCH：放行格回库数「各字现有刻例」时不再把借来的刻例算进去（`ops/lib_backfill.lib_state` 排除 `borrowed` 表；OCR 研究 Project 11-18，Sheldon：新书快审能否部分自动入库）。借库的新书此前本书没有的字被当成不缺例，一格都不补（脉经本书 570 字头被数成 4,336）。不借库的书行为不变。文档 `doc/01-粗校/开书/放行格回库.md` 加第七节：借库阶段把 `match_ref` 加进回库通道顶替大部分冷启动快审，附脉经第 1 册实测（人审 1,189 格与机器放行字全部一致）。

- PATCH：执行方自更新（`_refresh_runner`）失败时把 merge 的 stderr／超时写进日志，merge 超时 120→300 秒（`GUJI_JOBS_REFRESH_TIMEOUT_S`）。11-18 多台 runner 同时「dev 有更新但拉不动」自退，检出是干净的 detached HEAD、手动 ff 正常，当时看不出原因。
## [0.4.64] - 2026-11-19

- PATCH：`guji swap book-text` 格改 □ 后同步校验字按 A33 11-19 口径补全：matched_multi 的 `targets[].part` 全写且拼起来等于旧文字时按段长切回新文字（F-OV-14）；认不出的字格（unk）照新包落 □ 的也同步；提交说明分列标点 pre_char／专名 text 处数，另列「专名含□待复核」（改后 □ 占一半及以上或首尾成 □）。锚点、span、target 其余字段、无 pre_char 的标题符一律不动。merge_chars 先判 unk 再判 〓→□，报表不再把认不出的字格记成占位。

## [0.4.63] - 2026-11-18

- 发版说明（A31 11-18，PATCH；main v0.4.62 ＋ 下面四个 PR 摘取，**不含** dev 上别的未发版改动）：给殿本换单（ZM）用。
- PATCH：`guji swap book-text` 处理以图代字格（#692，ZM 11-19 殿本 vol20）：带 `fig` 的 □ 格照新包、不留旧 〓／人裁字（V2 HARD）；旧文本占位 〓、新包落 □ 的照新包；挪锚前把这些格在标点 `pre_char`、专名 `text` 里的那一位改成新字（bump punct 不再拦）；拷 fig.json 后 index 补 `fig_file`（F-OV-13）。
- PATCH：新命令 `guji swap doctor`（#687）：换单开跑前自检令牌、`-w` 路径、cv 版本、book-text 稀疏检出、CNN 权重、磁盘；`--fix` 补模型与稀疏检出，`--env` 打印 export 行。`swap` 的 `--books` 对 doctor 可不给。
- 文档：`doc/01-粗校/换线上人审单.md` 加「殿本批量换单（auto_cycle）」一节、页表只换 rev 不算换源（#688、#690）。

## [0.4.62] - 2026-11-18

- 发版说明（A31 11-18，PATCH；按用户 11-05「manager 发版一律 PATCH」，下面记 MINOR 的「库文一致」也按 PATCH 发）：dev 头 84f3084，含 #654、#661、#662、#664、#665、#666、#667（配 cv v0.7.68 的 seg check「cv丢笔」）。

- PATCH：`guji seg check` 新处置「cv丢笔」（全唐文切分线 11-18，R033／R038 复盘）：并入 cv 两条新墨账，`erased`（清界行把字笔当界行抹了，ERASE）、`bbox_drop`（字所在那几行有成块墨落在所有字框外，DROP）。这类格位对、墨被清理步骤丢掉，原来对位、格高、漏切都不报，或报成「需钉子」（覆盖行修不了）。排在需钉子之前，切分不回退闸照结构类算。要 cv ≥ 含 erased／bbox_drop 的版本；旧 cv 没有这两张表，等于不查。
- PATCH：中心库按页读（备份、开分支复制、SqlSource）对 files、imports 起步 20 行，Worker 回包太大回 500 时页减半；备份导出期间有人写时只重导 changes 记到的表，changes、imports 只补新行（D1 没有快照读，原来整库重导追不上写入）；备份逐表打进度。首份 D1 备份因这两处失败。
- PATCH：库文一致按殿本 vol01 反馈再修两处（ZM 11-18）：「文本是人裁」改库标前先过字体模板，库图不像人裁的字就不改标（重切后挂着旧格号的库例，机器来路的撤、人裁来路的只报）；己／已／巳 互异不算不一致。
- PATCH：库文一致按史記首跑反馈修三处（SJ 11-18，75 格全看图）：页的计算时刻认 `seed_admit/_manifest.jsonl` 的 `ts`，不再用文件时刻（取包会刷新，两格该判文本过期的被判成跟人裁改标，`--apply` 会把刚更正的库例改回错字）；新增 `shifted` 类（库标正是同列上下邻格的字＝库图是旧切分字块，机器刻例撤、人裁刻例只报，排在人裁改标之前）；字体模板重新识别改库标要求首位领先次位 ≥0.03，不够的进待审复审；模板首位既不是库标也不是文本字的，改成只进待审复审、不撤库例（史記这类 13 格库图都对）。
- PATCH：叠图底图可选彩图／二值／灰度＋二值体检可疑区（彩图书双层显示，用户 11-17 定）：`render.overlay.overlay(..., bg="color"|"bin"|"gray", qc=False)`，缺省与改前逐像素相同；`bin` 读 cv 整页二值副本，没生成退回原图；`qc` 画 cv `binarized/<书>/<页>.qc.json` 的 color_mark／bin_diff／speckle 框。`_cv`、`console_api` 登记 `binarized_or_none`、`read_qc`、`canon_box_suspect`（要 cv ≥ #1650）。文档：`参考/册配置.md` 加 `ink`，S0 开书体检加「墨层与二值」一步（新书缺省写 `ink: {}`）。
- MINOR：库文一致（Sheldon 11-18「字形库和实际的文本应该要是一致的」，过程要自动）。新 `guji glyph-db text-check --books … [--apply]`（`ops/lib_text_check.py`）：库里每个刻例的字按书级码位归一后对本机 `seed_admit` 产物同一格的字，不一致的分类处理：库例晚于产物的页标失效待 `rerun --stale`；文本是人裁的库例跟着改标；两边都是机器的过字体模板重新识别（认成文本的字则库改标且保持机器来路，认成库标则这一格进待审单复审，都不是则撤库例并回人审）；库是人裁而文本没采信的进待审单复审；格已不在的机器刻例撤掉。`guji pipeline` 整册跑完自动比一遍，缺省只报告，`workspace.yaml` `glyph_lib.text_check: apply` 才处理、`false` 关，`GUJI_LIB_TEXT_CHECK=0` 临时关。`glyph_audit relabel` 认 `payload.provenance: "auto"`（只对机器来路刻例有效）。文档 `doc/01-粗校/开书/库文一致.md`。全唐文 b2 产物 001–045 册首跑：36,044 例里不一致 145（另 13 格在待审）。

## [0.4.61] - 2026-11-17

- PATCH（#653，随 dev 头带入本版）：待审格与人改字不留阙文（用户 11-18「只有真的阙字才显示阙文」）。swap book-text 换完仍是 □ 的待审格按新单 `first_choice` 写首选字、去 lacuna；`overlay_edits` 人改字叠回新包改成真字时去 lacuna／guess_c（殿本 68 格「标了 lacuna 却有字」即此来）。
- PATCH：连中心库的令牌先 GUJI_DATA_TOKEN、再 GUJI_DATA_TOKEN_PROD（实验分支先 _EXP）、_READ，回 401 换下一把（云端会话的 GUJI_DATA_TOKEN 是占位值）；测试一律清掉中心库令牌（之前有测试会真写看板）。
## [0.4.60] - 2026-11-17

- 发版说明（A20 11-18）：dev 头，PATCH。中心库切 D1（用户 11-18「开始切换」），执行方升级后只要 GUJI_DATA_TOKEN。
- PATCH（按用法算接近 MINOR，用户 11-18 定切换时一并发）：中心库从 Neon 迁 Cloudflare D1。`datastore` 全部改走 data.open-guji.com 的 `/v1/sql`（`d1conn`／`d1sql` 垫片翻译老的 Postgres 写法，写入带库版本守卫、整批原子）；执行方只要 `GUJI_DATA_TOKEN`，不再要 `NEON_DATABASE_URL`／psycopg。大文件原文进 R2；`progress.put_*` 改 Python 实现；实验分支＝独立 D1 库，`db branch create -w` 按工作区复制。
- PATCH：任务库隧道线程（`jobs/jobsdb.py`）若死了（事件循环崩），`_tunnel_port` 换端口重建，不再一直连不上；线程退出会在 stderr 留一行（专家 11-18，runner 大批消失排查时发现的小洞，没证据真发生过）。

## [0.4.59] - 2026-11-17

- 发版说明（A31 11-17）：dev 头，PATCH。为带上 #648（cellvotes draft --allow-empty，殿本 21–99 册零票换单）；同带 dev 上已合的任务库磁盘清理两条。

- PATCH：`guji cellvotes draft --allow-empty`（ZM 11-18，殿本 21–99 册旧单没人投，swap run 整批被「读到 0 票」守卫拦下）：确实零票时出空草稿好照常换单。守卫不关：只认 `--from-kv` 当场从网站读全的结果，按单版、按条目两种记法这一章都要 0 条，且没有「条目找不到」被丢的票，否则照旧拒绝；票文件不认。meta.json 记 `empty_confirmed`（两种条数、读取时间）。配合 cv proof_cycle／auto_cycle 零票册自动带它。
- PATCH：执行方成功存包后，除 `cache/<册>`、`products/<册>` 外也清 `data_full/<册>`（`guji source pull` 取的原图，真源在中心库，下一张单 prep 会再 pull）。执行机磁盘总不够：书仓本身很小（殿本约 157 MB），占盘大头是跑单产生的本地数据，原图一直没人清。只改 `jobs/runner.py::_clean_book_artifacts`，`GUJI_JOBS_KEEP_ARTIFACTS=1` 仍可关。
- PATCH：领单前磁盘低于 `GUJI_JOBS_SWEEP_GB`（缺省 8 GB，0＝关）时，扫掉本机各工作区所有册的 `cache/<册>`、`products/<册>`、`data_full/<册>`（册号取自数据目录 books/*.yaml，`cache/_judge` 等非册号目录不动），再才轮到清 uv、guji-data 缓存。成功存包只清了本册，失联、失败的单和更早的册的残留一直在（worker-27 实测：全唐文仓 data_full 3.1G、cache 2.4G，史記仓 cache 3.4G）。`GUJI_JOBS_KEEP_ARTIFACTS=1` 同样关掉它。只改 `jobs/runner.py::_disk_gate`。

## [0.4.58] - 2026-11-17

- 发版说明（A31 11-18）：PATCH。为带上 #640（db pull／sync 增量拉，收单提速）；同带 #641（文档：收单真源）。

- PATCH：`guji db pull`／`db sync` 增量拉（A31 11-18，收单提速）：库里在基准 rev 之后有改动时，按 `changes` 表只取改了的文件，不再读整个工作区的清单和全部文件；逐行大台账（字形库 instances、exemplars、events 等）本机那份还是基准版本时，只按变更主键补改了／新增的行，整文件 sha 对上才用，对不上该文件照旧整取。殿本（6665 个文件）有 4 个文件远端改动的 sync 97 s→20 s；增量 pull 结果与整拉逐字节同（实测 rev 1071330）。整批导入、变更超过 2 万条、文件超过 400 个、旧数据源、`pull --force／--exclude／--repair-gaps`、新机器都照旧整拉；`GUJI_DB_FULL_PULL=1` 强制整拉。输出多 `scan`（incremental／full）、`changed_files`、`patched`。
## [0.4.57] - 2026-11-17

- 发版说明（A31 11-17）：dev 头 a70051d，PATCH。主要为带上 #630（任务库：收尾不改已被收回的单、心跳区分租约已失与有人叫停、跑单每 5 拍顺手收回过期领单、同优先级失联单先领）；同带 #637（swap run／book-text／finish-merged 支持非殿本册名）。

- PATCH：任务库 `finish` 先查这次领单是否已被 `reap` 收回；已收回（整机暂停后醒来的旧会话）只记事件、不改任务状态。以前旧会话心跳拿不到租约当成「有人要求停下」，把已退回排队／在别处重跑的单写成 cancelled（殿本 r12g24d #4991–4995，查不到取消人）。
- PATCH：任务库心跳区分「有人要求停下」（`cancel`）与「租约已被收回」（`lost`），后者日志记「租约已失」；执行方跑单时每 5 拍（`GUJI_JOBS_REAP_EVERY`，0＝关）顺手 `reap` 一次，失联单不再等到有执行方空下来才退回排队（史記 r79 #5107 收尾晚于租约 16 分）。A30 11-17 建议。
- PATCH：领单排序在同优先级里让失联被收回的单先领（`_CLAIM` 加 `outcome='lost'` 一项）。被退回的单 `created_at` 不变，以前排在更早交的整批单后面，史記 r72／r79 重领要等 44–50 分（SJ 11-17 核实，不是同册互斥）。
- PATCH：`guji swap run／book-text／finish-merged` 支持非殿本：`--books` 认纯数字册名与区间（`001-045`、`01-42`），章号、线上单 rev、发布 `only=`、字形库格键前缀、对照表一律按册名推（不再 `int(册名[3:])`）；纯数字册名不给 `--text-id` 就停；book-text 提交说明不再写死「殿本」。
## [0.4.56] - 2026-11-17

- 发版说明（A31 11-18）：PATCH。为带上 #634（swap book-text 1.x／0.x 只差码位归一的格文本留现行字，ZM 报 vol01 26 格改反）。

- PATCH：`swap book-text`（含 1.x `swap/<册>-1x`）只差码位归一的格文本留现行字，同 0.x 出单（ZM 11-18：vol01 26 格 宫→宮、歩→步 等被改反）。两处：①码位表直接读数据目录 `config/codepoints.yaml` < `book_defaults.yaml` < 册 yaml（`charnorm.codepoints_of`），不再靠 cv 找册、找不到静默退成字面比；②有人裁且人裁与现行只差码位时留现行字，不落人裁的原码位。码位表为空时在报告 notes 里提示。
## [0.4.55] - 2026-11-17

- 发版说明（A31 11-18）：PATCH。带 #624 放行格自动回库**对所有书缺省开**（Sheldon 11-18 在卡片上定）和 #628 db sync 增量推。回库只改本机字形库：跑批机不 `db sync` 结果就留在本机；上中心库须在有完整副本的机器上 `guji db pull`（不要 `--no-rebuild`）后 `guji db sync`，推前先 `guji db push --dry-run` 看 glyphs／glyph_instances／glyph_exemplars／glyph_admissions 各表 delete=0。关法：`workspace.yaml` 写 `glyph_lib.auto_backfill: false`，或 `GUJI_AUTO_BACKFILL=0`。

- PATCH：`db sync`／`db push` 增量推（2026-11-18，收单提速）。只改了待审单、人裁事件、册 yaml 这类主键带文件路径的文件时，只扫、只比这几个文件的行（字形库各表照旧全量）；文件清单的 sha 按大小＋修改时间缓存在数据目录 `.central-shacache.json`；`_walk` 改 `os.walk`。殿本一册有本地改动的 sync 从 64 秒降到 8 秒。`GUJI_DB_FULL_SCAN=1` 退回全量、`GUJI_DB_NO_SHA_CACHE=1` 关缓存。
- PATCH（原记 MINOR）：放行格自动回库改为**缺省开**（Sheldon 11-17 定）。`guji pipeline` 整册跑完没有失败页就对该册回库；不要的书在 `workspace.yaml` 写 `glyph_lib.auto_backfill: false`，或设 `GUJI_AUTO_BACKFILL=0` 临时关。回库只改本机字形库，跑完要 `guji db sync`。史記、殿本各两册只报告试跑并抽样看图后定，数字见 `doc/01-粗校/开书/放行格回库.md` 第六节。

## [0.4.54] - 2026-11-17

- 发版说明（A31 11-18）：PATCH。主要为带上 #617 放行格回库（全唐文开 `glyph_lib.auto_backfill` 用；缺省关的新功能按规矩算 PATCH，下面条目里写的 MINOR 以此为准）和 #622 字形库推库补洞（回库前必须有）；同带 #612、#615、#618、#619、#620、#623（`guji job precheck`／`job stats`）与 #590 任务库失联不占重试额度。

- PATCH：`guji job precheck` 交单前逐册核生效的 cv／code／glyph_pin／corpus 钉子；`guji job stats` 按领单记录算排队、运行与多次领单的时间账（#623）。
- PATCH：字形库推库补两个洞（全唐文开放行格回库前查出，2026-11-18）。①`db pull --no-rebuild`（含换单 `GUJI_DB_NO_GLYPH` 的 sync）拉到新字形账本却没重建 glyph.db 时，状态记 `glyph_db_stale`；之后 glyph.db 没被动过的，下一次正常 `db sync` 先按账本重建；被动过（回库、落库写进了旧库）就拒导出，免得旧库盖掉账本、推库删掉别人新加的刻例（少于 5% 缩水闸拦不住）。`GUJI_ALLOW_STALE_GLYPH_EXPORT=1` 放行。②`GUJI_GLYPH_DB` 指着别的书的库时，`db pull/sync` 的字形库钩子与 `glyph-db backfill --apply` 一律拒跑。③放行格回库入库前另核：部分副本（`pull --exclude`）推不上中心库，拒入库。
- PATCH（原记 MINOR）：放行格回库。机器放行（`rare_ref`、`witness3`）而库里不足 3 例的字，取管线字块、按入库后的图过字体模板核验（首位＝放行字）后以 `provenance=auto` 补进本书字形库。`guji glyph-db backfill --books … [--apply]` 手动跑；`workspace.yaml` 写 `glyph_lib.auto_backfill: true` 后 `guji pipeline` 整册跑完自动对该册回库（缺省关，`GUJI_AUTO_BACKFILL=0` 临时关）。回库事件带 `backfill` 标，`glyphdb_admit` 可重放（`db sync` 取中心库字形库后不丢）。不开开关行为不变。文档 `doc/01-粗校/开书/放行格回库.md`。
- PATCH：seg check 钉子集合加上册配置 `row_segment.page_map_overrides` 里带 `cuts`／`slots` 的覆盖行（人核格线／格位；`drop` 不算），这些列有结构旗记「已钉·复核」、不进闸；`reference_profile` 声明 text／none（无逐列参校）的页上只有 pair 的对位串错记 `ALIGN_NOREF`，只当提示「对位串错·无逐列参校」，split／run 照算结构（全唐文 11-17 b1 闸 039:78:1：碑誌 text 页放行少凑够 pair、切分对，覆盖行已钉仍报需钉子）。
- PATCH：R01 `ref_lacuna` 卡片提示、判定说明带上 ▣（以图代字）；文档 `01-粗校/待审原因/ref_lacuna/README.md` 写明〓／▣ 口径（语义相同、只在成因 A2 明细上分开、换含 ▣ 语料先钉认 ▣ 的 cv）。
- PATCH：任务库 `reap` 里失联（租约过期）前 5 次不占重试额度（`GUJI_JOBS_LOST_FREE`，缺省 5，0＝旧行为）。执行机整机暂停是平台行为，长单（史記、全唐文）三次失联就判 failed 太严；超过 5 次失联仍占额度。只改 `jobs/store.py` 的 `reap`，不改表结构、不改领单与租约时长。

## [0.4.53] - 2026-11-16

- 发版说明（ZM 11-16）：dev 头 51787ff，PATCH。主要为带上 #607（整理本占位符区分：`reasons.ref_missing`、`taxonomy`、`causes`、`cards`、`sheet_audit`、`release_gates`、`exit_check`、`close_check`、`review_breakdown` 认 `▣` 以图代字为整理本缺字，成因 A2 `detail="image"`；配 cv ≥0.7.52，殿本换含 `▣` 的整理本新语料用）。同带 #600–#606、#608（swap.booktext 标点迁移、online_lists 落后判定与子进程路径、seg premain INK_BLANK、cellvotes `--no-consume` 补排除名单、粗校 R5 rough 第 12 项、5a 文档）。

## [0.4.52] - 2026-11-16

- 发版说明（A31 11-16）：dev 头 22e49e3，PATCH。为带上 #597（`guji pagekinds` 核半文半表页 `page_kinds.table_cols`、进度看板不把 `table_column` 拒掉的列算坏列；配 cv v0.7.47 史記 patch 线或 dev 含 #1590）。老 cv 读不到 table_cols 参数时为空，行为不变。

- PATCH：`guji pagekinds` 读册生效的 `column_gate.table_cols`，核 column_gate 产物点名列是否都按 `table_column` 拒收，对不上报 ✗，报表多一行「半文半表页」；进度看板 `cols_bad` 不算 `table_column` 列（GUJI-772，#597）。

## [0.4.51] - 2026-11-16

- 发版说明（A31 11-16）：dev 头 253340f，PATCH。主要为带上 #594（`pending_fields` 带 `pending_reason`，SJ v0.1 预检）；同带 #587、#591、#592、#593（seg premain 标 main 前硬检查）。配 cv ≥0.7.46 时 `pack_purity` 不再把只改语料钉判成混版本。

- PATCH：`review.proof_fields.pending_fields` 带上卡上已判好的 `pending_reason`／`pending_reason_detail`（`cards()` 出卡时 `stamp_cards` 判的）。SJ v0.1 预检 11-16：跑批本机拿 `cards()`＋`pending_fields` 离线出的 42 册待审单没有原因码，`pending-stats --from-dir` 全记 unknown。republish 出单随后照旧按 `reasons_for_pending` 重判覆盖，线上单不变。`ops/pack_purity` 补测试：cv ≥0.7.46 的「语料钉变了」不算混版本。

## [0.4.50] - 2026-11-15

- 发版说明（A31 11-15）：dev 头 bdc138a，PATCH。主要为带上 #584（`guji corpus pin --same-output-as`，殿本／全唐文改钉底库 b25 用，要配 cv ≥0.7.40）；另含 #581、#582、#583、#558。rc 上补：测试 `from_cv/test_code_deps_coverage.py` 登记 seed_admit→groups.part_shape（cv #1553 新加，缺省关，同 wu_shape 口径），dev 头 CI 因此红。

- PATCH：`guji corpus pin --same-output-as N`（A22 11-15）：语料等价登记，册的新总号沿用总号 N 的语料指纹（cv `corpus_pin.append_pin(same_output_as=)`，要 cv dev 含该功能；旧 cv 报「先升 cv」）。`--note` 写证据。

## [0.4.49] - 2026-11-14

- PATCH：`guji corpus build` 出书库清单前扫参校本（group=reference、root=ws 的 .txt）里的缅甸文码位 U+1000–U+109F（殆知阁缺字图占位码），有就拒绝出版本，报处数和前 5 处行号（A20 11-14，史記 v2 73 处、殿本 v17 233 处都是导入漏转，#577）。
- PATCH：测试 `from_cv/test_code_deps_coverage.py` 跟 cv dev 同步：border_detect_gate 已不 import pagetype_model，删存量条目；seed_admit→groups.wu_shape（cv#1509，缺省关）登进 NOT_IN_FP 并注明模块代码不进指纹。

- PATCH：seg check 加书级口径「只当提示的旗」：`BOOK_HINT_FLAGS`（按 book-text id）＋workspace.yaml `seg_check.hint_flags`（写了优先，[] 全按结构）；史記写本缺省 BLOCK 字块过高只当提示「书级提示」，殿本不变（A22 11-14：SJ 抽 25 列 0 真错；r59 后人钉 77 列里带 BLOCK 的 14 列都另有结构旗，召回不变）。

- PATCH：seg check 劈字弱档（cv `cut_through` level＝弱，挪不到 1/3 格高）记 `CUT_WEAK`，只当提示「劈字弱·笔画相触」，不进闸（史記 SJ 11-14 看图，A22 量过人钉列不掉召回）。要 cv 含 #1538。

- PATCH：seg check 列清单：cv `align_drift` value 带 `page`（同页报出 ≥3 列）的记 `ALIGN_PAGE`，降成提示「对位串错·整页」，不进闸（史記 R017 SJ 抽看，A22 11-14）。要 cv 含 #1536。

- PATCH：seg check 列清单收 cv `align_drift`（对位串错·疑整列错位，史記台账 R017，A22 11-14），flag `ALIGN`、算结构「需钉子」；不按 A6／A9 排除（劈出的那格整理本本来就没字）。要 cv 含 #1535。

- PATCH：seg check 列清单把 cv `geo_ref_ok`（格高／半格宽离群但参校字证实、不报结构的格）列成处置「格高·参校证实」（类「提示」），不算结构、不进 `seg gate`，写本册可抽看（SJ 11-14：R011 那批里混有真错；A22 用 SJ 新钉 21 列量过，豁免没放过一列）。

- PATCH：`guji seg check` 读 cv 新表 `block_tall`，字块过高 BLOCK（cell_shrink 字块比本格格线高 ≥1.35 倍）计结构分 3、进「需钉子」（ZM 11-13，殿本 vol06 147:3:3：格线对、字块连上长竖线，旧版只有 Lv 判公用清格而漏）。要 cv ≥ #1522 的版本；旧 cv 没这张表时无影响。
- PATCH：seg check 写本误报（史記台账 R011／R012，A22 11-13）：① 同字对照切坏检测认书先读 `workspace.yaml` 的 `id:`，认不出不再静默按殿本口径跑（会把写本长笔伸出格报成 CLIP，史記 15 册殿本口径 clipped 54 列、史記口径 2 列），改为提示；② merged 两团字要墨量小比大 ≥0.20（写本列尾字脚下的句读圈、残笔不算并格）；③ 召回不把 cv `geo_ref_ok` 豁免表算报出。

- PATCH：新命令 `guji seg gate`（标 main 前的切分不回退闸，A22 11-13，Sheldon 定不要求清零）：比候选包与现役 main 两份 `guji seg check` 列清单，候选包新冒出的结构列（回退）或新页级错退出 3；已知未清的列按根因台账（ai-team `domain/CV/A22/切分根因台账.tsv`）挂根因号、没挂的列为「未登记」只提醒；出 `切分未定.tsv` 供下游跳过。文档：切分快筛十二节、四层工作法、轮报告与验收工具一览。

- `cellvotes draft --from-kv` 按单版读到票时，若该册还有按条目记的票，打警告提醒另跑 `--items`，免得漏落（PATCH，ZM 11-13，第五册 005-r13 的 25 票漏落）。

## [0.4.48] - 2026-11-13

- 体检不再对已人审的锚点格报 `anchor_only_in_cells`（PATCH，ZM 11-13）：导出单里 resolved（`review: human`）的锚点类条目留着显示结果，原先被误报（第一册 r20 的 103:5:13、103:9:7）。

## [0.4.47] - 2026-11-13

- 补发 v0.4.46 漏掉的内容（PATCH，ZM 11-13）：v0.4.46 的 tag 打在了不含下面这条的提交上，tag 里没有 `review/sheet_audit.py`（第一册线 r19 出单日志「没有 review.sheet_audit」），发版记录却已写了。这条真正随 v0.4.47 发出：
  待审单体检与锚点格出判字单（PATCH，ZM 11-13，重跑后覆盖逻辑清查）：①新增 `review/sheet_audit.py` 与 `guji pending audit <册> [--sheet 候选单] [--norm 归一表]`：机械查几类「不该进判字单」的格——机器无字被写成「机器改判为 □，推翻人裁」（`overturn_empty`）、旧人裁已失效（unanchored／review／void）却被当成「被机器推翻」（`overturn_untrusted`）、改判前后码位归一后同字（`overturn_same`）、锚点格混在 `cells[]`（`anchor_only_in_cells`）、重复格；有「拦」的类退出码 1（cv `republish.py push` 内置同一道门，`--ack-sheet-audit` 放行）。前 20 册线上单实测：87 个锚点格混在判字单、15 个假「推翻人裁」复审格。②`closeout.anchors.stamp` 把只因标点专名要重挂的新格写进 `anchor_cells[]` 旁表，不再写进 `cells[]`（`purge` 两处都清，老单里混的下次出单清掉；`anchor_cells()`／`closeout stats／list` 两处都读）。③`apply_pending` 不把 `src=closeout_anchor` 的格当待审字：不钉 book-text 现字、不填首选字。总纲 `doc/00-总览/待审单-人裁事件-book-text格子.md` 加第四节「重跑之后怎么覆盖：一个问题一个出口」。
- 另带 dev 上已合的：`seg check` 汇总加 CUT（cv cut_through 格线劈字进需钉子，#554）、char_card 1.6.4（非难认字页卡片多列排布，#553）。

- PATCH：`guji seg check` 汇总认 cv 新表 `cut_through`（F6 格线劈字，切割量＋U-Net 归属裁判，cv #1494）→ 结构类 flag `CUT`（每条 2 分、进「需钉子」），例格写「劈字强｜中 上格|下格 切割量…」。A22 11-13，Sheldon 同意并进；cv 没合 #1494 时没这张表、行为不变。

## [0.4.46] - 2026-11-13

- 出单 reconcile 不再把已有人裁的条目重开（PATCH，A31 11-13，ZM 殿本 vol01 001-r18）：条目已 `resolved`，新单又判待审时，只有「复审格（`recheck`）」或「图块指纹两边都有且不同」才重开；图没变（含机器只是又打了锚点类 A01／A02 标记）保持已裁，reconcile 结果多一项 `保持已裁`。L0。

## [0.4.45] - 2026-11-13

- 新格子类型「无法识别字」（char v0.5 `unk`，PATCH，A31 11-13，Sheldon 定、QTW 全唐文 007:77:9:15）：人裁事件 `confirm v=figure` 带 `unk`（部件描述）→ 排除名单 `unk=` → `figure_cells` 返回 `UnkDesc` → 字框 `unk` → char 格 `{c:□, unk}`，`$schema` 写 v0.5（随包带 schema 副本）；网站精校票 `choice=unrec`；`apply_pending`、`swap.merge_chars` 不回填。cv 不用改。文档 `doc/01-粗校/无法识别字.md`。L0。
## [0.4.44] - 2026-11-12

- 任务单 `run` 收 `seg check`／`seg ruler`（不收 `seg pin`，它写数据目录钉子）；`seg check --job` 把逐列清单排前、计数与结论压最后、退出码恒 0，因任务库只留每条输出末 6000 字（PATCH，QTW 11-12，#535）。
- 审阅页 glyph_quality 1.1.0：加「污渍」一档（数字键 4，看不清改 5），gq-apply 认 stain（A22 11-12，Sheldon 要建污渍尺子）。
- char_grid 1.3.2：提示语去掉「殿本字形库认的字」旧说法（字形线 11-12）。L0。
- `guji seg check` 并进同字对照切坏检测（并格 MERGED／切笔 CLIP 进「需钉子」，带框 FRAME／FRAME_HEAVY、BLEED 进「公用清格」，`--no-defect` 关），并汇总 cv 新表 page_pitch（格高对整页）、half_width（夹注半格宽）（A22 11-12，Sheldon 追问快检覆盖面）。
- `guji code release` 的下一步提示改成先推 main、再打 tag：云端走中转站 `process/tag.py guji-workspace/<书仓> <提交> k<N>`（PATCH，A20 11-09，文档）。
- 新命令 `guji seg check <册…>`：切分核查一条命令，并了 SJ 史記快筛（`tools/seg_check`，留作别名）、cv `seg_screen`、待审原因码。按列给 类／处置（钉子未生效、格号不符、版式不符、需钉子、原因码·看图、已钉·复核、对位（○）、公用清格、点名跳过、卷首页），出列清单、需看图缩略图、报告；退出码 3＝有要看图的列。点名跳过页与卷首页数写工作区 `workspace.yaml` 的 `seg_check:`。要 cv ≥ #1447。
- 新命令 `guji seg ruler`：中心库人修过的列（manual-cells、column-slots、抬头、拖线、solo-notes，含退役的）＋第一次写的时间；`seg check --recall` 只拿产物里错还在的列（manual-cells 看产物有没有用上钉子，其余看修的时间是否晚于产物）量各检查的查全。
- 新命令 `guji seg pin <册:页:列>`：整列写定（manual-cells）。从已有钉子或现行 row_segment 产物起稿，`--split/--merge/--move/--insert-after/--delete/--ys` 改格，出草稿、叠框图、格号对照表（给 `guji swap`），自动跑 cv `check_manual_cells`；`--write --why` 才写本机数据目录（同 id 原地替换、保留 history）。见 cv `doc/切分覆盖.md` 第四节。
- 测试 `test_code_deps_coverage` 登记 glyph_match → clustering.sim_cnn 不进指纹（cv #1394 `sim_model` 开关，缺省关；开着时经 sim_model_sha 进参数指纹）。只改测试（A23，11-10）。
- 单页扫描的页面范围改为**按册两遍定框**（PATCH，A20 11-10，用户要全唐文「每页都有框、框大小基本一致」）：新增 `datastore/framefit.py`——先逐页按线段量框线（不怕斜），再取全册统一框尺寸，逐页对准框线；版心一侧线淡、只剩一条框线、个别页拍大、序页抬头伸出框外都处理；缺页灰图与无框页取整幅（`fit: blank/none`）。`pagemeta.build_pages` 给了页图就缺省走它（`how: framefit`、`fit` 记定法），没装 opencv 或 `guji source pagemeta --no-fit` 退回旧的逐页 `detect_content`；`--save` 存逐页记录出审查图。框线外粗内细取外道、配上的框线略大就撑到包住、粗过 3.5% 的墨团不算线、书名签小框与封面不猜（`fit: unsure`）。全唐文 11,238 页：退整幅 775→0（另 6 页本无框），框宽在中位 ±3% 内 57%→99.6%；北行日錄旧法退整幅的 3 页也框上了。只影响旁车，不动页表、不让产物过期。L0。

## [0.4.43] - 2026-11-10

- 修史記 anchors/04.jsonl 拉不下来（PATCH，A31 11-10，GUJI-750）：根因是 SJ-史記切分 rev 957032–957044 那次 push，04.jsonl 里 4 对行主键重复（第 56–59 行与 61–64 行），旧扫描「后者覆盖」只存了 61 行，source_files 却登记 65 行／整文件 sha，库里谁都还原不出（「还原后 sha 不符」）。①`guji db pull --repair-gaps`：缺行文件按库里现有行还原并列 repaired，本机文件与登记 sha 不同，下一次 db push 把它推回去修好登记；②push 前拒推：要推的文件里有同主键重复行即报错（`GUJI_ALLOW_DUP_KEYS=1` 放行）。L0。

## [0.4.42] - 2026-11-10

- 字形库推库防缩水（PATCH，A31 11-10，史記事故 GUJI-750：`db push` 连带导出本机旧 glyph.db，中心库字形库 6,465→3,554）：①`guji db push` 缺省不再导出 glyph.db、不推字形库账本，要推显式 `--with-glyph`（或 `GUJI_DB_WITH_GLYPH=1`；`store commit`、`db sync` 不变）；②导出缩水闸 0.5→0.95（任一账本缩水超 5% 且少 ≥3 行即还原并停）；③入库删除闸 `emptied_ledger` 门槛一半→5%，并把 glyph_instances／glyph_sources 也纳入。L0。
- review-pages 字体顺序调整（PATCH，人审页线 11-10，Sheldon 要求）：char_card 1.6.2／char_grid 1.3.1：内嵌的全字库子集（Jigmo、I.Ming，非大陆标准字形）排到系统原字体（Noto Serif SC／Songti SC／SimSun）之后，只给系统字体没有的冷僻字兜底。L0。
- review-pages 难认字卡列图瘦身（PATCH，Sheldon 11-12）：`hard-items`／`column_images` 的列图只取本格及上下各 1 格（`--span`，0 取整列），邻列同一高度段；文字上下文缺省前后各 10 字（`--ctx-n`，原 8）。char_card 1.6.4 去掉列图固定 360px 高。L0。
- review-pages 窄屏版式（PATCH，人审页线 11-10，总览要求）：char_card 1.6.3：屏宽 ≤700px 时难认字／形近字卡的候选按钮、前后文、操作按钮排在上面，整列图缩小放到最下面、点一下放大；宽屏不变。L0。

## [0.4.41] - 2026-11-10

- `cellvotes` 三处陷阱（PATCH，A31 11-10，ai-team 审视 §四-1~3）：`draft --from-kv` 按格号读到 0 票自动改读条目票，仍为 0 则报错退出；`--pack` 出单版包缺页时核格位退回主产物；`write` 缺 `--batch`/`--reviewer` 报缺哪项并以退出码 2 退出。L0。
- `swap run` 加 `--ack-unlanded-votes <原因>`，透传 auto_cycle（cv 同步加参数）→ proof_cycle apply（PATCH，审视陷阱 4，ZM 转）。L0。

- 统一「同一个字」判法（PATCH，A31 11-10，ai-team 字的等价与归一审视）：新增 `guji_manager/charnorm.py`（`CharNorm.same/canon`、`load_norm(book)` 读书级 codepoints，读不到按字面比）；`swap/resolve.resolve`、`booktext.merge_chars／protected_cells／ledger_check`、`overlay_edits.overlay`、`apply_pending(current=)`、`web_votes.triage／same_verdict`、`cellvotes draft` 都接受 `same=` 并在 `swap book-text`／`cellvotes draft` 里传入，别／別 这类归一后同字不再算冲突、机器改字、推翻旧裁。不传 `same` 行为与旧版一致。测试 `tests/test_charnorm.py`。L0。

## [0.4.40] - 2026-11-10

- `swap book-text` 修隐患（PATCH，A31 11-10，专家审 v0.4.39）：校验器不认 lineage/ 时退回不带表落文本，原先 `rmtree(lineage)` 会把同版本目录早先已提交的对照表一并删掉；改成只删刚放进去的那张（`drop_stored_table`）。L0。

## [0.4.39] - 2026-11-10

- 新增 `guji swap finish-merged`（R8，PATCH，A31 11-10，ZM 答复）：`swap book-text` 把对照表存进 book-text `lineage/revisions/<册>-<run>.tsv`；合并后收尾出旧格号 redirect 表、对照表里改号格上的无锚人裁 recheck 清单、metrics.jsonl。L0。

- `guji swap book-text`：cord 经 cv `republish.copy_cord_for_site` 换到网站页图坐标再落（与 swap run 自动路径同口径，换过图源的书不再拷原坐标）；R1 闸用换好的 cord 比（PATCH，ZM 11-10）。L0。

## [0.4.38] - 2026-11-10

- `guji swap book-text` R1 前置闸与 R7（PATCH，A31 11-10，coordinator 转 ZM）：`--glyph-db` 给字形库就核「刻例格键须都在新包里」，不在则停 `r1-stop`（改号待核数只报不停）；1.x 推 `swap/<册>-1x` 后自动开草稿 PR（`gh`，`--no-pr` 关）。L0。

- `guji swap book-text` 守卫补齐（PATCH，ZM 11-10；#478、#479）：①人裁账平——有效人裁与 `char-edits` 手改经对照表换到新格、按人裁最高判字，旧格被删或新包与人裁冲突就停（原先就不同的多为异体／归一，只报），1.x 册取不到人裁事件也停；②专名守卫加 `decomposition`／`targets`／`level`／`coarse`／`note`、条数、「被切短」（少的字数超过锚区间里被删格数就拒写，A33 建议）。人裁改走 `_cv` 门面。L0。

## [0.4.37] - 2026-11-10

- `guji swap book-text`（PATCH，ZM 11-10，sheldon 同意；#472）：格号变动（增删格、改号）落 book-text 只走一条路——新旧 cord 框 IoU 出旧格→新格对照表，判字、挪标点专名、守卫都认它；swap run 不再报 need-A33。配套 cv republish（cv#1381）。L0。

- char_card 1.6.0（MINOR，人审页线 11-10，用户 Sheldon 要求）：①**只有难认字页**的格带**整列图**（低把握页不带，Sheldon 11-10 定，照原样一格一卡）（本格红框）、**左右邻列图**（折叠）、**同列 ±8 格上下文**（机器字＋整理本字），items 可带 `col_img`／`nb_imgs`／`ctx`，由新命令 `review-pages hard-items`（`crop.column_images`）从 cell_shrink＋页图＋包 seed_admit／align_ref 生成；②每格加「不入库」勾选框（定字照记人裁，格文档带 `no_glyph_lib: true`，`expand` 输出同字段，事件 payload 照写 `no_glyph_lib`，route／glyphdb_admit 已认）；旧本机暂存键（1.4/1.5）兜底。L0。

- 冷启动高/低把握两张页固化（MINOR，人审页线 11-10，用户要求）：`review_pages/cold_start.py` 与 `review-pages cold-items`／`cold-pages`：按 5b 领先量、cov、库例数把「库缺样本」格分高把握（带「本页其余都对」）与低把握（一格一卡、没点不算对），一条命令出页；char_card 模板不变（1.5.4）。流程见 `doc/01-粗校/开书/冷启动快审入库.md`「高把握／低把握」一节（PR #412）。L0。

- 新增 `guji closeout lib-disagree <产物包目录>`（MINOR 以下按 PATCH 记，ZM 11-10，缺省不跑）：出单前复核，列出「放行字＝整理本字、库首位是另一个字且 cov≥0.97、非人裁、不在已声明字组／异体里」的格，写成 `--recheck` 清单交 `republish.py`。不改 cv、不改产物。L0。

## [0.4.36] - 2026-11-10

- `guji pending --kv`：改条目、导出、`db sync` 后把整张单直接写网站 KV（`/api/pending`，读者约 15 秒内可见；撤下一格、加一格不再等 proofing-sync 发 COS 和清 CDN）；单里图不在 COS、没令牌或写失败时自动退回 `--sync`。需网站 kaiyuanguji-web `/api/pending` 上线（PATCH，A31 11-10，sheldon 定）。L0。

- `cellvotes draft`：网站新人裁直接覆盖旧人裁（不再挂起要求回网站复审；没给字的票不盖旧裁的字）；「无字」票缺省就写（`--no-none` 才挂起）（PATCH，ZM-殿本二册 11-10，sheldon 定）。

## [0.4.35] - 2026-11-10

- 发版（PATCH，A31 11-10）：从 dev 切，含待审条目化 #454、#455、#456（sheldon 11-10 定）与 A34 的 resolve 认「不是字」、A23 的撤库重审事件。配 cv ≥ v0.6.37。

- 待审条目（一格一条，PATCH，A31 11-10，sheldon 定）：`review/pending_items.py` 条目日志 `feedback/lists/pending/<书>/<章>.items.jsonl`（只追加，`guji db sync` 按追加合并）；`guji pending ls/show/withdraw/restore/note/set/add/resolve/import/reconcile/export`；reconcile 先按图块指纹、再按格号认，只动有变化的，人工撤下的不放回，格号对上指纹变了记 `fp_changed`；整张 pending.json 从条目导出（每格带 `id`／`ver`，条目自带的字块图并进 `sprites[]`）；`cellvotes draft --items` 落网站按条目记的票（换成条目现在的格号），write 后条目标已裁。L0。

- `swap/resolve` 认「不是字」：`resolve(new_not_char=True)`（cv#1358 列端框线格 `frame_line`）无人裁→`NOT_CHAR` 删格放行、有人裁→`PROTECTED_CONFLICT`；`detect_flaws(not_char=…)` 不把它们算字丢失。swap release 待建清单记下接线（PATCH，A34 11-10，A31 请）。L1。

- 库内刻例审阅卡撤库要求重审（PATCH，A23 11-09，Sheldon 定）：`review-pages pair-events lib_audit` 出的 evict 事件带 `review: true`、`char_self`，cv seed_admit `evict_review` 闸据此把这一格文本撤下、退回人审；待审原因 doubt `evict_review` 归 seg_defect、细分 evict_review。L0。

## [0.4.34] - 2026-11-10

- 发版（PATCH，A34 11-10，A31 请）：从 dev 切，含 #445；`doc/04-反馈迭代/全流程与覆盖优先级.md` 一·二与 5.3 并入 11-10 新规矩（待审且首选字≠现行字时文本不动，等人裁；撤库重审格同样保持现字）。

- 待审格现行有字则文本不动（PATCH，A31 11-10，sheldon 定）：`apply_pending` 加可选 `current`，单上格（review≠human）现行已是字、导出字不同时写回现行字（计 `held_current`），现行是 □ 才写首选字；`swap/resolve` 待审且首选字≠现行字新增 `PENDING_KEEP`（原按机器改字放行）。L1。

## [0.4.33] - 2026-11-10

- PATCH（A31 11-10，用户定删 book-text 各书 CHANGES.md）`opinions revise／auto prepare／revert` 把 bump_original 打印的「版本记录」行写进提交信息，`auto finish_pr` 不再补 #TBD；`opinions versions` 改从本地 book-text 的 git log 读版本记录并和已存的 text_versions 合并（旧 CHANGES.md 还在时照读）；`tools/开书/出v01.py` 改打印版本记录行。需 book-text 同名 PR 一起上线，必须先于它发版。

## [0.4.32] - 2026-11-10

- 发版（PATCH，A34 11-10，ZM 请）：从 dev 切，含 #436。

- 修：收尾锚点检查（`closeout/anchors.py` 的 `CELL_RE`）丢了双栏格的 a／b 后缀，`88:6:15b` 写成 `88:6:15` 上单，网站找不到格、无图、按邻格推框错位（殿本 vol01 001-r13 有 7 格）。

## [0.4.31] - 2026-11-09

- 发版（PATCH，A34 11-09）：从 dev 切，含 book-text 只录首选字的导出改动（#429）、A31 的 exit-check E3（#432）。

- `exit-check` E3（decision.json 存在）改为恒「不适用」（PATCH，A31 11-09，book-text 只录首选字，不再录 decision.json）。L0。

- `formats/guji_char_cord.apply_pending` 改口径（PATCH，A34 11-09，sheldon 定 book-text 只录首选字）：不再给 char 写 `pending_reason`（已有的一律去掉）；待审单上现字是 □ 的格写首选字（新增 `first_choice`：stale → 参校本 → lib_top → alt → ctx），去 lacuna；`$schema` 按实际写法取最低版（新增 `char_schema_for`，不再写 v0.4）。cv `export_guji_format --pending`、`republish.py` 入库调用不用改参数，打印的「待审原因 N 格」现在是写首选字的格数。L1。
- `swap/resolve` 加待审口径（PATCH，A34 11-09，sheldon 定）：待审格 book-text 显示首选字，首选字与现行一致则文本不动、只多一张待审单；□ 只给真阙文。
- 新增 `guji_manager/swap/resolve.py`（PATCH，A34 11-09）：重切发布批的覆盖优先级纯函数（人裁 > 机器新结果 > 现行机器字；无人裁机器改字默认放行，退回 □ 进复审单）与机器错字检测。尚未接命令。L0。
- `guji code check` 不查书仓 `code/tests/` 的 import（PATCH，A20 11-09）：本书测试要借 cv 仓 `tests/helpers`，不进指纹。L0。

## [0.4.30] - 2026-11-09

- 发版（PATCH，A31 11-09）：从 dev 切，含 GUJI-764 修复（#416）。

- `glyphdb_admit` 人裁同字升级（PATCH，A31 11-09，GUJI-764，QTW 报）：库里同一格已有同字 auto（provenance 非 human）刻例时，人裁 confirm 原先被主键幂等闸挡掉、记 skipped、库里仍是 auto；现在同字也撤旧再进（计 updated），并删掉这次撤旧留的 `evictions` 行（升级不是撤库）。字不同、已是 human 的路径不变。L0。

- 跟 cv 缺省实现改名（PATCH，A20 11-09，cv#1327 起 `books/siku_zongmu` → `impl/keben`）：控制台门面、`_cv` 兜底表改写新名，取不到时退回旧名（新旧 cv 都能用）；搬来的测试经 `tests/from_cv/cv_paths.keben()` 取模块。L0。
- `guji code`（PATCH，A20 11-09，cv v0.7.0 书级代码）：`status／release／verify／check` 管书仓 `code/`（出 `releases/k<N>.json`、比工作副本、查 import 越界）；产物包标签在钉了模型、有书级代码时接 `-m<N>`、`-k<N>`（没钉写 `-k-<摘要>`），manifest `versions` 记 `model`、`code`、`code_digest`、`code_commit`；都没有的册标签不变。需 cv 含 `core.book_code`（cv#1326）。L0。

- 字形库导出缩水闸（PATCH，ZM 11-09，用户要求）：`datastore/workcopy.py::_export_if_changed` 导出 glyph.db 前备份数据目录里的字形账本，导出后任一账本行数归零或不足原来一半就还原并停下（`db sync`／`push` 都经过它）；防止 `db pull --no-rebuild` 之后本机是空库、sync 把中心库字形表清掉。确要缩小设 `GUJI_ALLOW_GLYPH_SHRINK=1`。不动产物、指纹（L0）。

- `guji opinions ingest --channels charfix,span`（PATCH，A34 11-09）：只入指定渠道，其余（如精校票 cellreview，走 cellvotes）留在来源里不动。原先入池命令不分渠道，夜间修订流程一入池就把 300 多条精校票带进来。缺省仍全入。不动产物、指纹（L0）。

## [0.4.29] - 2026-11-09

- 发版（PATCH，A32 11-09）：从 dev 切，含 #407。
- 出卡把「排除名单上没人看过」的格放回待审（PATCH，A32 11-09，A31 要求，#407）：`review/cards.py` 的出卡闸原先挡掉全部排除名单格；现在 reason 不是 `human:*`、也没有人给的字／判残的格（管线 `gate:crop_defect` 等，文本里整格掉字）照常出卡，口径同 `pack_stats.is_pending`。配套 cv `pending_list.py`、`sprite_build.py`（cord 无框的排除格按同列邻格估框并写 `box`／`box_est`）。不动产物、指纹（L0）。

## [0.4.28] - 2026-11-09

- 发版（PATCH，A31 11-09）：从 dev 切，含 #402、#403。
- 包口径人审率对齐线上单（PATCH，A31 11-09，#403）：排除名单上 `human:` 开头的格，以及格上已有人裁事件的格（网站投「切坏」不进排除名单），都不算待审；管线自己排除又没人裁过的格仍算。总目第一册 g21w9 从 19 格降到 5 格（141:1 五格，管线排除、没人看过）。只改看板统计，不动产物、指纹（L0）。
- `closeout.plan.stamp_pending`（PATCH，A32 11-09，方案 8.9）：出单时按新 char＋book-text 里的标点／专名现算 A01／A02 并写进待审单，供 cv `republish.py` 调用；A03 要比对 book-text 里 char 新旧版，出单时算不出，文本推 dev 后用 `guji closeout derive`。不动产物、指纹（L0）。

## [0.4.27] - 2026-11-09

- 发版（PATCH，A31 11-09）：从 dev 切，含 #399。
- 包口径人审率不再把「排除名单上人已定过」的格算待审（PATCH，A31 11-09，用户定，#399）：切坏／裁坏格人已给字（`evidence.human_char`，文本层照出）、人判残／非字／图形的，`pack_stats.is_pending` 判不待审；没人给字的排除格仍算。总目第一册 g20 包 252 → 47 格。只改看板统计，不动产物、指纹（L0）。

## [0.4.26] - 2026-11-08

- 发版（PATCH，A31 11-09）：从 dev 切，含 #393（待审原因 A01–A03）、#395（`guji closeout`，夹注 a／b 格号修补）及下列各条。
- 标 main 后收尾 `guji closeout` 和换单叠改字（MINOR 新增命令，A32 11-09，方案 `ai-team domain/CV/质检/重跑轮次/标main后自动收尾-方案.md` 八节 8.8／8.9）：不另建余项表，对不上的锚点就是待审格，原因 A01 `anchor_miss`／A02 `add_del`／A03 `anchor_drift`（#393，deferred、不算人审率），一格多因主因不变、其余放 `pending_reason_also`、旧新锚放 `pending_reason_detail` 的 `anchor=` 段。新增 `guji_manager/closeout/`：`derive`（按当前 book-text 现算 A01–A03，不写清除事件，重挂后自然消失）、`anchors.stamp`（先清后写，幂等）、`redlines`（人裁丢失>1%、锚点余项>15%、报错／字形库 verify 不过）、`stats`、`writeback`（dev 上机器错位锚点的三条件自动写回，缺省只出计划）、`remap_lib`（调 book-text `remap_anchors.remap_data`）；`swap.py` 改成包 `swap/`（行为不变），新增 `swap/overlay_edits.py`（换单先叠人工改字再核对位，永不原样导出）。不动产物、指纹（L0）。
- `cellvotes draft` 增加票的去向分流（PATCH，A34 11-08，Sheldon 定：所有投票结果写中心库，切分线自己按批次找）：除原有输出外，多出 `route.md`（改文本批／切分类／无字／挂起各几格，切分类按页汇总）和 `structure.tsv`（页、列、格、类、页面显示字、备注，切坏无字、错位、破损、带备注的看不出），交切分线用；不改落票逻辑、不动产物、指纹（L0）。
- 任务库连接数满时退避重试（PATCH，A30 11-08；worker-13 重起报 `too many connections for role jobs_rw` 直接退出）：`jobsdb.connect` 遇到角色连接数满（SQLSTATE 53300）随机退避重试最多 8 次（单次最长约 60 秒，`GUJI_JOBSDB_FULL_RETRIES` 可调），别的连接错误仍短重试 10 次。不动产物、指纹（L0）。
## [0.4.25] - 2026-11-08

- 中心库备份大文件切片上传＋失败重试（PATCH，A31 11-08，Sheldon/协调者定）：`datastore backup` 把整表 gz 一次 PUT 上传，`files` 表压缩后 220 MB 被边缘掐断（`Connection reset`），备份连续失败。现在 `upload` 把超过 64 MB 的文件切成 `<表>.copy.gz.partNNN`，清单该表记 `parts`；单个文件上传失败重试 4 次；`fetch`（含 `restore-check`）按 `parts` 拼回，旧备份（无 `parts`）照读。不动产物、指纹（L0）。

## [0.4.24] - 测试中

- 存包时随包写人审率 `pack_stats`（PATCH，A31 11-08，Sheldon 定：数据随 pipeline 跑完自动更新，网站直接读中心库）：整册存包成功后按 seed_admit 数全册格与待审格，写进 `progress.volume.extra['cv.packs'][<包标签>]`（每册留最近 8 个）；标 main 钩子据此直接收一轮、`progress-sync --fix` 也优先用它；不连库、无 seed_admit、只打几步的包静默跳过，永远不抛。
- 后台看板自动对账 `guji-manager progress-sync`（PATCH，A31 11-08，Sheldon 定：看板必须自动更新到最新，不能靠手动）：对一遍中心库里的事实——线上单 rev ≠ 看板 `pending_rev`（重跑 cv `progress_report`）、`a31.main` ≠ `cv.pack`（取 ★main 包重算写看板）、已标 main 的轮次在「迭代轮次」里还是占位（`auto_round` 汇总）——落后的就补，幂等，可每小时跑；不带 `--fix` 只报告（有落后退出码 1）。同时：标 main 钩子 `push_pack_rate` 缺 ai-team 检出时改为自己浅克隆一份（原来静默跳过，11-08 第 6／7 轮包口径和轮次因此停在「待统计」）；`auto_round` 汇总后把占位的 `verdict=pending`／备注升成 main（原来永远停在待统计）。不动产物、指纹（L0）。
- 执行方成功存包后清本机该册的 `cache/<册>` 和 `products/<册>`（PATCH，A30 11-08，Sheldon 同意）：执行机磁盘被各册缓存和产物副本堆满（殿本工作区 14 GB，cache 7.3 GB、products 4.4 GB），剩余低于 3 GB 就不领单。包已推中心库，这两处可重建；`cache/_judge`、`cache/glyph-derived`、工作区仓、册 yaml、feedback、output 不动，失败单和没存包的单不清。`GUJI_JOBS_KEEP_ARTIFACTS=1` 关闭。不动产物、指纹（L0）。
- `_cv._FALLBACK` 补登记参校本属性三个名字 `RefProfile`、`load_reference_profile`、`ref_profile_lint`（PATCH，cv #1273 manager_api 新导出，test_cv_surface 红；A22 11-08）。
- 「整理本读不到」的页也算本就没参照（PATCH，QTW 11-08：全唐文 002 册里没写 references，208 页备注全是它）：并入 `ref_by_design`，同 #351 不判 S01／S02／R02。
- 本页本就没配参校本不判整页／整列对不上（PATCH，QTW 经 A31 11-08 报；用户 11-06/07 定待审原因改分类直接改）：全唐文 001–003 故意不带参校本，首跑约 1.9 万格被记成 S01。对位层 note 是「未配置整理本／未配置证人」的页，`Cell.ref_by_design`＝真，不判 S01／S02／R02，落 L04 `lib_unrecognized`（细分 `no_ref`，带 `lib_miss` 码的仍 `lib_diff`）。只改分类，不动产物、指纹。
- 新页型 `seg_cut` 1.0.0 人裁切线（PATCH，缺省不影响旧页；SJ 需求）：一格一段列图叠两套格网，点图画切线或标不切/看不出，结果带列图与页图坐标；CLI `build seg_cut`、`segcut-apply`。
- 带框重的字块不进字形库（PATCH，Sheldon 11-08 定；只在 `SELFCHECK_BOOKS` 开了 frame 的书，即殿本）：`glyphdb_admit` 人裁进库前按库里同字刻例比「端区比字身宽多少」（`seg_defect.lib_frame_heavy`），带框重的计入 `no_lib`／`frame_heavy`，格键与特征记进 `frame_heavy_keys` 反馈切分；库里同字不到 5 个照收。
## [0.4.22] - 2026-11-07

- `guji corpus pin` 崩溃（PATCH，A31 11-07 报）：`cmd_corpus` 读 `args.shift_book_ver`，parser 只有 `--book-ver`，一跑就 AttributeError；`guji recheck` 同病（读 `args.shift_book`，应为位置参数 `book`）。都是 #145 给 rekey-cells 加 `--shift-book` 时整词替换带坏的。改回后新增守卫 `tests/test_cli_args_guard.py`：每条子命令处理函数读的 `args.X` 都要是真 parser 定义过的参数。不动产物、指纹（L0）。

## [0.4.21] - 2026-11-07

- 第 7 轮冻结版（PATCH）：含 #297 S04 碎片格、#302 标 main 钩子找 guji、#304 #310 Z 类重分、#316 R01 图片格提示、#319 #321 字库类重分与私用码落 R01 等，均只改分类/工具，不改放行。

- 待审原因 Z 类「同字异形」折叠收窄（PATCH，A24 Z03 深挖；Sheldon 11-06 定改分类可直接做，合后经收件箱告知 A31）：折叠解法给字改用新增的 `Context.same_writing`（cv 暂归一表 `PROVISIONAL.forms` 并集＋宫宮），不再用宽异体表 `are_variants`（大／太、傳／傅、玉／王、戊／戌 都有边）；这些文意与字形路各执一字的格由 Z03 改落 Z02（三书 ★main 现算 Z03 247→236，Z02 +11，全唐文 Z03 11→2）。没给 `same_writing` 时退回 `are_variants`。只改分类、不放行。
- 待审原因 Z 类按「解法给出了什么」重分（MINOR，A24 Z 类梳理；Sheldon 11-07 同意，已经协调者通知 A31–A34）：新增 Z07 `group_unconfirmed`「形近字·差一路确认」（一个字、why=weak 或联合判共字组没表态，原落 Z01／Z02）；Z06 `group_form_open` 改名 `variant_form_open`、码 V02、归异体类（yaml renamed，旧名照读）；ref／coord_dissent 而参校字是〓的落 R01；复核 `group_flow_ref_dissent` 归 Z04、复核两字归 Z02、复核没字归 Z01；字组已定字（含解法全弃权的 keep）不归 Z；Z 类 detail 改写「组:lift|joint|review」。只改分类、不放行。网站、控制台 pendingReasons 副本要按 `--json` 同步。

## [0.4.20] - 2026-11-06

- 待审原因 Z02 `group_conflict` 分类（PATCH，A24；Sheldon 11-07 授权先改后通知）：`reasons._group_kind` 解法只差写法（`are_variants` 判同字异形：象／𧰼、寇／㓂、會／㑹）不再算 Z02，落 Z03（降审）或 Z01（Z05 已停用）；只改分类、不放行；没给 `are_variants` 时行为不变。
## [0.4.19] - 2026-11-06

- 待审原因 Z05 `group_weak` 停用（PATCH，A24 #285；Sheldon 11-06 定）：字组已定字（admit/keep/provisional）仍待审的格不归字组、按后面的原因落（L05、L04…）；why=ref_missing／solo_weak 落 R 类；其余并入 Z01。枚举与 yaml 保留，旧数据读得出，不再产出。只改分类，不放行。另含 Z06、R03 深挖文档（#292）。

## [0.4.18] - 2026-11-06

- 待审原因 L01–L03 边界（PATCH，A23 #287；Sheldon 11-06 同意）：刻例只算本书版本（`lib_own_counts`）；参校字本书库 0 例一律归 L01，1～2 例按机器字是否＝参校字分 L03／L02；leverage 里 L03 也按参校字并卡。P02 说明改写（#284）。只改归类，不放行。

- 待审原因 L05 `garble_gate` 要有整理本字（A24，Sheldon 11-06 同意）：`reasons.py` 无对位的糊格（框线碎片、并格、圈点）不再判 L05，落 R02 `ref_gap`；殿本约 −29、史記 −13、全唐文 0（★main 现算）。只改原因，不改放行。

- 待审原因 L05 `garble_gate` 深挖（PATCH，A24；Sheldon 11-06）：新增 `tools/l05_profile.py`（体检＋按 `rare_ref_coord_min_cov`／`rare_ref_coord_group_top` 离线回放，分 A1／A2／A3／B／C 五类）；`doc/01-粗校/待审原因/garble_gate/` 重写 README（判定条件、现状、五类配图）、流程与参数、benchmark。不改原因码、不改分类逻辑；对应 cv #1204（seed_admit 1.45，缺省关）。

## [0.4.17] - 2026-11-06

- 待审原因 L04 `lib_unrecognized` 理流程（PATCH，A23；Sheldon 11-06「理清整个流程、定 benchmark、下一本书能快速做」）：`pending_reason_detail` 改写成 `<细分>:<参校字>`，细分按 `ref_lib_coord` 逐关看哪一关没过（`lib_other`／`human_unbound`／`doubt_blocked`／`low_cov`／`near_rival`／`clear`，`reasons.lib_unrecognized_kind`）；yaml detect 文案改成与代码一致（兜底，不看刻例数与库认不认）；`pending-stats` 的 cells.tsv 末尾加 `detail` 列；新增 `review/vis_review.py`（看图裁定导出对照图与窗口、答案写成 vis-o1 裁定）。只改分类细节与统计，不放行、不改原因取值。说明见 `doc/01-粗校/待审原因/lib_unrecognized/`。

## [0.4.16] - 2026-11-06

- 待审原因 V01 `variant_pair` 收窄（PATCH，A31；A24 V01 深挖 11-06，#261）：只看整理本字与库首位或机器字的异体边，不再看前五里其它候选；边分型（cv `variants.edge_tier`）只认 T1／T2，T3（通假、形近、简繁）不算。只改分类，不放行；V01 预计 388→约 172，其余落 P01／P02／N01／L04。
- 人审页 `char_card` 1.5.4（PATCH 修 bug，A24；Sheldon 11-06 报「后台存档失败」）：逐格文档 id `c_<格号>` 里的 `#`、`:`、`+` 被后台库拒收（只认 ASCII 字母数字和 `_`），格号带 `#`（私用码页 `daizhige:U+EAC0#20-31-148`）时每一格都存档失败、只落在浏览器本地。改成 `c_`＋`safeId(格号)`；读回按文档里的 `id` 字段，不依赖文档名；已在本地点的结果加载后自动补存。普通格号（`vol01:5:2:10`）的文档名跟着变，老文档读回时不受影响（读的是 `id` 字段），但会补存一份新名的。

- review-pages 新页型 `ref_check`（整理本真错复核，A32 11-06，A31 定）：`ref-check-items`（待审格 → 带邻格条与裁图的 items，按 `ref_suspect` 排序 ref 最前）、`ref-check-apply`（结果 → 改字 tsv）；cell_pick 模板核对模式加「改作 库首位」按钮（`cell_pick` 1.2.0）。只读，不放行。
- 待审单加只读标记 `ref_suspect`（PATCH，A31；A32 D01 深挖 11-06 提）：出单时在本册整理本里比库首位字与整理本字放进这一格上下文（前一字＋X、X＋后一字）的相邻二字次数（整理本这一格自己不算），库首位明显更通顺写 `ref`（疑整理本错，人审页置顶），整理本更通顺写 `lib`（疑库错），分不出不写；出单统计记 `ref_suspect_ref`／`ref_suspect_lib`。只排序用，不放行、不改字、不改原因。

- 待审原因 N01 `near_form_guard` 收窄（PATCH，A31；A24 N01 深挖 11-06）：只留库护栏 conflict／never_match，或参校字与机器字／库候选前三构成 cv 手工形近表 `NEVER_MATCH_FAMILIES` 里一对的格；仅疑问码 near_form（家族字碰巧在候选前三）的格改落 lib_sparse_dissent／ref_ocr_diff／ref_final_diff 等后续原因。只改分类，不放行；殿本 N01 预计约 273→24，L02、P01、P02 相应增加。

- `guji swap run` 开跑前和每批之间核数据目录有待收字登记表 `config/pua/glyph_pending_codes.json` 和语料 `corpus/daizhige/`（PATCH，A32，A31 11-06 要求）：缺了 R03 待收字会被统计成 R01、出单报告 `glyph_pending_registry_missing`＝1，缺就停下提示 `guji db pull`。

- 新增 `guji swap run`／`guji swap audit`：换单 driver（MINOR，A32，用户 11-05「讲一下换单…做得自动」）。每批 N 册（缺省 6）：`auto_cycle --no-publish` → `sync_workspace(no_glyph)` → 对这批 `proofing-sync only=` 发布并等跑完 → 逐册取线上 `NNN.pending.json` 核版本 → 核过的清掉本地产物包；开跑前、每批之间核字形库账本不空且不比基准少一成、磁盘 ≥3GB；全程 `GUJI_DB_NO_GLYPH=1`；状态写 `<工作区>/reports/_swap/state.json`，同一条命令断点续跑；need-A33／blocked 的册只记入状态并最后列出。
- 换单报告固定附「机器改字抽检表」（`machine_audit.py`，A32，A31 11-06 要求）：换单时机器无票改字（新字≠book-text 现文）按新字≠整理本字分 A（己已巳、日曰折叠组）／B（形近误读）／C（其它不同字，多为异体表漏）／D（整理本无字）四档，新字＝整理本与异体只计数；人裁定的格不算。每册在发布前（产物包清掉前）出数据，全批跑完写 `reports/_swap/机器改字抽检表-<时间>.md` 与同名 tsv；单独出用 `guji swap audit --books … -w … --book-text …`。

- 待审原因 P01、P02 改英文名（PATCH，QTW；Sheldon 11-06 嫌旧名看不出区别）：P01 `ref_replaced`→`ref_ocr_diff`（识别字与参校本不同：Step6 对位时识别字就≠参校字），P02 `ref_mismatch`→`ref_final_diff`（定字与参校本不同：对位相同、最后定字≠参校字），中文名、hint、说明文件夹跟着改。码不变；yaml 新增 `renamed`，`parse()` 和 `--json` 导出带旧名映射，旧单、旧事件照认。网站／控制台 `pendingReasons.ts` 副本要重新导出同步。

- 人审页 `char_card` 1.5.3（PATCH，A24；Sheldon 11-06 反馈）：样本没有本书切图（`img` 为空）时不再渲染空图，改显灰框「本书无切图（没对上 v2）」，其余（维基图、上下文、输入框）照常；存档键只看前两段，已点的不丢。

- 人审页 `char_card` 1.5.2（PATCH，A24；Sheldon 11-06）：难认字页每格「这格是什么字」和「认不出：部件／IDS」两个输入框常显，认不出的字可直接输入；输入即存，规则同前（填字＝改字，填部件＝认不出＋部件）。

- 人审页 `char_card` 1.5.1（PATCH 外观，A24；Sheldon 11-06 反馈）：①`--font`／`--font-dir`（cv 的 fonts/）把本页用到的字按 I.Ming→Jigmo 三档子集化成 woff2 内嵌，排在 `--font-glyph` 最前，不依赖外网；字体都没有的字页上改显码位（U+XXXXX），不留空白；没装 fonttools 时不嵌字体。②难认字页（`--no-rest-ok`）卡片改网格排（列宽 ≥250px，宽屏 5 列），卡头压成一行，上下文／说明字号再小一档，`per_page` 缺省 24（原 8）；存档键只看 tpl_version 前两段，已点的不丢。

- 新命令 `guji cellvotes rebase`（PATCH，A20）：页号格号不变的换图源（殿本四庫總目换文淵閣本）后，人裁事件锚里的框按页表 `from_rev.H` 换到新页、`source_rev` 改新 rev，出 `~r` 事件、待办清单和报告（只读，不写库）；旧页图 sha 与新页表 `from_rev.sha256` 对不上的不迁。逻辑 `feedback/source_rebase.py`，说明见 `doc/案例/殿本四库总目.md`。
- 人审页 `char_card` 1.5.0（MINOR 外观，A24，私用码映射第一步）：items 可带 `ref_img`（标准字形图，如维基 SKQS 僻字图）和 `ref_label`，格上与本书切图并排显示、各带小字；不带的格不变。

## [0.4.15] - 2026-11-05

- 人审页 `closeout` 1.2.0（MINOR 外观，QTW 替 A31 做；Sheldon 11-06 定收口口径）：去向只留三个——放行／留人审／算法再处理，缺省预选「算法再处理」；还有任何一格是「算法再处理」时页顶提示不能出 v0.1；选项说明、registry options 同步改；旧选项名（人审底／留后／精校待办／再处理）不再出现。同步改 S3、S4、人审页模板文档与 round_report 收口归宿文字。

## [0.4.14] - 2026-11-05

- 人审页 `closeout` 1.1.0（PATCH，QTW 替 A31 做；Sheldon 看收口单说「看不到图、不知道怎么选」）：`examples` 元素可带字块图 `{id, img, note?}`（按 cell_shrink 字框裁，用共用 glyphBox，下方标格号）；每个去向下面加白话说明（人审底／留后／精校待办／再处理，`opt_help` 可覆盖）。老格式（examples 为格号字串）不变。

## [0.4.13] - 2026-11-05

- 出单自检带框一侧提查全、分轻重（PATCH，A22；Sheldon 11-05 定「只接切坏，带框先调」）：`seg_defect.same_char_frame` 加「端区碎线」（端区里和字身分开的细碎截占宽 ≥0.15）；旗表加末列 `程度`（带框格墨宽比同字 ≥ `FRAME_HEAVY_W`=1.20 记「重」，其余「轻」，别的类空），meta 加 `frame_heavy`。殿本尺子带框中 27→48/86、误标 5→11；殿本 10 册看图单 150 块：端区碎线查准 0.58，宽比 ≥1.20 的 0.70，Sheldon 点名严重的 4 格全在「重」档。10 册带框 151→577（重 193）。带框仍只记旗不送审，清框／不进字库以后只管「重」。读旗表用 DictReader 的不受影响。
- 补回 `guji cache build-rare-index` 的命令测试（只动测试，A31）：cv #1053 搬命令时测试留在 cv，装了 torch 就红；搬到 `tests/from_cv/test_cli_build_rare_index.py`，桩改打在 `_cv` 门面上。

## [0.4.12] - 2026-11-05

- 待审原因、成因读产物认史記 `alt_cut` 备选列（PATCH，A22）：seed_admit `alt_cols` 里的列（读不到退回 align_ref 的）格号是备选切法的，`book_cells`／`book_causes` 原先照主切法的 align_ref `chars`／`coord` 按格号挂参校字，整列错位（如 02:106 第 6 列，备选多一个 -1 格，参校字全错一位）。新 `align_for_seed`：这些列丢掉现役对位字、改读 `alt_draft.coord`。史記 01–10 r12 main 包：参校字变 27 格（03:10 第 2 列 9、06:93 第 6 列 7、04:119 第 1 列 6、02:106 第 6 列 3 等），原因变 24 格。殿本没有备选列，不变。不动 Step、不改指纹。
- 终审 `is_ideograph` 补 Unicode 17 Ext J（U+323B0–3347F，殿本 r5 有真 Ext J 字），区段对齐 cv #1135 的 `vis_ruling`；部首区与表意描述符不算汉字（PATCH，A23；A31 要）。

## [0.4.11] - 2026-11-05

- 整页对不上 S01 的「弱证据格」一支要本列大多对不上（PATCH，A22；A31／SJ／A20 11-05 报史記 02:106、03:10 半色调页误归）：有参校字、机器字不同的格，只在本列一致率（本列含已放行格、有参校字的格里机器字＝参校字的比例）<0.5 时才算弱证据，同页这样的格 ≥10 才判 S01。`Cell` 加 `col_agree`，`book_cells` 按产物算；单上补的格没有列一致率，照旧。史記 01–10＋殿本 6 册现行 main 包模拟：S01 384→306 格，变的 78 格在 02:106、03:10、02:50、02:66（列一致率 0.6–1，对位对、只是认不准）和 vol86:152 第 2 列 1 格，改落 ref_replaced 35、lib_missing 21、ref_mismatch 11、garble_gate 7、near_form_guard 4；vol86:152 第 1 列（1/16 一致）仍是 S01。不动 Step、不改指纹；已出的单用 backfill_pending_reason.py。

## [0.4.10] - 2026-11-05

- 终审放行门槛加「选中的字必须是汉字」（PATCH，A23；史記 3 格放行了整理本缺字占位 ခ）：`core.gate_ex` 判 `is_ideograph`：ခ／〓／换行一律 `not_ideograph`；本书造字（私用区码如史記 U+EF6E、○）只在库里已有 >2 个样本（需 `--glyph-db`）且图一致证人成立时才放行，不再因「与参校本同字」放行。

## [0.4.9] - 2026-11-05

- 任务库去重认中心库 rev（PATCH，A31；11-05 史記 #831/#833 撞上，A30 查明）：spec 新字段 `db_rev`（进指纹），`guji job submit` 提交时自动填中心库当前 rev（连不上就不填并提示加 --again）。册 yaml 改了、spec 没变的单不再被判成重复。不给 db_rev 的老任务指纹不变。
- 待收字出单接线（PATCH，A24；承接 #192，A31 同意「窗口回查」方案）：`book_cells` 给整理本缺字格算前后各 20 字的整理本窗口；`reasons_for_pending` 加 `glyph_pending`（登记表，缺省读数据目录 `config/pua/glyph_pending_codes.json`（A31 定，不放语料版本以免动 corpus 指纹；读不到＝空表＝全走 `ref_lacuna`，和改前一样））与 `pua_resolve`（缺省用 cv `utils.pua_lookup.resolve_pua_code` 按窗口回查殆知阁源文件里的原码位 `daizhige:U+XXXX`；旧 cv 没有这个模块或源文件读不到则不回查），回查到的码在登记表里才记 `glyph_pending`，回查不到／没登记仍 `ref_lacuna`。不动 Step、不改指纹；登记表文件由 A31 推中心库。控制台待审卡（`stamp_cards`）暂不接。回查索引按语料目录缓存（同一目录只读一遍源文件）。**眼下只有殆知阁码（`daizhige:U+Exxx`）能经窗口回查落到格上，登记表里 114 个 `siku-qiefen-v2:U+F1xxx` 的图源码暂不起作用**（没有对应的回查途径）。风险：判成 `glyph_pending` 的格不派人审，回查错了会把格悄悄藏起来；`reasons_for_pending(stats=Counter())` 记 `glyph_pending_by_window`（按窗口回查判成待收字的格数），出单报告要单列，第一次上线抽 20 格看图。

## [0.4.8] - 2026-11-05

- 待审原因新增 `glyph_pending`「待收字」R03（PATCH，缺省关的新功能，A24；sheldon 11-05 定、A20 审）：整理本这位是私用码、且码位在私用码表里登记为「已判定待收」（没收进 Unicode、暂找不到合适异体）。登记表缺省空＝都不算，所以不登记就没有任何变化。待收字格**仍上单**（book-text 靠单写 `pending_reason`，网站凭它显示字图）；不派人审、不进大模型，靠下游按 `reviewer: none`、`route: deferred` 跳过，随 web／console 副本同步做（现在只有 iterate／leverage 认 route，出单、pending_route 都不看）。priority 49（先于 ref_lacuna）。`Cell` 加 `pua_code`（单上同名字段、产物 evidence.pua_code 都读），`build_context`／`reasons_for_pending`／`stamp_cards` 加 `glyph_pending` 登记表参数；登记表从哪读、产物里的 pua_code 由 cv fix_pua 那边接。detail 只写永久编号「来源:码位」（`daizhige:U+E123`、`siku-qiefen-v2:U+F1001`，两套码不一一对应，必须带来源）。占位码（以图代字，U+1001 等）属真图，不进待收字。`--json` 导出后 web、console、book-text 三份副本要同步，已出的单用 backfill_pending_reason.py。

## [0.4.7] - 2026-11-05

- 标 main 后先在后台看板「迭代轮次」占上这一轮（PATCH，A31）：包口径统计在标 main 的机器上跑不成（缺 ai-team 检出等）时，也写一条 `verdict=pending`、人审率待统计的记录，不再静默漏轮；统计跑成后 `auto-round` 照旧补全。与 `GUJI_AUTO_ONLINE_LISTS` 无关。
- `pending-stats` 按单上 `src` 单独计数（PATCH，A31）：`summary.json` 加 `by_src`，报告在原因表后列「同字对照自检（seg_selfcheck）N」（格已含在 seg_defect 里），单上没 src 的按 detail 前缀「同字对照自检：」认。待收字改走新取值 glyph_pending（A20 11-05），按原因计数。
## [0.4.6] - 2026-11-05

- 终审 `final-review finalize` 接册 yaml 的 `params.seed_admit.ruling_glyph_min_score/margin` 与 `ruling_ref_lead_min_unseen/oov`（PATCH，A24；A31 要，依赖 cv #1110）：图一致证人改判「首位、分 ≥ t、领先次优异字 ≥ margin」（折叠组 己已巳／日曰内不当竞争者；`cells.json` 新增 `glyph_cands` 前五按名次；没写 yaml 键＝旧口径，命令行 `--min-score`）。ref_lead 证人：选中字＝整理本字、且在 unseen（需 `--glyph-db`，库样本 ≤2）或 oov（需 `--cnn-classes`）层时，整理本字须首位且领先 ≥ 该层阈值，并与图一致证人同时成立才放行，否则 `ref_lead_fail`；不单独放行；逐格结果多「证据」列（`ref_lead:层:领先量`），裁定 payload 带 `via`、`ref_lead`。
- 连中心库（Neon）时带 `application_name=guji/<谁>/<命令>`（PATCH，11-05 查「Neon 一直不休眠」用）：`pg_stat_activity` 里直接看出是哪个执行方／会话在连，不改任何行为。

## [0.4.5] - 2026-11-05

- 借库 `scope: human+auto`（PATCH，缺省关的新选项，A23；全唐文线提议）：人裁加看图确认过的自动刻例。依赖 cv 同名 PR（`BORROW_SCOPES`）。实测见 `doc/01-开新书/借库写法.md`。

## [0.4.4] - 2026-11-05

- 借库新写法 `glyph_lib.borrow: [{from, scope: human, pin: N}]`（PATCH，缺省关的新功能，A23；借库参照方案缺口 1、2）：`scope: human` 只借被借库人裁；`pin` 钉被借库字形库快照 g<N>（`pinned_lender_copy`，一次拼好不再连网），`borrow_fingerprint` 带记号，快照清单记 `borrow_how`。旧写法与缺省借法逐位不变。依赖 cv #1095（`borrowed_store`）。说明见 `doc/01-开新书/借库写法.md`。
- 局部改号表第二版（cv #1081）：认「新sub」列（夹注 a/b 可改）；多个旧格对上同一新格（多对一）表里放行，库里真有两个实例落到同一新 id 才拒（PATCH）。

- 评测注册表守卫登记 cv 新脚本 `eval_font_family`（PATCH，只动测试，A23；cv #1093）。

- 人审页 `char_card` 1.4.0 难认字页（PATCH，QTW，sheldon 11-05 反馈、A31 同意）：`--no-rest-ok` 时一格一卡、不合卡、去掉卡头改字（免得一改改整卡）；格上直接给「页上字对／切分有问题／不是字／看不清／认不出」按钮，认不出可填能看出的部件，存 `unknown:<部件>`，`expand` 出 status=unknown＋parts、notchar；items 可带 `seg_hint`（疑似切分）、`recut`（按新切分重裁）标在格上；页顶显示已标格数。本机暂存键兼容 1.3。

- `review-pages build char_card --no-rest-ok`（PATCH，QTW 提 #158）：难认字页没有「本页其余都对」，没点的格不算对，只存点过、改过的格；char_card 升 1.3.1。

## [0.4.3] - 2026-11-05

- 人审页 `near_pair` 1.0.1、`lib_audit` 1.0.1：字块图改用共用定框放大件 `glyphBox`（PATCH，A23；A22 #163 共用件）。

- 人审页新增两个页型（PATCH，A23，A31 11-05 同意；sheldon 11-05 定按 PATCH 发）：`near_pair` 1.0.0 形近字对比卡（两字各摆库里人裁刻例、待审格居中、A/B/都不是/看不清/切分有问题、可带 near_shape 差异区图）与 `lib_audit` 1.0.0 库内刻例审阅卡（按字头列刻例，改成/撤库/形近没错），都用 `_store.js` 逐项存档；`review-pages pair-events` 把结果转成 `glyph_audit` relabel／evict／near_form 与 `confirm` 事件（缺省只写说明文件，`--apply --batch` 才追加本机事件日志）。`build --exclude` 对这两个页型按组内的格/刻例撤。

- `review/seg_defect` 出单同字对照自检（PATCH，A22 长期计划 B1③，A20／A31 11-05 定方案）：加整册入口 `book_flags()`、CLI `--gate`（只出同字对照命中的 clipped／frame_residue，写 `<工作区>/reports/<册>/seg_selfcheck.tsv`＋`.meta.json`，meta 记参数与各页 seed_admit／cell_shrink 产物指纹，`meta_fresh()` 判过期）；补「偏高／墨宽＝带框」一侧 `same_char_frame`（归 frame_residue）；书级小表 `SELFCHECK_BOOKS`（按 book-text 条目 id，殿本、史記两项，缺省都不开，`review_kinds` 缺省只送 clipped）。`review/reasons.py`：单上 `src="seg_selfcheck"` 的格归 seg_defect，detail 写「同字对照自检：<seg_kind>」。不进任何 Step 的 code_deps。
- 修：`_cv` 里 RulingLog 等六个名字（feedback.rulings）误登记进了 `_LOCAL`（本包模块表），实际在 cv，导致 final-review 报「需要装 open-guji-cv」（PATCH，A31）；`test_cv_surface` 加守卫：`_LOCAL` 的名字必须有对应本包模块。

- 评测注册表守卫（tests/from_cv/test_eval_v2.py）登记 cv 的 `eval_fold`（折叠表辅助模块）与 `eval_ref_verify`（5b 验证整理本字，A23），修 dev CI 自 #157 起因这两个脚本没登记而红（PATCH，只动测试）。
- 人审页：字组抽样与私用码字形图（MINOR，A24，sheldon 11-05）：`pair_whitelist` 1.2.0——新增 `pair.py` 与命令 `pair-items`（每组按格号哈希稳定抽 30 格，带前后文、整理本字标【】）、`pair-apply`（结果→每组同字率＋可入白名单的组，门槛默认 30 格全同字）；模板逐格点同字/不同字/看不清、每组页尾显示同字率，结果文档加 marks/same/diff/unclear/judged/rate。`codepoint` 2.2.0——字体缺字（私用码）时候选可带字形图（组 `glyphs` 或 `rows[字].img`），标题、行首、「统一作 X」按钮都显示图；`cp-items` 认 groups.json 的 `glyphs`。

- 人审页补齐必备功能（PATCH，A31，sheldon 11-05；原记 MINOR，sheldon 定按 PATCH 发）：逐项存档通用件 `_store.js`（点一下就存、读回、how=click/page_ok、未确认项标出），`gold_sample` 1.1.0（切分错/看不清/库里无此字、整理本字入上下文、邻格条、按 kind 筛选、核对模式）、`codepoint` 2.1.0、`pair_whitelist` 1.1.0、`seg_cause` 1.1.0、`char_grid` 1.2.0 改点即存；新增 `closeout` 1.0.0 收口单；`expand` 带 kind；新增 `unconfirmed`、`closeout-sum`，`cp-apply --items`；下游（cp-apply、ledger、char pull）只认已确认。
- 人审页模板库新页型 `glyph_quality` 1.0.0（PATCH，新增页型与命令，A22，A31 11-05 转）：字块质量看图，单块或同格新旧两版同倍放大并排，点干净/带框/切笔/看不清，存档用 `_store.js`（项 id＝格号|sha，点即存、读回、how=click/page_ok）；`build glyph_quality` 直接吃 dataset 金标信封（`--root`、`--all-crops`、`--box`），新命令 `gq-apply` 出标签 jsonl 或回写信封；`--exclude` 认带 sha 的行（按块撤）。`_common` 加共用放大组件 `glyphBox`/`glyphPair`（固定框放大、多块同倍并排）。

- 后台「迭代轮次」（PATCH，A31，sheldon 11-05）：`iterate push-rounds`（回填）、`round-report --push-progress`（验收后写一轮）、`iterate auto-round`（从各册★main 包口径汇总一轮）；标 main 的钩子在包口径写完后自动接 `auto-round`，每标一册更新一次该轮（包标签无 `-rN` 段的不自动收）。人审页 `char_card` 1.3.0：每格多路候选＋来源；`_common.js` saveDoc 把文档 id 编成 ASCII。

- `guji db push`／`guji db sync` 加 `--no-glyph`（或环境变量 `GUJI_DB_NO_GLYPH=1`）（PATCH，A32，用户 11-05 同意）：这次不碰字形库——不导出 glyph.db、`output/glyph_store/` 下的文件不推、基准里的记录原样留、sync 也不落库。换单、批量发布这类只改待审单的流程用它，字形库账本就绝不会被它写到（11-04 字形账本被清空事故的根治，配合导入侧「账本被清空」拒推）。`workcopy.push`／`sync` 新增 `skip_prefixes`。

- `guji rekey-cells glyph-db` 认 A22 局部改号表（`册 页 列 旧格 sub 新格`，只列动了的格；加 `--shift-book <册>`，可选 `--rekey-note`）：表里没列的格不动，`?` 的停放，改键批次名与换图源那次分开判幂等。用于殿本抬头漏认（cv #1076）改格号（PATCH，新增可选项，旧用法不变）。

## [0.4.2] - 2026-11-05

- 任务库：空闲执行方不再碰 Neon（PATCH，用户 11-05 定「job 彻底从 Neon 撤掉，不要有进程不断 query」）。原先每个空闲执行方每 5 分钟把看板写进中心库 `progress.metric`，约 40 个执行方合起来每 8 秒一次，Neon 永远不休眠；现在空闲只连任务库，看板在领单、收尾、心跳（跑单中）和 `guji job submit` 交单时更新。

- eval：登记三书人裁冻结金标的 7 个评测（`db_match_books`、`match_pairs_{siku_v2,shiji,qtw}`、`rare_{siku_v2,shiji,qtw}`），集在 open-guji-dataset #64，脚本在 cv #1069（PATCH）。
- final-review：`finalize --book-yaml` 读 `params.seed_admit.ruling_override_groups`（cv #1064）作越过参校本白名单，与 `--whitelist` 不一致拒绝（PATCH）。

- 人审页模板库页型 `codepoint` 升 2.0.0（PATCH，全唐文码位线，总览 11-05 转 A31）：换专用模板 `codepoint.tpl.html`（按组看图定夺：每字一行原书字块＋码位、已认/整理本数；统一作某字／分开·互认／分开·不同字／合并到别的字，未选的组挡住下一页）；新增 `review_pages/codepoint.py` 与命令 `review-pages cp-items`（groups.json → items）、`cp-apply`（结果 → codepoints 片段＋双向 follow_ref＋不同字/未定清单）。
- final-review：参校本字取 align_char，缺时退回 cells.tsv 的 ref 列（PATCH，A24 反馈）。

- 新增 `guji-manager iterate` 子命令组（PATCH，A31，用户 11-05 定降人审迭代框架）：`round-report` 轮报告、`gold` 金标登记与校验、`audit` 滚动抽检台账、`leverage` 杠杆排序、`freeze` 三书冻结日历；`pending-stats` 的 cells.tsv 末尾追加 `ref`、`top` 两列。文档 `doc/02-粗校/轮报告与验收工具.md`。
- 一天做完一本书的自动化 P5／T2（PATCH，新增命令，A31，sheldon 11-05）：`guji-manager suggest`（诊断信号→A 档开关建议，点头后 `--apply` 文本追加写册 yaml、核合并结果、不覆盖已有键）；`guji-manager final-review`（殿本 r4 的 build／finalize／write_rulings 抽成跨书命令：run 选格＋取窗口候选＋按类 Z/N/L/P/D 分批出 A/B 判读会话清单，status 核齐，finalize 门槛＋金标，write 金标 0 错才写 ctx_ruling）；`pending-stats` 的 cells.tsv 末尾加 ref、top、tok 三列；`_cv` 登记 RulingLog 等六个名字（`_FALLBACK`）。文档 `doc/02-粗校/终审判读与开关建议.md`。

## [0.4.1] - 2026-11-05

- 执行方自更新修复（PATCH，A30）：`_RUNNER_PATHS` 去掉拆分 P5 后已不存在的 `open_guji_cv/jobs`（否则 `_runner_outdated` 永远判不出 cv 侧更新）；自更新 re-exec 把老入口 `-m open_guji_cv.jobs` 换成 `guji_manager.jobs`（`_reexec_argv`）。

## [0.4.0] - 2026-11-05

- 拆分 P6 收尾（MINOR，A31，用户 11-04「继续 都做完」，计划里 P6 即发 0.4.0）：控制台门面搬来 `guji_manager/console_api.py`（179 个名字，cv 的与本包的照旧惰性取；cv `open_guji_cv.console_api` 改成转发到这里，guji-console 换 import 后删）。cv 那边 `cli_v2`、`manager_api` 归 pipeline、去掉 `MANAGER_CLI_MODULES` 过渡件，守卫的 pipeline→manager 存量清零——**cv 里已没有 manager 一侧的代码**。Wiki 已按 v0.4 重改（重画分工图；全景、安装、任务库、产物包、待审原因页按 0.3.1–0.4.0 改）；README 现状改写。

## [0.3.4] - 2026-11-04

- 拆分 P5 底层（PATCH，A31，用户 11-04「继续 都做完」；归属照 11-04 决策卡推荐项「读的归 pipeline，写的归 manager」）：从 cv 搬来 21 个模块——`datastore` 除取件 `client` 外全部（connect、gitsource、importer、materialize、neonapi、packs、pull、r2、scope、sources、workcopy、wsbridge，连 `schema.sql`）、`feedback` 的消费者一组（consumers、routes、collate_consumers、glyph_audit）、`gold.atomic`／`v2_align`、`eval.round_check`、任务库存储（`jobs.spec`／`store`／`jobsdb`，连 `schema.sql`）。新增 `ops/model_upload.py`：模型、字体、底库语料往 R2 上传从 cv `ops/model_blobs` 拆来（取件留 cv），`guji model upload`／`font upload`／`corpus upload` 改用它。Step 读人裁用的 `verdict_store` 已在 cv `gold.store`，`_cv` 经 `gold_store_verdict_store` 取；`feedback/__init__` 照旧登记消费者与路由表。`_cv` 新增 98 个名字。命令与参数不变。测试 41 个文件搬到 `tests/from_cv/`（与前几批同名的另存 `*_p5.py`）。cv 那一半等本版发出后再合。

## [0.3.3] - 2026-11-04

- 拆分 P4 中层（PATCH，A31，用户 11-04「继续 都做完」）：从 cv 搬来 31 个模块——`ops` 剩下的（prep、glyph_snapshot、corpus_pack、central_glyph、cache_verify／cache_warm、emb_pack_build、rare_index_build、rerun_stale、page_kinds_report、products_diff、pack_purity、glyph_release_gate、exclusion_rebind、exp_record；model_blobs 留 cv）、`render.overlay`、`review.verdict_view`、`feedback.vision`、`exp.compare／labels／stats`、`jobs.perf_push`、`cli_products`（products）、`cli_perf`（perf），以及从 cv `cli_v2` 拆出的 `cli_runs`（rerun、pagekinds、cache、product）。命令与参数不变。新增 `hooks.py`，经入口点 `guji.hooks` 给 cv 的 `guji` 登记四个钩子：startup（派生缓存取件器、耗时推任务库、步内计时）、prepare（开跑前备钉版字形库／模型／语料、预建 Step5-b 模板索引）、finished（整册跑完自动存包、提醒没存包）、status（收尾闸、裁放不一致、看图待审、没存包）——原先都夹在 cv `cli_v2` 里。`_cv` 新增 102 个名字（`datastore.workcopy.read_state` 叫 `workcopy_read_state`，避开 `exp.runner.read_state`）。测试 25 个文件搬到 `tests/from_cv/`（与前几批同名的另存 `*_p4.py`）。cv 那一半等本版发出后再合。

## [0.3.2] - 2026-11-04

- 拆分 P3 jobs（PATCH，A31，用户 11-04「继续 都做完」）：任务库的执行方与命令从 cv 搬来 `guji_manager/jobs/`（runner、cli、board、notify、exit_trace、`__main__`；spec、store、jobsdb 仍在 cv，经 `_cv` 取）。`guji job` 由本包提供；执行方改为 `python -m guji_manager.jobs work`（cv `scripts/guji_jobs.sh` 同步改，老命令行 `python -m open_guji_cv.jobs` 在 cv 留转发）。执行方空闲换代码时除了 cv 的 runner 检出，也看本包检出（ensure_manager 管的那份，`GUJI_MANAGER_DIR` 缺省 /opt/guji-manager-seed）是否落后 main，落后就切到 main 再 exec；开发机自己的检出不动。15 个测试文件搬到 `tests/from_cv/`。

## [0.3.1] - 2026-11-04

- 拆分 P2 第四批（PATCH，A31，用户 11-04「继续 都做完」）：cv 里已没有别的模块依赖的 manager 一侧代码 118 个模块（约 3 万行）整批搬来，按原路径放：`review`（除 verdict_view）、`feedback` 生产侧、`eval`（除 rulers／colgeom／round_check）、`exp`（除 compare／labels／stats）、`formats`、`render`（除 overlay）、`snap`、`ops` 大部分、`report.html／run／progress`、`gold.transfer`、`datastore` 的 backup／spreads／verify／source_xform，以及命令模块 `cli_close`（close-check、exit-check、audit、char-diff）、`cli_db`（db）、`cli_glyph`（store、recheck、glyphlib、rekey-cells、promote、corpus）、`cli_glyph_db`（glyph-db）、`cli_model`（model、font）。命令与参数不变。用 cv 留下的东西一律经 `_cv`（新增 270 个名字）；已搬来的名字进 `_cv._LOCAL`；按 `__file__` 找 cv 仓的改用 `_cv.cv_repo()`（顺修第三批 `cli_ops`／`cli_feedback` 里默认仓根指到本仓的错）。测试 101 个文件搬到 `tests/from_cv/`（借 cv 的 conftest 与 helpers，cv 要可编辑安装；CI 改为检出 cv dev 再装）。`review/pending_reasons.yaml` 进 package-data。cv 那一半等本版发出后再合。

## [0.3.0] - 2026-11-04

- 拆分 P2 第三批（PATCH，A31）：从 cv 搬来 4 个命令模块、15 条命令——`cli_exp`（exp）、`cli_ops`（snap、archive、release、deploy）、`cli_feedback`（events、gold、batch、label-batch）、`cli_eval`（eval、check、groups、cards、progress、collate），以及 9 条命令层测试（其中 4 条 `guji snap` 的经 cv 的 `guji` 入口跑，夹具照抄 cv）。参数与 cv 逐一相同；底下逻辑仍在 cv，经 `_cv` 取（新增 73 个名字，整模块导出用「包_模块」名，如 `snap_pack`）。cv 那一半等本包发版后再合，在那之前 cv 自带的同名命令优先、本包这份不生效。
- pending-stats 加新书体检（MINOR，A24，sheldon 11-04 定形近字长期计划 G1）：报告新增「零·二、诊断信号」一节，按待审原因分布给方向（版式为主、借来的字形不像、字组弃权、字对、符号位、遮挡、写法待定、缺字、极难形近、刻例太少），每条带依据、往哪努力、难度档 A／B／C 和谁做；`summary.json` 加 `signals`。纯函数在 `guji_manager/diagnose.py`，阈值是殿本 r4、史記／全唐文 11-02 定的经验值。框架见 ai-team `domain/CV/规划/形近字领域-长期计划与总览-草稿-2026-11-04.md`。

## [0.2.1] - 2026-11-04

- 成因码细分改名（PATCH，A31，sheldon 11-04 定）：待审单的 `cause`／`cause_detail` 改名 `pending_reason_cause`／`pending_reason_cause_detail`（pending_reason 下的细项），`cls` 不再出单；taxonomy、pending-stats 先读新名、老单退回旧名；瘦单改按「没有 ref／ctx／库候选」判（原先看有没有 cls）。
- cellvotes draft 事件带待审原因（PATCH，A31）：草稿行写投票时那张单上该格的 `pending_reason`，单对不上或格不在单上写 `unknown`；码表经 `_cv.pending_reason_specs` 取（cv `manager_api` 同步登记）。
- pending-stats 按待审原因统计（PATCH，A31，sheldon 11-03 定 `pending_reason`）：报告新增「零、按待审原因」一节（码、名、去向取 cv `review/pending_reason.py`，没装 cv 只列英文名），`summary.json` 加 `by_reason`，`cells.tsv` 加 `pending_reason` 列；单上没有这个字段的格记 `unknown`。旧大类／小类保留过渡。
- 版本号规矩（PATCH，Sheldon 11-03「全部仿照 open-guji-cv」）：新增 `doc/版本号规矩.md`；分支改为 dev 集成、发版切 `rc/vX.Y.Z`、main 只接发版并在合并提交上打 `vX.Y.Z`；搬来 cv 的 `scripts/check_rc_target.py`（合 PR 前核目标分支）与 `scripts/check_release_tags.py`（发版后核 tag）及测试；新增 `.github/workflows/release.yml`（推 tag 自动建 Release、挂 wheel＋sdist＋SHA256SUMS）、`tests/test_version.py`（两处版本号一致）；CI 也在 dev／rc 上跑。Wiki 的 `m-vX.Y` 改写成 `vX.Y`（中转站只收 `vX.Y.Z` tag），Wiki 与文档里指向 `blob/main` 的链接改指 `dev`。基线 tag `v0.2.0` 打在 main `61cc28e`。

## [0.2.0] - 2026-11-02（基线 tag `v0.2.0` 打在 2026-11-03 main `61cc28e`，含其后的 Wiki 首版与全唐文工具）

- 新增 GitHub Wiki（源文件 `wiki/`，13 页，多用真截图与示意图）与 Action `wiki-sync`（合进 main 自动同步）。规矩：每升一次 MINOR 版，对照上个 MINOR 以来的 PATCH 整体重改 Wiki，MINOR 发版 PR 里写明「Wiki 已按 m-vX.Y 重改」。
- 拆分 P2 第二批：搬来 `cli_source.py`（`guji source`）、`cli_cellvotes.py`（`guji cellvotes`）、`cli_freeze.py`（`guji freeze`）与它们的命令层测试；底下的逻辑（`datastore.sources`、`feedback.web_votes`、`ops.freeze_register` 等）仍在 cv，经 `_cv` 取（`_FALLBACK` 支持导出整个模块）。版本升到 0.2.0，cv 的 `MIN_MANAGER_VERSION` 据此要求。cv 同日删除。

## [0.1.0] - 2026-11-02

- 版本升到 0.1.0：cv 的 `MIN_MANAGER_VERSION` 据此不认旧种子里的过期副本（云端快照 10-27 的种子带着当时的 opinions）。
- 拆分 P2 第一批：搬来 `opinions/`、`cli_opinions.py`（`guji opinions`）、`rules.json`（原 cv `config/opinions/`，现随包）与 `tests/opinions/`；用 cv 内部经 `_cv`（新增 data_home、central_data_dir、CentralError）。cv 同日删除并登记 `MOVED_TO_MANAGER`。`commands.run` 可不经 cv 直接跑本包子命令。`test_online_lists` 夹具顺带把 `push_pack_rate` 也换成空操作（#37 起测试会去连库）。
- 拆分 P0：加 CI `.github/workflows/test.yml`，推送／PR 时跑，另每天对 cv dev 最新跑一次。
- 拆分 P0：本包用 cv 内部一律经 `guji_manager._cv`（转 cv 门面 `open_guji_cv.manager_api`，cv #874；旧 cv 按兜底表直取），守卫 `tests/test_cv_surface.py`。`tools/` 下的一次性脚本不受限。
- 删掉 10-27／10-31 复制过来的 `jobs`、`opinions`（+`cli_opinions`）与其测试：复制后 cv 那份又改了十多次，这里的已过期，且 cv 自带的命令优先、这两份从未生效。改为每批搬迁当天 manager 新增与 cv 删除同时合（P3 再搬）。
- 新增 `guji-manager central-gc`（`guji_manager.central_gc`）：中心库定期清理，按保留规则（现行 main＋上一份 main、冻结、线上单所用版本、N 天内、排队任务要用）列出 R2 里可删的产物包；`--apply --from-list` 照审过的清单删，要正式令牌。方案见 ai-team `通用/中心库维护方案.md`。
- 任务看板（`jobs/board.py`）少读：已成功任务只取 steps／pages，结果包只取看板上的任务（同 cv #869）。

- `online_lists.record_main`：标 main 时把 ★ main 标签记到后台看板（progress.volume.extra 的 a31.main），页面据此标出线上单是否落后于 main；无库连接静默跳过。

- 新增 `guji_manager.review_triage`（`guji-manager triage prepare/eval/train/route/sheet`，可选依赖 `[triage]`）：参校字快审分流。按位置和字跳过，OCR＋裁图几何的 GBDT 自动放行，OCR 不一致撤下，只出拿不准的格的快审页。文档 `doc/01-开新书/快审减量.md`。
- 新增 `guji_manager.online_lists`：经入口点 `guji.post_promote`，标 main 后自动在后台重出这册线上待审单（挂标点层／旧单有票／无 rev 包的册只提示）；取代 ai-team 的 2 小时轮询任务。
- 搬来 `jobs`（任务库：spec/store/board/runner/cli，4 个测试文件）；`guji job` 经插件并入，cv 自带的优先。RUNNER_ROOT 改读 GUJI_JOBS_RUNNER 或 open_guji_cv 所在检出。
- 搬来 `opinions`（+ `cli_opinions`、`rules.json`）与 80 项测试；`guji_manager.commands` 经入口点 `guji.commands` 并进 `guji`。

## [0.0.1] - 2026-10-27

- 骨架：`guji_manager.pipeline`（子进程调 `guji-cv`、契约版本核对）、`guji-manager check`、COMPAT.md。
