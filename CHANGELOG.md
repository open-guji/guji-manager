# Changelog

版本号规矩见 `doc/版本号规矩.md`（2026-11-03 起，同 open-guji-cv）。本文件记录**全部**版本（含 PATCH）；动代码的 PR 投 `dev`，在 `changelog.d/<PR号>.md` 加一个片段（写明档位，见 `changelog.d/README.md`），不直接改本文件；切 rc 时跑 `scripts/changelog_collect.py --write` 并入 `## [未发版]

## [Unreleased]

## [0.8.267] - 测试中

- PATCH（01-02，GM）：收单 `CV_TAG` 升 v0.12.71、land-web `CV_TAG` 升 v0.12.71／`MANAGER_TAG` 升 v0.8.266，两处设 `GUJI_ALLOW_OLD_PAGE_SYNTAX=1`（page_layout 过渡，已登记 env_registry，到期 02-15）。退路＝CV_TAG 改回 v0.12.67／v0.12.55 并去掉开关。

## [0.8.266] - 测试中

- PATCH（CV4 2027-01-01，配 open-guji-cv#3101）：补异体族／字统网缓存的 8 条测试（cv 删旧份后搬来），删 `_cv._FALLBACK` 里 18 个已被 `_LOCAL` 盖住的旧名；行为不变。
- 交单预检查 main 包时，书仓名不带书 id 的书（脉经 `mai-jing`）不再被截成错的工作区名、误报「没有 main 包」。
- PATCH（2027-01-01，CV3）：整本归档修「有整数主键的表少导一列」。`decision_void_log` 的行少了 `seq`，12-31 殿本归档因此不能直接恢复；现在新导出不再少列，旧归档恢复时由库重新编号（次序不变）、可重复跑。
- PATCH（2027-01-01，CV3）：`guji bench` 在 git 模式书仓（全唐文、史記）上补建 `output/glyph.db`。以前 `db pull` 不建库，没钉版的基准读到空库、钉版建库报 no such table，read-3a-sim／nearform／e2e／openset 全跑不成。只动缺的、空的、或 bench 自己建的库，本机已有内容的库不碰。
- PATCH（2027-01-01，CV3）：标 main 后自动把这册的识字遥测写进 `progress_metric`（`eval/read_progress.on_promote`，钩子组 `guji.post_promote`）。以前只能手跑，十天只写过一次。只给看板与 SCADA 用，出错不挡标 main；`GUJI_READ_PROGRESS=0` 关。
- PATCH（2027-01-01，CV3）：共享刻例库停用名单加 4 例（文刻作丈 2、戸刻作尸、凡缺点）。
- PATCH（2027-01-01，CV3）：共享刻例库（`glyphlib-*`）加停用名单 `config/glyphlib_retired.tsv`（194 例）：来源书已停用或改标的刻例，借库时剔掉，借库签名带名单摘要（名单一变 glyph.db 自动重建）；中心库里的共享库不动，钉快照号的借法不剔。查新增：`python -m guji_manager.ops.glyphlib_retired --lib … --src …`（有新增退出码 1）。479 格对照：v1 首位认对 297→297，v2 405→406。
- PATCH（2027-01-01，CV3）：识字遥测补三样。①钩子 `read_progress` 漏登入口点，标 main 后其实一次没跑过，补进 `pyproject.toml`（重装 manager 才生效）并加测试守着；②包里多取 `char_decide`，cv 据此出「刻例投票」「库有把握却与定字不符」；③新键 `read_lib.borrow_behind`：借的共享刻例库不是最新版（只报数，换库会让整册从 3a 过期）。写库改成一批提交，一册从 90 秒降到 13 秒。
- PATCH（2027-01-01，CV3）：`round_check.pending_facts` 取库首位时，备选切法的列改读 `alt_columns`，不再取到主切法同号的邻格。
- PATCH（2027-01-01，CV3；用户要求「确保长期修复」）：标 main 后的识字遥测加一道「新错字」提醒。整理本的字盖掉图上字这类错（当天全库查出 104 处）以后再出现，会以 `read_3a.strong_conflict_new` 报出来：字形库很有把握认另一字、又没登记过的格，命令行当场点名，SCADA 出提醒。看完图后 `python -m guji_manager.eval.read_progress <产物根>/<册> --book … --vol … --ack <批次>` 登记（写 `read_3a.strong_conflict_seen`），不再重复报。现有的格已按 2027-01-01 的全库扫描登记为底账；晋書、宋書不登，等重跑后头一次标 main 会全部列出。
- PATCH（2027-01-01，CV3）：待审卡 `cands.p_map` 写 3d 校准过的「字框坏 `defect`／带进邻字 `foreign`」概率（现算候选时从 `cell_traits` 抄，不重跑、不进放行）。康熙字典不写：看图 48 格报 0.39 的只坏 2 格（书性质 `seg.trait_p_fit`＋规则 `R-trait-p-off`）。
- PATCH（1-01，Sheldon-C）：collect-all 推 guji-workspace 书仓改用 PERSONAL_PROFILE_TOKEN（GH_FULL_ACCESS_TOKEN 对该组织只读，git 模式书收单结果推不上去、康熙卡在「有提交没推上去」）。
- PATCH（1-01，Sheldon-C）：land-web workflow 备好 GUJI_WORKSPACE_TOKEN（PERSONAL_PROFILE_TOKEN）；land_web_loop 对 git 书仍整本跳过，未开启。
- PATCH（1-02，ZG）：页面分类 `page_layout`（cv ≥ 0eca182d）：读页型的四处（pending_stats、config_lint L2/L5、cli_page_edges、ops/table_todo）改经新的 `page_kinds_of.kinds_of`，新旧写法都认（page_kind_policy 没改：它读生效字典顶层 page_kinds，本来就总是空，改了会改变出字，已报 GM）；`pagekinds-detect --write`、官衔页参数登记、拿掉页型在写了 page_layout 的册上改写新写法；删 `ops/page_kinds_migrate`（page_kinds 本身成了旧写法，迁移用 `guji-cv book migrate`）；doc/参考/册配置 那节改成「只认 page_layout、旧写法报错、过渡开关」。
- PATCH（01-02，GM）：每日监控 `uid_book_diff`、`gate_gap` 接书仓（书仓为真源的书从书仓稀疏克隆 feedback/uid、books、feedback/events）。

## [0.8.265] - 测试中

### 修复
- git 模式 `db push`：写库锁（`.write.lock`）和 `feedback/decisions/` 拉取状态记进 `.git/info/exclude`，已被提交的从索引摘掉；提交信息里的文件数改按逐文件数（新目录不折成一行）。

## [0.8.264] - 测试中

- PATCH（01-02）：收单 `CV_TAG` 升 v0.12.55→v0.12.67（0.12.64 起 cv 认书仓模式借库，康熙、朱楓林集、脉经借全唐文字形库在 0.12.55 下报「借库要求 scope 但没有 admissions.jsonl」；0.12.67 下 33 本全书干跑全过）。退路＝改回 v0.12.55。

## [0.8.263] - 测试中

- PATCH（01-02）：借「已归档出中心库的殿本库」要从全上古文的字形库快照取清单，而全上古文已是书仓书、清单在它的书仓里（中心库没有）→ `frozen_lender_copy` 改读书仓（纳兰词、全上古文收单准备步骤报「读不到清单」）。本机 33 本全新克隆逐本跑书仓准备步骤，此前只这两本败。

## [0.8.262] - 测试中

- PATCH（01-02）：收单／land-web 的书仓准备步骤（`git_prepare_workspace`）在 Actions 里认 `GUJI_DATA_TOKEN_PROD`／`GUJI_DATA_TOKEN_READ`（进程内临时当 `GUJI_DATA_TOKEN`，用完还原）：v0.8.261 干跑里脉经、朱楓林集、後汉书、全唐文报「缺环境变量 GUJI_DATA_TOKEN」。

## [0.8.261] - 测试中

- PATCH（01-02）：书仓模式的书收单／land-web 不再缺本机派生物——新增 `cli_db.git_prepare_workspace`（借来的共享层只读副本、glyph.db 按账本重建［缺／空／比账本旧；重建后仍是空库而账本有内容则报错停下］、中心库单字决定拉进 feedback/decisions），`guji db pull`／`sync`、collect-all、land-web 都走它（汉书 `no such table: instances`、朱楓林集缺 decisions 的根因）；工作区→书仓名改按 `WS_REPOS`／组织里按书号找（`gitmode.repo_of`，史記老目录名 sjws 克隆不到的根因；33 本逐本解析并连上远端）；`git_books()` 书名、书号两个名都认（北行日錄、幼学须知）；借库是书仓书（朱楓林集借全唐文）时稀疏克隆它的书仓当借库（`gitmode.lender_copy`）。

## [0.8.260] - 测试中

- PATCH（01-02，GM）：收单矩阵撤全唐文排除（两趟真收过，写book-text 0）、加全上古文（001 册已由登记表 collect_hold＋LAND_WEB_SKIP_VOLS 停，GUJI-862）。

## [0.8.259] - 测试中

- PATCH（01-02，GM）：收单矩阵加康熙 988mhdsvsz、陈书 988g65z4zr（书仓模式，v0.8.254/255 下收过，参数 --no-ai）；全唐文、全上古文、史記、朱楓林集暂不在矩阵。

## [0.8.258] - 测试中

- PATCH（01-02，书仓）：`ruling_void` 对 git 书改读书仓 rulings／events 文件，实删＝改文件＋u_void 留档＋提交推送（text_decision 按设计仍在 D1 一并撤）；`central_gc` 不列书仓为真源的书的包（保留依据在书仓里）；删掉已停用的重算循环（recompute workflow、`guji recompute`、recompute 的 cli／loop／plan／ledger／nochange 及 triggers 里读中心库 changes 的扫描、收单里按重算账排除册的一步）和三个读中心库 events 的一次性回填命令行（level_backfill／ai_ctx_backfill／human_ctx_backfill 的 main；纯函数留着）。git 历史里可找回。

## [0.8.256] - 测试中

- PATCH（01-02，书仓）：交单预检（recompute.recipe 书层／语料清单／钉子账）、手工切格钉（submit_light）、铺底包页变更（auto_pages）对 git 书读书仓文件；`guji db push／sync` 对中心库模式的书（跨书共享库除外）报错并提示 to-git。
- PATCH（01-02，书仓）：`guji db init` 对非跨书共享库的新书报错，要求 `storage: git`＋书仓。

## [0.8.255] - 测试中

- PATCH（01-02，书仓）：land-web 轮对 git 模式的书不再整本跳过——配了 GUJI_WORKSPACE_TOKEN 时克隆书仓到 <land-web 根>/repos/<目录名>、核推送权限、把 GUJI_WORKSPACE 指它，落票事件与书文经 db push --only 走 git；没配令牌仍跳过。
- PATCH（01-02，书仓）：读中心库流水线表（events／uid_ledger／ctx_ruling／verdicts／consumed／anchors／list_rows／file_chunks）而参数里有书仓为真源的工作区号，直接报 GitModeError，不再回空结果；收单的文意裁定检查对 git 书不再问中心库 ctx_ruling。

## [0.8.254] - 测试中

- PATCH（1-01，Sheldon-C）：land-web workflow 备好 GUJI_WORKSPACE_TOKEN（PERSONAL_PROFILE_TOKEN）；land_web_loop 对 git 书仍整本跳过，未开启。
- PATCH（1-01，Sheldon-C）：git 模式推拉书仓（`gitmode._git` 的 push／pull／fetch）用 GUJI_WORKSPACE_TOKEN：Actions 里环境变量带的 book-text extraheader（GH_FULL_ACCESS_TOKEN）对书仓只读，开收前的推送握手过了、收完真推却 403（康熙 v0.8.253 那趟「db sync 四次都失败」）。

## [0.8.253] - 2027-01-01

> 发版说明：只带 #2631（git 书收单：开收前核推送权限、推库失败标红、**git 模式书仓认得出工作区号**）。0.8.252 及以前在 git 书上，收单补 route 的停落名单闸读 `.central.json` 失败、整批判「未知」跳过，汉书 164 格录入被卡。从 v0.8.252 起只 cherry-pick 这一笔，不带 dev 上当时 CI 红的别线提交。

- git 模式书收单：开收前先核书仓推送权限（没有就整本报错停下，不写人裁）；推库（db sync／书仓 git push）失败时整个收单 job 标红，不再报成功；停落名单检查（consumers）和待审对账（settle_sync）在 git 模式书仓里也认得出工作区号（读 workspace.yaml），不再一律「认不出、跳过」。

## [0.8.252] - 测试中

- PATCH（1-01，Sheldon-C）：collect-all 推 guji-workspace 书仓改用 PERSONAL_PROFILE_TOKEN（GH_FULL_ACCESS_TOKEN 对该组织只读，git 模式书收单结果推不上去，康熙卡在「有提交没推上去」）；d1-sync-book 同样改用并加推送握手探测。只动 workflow，不含 dev 上其他未发改动。
- PATCH（1-01，Sheldon-C）：git 模式收单 `clone_or_pull`：书仓缓存里只是「提交没推上去」时先补推，推得出去就继续，推不出去照旧报错（原来直接报错不推，康熙 16:07Z 起每趟都被保护挡住）。

## [0.8.251] - 测试中

- collect-all：演练（collect_dry／dry_run）不存跨轮缓存，缓存 key 升档。原因：演练在 git 书仓缓存里留下未提交的 feedback/bindings，下一趟真收被「书仓缓存里有没推上去的改动」拦下。

## [0.8.250] - 测试中

- 收单／land-web 换 v0.8.249、缓存 key 升档，收单闸与收单步骤恢复书仓令牌（现有个人令牌 secret），矩阵暂排除史記、朱楓林集、全唐文（#2627）。
- land-web 暂缓后汉书 10 册，登记表加后汉书行并补三国志 07（#2628）。

## [0.8.249] - 2027-01-01

- 修底包预检两处误拦（#2624）：预检并入单子的 book_overrides（如 glyph_pin）；无正文页的列不再算多余列。
- seg check：字块过高时，默认字块吃进邻字、而窄切候选对得上参校字的不再报（#2620）。
- 收单／land-web 换 v0.8.248，收单缓存 key 升档（#2623）；目标版本 default 提到 0.8.248。

## [0.8.248] - 2027-01-01

- 修 git 模式书漏读中心库人裁（#2617）：单字决定原来拉到 `~/.guji-data`，cv 读不到（收单、跑批、cellvotes 都当没人裁）；现在落 `<书仓>/feedback/decisions`（只当缓存不提交），拉失败或缺缓存而中心库有决定时停。
- git 书收单落字前逐条核本机决定缓存带齐中心库人裁，缺一条或问不到就拒落；runner 人裁核对认 git 书的工作区号（#2619）。
- 改字闸取码位表时 git 书从书仓远端取，收单缓存 key 升一档（#2616）。
- 只恢复中心库书：汉书撤停收（留 07）、land-web 换 0.8.247（#2618）。
- seg check：JZN 参校证实只看这一格两半（#2615）。

## [0.8.247] - 测试中

- collect-all 票号闸步骤也带书仓令牌（#2613）：否则闸按“没令牌”把 git 书整本跳过（0.8.246 试跑康熙发现）。
- 放开停收（#2609）：三国志 03 05 06 08 09 10 11 14、后汉书 01 03 已入账；三国志 01 02 07 13、汉书仍停。

## [0.8.246] - 测试中

- git 模式（书仓为真源）的书收单（#2598）：Actions 里配了 `GUJI_WORKSPACE_TOKEN`（收单步骤引用现有个人令牌）时，collect-all 克隆 `guji-workspace/<workspaces.dir>` 书仓当工作区收单，不再整本跳过；只发一个认证头；缓存目录冲突（旧 D1 目录、撤回中心库的书仓目录）先清，有没推的改动（只看数据范围）就报错不删。land-web 仍整本跳过。
- 停收（#2602）：汉书整本（COLLECT_EXCLUDE、LAND_WEB_SKIP_VOLS）、三国志 01 02 03 05 06 07 08 09 10 11 13 14、后汉书 01 03（新包账未入；登记表 sgz-／hhs-collect-hold-0101，到期 01-15）；汉书解除＝剩下的册入完账、CV0 通知后撤。
- 候选册全被登记停收时收单游标不越过它们的票（#2607，CV0）。

## [0.8.245] - 测试中

- `guji uid adopt-book-text --skip-refused-pages`：只有「作废号又被 book-text 使用」的拒绝时，那些页整页不写、逐格列出，其余页照常补登（汉书 07、09 第 2 页，01-01）。缺省不变，有一条拒绝就整批不写。
- 拼接包标 main 的人裁承接检查认 git 模式的书：账读书仓（要与远端分支一致），读不到照旧拦并写明原因。
- 执行机 torch 统一 2.15.0（CV0 01-01）：runner 缺 torch 时补装钉 `torch==2.15.0`（`GUJI_JOBS_TORCH_PIN` 可改），family extra 上限 <2.16；每次尝试开头记一条事件「管线依赖 torch=… transformers=…」（data.ml_versions），事后能查哪次跑在哪个版本上。起因：执行机混装 2.15／2.16，整库嵌入末位不同、torch 不进指纹；旧 cv（<0.12.17）在 2.16 上读不了 SIKU 官方 .bin。已装的机器不自动重装，由 Ops／EXE 逐台降。
- PATCH（1-01，Sheldon-C）：新增 `scripts/d1_to_book_repo.py` 与 workflow `d1-sync-book`：汉书 D1→书仓单向同步（双写），只读 D1、只推书仓，没变化不拉不提交，书仓有非同步提交就停。

## [0.8.244] - 测试中

- PATCH（1-01，Sheldon-C）：git 模式 `db pull／sync` 后照样拉借来的共享层（配置组 group-*、底库 corpus-base、PUA 码表、借字形库）；书仓没有 .central.json 时按 workspace.yaml 的 id 当标记。缘起：后汉书／三国志钉 wenyuange@30，product overlay 报找不到 .borrowed/group-wenyuange。借字形库拉不到只警告，钉了的组拉不到仍报错。
- `db git-register` 登记 git_ws 前先核书仓 HEAD：中心库 source_files 登记的每个文件都要已提交且 sha 一致（被 .gitignore 挡掉的文件工作树里有、HEAD 里没有，算缺）；对不上拒登记并列路径。越过：`--waive gitreg_check_ok=<理由> --ticket <号>`。缘起：汉书 01-01 热切换只提交了 19 个文件，约 430 个被忽略挡掉，D1 旧行随后没了。
- 「库里的行和 source_files 对不上」的提示认 git 模式的书：工作区在 `db_meta` 登记为 `git_ws:<ws>` 时，提示行可能已迁进书仓、先拿书仓远端按 source_files 的 sha 核一遍，拉／推／入账要在书仓检出里做（汉书 13 册 01-01 被误当成库坏了）。

## [0.8.243] - 2027-01-01

- PATCH（1-01，GM #2596，CV0 复审并发版）：交单预检与执行机准备段的语料钉检查认 git 模式的书（db_meta `git_ws:*`）。钉子账、书库清单、册 yaml 先读书仓；本机没有书仓检出时按单子的 `ws_repo` 浅取 config／books 来核；有书仓时书仓里没有就拦，不再凭 source_files 的旧登记放行。修 12-31 起晋书 12、宋书 15、三国志 05 交单与准备段被误拦「读不到 corpus-pack 清单」。

## [0.8.242] - 2027-01-01

> 发版说明：与 0.8.241 同内容。v0.8.241 的 tag 误打在旧提交（2b4d9bb0），作废，请用 v0.8.242。

## [0.8.241] - 2027-01-01（tag 作废，见 0.8.242）

> 发版说明：web_inbox 搬家后的读法修正＋字格身份账自检暂停名单；不改产物。

- PATCH（01-01，GM）：网站收件箱 charfix／thread／fixstate 01-01 06:40Z 搬到 feedback／discuss_reply（Worker v0.2.14）后，直接 SQL 读 web_inbox 的三处读到 0：归档守卫 `archived.new_tickets` 改按接口数改字意见（读不到返回 None，不当 0）；`book_archive.keep_items` 改读 feedback（兼容 dict 型 extra）并留 `item~pi_…` 回帖；`u_web_backfill.load_votes` 补读 feedback 的 fix:char／span／entity。
- PATCH（01-01，GM）：字格身份账自检（执行方空闲 `guji uid audit --submit`）：例外登记 EX-128（机制 `uid_audit_skip`）里的书只查不提单（缺账照报），现含汉书、三国志、后汉书；提交人默认改 GM，备注写明来源。
- PATCH（01-01，GM／CV0 试改）：`GUJI_UID_RENUMBER_RETIRED=1` 时，入账遇到账要复活书文 u_retired 里的作废号，改给这些格发新号（缺省仍拒写）。汉书 31、32、35 册用。

## [0.8.240] - 2027-01-01

> 发版说明：只加性能分段计时，不改产物与执行机行为。

- PATCH（CV0 01-01）：性能分段钩子：定字里人裁绑定拆开计时（book_bindings、读事件、逐页签名、compute_page、stale_human_marks），不改产物。

## [0.8.239] - 2027-01-01

- PATCH（1-01）：git 模式的 `db web-sync` 同步范围加上 `feedback/notes/`（ai_notes，待审页 AI 摘要块读它），与待审条目文件一起推到 D1。

## [0.8.238] - 2027-01-01

> 发版说明：2c 出口闸改过关线（单册残余≤15 格、同字≤5 格，`--first-entry-routed` 列出的已转走格不计）；放宽、不要求改用法；另带归档前查借库。执行机行为不变。

- PATCH（2027-01-01，WYG 汉书 2c，用户定）：2c 出口不再要求 `first_entry == 0`：`guji text launch prepare` 的首次进库新字（lib_missing/all_zero）改看过关线——单册残余 ≤15 格、同一字 ≤5 格过（`--first-entry-max-vol`／`--first-entry-max-char` 可调），超了照旧退出 2；`--allow-first-entry` 仍可人定放行；新增 `launch.v01.first_entry_verdict`。整批 ≤1% 由 guji-agent `first_entry_batch.py` 核。
- 归档前查借库：`guji db archive-book` 发现还有工作区的 `glyph_lib.borrow` 借着这本书就拒绝（归档删库后借它的书 db-pull 会报「借到 0 行」，12-31 殿本 98y4ks162q #33200）；确要归档加 `--waive archive_lender_ok=<理由> --ticket <号>`。新函数 `book_archive.borrowers_of`。

## [0.8.237] - 2027-01-01

> 发版说明：借库借到已归档的殿本时改按固定字形库快照读，98y4ks162q 用本版重交即可拉库；只读，不写中心库。其余行为不变。

- PATCH：借库 96mid1ogzk（殿本，12-30 已归档出中心库）时，中心库借到 0 行改从固定字形库快照（全上古文 g20 清单，登记在书性质表）按 sha 取，不再报错。

## [0.8.236] - 2027-01-01

- PATCH（1-01）：git 模式补缺口：①`uid audit`／`uid archive-ready` 跨书审计读到 git 书的书仓账本（gitmode.audit_scope）；②land-web 对 git 书把骨架目录指向本机书仓，`db pull/push/sync --only` 走 git，单字决定仍走中心库 text_decision（本机 decisions/ 缓存加进 .gitignore，不进 git）；③`db push --only` 在 git 模式只提交点名路径。

## [0.8.235] - 2027-01-01

- PATCH（1-01）：git 模式的书（db_meta `git_ws:*`）：定时收单票号闸和 land-web 循环跳过（Actions 里没有它们的书仓）；新增 `archived.git_books()`。
- PATCH（12-31，GM）：`guji pipeline seg hardgate <册> --from-audit <seg audit 输出目录> --pack X` 直接记检测函数口径证据：整册扫 tail_overrun／unboxed／straddle／cellq，P0 列进 --allow 或修掉重扫才过，不用手抄数字。

## [0.8.234] - 2026-12-31

> 发版说明：新增 git 模式（书仓为真源，Sheldon 12-31 定）。只对 workspace.yaml 写了 `storage: git` 的工作区生效，其余书行为不变；执行机行为不变。

- PATCH（12-31）：新增 git 模式（书仓为真源）：`workspace.yaml` 有 `storage: git` 的工作区，`guji db pull/push/sync/status` 走书仓 git（推送被拒自动变基重推，单文件超 90MB 拒绝；推完自动把待审条目新行同步进 D1，也可单独 `guji db web-sync`）；`guji db to-git -w <工作区>` 把 D1 模式的书迁成 git 模式（拉全、逐文件核对字节、改 yaml，不提交不推送）；`guji db git-register` 在 D1 登记「书仓为真源」（Worker 拒写事件/整文件，需 Worker ≥0.2.10）；git 模式读 uid_ledger/source_files 的语句改读书仓文件。见 `doc/数据库/书仓为真源.md`。

## [0.8.233] - 2026-12-31

> 发版说明：只改收单用的处理版本 CV_TAG（v0.12.44 → v0.12.55），从 v0.8.232 起 cherry-pick；dev 上的 git 模式（MINOR）不在本版。书文落字结果与 0.12.44 干跑无差异。

- PATCH（12-31，GM）：收单 `collect-all.yml` 的 `CV_TAG` 升 v0.12.55。中心库史記 `glyph_instances` 带了 `u`（import 23061），0.12.44 没有这一列，冷缓存拉库报 `table instances has no column named u`。退路：改回 v0.12.44。

## [0.8.232] - 2026-12-31

> 发版说明：只带两处归档书跳过的补丁（从 v0.8.231 起 cherry-pick）；dev 上的 git 模式（MINOR）不在本版。收单、落字行为不变；GM3 夜跑和监控不再跑整本归档的书。

- PATCH（12-31，GM）：land-web 每轮对所有归档书都记归档后新票数，不只对还在书目里的（新票被整批删光时书会掉出书目，原来就报不出「归档书新票减少」）。
- 归档书跳过补两处：GM3 夜跑不再跑整本归档的书（否则殿本落地子进程每晚失败、RUN_STATUS 报坏）；监控的「登记对不上」不再数归档书。

## [0.8.231] - 2026-12-31

> 发版说明：只带 GM 的切分检查与藏书章归类（从 v0.8.230 起 cherry-pick）；dev 上的 git 模式（MINOR）不在本版。出口闸拦的格会变少。

- PATCH：切分检查：截字改按最终字框量，加「有字没框」「整页错半列」扫描器，premain 误报类别记 P1；藏书章守卫页上的机器切分标记归「留人审」，不再记 seg_defect（出口闸拦的格变少）。

## [0.8.230] - 2026-12-31

> 发版说明：按新总流程 GM1–GM6 改步骤说明和文档，并有不兼容改名（不留兼容）：`python -m guji_manager.qc4e` 改 `qc4f`、删 `tools/开书/出v01.py`、`round-check` 汇总的「2e」改「2d」。收单、land-web 和跑管线的行为不变。

- PATCH（12-30，GM，用户定总流程 GM1–GM6，不留兼容）：**不兼容改动**：`python -m guji_manager.qc4e` 改为 `guji_manager.qc4f`，指标键 `…ALL.QC4E.*` 改 `…ALL.QC4F.*`；删 `tools/开书/出v01.py`（用 `guji text launch prepare`）；`round-check` 汇总字段 `pass_2e`、列「2e」改 `pass_2d`、「2d」。文档目录 `doc/4-反馈迭代` 改 `doc/4-迭代`，Wiki 页「第四步-反馈迭代」改「第四步-迭代」，删 `wiki/自动化流程/出v0.1.md`；步骤说明按新流程改写（2b–2d AI 驱动、3d 验收出 v0.1、GM6 用户反馈）。

## [0.8.229] - 2026-12-31

> 发版说明：判停闸以前数不到「第一次进库的新字」，这版起 2d 出口和 3d 出 v0.1 会为此停下（退出码 2），先把新字看过入库；`--allow-first-entry` 仍可放行。收单、land-web 行为不变。

- 判停闸数不到「第一次进库的新字」（`lib_missing/all_zero` 恒为 0）：原因归类读的是 `exemplars.jsonl` 而不是 `glyph.db`，没有细分。修后 2d 出口和 3d 出 v0.1 会真的挡（汉书现行包 88 格、67 字）；`--allow-first-entry` 仍可放行。
- `--gate-only`：切分、新字、2b 硬闸、2d 分类器四项一起查、一起报，不再前两项一不过就停。
- `guji text launch prepare <册> -w <工作区> …` 这个文档写法一直报「缺 -w」，已修。

## [0.8.228] - 2026-12-31

> 发版说明：整本归档的书（现在是殿本总目 96mid1ogzk）收单、land-web、看板对账自动跳过，不再每小时失败；其它书行为不变。执行机不用升。

- PATCH（12-31，GM）：整本归档的书（中心库 `archived_book` 有行）定时任务自动跳过：收单（手动、全量、演练也跳过）、land-web（落字、控制台补落、补标）、看板对账与刷新每轮现读登记表，日志写「已归档，跳过」，不算失败；归档后读者新票留在库里，收单和 land-web 每轮记张数，比见过的少 land-web 报警。`guji db restore-book` 全部表核对通过后删登记行，下一轮自动恢复（用户 12-30 定）。

## [0.8.227] - 2026-12-31

- PATCH（12-31，Admin）：`guji db archive-book` 加 `--repo-dir <书仓目录>` 与 `--repo-push`：导出后自动把待审、决定、裁定、作废、事件五类表放进书仓 `archive/central-db-<日期>/`（附 manifest、README），核对哈希后提交，`--repo-push` 再推送并核对远端提交（用户 12-31 要求，整本归档原则见 `doc/数据库/整本归档.md`）。

## [0.8.226] - 2026-12-31

> 发版说明：2d 出口判停闸（`guji text launch prepare --gate-only`）多查两项，缺切分硬闸证据或没挂按对分类器的册会退出码 2；要先补证据，或带理由越过。执行机收单、land-web 行为没有变化。

- PATCH（12-31，GM）：2d 出口判停闸（`guji text launch prepare --gate-only`）另查两项，缺了退出码 2：本册切分硬闸证据通过且量的是本次的包；生效配置挂了按对分类器。越过给 `--allow-no-hardgate`／`--allow-no-pair 理由`。3d 出 v0.1（不带 `--gate-only`）不变。

## [0.8.225] - 2026-12-31

- PATCH（12-31，Admin）：整本归档的导出与恢复：`guji db archive-book <目录> --ws <工作区>`（按表导出 jsonl.gz＋manifest，读回核对，不删库）、`guji db restore-book <目录>`（先核归档自身，再灌回并按行数、行哈希核对）；`datastore/book_archive.py`（含按书号的读者回帖表、`delete_book` 默认留读者反馈，仅本机节点用）。说明见 `doc/数据库/整本归档.md`。

## [0.8.224] - 2026-12-30

> 发版说明：中心库 changes 已按工作区分表，重跑单准备段增量拉库（`changes_since`）、借字形库／底库清单等 11 处要走分表读（#2565、#2566），否则 0.8.221–0.8.223 的执行机准备段拉库回 426；执行机和云端会话请升到本版。含 dev 上 uid align-page 两处放宽（框尺寸变了照配）与表格包放行收紧。

- `per_ws_source` 探测不到令牌（假数据源、没配令牌的环境）时当旧单表，不再抛 SystemExit（修 CI 里一批拉库测试）；`majority.GROUPS` 里 出山／各名 改用登记表真实组号 sy／gm（原 p:出山、p:各名 不存在），删重复的 p:此比。
- 表格包（`table_pack`）只放行人裁钉住的、和两路认字一致且分差 ≥ 0.4 的字，其余写成待审格（`pending_reason: table_unreviewed`）；CLI 加 `--release-gap`、`--no-release`。配合 cv 表格格人裁钉。
- uid align-page：字相同、格序配上、书文框中心落在新框内但框尺寸变了（IoU<0.5）算配上（汉书 05 页 2 题列首末格；三史统一线 12-29）。
- uid align-page：新框整个落在旧框内（交集/小框≥0.8）且字相同、格序配上也算配上（汉书 21 页 59 尾格）。
- PATCH（12-30，CV0，Ops 报障）：changes 分表后，借字形库／底库清单（`readonly_copy`、`refresh_corpus_base`）、拉库判「库有没有新写入」等 11 处还经 cv 自带客户端直问 `/v1/tables/changes`，cv 不带 `x-guji-client` 头，Worker 回 426，重跑单 prep 的 db-pull 全挂。改走 `workcopy.changes_since`：分表后经 `per_ws_source`（带头；基线早于切换点当有改动、整拉）。已钉的旧 cv 不用动，换 manager 即可。

## [0.8.223] - 2026-12-30

> 发版说明：纯文档与 Wiki 切换收尾（补齐 Wiki 首页、侧栏、五步总览、迭代流程、人审页模板、收轮检查单、原图与书影及 `doc/README.md` 的 2e→3d 全量切换，并把 `wiki/文意与知识/出v0.1.md` 更名为 `3d-出v0.1.md` 消除 GitHub Wiki 重名冲突，合并进 `main` 触发 `wiki-sync` 更新线上 Wiki）。无代码改动，从 v0.8.222 切出。

- PATCH（12-30）：补齐 Wiki 与 `doc/README.md` 的 2e→3d 全量切换并消除 `出v0.1.md` 同名冲突，随 `wiki-sync` 同步线上 GitHub Wiki。

## [0.8.222] - 2026-12-30

> 发版说明：2e 出 v0.1 取消并整体迁入 3d（3a 文意判字→只重跑 `char_decide` 升后 3a ★main→3b 标点→3c 专名→3d 一次落 `book-text` 并交 4a 发剩余待审上网），减少首次上站待审库冗余条目。兼容已上站老册与半程书（已发布册 `--republish-keep-text` 不误拦、旧 `seed_admit/` 包可扫描、同书已发布/未发布册混跑精准隔离、`guji launch` 无前缀入口保留）。从 v0.8.221 挑提交切出，#2553 仍不在本版。执行机行为不变。

- PATCH（12-30）：2e 出 v0.1 取消并整体迁入 3d（3a 文意判字→只重跑 `char_decide` 升后 3a ★main→3b 标点→3c 专名→3d 一次落 `book-text` 并交 4a 发剩余待审上网）：新增 `guji text stage-export` 本地暂存导出（支持多册共享 `--out` 合并 `index.json`）；`on_promote` 对未进 `book-text` 的册守门不自动首发待审；`near-wenyi scan --from-pack`、`near-wenyi/wenyi-batch prep --staging --pre-launch`、`wenyi-batch finish` 离线本地人裁保护与 `near-wenyi readback --staging`（兼容 `gate.json` 根目录）；`guji text launch prepare`（由 `feedback` 迁入 `text`）支持一次写入 `punct`/`entity`（默认要求齐备，显式 `--skip-punct-entity` 可跳过，已发布册 `--republish-keep-text` 兼容不误拦）、修复 `--gate-only` 只读判停与 `cmd_launch` 退出码 `2` 透传、预检前移防误改沙箱，并补齐 `ai_hold` 暂不落 AI 批次闸。

## [0.8.221] - 2026-12-30

> 发版说明：changes（版本账）支持按工作区分表（ch_*），与旧单表并存；库里 db_meta.changes_mode 没设就仍是旧单表，行为不变；请求头新增 x-guji-client。切换另行操作。从 v0.8.220 挑提交切出，#2553 仍不在本版。执行机行为不变。

- PATCH（12-30）：changes（版本账）支持按工作区分表（ch_*），与旧单表并存（库里 db_meta.changes_mode 决定，缺省旧单表）：导入、库版本、推库守卫、拉取增量、history、backup、branch 复制、recompute 触发器、各回填脚本都按模式走；请求头带 x-guji-client。上线前行为不变。
- 新增 `datastore/changes_tables.py`：changes 按工作区分表的表名函数、建表和计数行语句（尚无调用方，上线前行为不变）；请求头加 `x-guji-client`（让 Worker 区分新旧 manager）。

## [0.8.220] - 2026-12-29

> 发版说明：人裁守卫 `ruling_guard` 补三处漏看（「跳过」「切错」不再盖掉定字、直插库的 `char` 点选行也护）；形近字组定稿口径闸（登记表空着，一条不放）；表内待审候选检出、待审原因 v2。
> 从 v0.8.219 挑提交切出：#2553（两条红测试）和依赖它的 #2555 仍不在本版。执行机行为不变。

- PATCH（GM 12-29，CV0 来信 #263）：ruling_guard 护住 kind=char 的点选行；「切错」行不再盖掉更早定的字。
- PATCH（GM 12-29）：ruling_guard 比对时不把「跳过」行当最新裁定，更早定的字照样护着。
- PATCH（GM 12-29，来信 #243）：放行闸新增 `basis=near_group_rule`（形近字组定稿口径）：只限三史，只认 `tools/dianjiao/ai_hold/形近字组定稿口径.tsv` 登记的组与版本（现在是空的，一条不放），只此一路对 `variant_tie` 开例外；只关重跑起始时间之后开的卡；铁形近对、diff_hold、混用字组照拦。
  CV0 来信 #251 后收紧：待审原因与疑问码白名单、同义异体对与刻形字对照拦、已有人裁或现字不同拒、只认 actor=model、卡由闸按 card_id 从中心库读（建卡时间看第一版）。
- near_group_rule：人级 skip／char 作答也算已有人裁（CV0 #257；ANSWER_KINDS 不含这两类，史記人级 char 61、skip 13 行原来看不见）。

## [0.8.219] - 2026-12-29

> 发版说明：审阅卡带切缝折线（导出写 `cut`，land-web 记「调整切分」）、补折线命令 `cord_cut`、`seg_land` 册名修正、表格包命令。发版规矩改为各线做完自己发。
> 本版从 #2553 之前切出：#2553（两条红测试）和依赖它的 #2555 不在本版，留给原线修后发。执行机行为不变。
> cord 可能多出 `cells[].cut`。

- MINOR（12-29，账号 B 表格线）：表格页认好的字能直接写成表格包。新命令 `python -m guji_manager.ops.table_pack <书号> <册> --products <产物目录> --cord <书文 cord> --defs <表定义> --out <包>`：读 `table_chars`、`table_order`、`glyph_match`，写 `ops/table_land` 收的 char v0.9＋cord v0.5；注跨格的整册接。只写包，不动书文。
- PATCH（12-29，Web）：导出 pages.json／cord 时带上切分的上下切缝折线。cv 切行有折线（`seam_top`／`seam_bottom`）的格，字框加 `cut`，cord v0.5 `cells[].cut`（`{"t","b"}`，左上原点页坐标、各 ≤24 点）；新模块 `formats/cut_lines.py`（cv `ColumnMapper` 换坐标、Douglas–Peucker 简化），`remap_geometry` 跟着搬。网站审阅卡据此画蓝色切缝、作调整切分的起点（kaiyuanguji-web `docs/审阅卡切分调整-设计.md`）。没有折线的格不变。
- PATCH（12-29，Web）：网站「调整切分」票（`seg`，seg/1）落地。land-web 对能落字的票（与选字同一权限）把 `seg` 原样记进人裁事件 `payload.seg`（形状不合法不记；切分档另落的 confirm 行不带）。新命令 `python -m guji_manager.seg_land --votes 票.jsonl --out 目录`：页坐标经 cv `ColumnMapper` 牛顿反解回列图、取折线平均 y 成矩形、上下邻格让开，出整列钉（manual-cells）草稿＋叠框图＋report.md；切分指纹（cells_sha）与现行不符的只列不出稿。**只出稿、不写钉、不改书文**（协调者 12-29 定口径，用户可改）。
- PATCH（12-29，Web）：新命令 `python -m guji_manager.cord_cut`，给现有 cord 补切缝折线 `cells[].cut`，不动字、框、`u`、`cells_sha`。产物来历（`products_sha`／`cells_sha`）、页图、字框任一与现行不符就跳过并记数；去掉新加的 `cut` 后须与原件一致，否则整册不写。
- PATCH（12-29，GM）：`guji_manager.seg_land` 读原票时册名取 `_vol`／`vol`（原来落到网站书 ID 上找不到产物）；说明改为只读原票，不从人裁事件拼。

## [0.8.218] - 2026-12-29

> 发版说明（GM）：**0.8.218**。
> - 决定行读不出时只扣它指的格，不再停整本收单（史記收单靠本版恢复）。收单 ref 换到本版才生效。
> - 没首发过的册收单只记账、照常推库，不再每轮报错（朱楓林集第 2 册）。
> - 推库前关单闸预检，缺省只提示；转硬拦要另签。
> - 改书文的闸 `ops/ruling_guard`：改字与用户最新裁定不同的格列出来。
> - 执行机默认目标版本不随本版自动上移（仍由 `config/self_claim_target.json` 定）。CV_PIN v0.12.55（只管 CI）。三史重跑按 CV0 来信先等。

- PATCH（GM 12-29，CV0 签）：新工具 `guji_manager.ops.ruling_guard`：列出一批 book-text 改动里，被改成和用户最新裁定不同的格；合并班出放行号前跑，book-text `daily_merge.py` 只认零违例的结果。认不定是本人的裁定、已核／暂缓登记过的格只列不挡。

## [0.8.217] - 2026-12-29

> 发版说明（GM）：**0.8.217**。
> - 裁定之后书文又改过的格，收单和 land-web 不再改回旧字。收单 ref 和 land-web `MANAGER_TAG` 都换到本版才生效。
> - land-web 按文意栏落混用字组，不再把「已」改回「巳」。
> - land-web 控制台补落开关默认开（`LAND_WEB_CONSOLE: "1"`）。要关：`.github/workflows/land-web.yml` 改成 `"0"` 提交到 dev。换 `MANAGER_TAG` 后第一轮应落 0 格左右，对不上就关。
> - `uid advance --skip-char-suspect` 只停字对不上的页。
> - 待审卡重挂的写开关仍关着（只干跑）。
> - 执行机默认目标版本不随本版自动上移（仍由 `config/self_claim_target.json` 定）。CV_PIN v0.12.55（只管 CI）。三史重跑按 CV0 来信先等。

- PATCH（GM 12-29，CV0 签）：**裁定之后书文又改过的格，不再被旧裁定改回**。收单每轮重放早先的人裁批、land-web 对“事件已写过”的旧票，以前都不看书文后来改过没有，人工修错字提交（全唐文 #734／#767）改对的字被改回旧字（028／045 3 格进了正式版）。现在两条路落改已有字的格之前查书文历史：裁定时刻之后有非自动提交把这格改成别的字就不落并列出；历史取不到、人裁读不到也不落。用户在手改之后又裁的，裁定时刻更晚，照落。`fix(…)` 开头的提交一律算手改。`--from-batch` 重放同查，收单填 □／空格也查（点名格 `--cell-file` 不查）。被挡住的本人裁定＝书文与裁定不符，进 `ops/ruling_unlanded` 每日累积清单和看板报警。

- land-web 定时轮多一步控制台补落（来信 #198，`LAND_WEB_CONSOLE=1` 才开）：控制台／点选页近 3 天、超过一小时没进书文的本人裁定，每本每小时查一次，走 `land-web --from-batch --apply`。只补认得出是本人亲点的；加 `land-web --guard-later-edit`（裁定后改过的格停下）；方向未定的页跳过（`ai_hold/页方向未定.tsv`）。开关在 `.github/workflows/land-web.yml`：`LAND_WEB_CONSOLE: "1"`，**要关就改成 `"0"` 提交到 dev**；换 `MANAGER_TAG` 到含本条的版本才开始跑。宋書、晋书、停收、停落、等字组的格跳过。
- 修：`land-web --from-batch` 对混用字组（己已巳…）按文意栏落，原先按刻形会把「已」改回「巳」（CV0 签，来信 #205）。
- 新增 `ops/ruling_unlanded`（来信 #198）：数“用户裁定了、书文却不是那个字”的格（还是□／是别的字／格退号了），出看板指标 `BOOK.<ws>.ALL.RULING.UNLANDED_*` 与决定 id 清单；人核过的登 `tools/dianjiao/ai_hold/裁定未落已核.tsv`。只读。字按文意栏取（混用字组），每行核能否认定本人亲裁；停收、等字组的单列。退号的格按并入去向、裁定格号、重复半叶原位页找到现在的字再比，同格只看最新裁定，停落的单列（QTW 12-29）。- 书文缺字检查（`ops/book_lack`）：切分里认出了字、书文那个位置没有格的页。`uid_book_diff` 每日多出三个指标 `UID.BOOK_LACK_CELLS`／`BOOK_LACK_PAGES`／`BOOK_FRAME_PAGES` 和 `-lack.tsv` 清单；标 main 入账后当场提示页号。只报不拦。（GM 12-29：三史现有 52 页、353 字，大多是标 main 之后没换包或只换了别的页）

- `pending add --recheck` 也要带待审原因：没给 `--reason` 时，只有同格（或同 u）旧条目带着原因才放过；确实说不清要 `--allow-unknown --unknown-why`。旧条目的真原因不再被 unknown 盖掉。补开 □ 卡（`ops/open_blank_cards`）不再写 `stage_missing`（它意思是「管线缺件」），照实记 unknown，并带 `needs_human=false`、`recheck_origin=first_blank`（首发留□／补开、没人答过）。这两个字段只记不用，复审卡 AI 放行口径没变（GM 12-29）。

## [0.8.216] - 2026-12-29

- PATCH（12-29，U1 / 全唐文，`recheck` 根治）：`preserve_pending_reason()` 在没有 `prev_doc` 时也禁止把 `"recheck"` 写进 `doc.pending_reason`（退回 `"unknown"` 并保留 `recheck=true` 与 `recheck_origin`；`human_unsure` 补 `拿不准`/`看不准`/`看不清`）（#2543）。
- PATCH（12-29，U1，堵死旁路）：`ItemStore.put` 入口补 `or d0.get("pending_reason") == "recheck"`，防止调用方只写 `pending_reason="recheck"` 不设布尔旗标绕过清洗；`api/ops.py` `CARD_KEYS` 露出 `recheck_origin`（#2544）。
- PATCH（12-29，U1，统计与入口正交化）：`pending_stats.py` 不再合成 `"recheck"` 行，改为输出正交列 `recheck` / `recheck_origin`；`cli_pending.py` 硬拒 `--reason recheck`；`sheet_audit.py` 标记 `recheck_as_reason`；`pending_reasons.yaml` 将 `X04 recheck` 标为弃用（保留枚举顺序、码与优先级供旧数据读取与跨仓核对）（#2546）。
- PATCH（12-29，数据，全唐文）：`guji_manager/config/blank_pages.json` 登记全唐文 `995ejelvk0:121:122` 空白背面半叶（`CADAL01023040_0059.tif`）（#2541）。

## [0.8.215] - 2026-12-29

- PATCH（12-29，切分线，SCADA；只改列闸口径）：`seg check` 的「字块格高离群」不再计整理本字已证实的格（只留提示，入 main 前的闸不豁免；343 格里 150 格，看图 36 格 35 格切得对）；新子因「末格框线少一格」（`TAILF`）：末格只框住版框线、其余格全满而整理本说末格有字，要配 cv 含 #3030 的版本才报（#2537）。
- PATCH（12-29，GM）：cv v0.12.54 从 v0.12.51 单切、不带 0.12.53 的书名自动取，书名提示词检查不再按版本号大小把它当成带（`book_prompt.WITHOUT_TITLE_FALLBACK`）。
- PATCH（12-29，R2 搬 GitHub）：新命令 `guji mirror status|sync [--ws 书] [--execute]`，语料库、模型的版本自动同步到私有仓库 open-guji-core/guji-corpus、guji-models（一个版本一个提交，每个工作区一条分支，main 上 `versions.tsv`、`sha-index.tsv` 记账；仓库地址只在 `ops/github_mirror.py` 的 `REPOS`，`GUJI_GITHUB_MIRROR=0` 关）。`guji db push`（main 分支）、`guji model|font|corpus upload --execute` 之后自动调，**只是旁路**：失败只警告、记进 `~/.cache/guji-github-mirror/pending.json`，不影响 R2 发布和 push；`status` 列出漏了哪版，`sync --execute` 补推。读取侧回退在 cv（R2 缺文件时去副本取）。
- 挂卡取框加页图校验（来信 #103）：框所用页图和书文 cord 该页、本机现行页图不是同一版就不写框并报出来（`review/item_frame.image_mismatch`，land／pending add／item_reframe 共用）。卡照开，换页后用 item_reframe 补框。要比书文一侧需配 `GUJI_BOOK_TEXT`。
- 专名匹配：「地名＋侯」指具体某人时标官名（原标人名的自动改，结果带 retag）；「国名＋諡＋侯」仍标人名。
- 专名匹配（`tools/dianjiao/entity_match`）：`--era` 时代窗、邦名优先朝代条、汉郡国挂法、服䖍→虔（来信 #111）。
- PATCH（12-28，GM）：交单前对版预检多核一条：中心库 `books/<册>.yaml` 写了 `groups:`、而目标 cv 不许（0.12.55 起）就拒交，不用等执行机拉库后才停（#32768/#32769）。试新分组走实验分支改 `config/book_defaults.yaml`。
- MINOR（12-28，形近字线，用户点选「关掉这一批」）：关卡依据加点名批例外 `config/batch_close_ok.tsv`：用户明确同意连单一起关的 AI 批，逐格核过（书文现字＝裁定字、没有任何非 AI 意见、卡在批准之前开）才可关；只认批名全等，别的批照旧。
- PATCH（12-28，形近字线）：点名批关单例外（账校准登记表机制 `batch_close_ok`）的覆盖对象可加「清单=文件名」（`tools/dianjiao/ai_hold/batch_close_ids/`），只关清单里的单；清单读不到就一张都不关。登记 EX-114：用户在看图页确认的 837 张复审单（漢書、宋書 並絶統）。
- PATCH（12-28）：`guji policy near` 显示暂归一组的到期日与出处（读 cv `config/provisional_expiry.json`），过期才列提醒；旧版 cv 没有这个文件时照常出结果，写「没登记到期日」。
- PATCH（12-28）：`book_policy.behavior` 按书缓存（表没换就不重算），`guji policy near --all` 恢复到每本约半分钟。
- PATCH（12-28，形近字线）：文意多数票授权组加 59 对异义字（随 cv v0.12.55 登记表补登；旧 cv 上不起作用）；古书常互借的 9 对只登记、不授权。拒收未授权组的提示改成现行规矩。
- 测试与授权例外表跟随 cv v0.12.52 的形近字登记表（補𥙷、侯𠋫 不算异体，㐲伏、㨂揀 算异义，千干 不看图定字）
- PATCH（12-28，形近字线）：配合 cv 0.12.53，相同配置收进系列组：组配置顶层 `shared_models: <N>` 带组共用模型，拉取时一并核在不在，`guji policy near` 也认；文意提示词的书名由 `book_title` 自动填后，体检、待审统计、落库缺件码不再把「没有 `book_prompt.json`」当缺件（钉更早 cv 的册照旧算缺）。
- MINOR（12-28，形近字线，用户点选）：书性质 `carve.single_form`（用户看图确认本书只有一种写法的字，漢書、宋書各 30 字）→ 行为 `near.single_form`；`book_policy.single_form_ok` 判一格（整理本字、库首位都是它才算），`guji policy near` 的判法里会写明。书文等字组定稿后再落。
- PATCH（12-29，切分线，SCADA ILK-11「夹注未决」；只改筛查口径，不改产物）：`seg check` 的 JZN（夹注两半宽比 <0.6）接上参校字证实，与 cv `half_width` 同一判据：两半的参校字都在各自字形匹配前 3 名、上下邻格无反证的，是窄字挨宽字，降成「格高·参校证实」提示，不再算需钉子。三史 103 册现行包重算 786 列 → 314 列；豁免的抽 69 格看图全对。中缝切进字里的（教｜便）对不上参校字，照报。没有 align_ref／glyph_match 的包不豁免。
- PATCH（12-28，形近字线）：条目册号带前导零（宋書「022」「004」）时，对账读书文、查现行包按各种册号写法都试一遍；原来「004」试不到「04」、「022」读不到「22.char.json」，整册的卡被误报「夹注 AI 闸挡下」。

## [0.8.214] - 2026-12-28

> 发版说明：从 v0.8.213 起只摘签过的提交（cherry-pick -x）。解决汉书三批书名／补依据／整簇卡在 0.8.213 上关不掉（来信 #162），并带人裁出处历史行放过。cv 要求不变。对账时请把 GUJI_WORKSPACE 指到工作区目录、身份账拉齐（`guji db pull --only feedback/uid/`），否则对包核读不到格。

- 关卡对包核依据（来信 #151，汉书）：「整理本同字／机器首选同字」事件的 ref／machine 不再认事件自报，改由关卡读现行 main 包（口径同 land-web）；没自报值的旧事件只有 `config/pack_backing_batches.tsv` 点名的批次才补核。
- 点名的整簇点选（`config/tier2_close_ok.tsv`，汉书 24 格）按第 2 档结案；总开关 TIER2_CLOSE 仍关，别的整簇点选不受影响。
- 对账干跑的 `not_closed` 每张卡都写出实际挡在哪一步（整册书文与包不一致、停落、u 对不上、各类保持规则、保护名单读不到等），不再只给一句笼统的「被保持规则挡下」。
- PATCH（12-28，GM）：人裁出处核放过登记过的历史裁定（`config/human_origin_legacy.tsv`，291 行，(ws, id) 加 book／u／value 全对上、同一格没有更新且不同的人裁才算；12-28 截止不再加）。迁移工具抄出新 id 时记 `legacy_row`（新号须由原号派生）。（CV0 来信 #160／#161）
- 复审／夹注放行批名单按 `ai_hold_dir` 的口径取（读 dev 最新版），原来只读版本自带那份（来信 #162）。
- `pending remap`：按「格已不存在」非裁定关掉、u 账里确已没有现行格的旧卡不再占位（来信 #158／#159）。

## [0.8.213] - 2026-12-28

> 发版说明：从 v0.8.212 起只摘 CV0 已签的提交（cherry-pick -x），另带一处只改测试的修复。解决汉书书名卡对账关不掉（依据读错字段、补依据事件被当网站票）；换包对拍表改运行时读；新增 `db verify`。cv 要求不变。书名 72 格批进复审放行批靠运行时读 dev 的名单，不随版本。

- 对账／点名关卡读依据出处改读 `basis_note`（同 land-web），原先读的是登记代码 `basis`，「用户定口径」类依据一律判成没出处（汉书 72 张书名卡关不掉）。（CV0 来信 #142）
- PATCH（12-28，GM）：换包解除对拍表（`tools/dianjiao/换包解除对拍.tsv`）运行时从 manager dev 读，补一行对拍不用再发版；取不到按缺处理。版本绑定与误放=0 的要求不变。
- `guji db verify -w <工作区>`（或 `--ws <id>`，可加 `--only <路径>`）：只读核对库里的行拼出来和 `source_files` 登记的是否一致，对不上退出码 1；不写库、不动本机工作区。
- 拉库报「还原后对不上／sha 不符」时附上处置说明和上面这条命令（12-29 殿本两次直写改坏库，报错里看不出该怎么办）。
- PATCH（12-29，GM）：复审卡对账不再把 AI 级**补依据事件**（`payload.by=basis-supplement/…`、脚本通道）当成网站票（原来记 `no_ballot_kept`，汉书 72 张书名卡关不掉）。补依据事件按**原事件时间**和重挂时间比，原事件查不到就留开；读者票、人裁、网页通道和别的脚本 AI 事件口径不变，复审放行批闸照旧。

## [0.8.212] - 2026-12-28

> 发版说明：从 v0.8.211 起只摘已签的提交（cherry-pick -x）。对账真关放开（`pending-settle --apply` 按关卡依据真关；land-web 即时对账与 collect-all「待审对账」步仍关）。换包解除前提 `min_cv`＝0.12.54：有排除行落在书文真字上的册，要用 cv ≥0.12.54（tag 打出后把册钉上去即可，不用再发 manager）；旧 cv 上照样拦下不换。书线写人裁的机器 01-03 前升到本版。

- `land-web --cell-file` 加「依据类别／依据说明」两列；AI 点名填字没有看图以外依据的不落、不写事件。
- `land-web --cell-file`：用户点头例外对点名行生效，从严只认出处带用户消息号的行。
- `uid align-page --retire-blank`：按书线看图清单退空格的号。
- 落书文时在看板记来源包 `bt.land`。
- 对账真关硬闸放开（`settle_sync.CLOSE_RULE_LIVE=True`）。同时对账路径补上关卡依据：`pending-settle`（演练与真关）在原有各道之后再过 `close_basis_checker`，依据不够的不结案并按类别列出。没有 u 的卡对账本来就不关（plan 跳过），不变。\n- `scripts/land_web_loop.settle_after` 缺省改为关，`LAND_WEB_SETTLE=1` 才即时对账。collect-all「待审对账」步仍关着。\n
- PATCH（12-29，GM）：执行机自领时「上一单同一本书优先」原来比的是册号（不同书的同号册也算、同书别册不算），改按书 ID，让单子尽量落到已有该书中心库副本的机器上。限两条，免得大批量的书占住机器：只在同优先级、且比最早在排的单晚交不超过 30 分钟时优先；连续领同一本书满 8 张就不再优先，直到领到别的书。只影响自领，派单不变。
- PATCH（12-29，GM）：执行机单子结束后清中心库本机副本，改按最近用到（拉取／推送或单子结束）排序（原按目录 mtime）；`GUJI_JOBS_DATA_HOME_KEEP` 调大于 2 时，多出的副本只在盘余不低于下限（清扫线＋本机最大一份副本）时保留。缺省仍 2 份，保留行为不变。每单收尾前多记一条事件：副本份数、各多大、盘余、下限。
- PATCH（12-29，GM）：`guji db push/pull/sync --only` 放行字形库里的一个文件 `output/glyph_store/instance_u.jsonl`（字格永久编号旁车），推它不用带全部刻例图的完整副本；别的字形库路径照旧拒绝。空目录要先 `pull --only` 这个文件建起记录。
- PATCH（12-29，GM，CV0 签）：人裁出处核转拦日从 01-04 推到 01-11（回放误拒用户裁定 253 条，先修规则）。

## [0.8.211] - 2026-12-28

> 发版说明：从 dev 头切，撤回 af742cca（四类复审放行原因、夹注 conditional、owner_conflict_block，用户未答前不带；released 版把 conditional 当暂停）。排除失效名单的 manager 部分在版内，cv 侧未发版前换包前提闸会拦有排除真字行的册。CV_PIN v0.12.50。
> 换包要注意：min_cv 还没填、对拍表只有表头，凡有排除行落在书文真字上的册升级后换不了包（含不在暂缓名单的），没设 GUJI_BOOK_TEXT 时全部拦。要等 cv v0.12.52 和下一版 manager。

- PATCH（12-28）：表格页落库（`ops/table_land`）给表格页补进正文列后，后面紧跟标题又没有分段符的，在那列末字后补一个分段符（`tables.put_breaks`）。
- 执行机空闲轮询少发库请求：退避状态每 5 分钟查一次（原 60 秒），进出退避最多晚 4 分钟（PATCH）。
- MINOR（12-28，账号 B 表格线）：表格页能落进书文了。新命令 `python -m guji_manager.ops.table_land <书号> <册> --in <包>`：收 char v0.9＋cord v0.5 的表格包，给表格字发 u、重写制表符、升 patch、跑 book-text 的 `local_check.py --dev`，全过才推 dev；缺省只演练。`swap book-text`／`land-text` 遇到书文里已有的表格页一律照旧带过去，不再丢表、不再整类挂起。已知限制：表格字还不进身份账，网站上对它们投的票先挂起；`archive_ready` 和账书对账会把这些 u 报成「账里没有」。
- bench 副本改钉：钉子账末行已是要改钉的三层时改指末行、不再追加（避免 append_pin 的「不空升」拒绝，#32660）。
- PATCH（CV0 12-28，清开关；产物不变，缺省行为一字未改）：6 个放行口改一次性 `--waive`（allow_glyph_shrink、allow_stale_glyph_export、borrow_allow_empty、land_allow_no_glyphdb、pin_gap_ok、v01_allow_no_glyphdb）；删 `GUJI_ALLOW_WHOLE_BENCH`（用 `--allow-whole`）、`GUJI_AUTO_ADMIT_STALE_GUARD`、`GUJI_RECOMPUTE_SKIP_V01`、`GUJI_NO_BOOK_NORM` 三个关闭口和失效的 `GUJI_GUARD_IN_DB`。旧变量设着会报错或在启动时提示。
- PATCH（12-27，CV3）：`review/cands_field.build_cands` 不再把整理本字 `ref` 强排第一位（仅保留在候选表并标 `src.ref=1`，池外补在末尾）；内部 `cands.list` 严格按置信度（校准 `p` → 融合分／图像分）排序，参考字置顶交由网站显示层决定。
- PATCH（12-27，CV3）：同步 `open-guji-cv` v0.12.50 退役 `glyph_vis.accept_legacy`，`feedback/vis_queue.py` 不再读取 legacy 缓存答案。
- PATCH（12-28，GM）：uid align-page 并号闸放窄一种：最终号上开着的卡已在新格、旧号没有开着的卡、两号没有人裁／读者票（实字）时放行并打印；卡格查不到或任一条件不满足照旧拒（GM，WYG 提）。□ 退役那条路同样认（最终号只有一个 □ 书文格、卡在它的新格；两 □ 并一框时最终号格配上该框，不报空位）。
「请选定」卡（hard_pair、lib_unrecognized、手挂、人主动重开）只认开卡之后的人裁或读者票：AI 级、种子级裁定不再关它，对账和点名关（收单、落票、`pending resolve`）同一口径。
- PATCH：`ops/open_blank_cards` 提速：按册按（说明，AI 字）分组开卡、常驻一个 guji 子进程，整组被拒退回逐格并逐格列出；读回一条 SQL 查一批；书文每册只读一次；`--book-text` 可指别处。
- PATCH：开卡工具拉待审清单时，没有清单的全新册按空表处理（原来整册报「拉待审清单失败」不开卡）。
- PATCH：`pending add --per-cell`：一条命令开一批卡，逐格给说明与手工候选。
- PATCH：`gm3_cache` 只留手上这一册（整书一趟不再越涨越大，12-28 某机 23G 写满根盘）；3 天没用的单元自动清（`GM3_CACHE_TTL_DAYS`）；盘不够时 text crops／frame_char_check 停下报错，不再当「无产物包」跳过。
- PATCH：`scripts/check_prod_cache.py`：gm3_cache 里的册目录逐文件和远端包比内容，全部一致才可删（`--delete`）。
人裁出处核收紧：列表、字典里也要至少一项像凭据（链接、消息号、票号、簇号或 id），纯中文短句、凑一个数字或冒号的不算；`voters` 要计数大于 0 或带投票人；`extra.human_ref` 可以是消息号列表；备注里「用戶明確授權」这类中间夹字的自称授权也认得出。
人裁出处核认原始点选事件号：`extra.human_ref` 写 `evt_…`（事件号或批号）时，到中心库核有没有本人对同一册同一格同一个字的点选，查得到才算。`land-web --cell-file` 从出处里自动取。出处里只提点选页链接、没说「点选」的不再当点选记录。
- PATCH（GM3 写，GM 合）：`exclusion-lift` 读不到书文现字而名单有非图片格行时停下，不当放出 0 格。
`land --text --only-pages` 时，导出「护书文真字」那道只对范围内的格挡：范围外的 u／格号不一致列告警、写进报告，不再让整册停下。范围内身份账能证明 u 是从书文格号挪到新格号的（账已对齐、书文待换），按 u 把书文字留到新格号，不再当错位。
- PATCH（12-28，GM）：网站交不上的待审卡不再挂。`pending add` 按网站提交校验同一规则（`review/submit_guard`，对照 kaiyuanguji-web `cutConflict`）核书文 char.json，对不上拒挂（放行 `--waive unsubmittable_ok`）；`pending reconcile` 报本章会被拒的开着卡并记指标 `review/unsubmittable_open`；新命令 `guji pending submit-check all --book-text <检出> [--tsv]` 只读清点全库（12-28 实跑 436／45,271）。
中心库查询结果超过 D1 单次 50 MB（Worker v0.2.2 起回 413 `result_too_large`）时，只读查询自动分批重读，不用改各处调用。覆盖 `datastore/d1conn.HttpBackend.read`（pull、verify、备份等）与 `char_track._http_query`。
- PATCH（12-28，GM）：uid 发号（advance、align-page）前对齐远程书文。本机 book-text 仓缺这章时改用 GitHub main／dev 的（原来当成没出过书文，只看账发号）；读到本机的，发号下限再并上远程；取不到就停。table-land 推完提示 set-umax。
- PATCH（12-28，GM，CV0 复核第 1、2、3、4 点）：uid 退回还原——同一份切分、只是字块戳不同时也照当初的号还原；`advance --force` 不再绕开还原；有页还原被挡时 `uid advance` 退出码 3（执行机记 partial），uid 闸报出被挡页。
- PATCH（12-28，GM，CV0 复核）：标 main／`guji uid sync` 这条路也报退回还原被挡的页——带进返回、不记「已对过」、标 main 打 ⚠、`uid sync` 退出 3；自检见「还原被挡页」的失败单停交。
- PATCH（12-28，GM，接 4e0752b／319f0df，CV0 复核）：退回还原补三处。compact 汇总行记删掉的切分，退回到它整页挡住；旧式压缩过的册发新号时列 compacted_unknown_pages；换图那次流水线做的并号（其后目标号无新裁定／新卡／书文新用）可撤。新增 `guji uid rollback-restore` 按册补已错号的页（缺省干跑）。另修保留现行号时又把它记成作废。
`--waive` 放行现在写进中心库豁免留痕表（`POST /v1/waive_log`，Worker v0.2.2）。各字段按服务端上限截断，程序内部放行的票号由「内部」改为「内部放行」（服务端要至少 3 个字）。写库失败只告警，不拦本次运行。
uid advance：夹注整格／半格（a、b）对不上时不退号：账里 :2＋:2b、包仍是整格 :2 → :2b 的号带进新行；包拆成 :2a／:2b 而账里已有 :2b → 沿用账里的号，不发新号（via half_kept）。
advance：切分没变的页也核包内格都有 u，缺的点名进结果 missing_u／missing_u_pages 和 stderr，别的页照常入账；夹注拆半时旧号有人裁字：恰好一半是这个字就归它，否则两半都发新号、旧号记 gone（拆半裁定不符），结果单列 split_ruling_unmatched／split_ruling_unmatched_n。
拆半修正（GM4 12-28 审后）：夹注拆半两半的字都等于裁定字时旧号留在先读的一半、不退号；比字过本书码位归一表（异码位算同字）；拆半裁定不符的两半真开复审卡（候选＝原裁定字，命令层 advance 非干跑时开，失败点名）。
- AI不落格.tsv 加汉书首发 10 格（37、41、51 册各 1，52 册 3，53 册 4）：整理本放行字≠机器首选且是登记异体对、无人裁／读者票，首发导出留 □ 挂待审（GM3 12-27 清单 domain/GM/GM3/异体对match_ref-1227/汉书首发20册-窄口径格-逐格.tsv）。
- **册首发时 AI不落格.tsv 里本册缺 u 的行拦下点名**（GM2，GM4 12-28）：`launch.v01.blank_unbacked_ai` 开头用新函数 `ai_hold.ai_no_land_missing_u(ws, 册)` 查，有缺第 5 列 u 的行就 SystemExit，列出格号和现行 u（从这次的 u 映射取），补完再首发。别册、别书的缺 u 行不挡。同时撤了 5 行汉书过期行（换包删了格，记在删行已核）。
- 首发再核一步：本册带 u 的行按现行包核——u 不在包里、格号在包里却是别的 u、格号不在包里（u 在），都点名拦下（u 来自待审卡不来自书文，GM4 12-28）；只按 u 的 `-` 行 u 在包里就放。新 `ai_hold.ai_no_land_rows`。
- **AI不落格.tsv 补 u 列、过期行每日报警**（GM2，GM4 12-28 核查）：145 行没有 u 的补上 u（取现行书文；挡的格不变，只多一道按 u 认的保险，格号平移也认得出）；10 行汉书未首发册的行读不到书文，暂留。新 `ai_hold.ai_no_land_stale(cells_of)`：格号和 u 两头都对不上现行书文的行＝已挡不住任何格，`ops.ai_gap_daily` 每日一并报（读书文取 GUJI_BOOK_TEXT；没设不报）。闸本来就同时认格号和 u（collect 翻 u→格号、land_web 直接比 u）。
rekey-cells glyph-db --bbox-plan：旧实例补页图框清单（只算不写，写库归 CV3）：按入库时间认 u、页图没换（入库时与现行账框 IoU≥0.9）、现行 main 包读得到 bbox_page 才给框，证明不了的保持空并写原因。
- 执行机：单子收尾清 bench-cache 不再看盘余（旧版盘余 < 15 GB 才清，收尾时盘早已回升，cc-B-47 留 13 GB、cc-B-27 留 10 GB 从没触发过），改为每单收尾都清到 3 GB 上限内、只留最近用过的；别的单在跑、24 小时内有失败单仍不清；清了多少、留多少写进单日志。
- 单子收尾时本机盘余低于 15 GB，就清 bench-cache 里能重取的资源（本机没有别的单在跑、24 小时内没有失败单才清；bench 的 work/ 不动）；清了多少写进单子日志。
- bench 拉库后核本机 `books/*.yaml` 与中心库登记（sha256）：对不上就整拉重试一次，仍对不上就停并写明路径（12-27 脉经：册 yaml 写入没带 ws，旧缓存机增量拉不到，bench 用了旧 yaml）。
- 首发（launch/v01）导出后核：导出的 char.json 里每个 □（非 fig／unk 标记）都要在待审名单里（名单里的格 `guji land` 才开卡），有不在的就报错退出（`--force` 才继续），清单写 `blank_uncovered.tsv`；`ops.blank_cards.launch_uncovered`。
- 换包（swap/booktext）收尾核出 □ 没卡或检查没做成时，命令退出码 3，不再静默成功。（GM2 12-28）
- 允许变空表只有一个读法（`guji_manager/blank_ok.py`）：`--waive swap_blank_ok="ws或书id:册:u=依据;…"`，三项全对才放行，只写 u 的旧写法拒绝；换包（`swap.booktext.blank_ok_list(ws_ids, vol)`）、导出护真字、排除失效名单三处共用。别册、别书同号 u 不放行。
- 允许变空表读法加台账校验：`--waive swap_blank_ok` 点名的每格必须在允许变空表（位置用环境变量 `GUJI_BLANK_OK_TABLE`）里且状态是「生效」，不在、状态「待确认」、表读不到、没给位置都报错，不放行。排除失效名单对「用户写了部件描述」的格，事件没带 u 时按格号补现 u 再判私用区组字（全唐文 007:77:9:15 u12862）。
- 导出护真字：书文现格是「真字＋unk 无法识别」时，写回只留真字、去 unk（char schema 规定带 unk 的格 c 是 □，两者并存是旧数据的矛盾）；新结果是真字＋unk 同样去 unk，不静默、不变 □。每个去掉的 unk 在 `<章>.keep_real.tsv` 记一行「去掉unk：原 unk=…」。书文现字读口（换包暂缓解除条件、0 字页检查、主包 0 格普查）只看字、不看 unk。
- 换包：书文是真字、新包这格最新一票是「认不出」（没写部件描述）时，保留书文字、去 unk（报告 `unk_real_kept`），不再因新包的 unk 终态把真字变 □；写了部件描述或进了允许变空表的格照旧按新包。
新增 guji_manager/cell_decisions.py（按 书＋册＋u 取同格裁定，别册同号不串）和测试 tests/test_cell_decisions.py（含静态扫描：按 u 查 text_decision 的函数必须带册过滤）。起因：u 每册各自编号，12-27 反查脚本只按 u 对，把别册的裁定当成「更晚裁定」误判 8 格。manager 里现有按 u 查的地方扫过，都已按册过滤。
关卡核依据再加两条（GM3 12-28）：①AI 级（含作答者归「其他」的人裁级，如 AI 代升人裁）没有合格第二依据（basis_class 六类且过 basis_class_backed）的裁定不算依据；②判本人／内部写入者统一用 answerer（owner_pred 先探登记名单，读不到抛错、关卡本次一律不关）。
对账关卡核依据补 GM3 四条：以该格最新够格裁定为准；认不出票书文有字不关（两次作答才收，书文□类认不出可关）；裁定字≠书文现字不关（读不到书文／归一表也不关）；停落名单／现字冻结命中不关；退役 u 可关（格已删）。
对账关卡核依据按 GM3 再改三处：「两次认不出」把旧写法 figure 也数、同一次提交（原票＋收单转写）只算一次；u 不在书文时认不出不走「书文是 □」分支；格已删只对账里标 gone（真删）的关，并入别号（into）的不关、卡跟到目标 u。
关卡核依据（0.8.208）：事件带来源（extra.source）和事件 id 给 answerer 分档，关卡只认本人单独点过（own_tier==1）；人裁级但作答者不是本人的（内部转写、整页收下、别的会员、AI 代升人裁）按 AI 级，需第二依据；登记表 human_batch_hold 暂缓批的格整格不关（全唐文 647 行），暂缓登记表读不出本次不关。
删行闸（ai_hold_guard）：整表核过的登记点之后，被删的行不论多少、没登记提交号就补回照旧挡（零容忍，只影响被删的那几行，不停整轮；登记后放开）；没有登记点的表仍按旧阈值，先扫历史。新增 `scripts/ai_hold_unregistered_deletes.py`（扫历史未登记删行按书列清单；`--ci` 给新工作流 ai-hold-deletes.yml 用，只提示缺登记）。
- `pending resolve --close-kind`：重复／挂错格卡，被关这张的格上有人裁或读者票而书文字没落到票字的拒关；撤回关认环境变量 GUJI_ACTOR，不认 `--by` 自填。整簇点选「页面展示过」改查已核名单 config/cluster_shown.txt（第 2 档仍缺省关）。
- 挪号窄放行（列尾并格）新增「书文也核是 □」：账行是 □ 但 book-text 现字已是真字的格，不放行、不覆盖；land-web 把书文现字传给 frame_check（bt_char_of），没给则不放。
- **collect --dry-run 多报 AI 段**（GM2，coordinator 12-28）：`collect.ai_dryrun_report` 只汇总 plan_edits 已算好的计划（用的就是正式 ai_overwrite_hold），分「会落·补□／会落·改现字／留现字·同义异体／留现字·其他／与整理本不同／整理本字读不到」，打印并写 draft/ai_dryrun.tsv、ai_dryrun.md（工作流会随收单记录上传）；只在 --dry-run 里走，真跑行为不变；没票的册也能看。
- 旧名 GUJI_DECISIONS_STRICT=1 在新版 db pull 失败路径上按 _GUJI_DECISIONS_STRICT 处理（换版瞬间旧版执行方带过来的混版不停单），别的值仍报错；新增测试：代码里不许给已退役变量名赋值（tests/test_no_assign_retired_env.py）。（GM2 12-28）
- PATCH（12-28，GM2）：刻例来源事件号带迁移后缀（`~q`／`~r`／`~u`，可连加）时，撤决定自动退样本、字形库放行检查（已作废来源）、stale_check 查 u 都按「根号」认同一条裁定（新增 `event_root.py`）；原先只认 `~u`（退样本）或完全不认（放行检查、stale_check），会把抄件来路误判成没撤或找不到。`~basis_…`、`~数字` 不剥。
- land-web `--from-batch`（event_votes）返回的票补上事件载荷 `pj`：下游 user_nod／ai_overwrite_hold／lib_top_info 原来读不到依据（GM2 12-27）。带测试；**发进 tag 前要两书回放**（改后这些判断会看到依据，个别格可能由「落」变「拦」或相反），回放前别发。
- 字格导出（char-cord）最后加一道护真字：书文现字是真字、新结果却是 □／图／认不出的格，留书文字并记进报告（按 u 对格；与换包「有字变空」同用 `real_char.is_real_char`）。允许变空只有一路：进了「允许变空表」（`--waive swap_blank_ok="u=依据"`，与换包同一张表）；用户判非字的票本身不够，没进表的留书文字。导出后回读核实再打印「字留着」，没留住的算失败。首发册（无书文现字）不受影响。（史記 38 册 113:6:8、51:3:21a、49:1:8）
- 测试：test_pack_dir_of_honors_products_env_and_ws 的夹具补页文件（GUJI-903 起 decide_pages 看页文件，空目录不算有包），与 text_pack_gate 无关。
对账关卡：格已删（书文无此 u 且账里已退役）、格上没人裁／读者票的开卡可关，写明「格已删」；有人裁的单列不关；书文或账读不到判不了不关（settle_sync._gone_u_sets）。
夹注整格／半格（:2 对 :2a）：页闸（uid_book_diff／land_web 的单格核对和点名表）同 u、同格位且至少一边整格不再算 U_MOVED，按 u 落书文里那一格（两边都是半格 a／b 互换、换格号的仍拦）。账键始终跟包的格号走，不跟书文改。
- 换包暂缓解除前提自查 swap/hold_lift.py：册不在暂缓名单时五条前提（exclusion-lift 记录、cv、对拍误放 0 且绑版本、无 u 项登记、manager 版本）缺一条就拦并逐条说明；放行路径同样拦（hold.WAIVE_ENFORCE=True）。exclusion_lift.json 增 events_root／figure_rows。
- 换包暂缓自查：第 1–3 条「不适用」改为排除表任何原因的行都没落在书文真字格上才成立（后汉书 142 格版心列 not_text 例）；读不到不算没有。char_to_blank 兜底加 142 格反例测试。
- 换包「有字变空」清单：旧格是用户本人判无字的在条目里标「用户本人判无字」（不自动豁免，书线逐格放行）。
- 管线子进程（`python -m open_guji_cv step …`）也能读到排除失效名单：manager 的 hooks.startup 里同样注册现算入口。
- 新增 `python3 -m guji_manager.intake_check`：新册入库前的通用检查（编号、不丢字、空字有卡、夹注依据、章目录），只读，书线自己跑；说明见 doc/2-自动化流程/新册入库前的通用检查.md（GM2 12-28）。
- 停落名单没登记的书也停得住：新增 land_stop.known(ws)（书性质表登记的，或名单／登记表里出现过的）；filter_cells、guard_write、collect 收单路都改用它，不再只认书性质表；名单行的书没登记＝整本停并在原因里报书名（需先登记 book_traits）；登记表里没登记书的行按册＋页／u 拦那几格。（接 GM3 的宋书登记＋未登记报警）
- 停落名单读不出时，没登记的书也停（原来只停登记过的书）：读不出就不知道它在不在名单里；报错写「停落名单读不出／取不到最新停落名单」。读得出时没登记的书不在名单上照常放。book-text 里现有 41 个 ws，书性质表登记 18 个，没登记的 31 个（含 ZM 四库总目各册、99jcxqiv* 等）名单读不出时会一并停。
停落名单-u／账校准登记表：撤 WYG 核过位置的 140 个 u 行（后汉书 133、汉书 7；GM4 17:33Z，清单 ai-team domain/GM/GM4/停落加回核对-1227/待撤停142格-WYG位置核对.tsv 去掉重合度偏低的 2 格）。其中 28 格撤后即放行，其余 112 格仍被页名单整页挡着。
停落名单-u／登记表：撤后汉书 10 册 u40108（WYG 看图位置对；整页 214 仍在换图待核里挡着，不会放行）；7 册 u396 继续停，原因改为「框只含字的左半，等 CV4 整页求解」。
- 停落名单：撤殿本 01 册 u9656（58:4:3）、u21013（153:9:20）两行（停落名单-u.tsv 与账校准登记表.tsv 各 2 行）。停的原因是等用户定「卑」的录法，ZM 转用户 12-27 13:28 PST 答「录 𤰞」，ZM 看原图核过位置对、两格库里本有用户 10-15 点的 𤰞（人裁），由 ZM 落字。
- 停落名单与账校准登记表一次改两处：`account_release` 撤行现在同撤三份旧名单（停落名单-页／-u、换图待核）里对应的行（页按册＋页＋原因、u 按册＋u），状态不是换图待核的行加 `--approved-by "谁批的"` 即由命令登记删行已核；新增 `python -m guji_manager.account_hold` 加停（登记表＋旧名单一次写）。每日 `ai_gap_daily` 一并查两处对账，对不上列出来（方向：只在登记表＝旧名单撤了登记表还停）。
- `guji launch prepare`（首发导出）也照 `AI不落格.tsv`（按格号或第 5 列 u）把登记的 AI 字格出 □ 挂待审（pending_reason=ai_no_land，清单 blank_ai_no_land.tsv），人裁／读者确认的格照落；原先这张表只管换包和收单，首发不看。测试 `tests/test_launch_ai_no_land.py`。
- 机器列表的 manager 版本以同名执行方每轮报的 runner 串为准（云端机没有 uuid 文件、machine 表心跳一直报不上，列常年停在登记旧值）；runner 串新增 `p<准备段（管线 venv）版本>`，`guji job machine ls` 两者不同时并列显示，表里原值留在 manager_version_table。
- 新增 `python3 -m guji_manager.ops.main_zero_scan --ws <书id,…> --book-text <检出> --cache <json> --out <tsv>`：只读扫现行 ★main 包整页 0 格而书文有真字的页（无 page_check 的旧包现算），按标签缓存，供每日监控；表格列不算。
- main_zero_scan 区分新增／已知／超期（tools/dianjiao/main_zero_scan_已知.tsv，书线写说明和日期）：新增或超 14 天退出码 1。
点名关（收单 resolve_items、落票 _resolve_items、pending resolve）统一走 settle_sync.named_close_filter＝对账同一套依据判断，没依据拒、依据读不到一个都不关；pending-settle 硬闸拒绝用退出码 77，settle_step 报 refused（整步非 0，不当跳过）。
- GUJI-906：新增 `guji config norm-check`（ops/norm_consistency）：归一键在工作区 config/codepoints.yaml／book_defaults／册 yaml 与 book-text scripts/codepoints.json 之间的一致性检查，以工作区为准；新增不一致或登记（tools/dianjiao/canon_hold/归一键不一致已知.tsv，带负责人、到期日）过期即红。首次盘点 9 本书 139 行已登记（PATCH）。
- GUJI-906：manager 读本书归一表（charnorm.codepoints_of／codepoints_strict／required_norm）补读配置组层，与 cv 同序同层（组＜config/codepoints.yaml＜book_defaults＜册 yaml），两个读口共用一个读法；land-web 骨架把组版本文件放进数据目录并列入「该有」。原先写入路径丢了 wenyuange@27 的 別→别（宋书、晋书）。读两本用组 v27 的书和三本不变的书干跑：只多 別→别 一条，书文现字不改（PATCH）。
- 旧格号重录闸（old_key_guard）管到没有字的裁定：切坏 seg_defect、认不出 unrec、非字 not_a_char、判无字 nochar_ack 与图符、残损一样——同册同号同结论、不同 u、不同批的重录拒写；同 u 照用（GUJI-905）。
> 发版说明（GM2）：MINOR，配 cv 不变；只加只读命令和页单，不碰换包主路径。
- MINOR（12-28，GM2）：新图页同批换的框架（GUJI-895 评论 15491，用户 12-28 04:36Z 答「同批换」）：`python -m guji_manager.swap.page_batch plan|verify`。只认 `tools/dianjiao/ai_hold/新图页同批换页单.tsv` 里的页（三国志 05/10/18 共 12 页（档①换图）、三国志批 3 共 28 页和汉书 23:5–7（档②）；换前备份五样、换后必跑 verify、不过整页还原），不在单里一律拒，不是通用按页换包入口（平时仍按册换）。`verify` 只读：按 u 核账与书文同格同号、实字没丢、用户／读者裁定的 u 还在且字对得上、开着的待审卡 u 在书文且在原格址。
- PATCH（12-28，GM2）：推库把外键父表（books、workspaces）的行和所在文件的登记（source_files）放进同一个事务组，要么全成要么全不成；演练报 `parent_paired`（配对组数、没配成的文件数）。**超过字节上限（约 590KB 的 yaml）或语句数估计超过 d1conn 单批语句上限一半的文件不配对，仍分开写，可能行新、登记旧，靠推完的登记核对和每日检查（gm4_monitor GM2W.BOOKS_UNREGISTERED）兜底；写库登记闸转硬拦后这类会被 Worker 拦下，推库当场报错。** 另：gm4_monitor 每日档加写库登记闸两条检查（changes.ws 空、books 与登记 sha 对不上）。
guji pending add --reopen-reason 现在传到 ItemStore.add：已有读者／人作答的卡原先重开被重开闸拦下（理由只进了卡面，没进闸）。
- 清中心库本机副本前：把与基准不一致、被放行的本机文件（执行机自己写的 uid 账行）逐个列进日志（同时写进单日志）并备份到 `~/.guji-prune-backup/<工作区>/<时刻>/`（保留 7 天自动清）。备份前核盘余（备份总大小×2＋2 GB），备份后逐个比 sha；盘余不够、备份失败、sha 不等、核对出错都不清副本（sha 不等会删残片），并写进心跳备注，看板上可见。「有没推的改动」的原因里点名前 5 个文件。
- 清副本备份（GM4 复核补）：7 天清理只删时间戳命名（YYYYMMDDTHHMMSSZ）的备份目录；备份成功也写心跳备注（文件数、字节数、几号后自动删），备注按工作区记，后一个工作区成功不冲掉前一个被拦的；心跳备注带「备份目录里还有 N 份」。
- pull --force 拉库：本机只有、库里还没有的 corpus/stroke_moves/* 在整拉／增量还原后从 pull-backup 放回数据目录（仍算没推，清副本会跳过），不再只留在备份里。笔画归属表推库步上线前的过渡保护。
- 新增 real_char.py：书文「是不是真字」统一判断（私用区造字是真字，占位□〓▣与空白不是）；换包有字变空、excluded_check、导出读名单、换包自查共用占位集。加测试：三国志 365 格 pipeline 排除行换包两道闸都拦。
guji pending reconcile 与 land 同一关卡口径：套 land._skip_page_basis（登记不出书文页上的开卡照关，别页没依据的不关），加测试。
rekey-cells glyph-db 新增 --by-admission-pages：旧实例没有框时按入库时间（admissions.admitted_at）取当时账行里该格的 u，改到这个 u 现在所在的格；不用偏移表，证明不了的（入库前账里没有这格、u 已退役）只列单子。先 --dry-run，--table 另出依据清单。
- 执行机选版本改成一个函数（`jobs/release_pick.py`，只用标准库）：runner 自更新和准备段的 `ensure_manager.sh` 共用。名单（self_claim_target.json）读不到、格式坏、没有本机条目也没有 default 键时**保持本机现有版本**，不再跟最新 tag（0.8.203 试跑时派单机 cc-C-1 被准备段拉到最新 tag，名单没管住）；`default` 写空／null＝明确放开；本机版本低于最低版本（`_fetch_release(floor=…)` 参数，来源还没接任务库）才升到最低版本。选版本异常的说明写进心跳备注（「自更新：…」）。
- ai_hold.is_reviewed：先按完整批名精确查再还原老名；登记「X~basis」现在生效且只放 X~basis、不放开老名 X（老名已登记时 X~basis 照旧算复核）。（撤掉 3e2eef8b 的「读登记表跳过 ~basis 名」和拦截测试，总管 12-28 定。）
- 停落名单-u 撤全唐文 001 册 u21303 行：那一票是本人在切分档自填的字（pick_src=custom），应落「三」，之前误停（GM2）。
- 账校准登记表撤全唐文 001 册 u21303 行（GM4 64c71a2f 登记；那一票是本人自填字，应落「三」，已核）。
- 换包被前面各闸拦下时，guard-stop 提示末尾预告「有字→□ 且没开着的卡」会拦的 u（SJ：三道闸一次只报一道）；读不到库不报。
- land：补拉后的 `cache warm` 带 `--jobs`（按核数、每 worker 约 2G 内存压低），等子进程时每 2 分钟打一行进度（康熙 04 单进程逐页 108 分钟无输出）。
- 换包 worktree：不同 `--worktree` 用各自的分支名，同一 book-text 检出可并行干跑多册（后汉书 03 `cannot force update the branch`）。
- 存包／标 main 的 0 字页检查：基线（只告警）里现行书文已有真字的页不再放过（配 GUJI_BOOK_TEXT 才生效）；`UidMissing` 提示补上这一页账里有几格。
- 换包写书文后、提交前跑整段漏标检查（同 book-text check_punct_coverage 的 check_volume，不另写）：有连续漏标段先从旧书文按字对位带标点；带不过来的页自动记进 scripts/punct_pending.tsv，并写进换包提交说明和 stderr（页号、字数），只提醒不拦换包。汉书 14 回放报出 140–142 页（175 字）；汉书 13、15 不报。
表格格（col≥100000）安全：①advance／uidsync：账里已有的表格格不在切分产物里时原样带进新行，不记 gone、不退号（via table_kept）；②换包：书文里的表格格不在新包里、也没被 carry_char 带过去时拦下并说明，不当删格；③`uid align-page` 新格发号下限取账与 book-text 大者；④`uid advance --no-book-text` 只在 main、dev 都确认没有这册书文时才许（有书文或读不到都停）。
- text_change_audit：`git log`／`diff-tree` 失败时抛带 stderr 的错，不再静默当作「没有提交」（main 合并后跑测试偶发 KeyError '其它手工'，看不到原因）。
关卡：第 2 档（整簇／整页点选）开关 TIER2_CLOSE（默认关，GM3 点头前不开）开时要书文字＝点选字且查得到页面展示记录（extra.artifact／selection）；手工关新增 pending resolve --close-kind（重复卡／格已不存在／挂错格／撤回自挂卡，机器核，doc.review=nonruling，不冒充已裁定）；依据读不到记 review/close_basis_unreadable。
「两次认不出」终稿：只数用户本人（owner_ids 登记账号比对 payload.by／submitted_by，level 只作辅助），AI、读者、别的会员不数；同一次作答去重次序 extra.overrides→点选时刻→1 小时聚类；关卡与 tools/gm4_monitor._two_unrec 共用 settle_sync.user_unrec_answers；本人名单读不到一律不关并告警。
uid：`guji uid remap-page` 对还没出过书文的册也能跑：先在 main、dev 确认没有这册书文（读不到或查不清仍停），新号取账最大值之上。（advance 对账里作废号的复活口径另行定稿，本版 advance 行为不变。）
- 字格身份账自检：同册同一个 main 包标签的 uidsync 因要人核（blocked_retire／号上旧字对不上）失败后，停交 30 天（原 12 小时窗一过就又交，脉经 1 #32175→#32467）；换 main 包标签才再交，书线核完可手交。
GUJI-903 第一刀：新增 `guji_manager/unchecked.py`（检查缺输入＝「未检：缺什么」，单独计数，不算错也不算通过；放行／落字闸用 `blocks()` 当不过）。`seg_check.jz_geo_rows`（JZN／JZFLAT）缺 row_segment／cell_shrink／char_decide（含旧包没有 char_decide、seed_admit）或产物读不出时不再静默跳过，记入未检并在 seg check 收尾 stderr 汇总；宽捕获收窄成 OSError／ValueError／KeyError／TypeError。其余检查／闸（cand_gate 等）在 GUJI-903 第二刀。
cand_gate：异体对／形近字组／文意混用组登记、ref_coord_tier.json、book_mixed_floor.json、同义异体登记读不出时记未检（unchecked.GLOBAL），宽捕获收窄；闸的保守方向不变（读不到＝只认同字／不放）。
cand_gate.mixed_groups：ref_coord_tier.json 读不出时不再用空撤销表（会让被撤的混用字组豁免复活＝变松），整体不豁免（更严）并记未检。
cand_gate.check_cell：异体／近形登记没读全（make_related 的 degraded）时，邻格错位闸判不了，AI 字不放、进待审（原因「未检…不放」），不再因 related 变窄而少拦。
定字产物目录统一读口：17 处写死 `char_decide/` 的（seg_model_check、ai_hold、uid、ops 里 ghost_cells／head_gap_report／jiazhu_placeholder／blank_cards／lacuna_fill_plan、swap 排除名单与 pair_clf 找包、launch v01／blank_unbacked、jobs 页表闸丢票）改走 products_io.decide_dir／decide_pages／decide_page_dir／layer，旧名包（只有 seed_admit/）不再静默当空；殿本 21 册旧包实测：排除名单 0→40 格、ghost／列首缺字扫 0→226 页，新名包（宋书 25）前后不变。加测试 test_no_hardcoded_char_decide_dir 防再写死。
对账「新单没列就关卡」只关该格有够格裁定（人裁／读者票／带合格依据的 AI 级）的卡，没有的保持开着，计「留（无合格依据）」；读不到库一张也不关（review/settle_sync.close_basis_checker，land 与 guji pending reconcile 都接）。起因：305 张 pipeline 自动关卡（汉书 256、康熙 49）关卡理由只有 pipeline。
收单比对 text_pack_gate：取完登记表立刻试读（registry_probe），读不出或行数为 0 本轮告警并按未检停；停册数（review/collect_hold）、登记表读失败（review/registry_read_fail）按册推 scada。
对账关卡核依据：没传 has_basis 默认不关；无依据按类别计数并推 scada review/no_basis_open；认不出两次作答（按作答时刻、一次作答多条记录只算一次）才算关卡依据；登记表／裁定读失败重试一次；停册指标值没变 24 小时内不重写。
- `guji uid revive --unmerge`：撤并入——并入别号、但书文仍在用的号放回旧格（只收 into 的号、书文里正挂在这一格、必写 --why、框取账里旧框；该格现行已有别的号则拒）。
- uid advance／sync 推账前的「退役 u 书文里挂着字」闸，现在并入（into）的号也查（以前只查 gone，脉经 3、5 册并掉 4 个书文在用的号漏过）。
首发（launch v01）前自动对一遍中心库本人／读者最新带字裁定与包里该 u 的字，有差写 human_not_in_pack.tsv 并拦下（--allow-human-gap 放行）；读不到中心库不首发。
- land-web 点名表（--cell-file）新增可选列 page_sha（页状态戳，账里该页现行行的 cells_sha）：有就带进票，按「有戳比」核页状态，不再按时间比；没有照旧。用于判字时的页状态与现行账同一的 AI 点名格（GM3 12-28）
排除失效名单不按来源挑：human、rule、gate、pipeline 来源行书文现为真字都放开（三国志 365 格版心）；私用区组字（全唐文 007 u12862）护住；老事件没 u 用书文现 u 补；对不上 u 的由 cv 停这一册。限制：gate／pipeline 行无页图摘要，换图页的册先不重放（GM3 12-28，0.8.209）。
排除失效名单扩到所有人裁行与规则行：书文现为真字的排除行（版心列 not_text、damaged、crop_defect、not_a_char 等，不只图片格）也列入，重放、换包不静默变 □；cv 侧规则行所在页同样要新鲜名单（GM3 12-28，0.8.209）。
- FORM_FIRST_PAIRS 再加 8 对（CV0 12-28 归类）：㐲伏 㨂揀 嵷嵸 涅𣵀 礡礴（同字异体）、樵藮 炎𤆌（待定从严）、冈罔（默认照刻形）；这些字对文意不放、留待审。（GM3）
停落名单：宋书登记进书性质表（land_stop.BOOKS 取自它，无特殊性质）；名单里出现未登记 ws 的行（含登记表并入的）加载时报警，land_stop.unregistered_ws() 可查。现有名单无被忽略的行。
- 书性质驱动迁移（GM3 12-28，行为不变，新旧对拍 0 差异）：写库锁文件表 write_lock.LOCKS、换包「书文有字就不改」KEEP_TEXT_BOOKS、swap doctor 数据目录严格度（原写死殿本）改读书性质 write.lock_doc／swap.keep_text／write.lock → 行为 write.lock_doc／swap.keep_text／doctor.datadir_strict。
- 书性质驱动迁移（续，GM3 12-28，行为不变）：seg_check 只当提示的旗 BOOK_HINT_FLAGS（史記 BLOCK）改读书性质 seg.hint_flags；workspace.yaml seg_check.hint_flags 仍优先。
- 书性质驱动迁移（续，GM3 12-28）：collect.WENYI_BOOK_NAMES 改读书性质 wenyi.registry_name（四本，取值不变）；写库锁检查在书性质表读不到时从严拦下（退出码 1；--waive lock_waive 可越过），不再「出错不拦」。
- 删除固定分钟写库窗口（GM3 12-28，GM2 同意）：write_window.py、pending-settle --force-window（带上报错）、vol_gate／land_web_loop／settle_step 里的窗口等待与判断；GUJI_WRITE_WINDOW、GUJI_WRITE_WINDOW_LOG 进已退役变量名单（启动提示）。该窗口早已缺省关闭、由写库锁取代，行为不变。
- pending-settle --apply 补写库锁检查（GM3 12-28，总管令）：复用 cli_db._write_lock_guard（action=settle），别人持锁退出码 75、写清持锁人与范围，书性质表读不到从严；干跑不查；settle_step 把 75 当「本轮跳过」。
- uid web-backfill --write 过写库锁（别人持锁退出码 75，只干跑不查）；直连库写入口登记 u_web_backfill 由「待定」改「已过锁」；test_write_window_retired 改查本仓文件不靠 import。
- decisions_client.check_human_origin：level=human 且提交人不是用户本人账号、只称「用户授权」无消息号／Jira 票＝硬拦；无任何结构化出处先告警（近 7 天回放：拦 647＝全唐文 user-authorized/AGY，误拦 0，告警 807 来自 cell_file 等自由文本出处）。
- human 写入出处核改版（GM4 1831）：非本人账号（只认显示名＋owner_ids 名单）写 level=human 要 extra.human_ref（cmsg_／GUJI-，只验格式）或非空点选记录；自称用户授权无出处立即拒，其余过渡告警，config/human_origin.json enforce_from=2027-01-04 起拒；submit_many 列全部违规 id；land_web cell_file 人裁行从出处取 human_ref；账校准登记表机制 human_batch_hold（land_web.human_by_book_u 跳过暂缓批，EX 行登记全唐文 647 行，到期 2027-01-11 续停）；gm4_monitor human_origin_remaining。
- human 出处核第二版（GM4 1845／CV0 1854）：点选值核内容（含授权／同意措辞的不算；prov 须 cg_／cmsg_／GUJI-，selection／artifact 须链接或「集合:记录」）；显示名（sheldon 系，不分大小写）只当线索，无凭据只告警不硬拦（warn_name），自称授权无凭据照拦；身份判断留给 Worker 令牌。
- human 出处核第三版（CV0 1857）：prov 是溯源字段，dict 形的 prov 只认里面有簇号／消息号／票号；其它结构化点选键看叶子内容；点名表新增可选列 human_ref（cmsg_／GUJI-，格式不对报错）。
- ruling_void 撤 confirm 时的「来源库人裁刻例」提示：evidence.level 明确是 ai 的不再报（旧入库口把 AI 事件也标 provenance=human，是假警）；没记 level 的照报。（GM3）
豁免记录写中心库的客户端方法与 waive._post_log 已备好（CV0 /v1/waive_log，#339），WAIVE_LOG_ONLINE 默认 False，待 CV0 上线通知后打开。
- wenyi-batch gate 加「理由核」（GM3 12-28，GM4【1679】）：两路 why 里「」引文须能在本格上下文里找到，没有引文或对不上的格不放（hold=理由核）；同一句 why 在一批里占 ≥20%（且≥5 次）或去重后不到一半，整批停（退出码 2）。why 本来就随事件写进 payload.routes[].why，不新增表。新模块 wenyi_reason_check.py。
- 理由核补强（GM4【1687】）：引文和候选字挖空后句式占 ≥50% 整批停；单格只引一边写旗 reason_side（只记旗，真批近形批158有六成这样，不能停）；gate 固定出 sample.tsv（≤10 全看，否则抽 40），finish --apply 要求 sample_review.tsv 填完且无「问题」。规则见 AI放行规则.md §27。
- 理由核再补（GM4【1693】）：挖空句式占比阈值 50%→30%，并加「n≥20 不同句式占比<20% 停」（句式轮换；真批最高 24%、最低 61%，不误停）；抽查换人：gate.json 记 sample_sha 和写批人，finish --apply 核 sample.tsv 在且 sha 对得上、抽查表格号逐个对上、结论全填、抽查人必填且不等于写批人，老目录没有 sha 也拒（重跑 gate）；抽样只抽过闸格，≤40 全看。
- gate 加音注反切位置不放（待判字右边 3 字内紧接反／切，GM3 12-28；AI放行规则 §27.5）
- `guji decision consumed-sweep --legacy --apply` 必须带 `--ticket <卡号或原因>`，没带就拒（退出码 2）；演练不要。起因：12-13/14 整批标 superseded（GM4 12-28）。同时 gm4_monitor：text_vs_latest_human 支持已知差异基线（监控已知差异.tsv），HELD_HUMAN_DIFF_N 与暂缓批排除。
gm4_monitor：CLOSED_WITHOUT_DECISION 把「用户整批同意」(basis=user_rule＋cmsg_ 号、值＝书文现字）单列 CLOSED_BY_USER_BATCH_CONSENT；REOPEN_ON_HUMAN_CELLS 按重问理由拆出 _WITH_REASON，只对无理由的报警。
gm4_monitor：读库单次 60 秒超时、3 次重试（含连接重置）、整轮 45 分钟总时限；ghost_reopen_cards 改成按册文件每 80 张批查上一行（原每张候选一次查询）。
gm4_monitor：CLOSED_WITHOUT_DECISION 把同册＋u 已两次认不出收卡的卡单列 CLOSED_TWO_UNREC（照样报数）。
- 对账保护补登记（GM4 12-28，总管令）：史記 4 张 SJ 12-25 开的揚/楊 hard_pair 选定卡（pi_c82573f727a7、pi_cf5090d01f6e、pi_c2957cf82e2e、pi_23e8b8605952）登记进账校准登记表 EX-108～111（机制 settle_skip）；0cf2a1322 删 settle_skip_items.json 时漏迁。只让卡继续开着，随时可撤。
- 多数票授权组（`feedback.majority.GROUPS`）与 cv 形近字组登记表对齐：`p:傅傳`（同 `fc`）、`p:閏閨`（已含在 `men`）删去重复项，`p:烏鳥`→`nf_wuniao`、`p:丸九`→`nf_wanjiu` 改用登记表现有组号，`p:鐡鐵` 是登记异体、撤授权；加守卫测试，对不上的组逐条登记理由。授权的字对只少了 鐡鐵 一对。PATCH。
- 多数票授权组撤 `p:嵷嵸`、`p:涅𣵀`、`p:礡礴`：逐字查证是同字异体（hanzi 仓 `doc/争议字对-字义查证-2026-12-28.md`），异体对文意只能拦不能放。三对原本就被 `FORM_FIRST_PAIRS` 拦着，放行结果不变。PATCH。
- 账校准登记表加脉经 1 册 u1622（14:9:16b 摇）：用户认不出留现字待审，与停落名单-u 同行（MJ）。
- 停落名单-u 加脉经 1 册 u1622（14:9:16b 摇）：用户先点认不出、后点图形，按 GM3 认不出口径留现字待审，防收单自动落 □（MJ）。
- PATCH（12-28，形近字线）：形近字解析器 `guji policy near` 认册配置列表的加减写法 `{"+": [甲], "-": [乙]}`：值按下层列表加减，出处写「下层＋本层」，不再当整键盖掉报警。`guji db pull` 按书 `groups.model: [<组>@<版>]` 拉组共用模型并查有没有那一套，缺了报错；新增 `guji config-group publish-models` 出一套组共用模型。没用新写法、没点名的书行为不变。配 cv 未发版的组共用模型与加减写法。
- PATCH（12-28）：未／末、刺／剌 不凭文意放的规则补到写入闸（`release_write_guard.check_event`，文意各通道），与多数票同一条（定义只留 `near_pairs.not_judged_reason` 一处）。此前两路文意（wenyi-batch）那条路没拦。例外：未／末 的待审原因是 `group_abstain`（字组模型跑过、分不清）时照常按文意放。人裁不受影响。
- MINOR（12-28）：新增 `guji policy near <书> <字对…>`：一对字在某本书里最终怎么判、每个值出自哪层（全局登记表／系列／书／册）、缺什么、哪里被上层盖掉；`--all` 出全部登记字对一张表，`-w` 用本机书仓，缺省从中心库只读取配置。只读，不进产物指纹（`near_policy.py`）。
- MINOR（12-28）：新增 `guji policy near-share`：同系列几本书各存一份的形近字模型（书性质 `near.shared_models`，现为文渊阁三史）内容不一致或有书缺时退出码 1。
- 性质模型 P3 B1 续：lib_backfill 书层归一字对跳过名单改由书性质 char.fold_skip 推出（全唐文 巿市、殿本 刋刊，值原样）；整册重型 bench 拒收（脉经、后汉书）改读账校准登记表 EX-112（whole_vol_bench_hold，带到期日，读不出登记表＝全拒）；新增 CI：代码里写死书名只许减少（PATCH）。

## [0.8.210] - 2026-12-28

> 发版说明（GM）：0.8.210 ＝ 0.8.209（main 6ce036df）＋一处修复（599c21aa，即 dev 8233bab2，0.8.210 原清单 11d）。只改 bench 副本钉版本，不碰识别、收单、落字。land-web 与收单用 0.8.209 即可，不用追本版。原 0.8.210 清单顺延 0.8.211。

- bench 副本改钉：钉子账末行已是要改钉的三层时改指末行、不再追加（避免 append_pin 的「不空升」拒绝，#32660）。

## [0.8.209] - 2026-12-28

> 发版说明（GM2）：0.8.209 ＝ 0.8.208（main 28c5d4c4）＋ GM3／GM4 签字的提交（GM4 总表 ai-team domain/GM/GM4/签字总表-0.8.209-1228.tsv）里能独立打上的，加名单数据。定点 dev 头 5429c12d。
> 带：uid advance 复活口径（38ef755d）、scan-revived（aa9dee07）；夹注两路核模型（0521b179）；答复者整簇档位（992f9a4e、4642be12、43039f09、bbbb4453、10053d74、f40fd6d8、5326b420）、e37c13d9 守卫占位符、全唐文 647 行登档（ed7d29b8）；导出护字（取 24fc5579 状态的导出文件）；收单 collect_hold 整册在收票之前跳过（ebf972fb）；名单数据（停落名单、删行已核、账校准登记表含脉经 1–6 停收原因、已复核批、已按页核过册，殿本 43 册 u47 撤停落）。
> 没带（归 0.8.210，总清单 ai-team domain/GM/GM2/收尾-1228/0.8.210总清单.md）：关卡核依据整组与依赖它的 192bf962、0055d8b5、2c95eba8（--close-kind）、4126437d；排除失效名单（f8439a5e 及其后各笔，含 efaf74b8）；换包侧 8871661a、hold_lift 的 2971eff2；land-web 点名表 page_sha 可选列（abd3d8cf，复审不通过）；预热续跑 58818d2a；殿本按簇选页 909 行档位（b8719716）；监控栈。
> 必读：①收单：脉经 1–6 登记停收，新版整册在拉票之前跳过（不拉票、不写事件、不消费票，解除后照收），登记表读不出按全停；GM4 干跑脉经计划写事件 160→0，脉经 7、三国志 03 正常册照收这一项没验到；②导出：上线后第一次导已有书文的册要看日志里 mismatch 的 ✗ 行，回读对切位变过的格不报；③第 2 档整簇点选不据此关卡（关卡新规则未带）。

- uid advance 对「账里作废的号被配回现行格」改口径：①这一格现行行已有现行号→保留现行号；②remap／rebind／align 人换过的旧号永不自动复活，发新号；③同页同格（格号同或框重合）→复活并记 same_cell；④其余发新号，结果里列「旧号→新号」（`renumbered`）；⑤④里旧号带用户裁定→停（ReviveBlocked，书线定）。书文作废号的检查照旧在后面。
- answerer_tiers：占位符改回直写书号（守卫登记例外）、认不出的占位符直接报错；殿本 41 行点选补成本人档1；zm-revvoid-ubackfill 12 行、ZM-remig 10 行改待查。
- 收单（--books auto）：账校准登记表 collect_hold 登记停收的册在收票之前整册跳过（不拉票、不写事件、不消费票，票留在游标欠收里，登记撤了下一趟照收）；登记表读不出按未检停（GM4 干跑 52352807386：之前脉经 1–6 仍会收票并计划写 160 条人裁事件）。
- 导出护字（0.8.209，GM3 签 b62e87cf、GM4 签 24fc5579 史記部分）：认不出（无法识别）而书文现字是真字的格，导出不导成 □（keep_prev_real）；写回去掉 unk 标记、留字清单写 keep_real.tsv；按事件锚 u 找书文现格，u 与格址对不上的不写并停；允许变空表按 ws:册:u 登记、读不出表就拒；`real_char` 统一「是不是真字」（私用区造字是真字）。已知：回读对切位变过的格不报（0.8.210）；上线后第一次导已有书文的册，要看日志里 mismatch 的 ✗ 行。
- `guji uid scan-revived [册…] [-o tsv]`：只读，扫身份账里「作废号被复活、顶掉更晚新号」的格（汉书 41:109／213 同类）；根因修复是 38ef755d（advance 的 _rematch 路径拉回作废号）。
- `guji uid remap-page` 映射单行尾可写 `!书文号`（账跟书文走，汉书 07／09 表格册）：只收点名格，该号账里已作废且现行无别格在用，书文本格用的正是此号、main 包有此格，现占号须同单「作废」并过人裁／待审查，挂在此号的裁定字须与书文字一致；账行记 revived＋follow_book_text。
- 夹注半格 AI 放行（§25）核两路模型：`ai_hold.jiazhu_ai_allowed` 的 `wenyi_2lu` 在载荷读得到两路 model 且是同一模型时不放（同一模型采样多次只算一份文意证据）；读不到 model 的老事件按原样。doc §25 写明「两路须不同模型」。（GM3，GM4 12-28 请求）

## [0.8.208] - 2026-12-28

> 发版说明（GM2）：0.8.208 ＝ 0.8.207（main 42d20466）＋两处小补丁，只带这两处，原定 0.8.208 大清单顺延 0.8.209。
> 必读：①0.8.207 的「读名单护真字」只保护导出，不放开换包，换包继续暂缓；②事件日志读不到的册不要导出落书文（名单里有图片格／认不出行而日志读不到时现在停下，退出码非 0，不再导成 □）；③导出不要用 --no-prev-char（这册书文里已有、或读不出有没有，一律拒绝；只有首次出册才许）。

- 导出：排除名单里这册有图片格／认不出行而事件日志读不到 → 抛 FigureLogUnreadable、导出非 0 退出，不把书文真字导成 □；名单里没有这类行的新书照常导出（GM4 2090）。
- 导出：`--no-prev-char` 不再能静默关掉「认不出而书文是真字不导成 □」的保护；这册书文里已有、或读不出有没有，一律拒绝（GM4 2085）。

## [0.8.207] - 2026-12-28

> 发版说明（GM2）：0.8.207 ＝ 0.8.206（main f5440224）＋ GM4 签字的提交（逐笔表 ai-team domain/GM/GM4/签字-0.8.207-1228/逐笔意见.tsv）里能独立打上的，加名单数据；不从 dev 整段切。带了／没带表见 ai-team domain/GM/GM2/0.8.207-清单/。
> 带：对账硬闸（pending-settle --apply 默认拒绝真关，CLOSE_RULE_LIVE=False，0.8.208 放开）；答复者分类 answerer＋待查组（a9302a41、1167ed2d）；无字保护一直开（GUJI_SWAP_NONCHAR_HOLD 入已退役变量）；读名单护真字整串（只管导出）；参校指纹组（gm3-ref-207）；rekey／advance 的几笔小改（d446b1a7、03efce9b＋2da93bb6、794acdb1、2348facb）；挪号放行四笔；夹注半格 □ 回填不写（0da4ad25）；ref-guard＋ver-report 只带文件，不带两个工作流，防呆等 GM4 换到 0.8.207 读回后再合 dev；名单数据按 dev 取（含三国志 02／06／07／11 收单 collect_hold）。
> 没带（排 0.8.208）：监控栈（gm4_monitor）、uid／advance 栈（a3c6b8ab、ce4a7139 等）、换包栈 27 笔、关卡核依据整组、刻例带框、restamp-stale 本体（7944673d，3e053c1d 只带 cell_ref／land_stop 部分）、新图页同批换页单等新格式名单、zero_text_known 的删行（保留全唐文 060:93）、e37c13d9（直写书号＋占位符报错；answerer.py 暂记书 id 基线 1）、195dedb7。
> 必读：①pending-settle --apply 在新关卡规则上线前一律拒绝真关，干跑照旧；②答复者分类只用于无字保护，关卡用法在 0.8.208；③读名单护真字只保护导出，不放开换包；④三国志 02／06／07／11 册收单暂停（collect_hold，到期 2027-01-04 续停报警）。

- adopt-book-text：被顶掉的旧号书文里没去处时，拒绝信息直接给出 --allow-gone <u> 的做法（后汉书 05 的 161／213／214 页因此一直没补登）。
- answerer：大写 Sheldon 行的来源取 extra.source 等全部来源文字（row.source 常是空串），登记页来源的用户本人行不再被当 other；史記 08:1807、08:20940、10:237、02:42425、41:509 的无字保护因此恢复。
- land-web 第二道框核对：补格后同列格号整体后移（u、框不变）不再拦票，按 u 落到现格；要账行 promote／advance、书文现格 u 等于票 u、列内 u 集合不变或只多新插入的 u，任一读不出照旧拦。
- land-web 第二道补窄放行：同列里不见的 u 是并进紧挨着的格（两边原来都是 □ 或没记字，并后框罩住原框），且票格不是、也不紧挨并格处时放行；有字、框没罩住、票格紧挨、读不出一律拦。
- 换包：用户本人答过「不是字／残损／认不出」且书文是 □ 的格，新包的字不再填（保护一直开，删除 GUJI_SWAP_NONCHAR_HOLD 开关）；登记账号的票不论票行级别按本人算。书文已有字的格字不动。
- 换包干跑：保住 □ 的格（用户本人答过无字／非字／损坏、认不出）逐格核有没有开着的待审卡（读中心库 pending_live，u 空的卡按格址认），没卡的写 nonchar_keep_no_card_volNN.tsv；结果字段新增 nonchar_keep_no_card（读不到库为 None）、nonchar_keep_unrec（认不出类数），与 人裁无字_新包有字 一起供看板按册取数。
- rekey-cells：旧格在账里先后被两个以上不同的 u 用过时单列「歧义」、不自动改（实例属于哪个 u 键分不出，会把一个字的刻例挂到另一个字上）；列号改键整表拒，页偏移表要 --allow-ambiguous-pages 人工点名页，且实例自带框对目标 u 行 IoU≥0.5、对现占用者 <0.5 才写，实例没有框只列单子不写。旧格只用过一个 u 的，先 advance 再 rekey 与先 rekey 再 advance 结果一样。
- rekey-cells 局部改号表：新格可写「列:格」（列号也变）；改列号的行改键前按（册,u）核旧格与新格是同一个字格，读不到账或对不上整表拒绝。
- rekey-cells 加按页列号偏移表（表头 册／页／列偏移，配 --shift-book）：把这些页上字形库本册每个实例的列号整体加偏移，逐格核旧格 u＝新格现行 u 且框 IoU≥0.5，同页任一格对不上整页不改并点名，缺省仍可 --dry-run。
- rekey-cells 改列号核 u：旧格的 u 看账里全部历史行（旧格用过的 u 里有新格现行 u 即同一字格），不再只取最后一行；先 advance 再 rekey 与先 rekey 再 advance 结果一致（三国志 02:77 误报 8 处对不上）。
- 对账真关硬闸：新关卡规则上线（0.8.208）前 pending-settle --apply 一律拒绝（settle_sync.CLOSE_RULE_LIVE，命令入口和 sync_workspace 各拒一次，只演练不受影响）；对账关卡 why 末尾记运行来源（工作流名＋run id 或主机名）。
- 换包后「账与书文的号对不上」告警：每个错位页点名各类格数和修法，并给出 adopt-book-text 干跑命令。
- land-web 第二道、cell_ref 认网页写法的页状态戳（web_sha，长戳的 @alt 列表被缩短）：缩短后同页恰好对上一个戳才算。（item_reframe --restamp-stale 的补列 u 集合条件随 --restamp-stale 本体留 0.8.208。）
- 新增 `guji_manager/answerer.py`：作答者分类 own／internal／other（本人、内部写入者、其他）一个函数，换包无字保护取本人＋内部，关卡「两次认不出」只取本人（GM2 改调用），监控、导出护字、换包排除失效名单也用它；没见过的写法一律 other；全唐文 647 行（user-authorized/AGY）一定 other。swap.booktext._is_user_own_row 改调它。（GM3＋GM4，GM4 12-28 B 段）
- 换包／land：夹注半格 □ 的待审首选字（字形库首位）也不写（fill_pending_blanks 漏口）：0.8.203 起 merge_chars 已按「夹注 □ 无依据不填」留 □，但其后的待审首选字回填仍会把字形库首位写进有开卡的夹注半格；现与前者一致，留 □、卡保持开着。
- 换包「用户本人答过无字／非字／损坏的格，新包有字也不填」保护：只认用户本人（对着本人账号登记；内部写入者仅 human 级；认不出的写法不当本人），「跳过」不算；「认不出」类保 □ 单列（nonchar_keep 增「类」列，报告 nonchar_unrec）；删开关 GUJI_SWAP_NONCHAR_HOLD 移入已退役变量（设着就报错）。新增 `_is_user_own_row`，关卡「只数本人」可共用。（GM3＋GM4＋GM2）
- MINOR（12-28，GM3）：参校覆盖登记按包指纹判（方案 ai-team domain/GM/GM3/参校登记/）：存包写 manifest `ref_cover`、标 main 写 `digests` 进指针，运行时 `collect._ref_state／_page_untrusted` 按页认（低参校页、底本不在登记 `packs[册].corp` 里的页从严），旧指针仍按标签核；每周 `ref_cover_selfcheck` 加指纹层，夜跑加 `REF_STATE_*_VOLS`。**注意**：`tests/conftest.py` 的 autouse fixture `_pack_label_from_registry` 全局把 `collect._ref_state` 置换成「旧路径」（不连线上），专测摘要的用例用 `collect._ref_state_real`；`test_text_change_audit` 清 `GIT_*` 并固定提交时间，修偶发红。
- 参校登记新增 `hold` 标（书级或册级，如「待盲看」）：运行时带标一律从严，去标才认；不按书名写死。宋书登记现标「待盲看」，盲看错率出来后再去标。
- 收单（collect-all）和 land-web 真写前加防呆（scripts/ref_guard.py）：真写只认 vX.Y.Z tag 或 tools/dianjiao/ai_hold/真写登记分支.txt 里登记的临时分支（现含 gm4-v204s），dev 等分支只许干跑；登记读不到按不许真写；核的是实际装的版本（collect-all 为工作流 ref，land-web 为 MANAGER_TAG）并核检出 HEAD。
- 真写自报版本：每次导入中心库把 manager 版本（是否发布 tag、提交短号、分支、有无未提交改动、命令名、是否干跑）放进 imports.stats.mgr，失败只记日志不挡写库；gm4_monitor 新增 NONTAG_REAL_WRITES_24H／UNREPORTED_REAL_WRITES_24H。真写登记分支加第 5 列「同意出处」、到期日最长 30 天，旧四列行过渡期到 2027-01-11 仍认。

## [0.8.206] - 2026-12-28

> 发版说明（GM2）：**只带数据，不带任何代码**——对 v0.8.205 的差异只有版本号、本节和 tools/dianjiao/ai_hold 下的名单。原因：v0.8.205 的 tag 里没有脉经 1–6 的收单暂停登记和全唐文 4 批暂缓（线上读 tag 里的表）。
> 带：账校准登记表新增 26 行（脉经 1–6 collect_hold、全唐文 H-web-022／032／036／037 human_batch_hold、脉经／后汉书／史記／殿本停落与登记、EX-107～112）、停落名单-u 新增 22 行、不落人裁格新增 1 行、AI不落格新增 410 行（只挡 AI 级落字，不挡用户票）、全唐文 4 份现字冻结清单。
> 不带：dev 上这些表的删行（撤停落）与放行类名单（用户点头放行格、已复核批、删行已核、新图页同批换页单）。脉经册 6「國」3 格要等带 a7c03b05 的版本（0.8.207）再落。

- 数据：脉经 1–6 册收单落字与对账暂停（collect_hold，到期 2027-01-11 续停并报警）；全唐文 H-web-022／032／036／037 四批按批停落（human_batch_hold）并附现字冻结清单。

## [0.8.205] - 2026-12-28

> 发版说明（GM2）：0.8.205 ＝ 0.8.204（main aa0c0fb0）＋按 GM4 签字逐笔挑（对签字表 ai-team domain/GM/GM2/0.8.205-清单/候选对签字.tsv）。
> 未带（排 0.8.206）：advance 侧自动改键与相关（195dedb7 虽签过**没带**、b54155c4、13da9592、66f873a0、90fcec0a、88e649ed）；清副本备份串（122326f3c、61bd63312，依赖未签的 281f6766、204ece22、2ff3972b）；a97dd933、b52be0c9；78617400e；出处闸、land_gate、归一表、旧包读口等未签组。
> 必读：①没合格依据的待审卡不再自动关，格已删的卡暂时也会留着，关法在 0.8.206；②col_miss 可能漏报低墨的真漏列（低墨单列指标 CUT.COL_MISS_LOW_PAGES），GUJI_BOOK_TEXT 读不到时不做「列齐」排除；③夹注页闸只带页闸一半，advance 写账不改键（账键跟包的格号走）；④收单落字与对账结案先核书文跟没跟上现行 main 包，收单写排除名单时命中停落名单或 human_batch_hold 的格跳过并报数。
> 另：命令行 guji pending reconcile 还没认「页已登记不出书文」这条理由，0.8.206 统一。

- uid advance／uidsync 写账前：book-text 里某格用着账里作废（且没复活）的号、还带实字就停并列出（作废号上又给了字）。
- GUJI-903 第一刀：新增 `guji_manager/unchecked.py`（检查缺输入＝「未检：缺什么」，单独计数，不算错也不算通过；放行／落字闸用 `blocks()` 当不过）。`seg_check.jz_geo_rows`（JZN／JZFLAT）缺 row_segment／cell_shrink／char_decide（含旧包没有 char_decide、seed_admit）或产物读不出时不再静默跳过，记入未检并在 seg check 收尾 stderr 汇总；宽捕获收窄成 OSError／ValueError／KeyError／TypeError。其余检查／闸（cand_gate 等）在 GUJI-903 第二刀。
- cand_gate：异体对／形近字组／文意混用组登记、ref_coord_tier.json、book_mixed_floor.json、同义异体登记读不出时记未检（unchecked.GLOBAL），宽捕获收窄；闸的保守方向不变（读不到＝只认同字／不放）。
- cand_gate.mixed_groups：ref_coord_tier.json 读不出时不再用空撤销表（会让被撤的混用字组豁免复活＝变松），整体不豁免（更严）并记未检。
- cand_gate.check_cell：异体／近形登记没读全（make_related 的 degraded）时，邻格错位闸判不了，AI 字不放、进待审（原因「未检…不放」），不再因 related 变窄而少拦。
- 定字产物目录统一读口：17 处写死 `char_decide/` 的（seg_model_check、ai_hold、uid、ops 里 ghost_cells／head_gap_report／jiazhu_placeholder／blank_cards／lacuna_fill_plan、swap 排除名单与 pair_clf 找包、launch v01／blank_unbacked、jobs 页表闸丢票）改走 products_io.decide_dir／decide_pages／decide_page_dir／layer，旧名包（只有 seed_admit/）不再静默当空；殿本 21 册旧包实测：排除名单 0→40 格、ghost／列首缺字扫 0→226 页，新名包（宋书 25）前后不变。加测试 test_no_hardcoded_char_decide_dir 防再写死。
- 对账「新单没列就关卡」只关该格有够格裁定（人裁／读者票／带合格依据的 AI 级）的卡，没有的保持开着，计「留（无合格依据）」；读不到库一张也不关（review/settle_sync.close_basis_checker，land 与 guji pending reconcile 都接）。起因：305 张 pipeline 自动关卡（汉书 256、康熙 49）关卡理由只有 pipeline。
- 收单比对 text_pack_gate：取完登记表立刻试读（registry_probe），读不出或行数为 0 本轮告警并按未检停；停册数（review/collect_hold）、登记表读失败（review/registry_read_fail）按册推 scada。
- 夹注整格／半格（:2 对 :2a）：①页闸（uid_book_diff／land_web 的单格核对和点名表）同 u、同格位且至少一边整格不再算 U_MOVED，按 u 落书文里那一格（两边都是半格 a／b 互换、换格号的仍拦）；②advance 写账行时把同 u 的整格／半格键改成和书文一致（via half_key_aligned）。
- 夹注页闸补充：账与书文同一格位上的 u 集合必须相同才算只是写法不同；一边一个号、一边两个号（两字并一格或被拆开）仍拦。
- 标 main 作废号闸改分类：账现行号落在 book-text 作废号里，来路是「格已删（gone）」只提示不拦（全唐文 4,913、殿本 22 等）；并入别号后账还在用、或来路没记的才拦。缺省检查对所有标 main 入口生效（freeze_register 等没注入检查的口子不再绕过）；`--allow-retired-u <理由>` 放行时，理由与清单写进指针（retired_u_waived）。
- 标 main（guji products pack promote／push --main）加作废号闸：这册身份账的现行 u 落在 book-text（main＋dev）的 u_retired 里＝作废号被用了，拦；确认没有这册书文的新书放行；读不到书文／账＝没查成，也拦。放行写 `--allow-retired-u <理由>`（逐册，记在输出里）。库函数 promote 默认不查（检查由 CLI 注入 ops/retired_u_gate），不加环境变量开关。
- 清中心库本机副本前：把与基准不一致、被放行的本机文件（执行机自己写的 uid 账行）逐个列进日志并备份到 `~/.guji-prune-backup/<工作区>/<时刻>/`，核对出错或备份不成就不清；「有没推的改动」的原因里点名前 5 个文件。
- 对账关卡：登记不出书文的页（text_skip_pages）上的开卡照旧关，理由「页已登记不出书文」；格上有人裁／读者票、或有 u 却读不到库的不关（修 test_land_no_pending_on_skip_pages）。
- 交单预检：现行 main 包带 stroke_move 旗而中心库没有该册笔画归属表时，拒收从 row_segment 起跑的单（整册从头到尾不拦；读不出只警告）。
- 收单落字（collect）和对账结案（settle_sync）动手前，先核书文跟没跟上现行 ★main 包（`text_pack_gate`，不按书名、不用人登记）。一个标准，只看收单和对账真正用到的「格号＋u」：包与书文的格位置（共同页里格集合重合度＜0.9 的页超过 10%，或包里有格书文整页没有的格超过 10%）和同一格号上书文 u 与身份账 u（不同超过 2%）；换包记录的切分指纹只当参考。对不上或读不到（未检，含对账没设书文检出根）就跳过这册并报警，不写事件、不标已消费、卡不丢，书文换好包、对上了下一趟自动补收。land-web 落票不经这里；land-web 快道的对账自动用它自己的 book-text 部分克隆（读不到的册从 git 的 origin/dev 取）。
- text_pack_gate 补充（同一版）：①书文有、包里没有的格算对不上，只有包里有的格（列首末空格、标点格）不计、只报个数（列中间的单列）；②整册放行时逐格不落、不结案：书文有、包里没有的格（连同被并进去的前一格，两个 u 都不落）和同一格号上 u 与身份账不同的格；③身份账读不到时真跑（收单落字、对账结案）按「u 未检」停，只读干跑继续并写明，对账现在随待审单一起拉 feedback/uid；④表格格（列号≥100000，如页:1010101:1）和带册段／id 前缀的格号按真实格号解析，不再被读成大列号；⑤登记停法：账校准登记表 机制=collect_hold（ws＋册、原因、到期，到期不放开、续停并报警，登记表读不出按未检停），收单落字和对账读它，land-web 不读，与自动比对任一说停就停。
- 身份账只拉有开着卡的册（对账 `settle`，拉不到按「u 未检」停）；收单报告和对账运行记录里，因对不上而停的册／格写明已停几天（取这册 main 改标时间，取不到用最早一张停着的卡的时间，都没有写「天数不明」），超 7 天单列提示。
- PATCH（12-28）：收单补 route 的 crop_exclude／glyphdb_admit 也查「不落人裁格.tsv」（ai_hold.blocked_human）：命中与停落名单一样跳过、不写排除名单、计 held_stop、事件进 retry_ids（SJ 史記 38 册 u26833 一类）。

## [0.8.204] - 2026-12-28

> 发版说明（GM2）：0.8.204 ＝ 0.8.203（main ce723f6c）＋按 GM4 逐笔意见（ai-team domain/GM/GM4/签字-0.8.204-1228/逐笔意见.tsv）逐笔摘取的提交（不是 dev 头）。带了：ai_basis／pair_kind 一整组（写入闸登记 basis、cand_scores、混用字组按书取、部分混用、书级保底表）、换包删字闸一整组（孤儿格不吃整册放行、R1 没核不算通过、挪位一对一）、seg-verified 四笔（书仓清单）、标 main 记操作人、看板修复两笔、人裁取字只一处（effective_value，含 b4eb99c4）、停落修复（停落名单读不出直接停，f7a09713 一串）、全唐文 647 格暂缓（673c7ffc，只影响全唐文，到期 2027-01-11 后仍冻结并报警为 0.8.205 待办）、--rebind 登记自动更新、停落名单／账校准登记表／删行已核等不用签的数据登记、两处测试修绿。
> 未带（排 0.8.205 或以后）：人裁出处闸一组（308d4365 等）、标 main 作废号闸 1a446390、删行闸 5ce7be40、land_gate 三笔、c0115086、38ef755d、f54a35b4、c2fc0e00、悬空 pending 3b8f3fb9 与 c146862c、执行机选版本共用函数 281f6766 与旧名兼容 204ece22（GM4 补看后可能追加）；gm4-v203s 的按书名跳过改自动比对，在 0.8.205。
> 必读：晋书的 seg-verified 真清单没有实测（代码已读，GM4 签）；换包删字闸整组一起上线，不要只摘其中几笔；0.8.203 已是全体执行机的目标版本。
> 汉书 14、28、29 册：登记的包标签已不是现行 main 包、页分类指纹变了，`--rebind` 不自动更新，要等 GM3／WYG 重测 has_ref 再登记；重测前这三册的参校对位照旧按「无参校段」从严（collect._label_stale 判过期即从严），不当有对位放行。

- 看板发布：修「发布前点查快照时间」因读中心库游标报 AttributeError 被吞、12-23 起一直不去重的毛病（现在每台执行方每 5 分钟、再加领单／收尾／心跳 force 各写一次，几十台一起写 D1，cc-C-15 报 CPU time limit）。force 发布也不重发 30 秒内的快照（手动 `guji job board` 除外）；D1 报 CPU 超限不再就地重试；写失败按累计次数退避（每次多等 1 分钟，最多一个节流间隔），不再「下一拍马上再试」。
- 看板追加：force 被跳过后下一拍只要快照过了 30 秒就补写（不等 5 分钟）；写失败后的退避 force 也等（`_retry_at`），写成功 `_fails` 清零；看板表加 `data_at`（build 的时刻，洛杉矶），note 和中心库文字里都显示；看板失败日志行带 UTC 时间。`guji perf` 的 remote_phases／remote_prep_parts 在 D1 上不再按时间整表扫 event：先对主键二分定位起点再读尾段。
- 补依据命令（basis_supplement）写 ref_same／machine_same 事件时，把现行包机器候选分数一并写进载荷 cand_scores（ai_hold.pack_candidate_scores）；闸按分差判候选竞争，带 cand 却没有 cand_scores 的事件强制后不放，所以写入端必须带（GM2 12-28）。
- 标 main 的指针记操作人（`by`＝GUJI_ACTOR）；非正式版 cv 的包靠 --why 标 main 时 stderr 明确告警（版本、理由、操作人）。12-28 全书扫描：现行 main 里非正式版 cv 的只有 2 册（宋书 25、汉书 02），都是 --why 放行并记在指针 cv_override 里。
- 账校准登记表对账：测试不再读活名单（固定样例测 parity），活名单用 `python -m guji_manager.account_registry --parity`。
- launch prepare：读书仓 `<书仓>/seg-verified/<册>.txt`。文件头四行必填（`# 包标签=`、`# 核对人=`、`# 日期=YYYY-MM-DD`、`# 依据=人看图|AI看图`），每行 `页:列 # 切分无误 [说明]`：结论首词精确匹配，说明里有「但、错、有误、缺」不扣；同一列既无误又有误／看不清／待复核＝冲突不扣；切分有误／看不清／待复核记录但照拦，不认识的整册作废。只有依据=人看图才扣 seg_defect（AI看图只记录、首发报告列条数和列号，不扣）；不影响 seg_page/col_unaligned、evict_recheck。输出报原始计数、扣掉格数列数、前 20 列；被扣格因别的原因仍待审的在 cells.tsv detail 留「已核切分」备注。产物根旧文件 `<册>/seg-verified.txt` 停用（读到只提示改放书仓）。没有清单的书结果不变。
- 换包：有字旧格被删／有字变空（孤儿格）不再被整册放行 swap_allow_char_delete 带过，只认逐格 swap_delete_ok="格号=依据"；零星档也拦；清单写 swap_orphan_cells.txt（汉书 12 册 a7430987579 漏 5 格的根因）。
- 挪位认法：账上并入的新格同页、列差≤1、字相同；或同页列差≤1、行差≤3 的窗口里新出现的同字格一对一抵旧格（一个新格只抵一个）。其余停。停下提示写出 swap_orphan_cells.txt 路径。
- 换包（merge）：R1（字形库刻例格键对账）没核不再当通过。没给 --glyph-db 先试默认字形库，找不到就停（status r1-stop）；确要放行写 `--waive r1_unchecked=<理由> --ticket <号>`，理由记进提交说明。
- 全唐文 647 格暂缓（0.8.204 单独一笔）：登记表机制 human_batch_hold（EX 行，键＝批名）；读口排除（DecisionsClient._drop_held、land_web.human_by_book_u、decision_consume.to_land_rows）；现字冻结 char_freeze.guard_write 挂 do_book（暂缓批之后用户新点的票照常生效），冻结清单 tools/dianjiao/ai_hold/现字冻结-*.tsv。
- 写入闸：AI 级放行事件的 basis 要是登记过的类别（新 `config/ai_basis.json`＋`ai_basis.py`，check_event 加一处调用），ref／machine 载荷核值（单字、非占位、ref_same／machine_same 要等于放行字）；先「警告档」（只往 stderr 记、不拦，目标转拦日 2027-01-11（到期只升级告警，不自动转拦，由新版本改 mode）；提前转拦改 config/ai_basis.json 的 mode）。自由说明请放 basis_note／note。
- ai_basis：登记 revert 代码（撤回事件带 revert_of／revert_reason）；ref_same／machine_same 加 pair_kind（写入端算、闸按登记表复算；只放形近异义／无异字）；land-web 点名落字写 basis=cell_file。
- ref_same／machine_same 的 pair_kind 只算分数在决定字 0.01 以内的候选异字，候选没分数（cand_scores）不放；补 □ 的候选异体拦撤回（GM2 回放：多拦全对、无收益）。
- pair_kind 的「同义异体」并上异体闸同一判定 registered_variant(include_tongjia=False)（補𥙷／後后／還还／體体／熱热 原漏判成其他）；通假（被彼、薑姜）单列「通假」不放；补 □ 的候选异体拦撤回。
- pair_kind：混用字组候选不论分数都算（混用只按文意）；gm4_monitor 加「缺 cand_scores」单列计数（ai_basis_missing_cand_scores），清零前不转硬拦。
- ref_same／machine_same 一律要带 cand_scores（旧事件 3,700 条没带 cand，闸只看见整理本字／机首自己，不能当无异字）。
- cand_scores 要完整：放行字自己和 cand 里每个异字都要有有限的分数，{}／缺放行字／缺候选字／NaN／非数值都不放。
- ai_basis.pair_kind 混用判定带书：cv wenyi.json 的书级混用字组（layer=book，如殿本士土）原先全漏（只查全局组），现按书核，没传书从严。
- 取书统一：cand_gate.payload_book／mixed_groups_for（ws／book_id 优先，册号不算书，取不到从严）；glyph_wenyi_problem 原读 p[book]（常是册号）致殿本士土放过，已改。
- ai_basis：部分混用字组（未末；全唐文日曰按书覆盖成 partial）单列 pair_kind「部分混用」，ref_same／machine_same 不放，候选不看分数一律算相关；cand_gate.partial_pair。
- 书级混用字组保底表 config/book_mixed_floor.json（殿本士土）：旧版 cv 登记没有 layer=book 组时闸也不放（与 cv 取并集）。
- cand_gate.book_floor_missing：保底表组在当前 cv 登记找不到时测试红灯（只报不改闸）。
- 人裁带文意栏 reading（混用字组）取文意栏：land_web.human_by_book_u 的 shape 取 effective_value（原样留 raw_shape）、collect 两处人裁事件取字同；统一用 review.latest_human.effective_value。
- 换包合并：停落名单上的格书文 □ 不填（人裁也一样），报告单列 stop_held_blank，写明「在停落名单上，另有用户裁定某字，与新包一致／不一致」，不记成无依据；load_ai_hold 报告多出 stop_held_val，merge_chars 多出可选参数 held_ruling。
- 换包／land：停落名单读不出时 load_ai_hold 抛 StopListUnreadable，land_text 不再吞成「读不到裁定」，直接停。
- 补依据命令（basis-supplement）写的事件：basis 改写 ai_basis.json 登记过的代码（文意→wenyi、整理本同字→ref_same…），中文说明放 basis_note；gm4_monitor 每日档新增 GM4W.AI_BASIS_UNREGISTERED（各书近 24h 按新规则会被拒的 AI 写入条数）与 AI_BASIS_DAYS_TO_ENFORCE（距自动转拦天数），供 scada 看到期前各线还剩多少。
- basis-supplement：已补过的 ref_same／machine_same 若载荷缺 cand_scores 会再补一条（supplement_of 仍指原事件）；cand_scores 一律含放行字自己的分数，现行包取不到分数就跳过不写（GM3 12-28，dev 2c0c485f 起闸一律要 cand_scores）。
- 补依据命令（GM4 12-28，GM3 写入闸）：文意类补写要从现行包带整理本字＋机器首选（取不到的格不写）；ref_same／machine_same 的 pair_kind 候选来源＝原事件 cand＋包机器候选前 4＋整理本字＋机器首选并进载荷 cand，候选取不到的格不写（不默认算「无异字」）。

## [0.8.203] - 2026-12-28

> 发版说明（GM2）：0.8.203 ＝ 0.8.202（main 5136aa71）＋逐笔摘取的提交（不是 dev 头）。带了：清开关链（删 GUJI_UID_SKIP_RETIRED_CHECK、INDEX_GATE、PREP_PIN_GATE、PUSH_REGCHECK 等旧变量，设了即报错；7 个放行口改 --waive；启动自扫退役变量名；waive 理由最低要求；waive.scrub 过滤令牌／会员号／本人名）、写库锁一组（删固定分钟写库窗口 write_window；pending-settle --apply、renumber --progress、uid web-backfill 过写库锁；多本同跑只跳被锁的）、换包／land 的夹注半格 □ 无依据不填（3ab605f6、2deb9206、5ae85463）、退回／换包／char_replace／fmt_land 后「有字→□ 且无卡」检查（blank_regress.guard_commit）、参校覆盖登记按包标签核＋新判据＋登记自检（662eda56、55953860、ref-label-v3、defc9467；含宋书 25 册登记），decision text-audit 只读检查、land_gate shadow 接五条旁路写书文口（观察期从上线日起算）。
> 未带（排 0.8.204）：pair_kind 组与它依赖的 ai_basis 登记表五笔、a7ee7085（取消 GUJI_NO_REF_SEG，与 0.8.200 登记式无参校段冲突）、blank_regress 里挂 page_batch／table_land 的两处接入（那两个模块还在 dev 未发）。
> 必读：①旧环境变量（见上）设着会报错，Ops 要先查 systemd、自更新配置和各机启动文件。②--force-window 带上会报错。③对账（pending-settle --apply）从本版起过写库锁，可在验证后恢复。

- 换包／退回落 book-text 提交后、推之前自带「有字→□ 且没开着的卡」检查（ops/blank_regress.gate，对所有书生效）：有漏就退掉本地提交并写 blank_no_card.tsv 开卡清单，读不到卡库也拦；一次性放行 `--waive blank_regress_waive=<理由> --ticket <号>`。新图页同批换 verify 同口径（有字变□无卡）。
- 公共入口 ops/blank_regress.guard_commit：脚本自己 commit 后、推之前调；do_book、char_replace、table_land、fmt_land 已接。被拦时只退本次提交、清单在 blank_no_card.tsv，收单按册隔离（别的册照落，该册记 blocked、读票游标不前移）；先开卡后推，开完原命令重跑直接通过，不用放行。revert_blank_cells 只删 □ 格不会产生有字→□，未接。
- pending-settle 多本一起跑（--roots）：一本被写库锁挡下（退出码 75）只跳过那一本、其余照对账，并在 stderr 报跳过名单；一本都没跑成才返回 75。
- 写库锁统一入口：`cli_db._write_lock_guard` 新增动作 `ops`、接受书 id 字符串；`ops/renumber --progress --apply` 直连库改进度行前过锁。新增 `tests/test_direct_db_write_lock_scan.py`：扫「连库＋INSERT/UPDATE/DELETE」的模块，未登记（要么过锁要么写明豁免理由）就红。
- guji land（land_text）也走夹注 □ 无依据不填：补传 strict_blank／unbacked_ai／backed_u；merge_chars 的 backed_u 改必传关键字参数（不传报错，不再有「不启用」），读不到裁定时 backed_u 是空表＝夹注 □ 全留（GM4 12-28 复核）。
- 删除固定分钟写库窗口（GM3 12-28，GM2 同意）：write_window.py、pending-settle --force-window（带上报错）、vol_gate／land_web_loop／settle_step 里的窗口等待与判断；GUJI_WRITE_WINDOW、GUJI_WRITE_WINDOW_LOG 进已退役变量名单（启动提示）。该窗口早已缺省关闭、由写库锁取代，行为不变。
- pending-settle --apply 补写库锁检查（GM3 12-28，总管令）：复用 cli_db._write_lock_guard（action=settle），别人持锁退出码 75、写清持锁人与范围，书性质表读不到从严；干跑不查；settle_step 把 75 当「本轮跳过」。
- uid web-backfill --write 过写库锁（别人持锁退出码 75，只干跑不查）；直连库写入口登记 u_web_backfill 由「待定」改「已过锁」；test_write_window_retired 改查本仓文件不靠 import。
- 启动时扫一遍已退役的环境变量名（只记名字不记值，写 stderr；执行方每次心跳也记一行）；清单随包带，出错不影响启动。
- 换包合并：书文 □ 只在该格有依据时才填。依据＝人裁，或该格逐格裁定且不是「没依据的 AI 字」（unbacked_ai；管线放行但 basis 合法的 D 档夹注照旧填）；没依据留 □，不管包字。strict_blank（康熙＝所有格）与夹注半格（其余书，a/b 格）合成同一条规则，只是范围不同；报告多出 blank_no_basis。没卡的 □ 由「换包后 □ 必有卡」检查接着开卡。
- `--waive` 的理由要有最低要求：去掉标点空白后至少 4 个字，不许是「测试」「同上」「放行」这类空话或重复同一个字。
- 删「换包保现字」门的关闭口：GUJI_SWAP_USER_ONLY=0 和 GUJI_SWAP_USER_ONLY_WHY 不再能关，设成 0 报错。
- 7 个放行用环境变量改成命令行一次性豁免 `--waive <门名>=<理由> --ticket <号>`（旧变量设着就报错）：vision_only_write_ok、admit_no_products_ok、invalidate_allow、allow_no_ctx_lm、allow_stale_human、allow_replay_main、rev_anchor_waive。
- 清开关（GM4 12-28）：删 5 个无人设的绕行环境变量，旧变量设着一律报错并说明新用法：GUJI_CELLVOTES_ALLOW_HUMAN_FILE（用户亲手点选的票走 `guji decision from-artifact`）、GUJI_DB_ALLOW_NO_U（先 `guji uid stamp` 补 u 再推）、GUJI_REF_GAP_OVERTURN_OK_BOOKS（书性质表 ref_gap.overturn_ok）、GUJI_LAND_STOP_COLLECT（四本收单路一律不落）、GUJI_COLLECT_NOPACK_SKIP（无包册一律跳过）。盘点依据：manager CI、ai-team 全仓赋值、近 30 天作业单 env 均无人设；测试无依赖。


## [0.8.202] - 2026-12-28

> 发版说明（GM2）：0.8.202 ＝ 0.8.201（main 03b5e1cd）＋逐笔摘取的提交（不是 dev 头）。带了：性质模型 P3（出单自检阈值、写库锁表、换包保留书文、doctor、seg_check 旗、WENYI_BOOK_NAMES 改读书性质）、页型决定出字落字、收单／对账结案按落进书文后的字逐字比（手挂卡有新人裁可结、不关手挂卡）、open_blank_cards 逐册推库＋册名同源、读决定按册号各写法找、执行机认 venv 实际 import 的 cv 目录（_seed／selfcheck，对不上停）、central_wsid 先认 -w 标记、写入闸文意放行必带 ref／machine 载荷、归一表该有读不到就停这一册（含落字入口 land_text／swap／collect）、退回前后「有字→□ 且无卡」检查、环白名单加 review.settle_sync（下版拆出后删这行）、新克隆自动装推前钩子。
> 未带（排 0.8.203）：写库锁一组（eec16154 删 write_window、7034aa44、ac696843、5f091bcd、cc35e0e6）连清开关链、换包 □ 补丁 2deb9206＋5ae85463、参校登记重绑 662eda56＋55953860 与 gm3-ref-label-v3、54bf3b6a／2d562b68／8600237a（退回换包 □ 检查，摘取要手改逻辑）。
> 必读：执行机装机核对要装在管线 venv 里的 cv 与种子目录一致，否则 selfcheck／runner 停；上线后派单机、自领机各验一张再提最低版本。

- 开卡／复审查「有没有人答过」认中心库工作区：先看 -w 工作区根的 `.central.json`，没有再看数据目录 `~/.guji-data/main/<ws>`；两处都有但不一致报错停；都没有才报「认不出中心库工作区」（查重不跳过）。`review.answers.central_wsid`，cli_pending 五处与 ItemStore 共用。（GM2 12-28，ZM 报）
收单与对账结案「书文现字＝人裁字」改按**落进书文后的字**逐字比（`codepoint_canon.lands_as`／`text_matches_ruling`），不再用 same() 折叠、也不拿裁定原字比：用户定过全书归一的对（別→别）人裁写进书文是「别」，现在能结案；装／裝 不在 force_pairs 仍不结。收单 `batch_close_cells`、`settle_sync` 的复审卡「票字＝书文」规则与 `ai_check` 三处共用；归一表按册严格读，读不到就停（不当空表）。手挂卡（src 为 human:/script:）收单只在「开卡之后有新的人裁、其字与书文一致」时才关（`hand_cards_closable`），开卡之前的旧裁定不关。
收单（collect）落完后结案的格，要书文现字与人裁字逐字相同才结（`batch_close_cells`），不再按异体折叠：史記 34 的 97:6:20b／97:8:1a 11-15 人裁「装」、12-17 AI 已改「裝」，same() 把两字折成同字，卡被「早先人裁已落文本」关掉。此前一笔（d844d707c）另让「早先人裁已落文本」自动结案跳过手挂卡（src 为 human:／script:）。
收单（collect）自动结案「早先人裁已落文本」不再关手挂卡（src 以 human:／script: 开头，同对账的 HAND_SRC）：这类卡是有人特意开来请人再选的。12-27 09:38Z 史記 34 的 97:6:20b、97:8:1a 和殿本 6 张手挂卡（12:24:8:19、16:142:5:17、19:75:5:21、38:173:9:6、38:84:7:11、39:48:3:5）就是这样被关的，复审卡之外此前没有这道保护。
- `open_blank_cards --apply` 改成一册一册做：本册加卡→取包算候选→推库→下一册，每册打一行进度；中途停掉不再整批白做。（GM2 12-28）
- `open_blank_cards` 册名只认拉待审清单时实际用的那个（books/<名>.yaml、清单文件、pending／products／db 命令同一个名；1／01／001 都测），不再「建 04.yaml 却找 4.yaml」；有一处开卡失败整体报错退出（SystemExit，已推库的册不受影响）。（GM2 12-28）
- 读中心库决定表的几处原先按册名精确比（book = '01'），库里同册另一写法（'001'）的旧行读不到：ruling_void、item_reframe、lacuna_fill_plan、uid.archive_ready、`guji decision` 现在按册号认（volkey.spellings／iter_book）。decision_consume、land_web、uid 账读口原来就认。
- 执行机：切 cv、核对 cv、准备脚本（含语料校验）一律认「管线 venv 实际 import 的那份 cv 检出」，不再只认 /opt/guji-cv-seed，也不用 runner 进程自己的 cv（两者可不同，cc-C-17）。cc-C-9 的 venv 装了 /home/user/open-guji-cv，之前只切种子仓，管线和语料校验读 dev（#32297、#32215）；对不上 verify_cv 报两个提交号并停。
- `guji job selfcheck` 新增 cv 目录检查：venv 实际 import 的 cv 检出不是种子目录（/opt/guji-cv-seed）就算没过（cc-C-9 装机装错目录，自动合并 dev 后单用了 dev 版 cv）。
测试环境整理（GM2 12-28）：①跑测试时发现新克隆的仓库没装推前钩子（pre-push 的 import 环检查）就自动装上（只在没有 pre-push、没设 core.hooksPath 时写，不改个人钩子；CI 里不装）；②要本机盘余量 ≥10 GiB 的 4 条测试（test_cli_ops_snap 2、swap precheck、land alt_cards）加 needs_disk 标记，余量不足时跳过并写明原因，不再让环境红混进真红。
- 写入闸：文意放行（basis 以 wenyi 开头）事件必须带整理本字（ref）和机器首选（machine／lib1）键，缺了不放（`no_cand_ok` 豁免除外）：异体写法拦要靠这些载荷，缺了以后也查不了（汉书 3,022 行文意放行只有 215 行带载荷）。（GM2 12-28，进 0.8.202）
- 新命令 `python3 -m guji_manager.ops.blank_regress`：两个 book-text 提交之间「有字→□ 且没开着的卡」的格，有就返回 1 并出可交书线的清单；退回／撤换包前后各跑一次。
- 书性质驱动迁移（GM3 12-28，行为不变，新旧对拍 0 差异）：写库锁文件表 write_lock.LOCKS、换包「书文有字就不改」KEEP_TEXT_BOOKS、swap doctor 数据目录严格度（原写死殿本）改读书性质 write.lock_doc／swap.keep_text／write.lock → 行为 write.lock_doc／swap.keep_text／doctor.datadir_strict。
- 书性质驱动迁移（续，GM3 12-28，行为不变）：seg_check 只当提示的旗 BOOK_HINT_FLAGS（史記 BLOCK）改读书性质 seg.hint_flags；workspace.yaml seg_check.hint_flags 仍优先。
- 书性质驱动迁移（续，GM3 12-28）：collect.WENYI_BOOK_NAMES 改读书性质 wenyi.registry_name（四本，取值不变）；写库锁检查在书性质表读不到时从严拦下（退出码 1；--waive lock_waive 可越过），不再「出错不拦」。
- 性质模型 P3 第一步：出单切分自检的书级阈值（SELFCHECK_BOOKS）不再写书 id，改由书性质 set.group 推出（文淵閣本写本 0.2／不查带框，武英殿刻本 0.0／查带框），13 本书迁移前后逐书全等；删 config/seg_selfcheck_books.json；新增 CI：config/ 下按书 id 登记的名单文件只许减少（PATCH）。
- 性质模型 P3 B1：超宽窗只读提示整册不报的书（原 cut_conservation.json skip_books 汉书、史記）改由书性质 layout.col_width_uneven 推出，12 个 id（含未登记书）迁移前后全等；删该配置项（PATCH）。

## [0.8.201] - 2026-12-28

> 发版说明（GM2）：0.8.201 ＝ 0.8.200（main 88c263f6）＋ 6 笔急修（按 dev 顺序：08e49253、f8499931、b1977437、85e7a6b9、5d623e1b、8b3c4f6c），只收紧：文意判字的闸没拦同字异体对（例如用「候」替「𠋫」）。wenyi-batch 的 gate 与 finish、majority、写入闸共用同一个「异体写法拦」函数；混用字组（已巳等）、本书码位表已归一的对（別↔别：殿本有表放、无表拦）、登记 scope 外的书不误拦；scope 只用书名，ws 经 WENYI_BOOK_NAMES 转。不带别的；原 0.8.201 清单顺延 0.8.202。

- 写入闸（release_write_guard）对文意放行（wenyi*）也核「放行字与整理本字／现字／机器首选只差异体写法」（`near_pairs.form_variant_block`：FORM_FIRST_PAIRS 五对、登记表 class=same，如候𠋫）：所有写入路的公共口，不放；读不到登记表直接报错，不放。wenyi-batch gate 的比较对象加机器首选。FORM_FIRST_PAIRS 下沉 near_pairs 叶子模块（拆掉 majority↔near_pairs 环）。（GM2 12-28，接 GM3 08e4925）

## [0.8.200] - 2026-12-28

> 发版说明（GM2）：0.8.200 ＝ 0.8.199（main 86d97e76）＋逐笔摘取的提交（不是 dev 头），GM4、GM3 04:17Z 签过。带了：无参校段闸整组（登记的无参校页不用「邻字与整理本相同率」，可信邻字<4 拦、AI 级未核邻字和开着待审卡的邻字不算可信、读者票须已确认；登记键清理：殿本 198→99 册、北行去 bxgb；宋书不登记，仍从严）、混用字组登记推广到所有登记组且读不到会报警、同模型不算两路、孤儿「已取代」只读计数、对账被拦张数与换包前后待审数写 scada 指标（progress_metric）、AI 不改现字挡下的格挂待审卡、书文□无卡补开命令、GM3 夜跑指标 17 笔（只读，不写库不写字）、后汉书 28 册 115 页停落。
> 必读：①孤儿标记只许跑 `consumed-sweep --orphans`（只读），`--reset-orphans` 目前不许用。②无参校段 `--no-nbr-mask` 在登记页不生效（真写更不许带）。③`ctx_ruling.build_events` 没给 products 而这本书的登记带包指纹时必须显式 `skip_pack_check=True`，否则报错。④未带（排 0.8.201）：overwrite_exempt 改实时取 dev（GM2）、stroke_moves 随包走（CV2）、books 行同时更新登记（CV0 定层）、已被取代标记另一件（省掉同册小单线）、land-web 补带 pj（e8fe32a6，等两书回放）、宋书参校覆盖登记（e913055d、00532fb4：写入时没核包指纹，宋书重切后旧登记仍放行；0.8.201 由 GM3 接上 R2 标签比对后再进，在那之前宋书全部从严）、清开关一组（7763fd49 删 GUJI_UID_SKIP_RETIRED_CHECK、f6ff6942 等，要 EXE1／EXE2 先确认各执行机没设这些变量）、笔画归属表不算没推的改动（78617400，待 GM4 看）、bench 拉库后核册 yaml（1efe8459）、后汉书 28 册停落改只停 3 个 u（1b272676）。⑤上线后各线派单机、自领机各验一张再提最低版本。

- 「AI 不改书文现字」挡下的格改挂待审卡（`ai_ow_cards`，GM2，总管 12-27，不建 ai_overwrite_held 表）：land-web 挡下处收集，跑完统一处理——书文有真字、AI 字不同、无人作答、同格没开着的卡、同一 AI 字没被关过的，新开复审卡（候选＝书文现字＋AI 字，来源 `script:ai-ow-held`，每日指标数 pending_live 里这个 src 开着的卡）；同格已有开着的卡只补候选；每书每轮最多 30 张，超了报警（`res["ai_ow_cards"]["alarm"]`）；殿本有写库锁，只出计划不自动开；读不到作答＝不开。进 0.8.199。
land-web／collect 的 `human_u_follow`：用户点选带 `extra.reading`（同一混用字组里的另一字）时按读作字落，从只认己已巳推广到登记的所有混用字组（日曰、千干、戌戍、汨汩、冑胄、天夭、未末…，同一段代码，不按书不按字开关）。没有 reading 的点选照旧按 value 落；reading 不在同组不采纳。
- `u_web_backfill.load_ledger` 册号归一（'5'／'05'／'005' 都查）：GM3 的 124 格「无账」是清单册号没补零，账其实在 05.jsonl。一行账都查不到改报 `LookupError`（text_crops 写进备注「读账失败」，web-backfill 命令退出报错），不再当「这册没有账」处理（GM2 12-27，GM3 要求）。排 0.8.199。
- 并号闸提示：book-text 里本来就没有这册（新书）时，写「还没有这册（正常）」，不再写成像读取失败的「没读到」。
- 新增 `python -m guji_manager.ops.open_blank_cards <清单.tsv> --ws <ws> [--only-vols …] [--apply]`：书文是 □ 又没有开着的卡的格补开待审卡（缺省干跑；开前按书＋册＋u 查开着的卡、人裁作答、书文现字；同地址已有开着的卡但 u 不同的列给补登线、不另开；开后取包、现算候选、只推本次开的卡、读回）。`ai_ow_cards` 拉待审时补拉身份账与 `.central.json`（否则开卡报「u 是 None」「认不出中心库工作区」）。（GM2 12-28）
`guji land --apply`／`guji pending import|reconcile`（非干跑）收尾把「被拦（已有人答过）」张数写进中心库 `progress_metric`：section=review、key=reopen_blocked、value=张数、detail.cells=前 20 个格号、writer=pending-reconcile，每册一行（主键 book_id+vol+section+key，同册覆盖＝最近一次），0 也写；没跑就没有行，监控记「缺」。写失败只告警，不挡对账。
`guji swap` 每批对账前后各量一次该册开着的待审卡数（pending_live state=open），写中心库 `progress_metric`：section=review、key=swap_pending_before／swap_pending_after、每册一行（同册覆盖＝最近一次换包）、writer=pending-reconcile。读不到或换包没对账完记「缺」（value 空、value_text=缺），不写 0。
- 写入守卫三个余项（GM4 12-27 复核）：①`wenyi_2lu` 各路是同一个模型（别名与同系完整型号也算同一个）不放，要两个不同模型各判一路；`wenyi_majority` 只在各路都写了自己的 model 时才查（majority 写手暂无各路 model，不一刀切）；②`ctx-ruling` 模型判的真写缺真实 model 就拒（人判给 --human-by），新加 `--model-alias`；③`near-wenyi apply` 加 `--model-alias`，认别名写法。wenyi-batch finish 把首路模型和别名标记传给 ctx-ruling。
`guji swap` 每批对账前后各量一次该册开着的待审卡数（pending_live state=open），写中心库 `progress_metric`：section=review、key=swap_pending_before／swap_pending_after、每册一行（同册覆盖＝最近一次换包）、writer=pending-reconcile。读不到或换包没对账完记「缺」（value 空、value_text=缺），不写 0。

## [0.8.199] - 2026-12-28

> 发版说明（GM2）：0.8.199 ＝ 0.8.198（main 1579ff62）＋逐笔摘取的提交（不是 dev 头）：汉书补字组（文意写入守卫、finish 人裁拦截、多数票路过 ever_ruled_block、模型名守卫、夹注闸等）及其全部前置，近形一组（9b60f55a 解除汉书／后汉书 near-wenyi 暂不真写，真写必须给逐格清单或已复核批；land-web 不会因此自动落剩余近形格，三国志仍停），开卡检查组，字对组，整理本覆盖表绑包指纹。
> 必读：⓪关卡命令（99d474e5：书文仍是 □ 就拒关卡）要在设了 GUJI_BOOK_TEXT 的机器上跑，没设时这道闸只提示不拦；自领机目标版本名单 config/self_claim_target.json 上线后 default 仍为 null、行为不变，以后写目标版本前先核它不低于派单最低版本，否则机器会被降级、领不到单。①夹注收紧后会少落格，没有 routes 的老事件一律不放；上线后核汉书夹注放行数应为 45。②near-wenyi 真写要带 --only-cells、--expect-sha 和 --max-cells（f2ed4f9c 的 sha 不符分支暂无单测，0.8.200 补）。③含中把握的多数票只测了 35 格、不够 100 格，继续留待审、不写库，代码不拦。④守卫只管新事件，老事件不回查。⑤字对五对按刻形走、文意不放：㓂寇、候𠋫、塡填、宫宮、象𧰼（逄逢、剌刺是异义字，维持文意多数票）；回放多挡 0 格是下限（老事件多没存候选）。⑥登记值绑产物包指纹现在带上：不给产物根的调用不核；收单、换包、首发不调该函数，只读写好的事件；真放行入口 ctx_ruling.cmd 没有 --products 会直接退出（--nochar 除外）。⑦majority／near-wenyi --upgrade-batch 的人裁漏洞已修（majority.main 现每行过 ever_ruled_block，--apply 必须给 --ws），发版后我另通知解除各线「先不要真写」。⑧给用户或编辑答过的格重开复审卡，必须写重问理由。上线后头两天盯 land／pending reconcile 的「被拦（已有人答过）」张数和 GM4 每日 REOPEN_ON_HUMAN_CELLS（应为 0）。

- 缓存目录超上限的清理挪到取回判官包之前：原先在 run 阶段清，会把刚取回的判官包记录（_judge/.pull-*.json）一起清掉，收尾 `guji cache push-judge` 就报「没有取回记录」、判官包存不上（#32159，只影响判官缓存共用，不挡单）。
- `wenyi-batch finish` 写 confirm 前，另查「这格（书＋册＋u）任何时候有过人裁或读者票」（`cand_gate.ever_human_or_reader`，没作废、不是 revert- 批），有就挡：AI 钉只对自己的重判让位，不再让「人裁在前、AI 钉在后」的格被重判盖过人裁（d0237490 的漏洞，GM4 12-28 复核）。查库出错也挡；`--apply` 不知 ws 就不写。排 0.8.199（GM2）。
- 12-28 合并（GM2，与 GM3 对清）：去掉 GM3 的 `human_pinned_cells`，只留 `ever_ruled_block`（读中心库共用读口 list_page，含读者票，查库出错也挡，冷启动种子与已撤事件不算）；检查位置前移到 ctx_ruling 之前过滤 rel，ctx_ruling 与 confirm 同一份；GM3 的测试改写到新函数上，夹注 §25 `jiazhu_block` 照旧。
- 12-28（GM2，GM4 复核）：多数票 `feedback.majority.main` 也过 `ever_ruled_block`（`--apply` 必须给 `--ws`，查库出错或没有 ws 不写）；`--upgrade-batch` 只放行「最新钉是那批 AI 钉且从来没有人裁／读者票」的格；`near-wenyi` 的 `-maj` 与 finish 都把 `--ws` 传下去。`ever_ruled_block` 搬到 `cand_gate`（避免 import 环），wenyi_batch 里留转发；`ever_human_or_reader` 去掉空判断 status=void（已撤是硬删，list 里没有）。
- 暂不落 AI 批次闸（`ai_hold.held`）认 `AI单格放行.tsv`：整书停的书（现为三国志的 `*` 行）里，书＋册＋u＋字都对得上单格表的格放过这一道，其余照停；land-web 读票处传格信息（GM2 12-27，总管令，不新建名单、不改通配行）。现有 17 行放行表的格书文已是该字，放开后无新落字。排 0.8.199。
- `near_wenyi apply --apply` 真写必须给 `--only-cells 逐格清单`（册\t格号，只写清单内的格），或这批已登已复核批（-w 给 workspace）：解除汉书、后汉书 no_apply 后防整批误写（总管 12-27，GM2）。排 0.8.199。
- `--only-cells` 真写时日志打印清单行数和 sha256 前 16 位；可加 `--expect-sha`（不符即停）和 `--max-cells N`（多于 N 行即停）。汉书、后汉书近形批放行 38 格定稿清单：ai-team domain/GM/GM2/近形批放行38格-1227/（`--max-cells 38 --expect-sha 7d593c38`）。三个近形原批不登已复核批。
- 汉书、后汉书的 `carve.confirmed` 改「已确认」，解除 near-wenyi 暂不真写（`near_wenyi.no_apply`）：依据 GM3 12-27 字对表答复＋WYG 12-27 书面同意子集放行；三国志保留（WYG：等 83 册重切、账和书文对齐后再说）。放行仍只限 WYG 点头的子集、小批先落读回（GM2 12-27）。
条目写入层默认拦「已有人答过又没写重开理由」的复审卡（GM2 12-27，0.8.199）：`ItemStore.add` 对 recheck 且 recheck_intent≠verify_landed 的开卡，按 书＋册＋u 查用户本人／编辑有没有答过（review.answers），有就抛 `ReopenRefused`，除非带 `reopen_reason`；读不到裁定表也拒（宁缺勿盖）；没有 u 的格（册没有身份账）放行，与 `guji pending add` 一致。检查不是可选参数，只有测试能用 `set_answer_source` 换替身（tests/conftest.py 自动换成「没人答过」）；批量开卡先 `prefetch_answers(us)` 按册一次取好，捕获 `ReopenRefused` 只跳过该张。lib_text_check 已接（带 u、记跳过数）。起因：汉书 13 张已有用户人裁又开着的复审卡（拦截 92b56d42 前开的）。回放：开着的 ask_again 复审卡里，今后会被拦的 汉书 38／550、殿本 175／563。
补（GM4 复核，同一版）：检查收口到 `ItemStore.put`——reconcile（pending import／重算对账）新开卡与已裁卡重开、`restore()`、u_migrate 并入重开、add 都经同一道；放行 op=machine:doc+reopen、machine:restore-resolved（land.repair_reopened）、remap 挪格（`_move=True`）、卡面已带 prior（原裁定）的重开。reconcile 被拦的格记在结果「被拦（已有人答过）」里、只跳过那一张。`guji pending restore` 被拦时报错退出。回放（只读）：现有已裁的 ask_again 复审卡里，若被对账重开会被拦的 殿本 220／224、汉书 1／2；撤下状态的 0。
改（GM4 22:03Z）：放行不再看 `prior`（复审清单 land_enrich.read_recheck 会自动写，等于没拦）。只认 `reopen_reason`／`reopen_prior`／`reopen_cause`（image_changed、u_migrate_voided 两种，由 reconcile「图真变重开」和 u_migrate 内部写；`add()` 会剥掉调用方自填的 reopen_cause）。复审清单加第 6 列「重问理由」→ doc.reopen_reason；空着的格若已有人裁，开卡被拦、跳过并计数。
改（GM4 01:33Z）：①重问理由（reopen_reason／reopen_prior／reopen_cause）写入时盖 `reopen_at`，守卫只认「晚于该格最新作答」的；关卡（state=resolved）时清掉理由和时间戳，restore／对账重开不再一次理由管终身。②`reopen_cause` 在 `ItemStore.put` 入口一律剥掉，只有内部操作（`_cause`：reconcile 已裁格图真变、u_migrate）能写；调用方自填的 `reopen_at` 也不收。③reconcile 结果恒带「被拦（已有人答过）」，`land.summarize` 和 `guji pending import` 打出被拦格号。
- 准备段本机配置核对不过后的那次重做，改为整拉（子进程带 GUJI_DB_FORCE_FULL=1，并带 --reset）：原先只带 --reset，而 --reset 只是增量里的「还原本机改动」，库里 ws 为空的变更行增量看不见，本机旧 yaml 还是旧的（#32180 在 srv-gcp-1 第一轮就是这样失败的）。
- `guji pending resolve`：书文该格仍是 □（非图／unk），又没有用户或编辑确认缺字（认不出／坏字／无字／非字／图）就拒关卡（GM2 12-27，总管令）。对账和 land 两条路 12-25（0.8.150／151）已有同类闸，这是人工命令那条。读不到书文只提示、不拦；读不到中心库按没人确认算。排 0.8.199。
- 自领机目标版本：机器自更新时跟「最新正式 tag 与 guji_manager/config/self_claim_target.json（线上取 dev）里本机目标的较小者」。先放一台＝给它单独写更高的版本，放开＝把 default 改上去；名单读不到、格式坏或没填一律跟最新 tag。
- 五对字按刻形走、不再按文意放行：㓂寇、𠋫候、宫宮、塡填、象𧰼（`feedback.majority.FORM_FIRST_PAIRS`，并入 `IMAGE_ONLY_PAIRS`，写入守卫和 near-wenyi 都认）。起因：wenyi-gold-1227 抽样里用户点的是刻形、文意却会放成通行字，与「刻的是什么形状就写什么」相反。收紧，随时可改回；组内其他对不动。逄逢、剌刺 是含义不同的两个字，用户 12-23、12-24 说过文意可放，原先收紧依据只有两格，已拆出恢复原状（GM2 12-28）。
- 侯𠋫 12-28 从该表去掉：关系表只有 A31 初判 V，只全唐文有 𠋫候 刻形登记；八本 AI 事件里没有一格靠侯／𠋫 这对放行（GM3 核，GM4 12-27 复核问）。
- `wenyi-from-events` 不再把已作废（u_void）的原 AI 事件当原事件：撤掉的字不会经重判写回（GM4 12-27 复核）。
- PATCH（12-27，GM3）：夹注半格 AI 放行闸 `ai_hold.jiazhu_ai_allowed` 补 §25 第二证据：只凭整理本字或机器首选同字不再放；要 `basis=wenyi_2lu`＋两路 high 同字、非专名、＝整理本字（或原有 `glyph_wenyi` 通道）。载荷里查不到证据按不放。回放：现行书已落夹注格里不满足的见 ai-team domain/GM/GM3/近形文意批字对表-1227/夹注已放行格-回放不满足S25-只列不撤.tsv（只列不撤）。
- PATCH（12-27，GM3）：`glyph_wenyi`（文意＋看图）通道按用户 12-24「AI 看图不算放行依据」收紧：夹注格关闭该通道（只走 §25）；正文改为纯文意通道——文意高把握＋上下文＋候选／异体核，不再要求两次看图同字，也不再豁免④「须看图」硬拦；带了看图读法的，有一次读成别字就不放。
- PATCH（12-27，GM3）：`glyph_wenyi`（现称文意通道）补前提：AI 字与所有候选逐一核同义异体（原只核机器首选、整理本）；登记混用字组、专名、两读皆通、各路不一致都不从本通道放；每种一个测试（tests/test_glyph_wenyi_channel.py）。
- PATCH（12-27，GM3）：夹注半格 §25 补到落字入口：`launch.v01.is_unbacked_ai_char`（swap 换包的 unbacked_ai 与 v0.1 首发共用）里夹注格 AI 字过不了 `jiazhu_ai_allowed` 就算无依据——**首发、换包里夹注半格的 AI 字没有 §25 证据就留 □**（书文是 □ 的夹注格不再被包里无依据的 AI 字填上；书文有实字的本来就保现字）；**收单（collect.ai_ruling_chars）不再落夹注半格的 AI 字**（裁定里没有 ctx／第二证据；原「夹注同正文」改掉）。人裁、保现字、已落 AI 定字不变。测试 tests/test_jiazhu_swap_collect_s25.py。补好前换包照旧带 --no-ai。
- PATCH（12-27，GM3）：写入守卫对新写的 `basis=wenyi*` 事件核证据（`release_write_guard.wenyi_evidence_problem`）：要 model、各路 routes（majority ≥3 路、其余 ≥2 路，字＝放行字、high；多数票允许 mid）、majority 另要 votes 全同≥3；缺一样不放，手改标签不认。老事件在守卫里不回查（已落不动）；首发、换包把没有合法 basis_class 的老事件算「无依据」（书文□留□、已有字保现字），收单不走这个判定。`wenyi_batch.confirm_payload` 带 model、from_ev；`feedback.majority.build_event` 带 routes、model（near-wenyi 的 majority_in 带 model）。新命令 `guji text wenyi-from-events`：从原 AI 事件生成重判 cells.json（带 from_ev，不写库）。
- `land-web --include-ai`：没有合法 `basis_class` 的老 AI 事件（以及夹注半格过不了 §25 的）不再落字，与 v0.1 首发、换包用同一个 `launch.v01.is_unbacked_ai_char`；已复核批也不例外。丢弃记在 drops 里（「AI事件无依据」）。汉书 26 册 u2224 实测：批登记也不落。
- 文意类放行事件的模型名守卫（0.8.200）：空、`claude-session*`、`unknown` 等占位一律拒；完整型号（`claude-sonnet-5-5` 之类）认；别名 `sonnet`／`opus`／`haiku` 必须同时带 `model_alias: true`（别名，型号未核实，同时记 `model_verified: false`）。每路各记型号：`routes[i].model`（别名时 `routes[i].model_alias`），两路是否不同模型直接从字段读。`wenyi-batch finish` 新增 `--route-models sonnet,opus`（按路顺序）与 `--model-alias`；`--model` 缺省为空，不再默认。near_wenyi apply 同样要求真实模型名。
- 新写的文意放行事件写 `basis_class`：`wenyi-batch finish` 两路以上都高把握同字写「文意」；多数票放行三路以上全同（高或中把握，与写入守卫一致）写「文意」。此前新事件没有 basis_class，会被首发、换包、land-web 的无依据判断一并拦住。含中把握是否收紧，等用户点过的字核够 100 格、0 错再定，不在本版带。
- PATCH（12-27，GM3，0.8.200）：`wenyi-batch finish` 对「重判」格不再被原 AI 事件挡住。根因：`latest_human` 口径＝人裁＋AI 钉，finish 把格上原来的 level=ai confirm 也当「有人裁」全部 SKIP（汉书 20 册 205 格重判写 0 条）。新 `wenyi_batch.held_block`：人裁（level 不是 ai）一律挡；AI 钉照旧挡，只有行带 `from_ev` 且钉正是该原事件（或补依据事件 `supplement_of` 指向它）才让位。不改 `latest_human`（别处 near_wenyi、ctx_ruling、pair_clf_watch 等照旧），不加开关。测试：tests/test_wenyi_batch.py 两条（人裁／reader 带 from_ev 也挡；AI 钉只对自己的重判让位）。
- PATCH（12-28，GM3，GM4 复核后补）：`wenyi-batch finish` 另算 `human_pinned_cells`（任一落定类 confirm 事件 level=human 就算，**不看先后**，种子不算）：`latest_human` 只取每格最新一条，人裁在前、AI 钉在后会漏，重判放行会盖掉用户点过的字；finish 在写 ctx_ruling 和 confirm 之前就过滤。夹注半格（格号末位 a／b）在 finish 写入口直接过 `ai_hold.jiazhu_ai_allowed`（`jiazhu_block`），AI≠整理本字的己已巳夹注格不再写进来。`wenyi-from-events` 读中心库行，撤销（void）是真删，不会把撤掉的字带回。测试 tests/test_wenyi_batch.py：人裁在前 AI 钉在后必须挡、种子不算、夹注 §25 三种。

## [0.8.198] - 2026-12-27

> 发版说明（GM2）：0.8.198 ＝ 0.8.197（main 34fa77c5）＋逐笔摘取的 32 笔，不是 dev 头。内容：①补登线首次建账闸／uid 自检；②GM3 GUJI-886「AI 缺省不改书文现字」收紧（只认登记／豁免，登记混用字组仍可改）＋对账只在书文真落定才关卡；③「无参校段」一组（整理本无参校的格从严，登记 ref_coverage.json，GUJI_NO_REF_SEG 已取消，设了即报错）；④launch prepare 三笔（旧 landed.json 不挡新册首发、只看书文有没有这一章、放行前核书文检出）；⑤并列副本不再互相标已取代（9e57ef34）与 skeleton 状态固定写 data-home（414375d6）；⑥GM4 清开关（uid advance 严格模式只认命令行）与内部变量准入。
> 必读：①GM3 报「无参校段多拦 379 格」是 GM3 自己的数，我没有独立复算，只复核了合成格回放（12 本书 371,280 格新旧一致）；②登记值绑产物包指纹要到 0.8.199，在那之前换包后请按册重量一次；③缺省收紧、launch 默认挡的实际影响要隔天读回；④新增错误变量 GUJI_NO_REF_SEG（设了就报错）；⑤给 Ops：仍请先让一两台机器上新版再提最低版本。

- 测试（补丁，12-28 GM2）：表格列号测试改用七位编码（cv#2991 起表格列从 1000000 数），新旧 cv 都过（修 main merge-run 在 cv dev 下红；摘自 dev 2943f8b7）。
- `guji uid advance` 手跑没带 `--label` 时，写账前就提示「这次入的账推库会被 uid_push_gate 拒」，不等推库才拒。
- 首次建账闸（first_bind）：错位页上的裁定只有 AI／机器级时不再拦——列出清单、不绑新号、照常建账；有 human／reader 或级别不明的仍拦。（全上古 002 第 4、105 页）
- `launch.v01.latest_ai_confirms`／`human_ruled_u`：传入的行含多个册就直接报错（u 每册各自编号，多册混进来会跨册撞号、误挡或漏挡）；现有两处调用（swap `load_ai_hold`、v0.1 首发）本来就按册取，9 本书实读核过无多册。
- `guji launch prepare`：旧 `_land/landed.json`（12-21 老包 land 待审单留下的）不再挡新册首发。书文仓里没有这一章（char.json 不在、index.json 也没有）时，不看记录里是哪个包，旧记录改名归档（`landed.json.<包>.<时间>`，不删）后照首发往下走；书文已有这一章、读不到书文仓一律照旧拒绝。不加开关。测试 `tests/test_launch_stale_landed.py`。
- PATCH（12-27，GM2）：字格身份账自检不再重交「要人核」的失败：同册 12 小时内有 uidsync 单因 blocked_retire／号上旧字对不上失败，不论 main 包标签就停交（窗口固定 12 小时，无开关）；同册同 main 包已有排队／在跑的 uidsync 不再塞第二张。起因：脉经册 1/3/5、后汉书 32 每台执行机每 4 小时各交一轮，换 b51→b51r2 绕过按包计数。
- GUJI-886 缺省收紧：整理本同字＋看图类通道（vision／carved_form／blind2／jiazhu_song）也不再改书文现字，缺省留现字挂待审；只认账校准登记表 机制=ai_overwrite_exempt、状态=豁免的逐格例外（到期自动关闭、读不出＝不放），或开了 ai.overwrite_wenyi 的书（lint 要求核≥100 格且 0 错）。行为键 ai.overwrite_exempt_only 缺省真。现字已等于 AI 字的格不受影响；□ 补字、人裁、登记混用字组、用户点头放行格照旧。
- GUJI-886（用户 12-27「按建议走」）：书性质表加 ai.overwrite_verified {n, errors}；`guji policy lint` 要求开 ai.overwrite_wenyi 的书 n≥100 且 errors=0（康熙、殿本 672 格等用户另批的写 exception 与批准出处）；规则 R-ai-overwrite-wenyi 出处改为用户答复。现无书开，行为不变。
- 对账（settle_sync）：AI 级带字的确认事件只有「书文这格现字（过码位归一）＝事件字」才算落定、才关待审卡；被 AI 不改书文现字挡下、没写进书文、读不到书文的，卡继续开着（stats.ai_unlanded）。人裁、读者票、用户点头例外、□ 补字落了的照旧。
- 准入测试加一条（GM4，12-27）：下划线开头的内部传递变量（`_GUJI_WAIVERS`、`_GUJI_EVENTS_SKIP_REPORT`）也要在 `tests/data/env_registry.json` 的 `internal` 登记用途、谁写、谁读，新增或删了没同步都红，免得换个下划线绕开准入。
- 清开关（GM4，12-27）：manager 的 `uid advance` 不再认环境变量 `GUJI_REVGATE_STRICT`，严格模式只认命令行 `--strict-shift-pins`（runner 的 uid advance 一律已带）。没改成「设了就报错」：cv 的页表 rev 闸（open_guji_cv/feedback/lookup.py）自己还读这个变量，那是 CV0 的开关。前提已核：作业单里近 30 天带它的 12 张都是 12-23 的，已全部结束，无在排在跑。
- 补登线（12-27）：首次建账闸错位页只有 AI／机器级裁定时不拦、软通过时给出旧裁定作废命令（ruling_void，按批次）；`latest_ai_confirms`／`human_ruled_u` 多册混入即报错。
- GM3（12-27，GUJI-886）：书性质 `ai.overwrite_scope`＝仅登记格，看图类通道改现字只认登记；整理本同字＋看图类通道缺省也不改书文现字；登记的混用字组（己已巳等）仍可改现字；被缺省拦下的改字格进 ai_keep（只是计划桶与疑刻本异文日志，不是网站卡）；对账 AI 事件须书文现字与事件字一致才关卡。登记表加逐格例外 74 行（汉书标题 72＋殿本 2）。夜跑加 PENDING_NO_REASON_N；夜跑 land 子进程用自己的 GUJI_DATA_HOME。
- 无参校段（GM3 12-27）：`ctx_ruling` 接线 no_ref_seg；参校覆盖审计登记 `ref_coverage.json`，整理本为空且未证明有参校的格从严；登记改 has_ref／no_ref；补登后汉书、新唐书、北行覆盖；`GUJI_NO_REF_SEG` 取消（设了即报错，进 retired）。
- launch prepare（GM2/GM4，12-27）：旧 landed.json 不再挡新册首发；只看书文有没有这一章（GM4 判据）；放行前核书文检出（fetch、HEAD＝origin/dev、无稀疏）。
- land-web：并列副本（同 ts 同字）不再互相标「已取代」，赢家按 (ts,id)，38 格旧裁定与书文不符的列入常驻停落名单（两张名单文件取 dev 版，运行时本就读 dev）；`land_web.skeleton` 状态固定写 `<root>/data-home`，不再清掉共用副本基线。

## [0.8.197] - 2026-12-27

> 发版说明（GM2）：0.8.197 ＝ 0.8.196＋dev 上到 f8ac9058 的全部未发提交（性质驱动一组：清开关、开关准入表、book_traits／resources／账校准登记表、gm3 夜跑指标等；SGW #32047 复活检查 9d2e17c6＋5335cb26；册名 1/01/001 归一 8cbcc3b4；登记表 EX-023～032；看板刷新 refresh-board.yml；blank_pages 登记等）。不带 9e57ef34（并列误标，已在发版分支撤回，留 0.8.198）与 2ff3972b（清 bench-cache，0.8.199）。

- `uid align-page --write`：同页别名行（alt_base／alt_cand）引用了这次退役的 u 时，同批重登别名行只留主行还在用的 u，`uid verify` 不再报「别名行有主行没有的 u」（后汉书 24:142、三国志 01:92 写完 verify 报错；两页在副本上验过写完 verify 0）。
- `uid audit --submit` 提交名缺省从 uid-audit 改为 GM2（花名册里有的名字，任务库通知直接送到人）。
- 并号闸读裁定（`uid._rulings_by_u`）把三位册号的册查成 `book.lstrip("0")`（001→1），库里读到 0 条，闸等于没查（全唐文、全上古）。改为 `decisions_client.iter_book` 按 1／01／001 各写法取；读到 0 行时打 ⚠。`book_spellings` 只在 `decisions_client` 一处定义，`review/cands_human` 和 `uid/cli` 都用它；加测试拦 lstrip 复发。
- 删环境变量 GUJI_JOBS_HEAVY_POOL（领单早已不分轻重）和 GUJI_JOBS_REQUIRE_STAMP（缺省本来就关）；旧变量还设着就报错并说明新用法。
- `pending add`：普通卡（没标复审）开在「同格有过落定决定」的格上，网站读口会把它藏起，开着却没人看得到（12-27 史記 4、脉经 1 张只有旧 AI 裁定）。现在开卡时查：只有 AI 级旧落定的自动标复审（ask_again）；已有人／用户本人答过的拦下，要 `--recheck --recheck-intent ask_again --reopen-reason`；已标复审的照旧；查不到中心库只提示不挡。`review/answers.ai_settled_us`、`cli_pending._plain_add_settled`，带测试（GM2，总管 12-27 令，进 0.8.198）。
- `pending resolve` 被停落名单闸拦下时，提示分开「格在名单里」（页核过、撤名单行后再关）和「名单没读到」（gh 取不到 manager dev 名单；不是在名单里，别撤行，换能读的环境再关）。读不到仍然拦（GM2，进 0.8.198）。
- 准备段拉库后核本机配置与中心库一致：册 yaml（不算准备脚本自己改的 cv_version／corpus／glyph_pin 三行）、config/book_defaults.yaml、册 yaml 指的页开关文件。不一致说明增量拉库漏取了（#32054 脉经册 6：本机 corpus 9、库里 10，到 glyph_match 才 CorpusDrift），就带 --reset 整个重做准备一次，仍不一致才停单（环境类，退回排队）。交单预检和准备前钉子闸读的是中心库，本机旧文件它们看不到。
- 复活作废号的检查：已确认 book-text 没有这册（新书）时只看账自己的退役记录，不再停（全上古 001 #32047 同一段输出里「确认没有这册」与「读不到 book-text」自相矛盾）；真读不到（网络、权限）仍停，`--no-book-text` 仍停。
- 对账点名保护名单改读账校准登记表（机制 settle_skip，`account_registry.covered`），`config/settle_skip_items.json` 已删；读不到登记表时对账一张卡都不关（`SkipRegistryUnreadable`）。
- 暂缓册改读同一张登记表（机制 skip_vol_hold，覆盖对象＝册号，`account_registry.vol_holds`）：`ai_hold.held_vols`、`decision_ai_gap` 的 fill-ids／consumed-sweep --ai 都按它跳过，`暂缓册.tsv` 已删，`ai_hold_guard` 的拦字表名单去掉它。
- 页单换包（`swap book-text --only-pages`）：新包的「人工钉空位」只管范围内的页；原来范围外的页（从 book-text 现行拼回）上落在钉空位的旧 □ 也被顺带删（三国志 13 换 92、190 页删了页外 174:2:9）。
- 删环境变量 GUJI_AI_OVERWRITE（一设就让 AI 改书文现字全放开）：设了就报错。逐格例外走账校准登记表。
- 新增书性质表 `config/book_traits.json`＋规则表 `config/book_rules.json`＋`guji policy show/lint`（GM3 12-27）：`ref_coord_tier.json` 的 `relax`／`ref_only_books`／`ref_diff_off_books`／`ai_overwrite_wenyi_books`、`auto_land_hold.json`（已删）、`land_stop.COVERED_BOOKS` 改从性质表读，用现行包回放放行与拦截 0 差异。env 覆盖口暂留。
- 删 GUJI_CTX_MODEL_GATE 的 log、all 两态及读取：文意模型闸恒开，开放四对（戍戌、土士、傳傅、論諭）照拦，其余字对命中仍写 ctx_model_log。设成「关」仍报错。
- 新开关准入 CI（GM3 12-27，GM2 定稿 §一.3）：`tests/test_no_new_env_switches.py`——代码里读的 `GUJI_*` 环境变量只许减少（基线 `tests/data/env_baseline.json`，382 个）；新加只能登记在 `tests/data/env_temp.tsv`（原因、负责人、到期、对应性质或例外），到期未处理测试变红。
- 删除 5 个书名单环境变量覆盖口：GUJI_REF_ONLY_BOOKS、GUJI_COORD_RELAX、GUJI_REF_DIFF_OFF_BOOKS、GUJI_AI_OVERWRITE_WENYI_BOOKS、GUJI_AUTO_LAND_HOLD。书名单只由书性质表＋规则表（及账校准登记表）决定；设了这些变量会直接报错退出。
- 放行类例外到期真变严（GM3 12-27，GM4 要求）：`exceptions_reg.live(键)`（登记没有／已到期／读不到＝无效）；夹注半格放行口（EX-005，`GUJI_LAND_STOP_AB_OK` 缺省）要登记表里的 EX-005 没到期才照落，到期后夹注半格用户票先收着不落（提示写明）。停落类例外到期＝续停（本来就不变），由 lint 报警。
- **例外登记只留一张＝账校准登记表**（GM3 12-27，GM2、GM4 定，用户同意：默认 30 天到期、到期按更严办）：`tools/dianjiao/ai_hold/账校准登记表.tsv` 扩 8 列（类型 停落／豁免、机制、覆盖对象、批准出处、负责人、到期、到期后、核实）；粒度加「机制」（书／册／通道级，键＝编号 EX-nnn），并入 14 条现行暂不落机制（换包暂停、收单 --no-ai、夹注 AI 暂停、跳过册、不入字形库、不落人裁格、main_audit…）；原 1,775 行页／u 行补齐扩列（到期 2027-01-26，到期后＝续停并报警）。读取侧（land_stop、load）不变，只认 页／u；`guji policy lint` 一并检查（缺字段、有效期>90 天、停落类到期后不是续停、过期）；新增 `guji policy exceptions`。`ops/main_vs_booktext.exceptions` 改读本表 机制=main_audit 的行；原 `main_audit_例外.tsv` 删。到期永不自动放宽。
- **安全闸关闭口取消，要关只能发新版**（GM3 12-27，用户同意）：`GUJI_BOX_GATE`、`GUJI_GLYPH_ALT_GATE`、`GUJI_GLYPH_U_STRICT`、`GUJI_AI_HOLD_GUARD`、`GUJI_OLDKEY_GUARD`、`GUJI_CTX_MODEL_GATE`（0 档；log／all 两档保留）、`GUJI_U_CELL_GATE`、`GUJI_ITEM_BOX`、`GUJI_LAND_BLANK_GUARD`、`GUJI_LAND_VOTE_A_CHECK`、`GUJI_SETTLE_CELL_U_CHECK`、`GUJI_NO_SRCREV_CHECK` 不再能关；旧 env 还设成关会在调到闸时报错（`waive.refuse_off`），设成开的值照旧无害。`GUJI_ANCHOR_CHECK_ALLOW` 改 `--waive anchor_check_allow=理由 --ticket 号`（reanchor 内部放行走 `waive.internal`）。测试夹具用 `waive.test_off/test_on`（只在 pytest 进程有效）。全量测试对比基线：无新增失败。
- 写死书号两处并入书性质表（GM3 12-27，GM2 定稿第四节）：`near_wenyi.NO_APPLY_UNTIL_CARVE_CONFIRMED`（三史刻形字对未确认前不真写）→ 性质 `carve.confirmed=未确认`（exception，带 expires 2027-01-26 与退出条件）＋规则 R-no-apply-until-carve → 行为 `near_wenyi.no_apply`；`uid/audit.CV_FLOOR_BY_WS`（uidsync cv 下限 0.11.29）→ 性质 `cv.floor_uidsync`；`tools/dianjiao/cv_floor_by_ws.json`（rerun/ab cv 下限，全唐文/脉经/殿本）→ 性质 `cv.floor_rerun`，文件删（按册的 vols 写法没有书在用，一并删）。规则条件支持 `"*"`（有登记就命中，并把取值经 `{value}` 传给行为）。回放：三类行为值与旧表逐项相同。
- 豁免口再并入 `--waive`（GM3 12-27）：`GUJI_LOCK_WAIVE`→`--waive lock_waive=理由 --ticket 号`、`GUJI_LOCK_SKIP`→`--waive lock_skip=…`（旧 env 设着会报错）；`GUJI_ALLOW_LOST_HUMAN_BOOKS`→`--waive allow_lost_human_books=册,册`。`GUJI_ALLOW_LOST_HUMAN` 是 cv（lookup.py）自己读的，manager 只在收单里按册临时设它；cv 侧待改。EX-001 解除条件补 GM2 12-27 新增前提。
- GM3 指标：放行字不在候选率把 cand 串（如「干千于平手」）按一字一候选读，之前整串当一个候选，全唐文误报 28 格；AI_CONSUMED_NULL 改按格（每格最新一条）计。
- PATCH（12-27，GM3）：打包补 `tools/dianjiao`（除 archive）：pyproject `packages.find` 加 `tools.dianjiao*`、`namespaces = true`，package-data 收名单与脚本。此前 wheel 里没有 `tools/`，`guji_manager` 里约 25 个模块按 `parents[1]/tools/dianjiao` 读名单与脚本（`write_notes.py`、`release_bench.py`、`ai_hold/*.tsv`、`carve_pairs/` 等），装 wheel 的机器读不到。新增 `tests/test_package_tools_files.py`：逐文件核对 pyproject，并真打一次 wheel 核对内容。版本号不动，GM2 发版时升（预计 0.8.196）。
- 说明（打包）：①装 wheel 后站点目录多出顶层命名空间包 `tools`（`site-packages/tools/dianjiao`）；已核 cv 只打 `open_guji_cv*`、本机依赖里没有别的包占 `tools`，不冲突，以后若冲突再改别名。②名单随版固定：装 wheel 的机器拿到发版当时的名单，换版才生效；`pip install -e` 的 land-web、执行机仍读 dev 即时生效。③「名单读不到就拒落」保留，不因打进包去掉。④路径解析已在 wheel 解包目录（`parents[1]/tools/dianjiao` 命中 `停落名单-页.tsv`、`write_notes.py` 可加载）和 `-e` 源码目录两种装法下各核一次。
- GM3 12-27 审查 P1：新增 `prov/1` 溯源字段（依据通道、复核状态、当时候选；`guji_manager/prov.py`，接入 ctx_ruling 与多数票写入器，加性）；每晚入口加每日只读对账（假人裁、(册,u)、人裁格守恒、prov 缺失、撤回率读撤销留档）、`--land` 落地缺口／待落滞留／暂缓年龄；新 `tools/dianjiao/scada_watch.py`（scada 快照停更看门狗）。
- 金标取法（majority_gold.load_human）先排除没有出处依据的 level=human 行（模型档提交人：文字声称用户批准无消息号、迁移回填、点选人缺、别的匿名号网站票、查不到出处）；只管取金标，不改库里 level；`--no-exclude` 回旧取法。判定在 guji_manager/human_prov.py。
- 取消环境变量 GUJI_REF_ONLY／GUJI_REF_DIFF／GUJI_REF_EMPTY：改由书性质行为（ref.release_only_same、ref_diff.enabled、ref_empty.enabled）决定，缺省行为与原缺省一致；设了这三个变量会直接报错。新旧两棵树 37 万网格＋14 万真实裁定回放 0 差异。
- **安全闸豁免口改一次性命令行**（GM3 12-27，用户同意；GM2 同意）：新 `guji_manager/waive.py`。换包类 env 豁免口（`GUJI_SWAP_PAGE_WAIVE`、`_U_LOSS_WAIVE`、`_CHANGE/_MASS/_ADD/_HUMAN_WAIVE`、`_REHOME_WAIVE`、`_HOLD_WAIVE`、`_ALLOW_CHAR_DELETE`、`_ALLOW_EMPTY_CODEPOINTS`、`_BLANK/_DELETE/_MERGE/_HALF/_EXCLUDED/_GATE_UNREAD/_PENDING_EMPTY_OK`、`_NO_AI_HOLD_REASON`、`_NO_NORM_REASON`、`GUJI_ALLOW_PAGE_DROP`、`GUJI_ALLOW_PENDING_NO_U`、`GUJI_ZERO_PAGE_WAIVE`）改成任一 guji 命令都可带的 `--waive <门名>=<理由> --ticket <号>`（门名＝旧 env 去 GUJI_ 转小写；必带 ticket；每次留痕 `reports/_waivers.tsv`；子进程经 `_GUJI_WAIVERS` 继承）。**旧 env 还设着会在调到那道闸时报错并说明新用法，不再悄悄生效**。`--waive-hold` 同样要 `--ticket`。`GUJI_PAGE_GATE_OFF`（页闸关闭口）删，`GUJI_SEG_ALLOW_*` env 删（命令行 `--allow-*` 本来就有）。不动：`GUJI_LOCK_*`、`GUJI_ALLOW_LOST_HUMAN(_BOOKS)`（下一批）。
- 清开关（GM4，12-27）：删 pair_clf 停放名单的本地口（`GUJI_PAIR_CLF_STOPPED` 环境变量、`config/pair_clf_stopped.json` 后备读口）。该文件早已不在包里，ai-team 与 CI 也没人设这个变量；停放名单只剩中心库一份（读不到＝全部不放，不变）。改前改后全套测试失败名单一致（5 条旧失败）。
- CI 准入：新增 GUJI_* 环境变量必须登记（GM4 清开关，GM2 提议，同 test_no_new_book_id_constants 的做法）。`tests/test_env_registry.py`：代码与 workflow 里每个 GUJI_* 名字要在 legacy（存量 325 个，只减不增，删了变量要同步删）、resources.json、账校准登记表／书性质表／规则表、或 allowed（凭据／数据库地址／身份／路径，要写 class 和用途）之一；拼接式变量名（f"GUJI_{x}"、"GUJI_"+x）一律禁止，已知三处登记在 dynamic。红了的报错会写该登记到哪张表。限制：运行时从数据里拼出来的名字和 shell 脚本里的名字抓不到。
- 清开关（GM4，12-27）：`GUJI_EVENTS_SKIP_REPORT` 改名 `_GUJI_EVENTS_SKIP_REPORT`——它本来就是收单父进程设给子进程（cellvotes、并行子册）的内部传递，不是给人设的开关；去掉 GUJI_ 前缀后不再算环境变量开关（同 waive.PASS_ENV）。行为不变；旧名字没人设（作业单 env 近 30 天无此项，仓内只有 collect 自己设）。
- import 环（GM4，12-27）：`readback_text` 从 land_web 挪到底层模块 `readback.py`（land_web 原名重导出），collect 的收单读回（C9，636f2c41）改引它，不再 collect→land_web 反指；主环 30→29 个模块，白名单不动。读回行为不变（三国志 01 册真书上：200 格正确全过、故意放 3 个错字抓出 3 条、丢一格账不平）。
- 资源常数表（GM4 清开关，12-27）：新增 `config/resources.json`＋`guji_manager/resources.py`，14 个「多快多大多久」常数（land 空盘、发站间隔、上传并发、jobs 慢查询/租约/回收/通知/重排、git fetch 超时与空盘）的缺省值只在这一处登记，读口改成 `resources.get(名)`；环境变量 `GUJI_<名>` 仍可临时覆盖，缺省值与改前逐项相同（tests/test_resources.py 钉死）。改变数据判定的开关不放这里。
- `pending restore` 也过「已有人答过」闸（同 add 的 review/answers 查法）：用户答过非字／无字／切分错／认不出／破损的格不能再放回网站待审，要写 `--reopen-reason`；12-24～26 殿本的自动放行脚本就是靠 withdraw＋restore 把用户答过「无字」的格一遍遍重挂。读库出错也拦。
- 出题队列（feedback/vis_queue.py）读 `accept_legacy` 改 getattr 缺省 False：cv dev 已退役该开关（c6b6c1c），main merge-run 用 cv dev 时 7 条 glyph_vis 测试因此红；cv v0.12.44 行为不变。

## [0.8.196] - 2026-12-27

> 发版说明（GM2）：0.8.196 ＝ 0.8.195＋8 笔（协调者封的清单）：对账「请选定」卡不被开卡之前的裁定关掉（255709f9、bdfbf263、a6eeac26 等）、对账步 --refresh-only、待审只改内容的写入不复活已结卡（d547f098、13d390a3）、update 不被残留 run-one pid 误拦（15190ec9）。殿本真对账等 ZM 确认后按逐条清单放开，发版本身不等。

- 修 `guji job update` 被残留 `run-one-<号>.pid` 误拦（cc-B-33 #30678，0.8.191 起）：判「本机还有单在跑」改成 pid 活着、命令行确是 `run-one <号>`、且进程不是 pid 文件写好之后才起的；残留文件清掉并记一行日志。pid 被开机后的别的进程复用不再拦更新和重复起单。
- 对账：「请选定」卡（待审原因 hard_pair／lib_unrecognized，或首版来源是人／书线主动开的、不是机器来源）不能被开卡（含重开）之前的裁定关掉，裁定要晚于开出时刻才关（GM4 补丁为底，GM2 12-27 改成按来源性质判，不靠脚本名猜）。机器出单的普通卡仍可被已有裁定关。干跑输出多一项「请选定卡不关」。对账不关名单撤掉史記 6 张（规则已覆盖），脉经 5 册 9:11:13 一张保留（按时间可关，AI 单独结案要不要关等人定）。
- 对账步 `scripts/settle_step.py` 加 `--refresh-only`：不做对账（一张卡都不关），只跑 `progress-sync --fix --pending-only`（含每本书每日全书兜底）并写心跳，带测试；对账关卡一行的 `why` 现在带所凭裁定的 id、时间、级别和开卡时间，以后可直接反查。
- 对账：首版来源为空或不认识的卡按「请选定」处理、不关（全库开着的卡里来源为空的 0 张，行为不变，只堵口子）。
- 待审条目：只改候选／框／戳的写入（`cands`、`edit`、`frame`、`restamp`、`machine:*` 等，不含 reopen）不再把已 resolved／closed／withdrawn 的卡写回 open：`workcopy._merge_items` 合并时状态以库里现行行为准（殿本 13 张被 12-24 补候选字脚本的旧副本悄悄复活）。明确的 add／reopen／restore 照旧能重开。
- 对账 `open_run_start`：关过之后冒出的这类「幽灵重开」行不当作新一轮开卡，旧裁定不再被误判成早于开卡而一直开着。
- 对账：人／书线用 add／reopen／restore 主动重开的卡（`by` 不是对账、管线、收单）算「请选定」卡，开卡之前的旧裁定不再关它（汉书 01 十张重开后不会又被旧裁定关掉）。

## [0.8.195] - 2026-12-27

> 发版说明（GM2）：0.8.195 ＝ 0.8.194＋9 笔（含 f614b90a 对账不关名单加 7 张）（协调者 12-27 08:45–08:46Z 列的清单）：待审条目合并 ver 顺延（d0074021）、看板待审数停摆修复（302ea1e6）、收单侧对账步接手看板刷新与每日兜底（8788baf1、c56692e7、2d123bca）、对账心跳（89801900、c1cbb0a4）、文档（bef64f9e）。0.8.194 起执行方不再跑对账，看板刷新靠 GM4 收单侧 collect-all.yml 的『待审对账』步。

- 待审条目文件合并（db sync／pull 的 `_merge_items`）：本地新行的 `ver` 若不大于库里同一条目已有的最大 ver，顺延到最大 ver+1。以前两台机器各自从旧版本往后编，合出来 ver 倒退（殿本 73:122:5:4 重开的 ver16 排在 resolved ver18 后面）；文件行序（现行状态）本来就对，但按最大 ver 读的人会得出相反结论。全库扫到 41 处倒退，状态与行序相反的 7 张。
- 收单侧对账步（scripts/settle_step.py）对账后接手两件事：标了条目的书跑 `guji-manager progress-sync --fix --pending-only --book <ws>` 刷看板待审数（原先跟在执行方 runner 的对账后面，0.8.194 撤了那段）；每轮写 job_heartbeat（task=pending-settle：工作区数、标 resolved 条数、失败、跳过；task=progress-sync：刷新几个）。干跑只写对账心跳（标「干跑」）。collect-all.yml 的「待审对账」步仍是 if:false，由 GM4 在 dry_run 核对后放开。
- 同上，补每日兜底：对账没标条目的书，若 20 小时内没整册刷过待审数（心跳 task=progress-sync-full:<ws>），也跑一遍 `progress-sync --fix --pending-only --book`（`--fix` 只补落后的册）。书线新开卡、重开卡、落字关卡时待审数会变，对账不标条目就不会触发，看板会落后。
- 待审对账每轮写心跳（job_heartbeat，关几张留几张，写失败只告警不挡对账；89801900）；heartbeat 去掉 GUJI_HEARTBEAT 开关，缺令牌也告警（c1cbb0a4）。
- 修看板待审数停摆（302ea1e6）：has_table 探测 `LIMIT 0` 被中心库读口拒、被误当没有表而退到整表视图，看板 progress_volume.pending_review 自 12-22 停摆；改 `LIMIT 1`，progress-sync 按册读 pending_live／pending_vol_at。
- 文档（bef64f9e）：待审条目现行状态取文件最后一行，别按最大 ver。
- 对账心跳只留 settle_step 一处，撤掉 cli_settle 里的重复心跳（2d123bca，与 8788baf1 同版）。
- 对账不关名单（config/settle_skip_items.json）加 7 张：史記 6 张（SJ 12-25 开的 hard_pair 揚／楊选定卡 4 张、「人裁装、正文裝为 AI 看图所改，请选定」2 张）和脉经 5 册 9:11:13（己／已／巳）。干跑发现这几张卡的「已落定裁定」都是比卡更早的旧 AI／人裁（11-13、11-15、12-25 22:15Z 之前），卡是后来有意开的，不该被旧裁定关掉。根子是非复审卡对账只看有没有落定裁定、不比裁定与开卡的先后，已记进全面审查。

## [0.8.194] - 2026-12-27

> 发版说明（GM2）：0.8.194 ＝ 0.8.193＋4 笔（协调者 12-27 08:30Z 同意）。重点：执行方任务程序不再顺带跑待审对账（原 GUJI_PENDING_SETTLE_S 作废），对账只在 GM4 收单侧 collect-all.yml 的『待审对账』步跑；srv-gcp-1 换到本版后即生效。

- 暂缓册：撤殿本 94 册（原因「等换包读回后再落（ZM 隱 5 格）」已满足，ZM 12-27 08:08Z 回复；GM2 只读核：5 格 u9110、15602、17364、18750、20161 书文现字都是「隱」，库里最新一条是人裁 confirm「隱」且已消费；94 册文本 0.14.13 含 12-25 的换包修正）。
- 执行方任务程序不再顺带跑待审对账（pending-settle）：删掉 `_maybe_pending_settle` 和环境变量 GUJI_PENDING_SETTLE_S（作废，不再读）。原因：srv-gcp-1 没人能登录、开关查不到；对账改在 GM4 收单侧 collect-all.yml 的「待审对账」步跑，只留一处。执行机自动跟版，换到这一版就等于那边已停。
- 整簇点选识别补漏：批名前缀 cf-variant-clicks-1224 也算整簇；`--cell-file` 出处写「整簇」或批名含 cluster 时自动带 not_gold（96befaf5）。
- 暂缓册表撤殿本 94 册一行并登记删行已核（565d3a1d、2285baf2；表在 dev 运行时读，随版记录）。
- 不带：9b5ea041（等 CV4 重基＋两本书回放数）、f7b5fed6（等 cv 发版）、seg_shown_pending 两笔（02dd355f、ae4d174c，改落字名单，未列入本版）。

## [0.8.193] - 2026-12-27

> 发版说明（GM2）：0.8.193 ＝ 0.8.192＋dev 上未进 main 的 21 笔提交（4 笔「谢耳朵」＋17 笔 Claude 署名，协调者 12-27 07:54Z 同意）。其中改关卡规则的是 none_vote_gate 一组（见下）；其余是工具、测试、标签口径。

- land-web 框图自检只核 AI 级落字票（_level=ai）；网页点选票（本人／会员）不再被当 AI 级误报（脉经 4 格本人人裁、康熙 5 格）。
- 修：land-web 框图自检 load_ledger 收到 HttpBackend（没有 execute）每格报 AttributeError、自检一直没跑；现在两种连接都能读。程序出错和「真读不到」分开报（结果 frame_check_bug、报告里单列「程序出错」）。
- `ops/revert_blank_cells` 加 `--char-ok=字`：版框线被当字补进来、书文现字是「丨」这类的格，对图确认后可删，只认写出的字；挂标点／实体照旧整页不动。
- 决定表拉库来源标签细分：`guji.db.pull:<ws>.dec_new／dec_full／dec_inc`（只在没有别的细分时补，只改标签）。
- PATCH（12-25，GM4）：收点选页后查「都不是／看不清」有没有放回待审：`pick2 votes`、`refvotes`、`decision from-artifact --none-tsv` 收完各调 `ops/none_vote_gate`（用 GM2 的 none_vote_check）；漏挂＞0 退出码 3，读不到书文／没 ws／查库失败退出码 4（不静默通过）；点选存 `$GUJI_NONE_VOTE_DIR`，`scripts/none_vote_daily.py` 每日重核只报警。
- PATCH（12-25，GM4）：`decision from-artifact` 必须交代「都不是／看不清」：给 `--none-tsv` 或显式 `--none-count 0`，否则写库前拒；`--expect`＝字点选行＋这类行，对不上报「有 N 格没交代」。
  拒写时的报错带示例：`guji decision from-artifact <ws> 点选表.tsv --none-count 0 --apply`。
- 用户 12-27 说明署名「谢耳朵」的提交都是其命令；复核后带入：land_web 事件票时间戳认带小数秒（a42a4f7f）、colnet 登记 g6/g6b 权重（缺省仍 g5，ae330b3c）、评审页 _common.js 加原生 /v1/review-docs 适配（02c638f5）、4 处形近组读口改读 near_registry（6d01dc21；对 cv v0.12.44 实算组友表 219 字、组成员 192 组前后全同，0 格变化）。
- 本版补发 12-25／26 留在 dev 的 Claude 署名提交：none_vote_gate（pick2／refvotes／from-artifact 收点选页后查「都不是／看不清」漏挂；from-artifact 必须给 --none-tsv 或 --none-count 0，不给写库前拒）、训练标签 no_glyph_lib 分来源（c814f0ff＋c45e2aa0）、glyph_mark_daily 殿本 approx 口径、ops/exclusion_audit、decisions_sync 拉库来源标签、land-web 框图自检两处修正、revert_blank_cells --char-ok、jobs 库 attempt.finished_at 索引（线上已建）。land-web.yml 撤殿本／汉书整本暂停两笔（读 dev，早已生效）一并收进。
- 不带：f7b5fed6（依赖未发版 cv）、9b5ea041（pair_clf 守卫，等 CV4 重基并给两本书回放数）。本机全套 7,096 过，仅 test_cli_ops_snap 2 条红（本机盘余量 3.4 GiB < 10 GiB 门槛，环境原因）。

## [0.8.192] - 2026-12-27

> 发版说明（GM2）：0.8.192 ＝ 0.8.191＋三笔：失败通知兜底（264c5774）、推库后核文件登记（bc94468b，防「推得进、拉不下」，GUJI_PUSH_REGCHECK=0 可关；补导时不再带 guard）、settle_sync unrec 定案（05f87a4a，署名「谢耳朵」，用户 12-27 说明是其命令；测试随提交）。

- 失败通知不再因提交名不在中转站花名册而静默跳过（#32024–#32026 MJ-rerun、#32033／#32034 uid-audit）：认不出名字就转给兜底收件人（缺省 GM2，`GUJI_NOTIFY_FALLBACK` 可改），正文写明原提交名；每张单只通知一次，不重发。（中转站另有别名表，MJ-rerun→MJ 等；这里只兜它仍认不出的名字。）
- 推库后核文件登记：只推册 yaml 这类改动，数据行和登记（source_files）分两组提交，中间断了会留下「行新、登记旧」，之后谁拉库都报「还原后对不上」（12-27 脉经 6 册 yaml，#32036／#32037 连败）。现在 `import_scans` 推完核一次登记，缺了就补导一次，仍不齐报错；`GUJI_PUSH_REGCHECK=0` 关闭。拉库校验不放松。
- 复审卡：「认不出的字」(v=unrec) 视作无 Unicode 对应字的最终定案，可关复审卡；同格另有更早的带字人裁 confirm 时仍按分歧留开复核（settle_sync，05f87a4a，用户 12-27 确认是其命令、随下一版发）。

## [0.8.191] - 2026-12-27

> 发版说明（GM2）：0.8.191 ＝ 0.8.190＋一笔（「补执行机心跳与交单预检」线，有 Claude-Session 署名；协调者 12-27 同意带）。读不到种子仓 HEAD 时按不一致处理、走完整准备；「有 run-one 在跑」只看 run-one-<号>.pid 里进程是否还活着，残留的死进程记录不挡自更新。

- 修「cv 没切对」（#32027／#32028）：同一台机器连接两张同册同 cv 的单、中间执行方自更新把 cv 种子仓快进到 origin/dev，第二张因准备签名相同整段跳过、没再切 cv，被 verify_cv 拦。现在跳过准备的前提加一条：种子仓 HEAD 必须就是单钉的提交，不是就走完整准备（含切 cv；verify_cv 照旧把关）；本机还有 run-one 在跑时 `guji job update`／起单前的自更新这一轮不动检出。

## [0.8.190] - 2026-12-27

> 发版说明（GM2）：0.8.190 ＝ 0.8.189＋一笔（「补执行机心跳与交单预检」线，有 Claude-Session 署名；协调者 12-27 同意带）。读不到清单、连不上中心库、取不到目标 cv 只告警不拦；只有确定语料钉或退役键不符才记 blocked，不自动重排；GUJI_PREP_PIN_GATE=0 可关。「钉按 u 对回原格」检查未写好，放后面；dev 上作者未认领的提交（f7b5fed6、05f87a4a 等）未带。

- 语料钉对不上目标 cv（#32025 脉经册 5：跑了 20 分钟才在 glyph_match 前 CorpusDrift）：执行机准备段开头再核一遍交单预检里的语料钉与退役键（`GUJI_PREP_PIN_GATE=0` 关），必败的记 blocked、写明哪个钉对哪版底库，不跑前面几步；读不到清单只告警。失败通知取 traceback 里的异常行（类型＋一句原因），不再只剩「某步返回码 1」。

## [0.8.189] - 2026-12-27

> 发版说明（GM2）：0.8.189 ＝ 0.8.188＋四笔，都有 Claude-Session 署名、作者明确：①退役参数键（「补执行机心跳与交单预检」线，协调者三点定过：不把 pydantic ValidationError 归配置错，退役表按语法树读不 exec 为先，用全唐文 #32005、史記 #32006 等 6 张近期成功的单跑预检 0 误拦）；②消费清扫 figure 一致判断（GM4）；③BLANK_OK 未命中打印。「钉按 u 对回原格」检查放 0.8.190；dev 上作者未认领的提交（f7b5fed6、05f87a4a 等）未带。

- 退役参数键（#32022 脉经 2，页级开关表写了 cell_shrink.manual_fit_clamp）：① 执行机把 RetiredParamError当配置错：准备段不再算环境失败，记 blocked、写明键名和改法，不自动重排；② 交单预检按单子钉的 cv 提交读退役表，查各层 params、单子 override／params、册生效的页级开关表，写了非登记值的键就拒交（读不到表只告警）。
- 消费清扫：figure（票值空，认不出／破损）书文写 □／▣／〓 都算一致；u 不在现文本单列 u_absent，不计入 waiting；只改清扫的比对和报告，不动待审卡、不把「认不出」当最终答案（GM4）。
- 换包：GUJI_SWAP_BLANK_OK 点名的 u 未命中格或没放行时打印，不再静默（「让换包落地」线）。

## [0.8.188] - 2026-12-26

> 发版说明（GM2）：0.8.188 ＝ 0.8.187＋两笔（GM4 的 2d2d6c5f、「让换包落地」线的 6fa88f19，都有 Claude-Session 署名）。「钉按 u 对回原格」检查未写好，放 0.8.189；dev 上作者未认领的提交（f7b5fed6、05f87a4a 等）未带。

- land-web：`swap/<册>-1x` 分支比 dev 多出的提交，若改到的每个文件在分支头和 dev 头上内容（blob）相同，按已合算，不再按 SHA 当未合挡住（12-26 殿本 01 册因重复提交被挡约 14 小时、85 轮落不了字）；保守：查不到、文件超过 40 个、任一文件内容不同仍挡。被跳过的册连续 6 轮起每轮报警（书、原因、票数）。
- 换包：新增 `GUJI_SWAP_BLANK_OK="u号=依据;…"`，按 u 点名放行「书文真字→新包 □」，仅当旧字原样出现在同列相邻（±2）新增格里才落 □（报告 blank_ok，挂待审由书线写卡）；其余照旧保现字。史記 39:2 7:10 用。

## [0.8.187] - 2026-12-26

> 发版说明（GM2）：0.8.187 ＝ 0.8.186＋六笔，都有 Claude-Session 署名、作者明确：①GM4 land-web 归一键票按级别处理（c643f33a＋83f3c485），读回账补计「已同字框比不了」一类；②GM3 文意模型闸「已看过，维持现字」记录；③排除名单页图摘要 excl_page_changed（X08，CV0 排除名单按页图摘要生效要它先上线）及 ledger 对账／导出入口传 sha_of；④swap book-text 待审 0 条拦下。dev 上作者未认领的提交（f7b5fed6、05f87a4a 等）未带；「钉按 u 对回原格」检查放下一版。

- 新�疑问码 `excl_page_changed`（X08，优先级 4）：排除名单人裁行带 `page_sha256` 且与现行页图不符时退待审。新增 `guji_manager/exclusion_page.py` 作排除行页图摘要的唯一判断（`partition`/`effective_rows`/`changed_rows`）；`glyph_ledger.crosscheck`、`feedback/figures.figure_cells`、`feedback/exclusion_check.stale_by_binding` 可传 `sha_of`，规则行换图后不再排除、人裁行仍挡；没带摘要的行照旧。
- `swap book-text`：读到的待审条目是 0 条（多半没 `db pull` 条目文件）时不再只写一行提示，改为拦下（problems），干跑与实推数不再对不上（三国志01:33 干跑 □→字 3、实推填了 11 格待审首选字）；确无待审条目的册用 `GUJI_SWAP_PENDING_EMPTY_OK=理由` 放行。
- 文意模型闸「已看过，维持现字」记录（GM3 12-26）：新增 `data/seen_keep/<ws>/seen_keep.tsv`（册、u、现字、看的人、依据、日期；不标 human、不算人裁）。闸读到同（书,册,u）且要落的字＝记录现字就放过，现字变了失效。先录史記 7 格、全唐文 7 格（用户已裁的 2 格不录；史記戍/戌 2 格挂待审，不录）。`cand_gate.ruled_cell` ＝ 用户裁过或已看过维持。
- land-web：票字是本书归一表的键时（如殿本「內」→「内」），明确归一的键任何级别的票都写归一字、事件仍记原票字；暂不归一／拆判豁免的键，用户本人和会员票照原字落（只有原字在 book-text 码位表里、local_check 会拒时才剔那一格），读者票和 AI 票只剔那一格并点名，不标已消费；book-text 码位表读不到时按「当过」，由 local_check 拦（GM4 12-26，六本书只读干跑改写 0 格、被剔 0 条）。
- land-web 读回账：「书文已是票字、但框／号比不了或对不上」的票原先没计入任何一类，读回报「裁定数对不上」（殿本 848、史記 29、全唐文 562，与 same_frame_bad 数完全相等）；现计入 skipped，账可平。书文、事件不变。

## [0.8.186] - 2026-12-26

> 发版说明（GM2）：0.8.186 ＝ 0.8.185＋八笔，都有 Claude-Session 署名、作者明确：①删行闸累计检查（分几次小删）；窗口（最近 30 次提交）里没有已登记提交的表不做累计、只告警，登记点＝整表核过（GM4 复核）；②GM3 文意模型闸只对开放字对（戍戌、土士、傳傅、論諭）拦，其余只记日志；用户裁过的格不进闸（只认用户本人与会员票，普通读者票、非本人匿名号、已作废的不算；查不到库按没裁过算，宁可拦）；③land-web 启动自检文意模型模块与索引，**缺省只告警**，`GUJI_CTX_MODEL_REQUIRED=1` 要和 cv 升 v0.12.44＋`guji model fetch` 同批设，本版不设；④swap book-text「两半并一字」检查（汉书 18:2 志／言类），`GUJI_SWAP_HALF_OK="格=依据"` 点名放行。**dev 上未带**：作者未认领的提交（含 05f87a4a settle_sync 把 v=unrec 当最终答案——用户答复前别在 dev 检出上跑 pending-settle）、9b5ea041、6d01dc21 等。

- `swap book-text`：新增「两半并一字」检查（`half_pairs`）——旧书文把一字切成两格，换页删掉有字的半边格而邻格书文保了另一字、新包是整字时停下并列清单，由书线按整理本／参校本定整字、和换页同批写；`GUJI_SWAP_HALF_OK="格=依据"` 点名放行。样例：汉书 18:2 土＋心→志、亡＋吕→言。
- 删行闸（ai_hold_guard.analyze）补「分几次小删」的口子（GM4 12-26 建议）：除了逐次相对上一版的检查，再按「最近一次已核登记的提交之后的名单」累计比，累计少了一成以上就补回照旧挡；已登记提交的删行已在基线里不再算；窗口里没有登记过的就取最老一版。逐次检查不变。
- land-web 启动时核文意模型闸（ctx_model_oppose）的 cv 模块和模型索引：**缺省只告警**（线上 cv 升到带模型的版本之前不能因此停落字）；工作流升 cv 的同一批里设 `GUJI_CTX_MODEL_REQUIRED=1`，缺了就报红退出（退出码 3）、不自动放行。⚠ 发版说明：land-web.yml 的 MANAGER_TAG 取固定 tag，换到含此自检的版本不会停线；`GUJI_CTX_MODEL_REQUIRED=1` 必须和 CV_TAG 升 v0.12.44、`guji model fetch` 同批设。（GM2）
- 文意模型闸（ctx_model_oppose）只对开放字对（戍戌、土士、傳傅、論諭）拦，其余字对只记日志；GUJI_CTX_MODEL_GATE=0／log／缺省／all；check_cell／ctx_model_hold 加 ruled 参数（用户裁过的格不进闸）。
- 文意模型闸（GM3 12-26）：`wenyi_batch gate`／`near-wenyi agg` 把 `ruled` 接上——模型要拦时才按（册,u）查中心库，有用户（human／reader）裁定的格不进闸（包里没来源的假人裁标记不算）；没开放字对的命中只记日志，写进 gate.json 行的 `ctx_model_log`（和真拦的 `hold`、没核的 `ctx_model` 分开），near_wenyi 统计另计一项。near-wenyi agg 加用 `--ws`。
- 文意模型闸 `user_ruled`（GM3 12-26）：只认用户本人（含已认定的号）与会员票的裁定；普通读者票、非本人匿名号、已作废（void／revert-）的不算。

## [0.8.185] - 2026-12-26

> 发版说明（GM2）：0.8.185 ＝ 0.8.184＋四笔。①`launch prepare` 对 book-text 里已有的章（或读不到 book-text）缺省拒绝重出 v0.1，防止已上站的实字被出成 □；带 `--republish-keep-text` 才重出，且保留书文现字（补落线，CV0 要求）。②③④variants／reasons 三笔（0119e1fc、2d1574ce、a6b462f2）：N01 疑问码与 cv 对齐、四个只读检查和 review/reasons 读形近边时排除 never_only 边。这三笔**原作者未认领，由 CV0／CV3／CV4 与发版线复核**；pair_clf_oppose、no_exemplar 两个闸仍保持关闭。未带 dev 上其余未认领提交（含 9b5ea041 的 pair_clf 守卫）。

- launch prepare（launch/v01.py）：该册 book-text 已有这一章（发布过）或读不到 book-text 时，缺省拒绝重出 v0.1（「没依据的 AI 字」会把已发布实字出成 □、整章替换）；带 --republish-keep-text 才重出：书文实字不改包、只记 keep_text_unbacked_ai.tsv 待挂待审卡，书文 □ 的格照旧
- fix(variants)：round_check、frame_char_check、review causes／verdict_view 读形近边时排除 never_only 边（a6b462f2）；review/reasons 用 variant_edge 排除 never_only 边（2d1574ce）；N01 near_form_guard 的疑问码与 cv 对齐（0119e1fc）。

## [0.8.184] - 2026-12-26

> 发版说明（GM2）：0.8.184 ＝ 0.8.183＋五笔：换包「整列被切没了」闸认列号整体平移（补登线，后汉书 28:115）；页单换包的人裁新旧闸只管范围内页（补登线，后汉书 29 册等这版）；停落名单／挡名单缓存临时文件名带进程号（ZM，几个 land-web 并跑不再互相挪走文件）；none_vote_check --open 开卡带书文现字作候选，并按 u 取书文现址开卡、读回核现址 u（GM4；殿本 04/06 册 12 张卡按旧页号开错格的根因）。未带 dev 上作者未认领的提交。

- 停落名单／挡名单缓存：临时名带进程号（7d977c02）。
- PATCH（12-26，GM4）：`none_vote_check --open --apply` 开卡带候选（书文现字，--cand-by 写明来源）：cv 没算 3c 候选的格空候选卡推不上去；`land_web.reopen_cards` 加 cands 参数。
- PATCH（12-26，GM4）：`none_vote_check --open` 按 u 取书文现址开卡（票上旧址不用，u 不在书文拒开），传 `--expect-u 格号=u`，开完读回核「现址 u＝目标 u」；输出多一列「现址格」。起因：殿本 04/06 册 12 张卡按旧页号开到别的格（ZM 查出，已撤）。
- 页单换包（swap --only-pages）核「人裁晚于定字产物」时只看范围内的页，范围外页的不拦（后汉书 29:126 被 12、110、129 页误拦）；范围内页照旧检查，整册换包不变（补登线，71cfb79e、358c411d）。
- 换包「整列被切没了」闸：旧列的字在同页别的新列里整串（相似度≥0.8）还在，算列号整体平移，不再误拦（后汉书 28:115 按页对齐后书文第 7 列＝包第 6 列；真被切掉的列仍报；补登线 920040c7）。

## [0.8.183] - 2026-12-26

> 发版说明（GM2）：0.8.183 ＝ 0.8.182＋一笔：align-page 漏号修正。0.8.182 及以前的 align-page 会让 □尾格退役掉包里实字格的号，写账前请升到 0.8.183。

- align-page：□尾格的号属于包里实字格时不退役、留给那格；原址号被尾格退役的实字格发新号（后汉书 25:25 5:15 賢、28:115 5:2 六首写漏号）。

## [0.8.182] - 2026-12-26

> 发版说明（GM2）：0.8.182 ＝ 0.8.181＋一笔（补登线）：页单换包的一致检查只管范围内页，后汉书 30 册 10 页等这版。

- 页单换包（--only-pages）的 char/cord 格集一致检查只管范围内页；范围外页的存量不一致只提示不拦（后汉书 30:10 被 30:69:1:22 误拦）。

## [0.8.181] - 2026-12-26

> 发版说明（GM2）：0.8.181 ＝ 0.8.180＋五笔：land 导出目录写成功／失败标记，swap 见失败标记就拒（补登线）；导出（from_pages_json／export_uids）和往返自检跳过账里登记过「重复格，已作废」的格，报告 dup_skipped（补登线，MJ 脉经 5 --only-pages 6 已用 dev 跑通换好）；修 bench 跑崩时留现场的 TypeError（执行机／预检线）；删行闸 ai_hold_guard「删了又补回的行不算删」（只是现在的表里没有缺行时不再记「删了 0 行」，缺行仍照旧挡）。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- 修 bench 跑崩时「现场没留上：TypeError」（#31780、#31805）：循环变量 `out` 把 `guji bench run` 的输出文本顶成了 Path，传给留现场和输出尾事件就报错（输出尾事件还被吞掉）。改名后跑崩单会留 score 输出和 bench-*.jsonl；留现场再出错时事件里带类型、原因和堆栈。
- 导出（`from_pages_json`／`export_uids`）同口径：账里登记过「重复格，已作废」的格不收进 book-text、报告 `dup_skipped` 列明；没登记的缺 u 照旧报错。判断只有一处（`Ledger.dup_cells`）。
- 删行闸：比「现在的名单」与「上一版」之差，删了又补回的行不算删、不用登记；仍删掉的行照旧要登记（GM2）。
- land 导出目录写状态标记 `_export_status.json`（开始先写 failed，成功才改 ok）；`swap book-text` 见 failed 标记就拒并提示重跑 land，没有标记的旧导出只告警（MJ 脉经 5：land 失败后 swap 单跑读到了失败的导出）。

## [0.8.180] - 2026-12-26

> 发版说明（GM2）：0.8.180 ＝ 0.8.179＋补登线两笔：u_map 取号时跳过账里登记过「重复格，已作废」的格并在 stderr 列明、--only-pages 范围外缺号只告警（脉经 5、4 用）；uid-audit 同册同 main 包的 uidsync 单 48 小时内失败 2 次就停交并报（账入了或 main 包换了自然解除；GUJI_UID_AUDIT_BASE_FAIL_N=0 关）。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- 取号（`u_stamp.u_map`，land／待审条目）：账里明确登记过「重复格，已作废」的格（remap-page 行的 why 点名、lineage 有 gone）跳过并在 stderr 列明；没有这种登记的缺号照旧停。`--only-pages` 时范围外页缺号只告警、不挡范围内页（脉经 5:33:4:4b、4:8:9:21）。
- uid-audit 自检：同册同一个 main 包（spec.base）的 uidsync 单 48 小时内已失败 2 次（不管 cv／指纹是否相同）就停交并报，不再循环重交（后汉书 32 第 51 页 #31976／#31990／#31991）；账入了或 main 包换了自然解除。环境变量 GUJI_UID_AUDIT_BASE_FAIL_N／H 可调，N=0 关。

## [0.8.179] - 2026-12-26

> 发版说明（GM2）：0.8.179 ＝ 0.8.178＋Model 线的语料上下文模型（PR 2477）＋cv 钉 v0.12.44。执行机：新模型索引 models/ctx_ngram_v1/index.npz（47 MB）随 cv 模型表由 prepare 的 ensure_repo_models 自动取回；取不回时 cv 的 context_layered 步会报 MissingDependency 停单，不会悄悄少一步；我实测加载 0.6 秒、每次判断约 44 微秒，一册耗时和内存没有明显变化。manager 里 AI 文意判字的 ctx_model_oppose 闸（GUJI_CTX_MODEL_GATE=0 可关）：装的 cv 没有这个模型或索引没取回时，只在 stderr 提示一次「这道没核」后跳过，不拦——跑 land-web／收单的机器请先 guji model fetch。**升级到 0.8.179 的执行机和收单／land-web 环境，起跑步骤里要跑 guji model fetch**（执行机 prepare 会自动取回，收单／land-web 机器要手动；CI 的 dev 测试不 fetch 模型，覆盖不到有模型这条路）。GM3 补了「没核」记录：gate.json 行带 ctx_model 字段，汇总报「没核 N 格」；release_write_guard 也核（传前后文），majority 通道的行没有前后文，这次有意不加。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- MINOR（12-25，Model 线）：AI 文意判字（`text wenyi-batch gate`、`text near-wenyi agg`）多一道只拦不放的闸 `ctx_model_oppose`：cv 语料上下文模型（4b `context_layered` 同一份索引）以 ≥0.99 的把握选同组另一个字 → 不放、留待审。只管看上下文的近形组和混用字组，按刻形录的（刺剌、大太、官宮、侯候）不管。装的 cv 没有这个模型时不拦，stderr 说一次「没核」。`GUJI_CTX_MODEL_GATE=0` 关。依据：中心库已有的 AI 级裁定 7,491 格会拦 36 格，约 15 格确是错的。
- PATCH（12-25，Model 线）：待审原因认 cv 疑问码 `ctx_oppose`（语料上下文强烈反对放行字、字形打平退回的格），归形近护栏 N01。
- 语料上下文模型闸没核时（无前后文／模型没装）在文意批 gate.json 的行里留 ctx_model 字段并在汇总里报数，near-wenyi 汇总同样报数，事后查得出哪些格没过这道闸。
- align-page（补登线，2efeba59）：□尾格退役的号不再被「保留格」留在新账，修后汉书 25:25、28:115 写后 verify 报「既退役又在用」；并加拒绝：计划里同一个号既要退役又留在新账就不写。
- cv 钉升 v0.12.44（CV_PIN；Model）：第四步多一步 context_layered，拦错 ctx_oppose 缺省开，只退不放、不改字、不动人裁，约每册多退 1 格；从 cell_state、char_decide、group_decision 起步骤过期，出过 v0.1 的册不用重跑。

## [0.8.178] - 2026-12-25

> 发版说明（GM2）：0.8.178 ＝ 0.8.177＋两道推库闸（QTW 12-25 全唐文 085／086／102／115 四册待审卡被小文件覆盖的事故，已从备份还原）：待审条目文件里库里原有的卡本地少了任何一张就拒推并列出少哪些（卡挪到本次推库的别的条目文件不算少）；list_rows／ai_notes 逐行日志一个文件一次被删一半以上（≥20 行）也拒推。确要删才加 --allow-delete（硬删人裁另需删单号和批准出处，见 0.8.177）。我审过并回放了 12-11 起库里待审文件的改动：除每天的自动压缩（usage-monitor-pending-compact，保留每个卡 id）外，只有这四册被覆盖。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- PATCH（12-25，QTW）：推库新闸 `pending_shrink_gate`——待审条目文件（feedback/lists/pending/<书>/<册>.items.jsonl）里库里原有的卡，本地文件里少了任何一张（按卡 id）就拒推并列出少哪些（本地文件被换成只含新卡的小文件、推上去会覆盖整册待审，12-25 全唐文 085／086／102／115 四册 222 条被覆盖）；压缩、追加、关卡都保留 id 不误拦；list_rows、ai_notes 两类逐行日志文件一次被删一半以上（且≥20 行）同样拒推；确要删走 `--allow-delete`。
- 待审少卡闸补口（GM2 审）：这次推库在别的条目文件里带着的卡（册文件改名、并册）不算丢；判法仍是「少一张就拒」，加用例钉住。

## [0.8.177] - 2026-12-25

> 发版说明（GM2）：0.8.177 ＝ 0.8.176＋**硬删人裁必须留作废记录**（CV0 12-25）。⚠️ 直接调中心库 /v1/decision/void（作废接口）的脚本，真删（dry_run=false）都要带「删单号」和「批准出处」，原因写进 reason，拼成「原因｜删单 …｜批准 …」；manager 自己的入口（DecisionsClient.void、land-web 两处撤回、ruling_void --ticket／--approval、db push --allow-delete --delete-ticket／--delete-approval）已改好，缺则拒删。记录里不能写会员号、匿名号、cr: 票行号，也不能带裸的长数字（≥9 位）或长十六进制号（≥16 位）；事件号 evt_xx_… 可以，提交号请用 8～10 位短号。Worker 端先只告警，各线换上后 CV0 会改成强制，到时没带的脚本会被拒。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- 硬删闸补强（GM4 复核，CV0 12-25）：闸本身拒票行号（cr:…，里面带投票人号）和裸的长数字（≥9 位）／长十六进制号（≥16 位），不靠调用方自觉；land-web 单格撤回把「能不能删」的检查提到改书文之前（不合格整批不动），删单号改用条数＋id 摘要（`revert:<条数>:h<摘要>`），不放条目原号。直接调 /v1/decision/void 的脚本也要带删单号、批准出处。
- 硬删人裁统一入口（CV0 12-25）：新增 `guji_manager/hard_delete.py`；`DecisionsClient.void` 真删（dry_run=False）必须给 `by`、`reason`、`ticket`（删单号）、`approval`（批准出处），缺任一样、或写了会员号／匿名号，拒删且不发请求；三样拼成「原因｜删单 …｜批准 …」写进中心库撤销留档（decision_void_log.reason）。land-web 的两处自动撤回（pair_undo、单格撤回）带上自动流程的删单号和出处；`ruling_void` 实删加 `--ticket`／`--approval`（缺则一边都不动，events 一侧的 u_void 留档同样记）；`guji db push --allow-delete` 加 `--delete-ticket`／`--delete-approval`，连同操作人记进 imports.actor。有用例钉住：源码里每个真删的 `.void(` 调用都带这两样。
- 硬删闸：evt_cf_／evt_rv_ 等事件号（+16 位以上十六进制）不再被当投票人号误拒；匿名号、票行号、长数字仍拒。
- land-web 自动撤回：整簇撤销的删单号只放条目号不放票行号（票行号带投票人号）；硬删闸拒删（HardDeleteRefused）时不抛出，pair_undo 停在书文改动前并报 stopped，单格撤回报 void_refused。

## [0.8.176] - 2026-12-25

> 发版说明（GM2）：0.8.176 ＝ 0.8.175＋ZM 旧格号重录闸缓存修复，cv 钉升 v0.12.43（CV0：coord_blank 保字、备用本补字按异体归并、缺字体起跑报错、副本缓存隔离；align_ref、cell_state、char_decide、group_decision 起步骤过期，底库仍 b51）。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- PATCH（12-25，ZM）：旧格号重录闸逐册轮流读 human／reader 两级时，整本缓存互相清掉，每册都重拉两遍全书（殿本 31 册跑 5 分钟没完）；改成同一工作区的两份并存、核一次内不过期，47 秒写完。
- cv 钉升 v0.12.43（CV_PIN）。

## [0.8.175] - 2026-12-25

> 发版说明（GM2）：0.8.175 ＝ 0.8.174＋六笔，主要是**对账误关待审卡的修复**（84c4bc6a）。⚠️ 跑对账（guji pending-settle、执行机上 GUJI_PENDING_SETTLE_S）的机器请升到本版；未升前开着对账会把已撤回的落定当落定、误关待审卡。另：出包前检查（罕见字索引，70cdcd99＋7d84f41c）随本版：出包机缺字体、或罕见字索引对不上发布版时会停单并写明原因，GUJI_INDEX_GATE=0 可临时关；存包前再核内容不符不存包。测试改动（79468ab8）只改用例，不影响行为。各线仍请设 GUJI_DATA_SNAPSHOT=0。

- 测试：存包相关 7 个用例（test_pack_purity、test_pack_unchanged、test_products_diff_pack_p5）改用假包，干净 CI 机拉不到发布版向量包也不再红（cv v0.12.41 CI）；出包前检查本身没改、不放松，新增一条单测钉住「拉不到发布版向量包必停」。
- 出包前检查（CV0 12-25）：跑罕见字候选／3c 的单，起跑前核字体齐全（缺的先 `guji font fetch`）、本机罕见字索引版本在 cv 发布清单里；对不上就停单（退出码 2），不再拿残缺字体现建索引。索引备好后再按内容核：条数＝字表−渲染失败字、行向量与发布包差 ≤0.02，否则停单。存包 manifest 记 `rare_index`（版本、各表条数与校验值）。`GUJI_INDEX_GATE=0` 关闭。
- 索引表盘上缺时先从发布版向量包拉取落成（没有 torch 也行）；有字不在包里的留给 cv 现建，存包前再核一次内容，不符不存包。manifest `rare_index.tables[]` 记每张表的条数、校验值、来路（拉取／现建）。
- 新增只读检查 ops/none_vote_check.py：点选页（pick2／refvotes／整簇页）点了『都不是／看不清』后，书文仍是被否的字、又没有开着的待审卡、也没有点选之后的人裁＝漏挂；输入 --events 事件.jsonl 或 --tsv 点选表，--out 出清单，漏挂>0 退出码 3；--open --apply 对漏挂格调 reopen_cards 开卡。reopen_cards 加 note／src 参数。GM4 收票后调用并报警。(GM2 12-25，CV0 代 A20 要求)
- `uid rewrite-from-book-text`：包比书文多的只是空位格（slot<0）不再整页拒；账里有、书文没有、原址仍是包里空位格的号留在原址（不退役不改号），只把框和 cells_sha 换成 main 包的；stat 加「号变」「框变」「包空位格忽略」。(GM2 12-25，后汉书32 p51 第 6 列框比号晚一格)
- 对账（settle_sync，GM4）：判「已落定」时丢掉被更晚的撤回（kind=skip＋retract，同 u、同格键）覆盖的裁定，所有类型一样；此前撤回后的认不出裁定仍被当落定，会误关待审卡（史記 17 张）。已被误关的卡由 GM4 重开。

## [0.8.174] - 2026-12-25

> 发版说明（GM2）：0.8.174 ＝ 0.8.173＋两笔，**取代 0.8.172 的会员票口径**：用户 12-25 20:14:51Z 在 GM4 项目卡上选「所有书都按最新的走」（cmsg_011JpjHKnSssr3vWRrBWnBVd1zyy2ahDqKuEWCisinhzZh），editor／reviewer／admin 会员票与本人人裁不同按时间最新的一票走；读者票、匿名号的票仍不盖本人人裁。比时间用原票时刻（vote_ts），不用行的落库时刻。**0.8.172 别拿来跑收单和 land-web，请用 0.8.174**（执行机派单不涉及收票的照跑）。已按最新票改好的格不退回；0.8.172 期间被拦进待核的票，新版上线后照常落。仍请设 GUJI_DATA_SNAPSHOT=0。

- land-web 比「票与已有人裁谁更晚」改用原票时刻：已有人裁行带 `vote_ts`（land-web 写的人裁、补依据／重写／代恢复沿用的行都带）就用它，没有才用行 ts；原来用落库时刻，用户 10:00 投、10:05 落库，会员 10:02 的票会被误当更早而让位。读者票、匿名号的票仍不盖本人人裁。（GM2 12-25，配合用户 20:14Z「所有书都按最新的走」）
- land-web：editor／reviewer／admin 会员票与本人人裁不同，缺省改回按时间最新的一票走（用户 12-25 20:14Z 选「所有书都按最新的走」，取代 9614674c 的一律拦）；GUJI_STAFF_NO_OVERRIDE_OWNER=1 才一律拦。AI、匿名、普通读者票照旧不盖人裁。

## [0.8.173] - 2026-12-25

> 发版说明（GM2）：0.8.173 ＝ 0.8.172＋三笔：训练标签排除异体字形／磨损污渍勾选格（只影响训练）、跟随格.tsv 最新名单、首次字放行殿本 𨼆。出包前检查（罕见字索引）还差真执行机试跑和第二本书，不在本版。仍请设 GUJI_DATA_SNAPSHOT=0。

- 训练标签（exp/labels）与建字形库同口径：排除勾了「异体字形」(approx)／「磨损、污渍」(no_glyph_lib) 的人裁格；新增 scripts/glyph_mark_daily.py 每日对票／决定事件／book-text 标注三处的标记数（只读，对不上退出码 1）。
- 首次字放行表加殿本 𨼆（只此一字：用户 12-25 19:48:59Z 在 ZM 线答「都同意，选完」，对应 ZM 列的第 1 项「『𨼆』第一次进字形库」）。
- 跟随格.tsv：12-08 cl 批 985 格转查实（b1–b3 932 图块逐块对过），2 格 12-10 sheng 页展示过移出；字形库线确认是最新名单。

## [0.8.172] - 2026-12-25

> 发版说明（GM2）：0.8.172 ＝ 0.8.171＋两笔：①land-web 里 editor／reviewer／admin 会员票默认也不盖用户本人的人裁（ZM，用户 12-25 定）；②basis-supplement 收尾提示改 decision push，from-events 读到决定行格式的文件直接说明。仍请设 GUJI_DATA_SNAPSHOT=0。

- basis-supplement --apply 的收尾提示改成实际写出的文件路径＋`guji decision push <ws>`（写的是决定行，不走 from-events）；`guji decision from-events` 读到决定行格式的文件时直接说明「请用 decision push」，不再报缺 cellKey。
- PATCH（12-25，ZM）：land-web 的「别人的票不盖本人人裁」默认也管 editor／reviewer／admin 的会员票（用户 12-25 定）；不落的票进 slow／待核清单。`GUJI_STAFF_NO_OVERRIDE_OWNER=0` 可关（仅回放对照）。

## [0.8.171] - 2026-12-25

> 发版说明（GM2）：0.8.171 ＝ 0.8.170＋三笔：①开着的待审卡不落 AI 字，对 u 为空的卡也认（按册＋格址匹配；land-web／collect 都读）；②pending add 查不到身份账的格缺省拒绝开卡（加 --allow-no-u 才开）；③basis-supplement 对 ~u 批老事件缺 target.key 的，按 u 到现行 book-text 取当前格号填上（取不到、或页在停落名单就拒收单列，不照抄旧键）。仍请设 GUJI_DATA_SNAPSHOT=0。

- land-web／collect 的「开着待审卡不落 AI 字」对 u 为空的卡也认：open_cards 加 cells 参数，按 (册, 格址) 匹配 pending_live 里 u 为空的开着的卡（全唐文 049 22:9:4 pi_554f51165805 开卡时本机没拉账、没盖 u，原闸按 u 查拦不住）。
- 开待审卡无 u 的源头检查：本机没拉这册的身份账、但中心库 uid_ledger 有账时，pending_items.has_ledger／need_u 也当作「册有账」，开无 u 的卡被拦（原来静默放过：全唐文 049 22:9:4 pi_554f51165805）。要开请先 guji db pull --only feedback/uid/。
- basis-supplement：老事件是 ~u 批（按 u 写的）、target.key 为空时，补依据不再照抄空键——按 u 到现行账取当前格号填上（册前缀跟同册旧键／包目录名），取不到就拒收单列；干跑和真写共用同一道「单字决定 target.key 非空」检查，免得干跑过、`guji decision from-events` 才报缺 cellKey（SJ 史記 12-25）。
- `guji pending add`：身份账里查不到的格缺省拒绝开卡（报「先 db pull --only feedback/uid/」），确实没账的才加 `--allow-no-u`。此前本机没取身份账时会悄悄开成无 u 的卡，对账（settle 只取有 u 条目的事件）与落票都配不上；全唐文 46 张已用 `guji uid items-u --write` 补齐。

## [0.8.170] - 2026-12-25

> 发版说明（GM2）：0.8.170 带 GM3 的通假两对（揚楊、熊能）：只调整文意放行条件，进 non_variant_pairs，没动 registry／GROUPS，没新增混用字组。**不带**：侯候（GM3 12-25 收回，第一遍有 6 格读法与 AI 字不合，等别人重新盲看，过了再加回）、嘗當（只有 1 格，等 CV0 定带不带，发版时没回就先摘）；候/𠋫、侯/𠋫 仍按异体对拦。放行依据：GM3 扫「会多放」格，揚楊 24 格、熊能 18 格共 42 格逐格看图，图上字与 AI 字一致 42、不一致 0（后汉书、全唐文、史記、汉书、三国志，脉经、殿本 0；AI 看图，只决定这两对能不能开，不当单格放行依据；清单 ai-team domain/GM/GM3/四对会多放格看图-1225/）。**康熙、朱楓林集没扫**：这两本书上这两对的新放行路径没有看图核过，书线要用请先自己抽看。另带换包 --only-pages 孤图修复、borrow human+ai 档。仍请设 GUJI_DATA_SNAPSHOT=0。

- PATCH（GM2 12-25）：`glyph_lib.borrow` 的 `scope` 认 `human+ai`（cv dev 289baa2cc 起的借库新档：人裁，再加来源 human、level=ai、准入证据 confirmed=claude_vision 且未撤的刻例）。此前 manager 解析处只认 all／human／human+auto，写 human+ai 会被拒。
- `swap book-text --only-pages`：fig.json 和 fig/ 图片只取范围内页的，范围外页保书文旧的（原先整册 fig.json 被导出覆盖，范围外页有图而 char 没改，F-OV-13 孤图把本地检查拦住，史記 38:65 干跑发现）。
- PATCH（GM3 12-25）：`config/non_variant_pairs.json` 加 揚楊、熊能 两对（嘗當只有 1 格看图、等 CV0 定带不带，GM2 发版时先摘；侯候先摘出，等重新盲看：第一遍读法有 6 格与 AI 字不合，不能算盲看零错）（意思不同，不是同义异体；CV0 字对分类表 12-25 判「通假·异义」「异义」；史記补依据 31 格〔揚 18、能 13〕等这两对）。加后：这四对不再当同义异体拦，多了一条放行的路——「文意附引文＋机器首选也是该字」就能放（整理本同字不够）；同时 揚、楊、熊、能、侯、候 进了通假／异义字表，别的路径上这几个字的 AI 放行／补依据一律要机器首选同字，那一面更严。影响面（CV0 AI 钉清单 12-24 按对数，只读）：已落的 AI 钉格里这四对各为 揚楊 29、熊能 15、侯候 90 格（侯候：全唐文 32、后汉书 32、汉书 12、三国志 7、史記 4、康熙 2、殿本 1），这些格以前被当同义异体「只保留不新放」，现在可按文意＋机器首选补依据；待审里因此变成可放的格没有全库扫过，数不出。AI 级落字按册放行（已按页核过册.tsv：现只有脉经 1–4、6 和殿本部分册），脉经这四对 0 格，所以定时收单不会因此自动落新字；殿本只有 揚楊 2、侯候 1。
注：CV3 的四对看图（AI 看图，只当线索，不是人裁、不是放行依据）只含「只有 manager 拦」的格：GM4 清单 78 格里裁成 70 格（侯 11、候 7、嘗當 6、揚 26、楊 1、能 19），70 格图上的字与书文现字一致，另 8 格没裁成（汉书 7、全唐文 1）；不能当成整体零错。加表后由拦变放的范围可能更大。侯候不受 候𠋫 影响，候𠋫 仍拦。

## [0.8.169] - 2026-12-25

> 发版说明（GM2）：0.8.169 ＝ dev 头摘掉「揚楊、熊能、侯候、嘗當」四对通假（b8edc4b5、91f613df 等，等 GM3 扫完多放格逐格看图零错才带，仍在 dev，**别用 dev 头跑落字**）。要点：①decisions_sync 改用 Worker 变更流 `/v1/decision/changes`增量拉，接口不可用自动退回旧路，GUJI_DECISIONS_CHANGES=0 关；②换包放行 u 闸（GUJI_SWAP_U_LOSS_WAIVE 放行）；③换包原 0 格页自动记待补标点清单；④align-page 并号规则与旧号跳转（写入路仍关）；⑤land-web 同字点名格照写事件、MANAGER_TAG 换 gm4-v168t；⑥切字模型矮格罚分上限 8→4。仍请设 GUJI_DATA_SNAPSHOT=0。

- decisions_sync 改用 Worker 变更流 `GET /v1/decision/changes`（CV0 Worker v0.2.0）：本机记 `chg_epoch`／`chg_cursor` 后，每次只取之后的变更（新增、改动、撤销一次取完，同 id 以最后一条为准，改册名会剔别册旧行），不再整刷读者票、不读撤销留档。首次接入（本机没有游标）：先记变更流 max_seq 当 S，整拉并剔本机多出来的旧行，再从 S 追；epoch 不同、游标早于 purged_upto、游标超过 max_seq 三种情况整拉重来；接口不可用自动退回旧路（rowid 增量＋撤销留档）。`GUJI_DECISIONS_CHANGES=0` 关。执行机每单清缓存仍整拉。小 ws 实测：整拉结果与旧路逐行相等，第二次拉 0.4 秒（整拉 4 秒）。
- 换包「原本 0 格的页」换进新字后标点检查死结：book-text `scripts/punct_pending.tsv`（册路径／页／记于／理由）列出的页不触发「整段漏标」失败、只提示待补；补完仍留在清单里就失败要求删行；`swap book-text` 在这些页自己记清单（`record_punct_pending`），只限换包新进格的页，不整册豁免。检查脚本已推 book-text dev（3fd1309fb2）。
- 换包放行新闸 swap/u_loss_gate.py：书文现行某格的 u 在新包里没有了（账已作废、或账在该格给了别号）就拦整册换包并写 swap_u_loss.tsv（页、旧格、旧u、新包该格的u、类别），不再由 u_handoff 静默补记 gone；旧 u 只是格址挪了不算；放行 GUJI_SWAP_U_LOSS_WAIVE=<理由>。（GM2 12-25 补登线 273 页）
- `uid align-page` 并号规则（CV0／总管 12-25）：书文用了账里已并入别号的 u 不再一律拒——□ 被新框盖住就退役（列进 `-并号清单.tsv`）、没盖住拒；实字顺并入记录找最终号，最终号有效、同页、书文别处没用、位置配得上、书文字＝包字才改用最终号（并列清单），否则整页拒；旧号或最终号上有人裁／读者票／开卡一律拒。写入仍受写闸（GUJI_ALIGN_PAGE_WRITE_OK）管着。
- `uid align-page`：实字改用最终号时旧号留跳转（账行 lineage 把旧号直接记「已并入最终号」，旧号不删、不再分给别的格；清单列出跳转）。写入路仍关。(CV0 12-25)
- 切字模型出切线：矮格罚分上限 8→4，免得「一」并进邻字（CV2 12-25，第五版权重不变：训练料「一」并进邻字 113→12，1,500 列旧料列数全对；考题 870 题 851→852；没训过的四本整册动 25 列、看图 21 列变好 2 列变差；拒用页脉经、后汉书 05 重验仍不解除。数与脚本见 ai-team domain/CV/A22/重新规划切分-1222/第六版增量-1225/；4da83203、a26cec29）。
- land-web `--cell-file`：点名格书文已是这个字时也写事件，判断抽成 `nothing_to_write` 并补回归测试（8b7cdd9a、2bb34d46，GM4）。
- 已复核批登记 QTW 待审压缩批 V-qtw-ref-machine-same-1225（a27950cb）；land-web MANAGER_TAG 换 gm4-v168t（55d7b36a）。

## [0.8.168] - 2026-12-25

> 发版说明（GM2）：0.8.168 ＝ dev 头整体。要点：①字形库入库加两道闸（自动入库与 ops/admit_cells 共用）：首次入库的字（本库一例都没有）只能用户定，有人裁来源的也不例外；跟随格不入库；被挡的只记跳过账、不记已消费，每轮重判；放行表 tools/dianjiao/ai_hold/首次字放行.tsv（ws、字、依据）；脉经 24 字、史記 12 字回放会被挡，字表在 ai-team 之外的项目文件夹 GM2；②admit_cells 改标列「旧→新」，--u 只认人裁级；③刻形／两路盲看通道写 AI 放行事件要带 basis_class（6afa6932）；④字形库自动落库「现在进不去」的不记已消费、入库后读回。

- 字形库自动落库不再把「现在进不去」的事件记已消费（框对不上、待改绑、借库同号、备选切法闸等改记跳过账）；入库后读回库里的字，不符的不记账；admit_cells 加写前备份、读回、首次字拒绝、--u-file。
- 字形库入库加两道闸（`feedback/admit_gates.py`，自动入库与 `ops/admit_cells` 共用）：首次入库的字（本库一例都没有）须在 `tools/dianjiao/ai_hold/首次字放行.tsv` 或 `--allow-first-time`；跟随格名单里的格不当新刻例，名单读不到就报错。被挡的事件只记跳过账、不记已消费，每轮重判，放行后当轮入库。`admit_cells` 干跑列「改标（旧→新）」，`--u` 只认 level=human 的最晚 confirm，写前备份、写后读回。重新带回被撤回的 94f7b2d7。
- 刻形（carved_form）与两路盲看（blind2）通道写 AI 放行事件，现在还要有结构化 `basis_class` 的看图以外依据（文意／全书固定写法／整理本同字／机器首选同字等），只靠看图一律不放、挂网站待审（用户 12-24 13:44 PST「AI 只看图认字不算放行依据」，GUJI-878）。落书文那边本来就拦，这里让写事件也一致；紧急放行 `GUJI_VISION_ONLY_WRITE_OK=<理由>`。（GM2）
- admit_gates 改用 importlib 晚绑定读 ai_hold／consumers／follow_mark，避免 1a23bf9b 把它拉进 30 模块的 import 环（dev 头 test_import_cycles 红，发版时修）。

## [0.8.167] - 2026-12-25

> 发版说明（GM2）：0.8.167 ＝ dev 头整体。要点：①AI 字补 □ 与整理本字／机器首选是登记同义异体对时，文意、多数票不放，挂待审（异体照字形）；②uid align-page（换页图后账和书文按页对齐，**只许干跑**：--write 要设 GUJI_ALIGN_PAGE_WRITE_OK=<用户答复出处> 才写，用户答复前不要设）、uid clean-alias（缺省只列）、uid retarget-into（缺省干跑，同一道写闸）；③land-web 轮询跳过测试书 id。

- uid align-page：--write 在用户答复前拒写，须设 GUJI_ALIGN_PAGE_WRITE_OK=<答复出处> 才写（缺省只许干跑；GM2 12-25，总管令）。
- AI 字补 □ 也守「异体照字形」：放行字与整理本字／机器首选是登记同义异体对时，文意、多数票不算依据，不新放、挂待审（ai_overwrite_hold；用户定口径附出处／过关的机器测量／用户点头明点异体对才放）；补了 AI 不改现字原有的拦（GM2 12-25，CV0 异体对 101 格收尾）。
  回放说明：拿 GM3 异体对放行表 101 格代入新旧闸（整理本字、机器首选取表值）验到了——书文是 □ 的 39 格旧闸放行、新闸全拦；后汉书、三国志全部书文仍是 □ 的 AI 行（共 2,950 格：后汉书 1,424、三国志 1,526）按产物包读整理本字／机器首选**全部没读到包，没验到**，不是 0 差异，两本书的更大范围影响没有验证。
- land-web 轮询（`scripts/land_web_loop.py`）：票表里明列的测试书 id（`zzaudit01`，可用 `LAND_WEB_TEST_BOOKS` 追加）跳过并记一行，不再每轮因「书 ID 不合规」rc=1 盖住真失败；票表数据不动，其他不合规的 id 照旧报错。
- uid retarget-into --write：写前先备份并给出退回命令，写后读回确认并入目标已改（GM2 复审，12-25）。
- 新增 `guji uid align-page`：换页图后账和书文按页一起对齐。按列内顺序＋认字对位（□通配），认「列号整体平移」，给账和书文生成同一份映射（出对照表 tsv、□补字清单、要移的卡清单）；格号变、u 不变。硬闸：一对一、书文每个带 u 的格都配上（公开号一个不能少）、实字变 0、人裁丢 0（人裁＝level 非 ai）、页外不动；书文在用的 gone 号复活回新址，并入别号的拒；缺省干跑，`--write` 先备份再追加账行并读回，书文一侧走 swap book-text --only-pages 用对照表。后汉书 28:115 与三国志 13:141/149 干跑：配对齐，但各有 1–4 个书文 □ 尾格包里没有，整页拒。(GM2 12-25，CV0)
- `uid align-page`：书文 □ 尾格（无字、无裁定、无卡）新包没有对应格时，旧位置中心被已配上的新格盖住就退役该号（清单 `-□尾格退役.tsv`，不拒整页）；有卡、有裁定、位置没盖住或算不出照旧拒（有无字墨要看图，保守不判）。(GM2 12-25，CV0)
- `uid align-page` 改用位置配对（CV0 12-25）：书文 cord 框整页平移（估平移取配对格中心差中位数）后按 IoU≥0.5 一对一配，格序认字只估平移；偏差中位数>4px 整页拒；包字≠书文字不再拒，但框对得上且同列前后格也配上的，书文字不变、进「-字不同待抽看.tsv」；□ 被新框盖住就退役（旧号账没框也用书文框）；一个新框盖住两个以上书文实字格（两字并一框）整页拒。
- `uid align-page` 平移改按列算（CV0）：每列平移量只能接近整页平移或接近 0，两样都不像整页拒；一列锚格少于 3 个时整页平移与 0 两个候选各试一次，只有一个配得上才用，否则拒。新增 `guji uid retarget-into <册> 旧u:新u … [--scan --book-text 仓]`：已并入的旧 u 改并到另一个现行 u；干跑列新旧两边 u 的人裁／用户票／读者票／开卡（按书＋册＋u），有就停；写要过 GUJI_ALIGN_PAGE_WRITE_OK 同一道写闸；--scan 只列并入目标字对不上的嫌疑。
- 新增 `guji uid clean-alias <册> [--page N] [--write]`：别名行（备选切法 view）里已作废的 u 去掉。cv 按 (页, cells_sha) 读别名行、不核 u 是否作废，备选切法状态下的格会借到已作废的号；`remap-page --write` 现在同页一并清。缺省只列，写前备份、追加新别名行（只处理每个 页+view+for_sha 最新那份），写后读回。(GM2 12-25，脉经 4:8、5:33)
- AI 不落格表加 35 行（988g89tszv 册 49，异体对历史放行里未落书文的格；只拦 AI 自动落字，不作废，0efb92d8）。

## [0.8.166] - 2026-12-25

> 发版说明（GM2）：0.8.166 ＝ dev 头整体。要点：①对账结案前核卡格号＝书文里 u 所在格，对不上不结案、记进 cell_u_held（GUJI_SETTLE_CELL_U_CHECK=0 可关；书文章文件读不到就整章不结案，重开对账步前先干跑一轮）；②land-web 格号闸：卡与书文只差夹注后缀写法、书文这位次没有另一半且框同处才放行；③ops.ledger_booktext_check 只读核对；④对账读书文根回退 GUJI_BOOK_TEXT。

- 新增只读核对 python -m guji_manager.ops.ledger_booktext_check --ledger <feedback/uid/<册>.jsonl> --book-text <NN.char.json> [--out tsv] [--pages]：账里每个现行 u 的现格 vs 书文该格的 u，分 suffix／shift1／shift_n／other_col／bt_renumbered／bt_no_cell／bt_no_col／bt_no_page／bt_has_retired；只列不拦，固定列格式（册、u、账现格、书文里该u的格、书文在账现格上的u、类别）。进下一版（0.8.166），不挤 0.8.165。(GM2 12-25，协调者令)
- 对账（settle_sync）结案前核「卡格号在书文里是不是这个 u」：书文这格的 u ≠ 卡的 u、或书文没有这个格号，不结案，记进 `res["cell_u_held"]`（和 land-web 的 `vote_cell_mismatch` 同口径；夹注 a/b 半格不放宽）。要 `GUJI_BOOK_TEXT_ROOT`，没设只在 stderr 提一句；`GUJI_SETTLE_CELL_U_CHECK=0` 关。
- land-web 格号闸细化：卡 `8:21a`、书文 `8:21`（一边有夹注后缀、一边没有，只是写法不同）仅当书文这个位次没有另一半格、且卡的框与书文这格是同一处才放行；a 对 b、框对不上、比不了框一律拦。
- 对账：book-text 根没设 GUJI_BOOK_TEXT_ROOT 时退回 GUJI_BOOK_TEXT（收单 workflow 只设后者，之前对账的书文核对会悄悄不做，7e4792a3）。

## [0.8.165] - 2026-12-25

> 发版说明（GM2）：0.8.165 ＝ dev 头整体。要点：①land-web 落票时票上格号≠书文里该 u 现格号就不落、单列进不落报告、不标已消费（急修，GUJI_LAND_VOTE_A_CHECK=0 可关；史記 640 票、殿本 5077 票近 4 天回放 0 误拦）；②uid remap-page 按明列映射单整页改账（含 !框同格 例外，图路径必须存在）；③出库闸可选排除来源已作废的人裁（缺省关）；④seg model-check 少字列修正。

- 出库闸 glyph_release_gate.check/enforce 加可选 voided_events（voided_events_from_central 读中心库 decision_void_log 未恢复的作废事件）：来源事件已作废的人裁入库不进人裁检查；缺省 None＝老行为，尚未接进 snapshot 调用，等 CV0 点头再接。(GM2 12-25)
- uid remap-page：!框同格 的看图依据图路径必须是存在的文件，不存在整页拒（GM2 复审，总管 12-25）；核过中心库 events 表已无单格裁定行（kind=confirm 全在 text_decision），查人裁只看 text_decision 即够。
- 新增 `guji uid remap-page`：按明列映射单（格号=u／作废 u，必写依据与经手人）整页一次改一页账，占位的号可互换；闸：u 须本册发过且未作废、写后一号一格、书文在用的号不少、作废的 u 无书文／人裁／开卡（按书＋册＋u 查）、书文／账旧字／包字三方一致，任一不过整页拒；缺省干跑，写前备份、写后读回。汉书 33 p2 干跑与映射逐格一致；后汉书 04 p19 干跑被拒（书文第 8 列比包整体错一格且用了作废号，不是单纯改址）。(GM2 12-25)
- `uid remap-page` 明列例外 `!框同格 图=<叠图路径> 看图人=<名>`：书文 □、无任何裁定、**必须看图确认**旧框与新框是同一个字的墨迹（只看重合数不可靠，汉书 31 一格重合 0.53 但新框圈了两字），且邻格重合为 0 或不到一半，才免核该格三方字；缺图路径／看图人整页拒；重合数只作参考，连同看图依据写进账行。复审请看这一条。(GM2 12-25)
- seg model-check：连丢几个字时「少字」每处只算自己的（cf210ade）。
- 新闸（land-web）：票上的格号≠book-text 里这个 u 现在所在的格号，不落、列进「不落」报告、票不标已消费（字档、切分档、事件补落都核；不自动改落到 u 所在格）。后汉书 03:127 卡 u22463 在 7:3、书文里它在 7:2 的口子。`GUJI_LAND_VOTE_A_CHECK=0` 关（缺省开）。

## [0.8.164] - 2026-12-25

> 发版说明（GM2）：0.8.164 ＝ dev 头整体。要点：①basis-supplement 老事件无 level 时以中心库级别为准、book 为空补册号（actor=user 的按人裁、不升 AI）；②换包空码位表要书里明写 no_codepoints 才放行；③stale_check 只读核对；④换包保旧页建目录修复。

- basis-supplement：无 level 的老事件若 actor=user，不借中心库同格 level=ai 升成 AI，一律按人裁看、跳过（GM2 复审 657f662f，总管 12-25）；补测 book 为空而格键册号对不上时不补册号、不放。
- 新增只读命令 python3 -m guji_manager.ops.stale_check <工作区id> <数据目录> <out.tsv> [--all] [--looks 看图.tsv]：用户最晚人裁 vs 在用刻例（CV4 脚本并入）。一律按「书＋册＋u」；整簇带出（via=cluster_follow/cluster_unknown）单列，不下算不算人裁的结论；--looks 给了才判库标＝图／≠图。(GM2 12-25)
- evict_void 撤例作废：同时写 glyph.db 的 evictions 表（push 按 glyph.db 重导 store，只写 jsonl 会被冲掉）并与 jsonl 对账（--db，缺省 store 上一级的 glyph.db）；端到端测试 作废→重导→读回仍在。防重推闸不变。(GM2 12-25，CV0)
- seg model-check：清单加「少字」列，两字并一框也算丢字（94a0a79b）。
- 换包保旧页（kept_old_pages）：out_dir 还没建就写 kept_old_pages.tsv 会 FileNotFoundError，先建目录（12-25 汉书 07 整册干跑发现）。
- 空码位表闸：书里明写「本书无码位表」才长期放行（`config/book_defaults.yaml` 或 `books/<册>.yaml` 加 `no_codepoints: <理由>`，`charnorm.no_codepoints_declared` 读）；读不到、没写一律照拒；单次放行仍用 GUJI_SWAP_ALLOW_EMPTY_CODEPOINTS=<理由>（也同时满足旧的 NO_NORM_REASON 那道闸，不用设两个）。
- basis-supplement：老事件（actor=model、payload 无 level，如史記 11-27 SJ-ai-release）本地认不出 AI 级时，以中心库同格 level=ai 为准，两边都没有仍拒；老事件 book 为空时补写件的册号取格键／anchor／清单行（原先空册号让写前核包整批拒写）；apply 后提示改为 guji decision from-events。

## [0.8.163] - 2026-12-25

> 发版说明（GM2）：0.8.163 ＝ dev 头整体。要点：①collect 的 AI 落字也过开着的待审卡闸（与 land-web 共用 card_blocks_ai，卡最后动作晚于 AI 裁定才拦；AI 时间取裁定库与决定表放行行的最晚者；真数据：卡早于 AI 的照落，殿本 6／脉经 25／史記 12 格属此类，晚于 AI 才拦）；②撤例作废命令（evict_void）与推库闸只放单上、指向真撤例行的作废记录（CV0 核过 cv lookup 与 Worker 不把作废行当新撤例）；③换包「先核再填」清单与对照闸；④pin_level 并入「已作废且无现行人裁」的格（只影响检查与报告读口，GUJI_VOIDED_NONHUMAN=0 可关）；⑤换包读到空的码位归一表就拒跑（换包前先 guji db pull，本书确实没有码位表才设 GUJI_SWAP_ALLOW_EMPTY_CODEPOINTS=理由；只在单测和模拟书上验过，真册干跑由「让换包落地」线跟进）。

- collect 的 AI 落字也过开着的待审卡这道（与 land-web 共用 `land_web.card_blocks_ai`）：卡的最后动作晚于 AI 裁定才拦（殿本 43 u130：AI 12-23 判㕘、卡 12-25 之后动过）；卡早于 AI 裁定、没有卡的格照常放行；读不到卡或读不到 AI 裁定时间就不落、下趟再收。
- collect 开着待审卡闸的 AI 时间取裁定库与决定表 level=ai 事件（含 evt_ 放行行）的最晚者，并按整本书缓存（不再每章重读）；先开卡、后由 AI 放行的正常流程照落（真数据：殿本 6、脉经 25、史記 12 个开着卡的格属此类，晚于 AI 才拦：殿本 120、脉经 179、史記 102）。
- 新：`python -m guji_manager.ops.evict_void`（撤例作废）：按单（ws、刻例号、原撤例时间、理由、操作人）恢复被误停的刻例——不删原撤例行，追加一条带 `restored|void_of=…` 的作废记录；推库闸 `_evicted_repush` 只放行最晚一条撤例行是作废记录的实例，单外撤过例的照旧拦，不必设 `GUJI_ALLOW_EVICTED_REPUSH=1`。缺省干跑、写前备份、写后读回、有一行不对整批拒。
- workspace_ai_pins 并入「事件已作废且无现行人裁」的格（lib_text_check／ruling_hits／machine_audit 等读口按非人裁处理；GUJI_VOIDED_NONHUMAN=0 关）。看图来源(source=vision)的 actor=user 无 level 事件本来就不算人裁，补单测。(GM2 12-25)
- 新增「先核再填」清单与换包闸（`guji_manager/verify_fill.py`、`data/verify_before_fill/<书 id>/*.tsv`，表头 书/册/格号/u/规则/理由/出处）：规则「先核再填」＝清单里现行是 □ 的格，包放行字、待审首选字都不自动落，留 □ 挂待审；「对位同才填」＝新包字等于整理本对位字才落，不同的保 □。已带两张清单：汉书 07／13／29 由 bb6d1f0d41 改回 □ 的 14 格；12-22 整批回退 10 册（汉书 31／33／34，后汉书 02／03／04／05／07／14／32）的 651 格（GM3 清单，其余册来源未查不入）。换包报告 `chars.verify_before_fill`。格式见模块文档，GM3、GM4 读 `read_verify_list`。

- 修：换包（merge）读到空的码位归一表时直接拒跑（原来只在说明里记一句、按字面比继续跑，把只差码位的格当机器改字）。本书确实没有码位表时设 `GUJI_SWAP_ALLOW_EMPTY_CODEPOINTS=<理由>` 放行；collect／land-web（merge=False）不受影响。先确认工作区已 `guji db pull`（码位表在 `config/codepoints.yaml` 与 `books/<册>.yaml`）。

## [0.8.162] - 2026-12-25

> 发版说明（GM2）：0.8.162 ＝ dev 头整体。要点：用户「切坏／认不出／残坏」票之后没重切的格，AI 字不落（land-web 的 68c004b3／8f085ea5 与 collect、换包填 □ 的 08d76e2c＋f0c0f980 两组合起来算；全唐文 land-web 干跑新旧一致落 0 格；殿本 43 册 collect 由 ZM 真跑（带 AI）正常走完、新判断拦 0 格，但 u130 的候选不在这趟里，所以只证明不报错、没证明 collect 里真能拦，该格另用同一函数单独核对只拦 u130 一格；GM4 的那趟因殿本没有新票没有真调到 collect）；重开复审卡与读者意见回写按册取人裁字；列平移闸读备选号；pin_level 新增「已作废」「来源不明」分类（缺省不改变落字，只影响抽检报告）；bench 金标变更重基线放行开关。

- `guji seg model-check`：模型画在空半格上的格不再报漏框（只量格中间一块、按更深的墨色算，让开框线与灰度页的透墨）；康熙一册先看档 117 列降到 38 列，真漏的都还在。
- `guji seg model-check` 同时报整列没有框的页（最外列线之外有整列字、有列窗却 0 字），沿用 `col_leak` 的 `outer_ink`／`check_page` 判据；清单类型「整列没框」进先看，字少的另放，出整页看图；包里缺 border_detect／column_warp 的页写明没查。只告警。
- `guji bench baseline --promote --gold-change-old <旧臂清单>`：金标变更的重基线放行（CV2 12-25）。「不可比」只因 n 相差超 10%、本次金标与基线金标不同、新旧 cv 两臂在同一金标下样本数一致时才升，note 记样本数前后各多少；册集合不同照拒。
- 修：重开复审卡取「现行人裁字」（`review/cands_human.human_chars_by_u`）原来只按 u 查、没带册，别册同号 u 的人裁字会串进卡的第一候选；现在必须带册号（认 '3'／'03'／'003' 写法），不给册号直接拒。补同 u 不同册单测。
- 假人裁标记（包里标 human、中心库／本机事件查不到人裁或 AI 事件）：pin_level 新增 human_pin_keys（text_decision 人裁／确认 reader 的 cell_key＋按 u 经账换的现址＋本机事件）与 UNVERIFIED 类；human_kind 给了 human_keys 时，不在 AI 钉名单也不在人裁名单的格＝来源不明，不当人裁。machine_audit 把它们按机器改字分档并单列 n_human_unverified；human_bind 读回统计单列 human_unverified。没写 level 的旧事件在 text_decision 里是回填后的现算级别（与用户本人同级），不降级。cv 侧口径由 CV2 定（GM2 12-25，CV2／CV0）。
- 事件已作废（decision_void_log 未恢复）且无现行人裁的格＝human_voided：不当人裁、不当 AI 依据（pin_level.voided_cell_keys／human_kind 的 voided_keys）；machine_audit 并入来源不明计数。后汉书 223／汉书 95／三国志 16 格的包内旧 human 标记即此因（批 R-hhs-near-wenyi-1215 等 12-23 被撤，包没跟着改）。
- 列平移闸（fcb1e572）读备选切法的号：shift_run_cells 认 slot=-1 首格并按列内次序比、_coord_ref 备选列换 alt_draft.coord、col_shift_in_dir 起点认负号（GM3 patch，GM2 接手核过：三国志01 215/87/53/242 不再误标，合成真平移照标）。
- `--only-pages` 的导出：并格退役记录（u_retired 里带 into）的目标格不在拼出来的 char 里（并格发生在范围外页），不带进这次落，否则升版检查报「into 在本章找不到」（三国志12 干跑：页 141 的 27557→27556，页 141 不在 47、48 范围）。
- AI 落字各路径统一判断：同 u 有用户切坏／认不出／残坏票、且票后该页没重切的格，collect 的 AI 落字与换包填 □ 也不落（与 land-web 同一函数 `human_follow.nonchar_held_cells`）。
- land-web：同 u 有用户切坏／认不出／残坏票（level=human／reader，不论确认与否）、且票之后这一页账里没重切过：AI 级字不落，留待审（此前只认字票）。
- 非字票闸判「票后重切」改比这个 u 的框（账 boxes，任一数变超过 3 像素或 u 没了才算），账里多一行但框没变不算重切。
- 读者意见落定回写（reader_items.writeback）只记本册的意见，不再只按 u 配，别册同 u 的意见不被带走。

## [0.8.161] - 2026-12-25

> 发版说明（GM2）：0.8.161 ＝ dev 头整体（总管令）。dev 上 94f7b2d7（字形库落库）已撤回，不在本版。cv 钉 v0.12.38。含 GM4 的 land-web 三项（框检查缺省全书：史記／全唐文干跑落字量一格不差，只多拦 2 票；读回「书文已是票字但框不符」会使 ok=false，只是警告，0.8.162 改单列）、换包 --only-pages 与填 □ 收紧、对账放行夹注格等。

- PATCH（12-25，CV2）：`guji seg model-check` 多写一份 `<册>-切线.jsonl`：先看档各列的模型切线，看图认定模型对的列用 `guji seg model-cuts <册>-切线.jsonl --only 册:页:列 …` 直接转整列钉草稿。
- PATCH（12-25，CV2）：`guji seg model-check` 的漏框行，包里其实有格但判成空格的（如汉书正文「日」被当墨团），现址写到那一格并标「判空」、说明里给旗。只看叠框图会误当成「有框、误报」。
- 字形库落库：不满足就不记已消费、入库后读回；admit_cells 备份／读回／首次字拒绝。**已从 dev 撤回（0.8.160 未带）**，待 CV0／CV3 条件齐（auto_admit 首次字闸、跟随格、dry-run 列改标）后重上。
夹注首批 b01（三史 6 格，GM3 最终版表）：批名登夹注格AI放行批、已复核批，6 格登 AI单格放行（页状态戳取账）。CV0 12-25 09:02Z 令，0.8.160 后。
- ai_hold._pack_cell：备选切法列有身份账且账这页现行行是备选切法（cells_sha 切分部分带 @alt）时按 u 取账里的格号（＝包里备选号），不再一律停；册没账或账这页不是备选切法照旧停。三国志 01 215:4 实测 u45241（书文 2a）→包 1a「嶽」。取字／整理本字／字形匹配等读口都经 _pack_cell，一并生效（GM2 12-25，CV4 1159、GM3 b7f79386）。
- pending add 重开复审卡（--recheck，或同格有过落定旧条目自动标复审）：候选字里补入该格现行人裁字（text_decision level=human 最新一条，按 u；放第一个，src.human=1）；读不到人裁（查库失败、认不出中心库工作区）拒绝重开。普通新卡不查。避免点旧候选盖掉人裁（史記 03 114:2:20 u26306 人裁「𬺢」，GM2 12-25，SJ）。
- pending add 新增 --cand 字（可重复）＋ --cand-by 谁给的：手工指定候选字，记明是人给的（cands.by=manual@…，候选 src.manual=1），有手工候选就不再现算自动候选；没给 --cand-by 拒。用于自动候选算不出的格（史記 34 册 u17471、u17515 装／裝，SJ，GM2 12-25）。
- pending add 新开卡并入候选：不再清掉同一刻 _frame_added 打的页状态戳（merge_cands 新参数 fresh），也就不多写一行 op=stamp（doc.cands 原样重复）。原先新卡 page_sha 被清成 None，网站对不回页图（SJ 史記 34 册 pi_91c009705462／pi_6b0f45706205，GM2 12-25）。
- ops.item_reframe 新增 --restamp：开着、顶层 page_sha 为空的条目按 u 取现行框补页状态戳（同时留一份在 doc.page_sha；没框的顺带补框）；条目旧戳与现行不同（开卡后换过切分）的不补、列 _stale.tsv；缺框列 _miss.tsv；缺省干跑、--apply 写＋推＋读回。不动 state／u／候选／卡号，不看有没有票（GM2 12-25）。
### 新增
- `guji swap book-text --only-pages 4,128,139,140`：页单换包。范围外的页按 book-text 现行不动（用 `land_text.restrict_export`），待审首选字也只填范围内；此前页单换包会把页单外的 □ 按待审卡首选字填掉（后汉书29 干跑一次填了 29 格）。一次一册。
- 换包「待审首选字填 □」收紧（CV0／A20 12-25）：只认字形库首位（机器从字图量出的首选）；整理本／上下文／相似字／旧人裁字、〓 不填；有人裁／读者票／AI 逐格裁定、卡曾关闭或撤回、卡带 stale 的格不填；卡保持开；换包出 `fill_first_choice_volNN.tsv`（册、格号、u、字、卡号、来源）和同名 `.keep.tsv`（保留清单格式，可单独撤回）。
- 换包填字清单进 manager 仓：`guji_manager/data/fill_first_choice/<书 id>/fill_first_choice_volNN.tsv`（列：书、册、格号、u、填的字、卡号、卡状态、换包批或提交号）；`swap book-text` 提交后自动并入（同册同格号换新行，没填也写只含表头的文件），要和换包同一次推 manager 仓；读用 `swap.booktext.read_fill_list`（读不到抛错，不当空）。已放入历史清单（三国志14 51 格、史記 844 批卡开着 23 格）。
- GM3 只读工具（text_crops、frame_char_check、ops/pack_vs_booktext）的本机缓存加总量上限（GM3_CACHE_MAX_GB，缺省 4，超了先删最久没用的、在用的不删）与磁盘余量保护（GM3_CACHE_MIN_FREE_GB，缺省 3，不够就不写缓存并提示）；QTW 容器 /tmp/gm3_cache 曾涨到 12G 写满盘。
- 补依据／backing_verdict：待审卡还开着的格，书文现字不算「已落」（换包填的占位），「只保留不新放」两条例外不适用（CV0 12-25）；Ctx.card_open 读 pending_live，读不到中心库当开着。
- 盲判（wenyi-batch／near-wenyi prep）上下文：换包填进 □、待审卡还开着的邻格按 □ 给（--fill-list 填字清单，可多个文件逗号隔开／通配符；--fill-book 书名；没清单用「卡开着且现字＝包里机器首选」替代并读开卡表；--ws 必给，确实不需要才 --no-nbr-mask）；补依据的开卡判断改用 land_web._d1()（原先误用 connect()）。
- 盲判邻格按 □ 缺省读 manager 仓换包填字清单（data/fill_first_choice/<书id>/，swap.booktext.read_fill_list）：按卡号现查卡状态，卡开着／查不到／卡关了但没人裁或 AI 定字的按 □；这册没清单文件但书目录在＝没填过（提示后放行），书目录都没有或表头不对＝停下。
- 这本书在填字清单里还没有目录时：明显提示后按没填过放行，不停；只有清单根目录缺失、表头不对才停。
- land-web 循环：停落名单行数比上次整跑少了（撤停）就不管票号没变、整册重跑；状态里记每册停落指纹（只认减少）。
- land-web 框检查：缺省对所有书开（原只 汉书/后汉书/三国志/脉经）；`GUJI_LAND_FRAME_BOOKS` 可加减（`-书ID` 排除、`off` 只留四本）；读不出的只挡相关格并提示；AI 放行范围（COVERED）不变。
- collect：册没有 ★main 产物包就跳过该册并记「册 N 无产物包，跳过」，其余册照收（`GUJI_COLLECT_NOPACK_SKIP=0` 关）；collect_all 的 rc≠0 报错带堆栈尾。

- ai_hold.pack_cell_id_of_u(ws, 册, u)：唯一的「册＋u→包格 id」换算（只按账 u 取格号，不看书文地址；没 u／没账／读的包非 main／备选列但账页非备选切法 → None）。_pack_cell 在有账时走同一口径；三国志01 215:4 u45241（书文 2a）→包 01:215:4:1a 加测试（GM2 12-25，CV0）。
- 首选字填 □ 要求待审卡的 u＝书文格的 u，不等或缺 u 不填、记进 kept（CV0 12-25：卡和字形库首位都按页:列:格取，同偏一格查不出，备选切法列会错一格）。
- text_crops／frame_char_check 遇备选切法列先不取包（等 GM2 的 u→包格换算函数，CV0 12-25）。
- 读包的工具（text_crops、frame_char_check、wenyi_batch 整理本流、cli_pending 候选）备选切法列按 u 经账换成包里的备选号（ai_hold.pack_id_for，判据同 pack_cell_id_of_u），换不到就停；near_wenyi 只有格号没有 u，备选列不取。

- 终包未盖账现行格检查（`ops/ledger_vs_pack`）：格集并上 row_segment（含空列／空格 kind=blank）；以前只比 cell_shrink 的有墨字块，后汉书29 真换后误报 2,782 格（全是空列 blank 格，账按 row_segment 入号）。
- pack_id_for：册没账保持原行为（按号取，认备选列）；册有账没 u 在备选列才停。

## [0.8.160] - 2026-12-25

> 发版说明（GM2）：0.8.160 ＝ dev 头 2ee48c76 整体（总管令：发版从 dev 头直接切，别人的改动一起发）。要点：三史五组 3a 豁免默认清空（23bf0692），豁免判据缺 img_self／空列表不豁免（a5523163、269d1a98，开关仍全关）；补格前三项检查 ops/cell_add_gate（cb74280c，缺省开，GUJI_CELL_ADD_GATE=0 关）；MJ 指定旧 u 接回 uid/pin.py（GUJI_UID_PIN_LIST，缺省不设行为不变）；人裁「跟随格」标记（缺省干跑）；ops/revert_blank_cells；jobs_cache_dir：试跑／实验配置任务自动用独立缓存目录；94f7b2d7（字形库自动落库）**本版不带**（CV0＋CV3：auto_admit 路径没有首次字闸、跟随格没接，某字第一次入库必须用户定），在 rc 上回退，改好后随 0.8.161（含 CV0 的三处改进：干跑单列「改标 旧→新」、--u 只取 human、写前备份写后逐格读回）。**cv 钉升到 v0.12.38**（CV0 08:42Z：tag 3a526d1d，底库 b49，指纹对 v0.12.37 零变化）。注意：纳兰词 172:6 脏列图的根治在 cv 缓存层（v0.12.38 起读列图核摘要）。

## [0.8.159] - 2026-12-25

> 发版说明（GM2）：GM3 的列平移闸（fcb1e572＋bfbeec4c）：按列判整理本错开一／两格，命中列的整理本字不当依据（只拦「整理本同字」依据，不拦人裁、不改书文）。与 0.8.158 的 9edcdb8e 是并集，补上 9edcdb8e 测不出的真错开列（回放 19 个包目录约 3200 页：三国志 01 215:4、242:8，汉书 18 32:5 命中；另命中 12 列，抽看 5 列确为错开；多拦 143 格）。**这只是把已知的错开列拦住，不等于整理本错位问题已解决**；land-web 请换到本版。

## [0.8.158] - 2026-12-25

> 发版说明（GM2）：整理本整列错开检测（9edcdb8e，纳兰词 v0.12.36 暴露）：本列整理本字当不信，换包把整列算疑，不再把错开的整理本字当依据落字；另登记换图页第二批 a45713fa（全唐文 006–010 B 批 74 页撤停，删行已核已登）。cv 钉仍 v0.12.35。g15、g16 已停用，别再让各书用 g16。

## [0.8.157] - 2026-12-25

> 发版说明（GM2）：紧接 0.8.156 的补丁。**0.8.153–0.8.156 里殿本 AI 批（--from-batch）会在 ai_hold.jiazhu_ai_allowed 崩（事件 ctx 是字符串，AttributeError），请升到 0.8.157**（6691fa11；本版另把 u_migrate、release_write_guard、land 里同类 `p.get("ctx") or {}` 一并防住）。其余：换包补整页时标题后的断段不再被挪走、标题吞整段正文（843f742d，QTW）；删行闸**本版起缺省开**（登记已齐：d957f947、95782fa0、7e25ee77、8cda06e3、bce524b5、c39a0fe9，dev 干跑 0 条未登记；GUJI_AI_HOLD_GUARD=off 可关）；GM4 的 GUJI_STAFF_NO_OVERRIDE_OWNER（缺省关，**要等用户答复 GM4 后才由 GM4 打开，别的线不要自己开**）、land-web 1.x 直推 dev（GUJI_LAND_1X_DIRECT=1，缺省不变）。cv 钉仍 v0.12.35（CV0 12-25 06:37Z：v0.12.36 有回退在查，别退到 v0.12.33）。**各线会话请升到 0.8.148 以上，并设 GUJI_DATA_SNAPSHOT=0**（旧版 db pull 会自动往公开桶存快照，GUJI-888）。

## [0.8.156] - 2026-12-25

> 发版说明（GM2）：0.8.156 ＝ dev 4ba5184c 头整体（含 0.8.154 去掉的两批已复核批 QTW chalou-1225a、殿本 zm-ai-confirm-20261225m）。拼接包标 main 的闸（87071fca＋6601f512）、import 环修（4ba5184c）、GM4 land-web 1.x 直推 dev（缺省不变，GUJI_LAND_1X_DIRECT=1 才开）、GM3 圈号闸更新与取格按 u、held 认 ~u 抄件、停落名单更新。**删行闸本版仍缺省关**（GUJI_AI_HOLD_GUARD=on 才开）：干跑显示 c39a0fe9 删的 170 行按提交号还没登记（bce524b5 不覆盖它），登记齐后改缺省开。

## [未发版]
- 删行已核：登记 bce524b5（停落名单-页撤换图页 616 行；用户 12-25 06:05Z 点头，逐行核对记录见依据）。
- ai_hold.held()：批名带 ~u 的补 u 抄件按老批名认暂不落（原先只还原 ~basis，精确批名的暂不落行会被 ~u 抄件绕过）。GM2 12-25。
- 暂不落AI批次：补回 50b1562d 撤掉的 5 行 R-<ws>-zuzi-ai-*（全唐文／史記／脉经／殿本／siku-zongmu）。held() 先于已复核批，补回后整批挡落字（含已复核批登记的 53 格）；无独立依据的格走补依据或挂待审。GM2 12-25，协调者令。
### 新增
- 拼接包标 main 的检查（`ops/splice_gate`）：`products pack splice` 写 `_splice.json`，存包进 manifest.splice；`promote` 对拼接包要求两边 cv 都是正式 tag、底包就是现 ★main、页单外页文件与 ★main 逐字节相同、页单页人裁 u 拼完仍现行；现场取包重算，`--why` 不放行。
停落名单-u 加 19 格（三史「不落-仅我有 GM3 无」里框对得上之外的格，CV4 12-25 05:46Z）：CV4 重做护栏闸前一律不落；撤行凭 CV4 通知。
- 停落名单-页：补回 164 行换图页 u 待核（c39a0fe9 撤得过早，用户未答复，协调者令），撤停待用户点头后一次做。
- 停落名单-页：撤「换图页 u 待核」行（用户 12-25 06:05Z 卡上答复放开，核对记录见 ai-team domain/GM/GM2/换图页待撤总清单-1225/）；他因停落行不动。
- 取包里的格改按 u（CV0 12-25 1094）：册有身份账时 pack_ref_char／pack_machine_char／pack_candidates／pack_matched_id 取账现行切分里这个 u 的格，取不到 u、账里没有就停，不退回按格号；册没账的书照旧。补依据命令、land-web、圈号错位闸、自审登记核对都走这里。
- 圈号错位疑只认「宋」（config shift_suspect_chars；全书扫描 185 格命中 178 宋、7 格真重复字不拦）；换包 merge_chars 对这类格：书文 □ 不拿包字填，书文已是「○」的原本就保书文（keep_text）。
### 新增
- `GUJI_LAND_1X_DIRECT=1`：land-web 落 1.x 册的网站票定字时直接推 dev（人裁在账、local_check 照旧先过），不再推 `swap/<册>-1x` 分支开 PR；旧 PR／分支状态不再挡册。起因：12-25 CI 令牌没有 createPullRequest 权限，殿本 01/02 册分支留着未合提交、整册被跳过。换包（merge=True）仍走 PR。缺省关。
- 删行已核：登记 c39a0fe9（170 行全部包含在 bce524b5 撤的 616 行内，核对记录与用户 06:05Z 点头见依据）。
已复核批加 3a-exempt-79-1225（三史三依据同字豁免 79 格，CV4 看图核过，CV0 05:45Z 令落）。
### 修复
- land_web_loop：一轮里出现「本轮跳过」（1.x 分支／PR 状态挡着）或书文没推成（pr-needed／push-fail／blocked／local-check-fail）时，不再记成整跑；下轮照跑，不等 6 小时（12-25 殿本 01/02 册修好后 4 格不重试）。
### 新增
- `GUJI_STAFF_NO_OVERRIDE_OWNER=1`：land-web 把 editor／reviewer／admin 的会员票也按读者票对待「本人人裁」——字不同就不落、挂待核（`reader_vs_owner`）。缺省关（现行口径是 staff 票同级、最新为准）；等用户定后再开。
- 删行已核：登记 a45713fa（全唐文 006–010 B 批换图页撤停 74 行；用户 06:05Z 点头范围＋QTW 逐页核＋CV0 复核，逐行核过）。
- 整理本整列错开检测（ai_hold.column_ref_shifts／ref_shift_cols_in_dir／ref_shift_col_of）：一列里机器首选与整理本相差 1–2 格整体错位（纳兰词 v0.12.36）时，本列「整理本字」当不信：pack_ref_char 返回 None（整理本同字依据不收），shift_suspect_cells（换包）把整列算疑。回放 21 个本地包目录（三国志、汉书、康熙、脉经；约 3500 页）0 误报；人为错开第 6 列在三国志、汉书、脉经页上都能识别。GM2 12-25。
- 停落名单-页：撤全唐文 006–010 B 批 74 页「换图页 u 待核」行（CV0 复核点头，用户 12-25 06:05Z 卡上「以后核过的也直接放」范围内）；三国志、汉书不符已看图表的页已在 bce524b5 撤过，本次无新增。
- 列平移闸：整理本整段相对包里错开一/两格（前后两向，同列同 a/b 侧连续≥3 格）时，命中列里的格 `pack_ref_char` 返回空（不能拿整理本当依据），换包时书文 □ 不被整理本字填；只拦不放、不改字，误拦的退待审。机器首选不受影响。
- MINOR（12-24，CV2）：新命令 `guji seg model-check <册>`——用切字模型（第五版，权重按 sha 从 R2 取，要 torch）与现行产物逐列比字框位置，报可能漏框、并字、一字两框的列，出清单（带 u、source_rev、现址框）和左右对照图。读终裁视图（`alt_cols` 列用备选切分）。只是复核提示：不当闸、不改切；目录、职名、表格页不查。
review：`guard_ref_exempt` 加第⑤道条件（豁免重开前置，当前三史豁免仍全关）：char_decide 证据要带非空的 `img_self`（列表，cv #2935 起同图摘自证后的被摘刻例）才可能豁免：旧包缺字段、空列表 [] 都按未判（CV3：[] 不等于没有自证，等它的新标记）；再看摘后首位分（`GUARD_EXEMPT_POST_MIN`，缺省 None＝不设，等 CV3 回放数）。「首位＝机器字」看的是摘后候选，所以不查「摘掉的刻例在不在候选里」（恒真）。（CV4）
land-web：AI 级单格放行（CV0 12-25 07:28Z）。册没登进「已按页核过册」时，可在 tools/dianjiao/ai_hold/AI单格放行.tsv 登单格（书、ws、册、u、字、页、页状态戳、依据、复核人）；只放该格该字、页状态戳（账里该页 cells_sha）没变时，其余闸（框、键、停落、圈号等）照跑。已登三史 11 格。
新增 ops/cell_add_gate：补格前三项检查（包里有这格、框短边≥12 且不是页边线带、框内墨≥6%），缺省开，GUJI_CELL_ADD_GATE=0 关。
- 删行已核：登记 51293d6c（换图页撤停第三批 17 行；用户 06:05Z 点头范围＋CV0 看图后可撤表，逐行核过）。
- jobs：试跑／实验钉的任务单（book_overrides、pin_args、params、glyph_diff、book_code 任一非空）自动用独立缓存目录 `~/.cache/guji-jobs-cache/<书>/exp-<8位哈希>`，不再和常规单共用该书的列图缓存（CV0 令自动、不靠人设；防试跑／实验配置的产物串进常规单的缓存。12-25 纳兰词 172:6 脏列图的真因 CV2 查过：列图不读 seg pin，页戳只比字符串、不核图字节，修法在 cv，由 CV0、CV2 定）。常规单目录不变；
跟随格标记：字段 follow（events payload.follow／text_decision extra.follow）、is_follow()、命令 guji decision follow（缺省干跑；写库要 Worker annotate 接口）、过渡清单 tools/dianjiao/ai_hold/跟随格.tsv。
review/reasons：三史（后汉书、三国志、汉书）形近护栏豁免五组（dt rr wyu yr wm）默认清空，临时全关（CV0 12-25 08:34Z）。等 CV3 剔本格刻例重比、cv 能标出自证后再开回（改 GUARD_EXEMPT_OPEN）；回放仍可用 GUJI_GUARD_EXEMPT_GROUPS。人裁票照常落。
新增 ops/revert_blank_cells：撤书文里空位占位 □，格上挂着标点／实体／分段就整页不动并报出；改完按工作区 id 找书目录跑全量校验，有 HARD 还原。
### 修复
- `pack splice`：换图页（候选原图 sha 与底包不同）拼出的整册包，`_raw_index.json` 里这几页改成候选的原图 sha（后汉书29 128/139/140、三国志12 47/48 要用）。
- 换图页撤停第三批：停落名单-页撤 17 行、换图待核.tsv 撤 12 行（三国志 10、汉书 19 页，CV0 看图后可撤表；保持停落：三国志 01:8、汉书 01:7、11:44–47、18:32 等）。
- ai_hold 按 u 取包里的格：备选切法列（包里首格 slot=-1，和书文主切号差一格）一律停，不按号取邻格（CV4 1159）；等位置映射后再放开。
- PATCH（12-28）：`guji policy near` 显示暂归一组的到期日与出处（读 cv `config/provisional_expiry.json`），过期才列提醒；旧版 cv 没有这个文件时照常出结果，写「没登记到期日」。
- PATCH（12-29，GM）：`uid align-page` 并号时卡随号走：目标号上开着的卡没有读者票、没有人裁就不再拦（卡不在新格的随号挪）；有票、有人裁、旧号上还有开着的卡、卡在哪格查不到照旧拒。读者票另按卡号查一遍。
- 页图上线闸的「总目免书影账」从代码里写死的书 id 改为书性质 `publish.image_path` ＋规则 R-image-sidecar-direct（修 test_no_new_book_id_constants 红）。
- `uid advance --skip-char-suspect`：整页字对不上的页单独停下、逐页列出，其余页照常入账（缺省仍整册不入）；退出码 3。
- 待审卡重挂（`pending remap` 与换书文后自动重挂）改为自己判方向：身份账和书文一致、卡停在旧格才挪；卡跟账而书文落后的不动（等换包）；卡、账、书文三处对不拢的一张都不写。`pending remap` 现在要给书文仓（`--book-text`／`GUJI_BOOK_TEXT`）。CV0 签字前写开关关着，两处都只干跑。
- `guji uid rebind <册> --unmerge --why …`：账里并错的号（记并入、书文还在用）整册批量放回原格；缺省试算。
- `uid rebind --unmerge` 只放回指定名单（`--only <tsv>`，真写必填）里的号；名单外一律不动。
- PATCH（12-29，形近字项目）：文意出题时，候选只给了登记三字组（己已巳）里的两个字，补全整组。
- PATCH（12-29）：`wenyi-batch gate`、`near-wenyi` 加理由核：理由引的是另一个候选字、答的却是这个字，不放。
- MINOR（12-29，形近字项目）：异义字对刻本刻的字与文意不同时，按文意放行、原刻字记校记（用户 12-29 定）。放行事件载荷加 `carved`／`carved_src`；新行为键 `wenyi.correct_carve`（缺省开）；`hold_reason` 对已记的原刻字放过「看图读法相反」「刻形字对」两道；新命令 `guji text jiaoji` 出校记侧表。异体字对照旧按刻形录。
- PATCH（12-29，形近字项目）：文意判字三条写入口统一成一条规则：各路全部同字、全部高把握、没有两读都通／人名地名、至少两个不同模型。多数票（`feedback.majority`）原来收中把握、只写顶层 `model` 时不查同模型，现在都拦；事件 `routes` 带每路的 `both`／`isname`／`model`。
- PATCH（12-29）：`guji text near-wenyi apply` 加 `--route-models A,B,C`（原来只能写一个模型，会被写入闸整批拒）。
- PATCH（12-29）：多数票 `--apply` 把没放行的格也写进 `notes/<册>.jsonl`；near-wenyi 的备注算上第三路。

## [0.8.155] - 2026-12-25

> 发版说明（GM4，用户令自己发）：PATCH。网站「异体字形」「磨损、污渍」勾选落库：事件 `payload.approx`、book-text 标注层 `type=glyph`（`fmt-land`）。land-web 要换这版才认 `approx`；配网站 kaiyuanguji-web #1422（等本版上线再合）。**本版不带 dev 上别人的提交，`GUJI_AI_HOLD_GUARD` 仍缺省关（代码注释写的「0.8.155 起缺省开」不在本版，留给下一版）。**

- 标注层新增 `type=glyph`（`kind=variant` 异体字形、`worn` 磨损污渍，guji-format spec 11 已登记，book-text `annotation_check` 同步）：`fmt-land` 把网站票里的 `approx`／`no_glyph_lib` 勾选按 u 落进标注层（`source=human:web`，以最新一票为准（重投去掉勾选＝撤掉该格人写的同类条目；事件侧 `same_ruling` 对 `approx` 也按「勾了补写、去掉撤标记」；`no_glyph_lib` 事件侧仍不撤，老事件来由杂））；重导（`annotation_export.build`、`preserve_human`）带回旧文件里的字形条目；`human_entries_as_decisions` 只收 frame。史記 01 册干跑待写 2 条、康熙 03/04 无变化。档位：MINOR（标注层新类型）。

- 网站精校卡新增「异体字形」勾选 → 票 `approx: true` → `web_votes.payload_of(..., approx)`／`land_web.vote_payload` 写进人裁事件 `payload.approx`（沿用既有近似字标记，overview#276；只对 confirm／seg_defect）；`same_verdict`／`same_ruling` 已有人裁没标而新票勾了算不同、补写。配网站 PR（kaiyuanguji-web）。档位：PATCH。

## [0.8.154] - 2026-12-25

> 发版说明（GM2）：0.8.154 ＝ dev fefef94c 去掉两批已复核批（QTW 查漏补缺 V-qtw-chalou-1225a、殿本混用字 zm-ai-confirm-20261225m，留下一版）。含：删行闸（a31adce4 等；**本版缺省关**，GUJI_AI_HOLD_GUARD=on 才开——c39a0fe9 撤的 170 行与 50b1562d 撤的 5 行要用户点头登记，登完 0.8.155 缺省开；四批旧删行已于 12-25 05:32Z 经用户答「算」登记）、workspace.yaml 少键拒推、圈号格错位闸（GM3）、3a 豁免按书开放（只三史五组）、补依据拒整理本疑似错位、换图页停落名单更新、网站异体字形勾选写进人裁事件。cv 钉仍 v0.12.35。

- 任务库 bench 单：结果全是 `no_gold`（这本书没有金标）时记 `blocked`「无数据」，不再算成功（CV0 2026-12-23，开关回放里「成功」的单其实什么也没量）。
档位：PATCH。
- 待审原因 N01（形近字护栏）：**按书开放（`reasons.GUARD_EXEMPT_OPEN`：只三史（后汉书 988g25ri0x、三国志 988g44mdch、汉书 988g89tszv）开 dt rr wyu yr wm 五组，其余书全关；ws 认不出＝全关；评测可设环境变量 `GUJI_GUARD_EXEMPT_GROUPS=dt,rr` 覆盖），累计看图与关组办法见 ai-team 3a护栏放宽-1225/分组累计表.md。新增 `review.reasons.guard_ref_exempt(cell)` 豁免——库护栏（conflict／never_match／open_set）命中、但整理本对齐字（equal）＝机器字＝库首位、库第二名与机器字同属登记的非同义形近组（dt 大太、wyu 王玉、rr 人入、kou 國園、wm 未末、yr 一二）时，豁免库护栏（只供判法调用，N01 的 `_near_form` 经 Context.cells_by_id 取邻格）；整理本错位排除（CV0 12-25，GM3 汉书夹注○：整理本少了圈把「宋」对到圈格、机器首选也读宋）：调用方传 `nbrs`（`_cell_neighbors` 取同列同子格前后各一格），任一邻格整理本空而机器字与本格同字则不豁免；千干于子（zy）、己已巳、傳傅（fc）、异体组、lane 疑点格、对位 replace、备选列键对不上的格不豁免；铁形近对降级照算。GM2 的「三者同字仍被拦」可落判法读 `guard_ref_exempt`。证据：三史 guard 拦 144 格＋全三史豁免格随机 100 格，两模型各二选＋开放读共 4 路，100/100 与包字一致（4 格单路异议人眼核过是包字对），大太 76 格零错（CV4 12-25，CV0 令「放宽 3a 护栏」）。
- 放行／不落表删行闸并入 manager（ai_hold_guard）：本地 AI 级落字、换包取拦字表、自审、停落名单取数都走；掉一半整轮不落，掉一成被删行照旧挡，取不到基线＝停落；删行已核.txt 登提交号放行。（GM2，原 GM4 脚本）
- 删行闸：掉一半以上也只补回被删行、不停整轮；只有取不到基线或表读空才整轮停。（GM2）
- AI不落格：加史記 42 册 121:2:8（SJ-ai-release-1127c 事件绑错格，书文「曰」对）。
- 删行已核登记：d957f947、95782fa0、7e25ee77、8cda06e3 四批旧删行（用户 12-25 05:32Z 答「算」）。只限这四个提交，不扩到别的删行。
- 停落名单-页：撤后汉书 23 册 187 页（B 类，CV0 查清是书文停在旧格号、不是错配；不在换图页清单）。
- 停落名单-页：补回 6 行换图页 u 待核（三国志 14:33/86/96/111/126、汉书 35:142，CV0 可撤表里不符>0，说明前不撤）。
- 停落名单-页（**0.8.154 这 164 行仍保留，等用户点头才撤**，rc 里已按 c39a0fe9 的备份补回）：按 CV0 05:35Z 核对清单撤「换图页 u 待核」行 170（史記 157、三国志 8、汉书 5）；其余换图页和他因停落行不动。
- text crops：裁图的字框改走 `pick_columns(cell_shrink.char_index, page_alt_cols)`，备选切法列（char_decide.alt_cols）读 alt_columns；原先读 columns，备选列上框会落到邻格（CV0／CV4 12-25；三史 287 格抽看里 5 格「框落邻格」全是这个）。机器首选、整理本对齐字原本就走 glyph_match_columns／align_ref_alt，不受影响。
db push：workspace.yaml 比中心库里少了键就拒推（脉经 12-25 被推成只剩 id、借库和自动回填配置丢了）；确是要删键设 GUJI_WS_YAML_SHRINK_OK=1。
- AI不落格 补登 claude-zuzi 批未经 GM3 复核的 7 格（汉书 02:172:5:2、后汉书 08/13/16/19/28/29 各 1）。（GM2）
- 放行闸：圈号格错位疑——校记「○」整理本没有、邻格的字被对到圈格上、机器首选也读成同字（汉书 39:60:8:9a、41:147:5:7b、31:87:5:16a）：本格整理本字＝机器首选字，而同列相邻格整理本无字、机器首选读同一字，则两条依据都当不信（pack_ref_char／pack_machine_char 返回 None），留待审。汉书 31／39／41、三国志 01–03、后汉书 01–03 等 36.7 万格实测命中 80 格（全是「宋」），真叠字 1787 格不拦。
- 事后扫描器 ops/dup_opinion_scan：同一条网站意见两次入库、落在不同格（同册同列同格同值同来源、页号差 1–6、u 不同，H-web 批人裁）；只报不改，命中要再比图或参校（根治核查 14.11，ZM）。

## [0.8.153] - 2026-12-24

- uid：整页平移护栏补上「挪约一列宽」的漏口（不平移配上 ≥50% 时也估平移，平移后多配上 ≥15% 就拦）；认领书文旧号（adopt）前核平移、认领后抽字比对，对不上拒写账。

## [0.8.152] - 2026-12-25

> 发版说明（GM2）：**0.8.152**——**各书线注意：换包要用 0.8.152 及以上，`swap book-text` 才会在 lineage/packs/<册>.jsonl 留包切分指纹，旧版换的册 main-audit 的 main_vs_booktext 审计只会报「不知道」。**另：换包收尾加「终包须盖住账现行格」「重影格／空栏」告警（只告警）、`uid advance` 加账字对照闸（阈值 5%）、decision_fill 补 u（换过包／换图页拒补）、补依据机器首选命中本格自己的刻例缺省拒收、换图页停落名单并入 CV0 12-25 清单。删行闸这版没带。

- 新增 `python -m guji_manager.ops.decision_fill u`：给中心库已写决定补空 u（抄写法：原行不动，追加 id~u 抄件；干跑缺省、写前备份原行、写后读回；书文该格 u 与字不符整次拒）。GM2 12-25，KX 康熙 03 册 30 条。
- decision_fill 补 u：按页判页图（账页现行行 cells_sha 全等＋账 u＋框 IoU≥0.98）；`--approved 点头清单.tsv`（事件／点头人／依据）可只跳「页状态戳不同」一条，点头记进抄件 extra.u_fill.page_stamp_waived。
- 新增 `ops/ghost_cells.py`：查包里「重影格」（同页一列连续 ≥6 字原样出现在另一列）和「空栏切成格」（整列空字格合计 ≥30）；`swap book-text` 收尾只告警（结果键 `重影空栏`）。
- 停落名单-页：后汉书 B 类 9 页（页图没换过、u 落到邻格）整页停落，原因「u 落邻格，待 CV0 核」。
- 新增 `ops/ledger_vs_pack.py`：终包 cell_shrink 没有、账里仍现行的格（按「书文在用／可退」分）；`swap book-text` 收尾只告警（结果键 `终包未盖账现行格`）。
- `swap book-text` 落书文时在 `<版本目录>/lineage/packs/<册>.jsonl` 记下据以落的包切分指纹（cut_sha、页数、cv 版本、时间；不写包标签）。新增 `ops/main_vs_booktext`：比该指纹与 ★main 包切分指纹，三态 一致／不一致／不知道（无记录的旧册），例外册见 `tools/dianjiao/main_audit_例外.tsv`。`guji swap main-audit`（按 cord 页产物 sha）加不可靠警告。
- 停落名单-页：并入 CV0 12-25 换图页清单（三国志、汉书、后汉书、史記、全唐文、全上古文），原因「换图页 u 待核」，核页后由 CV0 按页撤。
- `uid advance` 加入账字对照闸（`uid/char_gate.py`）：一页接了旧号的格里，旧字（book-text）与新切分认出的字不一致 ≥12% 且 ≥6 格，整次不入账并列页号。补 12-14／15 换图重裁包按框就近绑号、无字核对的缺口（后汉书 11:201、30:123 等 18 页错绑）。放行：`GUJI_UID_CHAR_OK=<页,页>`＋`GUJI_UID_CHAR_WHY`；`GUJI_UID_CHAR_GATE=0` 全关。
- 停落名单（换图页 u 绑错，CV0 12-25）：basis-supplement 补依据、pending resolve 关卡也按页／u 读停落名单；名单读不出或格式坏时，名单里登记过的书（不只四本）一律不落；收单对名单里所有书生效（原先只四本）。
- basis-supplement：「机器首选同字」若包里命中的刻例就是本格自己（matched_id 与格号同册页列位），缺省拒收（自证不算依据，CV0 12-25）。
- 停落名单（换图页 u 绑错，CV0 12-25）：basis-supplement 补依据、pending resolve 关卡也按页／u 读停落名单；名单读不出或格式坏时，名单里登记过的书（不只四本）一律不落；收单对名单里所有书生效（原先只四本）。换包按 u 套用裁定（load_ai_hold）、settle_sync 结案、换包的已确认错字清单也读名单；名单页上的格不带字／不结案。
- 修：`GUJI_LAND_STOP=list` 模式现在真读 `GUJI_LAND_STOP_DIR` 里的名单（原先读包内旧文件，land-web 取来的名单等于没用）；目录缺文件＝读不出＝名单里登记过的书一律不落。
- 注意：装了 0.8.152，换过图的页仍不许写身份账（CV0 的 PATCH 会补整列平移过半、认领旧号不核字两个口子，这版不动）。

## [0.8.151] - 2026-12-25

> 发版说明（GM2）：**0.8.151**——复审卡不被「看不清／切坏／残坏／空值」票关掉（aed0b161，对账机器 srv-gcp-1 要先装它）、借库旧名别名＋出号核中心库 patch_sha、关卡规则（GUJI_BOOK_TEXT，缺省不启用）与 land 同口径、补依据事件号带内容指纹防撞号、决定写入撞号报错（IdCollision）、框图自检（缺省 warn）、撤排除只认人裁、import 环修复、CV_PIN 升 v0.12.35 且交单预检拒 v0.12.34。decision_fill、uid advance 账字对照闸、删行闸这版没带。

- 换包收尾（swap book-text）再加「账与书文号对不上」页数报告（page_gate.bad_pages，先只告警），防「账发了新 map、书文没跟上」没人看见。
- 借库修复（稾刻例，GM4 核查）：①借库名认旧名别名——`glyph_lib.borrow` 写 siku-zongmu 自动折成 96mid1ogzk（别名抽到 `textid.WS_ALIAS`，land-web、网站收件共用）；②借库在中心库借到 0 行（没有字形库文件）默认报错，不再当空借库（确要空借设 `GUJI_BORROW_ALLOW_EMPTY=1`）；③`guji glyph-db snapshot` 出号时按中心库现行 patch_sha 复核借库刻例图，不一致拒出（`--gate-waive` 理由放行，`GUJI_SNAPSHOT_SKIP_PATCH_SHA=1` 跳过）；新增只读检查 `python3 -m guji_manager.ops.pin_sha_check <工作区> [--pin N|--all] [--root 借库名] [--list N]`，按借库报钉版清单里刻例图与中心库现行不同几条、中心库已没有几条。
- cv v0.12.34 夹注读序有错：交单预检拒用（换 v0.12.35），底库下限 b49 对 ≥v0.12.34 都有效；CI 钉 cv 升 v0.12.35。
- 决定写入：同 id 不同内容必须报错（`submit_many`／`submit` 写后核库里同 id 行，不同抛 `IdCollision`），不再被中心库按同 id 静默吞掉（脉经 13 格）；`decisions_sync.push_pending` 遇撞号把那几条换成带内容指纹的新 id 再交（`event_ids.fp_id`，补依据用同一做法）。
- land-web：落字前加「框图自检」（`frame_char_check.py`，`GUJI_FRAMECHECK=off|warn|reject`，缺省 warn）。AI 级落字（含 --cell-file ai 级）核：要落的字是不是 u **现行字格**的 glyph_match 首选或 align_ref 对齐字（含登记同义异体），两者都不是＝书文格号与现行账错位，reject 时不落、进报告，warn 时只在报告里提示。人裁／读者级不核。三史 599 格（145 页）格号漂移回放：后汉书 38/40、汉书 37/40 旧字被拦，现行格字全过。
- 停落名单-页：后汉书换过页图、u 绑到邻格的 33 页整页停落（CV0 12-25，核清前不按 u 落字；解除由 CV0 按页说）。
- pending-settle：复审卡不再被「没给出字」的新票关掉——看不清（unrec）、切坏（seg_defect）、残坏（damaged）、空值 confirm 都不算答案，复审单保持开着（票本身留着，stats noanswer_kept）；用户明确的结论（not_a_char／figure／nochar_ack）和给出字的票照旧能关。康熙 03:68:3:9b 被看不清票关单的毛病（GM2，KX 12-25）。
- `guji pending reconcile`：没给 --book-text／GUJI_BOOK_TEXT 或读不到书文时，跳过「新单没列就关卡」这一步（只报出来，宁可少关不误关）；配好后重跑即可补关。回放（后汉书 32 册、汉书 33 册、三国志 18 册，当前包＋现开卡）：旧规则共关 114 张、新规则关 76 张、留 38 张，留的全是书文仍 □，没有多关、被关的卡书文都有字。
- land 同口径：`land.plan_book` 的对账关卡前也核书文（读环境 GUJI_BOOK_TEXT 指向 book-text dev 检出；`review/blank_guard.py` 与 `pending reconcile` 共用）：书文仍 □ 的格卡不关，读不到书文整步跳过关卡并打提示。land 带了 --book-text（--text 步）时自动用它，不用另设；没带 --book-text 又没设 GUJI_BOOK_TEXT 才整步不关卡（只会多留不会误关）；核的是落字前的书文（仍 □ 的卡多留一轮，下次 land 再关）；`GUJI_LAND_BLANK_GUARD=0` 可关此检查。
- 撤排除（`consumers._lift_exclusions`）只认人裁有字裁定，AI 有字裁定即使带 `override_human=true` 也不撤（用户 12-24 20:05 PST 取消「让 AI 压过人裁的名单」，GM4 转述；GM3 12-25）。已撤进 retired 文件的行不变。去掉 `_cv` 里的 `ai_may_override_human` 映射，cv 侧同步删 `AI_OVERRIDE_BATCH_PREFIXES`、`-codepoint-unify-`、`override_human` 判断（CV0 改）。
- land-web --revert-file：撤回表可加可选列「批」；落下现字的 AI 事件不在指定批里（或没写批而来自多批）时，整格拒并在输出 extra_void／extra_void_WARNING 醒目列出，加 --void-extra 才一并作废。
- 补依据：新事件 id 末尾带内容指纹（老事件 id＋类别＋AI 字），序号撞号时不再被库按同 id 静默吞掉（脉经 13 格）。
- 补依据 key_from 改键时 page/col/slot 字段一起改（001 重绑 33 格 col 曾留旧列号）。
- 补依据命令：未首发册抄件格键旧（同页同 u 列号差）时，按身份账 u→现行格键，新补依据事件写现行键并记 payload.key_from（SGW 全上古文 001 册 41 格）。
- 补依据读口：level=ai 且有 basis_class 的事件即使 source=llm（event_level 返回 None）也认作 AI 级（CV0 12-25，脉经 187 行）。
- 补依据：补写件 source 改为 basis_supplement，不再带老行的 source=llm（CV0 12-25），原事件 id 写进 note。

## [0.8.150] - 2026-12-25

> 发版说明（GM2）：**0.8.150**——康熙复审卡关单（settle_sync 认无 u 老票）、旧格号重录闸整单连坐、换包首选字与新包不一致不写、□ 卡覆盖检查与换包收尾必做、land-web 读夹注载荷、cv v0.12.34 起底库下限 b49（CV_PIN 仍是 v0.12.33，等 CV0 的 v0.12.35）、三位册号 basis-supplement 误跳修复、basis-supplement 事件 book 空时取册。关卡规则（--book-text／GUJI_BOOK_TEXT）缺省不启用。删行闸仍未带。

- 新增只读检查 `python3 -m guji_manager.ops.blank_cards`：书文里的 □ 格逐格分类（标记／有卡／卡格号错／已落定／无卡，无卡再按卡史「机器关卡／从无卡」与新包「包有字未放行／包已放行书文仍□／包无此格」分），`--cmds` 按包的待审原因分组打出 `guji pending add` 命令；读不到卡不当 0。页单换包后新增 □ 不会自动开卡（三国志 14 全册 □ 423、无卡 300），换包后跑一遍。
- 新增 `python3 -m guji_manager.ops.blank_cards_watch`：「□ 没卡」按册计数并与基线比，涨了列格（换包后、每班 dev→main 合并后各跑一次，先只告警）。人裁／读者票裁定为残损、无字、图符的 □ 不算没卡，另列只计数；`swap/booktext.NONCHAR_KINDS` 加 `not_a_char`／`damaged`（以前只认 figure／fig／unrec／skip／nochar，网站点「不是字」「残损」的裁定被当成没有裁定）。
- cv v0.12.34 起要求语料底库 ≥b49（交单预检 cv_base_floor_check 跟着加下限）。
- 旧格号重录闸加「整张单连坐」：同一张单（extra.request_id）里已有 ≥2 条判为旧号重录，同单其余带 u／确认空的事件也拒（殿本 06:41:3:12：旧事件 rekey 记录断了、认不出更早同票）；殿本 01–06 册按批回放拦 15＝CV0 清单 14＋u21488，史記 2.3 万行、脉经、康熙误拦 0。
- 待审 reconcile 关卡前核书文：`guji pending reconcile` 新增 `--book-text <仓>`（缺省读环境 GUJI_BOOK_TEXT），书文里仍是 □（非图／标记）的格，开着的卡不因「新单没有这格」而关（计入「留（书文仍□）」）；没给书文路径时打告警、行为同前。起因：三国志 14 有 240 格卡被管线按新单关了、书文仍 □，网站既无卡也无字。换包收尾（swap book-text）同时跑 □ 卡覆盖检查，有缺标「未收尾」。
- pending-settle：复审卡配「原始点票时间」时，也认票行 u 为空的老读者票（后来才补 u 的卡）：按（册、格键余段、投票人）配，且票字必须＝事件字；这类配法没有身份证，所以关单前再核三项（make_nu_text_ok，要 GUJI_BOOK_TEXT_ROOT）：卡现 u＝书文该格 u、书文现字＝票字、点票之后该册 book-text 没有「换包｜重放｜swap｜replay」提交；任何一项不满足或读不到＝不关（stats nu_ballot_kept）。有 u 的票照旧只按 u 配。康熙 04 的 42 张复审卡因此能关（GM2，KX 12-25）。
- （补）第③项改为直接比「点票时那一版 book-text 里该格键的 u」与卡现 u，不靠提交说明关键词；关键词（补格｜改址｜改格号｜增删格等）只作保险。
- 换包：写待审首选字时，首选字与新包该格 char_decide 首位不一致就不写、留 □ 挂待审（异体登记对按码位表算一致）；读不到包首位时 seg_* 切分类卡不写。三国志 14 6:2:1 u685 曾写成「普」（包「洗」）。放行 GUJI_SWAP_FILL_TOP_DIFF=1。land --text 同口径。
- land-web：AI 事件载荷里 extra 顶层证据并进 `_ev.p`（同名键以 `_ev.p` 为准，只补缺的键），夹注点名批的 ctx／machine 读得到（c78bf337）。
- 人裁残损／不是字等空值排除（NONCHAR_KINDS），`blank_cards_watch` 按册计数时不把它们算「□ 没卡」（098c065f）。
- 夹注放行批、已复核批、康熙 04 点名批等数据表更新（tools/dianjiao/ai_hold）。
- 修：三位册号的书（全上古文 001 等）basis-supplement 全部误跳——`ai_hold._unlanded_u_ok` 用归一后的册名「1」查 u_map，账键是「001」。新增 `uid.ledger.ledger_book_name(book)`：按账目录里实际的册名解析（原样有账用原样；否则按数值找唯一同号账；同号多本＝册名混用报错不猜），`_unlanded_u_ok` 改用它。manager 里其余自己归一册号的地方（basis_supplement._vol、land_stop._vol、pending_stats.vol_key 等）放 0.8.151 统一。
- 补依据命令：事件 target.book 为空时册号也从格键首段／anchor 取（史記旧事件 395 格误报「u 对不上」）；加两位／三位／空册号测试。

## [0.8.149] - 2026-12-25

> 发版说明（GM2）：**0.8.149**——旧格号重录闸（人裁写入口含确认空）、叠字看图放行表、脉经 6:49 名单与已复核批、换包待审 0 条报警、`guji products pack formalize`、文意盲判存疑闸、衔名页/书名叶按字数出钉、工作流关快照。删行闸仍未带。

- land-web「票字与同列相邻格同字先不落」加叠字看图放行表（tools/dianjiao/ai_hold/叠字看图放行表.tsv，MJ 12-25 提）：已按 u 核过现址框、看图确认是叠字的格登一行（ws、册、u、字、现行框、页状态戳、核框人、依据），u／字／框／页状态戳都对得上才跳这一道，任一变了自动失效；不分票级，只跳这一道，其余闸照跑；表随 dev 取，登了不用发版。
- 人裁写入口（push_pending／submit_events，keep-human、cellvotes write、land-web 都经过）加旧格号重录闸 old_key_guard：同册同 cellKey（含 rekey 链 migrated_from 的旧号）、同字（含登记同义异体，别／別）、批不同、u 不同的人裁已在库＝疑似按旧号重录，拒写并列单（pending 里这几行原样留着、旁边出 .旧号重录.tsv，其余行照写）；keep-human 批的事件没有 u 也不写。开关 GUJI_OLDKEY_GUARD=off|warn|reject（缺省 reject）；读不到已有人裁时整批不写。殿本 01/05/06 册回放 12 条全拦，史記 01–10 册 2.3 万行、脉经 52 行误拦 0。
- 旧格号重录闸连「确认空」类人裁（figure、damaged 等无字）一起管：同册同号、同类空结论、另一个 u 已裁过＝拒写列单；有字与空不互相算同一结论。殿本 01–06 册回放（2.6 万行）拦 14＝有字 12＋空值 2，史記 2.3 万行、脉经 52 行误拦 0。
- 新命令 `guji products pack formalize <册> --label <标签> --accepted-by <谁> --record <验收记录>`：用 --no-main 存的试跑／回放（整册重跑候选）包，验收后转正：写旁文件 accepted.json（验收人、记录必填），换包／land 预检不再报它是试跑包、标 main 不再要 --allow-replay；包本身与 main 指针不动。
- 换包：本册读到的待审条目是 0 条时 notes 里报警（没拉条目文件时「待审保持现字」「待审首选字」两步等于没做，干跑数会和有条目的机器不同）。
- 工作流（collect-all、recompute、cv-guard-auto）env 加 GUJI_DATA_SNAPSHOT=0：用写令牌拉库不再存快照（land-web 已有）。
- 文意盲判上下文存疑闸（ctx_doubt，不送判，原因码 ctx_doubt）：邻近 12 字里书文与整理本相同率低于 0.6（书文占位算存疑；0、±1、±2 偏移取最好的一个，登记近形／同义异体对算相同）就留待审；可比字少于 4 不下结论；没有整理本的书这道闸不起作用；缺省开，GUJI_CTX_DOUBT_RATE=0 关。回放：脉经 3 册、殿本 28 册（含夹注 508）、全唐文 004 册 0 拦；三国志 01–02 册 4.5 万格拦 254（246 个窗口里有 □，余 8）。

## [0.8.148] - 2026-12-25

> 发版说明（GM2）：**加急版：自动存快照缺省关**——可写令牌每次 db pull 整拉后会自动把快照存进公开桶（含会员号字段），现需 GUJI_DATA_SNAPSHOT_PUBLISH=1 才存（e84e06f4，总管令）；请所有线尽快换上。另：tools/dianjiao 名单读不到不再当空表（取 dev 最新、本机检出兜底、都没有就拒落字，71d92755；落字要用检出安装，README 已写）；换包两道闸认 GUJI_PRODUCTS_DIR、读不到就拦（b8d8b835）；事件 u 须与取图格号现 u 一致（2f126882，GUJI-884）；gate_gap 不带线名拒跑、整本拉库降中心库读量（b36d33bf）；db pull 用到快照时来源后缀写 .seed（8214b079）。未带：删行闸、旧格号堵口（0.8.149）。cv 钉不变（v0.12.33）。

- 再加一道（12-25）：事件自带 u 时，必须与取图格号现在的 u 一致（`check_cell(expect_u=…)`），否则不符——旧格号错位的刻例（殿本「刻例改指」205 条号≠址）按此被拦：回放 115 条 u 对不上、78 条旧号在现书文里已没有，共 193/205 拦下，其余 12 条 u 一致（只是号写法不同，如 12 与 12a）放行。
- tools/dianjiao 下的名单（ai_hold 全部、canon_hold、glyph_exclude、cv_floor_by_ws）读不到不再当空表：新增 ai_hold_dir，缺省联网取 dev 最新名单、取不到用本机检出、都没有就拒（land-web 落字、标 main 自动 land、AI 放行、不进字形库、归一表、刻形／搭配守卫、常驻排除、cv 下限都接上）；纯文意字组读不到只告警（内置缺省表偏严）；README 写明落字／标 main／入库必须用检出目录 -e 装的 manager，不用 wheel／旧 seed。
- gate_gap：没设 GUJI_ACTOR（线名）拒跑（退出码 2），来源头写「<线名>/gate_gap」；决定行改成先 level 后册、cache=True 整本按 seq 拉一遍本机筛，不再逐册逐页（12-24 殿本 3,237 万行，GM4 读量报告，GM2）
- 自动存快照缺省关（12-25 总管令）：快照桶公开、史記／康熙／脉经／全唐文四份含形如会员号／匿名号的字段；`GUJI_DATA_SNAPSHOT_PUBLISH=1` 才存，读快照（GUJI_DATA_SNAPSHOT）不动；私有位置就位、CV0 点头后再开。
- 换包路上几道闸「读不到只记一句就放过」改成读不到就不放：异体分类器未验收（pair_clf）闸读不到新包信号时，凡与旧书文不同的包字一律不落、保旧字或 □ 并单列清单（`pair_clf_unread_volNN.tsv`）；排除名单清空旧字检查、保旧页后核编号账、人裁挂空核对读不到或出错时拦换包。统一放行口 `GUJI_SWAP_GATE_UNREAD_OK=理由`（理由必填）。
- 修：pair_clf 与排除名单两道闸以前只看 `<工作区>/products/<册>`，设了 `GUJI_PRODUCTS_DIR` 的机器上悄悄整道跳过；现在两处都先认 `GUJI_PRODUCTS_DIR`。
- **db pull 来源后缀：用到快照时写 `.seed`（GM4 12-25）**：原来 `new`（新机器）排在 `seed` 前，`.seed` 永远出不来，用量日报看不出快照有没有命中（Web 12-24 拆分里 `.seed` 为 0，其实是标签写不出）。现在新机器用到快照写 `.seed`，没用到写 `.new`；`stats.pull_why` 随之可为 `seed`。只改标签，不改拉法。

## [0.8.147] - 2026-12-25

> 发版说明（GM2）：小版。①AI不落格：脉经第 6 册换包新格 236 个（u10546–10781，□ 待审，人审定字后可删；15672c80）、claude-zuzi 批没经 GM3 复核的 7 格（93cfbd94，随这笔一起带进）②停落名单撤三国志 1:102、13:78（用户 12-24 17:04 PST 同意，9b2f9857）③已复核批脉经 V-mj-ctx-1225m 3 格补□（11cb74d1）④补依据命令改调 ai_hold.backing_verdict，不留两份判断（01f7753c）；老事件 book 字段写成书 ID 时从格键取册号（535b5bdc）。⑤打包与配置：config/*.json 等漏进 package-data，装好的包里没有 blank_pages.json（0.8.146 空白页登记在安装环境没生效），现已补；config 每个文件必须进包的测试、auto_land_hold 读不到就不自动落、通假表为空时补依据命令不写（SGW 73ef95a6、GM4 93642d23）；页型写入时查 cv 版本（f1303f8f）。**已知未解（0.8.148）：tools/dianjiao/ai_hold 下的拦截表不在包里，非可编辑安装时静默当空；land-web 是 pip install -e 不受影响。**cv 钉不变（v0.12.33）。

- `guji basis-supplement`：老事件 `target.book` 误写成书 ID（汉书 R-hanshu-gemini-maj-1220，26 册 93 格）时容错：改从格键首段（4 段）或 anchor.vol／book 取册，仍逐项核 u、现字、AI 字；取不出册的单列不写；补写件写正确册号并在 payload.vol_from 注明取法。不改老事件。
打包修复：pyproject package-data 加 config/*.json、*.toml、*.tsv。此前 blank_pages.json、zero_text_known.json、auto_land_hold.json、non_variant_pairs.json、pair_clf_stopped.json 没进安装包（装好的 manager 读不到，0 字页闸的空白页登记、已知 0 字页清单一直是空）。
- 装包缺 config 文件时不再漏拦（SGW 12-25 查出 0.8.146 及以前安装包缺 auto_land_hold／non_variant_pairs／pair_clf_stopped／blank_pages／zero_text_known）：`auto_land_held` 读不到暂缓表＝不自动 land（原来当空表放过）；`basis-supplement` 通假／异义表读不到或为空＝一律不写（原来通假那一条被跳过）；新增 CI 测试 `tests/test_package_config_files.py`：config 下每个文件都必须被 pyproject package-data 收进安装包，逐个比对，不手写名单。

## [0.8.146] - 2026-12-25

> 发版说明（GM2）：小版。①口头更正关单：pending-settle 认「用户口头更正」（evidence.verbal_correction 写全消息号、时间、原话、字才关；0afa9779，KX 康熙 増/增 61 张卡用）；events route 缺省只演练、全入要明写 --all（be860ac5）②无 role 老票缺省不落、本人票照落，网页票非本人匿名号不升 human 并记投票人，拆 voter↔web_votes import 环（2bd3e112、d2898c75、d7ae27df、d02a6595；GUJI_NOROLE_OLD_LAND=1 可放开）③补依据：补写件事件 id 带汉字或过长时改 ASCII 短哈希（65c24c89，SJ 13 格卡在这）；共用判断函数 backing_verdict（干跑工具用）④uid：撤销误退役时别名行同次换号、有待审卡不动、数不符拒写（72bc0811）；故意退的空白页不当空行回退（6b09773f）；拼整册包命令（157a1db2）⑤殿本改现字闸（缺省关，ai_overwrite_wenyi_books 空列表；431f3b4f 等）⑥登记全上古文 001 第 27 页空白页（SGW 1188994a）；停落名单加回三国志 6:112、7:185（3784d09c）。未带：删行闸、停落名单撤三国志 1:102／13:78（9b2f9857）、已复核批脉经 3 格补□（11cb74d1）、补依据命令改调 backing_verdict（01f7753c）。cv 钉不变（v0.12.33）。

- PATCH（12-25，CV0）：网页票投票人不是本人的，事件 `reviewer` 记投票人本身、不再记 sheldon；非本人登记的匿名号票经 cellvotes／pick2 写事件时记 `level=reader`（land-web 此前已如此），不升 human。会员票照旧算人裁（用户 12-06）。已有裁定不动。指纹变更：无。
- guji events route：不给批次名缺省只演练并先列批名条数；要全部路由明写 --all（同 --all-batches）；定时任务（collect）都带批名，无不带筛选的写法。（GM2）
- 拆 voter↔feedback.web_votes 的 import 环（d2898c75 引入，test_import_cycles 红）：本人票判断放到 `voter.is_owner_vote`，web_votes 的 `_is_owner_vote` 转调它。新增 `scripts/install_pre_push.sh`（装 pre-push 钩子，推送前自动跑 import 环检查）。（GM2）
- uid rebind：别名行（alt-view）里的旧号同次换成换回的号（verify 不再报「别名行有主行没有的 u」）；账里该格的号挂着开着的待审卡就不动；换回格数与记下的换回数对不上直接拒写。
- uid advance：账里有意退的空白页（src=retire-blank）的空行不再当 promote 的 0 格行回退（旧号不复活）；史記 12 页误当「被写坏的空行」的教训。
- pending-settle 认「用户口头更正」：事件 evidence.verbal_correction 写全 {msg_id, at, quote, char}（char＝该格字、逐格）才当可靠的时间，缺一样不关；只认人裁级。（GM2，KX 康熙増/增）
共用判断函数 ai_hold.backing_verdict（整理本同字／机器首选同字能不能收，补依据命令、到期干跑、首发检查同用；CV0 定稿：已落＝AI字＝机器首选才「只保留不新放」）；cand_gate 对 near_pairs 晚绑定，修 import 环；干跑工具 tools/dianjiao/auto_basis_dryrun.py。
殿本改现字：AI 文意改书文已有字的五条件闸（ai_hold.wenyi_overwrite_why，缺省没有书开，配置 ai_overwrite_wenyi_books）；「字不同」档按书关（ref_diff_off_books，殿本，仅现字空/□/已是该字、非同义异体非通假）。
- `guji basis-supplement`：补写件的事件 id 必须合决定接口规则（ASCII、≤80）。老批名带汉字或过长（史記 SJ-L4-文意r1~u 等，0.8.145 写 13 格被拒「400 id 无效」）时，id 改成 `evt_h<批名sha1前12位>~basis_<序号>`，同批同序号重跑不变；batch 字段和 supplement_of 照旧指老批，撤批连带仍按它们认。合规的 id 一律不变（已写的不动）；干跑也校验 id。
登记空白页：全上古文 001 册第 27 页（空叶带书签条，看原图确认；#31925 包 0 字页检查）。
- 网站票无 role 缺省不落（`voter.may_land`）：服务端 12-12 起按登录身份写 role，之后无 role 的新票为 0（Web 12-25 答），所以无 role 的老票不再自动落、不能再被批量升成人裁（根治核查 14.6：同来源 2,014 格错率约 1.6%）。要对账落老票的一趟显式设 `GUJI_NOROLE_OLD_LAND=1`（GM4）。已落的老批不回头改。测试 conftest 缺省按 1 跑，`tests/test_voter_may_land.py` 专测缺省。

## [0.8.145] - 2026-12-25

> 发版说明（GM2）：补依据最终口径版。①`guji basis-supplement`：通假／异义字要文意（附引文）＋包里机器首选同字；候选前 4 含异体／通假对字的整理本同字和机器首选同字不收；已落＝AI 字＝机器首选才标 landed_only／keep_only，未落字（含未首发）的不标；通假清单读入时剔除混用字组（己已巳），并拆掉 cand_gate↔near_pairs 的 import 环（ff4031d5、b278f444、76f8261a、5d93d856）②首发闸与换包把 landed_only／keep_only 补记事件按没依据算（b1fa1bfc）③pair_clf 停放名单改中心库 corpus-base 一份（读不到或格式坏＝全部不放、本地只增）并加 120 秒缓存（0cf5ace2、882695d6）④包对书文检查：E3 只排空墨、排除名单格，印章区放行空字单列「E3印章」（191147e7、9e1c37de，只影响告警）。**补依据期限从这版（0.8.145）起算：发出后 48 小时，且不早于 12-26 18:00 PST；「机器首选同字」错率数清前别的书都不要 --apply；已写过的由 GM4 重扫。**未带：删行闸 a31adce4／6e8379c6、殿本改现字闸。cv 钉不变（v0.12.33）。

- 首发闸（blank_unbacked_ai）与换包（unbacked_ai）读 landed_only／keep_only 补记事件：按没依据算，不当新放依据。（GM2）
- 包对书文 E3 不再计空墨（blank_ink）、排除名单格；印章区放行空字（lane_seal）单列「E3印章」：多数真空（殿本抽8、全唐文抽10全空），但盖在字上的会漏（全唐文 106:78 八格实有字）。
- 通假／异义清单剔除混用字组（己已巳等）：共用文件万一带了也不当通假。（GM2）
- `guji basis-supplement` 口径定稿（CV0 12-25 最终）：①通假/异义字（含新加的刻克）：整理本同字、机器首选同字不收新放，要「文意」附引文＋现行包机器首选同字；②整理本同字／机器首选同字：现行包机器候选前 4 含登记异体或通假对字的不收新放；③「书文现字＝AI 字＝机器首选」的已落格（通假表字、候选含异体、同义异体）改标「只保留不新放」：补写件带 `landed_only`＋`keep_only`，闸只认已落字，新放、首发、换包带来的新字一律不认。
- `guji basis-supplement` 收紧口径（MJ 脉经 2 抽样 12-25）：①通假／异义表里的字，整理本同字、机器首选同字不收，要「文意」附引文且现行包机器首选也是该字；②整理本同字／机器首选同字：现行包机器候选前 4 里有 AI 字的登记异体或通假对字的不收。对所有书生效。
- pair_clf 停放名单改中心库全局一份（`corpus-base:config/pair_clf_stopped.json`，同补框排除名单）：`pair_clf_gate._stopped` 读它，读不到或格式坏＝全部不放（不当空名单）；本地文件和环境变量只许再加停放、不许减。`guji pair-clf-watch <书> <册…> -w <工作区> [--apply] [--init]`：读回用户点选后，分类器放行的格被用户点成别字，该字对×书并进中心名单（只增；写前读回、写后读回，对不上就报错），并列出待撤清单；撤由人看清单，不自动撤。可调用入口 `pair_clf_watch.run_watch(书, 册列表, 工作区, apply=…, out=…)` 供定时任务调用。

## [0.8.144] - 2026-12-25

> 发版说明（GM2）：小版，各书线等着用。①脉经第 6 册真换要用：uid 拆夹注半格时细小单画字「一」不再抢走旧字的 u（e793efba）②land-web 读回：书文已是票字、只是账里字旧的不判失败（984b4ef6）③land_stop：夹注半格闸缺省改照落（只查邻格同字），停落名单仍先拦，AI 级仍被「夹注格AI暂停」挡着（2e775a10、cb63fa99，MJ）④uncut_cells 认负槽号与叠格 .N，纳兰词误报 16 格（99409d89）；殿本书级混用字组士土（1f3034f7、7396017d）；pack_vs_booktext 旧包读 seed_admit、不核重复半叶页（f05a338c、e0605ce4）⑤QTW 点选缺口 6 格从不落人裁格名单解除（7e25ee77）⑥夹注半格闸查同号另一侧（4c69a6cf）；页型探测：点名 cover 却识别为官衔页的页报冲突，--swap-cover 改点名为 guanxian（1cfc85c9）。cv 钉不变（v0.12.33）。

- land-web 读回：书文现字已是票字、框和列都对得上、只是编号账现行行记的字旧了，不再算「已同字已落·框不符」（原来记进 unaccounted、ok=False）；改记「已同字已落（账字待更新）」，只计数（res.ledger_char_stale、`<书>.账字待更新.tsv`）、不判失败。框或列真挪了的仍走「已落框不符」。（GM2，MJ 脉经 5 格）
- uid 拆分：旧格（含夹注半格）拆出一个细小的单画字（「一」）和一个大格时，旧号给与旧框重叠明显最大（≥0.3 且 ≥其余 3 倍）的那格，不再给先读的细格（脉经 6 册 11:9、23:5、25:9 加「一」，旧字号被新「一」拿走）。两半大小相当的寻常夹注 a/b 仍先读沿用。
- 书级混用字组（cv wenyi.json layer=book，现登记殿本士土）：落字闸「AI 不改书文已有字」按书名匹配，只对登记的书生效，别的书、没传书不变；专名里的士/土仍留人审（登记 uncertain=human）。
- land_stop 夹注半格闸：「票字与相邻格同字」同时查同号另一侧的半格（a↔b 取反）；停落名单加回三国志 6:112、7:185；注明这道闸不分票级。

## [0.8.143] - 2026-12-25

> 发版说明（GM2）：cv 钉 v0.12.33（底库 b48）。①页型迁移与书名叶／官衔页页面类型（ab65e90、36ba1a0、494190b、20b00a9）②首次导出与换包：没依据的 AI 字一律出 □ 挂待审，换包时书文是 □、新包字来自没依据的 AI 判字，一律保 □ 并单列清单；读不到中心库拒绝首发；首发闸只认下了字结论的人裁（kind=confirm 带 value），「切分不好」之类的人裁不再护 AI 字（1c334b5d、5dda79a9、02fa6e1e、ac243dab）；新命令 blank_unbacked_cli 把包里没依据的 AI 字转待审（缺省只试算）③补依据命令 guji basis-supplement 补写件带齐来源字段，未首发的册也能补，无 u 的老事件单报（f3d21e48、9db0d65f）；**0.8.142 的 --apply 会被拒，请用 0.8.143 起**；期限：0.8.143 发出后 48 小时且不早于 12-26 18:00 PST，另要等「备注有依据、没填类别」那批由脚本补完，两样都满足才开「无依据一律退」；未首发册不受期限，首发前补齐④包有书文没有的检查 pack_vs_booktext E／E2／E3，康熙圈内数字子格误报的修正（95f78dce、55c762ca；这类误报只告警、不挡）。真换包一律用 0.8.143 起的版本。

- PATCH（12-24，CV2）：页型迁移登记表 `KIND_SINCE`：`column_grid`／`juanti`／`guanxian` 自 cv 0.12.33 起认（v0.12.33 tag 已核有对应页型）；钉着更早版本的册迁移时列「待升版」、不改。
- `ops/pack_vs_booktext` 加 E／E2／E3 单格明细（只列、不进命中页数）：放行格（E）、读出字未放行（E2）、包有格没读出字（E3）三类，凡账有号而书文无此 u（退役号除外）的单格都列，一页不到 10 格也列；输出 `<ws>-<册>-<分支>-packbt-E.tsv` 与指标 `PACKBT.CELLS_E`。列首缺字 15 处都是 1 格，原 A 口径（≥10 格）报不出。同时修：账取页末行时不再把 alt-view 备选切法行当现行（它的 map 只有部分格，会把整页多报成账无号）（GM2，总管 12-24）。
- `pack_vs_booktext` 叠格对位：包里一整格 N、账／书文拆成 N.1／N.2（康熙圈内数字十一～十九）或反过来，按子格对上，不再误报账无号（KX 12-24 核 03 的 13 格全是这种）；子格有没落书文的仍报（GM2）。
- 换包不再把 □ 填成「没依据的 AI 字」：书文 □／空、新包字就是该 u 最新 AI 事件的字、该事件没有合法 basis_class、该 u 无人裁／读者票 → 保 □、单列 `ai_unbacked_volNN.tsv` 与说明（⚠ 没依据的 AI 字 N 格）。判断函数与 v0.1 首发 `blank_unbacked_ai` 共用（`launch/v01.latest_ai_confirms`／`is_unbacked_ai_char`），不另写一份；认法按中心库事件级别，不看包里的 channel／provenance（旧包把 AI 钉记成 human）。三国志 14 实测：135 个无依据 AI u，包里同字格 134，其中书文 □ 的 117 格原会被换包填上。有字的格本来就保现字，不受影响（GM2，CV0／GM3 12-25）。
- ai_hold：整理本字／机器首选字的取字核心拆出 `ref_char_in_dir`／`machine_char_in_dir`（纯重构，行为不变）。
- 新命令 `python -m guji_manager.launch.blank_unbacked_cli`：对要换的新包副本做 v0.1 首发同款处理（无依据 AI 字的放行格改 admit=False、pending_reason=ai_unbacked；缺省只试算，`--write` 才改包），再推新包标签、走常规待审单发布才有待审卡（GM2）。
- 换包 booktext 取无依据 AI 字改晚绑定 launch.v01（不拉进 import 环，test_import_cycles 恢复绿；GM2）。
- `guji basis-supplement`：①补写件自己带齐来源三字段（level 照老事件、by=`basis-supplement/<谁>`、channel=script），修 0.8.142 在老 ~u／~r 抄件上 --apply 被严格模式拒（史記 SJ）；干跑也过同一道写入校验。②支持还没首发入库的册：书文里没有这册时改按现行 main 包＋身份账核 u，其他核对照旧，只写依据不放字；提示改为「身份账对不上…」。
- `guji launch v01` 首次导出必做一道检查：包里放行、字就是 AI 事件的字、而该 AI 事件没有 basis_class（也没补过依据）的格，一律出 □ 挂待审（pending_reason=ai_unbacked），报告 `_v01/blank_unbacked_ai.tsv`；本人裁定过的不动，读不到中心库就拒绝首发。起因：cv 把 AI 钉直接当已放行写进包（channel=human，无待审卡），`--blank-open-pending` 拦不住（朱楓林集册 2 实测 181 格）。

## [0.8.142] - 2026-12-24

> 发版说明（GM2）：cv 钉升 v0.12.32（底库 b48）；①只看图闸改认结构化 basis_class，扩成六类，补依据命令 guji basis-supplement 从这版起可用（期限发出后 48 小时，最早 12-26 18:00 PST；撤批连带撤补写批）；通假／异义对：文意＋机器首选同字才放，首选是别的字或读不到包就挂待审，混用字组（已巳等）不算同义异体②pair_clf 通道接入、机器测量改读 CV3 过关清单且只认已落字③列首缺字统一汇报并接进 seg premain、swap main-audit、收尾检查 2g④刻例入库核框闸（CV3 GUJI-884）、CV2 缺列与页型迁移⑤交单预检：v0.12.31 提示换 v0.12.32，≥v0.12.32 要底库 ≥b48⑥推语料钉「读不出 JSON」修正（各书改钉 b48 靠它）⑦land-web 撤 GUJI_AI_PAUSE。

- MINOR（12-24，CV2，GUJI-885 第二部分）：`ops/missing_columns.py` 加口径 F 列首缺字：书文整册对参校本，缺在某列列首。两类分开写：`缺字`（参校多出 1–3 字、前后各 ≥6 字完全一致）、`疑漏切`（书文列首 1 格对参校 2 字、前 ≥6 后 ≥4 字一致，如殿本 94:3:8「御定」；□ 占位不算）。对外函数 `check_head(s, where, R, meta)` 返回 `{checked, why, hits, suppressed, anchors}`，没有参校本或锚点不足 `checked=False`（显示「未核」，不是 0）。排除只记个数：列首留空（列有 `lead_blank`≥2 且参校只多 1–2 字，殿本新条目低两格起书）、固定异文（同册同一条参校多出字串命中：≥2 字 ≥3 次、单字 ≥5 次，不写词表）；已核放行（`HEAD_ALLOW` 单点放行表，写明依据，首条殿本 24:51:1「一」，ZM 看原图列首留空；manager 里没有现成的「已核、不再报」登记，放在代码里随版走）。`load_ref` 没有 `*_wyg_daizhige.txt` 时回退读 book-text 的 wyg-cd（殿本）；`load_book_meta` 读列首留空。TVQ 多一行 `MISSCOL.HEADGAPS`，进告警数、不拦发版。GM2 逐处看原图：三国志、汉书 30 处命中 23 处真缺。回放：殿本改前态 11 册 8 处缺字＋1 处疑漏切（御定）全报出、4 处列首留空排除；殿本现状 99 册只剩 21:225:1 1 处疑漏切（朱色藏书印被切成字格，另线处理）；史記 42 册 0 处（对齐覆盖 ≥99%，是真没有）；三国志 18、汉书 12 处缺字无一被排除。
- PATCH（12-24，CV2）：`ops/page_kinds_migrate`（`scripts/migrate_page_kinds.py` 的内核）按册钉的 cv 版本拦截：要改成的页型册钉的版本认不得（登记表 `KIND_SINCE`，column_grid／juanti／guanxian 未发版＝谁的钉都不认）就报 `pin_old`、列进待迁清单、`--apply` 也不改，等册升版时随同改；`force_old_pin=True` 才无视钉版本。结果里带 `cv_version`。迁移的指纹逐步核不变。
- PATCH（12-24，CV3，GUJI-884）：刻例入库写入闸 `cell_box_gate`：入库的格，字块图的框（cell_shrink bbox_page，备选列取 alt_columns）须与书文现行格框（`cell_at.Vol`）IoU≥0.5，通过时把 u（连册 vol）记进 evidence；回库（`ops/lib_backfill`）不符的不收、单列（`rejected[].reason=box_gate`，stat「框对不上现行格→不收」），同批被核的格≥6 且多数不符整批拒（「框闸整批拒」）；人裁入库（`feedback.consumers`）auto／ai 级不符不收，人裁（用户自己点的）不符记 `evidence.box_gate` 旗照常收，`ConsumeResult.box_gate_bad` 计数。书文里读不到这一册＝未核不拦（单列「框闸未核」）；`GUJI_BOX_GATE=0` 关；`GUJI_ALLOW_EVICTED_REPUSH` 等开关不受影响。
GM2 审后改（12-24）：人裁框对不上时不再只记旗——按字块图的框在同页找唯一对得上的格（`find_cell_by_box`，IoU≥0.5 且领先次高 0.1），用户点的字等于那格书文现字就改绑到真格址入库（evidence 记 rebind_from、u、vol），否则不入库、进「待改绑」清单（事件原样不动）；auto／ai 级不符仍不收。备选切法缺同号框时改问 `cell_at.which_cut`；未核记进 evidence 并在消费摘要里报数，`GUJI_BOX_GATE=0` 关闸时摘要印一句。
- 交单预检：目标 cv 是 v0.12.31（没有配套底库）直接提示换 v0.12.32；≥v0.12.32 而册的语料钉指向的底库 <b48 时给明白报错（不等执行机报 CorpusDrift）。表在 submit_gate.CV_BASE_FLOOR／CV_SKIP，以后升配套底库只改这两处（GM2，CV0 12-24 要求）。
- 异体闸（registered_variant）再问 cv 的 is_variant_hold_pair（cv v0.12.32 的五对 near 白名单：賓賔、宫宮、塡填、宼寇、候𠉀）；旧版 cv 没有该函数时不报错、当不拦。（GM2）
- 列首缺字（口径 F）统一汇报 `ops/head_gap_report.py`：收尾检查新增 2g「列首缺字（对参校本）」、换包（干跑／真换）notes 里各印一行：缺字、疑漏切处数，排除数（列首留空／固定异文／已核放行），只告警不拦、进告警数；没参校本或锚点不足印「未核（原因）」，不是 0（GM2，总管 12-24）。
- 列首缺字同一行汇报也接进 `seg premain`（首次出书没有书文：用候选包 char_decide 字序、未放行格按 □ 对参校本；没工作区印未核）和 `swap main-audit`（对 book-text 现书文），均只告警不影响退出码（GM2，总管 12-24）。
- 列首缺字的参校本自动取：缺 `corpus/*_wyg_daizhige.txt` 时，`ops/ref_corpus.py` 从殆知阁 jsonl 分片现拼（本机没有就从中心库 `GET /v1/files` 取，取不到才印「未核」并写原因）。三国志 7 册、汉书 33 册本机验出的处数与 CV2 回放一致；HEAD_ALLOW 加 7 条看图核过的参校异文（GM2）。
- 机器测量用于同义异体改读 CV3 过关清单（pair_clf_gate，唯一一份），删掉读 config/groups/pair_clf.json 的另一份名单。（GM2）
- 异体分类器 pair_clf 通道（cv dev 988b3b65）接入：按机器放行对待（不是整理本同字依据，不入刻例）；冲突待审卡带分类器字／整理本字／库首位三个候选并有一句人话（pair_clf_note）；放行抽样自成一层。
- `guji db push` 推 `config/corpus-pack/pins/<册>.json` 报「读不出 JSON」：`pins_append_only` 读的 `source_files.raw` 是整文件 sha256 指纹不是正文。新增 `workcopy_only.central_file_text`，按 `source_files.tbl` 指的表取正文（`files` 整文件含 R2 原文、`file_chunks` 拼块），取回后核整文件 sha256；取不到或 sha 不符就拒推并写明原因，「只许追加」的检查不放松。`corpus_pin_gaps` 同样改走这个函数（之前读到指纹按空账放过，现在真正核）。纳兰词 01 册真数据只读干跑：追加一行放行，改旧行拒推。
- 只看图闸改认六类 payload.basis_class（文意、全书固定写法、整理本同字、机器首选同字、机器测量、用户定口径；常量取 basis_class.py）：有没有依据只看这个字段；整理本同字、机器首选同字由闸自己从现行包按 u 取现址读来核（不信事件自称的 ref／machine），整理本同字只认同一个字；用户定口径要附出处；前四类对同义异体无效，用户定口径（附出处）有效，机器测量只认 pair_clf 名单内的对（现为空）；通假对仍须机器首选同字。补依据事件的批名「老批名~basis」按老批名认已复核批和暂不落名单，user_nod 认 supplement_of。
机器测量只认已落字的格：书文现字≠AI 字时，除非这本书这一对过了 CV3 过关清单，否则留现字挂待审（含 GM4 补写的 landed_only 事件，户／戸 33 格只对已落字不退）。
- 按页核：带「.」的圈内数字子格（如 27:7:5.1／5.2）按父格核：父格要在现包里且非空，子格合框与父格包框 iou≥0.5，否则仍算没过（KX 康熙第 3 册 26 格）。
- 通假／异义对（解懈、渴竭、醫翳、薑姜、齊齋…）0.8.142 完整做法（CV0 12-24 22:29Z）：AI 字在这些对里，文意之外机器首选也必须是这个字才放（ai_hold.tongjia_hold）；首选是另一个字、读不到首选都不放；整理本同字不算依据；落字闸（land-web）、收单、自审三条路都过；已巳等混用字组不受影响；清单优先读 cv config/dicts/non_variant_pairs.json（cv v0.12.32 起），读不到用本仓那份，再读不到偏严。同时补认 pair_clf 通道（bench/release_sample 单列一层）。
- 新命令 guji basis-supplement（CV0 12-24 令，GM4）：给 AI 级事件补依据 basis_class（六类，常量见 basis_class.py），缺省干跑，只追加同字同级新 confirm（带 supplement_of），不改字、不盖人裁；整理本字／机器首选从现行包核；同义异体按类别拒收（机器测量过 pair_clf 清单、用户定口径附出处除外）；写前备份写后读回，可重复跑。
- 撤批连带撤补依据补写（ruling_void：撤老批名／按 id 撤时 supplement_of 指向的补写事件一并撤，干跑单列 drop_linked_supplements；直接撤「老批名~basis」只撤补写）；basis-supplement 登记进反馈步骤；机器测量用于没过清单的同义异体（户/戸 类）：只收书文现字已是 AI 字、分类器版本／概率／核数表三样齐的，记录带 landed_only 不放新格。
- 异体字对分类器放行通道 pair_clf（cv 988b3b65）接入：新增 pair_clf_gate（验收只读 CV3 过关清单（cv 仓 config/groups/pair_clf_passlist.tsv，缺省关）；考题≥30 零错、合并上界≤1%、认权重指纹、停放名单 GUJI_PAIR_CLF_STOPPED）；验收前 pair_clf 格按待审——机器改字抽检单列 E 档、对包不算已放行、字形库对账归 pending；pair_clf_admit_conflict 归异体类待审原因；字形库回灌仍由 released_by_pair_form 挡（CV3 口径）。未登记通道名仍一律不放（GM4）。

## [0.8.141] - 2026-12-24


- `guji seg model-cuts`：加「某版模型不许用的页」清单（`model_cuts.NOT_FOR`）。第五版切字模型在后汉书 05 册 213–225 页（曆志）会并格、丢小注，拿它的切线转会逐列拒转并提示用第四版；`--alt-table` 改为必须同时给 `--model`（CV2 2026-12-24）。
- `guji seg model-cuts`：一段小注从头到尾只有右行（左边没字）时，写法跟现行产物同一位置的格走：现行是单行小注 `jiazhu_solo` 或整字，就写 `jiazhu_solo`（格号不带 a）；现行是右半格，就仍写右半格 a。这样人裁和字格号都挂得住。与上下整字的框略叠（不超过矮格四分之一）时在叠住处正中分开，以前整列拒转（CV2 2026-12-24）。
- PATCH（12-24，CV3）：人裁入库里 level=ai 的事件，若没有看图以外的依据（payload.basis 文意类、`ref`＝整理本／参校本字、`machine`＝机器首选字且不是易混对；basis 缺失、basis 只是 vision／carved_form／blind2 等纯看图的一律按没有算），不再进字形库当刻例（用户 12-24 13:44 答「AI 只看图认字不算放行依据」，CV0 21:53Z）。书文照常按原规矩落／待审；有依据的记进 `evidence.ai_basis`；缺省开，`GUJI_AI_VISION_POOL=0` 恢复旧行为；`ConsumeResult.ai_vision_pool` 计数。只管新增，库里已有的 level=ai 刻例不撤。回库（lib_backfill）读的是 cv 机器通道，不受影响。
- PATCH（12-24，CV3）：放行格回库（`ops/lib_backfill.select`）不收 cv 第 7 步 `pair_form`（异体分类器）改过放行字的格（`evidence.pair_form`）：分类器自己的判断不能当刻例再去训练、佐证它自己（CV0 12-24 22:11Z）。不管伴字出没出现、通道是什么一律不自动入库，进待核池报告（`variant_ref_pool`）；`pair_form_review`（只送审、没改字）的格不受影响。人裁入库另走原路。
- 新增 `python -m guji_manager.ops.ai_gap_daily`：每日只读查「AI 放行却漏落」——AI 决定行所在格书文是空位、且批已登已复核批；按现行规矩剔停落名单、暂缓册、已撤／暂不落批、书文已有别字、未登已复核批的；没有漏只打一行「无漏」。（GM2，用户 12-24 同意每天 8:41 洛杉矶跑）
- collect 的 AI 来源标签分依据改严（GM2 12-24）：只有收单自己生成的「AI文意/…」才按文意，写成「AI文意」没斜杠、别的 AI 来源、读不出的一律按看图从严（CV0：读不到依据就按只看图）；`collect.ai_basis_of_src`。
- 自审／AI 闸读包核对：`pack_ref_char`／`pack_machine_char` 读的本机 `products/<册>` 必须是中心库现行 main 包原样——`.pack.json` 标签等于中心 main 标签、取回后一页没再跑过（摘要对得上）；副本包、旧包、读不到标签或读不到中心 main 一律拒收（返回空，当不信）。脉经开自审要等这版（0.8.141），别用 0.8.140 开。
### 新增
- `jobs/readonly.py`：只读对照单判据的影子判定（按 spec 展开的步骤求写入面，不信单子声明；只读＝只写本机和新包名且包名同册唯一）。只有函数和测试，没接入派单，也没改同册互斥索引（给生产库改唯一索引要用户另点头）。
- 用户点头的逐格例外（GM3 请求，CV0 12-24 21:51Z 定）：`tools/dianjiao/ai_hold/用户点头放行格.tsv`，一行＝事件 id＋册＋u＋AI 字＋书文现字（写 * 才不限）＋批名＋卡评论号；任一项对不上就失效，不用批名前缀通配。只免「AI 不改书文已有字」这一道；登记的同义异体对要该行「异体对放行」写 1 才放；「AI 只看图不算依据」照拦。land-web 放过时打印「用户点头例外」行。首批 76 行：殿本 4 格（84:59:1:3 尤→允、51:11:1:7、50:199:8:5 官→宮、01:26:8:16 徧→遍［异体对］）＋汉书标题 72 格（书文不在 dev，现字不限）；殿本 64:204:9:9a 不放。
- PATCH（12-24，GM3）：`ai_hold.registered_variant` 不再把通假／异义当同义异体：混用字组内字对（已巳）不算；新增 `config/non_variant_pairs.json`（解懈、渴竭、醫翳、液掖等 18 对，出处 MJ 重算表）不算；登记表 variant 组与 variant_pairs_extra 仍拦。界线：同义、只是写法不同才算同义异体（CV0／协调者 12-24 22:14Z）。
- 自审接包（GM3 12-24）：pack_ref_char／pack_machine_char 按 u 取书文现址对到现行产物包的格（夹注 a/b 同一把尺，u 与格键对不上、包里没有一律不信），读 align_ref 整理本字、glyph_match 机器首选；机器首选同字算独立依据；依据说明含「文意」「全书固定写法」的不算只看图。
- PATCH（12-24，ZM 根治核查）：`guji decision from-artifact` 加 `--expect N`（点选页导出条数，表行数对不上拒写）和写后逐条读回（库里没有或值不符就退出 1 并列出）；点选页「点了没写进决定表」（康熙 03 漏 18、殿本 7 格）此前没有任何对账。
- PATCH（12-24，ZM 根治核查）：收单停摆告警——`collect_gate.py check` 发现「有票欠收、距上次跑通超 COLLECT_STALE_HOURS（缺省 4）小时」就打 ::error 并设 stale 输出，collect-all.yml 新步骤开／追加 issue「收单停摆 <书ID>」（12-24 殿本收单连败 6 小时没人发现）。
- 新增 `python -m guji_manager.ops.norm_conflicts`（ZM 根治核查）：加归一键前扫「用户最新人裁字＝键、书文现字＝值」的格（用户点键形会被当没改动不落字）；殿本现表回放 16 格（删5 妃5 岀2 真2 內1 屛1，与 12-24 核查一致）。
- `guji cell at` 认备选切法：`--products <产物根>`（每册目录含 cell_shrink/、char_decide/）给了，就按这一列收尾定下的切法（alt_cols 用 alt_columns 的框，否则 columns）核书文 cord 框，结果新增「切法」列（主／备选）；两份框都对不上（IoU<0.5）按「核不上」报原因，不猜。没给产物目录时「切法」写「未核」，行为同前。注意 cell_shrink 的 x 与 cord 的 x 方向相反（x_cord＝页宽−x），已按页宽翻转。Python：`Vol.products` 设了产物目录，`locate` 同样返回「切法」。
- `guji uid anchor-fill --ai`：补框排除规则读名单文件（`<工作区>/config/anchor_fill_exclude.json` 或 env `GUJI_ANCHOR_EXCLUDE_FILE`：batches 批名／前缀*、events、books），已作废事件一并排除；排除的和「无框无 u 的 AI 事件」在干跑结果里单列（`排除`／`无框无u的AI事件`）并写进 `-o` 文件，一律不补、退回待审（GM2，CV4／CV0 12-24）。
- `uid anchor-fill --ai` 的排除名单改读全局一份（中心库 `files` 表 ws=`corpus-base`、`config/anchor_fill_exclude.json`），对所有书生效；过渡期 env `GUJI_ANCHOR_EXCLUDE_FILE` 指本地合并文件；读不到仍拒写（GM2，CV0 12-24）。
- col_gate「丢字」不再把版框上下黑条的残边（列框伸进黑条、黑条被刷淡毛糙）当成丢字：①的抹条在纵向多放宽 41 像素，只用于丢字判定；全上古文 023 整册新包上 dropped 69→26，被收掉的逐条看图都是黑条（剩下的是 p172 整页末行、p114 行首字等，看着是真没接住）。col_missing（书口／框外窄条）未改。
- col_gate 整册扫描（scan_book，整册时缺省开）新增书口带排除，三个条件缺一不可：条窄于本页列宽（≤0.9 倍）；该页列数达到册 yaml 的 expected_cols（没写就一概不排除）；同一位置（左右各自聚类，x 容差 0.7 条宽）出现在 ≥6 页且 ≥5% 页。每页同一位置漏同一列的（列数比版式少一列）全报，有测试。排除了哪些页、什么位置，命令行 `python -m guji_manager.ops.col_gate <册> [--pages …]` 直接印出来，scan_book 可传 `excluded=[]` 取到明细。023 整册（expected_cols=13）：左侧书口带 40 页排除。
- col_missing 判据补两处：①找版框线改取最外一条（窗 1.3 倍列宽内）。最边上一列漏切时，原来取最靠内的，里侧界线贴着最外一列，漏掉的整列被划到「框外」而检不出；②判带时先把近邻的墨带合上（0.25 倍列宽），一列字的留白不再把整列断成两截。后汉书15 整册模拟去掉 40 页的一列：检出 26→34/40，该册基线仍是 2 条；剩下 6 页里 4 页是本来就低墨的短列（<0.75 中位列墨量），2 页是左边列。
- 自审／收单「不算只看图」改只认结构化字段 basis_class（文意／全书固定写法），说明文字不再参与（GM4 实测子串漏洞）；registered_variant 先排混用字组、再排通假（non_variant_pairs 每对写出处，薑姜、齊齋依据不足已拿掉）；测试夹具替身遮住真函数的两条红已修。
- 对账（settle_sync）认结构化 basis_class，与 land-web 同口径（GM3 58bf417f 的补漏）。
- 0.8.141：通假／异义对（non_variant_pairs 清单各对）整类照旧当同义异体拦，只放混用字组（己已巳等）；带机器首选的放法放 0.8.142（CV0 12-24 22:29Z）。

## [0.8.140] - 2026-12-24

> 发版说明（GM2）：①**AI 只看图认字不算放行依据**（6d5cfaf4、1609baac，用户 12-24 13:44 PST A20 答，CV0 转述；类别表只许加严，对账也认，不关卡）②AI 不改书文已有字合成闸（9f5f8e63、fe7effe6、57392c12、bd60d154、378a2647＋晚绑定）：collect、land-web、自审走同一个 ai_overwrite_hold，登记同义异体先拦，己已巳组内放开；ai_overwrite_hold／plan_edits 新增 book 参数 ③AI 级落字按册判断，只有账按页核过的册放行（现只有脉经 1–4、6）④匿名老票按号挡（d22a2b62）、看图确认放行表（228d6663、b51a38a7）、夹注半格／邻格同字闸 ab_blocked（只对汉书、后汉书、三国志、脉经生效，其余书返回空）⑤补框认备选列（a058c49f，只会多拒写）、补框排除名单（174173f0、0f9c2b5f）⑥launch 首发判停：参校本未对齐只算待审（58c0fc08，用户 12-24 13:45 PST）⑦收单坏事件不再停整本；premain 过小格；#2431／#2433；owner_ids 内置名单。**缺省关：页图不另存（3db81aed，GUJI_PAGE_SOURCE_ONLY=1 才开）、自审 GUJI_SELF_REVIEW、GUJI_JOBS_REQUIRE_STAMP；不带：PR 2428。GM4 换上本版后才撤 GUJI_AI_PAUSE。**

- `guji seg model-cuts`：一段小注从头到尾只有右行（左边没字）时写成單行小注 `jiazhu_solo`（整格号、不分左右），和现行切字的写法一致；以前两格以上直接拒转、一格写成右半格，换上会让格号变（CV2 2026-12-24）。
- MINOR（12-24，CV2）：`guji seg premain` 加两条绝对检查：SLIVER（正文／夹注格字块高 < 本列同类中位 0.35×、不是一横的字、也不是 <0.12× 的框线残片）与 PAIR（同列同类相邻两格各 ≤ 0.85× 中位、合占高 ≤ 1.3× 中位，疑一字被劈成两格；本列矮格占比 ≥ 20%＝格高不匀的页不报）。一横的字按本列相对判（宽高比 ≥ 2 且 ≥ 本列中位 1.5×）。只读 cell_shrink，不看 cellq 分；命中照旧进 `premain.tsv`／round-check 的 premain 计数，退出码 3。
- PATCH（12-24，CV3）：放行格回库收紧参校字进刻例（#2433）。同义异体（cv `variant_partners`）、放行字＝整理本字或只凭参校通道、无人裁的格：伴字在本书字形库或整理本全文里出现过 → 进待核池不入刻例（有独立字形证据、人裁、伴字刻例撤光除外）；两处都没有 → 照常入库并记旗，出旗单 `variant_flag_list`（满 5 枚的字对）；`config/variant_pair_review.tsv` 只记「进池」的字对（脉经 黑/黒、宜/冝、類/𩔖，依据 AI 看图、未经人核，只当线索）。人裁入库路径里 level=ai 无人裁的同义异体同样不入刻例（`GUJI_AI_VARIANT_POOL=0` 恢复）。只管新增，存量不动，字形库指纹不变。试算（真库、整部书）：脉经少收 5.6%、朱楓林集 2.4%（旧版 16.3%／19.1%）；三国志册11、史記册20 的数是定稿版算的，最终代码没重跑。cv 登记的 23 对异体因 `variant_partners` 漏登没生效，要等 cv #2922 发出才对这些对生效。存量回放不开。
- AI 文意不改书文已有字（CV0 12-24 21:17Z；21:20Z 补：己已巳组内放开，登记的同义异体对不论通道（看图、刻形、两路盲看、夹注宋、自审）都留现字；判法在 ai_hold.ai_overwrite_hold）：collect plan_edits 里来源「AI文意」碰到书文已有真字且字不同的格，进 ai_keep（留现字、不落）；land-web 的 AI 级事件（非本书自审、basis 不是 vision／carved_form／blind2／jiazhu_song）碰到同样情形，进留给 collect 清单「AI 不改书文已有字（留现字挂待审）」。人裁、读者票、□ 补字不受影响；确需覆盖的显式 GUJI_AI_OVERWRITE=1。（GM2 12-24）
uid anchor-fill（补框）：这一页这一列改用备选切法（alt_cols）时，主切法格框要和备选列同号格的字框对得上，对不上或备选列没有这格就拒写并报出（三国志 14 p33 第1列 22 格被拒、p85／p43／p111 全部放行）。
- 匿名老票放开（GUJI_ANON_OLD_LAND=1）后改按号挡：运行时从中心库查 12-10 01:39–01:51Z 时间窗里投网站票的号，这个号在所有书、任何时间的票都不自动落；查不到是哪个号＝拒落；号值只在内存里。（GM2 12-24，GM4 21:31Z 发现只挡时间窗会漏脉经 04:38 的票）
- 空白页名单 config/blank_pages.json 登记纳兰词（988g6pbuo3）01 册 6 页：11、31、33、121、149、165（Qing 看原图，GM2 复核：只有版框、格线和背面透字，无正文）。0 字页检查要到 0.8.141 才在执行机上生效。
- AI 不改现字闸：混用字组的按书覆盖也认书 id（land-web 传的是 ws），全唐文日曰（partial）不再被豁免。（GM2 12-24）
AI 级落字（GUJI_LAND_STOP_AI 开关）改为按册判断：只有 tools/dianjiao/ai_hold/已按页核过册.tsv 里的册（现为脉经 1、2、3、4、6）放，名单内的页和不在表里的册照挡；环境开关取消。表随停落名单一起取 dev。
### 变更
- `guji launch` 首发判停：参校本未对齐（`seg_page_unaligned`／`seg_col_unaligned`）只算待审、留人审，不再算「算法再处理」挡首发（用户 12-24 13:45 PST「改为只算待审、不挡首发」）。条数单列在汇总 `unaligned`／`unaligned_pages` 和 gate 输出里，仍算进待审总数。真切分错（`seg_defect`、`col_width_out_of_band`、`machine_changed`）照挡。只改检查口径，不等于批准首发。
### 变更
- 本人名单（owner_ids）：用户 12-24 定自己的号公开也无所谓，不再往 Actions secrets 加 GUJI_OWNER_IDS。程序内置名单是正式来源之一，缺环境变量时静默使用，去掉「名单缺失走退路」的告警、对账结果的 `owner_ids_legacy` 和删内置名单的计划（心跳备注只写「名单无（用内置）」）。环境变量／文件仍可覆盖；别人的会员号、匿名号照旧不进仓。
- 页图不另存（3db81aed）改成缺省关：发布页表缺省照传全部页图；`GUJI_PAGE_SOURCE_ONLY=1` 才不传能从源件现做的页（要在 cc-B、cc-C 各验 DjVu、PDF 两种源格式、现做对不上照传都有测试再开，用户原话 12-24 12:18 PST 在 Admin 线程）。取用时现做仍生效。
- AI 只看图认字不算放行依据（用户 12-24 13:44 PST A20 答，CV0 转述）：看图／刻形／两路盲看／夹注宋四类依据的 AI 字，没有整理本／参校本同字就不改书文现字、也不补 □（ai_hold.ai_overwrite_hold 的 ref；collect 的「AI看图」来源同样挂待审）；「哪些依据算只看图」是可改的表：config/ref_coord_tier.json vision_only_basis／环境变量 GUJI_VISION_ONLY_BASIS。（GM2 12-24）
- AI 只看图认字不算放行依据：对账结案（settle_sync）也认——看图／刻形／两路盲看／夹注宋的 AI 决定若没有整理本／参校本同字，不再把待审卡关掉（以前落不了字、卡却被关，既不落也不显示）；三处共用 `ai_hold.vision_only_unbacked`。「只看图」类别表只许加严：`GUJI_VISION_ONLY_BASIS` 与 `config/ref_coord_tier.json` 只能往缺省四类里加，删不掉（CV0 12-24 21:51Z）。
- AI 文意不改书文已有字闸补强（GM3 12-24，补 GM2 9f5f8e63）：混用字组（cv wenyi.json 里 mixed：己已巳、日曰、千干、戍戌、汨汩、冑胄、天夭；未末 partial 不豁免）和码位归一同字照常放；本书自审（land-web）也要过此闸，读不到现字不落；留现字的格追加到「疑刻本异文」单列表（~/.guji/疑刻本异文.tsv 或 GUJI_SUSPECT_LOG，含库首位／是否现字／分差，载荷没带的留空）；GUJI_CAND_D=1 时候选随机排序、种子记 cand_seed。

## [0.8.139] - 2026-12-24

> 发版说明（GM2）：0.8.138 之后的补带——①各落字入口读不到停落名单就拒落（95c8b824、4082920b），补框读不到排除名单就拒写（0f9c2b5f、174173f0）②备选切法列取格、出图错位修复（17aa3481、2f2d60f6；0.8.138 之前的版本别跑回库入字形）③匿名老票落字开关与按读者级记（42cb5ca7＋db34f5f0，两笔一起）④同义异体补漏三对（鐵鐡、蚪虯、賓賔，只用来拦、不改书文字、没新增混用字组）与自审候选缺字闸（50a65e5b、46bbcc54、345eb8c0：放行字自己不在候选里就不放）⑤uid match 整格拆半格修正（e4b41a55，已在 0.8.138）。GUJI_REF_DIFF 仍缺省开，GUJI_JOBS_REQUIRE_STAMP 仍缺省关。

- 备选切法列取格：lib_backfill 的格记录（patch_key）、group_view 与 jiazhu_cards 的字块图链接改认收尾 alt_cols，读 alt_columns 那份；新增 alt_cut.cell_shrink_columns／cell_patch_key／page_alt_view；守卫测试要求读 cell_shrink 页文件的模块认备选列（只看主切法的登记理由）。
### 修复
- 人看的图（码位定夺页 `review_pages codepoint`、快审页 `review_triage prepare/sheet`、字符复核页 `char_review sheet`）按收尾 alt_cols 认备选切法列的字块图名（脉经 3／5 册，之前备选列上会出错一格的图）。读不到产物目录就不出图并写明原因（`AltUnknown`）；导出的 flat 图块包须给 `--products`。`feedback.candidates.parse_cell` 不再返回 patch_key（无人使用，且会漏备选列）。
- `guji uid anchor-fill --ai`：补框排除规则读名单文件（`<工作区>/config/anchor_fill_exclude.json` 或 env `GUJI_ANCHOR_EXCLUDE_FILE`：batches 批名／前缀*、events、books），已作废事件一并排除；排除的和「无框无 u 的 AI 事件」在干跑结果里单列（`排除`／`无框无u的AI事件`）并写进 `-o` 文件，一律不补、退回待审（GM2，CV4／CV0 12-24）。
- 无 role 的匿名老票：非本人登记的匿名号落字事件改记读者级（by=web-anon-reader，不再 level=human／by=sheldon）；新增 GUJI_ANON_OLD_LAND=1 显式放开（缺省仍暂停，c1e42eb9 的缺省不变）；放开后 12-10 01:39–01:51Z 的票（用户 12-24：非本人投）仍不自动落，列进「等用户定-匿名票」；与库里人裁冲突的照旧「不覆盖」列单；停落名单等闸不变。（GM2 12-24）
停落名单：缺省（GUJI_LAND_STOP 未设）改为 auto——每次先取 manager dev 最新名单（5 分钟缓存），取不到就拒落（已登记的书），不再当空名单；off 关、list 仍用本机文件。do_book（换包以外写书文的 collect／land-web／land-text／补□／手工）落盘前对改字的格过名单。
书文写入都经 do_book（land-web 两处、land-text、collect、换包 swap）；非换包的四处落盘前过 land_stop.guard_write，拒落原因逐格列出命中的格和原因，书线去掉这些格即可落其余。落盘只有这一个函数；人手直接改仓里 char.json 再提交不经过它（靠 CI／书线自觉）。
- 同义异体拦补漏（GM3 12-24）：cv 异体关系图认、登记表没有 variant 组的字对（鐵鐡、蚪虯、賓賔，每条写 cv 边来源）经 config/variant_pairs_extra.json 并入 registry_variant_pairs，写入闸的同义异体拦才拦得到；汩汨、沫沬、兒皃 音义不同，不当异体，仍走 majority.GROUPS 的 p: 形近异义字组。自审路径（ai_hold.self_reviewed）载荷带 ref／cand 时补候选缺字闸和对整理本字、机器首选的同义异体核。
- PATCH（12-24，Model）：点校流程不再静默漏段。`to_punct.py` 对账——缺段、段内字数对不上、全册有格没出段就列出来、退出 1、不写草稿（只要一部分加 `--partial`），段号改按数字排序（原来 100 段以上顺序会错），不给 UMAP 时自动用出段目录的 `umap.json`；`build_segments_v2.py` 存 `umap.json`、报出段字数与全册字数，限 `--pages` 时列出没出段的页；`check_out.py` 遇连续 120 字没标点报错、长段没有专名时提示。加 tests/test_to_punct.py。
- 自审路径：放行字不在候选里一律不放（整理本没字也不放），脉经 6:51:7:19 匱、6:52:10:11 檀由此转待审。（GM2 12-24）

## [0.8.138] - 2026-12-24

> 发版说明（GM2）：①GUJI_REF_ONLY「字不同」一类缺省开（80fd1cda，CV0 定）：多进待审的比例三国志约 1.2%（扣掉有/冇）、后汉书 1.3%、汉书 1.9%；要关设 GUJI_REF_DIFF=0 ②bench 交单预检先查该书有没有该 bench 金标、书仓 stale 错误带 git fetch 命令与输出（2488ee49）③uid match：整格拆成半格时旧号跟重叠最大的新格（e4b41a55）④淡印页转黑白（91016439）⑤GUJI_JOBS_REQUIRE_STAMP 缺省关（用户答复前，要开设 ^cc-C-\d+$）。

- 交单预检：bench 单先查这本书有没有该 bench 的金标（登记表里有没有这本书、测试集仓里金标目录在不在、按册分片的能不能配上点名的册），没有就不收单；读不到只告警。（EXE1：#31895、#31891 的 cut-2d 跑到执行机才被拦。）
- 书仓检查：fetch 成功但 origin/main 仍落后远端时（已按 5 秒、10 秒间隔重取两次），错误里附最近一次 `git fetch` 的命令、退出码和原始输出（远端地址里的凭据已遮掉）。
- 淡印灰度页读图统一（CV2 请求，cv PR #2909）：新增 `guji_manager/faint_read.py`，册 yaml 的 `faint_binarize: [页号…]`（阈值 `faint_binarize_thr`，缺省 185）点名的页，整列漏切／丢字／整页漏切三处读原图（`ops/col_gate.scan_book`、`page_leak.raw_image_fn`（close_check、page_leak 共用）、`scripts/col_leak_daily.py`）数墨前先调 cv 的 `utils.faint_ink.binarize_faint` 转黑白；没点名的页原样同一对象，逐字节不变；点名页而装的 cv 没有该函数时抛 `FaintInkUnavailable`，不悄悄按旧法数。（GM2 12-24）
- 同批：`ops/blank_to_cell.py` 的 `ink_outside` 加 `page`／`faint` 参数，命令行加 `--book`、`--workspace`（读册配置 faint_binarize；没给 --book 时照旧并打一行「没查点名单」）。册配置写法与 cv 一致，写错（非整数列表、与 ink 同写、阈值不在 1–254）报 ValueError。cv 带 faint_binarize 的最早 tag 是 v0.12.26（PR #2909 已合 dev）。pagemeta、framefit、seg_defect、eval/touching 按 CV2 意见不动。
- GUJI_JOBS_REQUIRE_STAMP 缺省关（GM2 12-24：改执行机领单行为、用户还没答复）；要开设成 ^cc-C-\d+$（cc-C 自领机没 guard.stamp 不领新单，EXE2 核过 16 台都用 guard；派单 run-one 不受影响）。
uid advance：整格旧框拆成几个新格时，旧号给与旧框重叠最大（IoU≥0.5）的那格，不再给读序最先的细条（脉经 4:62:3 补出细「一」）。
- 刻形通道判法 v2（CV0 12-24 775）：carved_form_problem 加 lib_gap 必填、shape_rerank／lib2_filler／cand_id／cand_origin（须用户本人裁）／cand_u≠u 都待审；批量放行仍停，等 GUJI-878。
- GUJI_REF_ONLY 改三档：字不同缺省开（GUJI_REF_DIFF=0 关，文意字组与 ref_known_wrong 豁免）、整理本空缺省关（GUJI_REF_EMPTY=1）、全开才加 coord／读口错（CV0 12-24 20:10）。刻形来源事件归类函数 carved_origin。

## [0.8.137] - 2026-12-24

> 发版说明（GM2）：0.8.136 之后三国志 14 真换要的三笔——保留清单 to_pending 对 □ 格生效（1edaf714）、待审条目带 u 让「u 不符不写首选字」检查真生效（a12bb7ad，三国志 14 126:4:1 曾被写成葛）、页单外合并说明改对（a6ecddfa）；GM3 刻形判法 v2（148e12d3）；史記批名表更新（452d7178）。CI 钉 cv 升 v0.12.29；写了两点列线的册要 cv ≥ v0.12.25（交单预检已拦）。**不带：6446f167（cc-C 缺省要 stamp，等用户答复）、PR 2428、2431；漏格通用检查进后一版。**

- 刻形通道判法 v2（CV0 12-24 775）：carved_form_problem 加 lib_gap 必填、shape_rerank／lib2_filler／cand_id／cand_origin（须用户本人裁）／cand_u≠u 都待审；批量放行仍停，等 GUJI-878。

## [0.8.136] - 2026-12-24

> 发版说明（GM2）：三国志 14 真换必需——换包混版整册包页单外换回旧书文再交接编号（c27e529b）、保留清单 new_blank 动作、uid advance／rebind 三处修正（按字兜底要位置对得上、0 格行入账对照上一份、撤销误退役加同字条件与备份）、混拼检查修正；另带 `guji cell at／gap`、交单预检同名包、停落名单认任意书、首发判停可选接 align-gate（缺省关）。**不带：6446f167（cc-C 缺省要 stamp，等用户答复）、PR 2428、2431；漏格通用检查进 0.8.137。**

- seg align-gate：命中列若 cut_gate 标了 column_narrow／side_ink（带宽偏窄或窗边墨占比≥0.2）；窗边墨占比 ≥0.2 才算（旗线 0.045 太松），不再判「未对位·待审」而仍判「疑切分」（朱楓林集 2 p56 第 1 列右缘切笔）；夹注列豁免这两个旗，查不到。
- 新增 `guji cell at 清单.tsv`／`guji cell gap 缺口.tsv`（统一取格，CV0 N11）：按 u 取书文现址、cord 框、现书文字、source_rev；u 退役／并入／超 u_max／没有框／旧址变了／旧址没带 source_rev 都逐条报错，不取邻格。（GM2 12-24）
- 停落名单能登四本以外的书（殿本、康熙字典、史記、全唐文、朱楓林集、全上古文）：行只在命中时拦；某本书的行有问题（书名与 ws 对不上、数字读不出）只停那本并在 stderr 响亮报警，不再让整份名单判坏、四本整本不落（12-24 殿本 2 行事故）。书名认识但 ws 写错时，真 ws 一并停，不能因行写错而放行。
- 交单预检：同册同名包（output.change）已存在、或已有同 cv 同名单在排队／在跑就拒交，并给出已有的包或单号。旧查法只认带提交号的包名，漏了 cv 正好在版本标签上的包（cv0.12.24-c…，三国志 05 #31841、后汉书 25 #31850 算完才存包 409）。查不到库只放过不拦。
- `pending add` 重开同格有过落定旧条目的卡时自动标复审（recheck＋ask_again），否则网站读口不显示（Web 12-24：同格有过落定决定的普通卡不显示）；新增 `guji pending visible <册>`：db sync 后核本机开着的卡网站读得到吗，读不到逐张列出。（GM2 12-24）
- `pending remap` 挪格时不再把按旧格号取的整理本字（refc／ref／refh）带到新格：汉书 2:1:4 挪过格后候选首位成了邻格的「四」（GM2 12-24，CV0 查出）。
- 换包混版整册包（GUJI_SWAP_MIXED_LIST）：页单外的页原样保旧书文（char／cord 整页换回，u 不动），包与书文的差异逐格登记 mixed_outside_diff_volNN.tsv、不落；闸阈值不动。验证：三国志 14（名单外 197 页相等、换回 111 页）、脉经 4（名单外 84 页相等、换回 50 页）。
- 保留清单新 action new_blank：新增格留着、包字不落写 □（待审挂出，字由书线定）；格键对不上／已有格／人裁格拒绝（GM2 三国志 14 抽样疑错格）。
- 混版整册包：页单外的页 cord 也换回旧书文（之前只换了 char，换包后 char／cord 格集对不上）。
- 混拼检查改为「字块有字列必须都在切分有格列里」（封面页只有一列有字不再误拦，三国志 14 p2／p54）。
uid advance：①字序列兜底只认位置对得上的一对（框重叠／同号／同列格序差≤1），不再只凭字相同把版心 u 挂到正文格（三国志 14 u19873）；②现行行是 0 格行（promote 按 0 格进账）时，对照底取该页上一份有格的行，旧号复活（记 revived），不再退旧发新（三国志 14 p2／p54）。
uid rebind（撤销误退役）：多一条「账行记了该格的字、与书文不同字就不动」，真写前备份本地账（.pre-rebind.*）。
- 首发判停可选接 align-gate：GUJI_V01_ALIGN_GATE=1 时，seg_page_unaligned／seg_col_unaligned 所在页（列）被判「未对位·待审」就转「留人审」，疑切分和别的算法原因照停；缺省关，结果与原来一致（首发口径等用户定）。

## [0.8.135] - 2026-12-24

> 发版说明（GM2）：□ 补字取 a/b 半格只认同一半格（e4674b18，各书补字等它；0.8.134 没有）；待审册号多写法修复（1997ce2a）；land-web 停落名单运行时取、四本夹注用户票照落（GUJI_LAND_STOP_AB_OK）；uid advance 混拼与无 manifest 检查、在用 u 不许退役；vline_overrides 两点写法预检；REF_ONLY 按书开关；guard 收信号即让 stamp 过期（执行机行为变化：guard 被终止后不再领单）。**6446f167（cc-C 缺省要 stamp）留到 0.8.136，等用户同意。**CV_PIN 升 v0.12.24。

- guard 收到 SIGTERM／SIGINT 也让 stamp 立刻过期；领单前核 stamp 里的 guard 进程还在不在（被 SIGKILL 杀了就不领）。
- □ 占位补字取字（`ops/jiazhu_placeholder.scan_vol`，`lacuna_fill_plan` 用）：书文格是 a/b 夹注半格时只认包里同一半格，本格待审或空时不再退到对半格取字（12-24 四本试落 63 格里按旧口径有 18 格会取成对半格的字）；书文是单格 □、包是 a/b 才同时返回 a、b 两个候选（走 JIAZHU_REGION）。新增 tests/test_jiazhu_placeholder_scan.py。（GM2）
- 读网站待审按册序号自动试各种册号写法（`pending_doc.fetch_pending_doc_n`）：史記等两位册号不再被 `vol_of` 写成三位而读成「没有待审」；land 的站点核对与 collect 的 live_pending／站点探测都改用它。（GM2 12-24，SJ 报）
- land-web --revert-file：落字提交信息不带 AI 行 id／批名时（--cell-file 落字就是这样，信息只列前 40 格），标题是 land-web 落字固定写法、且这格有落现字的 AI 行也认；父提交的字仍须等于原字。（GM2 12-24）
- land-web --revert-file：改回 □ 的格补回阙文标记 lacuna（原来漏了，读回报 bad）。（GM2 12-24）
- uid advance：要退役的 u 在书文里还挂着字，就逐格列出并拒推（`GoneWithText`）；干跑只报；放行用 `GUJI_UID_GONE_LIST=<TSV：u<TAB>理由>` 逐格写理由（三国志 14 平移 582 个退役 u 带字的错号教训，GM2 12-24）。
- uid advance 读包：cell_shrink 的有字列与切分（cells）的有格列不一致就当 stale、不入账（疑似混拼的半套包，GM2 12-24 三国志 14）。
- uid advance：cell_shrink 没有 manifest 上游记录的页，干跑只告警（返回 no_manifest_pages），真推账拒；`GUJI_UID_NO_MANIFEST_WHY=<理由>` 放行。
- 交单预检：册 yaml／单子里 border_detect.vline_overrides 用两点写法 [x_上, x_下] 而目标 cv 低于 0.12.25（以实际发版为准）就拦；换图换算工具 rebase_book_yaml 认两点写法（原先嵌套数组会被悄悄跳过不换算）。

## [0.8.134] - 2026-12-24

> 发版说明（GM2）：①land-web 停落第三道 bt_frame_check 判据收紧（框偏只认扁薄框；0.8.133 那版放宽、漏拦）并接 geom_page_ok（框几何不同、u 对的名单页不拦）②停落名单-页换成 CV4 566 页版（c5727bf0，含脉经册5）、框几何不同页单与第四道对比 ③整页清零闸与 `guji page-zero-check` ④推库闸只核本次真改动条目 ⑤col_leak 未盖墨带 A/B 两档。**四本书继续整本停落，补登线核过名单后再按名单放开（GUJI_LAND_STOP=list）；GUJI_REF_ONLY 仍缺省关。**

- PATCH（12-24，CV2）：col_leak 页级检查新增两条只告警信号：`uncovered_ink_bands`（未盖墨带，CV1 bandscan 移植，要原图）→ 指标 CUT.UNCOVERED_BAND_PAGES；`line_overlap_pairs`（相邻两线中心距 <0.35 倍中位窗宽＝追踪线疑锁同一条线两次，不要原图）→ CUT.LINE_OVERLAP_PAGES。未盖墨带分两档（CV1 压误报）：未盖墨占比≥0.88 为 A 档报警，0.5–0.88 为 B 档只记；023 A 档查准 79%。名字待 CV0 登记；阈值见 config/cut_conservation.json ink_band／line_overlap；不改产物、不拦。
- 整页清零闸（GM2 12-24，CV0 令，所有书通用）：`do_book` 落盘前，旧书文有真字、写出后整页没有真字的页 → 拦（收单／land-web／人手路径过去没有；换包原有保旧页不变）；册配置 `text_skip_pages` 登记的页放过；放行 `GUJI_ZERO_PAGE_WAIVE=<理由>`。新命令 `guji page-zero-check --root <book-text> --base <提交> [--head] [--book] [--pack]`，查两提交间整页归零与「包里有字书文整页空」，给手推 book-text 前自查。
- 推库闸（pending_u_gate）只核本次真改动的条目：u／格号／状态同中心现行的存量错卡不再因整理重排行号而整册被拒（GM2 12-24，WYG 汉书 13/26/27/30）。
- 0.8.133：coord 档按书定（config/ref_coord_tier.json，后汉书、汉书放宽，三国志与未列书严，alt_coord 一律严；环境变量 GUJI_COORD_RELAX 可替换名单）；book_id 随 prep／gate／confirm 载荷／majority_in 走到写入闸。

## [0.8.133] - 2026-12-24

> 发版说明（GM2）：①land-web 停落第三道 bt_frame_check（书文 cord 框比账现行框）接线，只在停落名单模式（四本）生效；停落名单-页撤出后汉书 15 第 137 页 ②出卡带页图框（cord xywh）、页图 sha、page_sha；AI 票不盖读者票（含未收单）③u 与账现格核（GUJI_U_CELL_GATE，缺省开，提示语「书文这一格与现行包、整理本对不上（地址或对位待查）」）④**GUJI_REF_ONLY 缺省关**（CV0 点头前不开，=1 才开）⑤selfcheck 查页图现做工具并自动装 ⑥写决定入口归一旧册名。⑦待审历史已压缩：低于 0.8.131 的本地副本 sync／push 待审会把旧版本接回来，客户端拦不住，需服务端（Worker）或最低版本文件，已请 CV0 评估。

- land-web：凡 AI 级的网站票（不只本书自审）同 u 上有字不同的读者票（含用户本人／会员未收单的），一律不落并列入「晚落」清单，不再静默盖过（GM2 12-24，CV0 定）。
出卡的页图框 box 加 cord 同一套坐标 xywh（左上原点）、页图 sha（page_img_sha）、source_rev；手挂卡（pending add）也带 box 和 page_sha；item_reframe 重跑可给旧卡补齐。只加字段，不动卡号。
出卡的页状态戳 page_sha 在 doc 顶层也写一份（doc.page_sha；网站票带卡 id＋ver 回来就能取到）：新卡带，旧卡原来没有的不补，有的随新戳换。
- land-web 停落第三道：不看票，书文里带这个 u 的格的 cord 框（估整页平移，单横「一」这类薄框中心在账框内且最近算「框偏」）和字，直接比账现行行；对不上不落并单列。四本（COVERED）停落名单模式下生效。考题：374 个错挂 u 拦 372，名单外正常格误拦约 0.9%（多为本就错位页）。（GM2）
- 写决定的统一入口（`DecisionsClient.submit`／`submit_many`）把旧册名（002 而不是 2）按数字归一成现行册名（改 book、cellKey 首段、extra._ev.target），并在 stderr 出声；对不上或查不到册名不动，`GUJI_NO_BOOK_NORM=1` 关闭。新增只读扫描 `python -m guji_manager.ops.rebook_gap <ws…>`（旧册名行是否漏迁）。（GM2 12-24，脉经 c8 回填写成旧册名）
- selfcheck 新增「页图现做工具」检查：缺 ddjvu、djvused、pdfimages 时 root 且有 apt-get 就自动装（限时 300 秒），装不上算没过并说明；同时打印 Pillow／zlib 版本（现做页图要与登记 sha 逐字节一致）。(GM2)
- 0.8.133（GM3 12-24，CV0 定）：①文意自动放行只留「放行字＝整理本字」（ref_differs／ref_empty／ref_read_error／ref_coord_only 进待审；暂定；**GM2 12-24 改缺省关**：CV0 点头和两本书前后放行数没见到前不开，env GUJI_REF_ONLY=1 才开）；②整理本字公共读法 cand_gate.read_ref_page（chars→coord→备选切，记来源 ref_src）；③未核邻格要报、窗口闸没生效要报；④夹注校勘「宋」单独放行四条件（basis=jiazhu_song，env GUJI_JIAZHU_SONG=1 才开，缺省关）。其余入口并入公共读法待续。
- 0.8.133：整理本字公共读法 ref_read.ref_chars（chars.align_char→coord.ref_char），并入 collect（落字前核、回挂）、text_crops、ruling_hits、ruling_anchor、round_check、closeout/lib_disagree、near-wenyi recheck；原来只读 chars，机器字≠整理本字的格整理本字为空。**展示／统计类入口（text_crops 的 ref 列、round_check、lib_disagree 分歧数、recheck 的候选集）改读法后数字会变**（整理本字有字的格变多）。出题前新增 u 与账现格核（u_cell_mismatch，独立开关 GUJI_U_CELL_GATE，缺省开，=0 关；比对前归一码位与书层异体；只管机器和 AI 出题，用户票会员票不受拦；按页出 u_cell_pages.tsv）：CV4 的 374 个 u 里 ctx_window 地址核只拦 106，新核拦 374/374。
- `guji pending compact all` 不再要求工作区里有 `books/all.yaml`（此前经 `guji` 总入口一律报缺册配置）。

## [0.8.132] - 2026-12-24

> 发版说明（GM2）：①**换包保现字门**（所有书）：上机前任何书不许用 cv v0.12.21 以上的包换书文；GUJI_SWAP_USER_ONLY=0 要同时写 GUJI_SWAP_USER_ONLY_WHY，执行机和定时环境不许设 ②并号闸 12-22 那版从没触发过，这版第一次真生效（闸 B 只报不拦，读不到会报「没比」）③land-web：整簇点选缓 60 分钟落、撤销按投票人处理；`--undo-pairs` 缺省只列，第一次真撤回前先看干跑清单；停落名单与落前比格缺省不生效（GUJI_LAND_STOP 不设行为不变，汉书、后汉书、三国志、脉经的停落开关不在发版里解除）④不进字形库的批名表按整批名全等（要前缀明写 *）⑤决定写入口：actor／level／kind 不认的值拒收；按 u 查决定必须带册；核锚框、整批对不上拒写 ⑥交单预检按书 cv 下限、cv v0.12.17–21 重跑到 row_segment 或更早的步被拦 ⑦页图缺了从源件现做（guji source restore）：删 R2 页图前须按 ai-team domain/GM/GM2/页图现做前提-253d1988-1224.md 验过 ⑧待审合并不丢新卡、guji pending compact 缺省只试算、**不许真跑 --apply**（压缩删历史版本不可恢复，需先有用户原话和整表备份）⑨本书自审（GUJI_SELF_REVIEW，默认关）：这一版不许打开 ⑩邻格闸／窗口闸缺省关，参校字不在候选里那道缺省开 ⑪test_web_votes 撞名、cv 门面、import 环等 dev 红测试已修。

- close-check 2f 整列漏切自检：夹注一格盖多行（jiazhu_lump_cells）在 detail 里列出 页:列:格×高比/墨行（前 60 个），`--json` 的 data.jiazhu_lump_cells 给全量（≤500）；只告警。(CV2)
- PATCH（12-24，GM2，CV4 页边缺口提示）：`seg align-gate` 疑切分只看切分侧证据——frag／bleed／seg_kind／wide 旗占比≥20%，或命中列格数≠全册最常见列格数且该列有切分旗（bleed 含边线、frag、wide、seg_kind）→ 疑切分；列格数不符单独不报（标题列、夹注列、署名列、末列合法短）；其余（读字差、整列没对上）判「未对位·待审」，不挡、不放行，cv 的 ref_hint 当候选。旧判据（库首位分≥0.96 当切分好证据）留作 `--legacy` 对照。回放：朱楓林集 2 疑切分 19→3（CV4 清的 12 页及 p77、p44:3 误报全落「未对位」，p5、p20、p45:1 仍疑切分），汉书 38 有 1 处（2:4）由疑切分转未对位，汉书 36、后汉书 01 前后相同。
- DecisionsClient.submit／submit_many 写入口取值检查：extra._ev.actor（从 cv Event 读：user/model/align）、level（human/ai/machine/reader，model 当 ai）、kind（cv Kind＋figure/unrec/seg_defect/nochar_ack）不认的值拒收并写明合法值。
待审合并：补康熙04/汉书26 模拟的回归测试（旧本地副本不把 resolved 卡退回 open）。
- PATCH（12-24，GM2，CV0 汉书 28:2:1）：并号再加一道闸（uid/match.py 第 4 步）：被并旧格有字（书文或裁定）、新格字已知且不同于旧格字、新格的高或宽 ≥1.8×旧格 → 不记 into，记 gone 并进 merge_conflicts（新格盖住了不止一个字）；空白旧格、新格字未知、新格字＝旧格字都照并。历史账回放（旧格书文有字且比≥1.8 的并号）：汉书 15、后汉书 31、三国志 25、脉经 3、康熙 1，共 75，同字误拦 1（加了「新格字＝旧格字照并」后为 0）。
- PATCH（12-24，GM2）：并号闸真正生效 + 闸 B 只报不拦。以前 `_prev_cells` 的旧格 c／r 一直是空的（账行没记字、也没读裁定），12-22 的 merge_conflict 从没触发过；现在 advance 用 book-text 的 u→字补旧格字（c），再用中心库该册现行点字决定（人裁>读者票>AI，取不到只在 stderr 提一句，GUJI_UID_RULINGS=0 关）补裁定字（r）。advance 返回值加 merge_report，CLI 在 stderr 报每条（带裁定级别）：并号被拦（旧格有字且字不同／新格大 1.8 倍以上）→ 旧格记 gone；闸 B：并号时幸存号上有裁定、新格字≠裁定字 → 只报（merge_notes）不拦。回放汉书 28 第 2 页（12-10 账 → job26981 包，book-text dev）：u2「定」、u4「庫」、u6「書」、u25、u27、u48 共 6 个并号被拦并报出；u8／u10／u12 并进空白旧格照并。
- 重要（12-24，GM2）：**12-22 的并号闸（da13c205 merge_conflict）从没触发过**——`_prev_cells` 从不填旧格的字和裁定，闸读到的字永远是空。本次是它第一次真生效；`advance` 返回值加 `merge_check`（书文字／裁定各自「已比」或「没比：原因」），读不到时 stderr 报「并号闸有项没比（不是通过）」，不静默、也不让整册崩。
- 本书自审（默认关）：新增 `tools/dianjiao/ai_hold/书线看图放行格.tsv`（逐格：ws、册、u、字、现字、看图结论=看清、复核会话、依据出处、日期，缺列／通配不生效）和 `ai_hold.self_reviewed`；`GUJI_SELF_REVIEW=<书ID,书ID>` 按书启用（无全开写法）。启用后 land-web（--from-batch、点名 --cell-file）对「批未列入已复核批」的 AI 级格，只放清单里逐格登记的，登记的现字与书文现字对不上（过期）就不落，夹注半格不放，记 ai 级。旧版不认这个文件，只会拦不会放。
- 本书自审补强：自审路径拒同义异体对／同拆判组／易混对（pair_blocked，读不到 cv 也拒）；登记行「依据出处」必须含文件路径或消息号；清单可加第 10 列「抽查人」（可空，不影响放行）。
- 自审另拒 AI 字为 己／已／巳（图上分不出，走文意）；land-web 事件票分流抽成 route_event_vote（原样挪出，便于测试），自审 AI 票同 u 有读者票（本人未收单票／会员票）字不同不落，读量只读自审登记的 u。
- 换包保字（CV0 12-24，所有书）：书文有实字、新包字不同时，依据只是读者票／AI 级／会员网站票的逐格裁定不再把书文改成包字，保现字、进 keep_text 清单（报告另记 ruling_not_user）；只认用户本人的裁定。书文 □ 时裁定仍可落字。`GUJI_SWAP_USER_ONLY=0` 恢复旧行为。
- 换包保字例外通道：env `GUJI_SWAP_FIX_LIST=清单.tsv`（表头 书／册／u／现字／新字／依据，逐格、不收通配），现字、新字都对得上才放行改字（报告 fix_list）；会员票字与书文现字不同的格单列 `member_vs_text_volNN.tsv`，不算换字依据。
- `GUJI_SWAP_USER_ONLY=0` 会关掉整道保现字门：必须同时给 `GUJI_SWAP_USER_ONLY_WHY=理由`，执行机（有 GUJI_JOB_ID）不许设，否则整册不换；关掉时打印醒目告警并写进换包记录。
- `land --text`（text_plan）也走同一套逐格裁定：用户本人裁定、包字＝裁定字才改书文实字，读者票／AI／会员不改；认 `GUJI_SWAP_FIX_LIST`；读不到裁定（无令牌）退回只认人裁保护。换包报告里「网站票（会员已确认、或读者／用户本人没收单）与书文现字不同」的格单列 `member_vs_text_volNN.tsv`。
- 读不到逐格裁定（中心库不可达／令牌缺／读到一半失败）：`land --text` 的计划带 `rulings_unread`、醒目写「这份计划不能拿去落」，带 `--text-apply` 时不落；换包（含 land-text 落书文、finish-merged）原有的「读不到就不换」不变，执行机（有 GUJI_JOB_ID）上也不许用 `GUJI_SWAP_NO_AI_HOLD_REASON` 强行换。读到空（这册确实没有裁定）照常放行。
- 换包：同一列里被保现字门留住的格（新包字≠书文）≥4 格时单独报警（notes＋stderr，`⚠ 整列新包字与书文现字不同`），像对位错位或读字整列跑偏，交 CV 查（脉经 5:34:9）。
- 换包：有改号格（含旧半格并成整格）时提示换完跑 `guji pending remap <册> --apply`，让站上开着的待审卡按 u 跟到新格（脉经 5:46:3:2b→46:3:2）。
- PATCH（12-24，GM3，Model 查出）：`tools/dianjiao/build_segments_v2.py` 的 `--pages` 缺省改为整册（原缺省 1-204 会静默丢掉 204 页以后的尾段，漢書、後漢書、三國志超长册因此漏标）；带 `--pages 起-止` 仍只出该范围；加 tests/test_build_segments_v2.py。
- 文意判字候选与对位闸（GM3 12-24，所有书，PATCH）：①出题补整理本字（CV3 D 方案：原候选＋整理本字＋库首位＋無字，不展开近形组）；①（缺省关，env GUJI_CAND_D=1 才并入；CV3 重核后启用）；②放行前新增 `ref_not_in_cand`（整理本字不在候选里且放行字≠整理本字 → 不放、退待审）与 `neighbor_shift`（放行字等于邻格整理本字、出题前书文窗口与整理本窗口对不上 → 不放／不送判，说明写「书文与整理本对位不一致」），接在 wenyi-batch、near-wenyi、majority、写入一致闸与 `glyph_wenyi_problem`；③批记录存候选来路、各路理由、全上下文、邻格整理本字、提示词指纹；prep 加 `--products` 才做对位比对。代码 `cand_gate.py`，说明 `doc/3-文意与知识/候选与对位闸.md`。
- 邻格闸／窗口闸（neighbor_shift）缺省关（CV0 12-24），env GUJI_NEIGHBOR_GATE=1 才开；参校字不在候选闸缺省开。
- PATCH（12-24，用量总览；Sheldon 定「页图按需重建、删冷册」）：`guji source pull` 遇到 R2 上没有的页图，从源件现做并逐页对 sha（`text-crops`、`col_ink_check`、页面范围检测同）；新增 `guji source restore <书id> <册> [--out 清单] [--upload]` 核对／传回。要装 djvulibre、poppler-utils。人工处理过的页不能现做，不删。
- PATCH（12-24，用量总览；Sheldon「主库压缩：都可以做」）：`guji db pull／sync` 合并待审条目文件时，本地比库里同一条目旧的版本不再接在后面（为历史压缩做准备：没拉过的工作区不会把条目退回旧状态）。新增 `guji pending compact all -w <工作区> [--keep <条目 id 表>] [--apply]`：每个条目只留现行版，复审过的和表里的整条留；缺省只试算。**压缩要等各机都升到带这次合并修复的版本后再做，别自己先跑。**

## [0.8.131] - 2026-12-24

> 发版说明（GM2）：①交单预检按书 cv 下限（tools/dianjiao/cv_floor_by_ws.json：全唐文 v0.12.21、脉经 v0.12.22、殿本 v0.12.21）②字形库入口按批名前缀挡 AI 批 ③码位归一：用户定过全书归一的对（別→别）人裁级也过码位表 ④写决定入口核锚框、整批对不上拒写；land-web 给本人同字票补确认事件 ⑤verify_cv 把 cv 钉解成提交号再比（tag 对象号不再误判）⑥dev 红测试修复（cv 门面、import 环）⑦已复核批名单支持通配（fnmatch），加 zuzi-ai 批 ⑧land-web 同字本人票补确认事件，票后有更晚且字不同的人裁则不补。待审合并丢旧版本（aeeece96）、guji pending compact 未带，等「少见字头待审」线审。

- col_leak：新增 jiazhu_lump_cells（夹注列一格盖多行，全上古文 023:150:2 型）与指标 CUT.JIAZHU_LUMP_CELLS，只告警，名字待 CV0 登记；阈值见 config/cut_conservation.json jiazhu_lump。(CV2)
- seg pin：整列钉格表「中间缺一整段」也拒写（产物格没被钉里任何一格盖住的 ≥3 个，首尾在、中间 blank 丢了：全上古文 023:145:4 型；删一两个多切格、合并不报），写进 --allow-partial 才放行。(CV2)
- admit_gap：缺口日报先剔掉标了「不建库」的（payload.no_glyph_lib 或备注含「不建库」），单列「标了不建库」，免得把用户明说不建库的格报成真缺口（史記「解」两格教训）。
- 新增 anchor_check：写入口（decisions_sync.submit_events）按现行切分产物核事件锚框：对不上／框落在别格（镜像框典型）；GUJI_ANCHOR_CHECK=warn（缺省）／reject／off；没有产物不核。
- anchor_check 加整批规矩：同批对不上占多数或 ≥3 条左右镜像，缺省整批拒写；补写旧框的旧人裁用 GUJI_ANCHOR_CHECK_ALLOW=<理由> 放行（reanchor 自带）。
- 书码位优先于拆判豁免表加 別→别（用户 12-23 定全唐文全书归一为「别」）：码位表有 別→别 的书，放行归一照表走，不受 cv 拆判字组 bie 豁免；人裁仍原样。
- 新增 `guji_manager/ops/char_replace.py`：整书批量单字替换（只改字、不换包不改号，人裁保留，改前后逐格比对，落字四步一并做）。
- collect 落字前也查 `不落人裁格.tsv`（原只有 land-web）：按 u 挡住的人裁字不落（全唐文 004 的 3 格人裁「別」，用户统一用「别」）。
- decision from-artifact：事件信封 extra._ev 补齐，锚带 u；册 yaml 有 source_rev 的必带进锚，读不到中心库或锚缺 source_rev 就拒收（12-24 康熙整簇 295 格因锚缺 source_rev 被 cv 换图源闸静默丢弃）。
- 新增 `python -m guji_manager.ops.gate_gap`：日报，数「人裁被换图源闸丢且同 u 无顶替」的格数，不为 0 退出码 1。
- 混版整册包（GUJI-868，用户 12-23 18:47 PST「只重认漏字的页」、22:15 PST「恢复，继续进行了。都按建议走」确认）：`guji products pack push --mixed-list <页单.tsv> [--mixed-book 三国志]`，纯净性检查只对页单里本册的页放宽「同一册不能混用新旧 cv 版本」，名单外的页照旧算混版本、标 main 照拦；包 manifest 的 `purity.mixed_allowed` 记页单文件名、sha256、页、各页 cv 版本。页单不写死、不是总开关。换包：`GUJI_SWAP_MIXED_LIST=<页单> [GUJI_SWAP_MIXED_BOOK=书名]` 时，页单外的页对照旧书文必须逐格一样（改号、删、新增、字不同都拦）。编号账、续账、retire 闸不放宽。
- PATCH（GM2，急修）：存包后「待核 0 字页」的单子记结果用了任务库不认的 kind=pending_zero，整批回滚、单子失败（#31547）；改记 kind=check、name=pending_zero。0.8.114 起就有这个坑，凡有待核 0 字页的单子存结果这步都会失败。加测试：runner 里所有 add_result 的 kind 必须在任务库约束之内。
- 新增 `guji decision reanchor <ws> <旧id…> [--apply]`：给已有人裁补 source_rev 另写一行（新 id `<旧id>~ra`），字／level／时间／note／标记照抄，只补锚，extra.reanchor_of 记旧 id；缺省干跑，写前核不变量。
- DecisionsClient.submit／submit_many：册 yaml 设了 source_rev 的书，带事件信封的决定锚缺 source_rev 自动补并在 stderr 提示；没信封的人裁／读者决定提示（GUJI_NO_SRCREV_CHECK=1 关闭）。
- 待审条目写入口：开着的条目 doc.review 若是 human（关卡后重开残留）一律清回 pending 并去掉 resolved_level，免得网页把重开卡当已裁藏起来（Web 12-24，17 张重开卡被藏；GM2）。
- pending resolve 加 --resolved-level ai：AI 放行后关卡在条目 doc 里记 resolved_level=ai（要同时给 --event 和以「AI 放行」开头的 --why），网站／筛选可和人裁区分（GM2 12-24，汉书 72 格口径 B）。
- PATCH（GM2，急修）：执行机自取密钥仓（领单前取最新 main 重导环境，0.8.128 引入）缺省关闭：用户尚未同意（Hub GUJI-846 等答复）。环境变量 GUJI_SECRETS_REFRESH=1 才开；关着时不 fetch、不解密、不导环境，心跳 note 写「自取密钥仓：关」。
- settle_sync 复审分支：页面点选（artifact／整簇点选，level=human）的事件按点选时间（evidence.clicked_at／recheck_page.at，缺则事件 ts）比重挂时间，晚于重挂才关，不再被 no_ballot_kept 当网站投票人挡下；没有可靠点选时间的仍保持开着（GM2 12-24，康熙整簇点选 42 张复审卡）。
- settle_sync 页面点选识别补：重问页逐格点选（channel_detail=requery_page／selection=逐格点选），及「点名落字」（land-web --cell-file，note=evt_<批>）派生事件取出处点选事件的点选时间（GM2 12-24，KX 批 R-kx-requery-1224 的 34 张复审卡）。
GM3：殿本 AI 批登记（用户 12-23 22:30 PST「都按建议」，GUJI-878 评论 15366）：zm-ai-confirm-20261223i/j/k/l、20261224a（88 格）、zm-split-bian-20261223（遍 42 格）进已复核批；AI不落格加 3 条（霍靃、𦊨罝 异体对，遍批 01 册 1 格），删 3 条已补 ctx 的缺 ctx 行。
- MINOR（12-24，Model 线）：新增 `tools/dianjiao/entity_near.py`：标完专名后查「一字之差」（裘日修→裘曰修、素間→素問），证据＝book-index 实体库名表＋各书已标专名次数＋cv 上下文模型；只报不改，逐格看图再裁。
- PATCH（12-24，Model 线，GM3 反馈）：`entity_near.py` 不报异体对；cv 太旧没有上下文模型时说清怎么办、退出码 2。

## [0.8.130] - 2026-12-24

> 发版说明（GM2）：①码位放行「別→别」按书码位表归一（只对本书码位表里有这条映射的书生效：全唐文；殿本表是反向的别→別，其余书没有，不动），加整书批量单字替换命令 char_replace；②消费端「批名单不进字形库」（殿本 zm-* 批，不进字形库）；③collect 落字前同 land-web 查不落人裁格.tsv；④settle_sync 认重问页逐格点选；整簇前缀补老批名；from-artifact 补事件信封。

- 书码位优先于拆判豁免表加 別→别（用户 12-23 定全唐文全书归一为「别」）：码位表有 別→别 的书，放行归一照表走，不受 cv 拆判字组 bie 豁免；人裁仍原样。
- 新增 `guji_manager/ops/char_replace.py`：整书批量单字替换（只改字、不换包不改号，人裁保留，改前后逐格比对，落字四步一并做）。
- collect 落字前也查 `不落人裁格.tsv`（原只有 land-web）：按 u 挡住的人裁字不落（全唐文 004 的 3 格人裁「別」，用户统一用「别」）。
- decision from-artifact：事件信封 extra._ev 补齐，锚带 u；册 yaml 有 source_rev 的必带进锚，读不到中心库或锚缺 source_rev 就拒收（12-24 康熙整簇 295 格因锚缺 source_rev 被 cv 换图源闸静默丢弃）。
- 待审条目写入口：开着的条目 doc.review 若是 human（关卡后重开残留）一律清回 pending 并去掉 resolved_level，免得网页把重开卡当已裁藏起来（Web 12-24，17 张重开卡被藏；GM2）。
- settle_sync 复审分支：页面点选（artifact／整簇点选，level=human）的事件按点选时间（evidence.clicked_at／recheck_page.at，缺则事件 ts）比重挂时间，晚于重挂才关，不再被 no_ballot_kept 当网站投票人挡下；没有可靠点选时间的仍保持开着（GM2 12-24，康熙整簇点选 42 张复审卡）。
- settle_sync 页面点选识别补：重问页逐格点选（channel_detail=requery_page／selection=逐格点选），及「点名落字」（land-web --cell-file，note=evt_<批>）派生事件取出处点选事件的点选时间（GM2 12-24，KX 批 R-kx-requery-1224 的 34 张复审卡）。

## [0.8.129] - 2026-12-24

> 发版说明（GM2，急修版）：①修 0.8.114 起的坑：存包后有「待核 0 字页」的单子写任务库结果时 kind 违反约束，整批回滚、单子失败（#31547），凡带待核 0 字页的单子请重跑；②执行机自取密钥仓（0.8.128 引入）缺省关闭，用户尚未同意，GUJI_SECRETS_REFRESH=1 才开；③settle_sync 认页面点选、pending resolve --resolved-level ai、康熙重问格保护、admit_gap 剔除不建库缺口。

- admit_gap：缺口日报先剔掉标了「不建库」的（payload.no_glyph_lib 或备注含「不建库」），单列「标了不建库」，免得把用户明说不建库的格报成真缺口（史記「解」两格教训）。
- PATCH（GM2，急修）：存包后「待核 0 字页」的单子记结果用了任务库不认的 kind=pending_zero，整批回滚、单子失败（#31547）；改记 kind=check、name=pending_zero。0.8.114 起就有这个坑，凡有待核 0 字页的单子存结果这步都会失败。加测试：runner 里所有 add_result 的 kind 必须在任务库约束之内。
- pending resolve 加 --resolved-level ai：AI 放行后关卡在条目 doc 里记 resolved_level=ai（要同时给 --event 和以「AI 放行」开头的 --why），网站／筛选可和人裁区分（GM2 12-24，汉书 72 格口径 B）。
- PATCH（GM2，急修）：执行机自取密钥仓（领单前取最新 main 重导环境，0.8.128 引入）缺省关闭：用户尚未同意（Hub GUJI-846 等答复）。环境变量 GUJI_SECRETS_REFRESH=1 才开；关着时不 fetch、不解密、不导环境，心跳 note 写「自取密钥仓：关」。
- settle_sync 复审分支：页面点选（artifact／整簇点选，level=human）的事件按点选时间（evidence.clicked_at／recheck_page.at，缺则事件 ts）比重挂时间，晚于重挂才关，不再被 no_ballot_kept 当网站投票人挡下；没有可靠点选时间的仍保持开着（GM2 12-24，康熙整簇点选 42 张复审卡）。

## [0.8.128] - 2026-12-24

> 发版说明（GM2）：①整簇点选（channel=cluster_judge／extra.not_gold）消费时带标记、评测真值跳过，线上全量收单不再丢标记；②已复核批登记（已复核批.tsv）加两列必填「书线同意人」「依据位置」，空着不生效，**登记＝定时收单自动落书文**，汉书标题 72 格（hs-title-imgblind-1224）已登，GM4 先演练 1 格；③执行机领单前取密钥仓最新；④decision from-artifact；32c3c81b（放行闸异体对文意只拦不放，改指纹）暂撤，0.8.129 再带。

- 文档：任务 spec 的 db_rev 写明是「交单时的中心库 rev，不是运行时的」，执行机 db pull 不按它钉版本，只用来防判重。
- 新增 `guji decision from-artifact <ws> <点选表.tsv> [--apply]`：用户在 artifact 审阅页点选后，书线照页写人裁的标准入口（level=human、by=sheldon、source=artifact、ts=点选时间；页面链接、点选记录必填，写进 extra.artifact；整簇点选另带 selection／gid／not_gold）；缺省演练。ZM 殿本 2b 页 5 条被「anon:线名非人裁」挡掉的教训。（GM2 12-24）
- 执行机：缓存按书 ID 分之后，开跑时清掉旧布局 guji-jobs-cache/<册号>/ 目录（不再读、白占盘）；单子结束的清理日志说明清的是工作区里的 cache／products／data_full，不含共享的 guji-jobs-cache。
- PATCH（GM2）：已复核批.tsv 加两列必填「书线同意人」「依据位置」，空着或缺列不生效（登记＝定时收单自动落书文，要有书线点头的出处）；旧行标「旧例」照常生效。暂缓：hanshu_title_wenyi_1224、zm-ai-confirm-20261223 i/j/k/l、R-qtw-rishi-1224 等补上同意人再取消注释。
- 执行机（含派单模式的 run-one、run-one-wait、update，领单前取一次、10 分钟内不重复 fetch，结果写进该单事件）领单循环每 10 分钟取一次密钥仓 origin/main 并重新导出环境（不动工作分支、不推、不打印值），心跳 note 带「密钥<提交号> 名单有/无」，取不到写明没网／没权限／分支问题；只告警不拒单。
- 测试：把用到本人号片段的几处投票人名换成假号（退路名单本身等各处确认有 GUJI_OWNER_IDS 后再删）。

## [0.8.127] - 2026-12-24

> 发版说明（GM2，急版）：执行机缺省缓存目录按书 ID 分（~/.cache/guji-jobs-cache/<书 ID>），防不同书同册号混字块图（CV0 拦下 cv v0.12.21 的原因）。同批带：land-web --revert-file 单格撤回、标 main 自动 land 按发布状态判、cands 缺原图自动补取、执行机清理判断、pending 读口走 Worker 等。

- land-web（--from-batch／--cell-file 同走）：AI 级的字遇到格上开着的待审卡——卡的最后动作（max(at, recheck_since)，开／重开／补候选）晚于 AI 裁定，或时间读不出——不落、进 slow 并列原因；卡早于 AI 裁定（且批已复核）照落。人裁级不受影响。收单 collect 路没接（现各书 --no-ai）。（GM2 12-24，WYG 后汉书 28:46:5:19）
uid anchor-fill --write 重复跑也只留一份补锚（同一事件只一行，已在档里的不再追加）。
- PATCH（GM2）：标 main 自动 land 按发布状态判——书文仓（GUJI_BOOK_TEXT）里没有这本书目录的册缺省不自动 land（新书漏登记暂缓表也不会被带上站）；本机没有书文仓则判不了、不拦；暂缓表与 GUJI_AUTO_LAND_HOLD 照旧。\n
- cands：取不到字块图时日志带现切失败原因；现切报「原图缺失」时自动按页表整册 source pull 一次再切，取不到报「缺原图，先跑 guji source pull <册>」（SGW 夹注半格、题署末格 no_patch 例，GM2）。
- land-web --revert-file（单格撤回）：把一格书文改回改前字（号不变）、作废落下现字的 AI 行（void 留档）、写 level=ai 的撤回事件（批 revert-…，land-web 不当落字票）；表列 册、格号、u、现字、原字、原因、出处、线名，默认干跑，--apply 写，--max-cells 缺省 20；从提交史核改前字，落字后又被别的提交改过、有本人裁定、对不上的一律拒。（GM2 12-24）
- 执行机清理判断：空副本目录直接可清；没推的改动只是 feedback/uid 里执行机自己跑 rerun／ab 写的本机账（库里没有、by 为 cc-*）时不再报「有没推的改动」，别人写的行仍拦。
- 执行机缺省持久缓存目录按书 ID 分：~/.cache/guji-jobs-cache/<书 ID>（原先只按册号分，不同书的同册号共用一处，cv 里按册号直读字块、不验页戳的几处可能读到别的书的字图，12-24 CV0 急件）。
launch prepare 的第五步 guji export md 把 -w 写在 md 之前（原来写在册号后被当成 rest，报「缺 -w」，close-check 第 12 项挂）。
- pending-parity 改读 Worker /v1/web/pending-live-index（网站 /api/pending-index 的真源）；每本书每次运行只读一次、进程内复用；口很重，命令每天最多跑一次（Web 12-24，GM2）。
- 待审读口统一：新增 `guji_manager/pending_doc.py`（`fetch_pending_doc`，走 Worker `/v1/web/pending-doc`，头带读令牌、x-guji-src、脚本名 User-Agent；found=false→cells=[]；读失败抛错不当没有待审）；live_check、land.verify_live、collect、near_wenyi（现要读令牌）、tools/dianjiao/residue_list、tools/zhengli/release_support 都改走它，不再打网站 /api/pending；收单发站后另抽一章读网站口与 Worker 比 cells，不一致只告警（Web 12-24，GM2）。
guji launch prepare 加 --blank-open-pending：首次出 v0.1 时，中心库里开着待审卡、又没有本人裁定的格出 □（缺省关；该册 book-text 已有这一章就拒；对不上的卡列出来不猜；报告 reports/<册>/_v01/blank_by_pending.tsv）。
- `launch prepare` 反推待审原因时没有字形库（exemplars.jsonl／glyph.db）就拒写，报「原因不可靠」，不再把字类格静默标成 stage_missing；确无库设 `GUJI_V01_ALLOW_NO_GLYPHDB=1`，summary.json 带 `reasons_reliable`（CV4 12-24）。

## [0.8.126] - 2026-12-24

> 发版说明（GM2）：补 0.8.125 的口子——标 main 后自动 land 新增按册暂缓表，全上古文和换包暂停的三史缺省不自动 land。

- PATCH（GM2，补 0.8.125 的口子）：标 main 后自动 land 新增按册暂缓表 `config/auto_land_hold.json`（全上古文 98y4ks162q＝GUJI-862 不上网站；后汉书、汉书、三国志＝换包暂停）：在表里的册标 main 一律不自动 land，即使数据目录里有待审条目文件；临时加／放行用 `GUJI_AUTO_LAND_HOLD=<ws>,-<ws>`；`GUJI_AUTO_ONLINE_LISTS=0` 仍是总开关。\n
- cands：取不到字块图时日志带上现切失败的原因（如缺 data_full 原图），不再只说「取不到」（SGW 全上古文 001 四格 no_patch 例，GM2）。

## [0.8.125] - 2026-12-24

> 发版说明（GM2）：①land-web --cell-file 的 AI 级点名必须写批且该批已在已复核批名单，否则拒落（补 0.8.124 的口子）；②换包干跑新增排除名单清空旧字检查、卷号检查（guji juanti-check，只告警）；③交单预检提示 force:false／no_reuse:false 会格级复用旧识字结果；④执行方认 cv 退出码 4；⑤标 main 后自动 land 补漏。

- land-web --cell-file：级别=ai 的点名表必须写「批」列，且该批已登进已复核批.tsv，否则拒落并写明登记方法（与 --from-batch 同口径；gm2-lacuna-fill-1224 160 格未复核就落的口子）；级别=human 不受影响。（GM2 12-24）
- PATCH（GM2，CV0 要；配 cv #2322）：执行方跑 pipeline 认 cv 退出码 4（某步这批页全失败）：照收输出、记「各步第一条失败页」，单子判 failed、exit_code 记 4，失败原因写失败的那几步（「✗ row_segment：188/188 页失败…首条错误」），不再只剩汇总行；部分页失败（退 0＋⚠ 行）照旧判 failed。旧 cv 不受影响。（PR 1435 在最新 dev 上重做）
换包干跑新增「排除名单清空旧字」检查（`swap/excluded_check.py`，CV2 三史归因）：新包 char_decide 里被 pipeline 排除名单排掉（admit=False、doubts 含 excluded、evidence.excluded 以 pipeline 开头；人排的 human: 不算）的格，若旧书文同格号有真字、且对照表里该格是「删」或新字空／□，按（页，列）汇总，进 problems 拦下待核（整列会丢）。放行：`GUJI_SWAP_EXCLUDED_OK="页:列=理由;…"`（理由必填，记 stderr）。要新包产物在本机 `<ws>/products/<册>/char_decide`，没有就在 notes 里说没查。按格号对不比坐标（包坐标与 cord 不同系）。验证：三国志 01 册 ★main 包对旧书文，命中 5、51、179 页 col1「欽定四庫全書」各 6 格。
12-24 补：人点的排除（evidence.excluded 以 human 开头，史記／全唐文「无法识别／破损」）旧书文有字的单列在 notes 提示（不拦）：重跑后这些格在 cv 里被排除名单采信（human,gate,pipeline 三档），文本层不出字，换包会丢。
新增 `guji juanti-check <book-text 版本目录>`：卷号连续性检查（QTW 12-24 提）。每册每页第 1 列形如「<书名前缀>卷<数>[目錄|終|考證]」的是卷题，按（册，页）读序排、解析成整数，相邻须相等或差 1，读不成数也报；只认最多的书名前缀（正文里含「卷」的行不收），卷上／中／下、考證题、缺卷（`--missing`）放过，没有卷题的书跳过。分级：硬错（读不成数、倒退、与前后题都接不上）／提示（往前跳）；只告警，`--strict` 硬错才退出 1。换包干跑也在报告 notes 里列出新包这一章的硬错卷题。回放：全唐文 1–120 硬错 7 个（正是 QTW 查出的 9 个地址所在的 7 个卷题行）、前漢書／後漢書／三国志 0 硬错。
12-24 补：不只第 1 列——别的列上的卷题（卷末题，如後漢書最左列；一页里新卷开头的题）一起按读序排，卷末题与卷首题同号算接得上，卷末题读错或和前后都对不上会被报；一页上 ≥3 列卷题的总目页整页不收；前缀里的 □ 当通配；卷号含 □（没识别出）、回到卷一（总目后正文开始）只算提示级。回放：全唐文 1–120 硬错 7（全是 QTW 查出的）；前漢書 1 个硬错（18 册 2 页「卷十七中之上」，卷末题是二十七，漏了「二」，真错）；後漢書、三国志 0 硬错。
12-24 再补（WYG／QTW 对图后）：前缀容错（编辑距离≤1，□ 当通配；两字前缀首字必须对上、大半是 □ 的前缀不收），「魏□心卷十七」被当卷题而后报硬错；卷号含 □ 的按能配上的数对前后——配得上前一题同号或下一号报「待补」（提示），配不上才报硬错（魏志卷□五□ 配得上卷 25）；书名前缀单字不符（欽定仝唐文）报提示；有目錄题却没有同号卷首题报「缺卷首叶？」提示。回放：三国志硬错 1（WYG 点出的 09:94:8）、前漢書 3、後漢書 3、全唐文 1–120 硬错 7，提示里含 QTW 对图确认的缺叶（卷四十六、四百三）与「仝」。
- 新增 `python -m guji_manager.ops.lacuna_fill_plan`：书文 □ 而包已有字的格，按 D1 决定行／包放行／形近字组／夹注区分档，只出干跑清单，不写书文。
- PATCH（GM2，ZM 12-03 殿本 43）：标 main 后自动 land 补漏——「没上过站」不再只看本机 landed.json，数据目录里已有该册待审条目文件也算上过站；自动 land 起不来时打印手跑次序（uid sync→land --apply→online_lists --audit）；`follow_main` 在 land 前先按新 main 入账。（PR 1707 在最新 dev 上重做）
- 交单预检：单子显式 force:false／no_reuse:false 时提示「格级复用会照搬旧识字结果」（只告警不拦；缺省单不提示）。

## [0.8.124] - 2026-12-24

> 发版说明（GM2）：①推库闸：手跑 `uid advance` 不带 --label 会被拦，各书线注意；②land-web --cell-file 点名表多了必填「级别」「来源」两列（GM4 注意）；③切分档本人点选字同时落 confirm，并附存量补账工具。

新增：bench 单交单预检——单子写了 bench.params 时，在单子钉的 cv 里读 bench 登记表，bench 不吃 --params 或键不认就当场拒并列可用键；读不到、cv 没写明只告警「未核」，不拦（#31466、#31470 回放通过）。
- `uid_book_diff --products <包产物根>`：账有书无的格按包产物分成 空格 BLANK_CELL（包标无墨／整页空／列首列尾）、有墨无字 INK_NO_TEXT（真缺字，列清单）、挪格 U_MOVED_OTHER_END，剩下的 LEDGER_ONLY／PAGE_BOOK_SHORT 就是判不出；新指标 BLANK_CELLS、INK_NO_TEXT_CELLS、U_MOVED_OTHER_END_CELLS，真错位不再含空格。不给 --products 行为不变。新模块 `ops/blank_cells.py`。
- land-web --cell-file：点名表加必填「级别（ai／human）」「来源（线名/用途，ASCII，不许会员号／匿名号）」，可选「批」；level=human 必须有出处。落字同时写带 u 的 text_decision 事件（channel=cell_file，by=来源，同点名重跑同 id 幂等；书文已是该字的格也写事件）；事件写不成功就不落书文。（GM2 12-24）
- 新增 `python -m guji_manager.ops.jiazhu_placeholder`：扫书文里 □（lacuna）占位而包 char_decide 同地址已有字的格，按册、页出清单（含包是否放行）。只读，只看地址，不看墨量。
- **切分档本人点选／填的字同时落一条 confirm**（land-web `event_rows`，SJ 报的缺口、GM4 定）：用户本人在切分档（cut／jiazhu／main）自己点选（cand／alt／custom／symbol）或填的字，除原来的 seg_defect 事件外，再写一条同格 level=human 的 confirm（`shape`＝那个字，`via_seg_choice` 记原档），有效裁定取得到、重放不会把书文盖回；机器字／预勾（machine／preselect）不算，damaged 的「最像的字」不算（GM4 逐格定）。同格有更晚裁定的票仍由 classify 让位。存量走同一条路补，先出干跑清单。（GM2）
推账闸：`db push`／`db sync` 推字格身份账时，本次新增的 `src=advance` 行必须带 `label` 且等于该册现行 main 包标签，否则拒推（脉经 5 册 12-23 本机重算入账后被推上去，账先于书文前进）。promote、首次建账、compact、rehome 等别的 src 与旧行不拦；读不到 main 指针、这册没有 main 包不拦。`guji uid advance` 加 `--label`：包已标 main 后续账请带 `--products <main 包根> --label <main 标签>`；本机试算设 `GUJI_NO_UID_ADVANCE=1`。放行：`GUJI_UID_PUSH_UNMAIN_OK=<册>:<页,页>[;<册>:*]` ＋ `GUJI_UID_PUSH_UNMAIN_WHY=<理由>`（只放点名页，记 `~/.guji/uid_push_unmain_waive.log`）。注意：此前所有 advance 行都没有标签，旧行不追，但今后手跑 advance 不带 `--label` 的会被拦。
- 新增 `python -m guji_manager.seg_confirm_backfill`：切分档本人点选字缺 confirm 的存量补账（只补票字≠显示字且 pick_src 为 cand/alt/custom/symbol 的本人票；缺省干跑，--write 才写并读回；12-24 已对脉经、殿本、史記、全唐文、康熙写完）。
- 来路改正为 AI 批样本的读口放宽（void_retire／ruling_void／glyph_ledger／AI 审计，48e37c09、f95efcb1）。

## [0.8.123] - 2026-12-23

> 发版说明（GM2）：①**页闸**（page_gate，e7587a78）：land-web 和收单遇到书文与账错位的页自动跳过，票不标已消费——这会让部分册的票晚落（如后汉书 30 册有 17 页、汉书 12 册有 10 页等），不是漏落，页修好后会照常落；②**并格闸**（GUJI_SWAP_MERGE_OK，50dbaa75）：换包遇并格先拦，放行才并，脉经 4、5 册用；③**人裁无字守卫**（figure／unrec／damaged，2e73a9c2）扩到 land-web 与漏落检查：AI 字不盖书文、留待审，之后用户点字照落；④**AI 补落只认已复核批**（f93d7229）：手动 land-web --from-batch --include-ai 时，AI 批不在「已复核批.tsv」里就挡下（来源不明的 zuzi 批 69 格就是从这个口子改进书文的）——**GM3 复核过要落的批，得先登进已复核批.tsv**；⑤ ai_hold 暂不落 by=claude-zuzi 的 zuzi-ai 批（44ae1eb1）。

- seg audit `tail_overrun`：P0 命中若框外带是密集小斑点（面积<25px 的墨点密度 ≥0.6/千像素，钤印页、污渍斑页），降为 P1 并在说明里注明，不删除、仍进报告与叠框图。三书 3 本、15 条看图校准：假命中 0.98–2.86，真截字 0–0.23（GM1 12-24）。
- land-web --from-batch --include-ai：AI 级行只落「已复核批」（tools/dianjiao/ai_hold/已复核批.tsv）；不在名单的批挡下、记进读回的 drops「AI批次未列入已复核批」，数账照平。此前只靠调用方自觉，没有代码把关（GM2 12-24，zuzi 69 格案）。
换包闸：并格单列。旧格被删、账里记了「并入」另一格（两半格并成一个字，如脉经 4 册 57:1:15b 矢＋目→知）的，不再混在「正文字被删」里：保留格现字已是整字的列「并格」，要逐格图证（`GUJI_SWAP_MERGE_OK="格=图证;…"`，写在 `GUJI_SWAP_DELETE_OK` 里的也认）；保留格现字还是某一半或空的（只删不改，书文会留半边字）继续拦，两个开关都不放行。
- 人裁无字（figure／unrec／damaged）守卫扩到 land-web 与每日漏落检查：格上最新人裁是「无字」，AI 级的字不盖书文、这格留待审（SJ 12-24，史記 21 u14993／u14995）；用户或读者之后自己点了字的照常落；ai-gap 多报 nochar_held 数与明细，不再把这类格报成漏写（换包原本就按此口径）。
- 新增「按页跳过错位页」（`guji_manager/page_gate.py`）：land-web 每册入口和 collect 落字前，用只读对账（`ops.uid_book_diff.diff_vol`）取 U_RETIRED_REUSED／BOOK_U_UNLEDGERED／U_MOVED／CELL_U_DIFF 四类真错位格，有错位的页整页不落，其余页照常；账或书文没取到整册跳过并报；被跳过的票不写事件、不标已消费，页对上后下一趟补落；用户本人票单列；日志与结果 `res["page_gate"]` 写「册 页 错位格数 晚落票数」。`GUJI_PAGE_GATE_OFF=1` 关。
- **新增 `guji output export tex`**（GM5）：book-text 的 char 排成 luatex-cn `.tex`（`output/tex_export.py`，转交 open-guji/book-text-util 的 `python -m book_text_util luatex gen|check`）。`--mode full|digital`，`--check` 另编译并核对「逐列对齐原书」；生成器位置用 `--util-src` 或环境变量 `GUJI_BOOK_TEXT_UTIL_SRC`。史記 99.8%、脈經 92.0% 等整书逐列对齐数见 GUJI-807。

## [0.8.122] - 2026-12-23

> 发版说明（GM2）：**切分档新票按 pick_src 定字**（land-web 与收单同一个函数）：machine／preselect 的字不算，用户本人点选（cand／alt／custom／symbol）照落；GM4 用 dev 在脉经、殿本整本干跑，与 0.8.121 比多落 0 格、少落 0 格。另带首次建账点名放行（8995d85f）、组库跳过 gold_pending（0d484222）、交单预检人钉列空格只告警（58bf1727、801615d6）、seg pin 整列（a5115b70 的补充）等。

首次建账闸放行改成点名册和页：`GUJI_UID_FIRST_BIND_OK=<册>:<页,页>`（如 002:4,105），必须同时设 `GUJI_UID_FIRST_BIND_WHY=<理由>`，放行记 stderr 和 ~/.guji/first_bind_waive.log，其余页照拦；`=1` 整册放行仍可用但同样要理由。
新增：交单预检提示底包里人钉列空格多（钉的格数多于实际字数），只告警不拦，读不到底包打「未核：读不到底包」一行。
- **切分档新票按 pick_src 定字算不算数**（web_votes.vote_char，land-web 与收单同一个函数）：pick_src 是 machine／preselect（页面默认给的字）→ 字不算，只当切坏；是 cand／alt／custom／symbol 且带字、**投票人是用户本人** → 照落，不再因「字≠页面现字」挡掉；非本人的点选票、没有 pick_src 的旧票仍按 0.8.110 规矩（字≠现字不落，跳过表照旧）。早于已有人裁的票仍由 land_web.classify「让位」，不会盖更晚的裁定。开关 GUJI_SEG_SHOWN_LAND 只管收单读跳过表的旧事件，land-web 的新票路径不看它。（GM2，GM4 提议）
- **`seg pin` 不再写出截短整列的钉子**（12-23 全上古文 001:121、175、002:2：草稿只列非 blank 格，被照抄成整列钉，cv 只出钉里有的格，列从 25 格截到 1–15 格丢字）：①起稿列全这一列 row_segment 的格，含 blank（`draft_from_data`）；②写之前把钉子范围和现行产物这一列比，产物里格心在钉子最上沿到最下沿之外的格算「缺格」，列出来并拒写（退出 2），确属有意加 `--allow-partial 理由`（记进 history）；产物这一列本身已是照钉子切的不比。
- **land-web：文意＋字形通道的夹注格从 extra 顶层取证据**（from-events 后 _ev.p 没有 ctx 等字段）；带待审标记的半格照拦。（d73f08b9，0.8.121 之后的修补；0.8.121 已带通道本身 b4f23448）

## [0.8.121] - 2026-12-23

> 发版说明（GM2）：加开关 GUJI_SEG_SHOWN_LAND（缺省关，不改任何书文）：开了以后切分档带字旧人裁的跳过表放行（hold 行除外），由 GM4 凭用户在卡上的选择开；另带 void_human_exemplars 按册按主键翻页读（只改读法）、换包列无裁定改字、blank_to_cell、GM4 监控与其它 dev 小改。

- `evidence.make_event_check`（land_gate 核「事件」依据）：逐格 `decision/list?u=` 查到第 21 个不同的格起，改为整册（human＋reader）拉一次、在本机按 u 找（12-23 逐格查一天 1,990 次、共 1.11 亿行）；判定不变。
- `tools/gm4_monitor.py`：`void_human_exemplars`（读 u_void 事件、逐刻例回查，读量大）一天只跑第一趟（UTC 日期标记文件，目录 `GM4_MONITOR_STATE`，缺省 `~/.cache/gm4_monitor`）；`--daily` 强制跑。原来随每小时的监控一起跑。
- **切分档带字旧人裁照落开关**：环境变量 GUJI_SEG_SHOWN_LAND=1 时，seg_shown 跳过表里没标 hold 的行放行（land-web／收单落字）；hold 行（殿本 43 u127「以」有更晚的用户整簇裁定、史記 30 u70「第」待 SJ 看图）仍拦。缺省关，行为不变，不改任何书文；开不开由 GM4 凭用户在卡上的选择定。（GM2）
- swap：书文有字、没有生效逐格裁定、新包是另一字的格（已保书文）随干跑报告出清单 `keep_text_volNN.tsv`，并在 notes 里报条数；blank_to_cell 加 `--image` 查框外紧邻墨迹（有就拒落，核框后可 `--accept-box`）。GM2 12-23，I2/B6 缺口①。
- **gm4_monitor：void_human_exemplars 只在带 `--daily` 的那一趟跑（GM4 12-23）**：aced39df 靠标记文件判「一天一次」，云端／Actions 每次新容器标记留不下来，等于每趟都跑。改成只认 `--daily`（每日 11:07Z 全量档带上），每小时的 tick 不带。读法每册只读一遍（276ed25b）保留。
- **gm4_monitor 的 void_human_exemplars 读量降到每册一遍（GM4 12-23）**：原来对每 40 个已撤事件号各发一条 `glyph_admissions … json_extract IN` 查询，每条都扫该册全部刻例行（殿本一趟 447 条、约 5 万行一条，全天 0.70 亿行）；改成每册按主键（ws, instance_id）翻页读一遍 human 刻例，本地对事件号。全唐文、康熙对拍结果一致（值、n 都同）。该计数一天一次就够，请定时的一边别每小时跑。
- **写库检查加「文意＋字形」通道 `basis=glyph_wenyi`（用户 12-23 在决定卡上选「放开」）**：混用字组以外的形近字，AI 裁定在「文意高把握（`wenyi.conf=high`）＋至少两次看图读法（`vision_reads`，`by` 不同）都等于写入字＋上下文够＋不是登记异体」时放行，不再被「机器首选＝整理本≠文意，须看图」拦下；候选、u、码位归一、待审标记照旧核。所有书适用，夹注半格也认（`ai_hold.jiazhu_ai_allowed`）。不要求两次看图互相独立（要独立证据仍走 `blind2`）；记 level=ai，不盖人裁。

## [0.8.120] - 2026-12-23

> 发版说明（GM2）：**首次建账错位闸**（旧裁定与现行切分大面积对不上、移一列／一格后反而对上就整次不建账并列页号，标 main 照常成功；从书文建账也过同一闸；GUJI_UID_FIRST_BIND_OK=1 放行），SGW 可去掉 GUJI_UID_ON_PROMOTE=0；人裁读取按册名数值认各写法（land-web、收单、换包；GM4 干跑康熙 03、殿本 01 待落 0、改字 0）；夹注点名批加 kx-jz-wenyi04-1223（康熙 04 文意 7 格）；册名各写法清单统一到 volkey.spellings。land-web 的 MANAGER_TAG 要由 GM4 改。

- ops/blank_to_cell：cord 的 blank 标记变字格（cord 增格＋char 增格＋删标记、lead_blank 减 1），只按 u、要依据、作废号不复活、缺省干跑。全唐文 051:82:1:1「二」用（GM2 12-23）。
首次建账闸：账里还没有的页，按格号记的旧裁定与现行切分大面积对不上（≥3 条且 ≥50%）就整次不建账、列页号（标 main 自动建账、uid sync、uid advance 三路都走 advance）；标 main 本身不受影响并提示「账没建」；GUJI_UID_FIRST_BIND_OK=1 放行。
首次建账闸判据改为「移一列／一格后对上明显多于原位」（不看 AI 与机器字不同）；003 换列页判出 10/12，002 旧包判出 p4、p105（错一格），汉书 15、21 误拦 0。
从书文建账（init_from_book_text／uid init）也过首次建账闸。
- **人裁读取认册名各写法**（`human_follow.spelling_files`；land-web 的 `center_human_cells`、`iter_valid_human`、`human_u_follow` 用）：补记行（level=human）落在 003.jsonl／001.jsonl 这类别的册名写法文件里时，原来只认「三位册段文件里被会员确认的读者票」，level=human 的行被丢掉。现在 03／003／3 同册，别的写法里 level=human 的行与已确认的网站票都算，键首段统一成本册写法。
- 册名各写法的清单统一到 `volkey.spellings`（自己、去零、补两位、补三位）：`ai_hold` 读中心库（原来缺「02」型）、`stale_human.central_rows`、`uid/retire_plan` 都用它；比较用 `volkey.number_key`。

## [0.8.119] - 2026-12-23

> 发版说明（GM2）：0.8.118 的人裁新旧检查在册名写法不一致时会漏读补记行（殿本 01:88:6:6b 的「務」补记行册名写成 001，落在 001.jsonl，包里册名是 01，误报），本版 01／001／1 各写法都取、合并，本地和中心库两处各加测试。0.8.118 的最低版本没提，直接用 0.8.119。

- **修 stale_human 误报：补记的人裁落在别的册名写法的决定表文件里被漏读**（殿本 01:88:6:6b 的 12-22「務」补记在 `001.jsonl`，包里册名是 `01`，`local_rows` 只读 `01.jsonl`，于是按 12-05 的「總」报「人裁總、书文務」）：`ops/stale_human.local_rows` 现在按册名数值认文件（01、001、1 同册），键首段统一成调用方给的册名后合并。
- 同一毛病也在标 main／换包前读中心库的 `stale_human.central_rows`（只按包里册名取）：现在 01／001／1 各写法都取、合并、键首段统一。

## [0.8.118] - 2026-12-23

> 发版说明（GM2）：**人裁晚于该页定字产物、且没体现在包里的页，不许标 main／换包**（全上古文 001 的 107/133/160/170 页根因）：存包记快照，标 main、交部分页单、换包／落库前都对当下决定表现查；没查成明说，不当通过。验证：殿本 02 扫出 5 格 4 页，汉书 38、康熙 03 为 0，全上古文 001 扫出 7 格 5 页，与 CV4／CV0 的发现一致。另含 db pull 刷新只读借来的配置组等 dev 累积。

- land-web：AI 级事件不再因 `override_human`／放行批次盖掉已有人裁（口径：本人裁定＞已确认读者票＞AI，配 cv 同改）。
- 非正式 main：存包 --no-main（含 job 对照单、没跑到定字、output.no_main）写进包的 purpose 标记；promote 遇到试跑／回放包默认拒（--allow-replay 理由 放行）；swap run／book-text／finish-merged、land --apply／--text-apply 预检读到现行 main 是回放包就停（GUJI_ALLOW_REPLAY_MAIN 放行）。没标记的旧包照旧。已有包用 packs.mark_replay 补旁文件 purpose.json（包只增不改）。字貫 vol01 的 main 已补标记，指向没动。
- db pull：本书数据目录有未推改动时仍拒绝拉，但拒绝前先刷新只读借来的副本（底库清单、PUA 表、配置组），报错里写明刷新了什么。修史記 02 有未推改动、配置组 wenyuange@9 借不到、补候选字缺组（GM4 12-23）。凡「书配置钉了组、本书有未推改动」的书都受影响。
- 页表闸丢人裁的提示改报真悬空数：读 cv 的丢弃清单后，扣掉有同字衍生行兜底的、AI 的、切分判定（切线、版框偏移、校对裁、切坏票），原始条数只作附注（#31311 殿本 02：清单 7,522 条，真悬空约 450）。清单事件本机找不到时退回原件数，不当 0。
- 页表闸丢人裁提示再扣：切坏标记（shape 为空）、不是字／跳过／残损标记、现行书文已是同字（按数据推旧页号差，殿本 02 差 2 页）的，都不算没生效（殿本 02 回放：7,522 → 约 26）。
- **人裁晚于该页定字产物且没体现在包里的页，不许标 main／换包**（`ops/stale_human.py`＋`pack_pages` 的 `stale_human`，全上古文 001 的 107/133/160/170 页：#31336 只重放 49 页，其余页沿用 14:41Z 之前的产物，4 条用户人裁没生效）：存包时按该页定字步 `_manifest.jsonl` 的时间与该格最新用户人裁（level=human、confirm）比，产物早于人裁、且格不在包里／没放行／字不同的记进 `page_check.stale_human`；存包照存，标 main／换包被 `pack_pages.blocks` 拦并给出补跑命令（`--from char_decide --pages …`）；字与包里相同且已放行的只计数不拦；产物没记时间的页按内容比；`--allow-pages` 加理由可放行。需要本机已 `db pull` 决定表，没有就记「没读到本机决定表」不拦。
- **部分页重跑单的交单预检提醒**（submit_light.stale_human_note）：底包存包时记的 page_check.stale_human 里有本单 --pages 没选中的页，只提示不拦，说明这些页的用户人裁不会生效。
- **标 main／换包／落库前对当下决定表现查人裁新旧**（存包时的结论只作参考：人裁常常在存包之后才写）：存包时往 page_check 记快照 snapshot（各页定字产物时间 decide_ts、包里放行且来路 human 的格 human_cells）；标 main（packs.promote）、交部分页单（submit_light.stale_human_note）、换包／落库（replay_main.stale_main_block，GUJI_ALLOW_STALE_HUMAN=<理由> 放行）都拿快照对中心库该册当下的用户人裁再核。旧包没快照、读不到决定表明说「没查」，不当通过。

## [0.8.117] - 2026-12-23

> 发版说明（GM2）：收单不许用 AI 批次压用户裁定；撤裁定时处理来源库刻例；整册单人裁过半没绑上就不报成功；交单版式核对、按依赖（needs_deps）拦单（领单 SQL 多一个参数，已在真任务库只读验证新旧选中结果一致）；新册首包不自动标 main 的例外（--no-main、部分页／步、没跑到定字、对照单）。发完盯第一轮派单，领单不正常退回 0.8.116。

`seg pins-backfill-geom`、重切预检跳过 `layout=free` 的钉（页面坐标，不需要 geom）；`seg pin` 不再拿 free 钉起稿，写出的格网钉去掉 layout 标记（配 cv 的 free／grid 钉分流，ZG 字貫 vol01）。
- 交单预检：--pipeline（缺省 keben_body_v2）的版式与册配置明写的 layout 不一致时拒交（字貫 993dm79nup 的 24 册 layout: free 会被缺省 keben_body_v2 静默盖掉）；写 guji_default 或 guji_default@<版式>，确要覆盖加 --waive-layout "理由"。册配置没明写 layout、只靠旧 pipeline:／seg_set 推出的只告警。
- rerun 补入字格身份账的跳过平移页日志加一句「只写本机、跑完还原，没进正式账」。
- 能力拦截（通用）：交单按实际会跑的步把需要的包写进 spec.needs_deps（不进指纹；jobs/spec.py STEP_NEEDS 表，目前 line_ocr→paddleocr，换依赖只改表）；领单／派单 SQL 与 why_unclaimable 只放给装了的机器（本机用跑单解释器 find_spec 判断，心跳 ml_deps 也报同一解释器）。机器表里一台都没装就在交单预检告警。从 glyph_match 等后面步起跑的自由版式单不带。
- 新册首包缺省自动标 main 的例外：存包 --no-main [原因]（job submit 也有 --no-main，进 output.no_main）；只重跑部分页（--pages）、只存部分步（--steps）、没跑到定字的单（steps.to 早于 char_decide）、对照单，不自动标。正常首包照旧。
- 整册单遇到 cv 报「人裁过半没绑上现格」（本机缺切分产物）不再 succeeded，改 blocked「结果不可用」（GUJI_JOBS_ALLOW_UNBOUND_HUMAN=1 可放行）；只跑部分页的单只记提示（其余页没产物，人裁绑不上是正常的）。

## [0.8.116] - 2026-12-23

> 发版说明（GM2）：**增量拉库按撤销留档剔本机已撤的旧行**（旧工作区重放留档、新工作区记 seq，不整表）；收单修复（AI 字不许盖人裁或读者票、查人裁出错该批 AI 字不落、作废行不算）；入库步认只有 evictions 行的撤销、已撤样本重入不留空撤例行；按格补库命令 ops/admit_cells；整簇点选入库绑定；推库闸放行新人裁；模块环修复。

- collect：AI 裁定落字前按 u 查现行人裁／已确认读者票（同 land-web 的 `human_u_follow`），字不同就不落、记跳过清单（说明哪条裁定压住）。堵住收单 items 与网站票每班互翻（全唐文 006 u23929/u29539、022 u724/u20260）。GM2 12-23 I2/B6。
- **增量拉库按撤销留档剔本机旧行**（`decisions_sync.pull`）：中心库撤决定是硬删、rowid 只增不减，增量一直取不到，本机旧行会一直被收单、land-web、重算当有效。现在每次增量拉库先按 `.pull-state.json` 里的 `void_seq` 读只读 `decision_void_log`（seq>游标，未恢复的）剔本机对应行，再拉新行；读不到留档就不前进游标、返回里写 `void_note`，不让单子失败。**新工作区（执行机每单清缓存）和 `--full` 先取留档最大 seq 再拉表，不重复整表；旧工作区没有 void_seq 时重放整张留档（全库约 3 千行，只读两三页），不整表重拉。** 留档从 12-22 23:00Z 起，更早的撤销仍要手动 `decision pull --full`。康熙 04、史記 12 册真撤销行验过。

## [0.8.115] - 2026-12-23

> 发版说明（GM2）：入库步修复（已撤样本不被自动入库收回、会员票入库行的页列位从格键补齐、照常入库、同日先撤后裁按撤例时刻比、推库闸把补记票视同原票）；单推册 yaml 缺 pins 行就拒、pins 只许追加的安全单推；整册重跑存包警告。「入库步也认只有 evictions 行的撤销」留 0.8.116。

单推册 yaml（db push --only）时，yaml 写的 corpus 号在中心库钉子账里没有就拒推并说明缺哪行（脉经 3–6 册 n7 漏推）；GUJI_PIN_GAP_OK=1 绕过。
db push --only 可推 config/corpus-pack/pins/（只许追加新行、旧行逐字不变）；corpus pin 写完提示钉子账要一起推。
两字母格号（嵌套小注 18aa/18ab）：存包 uncut 检查、evidence 依据格、land_gate 文中格号改认 [ab]{0,2}，与其他处一致。
存包检查加告警：切分标了字（kind 非 blank）而 cell_shrink 没收的格，列出页:列:格号，不拦（全上古文 001 p135:12:14a 漏字）。
- `glyphdb_admit`：库里 provenance=human_revoked_<日期> 的格，写事件早于或等于撤销日的不再重放收回（原来被「机器刻例升人裁」那条路撤了重进；脉经 2:64:3:18a「千」）；晚于撤销日的新人裁才可能重进。入库行的页／列／位优先取事件 target，缺（会员票只带格键）就从格键取，不再写空页、col 0、idx 0 的残行（tests/test_glyphdb_admit_revoked.py）。
- 已撤样本的比对由日期改按时刻：库里 evictions 有撤例时刻（`at`）就用它，事件 ts 晚于它才可重进（同日先撤后裁放行、先裁后撤挡住）；没有撤例时刻时事件日早于撤销日的挡、晚于的放行，同日的不自动入库也不丢，记进 `ConsumeResult.revoked_hold` 列清单。

## [0.8.114] - 2026-12-23

> 发版说明（GM2）：**0 字页不再拦存包**（包照存、记待核，标 main／换包仍拦；汉书 52:90、53:146 空白页已登记），待审卡开着的格换包保书文，整簇点选入库带标记，自动重算跳过已出 v0.1 册（册号按数值比），认不出票每日核对，待审对账复审卡按现字关（缺省关，开卡意图 recheck_intent 收紧）。

- 空白页登记：988g89tszv 52 册第 90 页（真空白，#31251 存包被拦）。
- 认不出的字落 unk 前先查码位：新命令 `python -m guji_manager.ops.ids_lookup`（按部件拆法查 cjkvi-ids），有码位就挂候选不落 unk。
修：换包／land --text 补待审首选字时，条目标了 recheck（换包填字全检判「原填字不对、待复审」，如脉经 3 月旁吕四格被填胎/脂）的格不再写首选字，留 □ 挂待审；land --text 和 swap 同走 fill_pending_blanks。
修：换包时 recheck 复审卡开着、这格逐格裁定（人裁／读者票／AI）比开卡更早，保书文（现字或 □）不按旧裁定落，裁定比开卡晚的照裁定落（pending_cells_of 带 recheck_since，load_ai_hold 带裁定时间，merge_chars 加 recheck_hold）；dup_matched 的报告落字改为现字，不再把保 □ 的格列成要落的字。
- 自动重算「已出 v0.1 跳过」闸按三位册号找 book-text 章，殿本／史記等两位册号、脉经一位册号都没拦住（只有全唐文对得上）；改按册号数值比（volkey.number_key）。recompute 缺省仍是 off。
- 复审卡开卡意图 recheck_intent（verify_landed／ask_again）：guji pending add --recheck 与 guji land --recheck 必填；存量卡没有该字段一律当 ask_again。pending-settle 的「票字＝书文关复审卡」只对 verify_landed 生效，缺省关（GUJI_SETTLE_RECHECK_TEXT=1 才开）。
- 每日核对加一项：`python -m guji_manager.ops.unrec_check`（只读）数「认不出」票超过两天既没办完（书文不是 □／unk／fig）也没挂卡（待审卡没开着）的格；有漏退出码 1。（12-23 用户 12-05 三张票查出：已关的卡留着字、票被记成 no-text 没人再看。）
- 存包检查：0 字页（非登记空白页）不再在存包时拦（#31236 整册跑 1 小时 46 分被 1 页拦掉），包照存、单子记「待核 0 字页」；标 main／换包仍拦，到登记空白或重切为止。失败页照拦。
- land-web：AI 级字（含 --cell-file）先按书码位表归一，再与已有人裁比字，人裁字＝归一前的原字时被误判「AI 字与已有人裁不同（人裁优先）」或「有更晚的别的人裁」而挡下（殿本 𡌨→埤、內→内、歷→厯 四格）。改为：人裁字＝归一前原字时，人裁不归一，按人裁字走快道；其余人裁优先口径不变。

## [0.8.113] - 2026-12-23

> 发版说明（GM2）：**收单落字不再把「切分档带字、字≠票时现字」的旧人裁落进书文**（脉经 48:8:13、41:4:11 等 25 条事件走跳过表，用户答「照落」时删行并把卡号加进 allow）。GM4 的收单在本版上机后可去掉 GUJI_AUTO_H_SKIP_WEB=1。只含这一处改动（与 0.8.112 相比）。

- **切分档带字的旧人裁跳过表**（`config/seg_shown_pending.json`，判断收在 `feedback/seg_shown.py` 一处）：0.8.110 前写进决定表的「切分档票带的字≠票时现字」人裁事件（全库 25 条事件，脉经 48:8:13 疾→㗋、41:4:11 変→變 等），收单落字前按（册, u, 字）跳过并列进说明，不删不改事件。每行带来源卡号；用户答「照落」时把行删掉、卡号加进 `allow`，`web_votes.vote_char` 对 allow 里的卡也不再拦。全库扫描汇总见 ai-team `domain/GM/GM2/seg-shown-1223/汇总.md`。

## [0.8.112] - 2026-12-23

> 发版说明（GM2）：**夹注乙类放行闸加「两路盲看」依据**（KX，PR 2397，basis=blind2；独立性字段 blind_a_model≠blind_b_model、saw_text=False）；**collect 遇写锁（退出码 75）记 locked**，不重跑整册、票留游标；**换包「真字变空」逐格拦**（char_to_blank）与**换包挪人裁**（uid rehome-pins）；空白页名单加史記 12 页和全上古文 001:15，新命令 `guji uid retire-pages`；待审卡有候选而 top=0 时自动取前 3（`guji pending cands-top`）；部分页单只数本单页的人裁；AI 不落格表加可选 u 列（按册＋u 排除）并补 GUJI-850 若干格；bench 失败原因留返回码和 stderr；新页型 entity_dynasty（A12）。三史重跑单最低 manager 0.8.111。

- MINOR（12-23，A12）：人审页新页型 `entity_dynasty` 1.0.0（实体朝代审）：A12 无朝代人物（GUJI-831）抽样审表逐条人判，AI 推定朝代只作参考，判 采纳／改为（选朝代）／非人物／外国人／无法判；命令 `entity-dynasty-items`（审表 tsv → items）、`entity-dynasty-apply`（结果 → 判定 tsv，不写库）。
- MINOR（12-23，GM1）：新增 `guji_manager/ops/missing_columns.py`（缺列检查口径 E：书文整册对整书参校本，缺 ≥12 字记一处；无参校本报 MISSING；只报警）。与 pack_vs_booktext／col_ink_check 并列成一套，TVQ 为 `BOOK.<ws>.<册>.MISSCOL.GAPS/CHARS`。
- PATCH（12-23，GM2）：交单时同册（book＋book_id）、同 kind 的旧「拦下」（blocked）单，新单排上后自动标「已被新单 #N 取代」（取消，写事件，交单输出里报一句）：条件是新单起步不晚于旧单（basecheck 拦下的单重交时起步必然改早）、页范围覆盖旧单（只重跑部分页的新单不取代整册旧单）；只取代 blocked，不碰排队／在跑／失败的单，新单是重复单时不动。`_base_cv_warn` 提示直接写出建议改法（`--from border_detect`）。
- bench 单失败原因写返回码、取 traceback 末行（没有就写「返回码 N，无 traceback」）；返回码 3 记「跑完、判定不过」带 wrong_admit／缺格数；不论成败清目录前把 score 输出和 bench-*.jsonl（遮盖后）写进任务结果。`guji seg unpin` 扩到 column-slots（缺省两类都撤、干跑列影响页和重跑步骤）。
- 空白页名单加全上古文 001:15（真空白页，看图确认）。
- 空白页名单加史記 12 页（01:11/13/17/23/25/53、09:202、13:140、27:116、28:28、31:100、39:56），看图核过，号已退。
- 待审卡 cands.list 有候选而 top 缺／0（网站卡面只剩「还有 N 个」，QTW 12-23）：ItemStore.put 写入口统一改正为 min(3, 候选数)；推库对这种卡告警（不拒推）；新命令 `guji pending cands-top <册>` 只改 top、别的字段不动（--dry-run 先看）；每日核对「无备选字」改读 cands.list，另报 top=0。
- 换包新增「有字变空」逐格检查（`swap/booktext.char_to_blank`）：同格／改号、旧书文是真字、新包读成 □／〓／▣／空的格逐格列出，并进孤儿格清单一起拦（放行同孤儿格：`GUJI_SWAP_DELETE_OK="旧格号=依据"`）；人裁／手改保护格不算。此前 swap_change_gate 只数真字变别的真字，这类一格都不进数。（归类表 C1）
- PATCH（12-23，CV4 提出，GM2 接入）：新待审原因 V03 `lib_tie_pair`（分不开的字对，priority 48，route human）：枚举、yaml、reasons.py 判法＋detail（字对）、文档 `lib_tie_pair/README.md`；书层 tie_pairs 缺省空时不会出现。CV4 等本版上机后再在书里打开 tie_pairs。网站待审卡原因标签表要加一行（Web）。
- 部分页单：人裁读回和「没吃进新裁定」兜底只数本单跑的页（整册单照旧）；交单预检对 row_segment.page_map: strict 且只交 <3 页的单提醒带前后页（只提醒，不自动补页）。
- PATCH（12-23，GM2）：book-text 是公开仓——标注层 fmt-land 写出处不再带投票人原号（`annotation_merge.public_who`：带冒号的 member:／anon: 一律写 web）；换包落库前扫这一章 json，有会员号／匿名号就停（guard-stop，只报条数不报值）。
- 换包挪人裁：并入别号、作废号上的人裁（锚 u 在新包里没了）按对照表找新号——裁定字＝新格现字或新格是占位／待审才挪（新命令 `guji uid rehome-pins <册> --old 现行char --new 新包char [--write]`，写 `~h` 迁移事件、锚改新 u、原事件不动）；字不同的不挪、列清单。换包（swap merge）时用户人裁还挂空（没找到格／字不同）就拦，`GUJI_SWAP_REHOME_WAIVE=<理由>` 放行；清单写进 out_dir/swap_rehome_<册>.tsv。AI 钉挂空只报不拦。（swap/u_rehome.py）
- 页表闸丢人裁改报「真悬空数」：被闸丢、又没有同字衍生行（同事件根 `~u` 行）、也没有同 u 同字人裁过闸的才算丢，消息里另写网站票条数和有兜底条数（殿本带框被丢 5,095 条里 4,743 条有兜底，不再误报；康熙 03/04 被丢 32 条里 6 条有兜底）。公用函数 `jobs/human_bind.has_derived`、`gate_dropped`；`file`／`stamped` 模式不变。
- 交单预检「缺 N 个 near_groups」误报：按目标提交自己的 corpus_pin.ITEMS 过滤仓内语料文件（不再用本机装的 cv 的表）；目标 ITEMS 读不出时不报缺文件，提示「本机 cv 旧于目标版本，先升」。
- 新增 `guji uid retire-pages <册> <页…>`：空白页退号，点名页现行号全记 gone（map 清空、cells_sha 不变），书文在用／有裁定待审事件挂着的整页不退；缺省干跑，--write 先备份、写后 verify，u_max 不动。
- AI不落格表加可选第 5 列 u：land-web 与 collect 按（册, u）排除，补整列／换包平移后格号变了也认得出同一格；GUJI-850 的 505 格已补 u
- AI不落格表：GUJI-850 里 4 格在 book-text dev 上的现行格号与原行不同（后汉书 05、24，汉书 15、23），补写现行格号行（同 u），旧版 land-web/collect 只认格号时也不会重新落上。五册补整列（后汉书 28/29/30、汉书 12、三国志 13）核过：格号与表一致。
- AI不落格表加 GUJI-850 合并册退回待审 29 格（2:1 的 25＋半格无二证 4）
- AI不落格表加 GUJI-850 三国志 R-sgz-near-wenyi 夹注半格 2:1 无旁证 8 格（CV4 核）
- collect：db sync 退出码 75（写库锁被别人持着，0.8.111 起硬拦）当成「locked」状态——不算失败、不当「blocked」重跑整册，票留游标下轮再推；整趟不因此报红。

## [0.8.111] - 2026-12-23

> 发版说明（GM2）：**写库锁缺省硬拦**（别人持锁且没过期：`guji db push/sync` 退出码 75，批跑应跳过这本、下次再推；放行 `GUJI_LOCK_WAIVE="理由"` 记日志；认「已锁定」写法）；**换图补锚与自动旧版**（anchor-shift、`--shift-revs auto`、单子 shift_revs）；**空白页不发号**（`GUJI_UID_BLANK_GATE=0` 可关）；0 字页基线收窄；`--allow-unknown` 必填理由；表册页待录清单命令；**人裁入库几处**（6042895e、0c5d4b23、09b3c6f5、e0754d49：绑定判待审但 u 一致采信、没绑上的事件不记已消费；c85af0ea、5a394372、459e359a、6bb25ac2 缺口日报；5a0d8986 现切退路缺省关；f5d07d46 整簇点选记 selection/cluster/not_gold）；basecheck 拦下的单记 blocked 不触发机器冷却；交单自动取代同册同类同起步的旧拦下单（c6c069db、cfd4e4d1）。三史重跑单最低 manager 是 0.8.111。CI 钉 cv v0.12.19（换页图补锚绑定、3c 备选列；要配 manager ≥0.8.111）。**v0.12.20 之前任何书都不要用模型切法正式换包**（manager 暂无闸认「包用了模型切法」，列入 0.8.112）；三史 103 册统一重跑仍暂停。

- PATCH（12-23，GM2）：执行机底包预检（basecheck）拦下的单记成「拦下」（blocked）而不是「失败」：这是单子起步步骤选得太晚，不是机器毛病；派单器只给近 30 分钟 failed 的短 attempt 冷却机器，原先 #31227 让 cc-B-27 被冷却、同册下一张去别台整拉。交单时只比 cv 提交号、仍只提醒（精确判断要下底包跑 cv，交单端做不了）。
- PATCH（12-23，GM2）：交单时同册（book＋book_id）、同类（kind）、同起步步骤（steps.from）的旧「拦下」（blocked）单，在新单排上后自动标「已被新单 #N 取代」（取消，写事件，交单输出里报一句）；只取代 blocked，不碰排队／在跑／失败的单，新单是重复单时不动。`_base_cv_warn` 提示直接写出建议改法（`--from border_detect`）。
- `guji pending add --allow-unknown` 现在必须同时给 `--unknown-why` 理由（写进 pending_reason_detail，并在 stderr 报数）；12-23 殿本手挂攒了 64 张 unknown。
- 新命令 `python -m guji_manager.ops.table_todo`：从册配置 page_kinds.table 和书文生成表册页「待录」清单（feedback/lists/table_todo/<书>.json），缺省干跑，--apply 写中心库并读回（GUJI-836）。
- `uid advance`：整页每格都标空（切出格、没有墨）且账里还没这页时不发号，记进返回的 `blank_pages`；已有账行的页不动，`GUJI_UID_BLANK_GATE=0` 关。（12-23 查出 191 页空白栏框页被发了近整页的号）
- 单子 shift_revs（jobs submit --shift-revs 12=5:6，或 definition 的 {"12":"5:6"}）：runner 收尾补账对该册带 uid advance --shift-revs，换图重拆一趟跑完；参与单子哈希。（0.8.111）
- 新 `guji uid anchor-shift <册> --shift-revs 旧:新 [--write] [-o 清单]`：换图重拆后给平移页上带框确认（人裁、AI 钉）补新图坐标的锚（右上原点，右缘＋上缘平移，锚带新 source_rev），与 u 对应格互核，对不上不写并报出；先 advance --shift-revs 再跑。原事件不改。
- --shift-revs 改为 auto|旧rev[:新rev]：旧 rev 不靠人填，按各页账行时间（anchor-shift 按各条事件裁决时间）对页表 created 历史自动算（预发 staged 版不算当时在用），人填数字只核对、对不上就停；anchor-shift 加 --count-only 只数需补锚的带框确认。
- **写库锁缺省硬拦**（去掉 GUJI_LOCK_ENFORCE）：`guji db push/sync` 遇别人持锁且没过期，退出码 75（临时失败），报错写谁锁的、锁到几点；持锁人（GUJI_ACTOR）照推。过期：写了「至 HH:MM」按时刻，没写的按锁文件最后一次提交起 2 小时；过期只提醒。状态写法认不出（如「占着呢」）按已锁处理并报原文；空文件才算没锁。放行：`GUJI_LOCK_WAIVE="理由"`（必须写理由，记进 ~/.guji/lock_waive.log）；`GUJI_LOCK_SKIP=1` 仍可用但也记日志。collect 的命令重试遇 75 不原地重试。批跑遇 75 应跳过这本、下次再推，不算失败。
- 写库锁判定认「状态：已锁定」：殿本锁文件这样写，旧判法只认「锁定」，`guji db push/sync` 的检查和 land-web 循环的逐册闸都把锁当成没锁（12-23 ZM 持锁期间 GM4 推库 4 次、全唐文以外的写入没被挡）。
- 存包 0 字页检查：0 字页里页型被判成跳过（label 等）的单列进 `zero_skipped` 和包注记，提醒看图（卷末短页被误判跳过）；`uid advance` 的 `blank_pages` 进 promote 摘要和 hooks 提示。
- 0 字页基线：账里有号但书文（book-text dev）该页也空的 191 页放回基线只告警（殿本 93、全唐文 76 等）；书文有字的 6 页和 1 页没有书文文件的页仍照拦。
- 0 字页基线收窄：账里有号的 198 页（换包会丢字）从已知基线拿掉，存包照拦；其余 284 页（封面题署、空白、疑缺页）仍只告警。
- AI 不落格表：GUJI-850 第二批「半格无二证」88 格（后汉书 54、汉书 29、三国志 5）退回网站待审，只挡 AI 路，人裁照落。
- AI不落格表加 GUJI-850 半格无二证退回待审的 88 格（后汉书 54、汉书 29、三国志 5；只挡 AI 路径，人裁照落，有第二证据后可单独放开）
- 存包页检查（#31235）：部分页重跑的单只拦本单跑的页（push 带 --pages），底包带来的 0 字页只告警（zero_unrun）；页检查没过记 blocked、不自动回队。

## [0.8.110] - 2026-12-23

> 发版说明（GM2）：**平移页缺省整册停（advance 缺省不变），执行机恒带严格检查**（带 u 不带框的钉在被跳过的平移页上则失败，退出码 4，在 char_decide 前停并存包），单子不用再带 GUJI_REVGATE_STRICT=1；**存包拦失败页／0 字页**（带空白页名单与已知基线，新出现的才拦）；**land-web 落字读回**（账不平退出码 2）；**待审对账修法**（本人名单缺失走退路时写明，匿名票不关卡）；新命令 `guji env-check`（只列变量有/无）；CI 钉 cv 升 v0.12.17。

- 空白页名单 config/blank_pages.json（键「书id:册:页」，要原因和看图依据）：0 字页检查认它（失败页不认）；先登记史記 24:48。
- land-web 落字加读回：每轮报「裁定数／进待落／没落原因／读票时挡掉／筛掉」账平，对不上报错退出 2；落完重读 book-text 逐格核现字，对不上列出（殿本 12-02 AI 裁定五条没落上三个月没人发现，GM2 12-23）。
- 手动存包／标 main 查失败页与 0 字页：guji products pack push 默认检查各步 _manifest.jsonl 的失败页和定字层 0 字页（登记的非正文页、闸判空白页除外），有就拒存，放行写 --allow-pages <页> --allow-why <理由>，记进包 manifest 的 page_check；pack promote 和 push --main 用同一个检查函数再核（没记 page_check 的旧包不查）；包里没有定字层写「没算 0 字页」，不拦。
- 交单提醒（不拦）：目标 cv 是 0.12.17、本单会重跑 border_detect、册配置与单子都没写 params.border_detect.bottom_bar_reslope: false 时，提示先写上或等 0.12.18（缺省开会切掉列末字）。
- PATCH（12-23，GM2，GUJI-846）：新增 `guji env-check`（只列环境变量「有/无」，不输出值、长度、前缀；点名查询缺一个退出 1）；新增 `secret_mask.mask`，任务日志／事件／任务库（`runner.redact`）和换包 git 报错（`swap.booktext.scrub`）一律先过它：按值的形状（github_pat_／ghp_、JWT、Bearer、URL 里 `user:令牌@`、postgres://）和变量名（含 TOKEN／SECRET／KEY／PASS／API／AUTH 等的 `名=值`，如 GUJI_API）打码。
- 待审对账（settle-sync）plan()：①最新一票是切坏／认不出／残坏（seg_defect／unrec／damaged）、又读不到书文时缺省不关卡（GUJI_SETTLE_NOCHAR_CLOSE=1 退回旧行为）；②同册同格最新字票与更早的人裁字不同（新旧不一致）不关卡，结果里 conflict_cards 提示复核（复审卡照旧；GUJI_SETTLE_CONFLICT_CLOSE=1 退回）；③config/settle_skip_items.json 点名的卡不关。12-23 对账误关 591 张的修法（脉经、康熙、全唐文等回放：27 张要留开卡全开、13 张不一致 12 开、75 张非字票 69 开，余下 3 张是后来有人裁／AI 确认无字，合理关闭）。
- 本人名单（GUJI_OWNER_IDS）缺失走了内置旧名单退路时，对账结果带 `owner_ids_legacy`（「名单缺失，走了退路」）并在 stderr 与 pending-settle 输出明说；owner_ids.legacy_used()。
- `guji uid advance --shift-revs 旧rev[:新rev]`：平移直接从 R2 两版页表的 crop 算（旧 rev 须是账对应的那版；只认单一 crop，缩放旋转、来源图变了报错；`manual` 项只是说明）。汉书 12 r5→r6 p36 dx=92、13 r2→r4 p33 dx=136，与 CV0 一致。
- 有页因平移被跳过时 CLI 退出码 3（其余页已入，不算成功）。
- 平移页：advance() 缺省仍整册停（标 main、uidsync、hooks 等正式路径）；`--skip-shift-suspect`（执行机 runner 用）才只跳过该页、列出，CLI 退出码 3。
- 执行机收尾补账（runner._uid_advance_local）遇退出码 3 记 ok:'partial'＋完整 shift_skipped 页号、warn、不当失败。
- 严格模式（--strict-shift-pins 或单子带 GUJI_REVGATE_STRICT=1）：配合 --skip-shift-suspect，跳过的平移页上有带 u 不带框的钉（confirm、无 bbox、无补锚档）→ 整次失败不写账，列出钉；不开严格时只跳过并列页（uid/shift_pins.py）。
- 严格停用退出码 4（StrictShiftPinsFail）；runner 恒带 --strict-shift-pins，遇 4 在 char_decide 前停（StrictPinStop）、上游产物照常存包（说明带「不可标 main／换包」）、单标失败；shift_pins 册段先收齐再一次 prefix_books。
- 0 字页检查加已知基线 config/zero_text_known.json（12-23 对 8 本 478 册现行 main 包扫出的 482 页）：基线内只告警，新出现的 0 字页才拦；看图后真空白登记 blank_pages.json，补好字后从基线删。
- DecisionsClient.iter 加 `ttl`（缓存秒数）；decision_consume 的逐册读（audit／sweep --legacy／_odd_book_rows）用 600 秒：一趟里各册共用同一份整 ws 读，不再每册按 ws＋book 扫一遍（04Z decision/list 首页「逐册遍历整本书」约 1030 次、每次约 6 万行）。全唐文 3 册、汉书 3 册与旧写法逐册一致；读量按册数摊薄（册越多越省，单册不增加量级）。（GM4）
- scripts/land_web_loop.py：每书每轮后的 `consumed-sweep --apply`（整册逐册读决定表）改成每 6 小时一次（`LAND_WEB_SWEEP_HOURS`，0＝每轮都做）。land-web 自己落的字当场已标 consumed，这步只补别的路径的欠账；land-web 每 10 分钟一轮、多书，是 12-23 04Z decision/list「逐册遍历 31–46 册、6–8 个 ws」的最可能来源（待 Web 按 UA／来源核）。（GM4）
- land-web：切分档（cut／jiazhu／main）票带的字与页面现字不同，不再落字、转待审（用户 12-23 01:10 PST「这些都按建议走」，总管转）；cv 读口同逻辑需 CV0 同步改。
- 严格停写机器可读标记 <产物根>/<册>/_strict_stop.json → 存包记进 page_check.strict_stop；pack_pages.blocks（promote／标 main 同一检查函数）拒绝，--allow-pages 放不了；存包本身（for_push）放行。
- pack manifest 加 incomplete（pack push --incomplete 原因；产物根有 _strict_stop.json 自动带）：promote 一律拒、--why 也放不过；带 incomplete 不自动标 main（新册首跑也不），push --main 直接拒。
- 底包铺回的严格停标记：本次跑完收尾（to 空）、检查通过、补账没再严格停才清；带标记的包不往看板写人审率。

## [0.8.109] - 2026-12-23

> 发版说明（GM2）：**有账的册，没 u 的格不能开待审**：新条目没 u 时拒写并落清单 reports/<册>/_land/no_u.tsv，先补 u（应急 GUJI_ALLOW_PENDING_NO_U=1）。换包 drop_new 连 cord 一起去、换包后核 char 与 cord 格集一致。uid retire-plan（只标 gone，缺省干跑）；标 main 后 uid promote 入账前自动干跑。漏列三项合看，**缺省只告警**（GUJI_COL_LEAK_MODE=block 可临时开，回放过后再转拦）。AI不落格表加 GUJI-850 的 380 格。待审条目顶层 box（按 u 在现行切分取框）。夹注格 AI 暂停仍在；GM3 的两路盲看依据（PR 2397）未并入。

- 交单提醒（不拦）：rerun／ab 起步不是最早几步、底包的 cv 提交与本单 cv 不同时，提示「底包可能过期，建议从更早的步起」（12-22 98y6h42f41 同路径连失败四单）。
- PATCH（12-23，GM2）：换包落完后核 char 与 cord 的格集必须一致（`reconcile_char_cord`）：drop_new 去掉的格连 cord 里的框一起去（康熙 03 的 37:2:2 曾只去 char），其余 cord 多格、char 缺框一律停（guard-stop）、不落库。
- 整列漏切自检主指标可转拦（标 main／close-check 2f）：缺省仍 warn（6 册回放过了再改阈值表 uncovered.mode=block；也可 GUJI_COL_LEAK_MODE=block 临时开）；只挡主指标口径（不含版心／邻叶）；banxin_merged 不自动排除；按页豁免写 config/col_leak_waivers.json（键「册id:页号」，要写原因与依据，判词仍列出）；没算明说不拦。页缘半列与边外字只告警。
- 漏列自检三项合看（只告警）：round-check 判词与 close-check 2f 加「漏列三项」（有墨 0 格列、页缘半列、边外字）；没算（没定字层／没读到原图／边外字没算）明说「没算，不代表没漏列」，不再当通过。
- 待审条目带框（顶层 `box`：夹注格用收紧字框；旧条目补框 `ops/item_reframe`，`--fix-existing` 纠已写的框）；开单入口：册有字格身份账而新条目没有 u 时拒写并报出（`ItemStore.put` 抛 NoUError；`reconcile` 不开该格、列在结果「无u」里，land 大声报；`GUJI_ALLOW_PENDING_NO_U=1` 或 `GUJI_ITEM_NEED_U=0` 放行）。
- 无 u 被拦的格落清单 `reports/<册>/_land/no_u.tsv`（书、册、格、候选、原因）；应急放行（GUJI_ALLOW_PENDING_NO_U=1）开出的无 u 条目带 `no_u_override` 记号。
- 新增 `guji uid retire-plan <册>`：按现行 main 包（或 `--products`）重算要退的号，剔掉书文在用、还有决定／未关待审／事件锚挂着的，出 可退.tsv／保留.tsv；缺省干跑，`--write` 先备份、只标 gone、写后 verify，有被挡住的号／并号／退页／叠格并回就不写，刻例引用需人核后加 `--glyph-checked`。
- 标 main 后的入账钩子（`uid promote`）入账前自动跑一遍 retire-plan（只干跑）：这份包会让账里号作废／并走／退页时，stderr 报数字，清单写到 `<数据目录>/…/feedback/uid/retire-plan/<册>.<标签>.可退.tsv／保留.tsv`；只读本机已拉的决定和待审，不扫库；失败不挡入账。
- `guji uid verify`：同页同 for_sha 已有更新的别名行时，不再核被取代的旧别名行里「主行没有的 u」（脉经 2 册 p42 的旧别名行 u18778／18779）。
- AI不落格表加 GUJI-850 退回待审的 380 格（后汉书 242、汉书 128、三国志 10；只挡 AI 路径，人裁照落，有第二证据后可单独放开）

## [0.8.108] - 2026-12-23

> 发版说明（GM2）：**换包保留清单新动作 `drop_new`**（新包新增的假格不加进书文，康熙 03 真换用；逐格键＋理由，命中 0 格报错，人裁格拒绝）。progress_volume 打错库的修复（看板读书名改走中心库）。出钉版自动并入 glyph_exclude/<工作区id>.tsv 排除名单。执行机开算前接底包预检（cv 没有该函数时自动跳过）。存包 409 同名算终态失败、StaleRenderError 立刻停单。待审条目带框。夹注格 AI 暂停仍在；GM3 的「两路盲看一致」放行依据未并入，不在本版。

- 执行机铺好底包、开算之前加一步「底包预检」（单从中间步起跑且有 base）：用本单的 cv 在子进程里调 `stale_upstream`（CV2 12-23）。底包上游产物过期就停单，失败原因写页号和最早出问题的步（单子要从那步起重交，不自动改步骤）；cv 没有这个函数跳过，预检自己出错或超时（GUJI_BASE_CHECK_TIMEOUT_S，缺省 1200 秒）只告警照常跑；耗时记进这一步的事件。
- 看板发布前先点查中心库里快照的时间（主键一行），不到节流秒数（300）就跳过：多台执行方不再各发一份同样的快照，谁先到谁发，某台停了也不会断更；读不到时间就照旧发布。
- 看板书名改走中心库连接（以前拿任务库连接读 progress.volume，任务库是 D1 guji-jobs 时每拍一次 `no such table: progress_volume` 的 500，Web 报每 10 分钟 510 次）；读到缓存 1 小时，失败退避 15 分钟，不再每拍重试；缓存过期时看板渲染不等中心库，后台刷新（不拖慢 run-one、work、submit）。DecisionsClient 的请求带 `x-guji-src`（来源标签）。
- PATCH（12-23，GM2）：换包保留清单新增动作 `drop_new`：新包新增、但看图确认是假格（如书名框上边线）的格，在保留清单写 u、新格键（须与新包键一致）、理由，换包就不把它加进书文；人裁／读者票的格和书文已有的格拒绝，命中 0 格报错停下。缺省不写则行为不变。
- 待审条目顶层 `box`（CV0 12-23）：land 对账时新条目按 u 带现行切分的框（`GUJI_ITEM_BOX=0` 关），已带框的随重切换新框，旧条目单为补框不重写；旧条目补框走 `python -m guji_manager.ops.item_reframe`（缺省干跑、只补 @alt 页用 --only-alt，已有票的 u 不动）。
- 待审条目 box：夹注格（a/b）改用同一版切分收紧后的字框（cell_shrink char_index，含备选切法），没有收紧框不写；item_reframe 中心库读回、D1 变量分段。
- 存包 409「已存在，只增不改」算终态失败，不再当环境失败退回重派（后汉书 #31127／#31140 等同名包白占机器）。交单预检加「同名包已存在」：output.change 同、cv 同的包 R2 里已有就拒，提示换 --change 名；查不了放过。
- 新增只读检查 `guji_manager.ops.pack_vs_booktext`：书文对主包按页对一遍（CV4 的 A 放行格找不到 u＋B 书文列数少于包、C 同 u 字不符过多，CV2 的 D 包里列判非正文 0 格），出 `BOOK.<ws>.<册>.PACKBT.*` TVQ 与明细 tsv。后汉书 30／28／29 册试跑与 CV4 的应报清单一致（12-23）。
- 跑管线时输出里一出现 `StaleRenderError`（铺底包的 column_warp 产物与本单 cv／册配置不符）就立刻停单、记 warn「提前停止」并失败，提示从 column_warp 起整册重跑；以前要跑完整册（#31150 约 20 分钟、24 页失败）才失败，页级失败本来就不存包。
- 换包保护阈值 shadow（GUJI-804）：_swap_records.jsonl 每行加 protect（ok／warn／block_candidate）和 protect_n（人裁格被改＋删单画字）；<100 警告、≥100 是挡 daily-merge 的候选，现在只记不挡，回放定最终数后再接。

## [0.8.107] - 2026-12-23

> 发版说明（GM2）：**自领机缺守约戳可设成不领单**：`GUJI_JOBS_REQUIRE_STAMP`（缺省不设，EXE2／Ops 从本版起可用）。提交决定前拒 target.page／col／slot 不是整数的行（夹注半格 8a 不能写进 slot，后汉书 12-23）。land-web 读量下降（先读 pending_live）；DecisionsClient 带 x-guji-src，按册整 ws 缓存只在 decision_consume 开。刻形通道：库首位与次选分差＜0.005 不单独作证。夹注格 AI 暂停仍在。

- 新增只读检查 `guji_manager.ops.col_ink_check`：对比页图上的字墨竖带与书文 cord.json 格框，找「图上有一列字、书文没有这一列的格」的页（整列漏字，账、包也漏的查得出）；输出 `BOOK.<ws>.<册>.COLINK.MISSING_COL_PAGES` TVQ 与明细 tsv。后汉书 31、史記 03、康熙 03 试跑 0 误报，汉书 12 册命中 6 页（12-23）。
- 待审条目取框函数 `review/item_frame.frame_of_u`（按 u、现行切分，带 wh 与 cells_sha）；char-cord 导出：cord 每页写 `cells_sha`（戳带 `@alt`＝两套切分），只这些页的 cord 格加 `u`（`--no-cord-sha` 关；不给 cells_sha 逐字节同旧）。条目写入和重发另做，等 Web 读口上线。
- PATCH（12-23，GM2）：提交决定前（`decisions_sync.check_keys`，pending 推送、submit_events、divert 都过）拒 `extra._ev.target` 的 page／col／slot 不是整数的行，报前 5 个 id。夹注半格字母（8a）只能在 key 里，不能整个写进 slot（12-23 后汉书 sanshi-gold-1222 批把 8a 写进 slot，cv 读口 Event 校验失败，整本书的准备人裁自检都挂）。
- 自领机没有 guard.stamp 也能不领单：环境变量 `GUJI_JOBS_REQUIRE_STAMP` 设成匹配执行方名的正则（如 `^cc-C-\d+$`）就生效，只管命中的机器；缺省不设＝老规矩（没用过 guard 的机器照领）。12-23 cc-C-4 用自己的 sleep 循环守约、没有 stamp，守约收工后领单被回收（#31036、#31077）。派单机 cc-B、常驻服务器 srv- 不命中、不受影响。
- DecisionsClient.iter 加 `cache=True`（缺省关）：只给 book 时整 ws 按 ts 索引拉一遍缓存 45 秒、本机按册筛（服务端「ws＋book 按 ts 排序」无对应索引，每页先扫该 ws，是 12-23 04Z decision/list 首页 ~1030 次读量的来源）。只有 decision_consume（vol_rows／_odd_book_rows，sweep／audit）开了；cli_cellvotes 跨批去重是写前查重，不开；写前查人裁的不开。汉书 2 册、全唐文 1 册与旧写法逐条一致。
- DecisionsClient 每个请求带 `x-guji-src: <GUJI_ACTOR>/<命令名>`（原来没有，04Z 拆不出来源）。（GM4）
- DecisionsClient.rows_page 加 `cache=True`（缺省关）：给了 book＋level 时整本（ws,level）不带 book 拉一次进程内缓存 45 秒、本机筛。缺省行为不变（服务端按册取每页要扫该 ws 该级别全部行，是 12-23 04Z decision/list 首页读量的来源，根治要 (ws,level,book,rowid) 索引或读本机已拉的 decisions/）。只有 submit_gate.central_no_rev_n 这个只读统计开了缓存；凡「先查有没有人裁再写」的调用点都不开（GM4）。
- land_web.current_items：先读小表 pending_live，没有的合成一次 json_each 查询回历史表。原来 `item_id IN (90 个)` 在 pending_items 上只走 ws 前缀（索引以 src_path 打头），每 90 个 id 整读该 ws 全部历史行，是 12-22 23Z/12-23 00Z D1 读量高峰的嫌疑之一（GM4）。全唐文 60 条核对与旧写法结果一致。

## [0.8.106] - 2026-12-23

> 发版说明（GM2）：**`guji decision push --dry-run` 从 v0.8.26 起一直会真推**（没把干跑传下去），本版修好（0cbf07dc）；12-17 到现在用它当干跑的，可能已经真推过，按决定 id 推不会重复，但请自查。同册抢单互斥（自领不抢同册刚派出去、还没被领走的单，10 分钟后放开）。land-web 骨架数据目录隔离（不再清别人的 GUJI_DATA_HOME 副本）。GM4 三史 u 错位落字闸：账里该 u 的格号与书文不一致的票不落、列进 root/待换包后落/<书>.tsv 每轮重试（后汉书 4,994、汉书 1,412 格要换包后才能落）。落库按 u 取图缺省开（GUJI_GLYPH_U_STRICT=0 关）；匿名老票暂停自动落（GUJI_LAND_WEB_ANON_NOROLE）。夹注格 AI 暂停仍在。

- PATCH（12-23，CV0）：待审卡候选 `cands/1` 排序：整理本字只有「整理本」这一份证据（无校准 p、库相似度不是最高、上下文 logp 没高出 3）时，单字识别（cv 3f glyph_ocr）首选把握 ≥0.95 的刻形字排第一、整理本字第二（GM4 康熙 04 167 格：羙→美、觧→解、飲→飮…）。只改先后，不删候选、不动放行；没有识别分的书一格不变（现在只有康熙带识别分）。开关 `GUJI_CANDS_OCR_FIRST` **暂缺省关**，康熙＋另一种版式各一册量完、首位没越改越错，就在同一版里改成缺省开（不长期关）。
- 交单预检「--from 从中间步起、base=main 却没有 main 包」现在按单上的书仓（ws_repo／ws_glob）取 R2 工作区名，交单机没配工作区也能查（以前只提示「没核」就放过，#31095 到执行机才「R2 里没有产物包」）；拒单时列这个书仓下 R2 里有包的册、提醒核册名写法。执行机铺底遇到「R2 里没有…产物包」算终态失败，不再当环境失败退回排队换机器重试。
- PATCH（12-23，GM2）：同册抢单互斥。派单器派出、还没被领走的单（queued 且 10 分钟内有 dispatch 事件）也算占用同册：自领机（不指定单号）不再领同书同册的另一张（#31052/#31053、#31039/#31041、#30931 的竞态）；超过 10 分钟没被领走就放开；派单按单号领自己那张不受影响。`GUJI_JOBS_DISPATCH_HOLD_MIN` 改分钟数，0＝关闭。只多读同册 queued 单与它们的 dispatch 事件（走 job_book／event_job 索引）。
- 修：`guji decision push <ws> --dry-run` 没把 dry_run 传给 push_pending，会真推并删 pending（12-23 04:05Z 误推 988g25ri0x 3 条）；现在干跑只数不推。decision 其它子命令、`guji db pull／branch` 收到 --dry-run 直接报错。加全仓检查：收了 --dry-run 却没用、调用唯一带 dry_run 参数的函数却没传，测试失败。
- glyph.db 导出指纹（`export_signature`）把 admissions.evidence 和 evictions 算进去：只补 level 时以前指纹不变，`db push --with-glyph` 判「没变」不导出，推库显示成功实际 0 变更。旧状态里记的 v1 指纹按前半部分比，升级后不会整库导出一次。`db push --with-glyph` 没导出时在 stderr 明说，写入后要从中心库读回，别读本机工作区。
- 落库取图按 u：`glyphdb_admit` 里事件带 u、在现行切分的绑定里却找不到时，不再退回按格号取图，不取图、不进库，计入 `unbound` 并列在 `unbound_keys`（两套切分格号错开时按格号会取到别格，脉经 v2:1:14:9:17a 标冷、图是惡）。没有 u 的旧事件照旧按格号再由备选切法闸核。`GUJI_GLYPH_U_STRICT=0` 关闭。
- `guji_jobs guard` 收工（正常、异常、被打断）立刻把 guard.stamp 改成已过期，不再留 120 秒有效期（#31036：守满后 120 秒内机器又领了单，会话已收工、容器被回收，单失联）。stamp 只改旧不删（删了等于没用过 guard，反而放开领单）。
- PATCH（12-23，GM2）：`guji feedback land-web` 的骨架目录（缺省 ~/land-web/ws/<ws>）每趟会把 `.central-state.json` 的 base 清空；若 `--root`／GUJI_LAND_WEB_ROOT 指到了真工作区，之后推库会报「字形库快照本机文本已变」（史記 12-23：base 只剩 44 条）。现在认出状态基准里有骨架不会拉的路径（非 books/ config/ feedback/）就拒绝重置并提示改用专用目录；骨架状态带标记 land_web_skeleton。
- PATCH（12-23，GM2）：`guji feedback land-web` 的骨架数据目录改放 `<--root>/data-home`（运行期间覆盖 GUJI_DATA_HOME，子进程继承）。原来数据目录＝$GUJI_DATA_HOME/<分支>/<工作区 id>，同工作区 id 的副本共用，骨架重置状态会清空别人新拉的副本的 base（史記 12-23 SJ 的 gdh_p）。
- 读者票「匿名号自己确认自己」不再算人裁（CV0 12-23，同 cv 0f4054b3 口径）：新 `reader_vote`，evidence／decision_ai_gap／pin_level／ai_hold／land_web／settle_sync／pack_stats／char_track 统一用它（优先 cv `anon_allowed`，旧 cv 退回 feedback.events）。
- 本人匿名号（owner_ids）与 cv 白名单一样不算自确认；`GUJI_LAND_WEB_ANON_NOROLE=1` 让 `is_unvetted_anon` 放开（＝12-19 旧口径，用户答复后用）。
- `guji uid advance`：book-text 里的号高过账 u_max 时在发号前报出（结果带 `u_max_gap`），`GUJI_UID_STRICT_UMAX=1` 则停；新增 `guji uid set-umax <册> <N> [--write]`（册级行抬账 u_max，只增不改）。
- land-web 提交标题按事件级别写（人裁／AI级），不再一律写「网站人裁定字」。
- `ruling_void --kind confirm` 撤完若有格在**本册**里既没有开着的待审卡、也没有别的有效（human／ai）裁定，实删时缺省拒做并列出这些格，要先 `pending add … --from-void --expect-u` 开卡（或确认另有人管后加 `--allow-orphan`）；演练也报「无卡孤格」。按册＋格号＋u 三者查，不会被别册同 u 撞号骗过（`orphan_cells`，tests/test_ruling_void_orphan.py，全唐文／史記两册回放）。

## [0.8.105] - 2026-12-23

> 发版说明（GM2）：**夹注格 AI 放行暂停仍在**，本版只加「点名批次」通道，名单缺省为空、不放行任何格，KX 的夹注各批要等 CV4 签认后加批名才走；整机重启后读回上次最后几行并写明距最近一次 run-one-wait 发起多少秒；pending add 加 --expect-u／--from-void 防 u 跨册撞号。

- `guji job run-one-wait` 每次开始／返回都写 `~/.guji-jobs/wait-log.jsonl`（含距上一次返回的间隔）；整机重启后第一张单的「整机重启前的资源」事件加一句：最后采样时是在两次 wait 之间（会话空档）还是正在 wait 里。
- `guji pending add` 加 `--expect-u 格号=u` 和 `--from-void`：重开『裁定已撤』的待审卡必须同时给册（位置参数）和每格的 u，u 与现行身份账不等就拒；u 每册自己编号，跨册会撞号，只按 u 找卡会开到别册的格（12-23 全唐文／脉经／汉书误开 31 张）。
- 刻形通道（GM3，221f70db）：release_gate／写入闸认 `basis=carved_form`（库首位＝看图＝写入字才放，文意不算证据，看不清不放）；夹注格 AI 暂停期间可走的「点名批次」名单（`tools/dianjiao/ai_hold/夹注格AI放行批.txt`，**缺省为空**，加批须 CV4 签认）；点名只决定哪批可走，每格仍过代码检查（刻形通道：库首位＝看图＝写入字＋上下文真字够数；其余过 jiazhu_ai_allowed），land-web 与 settle_sync 共用 `ai_hold.jiazhu_batch_cell_ok`（97cdf619，GM2 审后 GM3 改）
- `sample_retire.retire_db`：在本机 glyph.db 里只退样本（f017fef1）；命令速查：bench 单一律按册拆、单张不超过 20 分钟

## [0.8.104] - 2026-12-23

> 发版说明（GM2）：**0.8.101～0.8.103 的 `guji job submit` 一律崩（UnboundLocalError：cmd_job 里 set-min 分支的局部 import 把 SP 变成局部名），本版修好，请所有线升到 0.8.104 再交单**；并新增 tests/test_jobs_cli_locals.py 防回归。另：推库闸「拒推已退样本」改成只拒撤字＝入库字的（ZM）；land-web 与收单挡旧票的册名折叠名单（GM4）；`guji seg model-cuts`（CV2，SGW 用）；CI 钉 cv v0.12.16。

- PATCH（12-22，CV2）：新增 `guji seg model-cuts <切线.jsonl>`：把模型切线（原图 y）换成整列格表（列图坐标，列歪、三段折线都照 `ColumnMapper`），夹注 a、b 按行配对；格数差不是 0／1、左右错开、出列图、已有人钉的列不转并写明原因。缺省只出草稿、叠框图、格号对照；`--write` 须用 `--only` 点名看过图的列，写成的钉带 `label_origin: model` 与 `input.cut_source`，`--list` 能列出来撤掉；`--alt-table` 出 `row_segment.alt_cuts` 备选表。不动产线步骤。实测全上古文 001、002 的 175 列：转成 141 列，抽 24 列看叠框图位置都对。
- 推库闸「拒推已退样本」改成只拒撤例行的字＝这次要入库的字：改键把新样本放到被撤过的旧号上（撤「曰」、现入「無」）不再误拦；说明里列出每条的撤字、现入字（字读不出的按拦、标「字读不出」）（ZM 提，GM2）
- 修 `guji job submit` 在 0.8.101～0.8.103 一律报 UnboundLocalError（set-min 分支的局部 import 把 SP 变成 cmd_job 的局部名，GM4 19be7afd）；新增 tests/test_jobs_cli_locals.py：静态查「函数里的 import 盖住同名模块级名字又在别处用」，并真跑 submit --dry-run 与 set-min 分支，复现旧 bug 时两条都红；CI 钉的 cv 升到 v0.12.16（GM2）
- 新增 fold_hold.py：册名折叠名单（config/volume_fold_hold.jsonl）点名格的旧票，land-web 快道与收单写事件（cellvotes）也不落／不写，与 cv 读口同一判断；land-web 骨架多拉该名单。对所有书生效。

## [0.8.103] - 2026-12-23

> 发版说明（GM2）：**推库闸：撤过例的实例／范本不能再被推回库（殿本 913 条被推回的问题）**；执行机每 20 秒采资源落盘、整机重启后读回上次最后几行；页表闸丢人裁的数法按 cv 能力分；文渊阁切分修复预检按内容认；退样本工具 sample_retire 与 glyph_prov_fix；uid rebind。`uid advance --shift` 仍未经真数据验证，先别用。

- 推库新闸：把撤过例的实例／范本又推进库（撤例行时间不早于入库时间）时拒推并列出 id；撤例之后正常重新入库的不拦；只看这次新增的行，库里存量不拦。应急放行 `GUJI_ALLOW_EVICTED_REPUSH=1`。起因：殿本 913 个撤例后又被本机库推回（GM2-1223）。
- 执行方在跑单期间每 20 秒（GUJI_JOBS_RES_LOG_S）采一次本机资源（可用内存、盘余、cgroup 用量与 OOM 计数、内存压力、load、最大三个进程）追加写 `~/.guji-jobs/res-log.jsonl` 并 fsync；整机重启后第一张单把上一次开机最后几行与内核日志线索记成 warn 事件「整机重启前的资源」。心跳上报频率不变。
- 页表闸丢人裁的数法按 cv 能力分：cv 带丢弃清单（`char_decide/_revgate_dropped.json`）以文件为准，没文件＝0；有补锚没清单的版本不报（原件数会把已补锚的也算丢，#30938 误报 7 条）；旧版 cv 仍按原件数（不当 0，#30778 丢 185 条仍看得见）。探测按内容，不按 sha。
- 退样本：找「仍当样本」要按撤例后是否补回判（glyph_evicted.evicted_now，撤例之后又有准入算在库）；之前用「有撤例行就算撤了」漏了康熙 03 兹→茲／晋→晉 4 格。ops/sample_retire.py 带测试。
- 文渊阁切分修复预检也按内容认（标志在目标 cv 对应文件里就算带：frame_edge_rules、end_band_clamp、jiazhu_ref_mismatch），不再只靠 sha／最早 tag；rc 分支摘来的修复不会误拒。没有标志时仍按 tag、祖先认。

## [0.8.102] - 2026-12-23

> 发版说明（GM2）：本版建在 GM3 的 v0.8.101（dev 提交 2bdf4e43，当时没合 main、CI 因 import 环红）之上，**含 0.8.101 的全部内容并补上消环**；以后发版一律经 GM2。
> **`guji uid advance --shift` 未经真数据验证（要等汉书 13:0482b 验过），先别用。**
> 要点：执行机心跳记内存／盘峰值；脉经、后汉书的 cut- 系 bench 整册拒收、要按页段拆；`guji job set-min` 改排队单最低版本；rc 与对 main 的 PR 的 CI 钉 cv 已发版 tag；central-gc 读 list_rows、引用读不到整体拒删；放行口径收紧（2:1／低置信／页戳／拦字表读失败，GM3）；human_revoked 来路不再当人裁、网站票切坏档机器字不算人裁（GM4）；pending-settle 可只关指定格；补锚预检按内容认。

- 增（12-22，CV2）：整列漏切自检 `check_pack` 多记 `seg_defect_cols`（多切／错位簇）：列内多数格放行，却有连续≥2 格未放行（不含列头串）且带 `seg_defect` 疑点（后汉书 08:105 第8列「六萬」切成三格）。只读定字层不看图，阈值见 `config/cut_conservation.json` 的 `seg_defect`。后汉书 32 册 ★main 包扫出 79 列，看图 30 列 13 真多切、17 误报（字读不出但格是对的、空头格），精度约五成，不够登记指标；只记录，不发指标，不进 close_check／round_check。
- `guji bench run cut-… --job` 在脉经（99k3i35yww）、后汉书（988g25ri0x）上不带 `--arg pages=` 就拒收整册，提示按页段拆（`--allow-whole` 放行）。这两本的整册切分 bench 已让多台 16 GB 无 swap 的执行机整机重启／失联（#30810、#30811、#30863），原因待量内存。
- `central-gc`：线上单、冻结记录改读 `list_rows`（dataset=proofing／freeze；超 2 MB 的旧整文件仍读 `files`），按 ws＋索引／主键范围分段读，不再 `files LIKE` 整表扫（12-22 中心库防扫表会拒）；新增第 8 条保留规则：book-text 各册 `cord.json` 的 `producers.cv.snapshot` 点名的包、`rev` 对得上的最新包要留，本册没有 cord 的整册留；任何一类引用（线上单、冻结、cord、任务库、bench）读不到 `--apply` 整体拒删。加 `--book-text`。（GM2 12-22，CV0 提的漏保护）
- `guji uid advance --shift` 平移表一页只许一行（同页多次换框须合成一行，报错时给合成值），平移后旧框反而更对不上新切分时停。
- CI：rc/** 分支和对 main 的 PR 的 test 钉 cv 已发版 tag（test.yml 的 CV_PIN，现 v0.12.15，升配套 cv 版本时改这一处），不再被 cv dev 日常变动卡发版；日常推 dev 和每日定时仍跟 cv dev（CV0 12-22 同意，GM2）
- 新增 `guji job set-min <号> <X.Y.Z>`：改排队单的最低 manager 版本（不进指纹，只有排队中的能改，记事件）。康熙 03 #30900 用它压住旧版执行机。
- PATCH（12-22，GM2，#30842／#30844）：文意 L2 编码器自检在官方权重能加载、本机也有 safetensors 分片时同样报 `OK_DIR`，把这份已拼好的目录经 `GUJI_CTX_ENCODER_DIR` 传给每个单子进程，免得管线多进程第一次并发拼分片互相截断（个别进程加载失败，之后每页 EncoderUnavailable）。不论单钉哪版 cv 都生效；权重逐位相同，判定不变。
- 执行方心跳每拍采一次本机资源，记本单的可用内存最低、cgroup 内存最高、盘余最低，随原来的「资源」事件写回；可用内存低于 1500 MB 或盘余低于 3 GB 写一条资源告警（每 10 分钟最多一条，阈值 GUJI_JOBS_WARN_MEM_MB／GUJI_JOBS_WARN_DISK_GB）。12-22 脉经 6 #30810 在派单机上整机重启、查不出原因，原来每 3 拍才采一次、尖峰漏掉。
- 交单预检加「网站票补锚」（现查，对所有书生效，按内容认不按 sha）：册 yaml 写了 source_rev、中心库本册有锚里没 source_rev 的人裁，重放定字的单目标 cv 不含补锚修复就拒。认补锚看 cv 的 core/decision_rows.py 里有没有 `_stamp_web_rev`，读到文件却没有标志时版本 ≥ 0.12.16 仍算带，更旧才拒；认不出只警告。rc 分支摘来的修复（sha 不同）不再误拒；v0.12.15、v0.12.11 仍拦。确要先跑（对照臂）设 GUJI_REV_ANCHOR_WAIVE=1，别用 --no-precheck。12-22 康熙 03 #30766／#30778 丢了 178／185 条人裁仍 succeeded。
- `guji uid advance --shift <平移表.tsv> [--shift-book 书名]`：拆页重拆换了页图后，旧账框按平移表（册 页 dx dy，或 CV0 的已换页表）挪到新图坐标再配 u，账行记 `shift`；不带表却整页框系统性平移（大批格对不上、平移后对得上）时停（`ShiftSuspect`），提示补表；逃生口 `GUJI_UID_SKIP_SHIFT_CHECK=1`（GM2 12-22）。
- `guji uid rebind`：书文用的号被账换成别的号、原号在账里记 gone 且没人用时，追加行把原号换回（只增不改，不发新号；作废号不复活）。殿本 85 格抬头格（负槽 -1）用它补齐。
- majority／near-wenyi：2:1 不可写；低置信票无第二证据不可写；真写必须带 `--products`（取不到页戳不写，`--no-page-sha` 才可免）。
- wenyi-batch prep：判字候选并入字库前 3／near_shape.pair／图识别首位（不标机器选）。
- ai_hold.block_new：读中心库失败（400／5xx／超时）一律抛出，不退回已撤清单继续放。
- 夹注半格 AI 放行解除条件 `jiazhu_ai_allowed`（上下文＋第二证据＋非异体）接入 land-web。
- ai_hold.block_new 读中心库遇 400（缺 x-guji-src 等）改为抛出，不再当「没有结果」放行；5xx 仍回退到已撤清单。
- 字形库来路 `human_revoked_<日期>`（刻例退样本，方案 C）不再被当人裁：新增 `feedback.levels.is_human_prov` / `HUMAN_PROV_SQL`，consumers（入库升级／降级判断）、glyph_ncc、rebind_audit、glyph_refresh、glyph_ledger._prov_class 全部改用；`human_stale_*` 仍按旧口径算人裁。

## [0.8.100] - 2026-12-22

> 发版说明（GM2）：**交单（job submit／submit-round／bench run --job）必须先设 GUJI_JOBS_WHO，没设就拒**（已通知各线）。**文意判字模型在 torch 2.16 执行机上跑钉了旧 cv（含 v0.12.15、v0.12.16）的单会部分页失败，本版修复（自检把模型目录传给各单子进程）；执行机请升到本版。** **补锚预检会拒掉康熙 03、殿本等册的定字重放单，直到补锚版 cv 出来；豁免 GUJI_REV_ANCHOR_WAIVE=1。** 另：新行认旧号（史記改记 AI 的新号不重复消费）；标注层按书开关与条数只增不减的闸（康熙 03 被清成 1 条的修复）；页表修订闸丢人裁读回告警；夹注格 AI 级事件结案前过放行闸（GM3、GM4 关「夹注格AI暂停」开关前必须已有这一版）；uid sync 推库闸；换图页人裁出账（cellvotes ledger）。

- land_gate（shadow）加「标注条数骤减」检查：do_book 在标注层重建后比旧条数，旧≥5 条且新＜旧一半记 annotation_drop（只记不拦，不影响落库）。康熙 03 12-21 被清到 1 条的根因是 0.8.72 前没框的包换包会清标注层（dd025220 已修），本次补回归测试（99 条 cv＋1 条人加，没框包落字后 100 条全留）。
- 新增 `guji cellvotes ledger`：换图源（页表出新 rev）后，对比新旧两版页表里图变了的页，其上每条人裁必须有去处（迁到／回待审／作废），合计须等于原条数；没跑迁移就有人裁、或有无去处的，exit 1。输出 ledger.tsv（每条人裁的去处和锚特征：只有格键的重点核）。三史重拆整批重算前用。
- 新行认旧号：带 payload.relevel_of 的新事件，旧号各消费者已记账的，新号替它记（note「relevel_of 承接」）；events route、db sync 导回、漏消费报告都认。史記改记 AI 的 138 行不会被重复消费（GM2）
- 交单（`guji job submit`、`submit-round`、`guji bench run --job`）要求设 GUJI_JOBS_WHO：没设就拒，提示「export GUJI_JOBS_WHO=<花名册名字>」，脚本／测试确要匿名设 GUJI_ALLOW_ANON_SUBMIT=1。原先只在 stderr 提醒，12-22 近 600 张单里 87 张提交方记成主机名「vm」，完成通知发不出去、事后查不出是谁（#30792／#30793／#30818）。取消、插队、重排仍只提醒。
- 交单预检加「网站票补锚」（现查，对所有书生效）：册 yaml 写了 source_rev、中心库本册有锚里没 source_rev 的人裁，重放定字的单目标 cv 不含补锚修复（950eeaf8、1919a79a）就拒（含它们的 cv 自动放开；确要先跑设 GUJI_REV_ANCHOR_WAIVE=1；查不到只警告）。12-22 康熙 03 #30766／#30778 丢了 178／185 条人裁仍 succeeded。
- 跑完读回加「页表修订闸丢人裁」：册 yaml 写了 source_rev、人裁事件锚里没有或不符被闸丢的条数大于 0，写 warn 事件「需核对」并记结果 rev_gate_dropped（单子仍 succeeded，通知里带 ⚠）。12-22 康熙 03 #30778 有 185 条网站票这样被丢，成功了没人看得出。
- 同一条单连续两次报一字不差的环境类错误（瞬时超时除外），不再自动退回排队再派：落 failed、走失败通知告诉提交方。12-22 康熙 03 #30776 在 cc-B-23、cc-B-48 报同样的错，还一直被退回再派。
- settle_sync.plan：夹注半格的 AI 级事件要过放行闸才结案（release_tier=B 且字不在混用字组己已巳/日曰/千干），否则卡保持 open；开关关掉后仍把关，人裁/读者票、正文格不受影响（GM2 12-22，用户 GUJI-817）。
- `guji uid sync`：要推中心库的入账，包标签不是现行 main 包时默认停（`blocked_non_main`，没写没推）；确要用备选包入账加 `--allow-non-main`（环境 `GUJI_UID_SYNC_ALLOW_NON_MAIN=1`），行的 src 带 `+non-main` 留记录。标 main 钩子、本机试验单（不推库）不受影响。（12-22 汉书 07 备选包按 promote 进了账，书还是旧切分。）
- 新增 tools/dianjiao/ai_hold/AI不落格.tsv：书线核图后给的「AI 字不落」格（按格号），收单每轮生效；史記先登记 52 格。
- 只改字的落定（land-web／收单人裁）不许减标注条目：sync_annotation 加 shrink_ok（换包才允许缩），康熙 03 被清成 1 条的回放用例。
- 收单留证：ledger.json 记计划改字的格清单（apply_cells：格、旧字、新字、来源）和 AI 备注（ai_notes），干跑也有。
- 网站票优先用点选时刻 t（没有 t 的旧票用 ts）判先后；land-web 把 via（同字歸並 via=group）抄进事件；同组 t 相同的几十张票不丢。
- PATCH（12-22，GM2，#30842／#30844）：文意 L2 编码器自检在官方权重能加载、本机也有 safetensors 分片时同样报 `OK_DIR`，把这份已拼好的目录经 `GUJI_CTX_ENCODER_DIR` 传给每个单子进程，免得管线多进程第一次并发拼分片互相截断（个别进程加载失败，之后每页 EncoderUnavailable）。不论单钉哪版 cv 都生效；权重逐位相同，判定不变。

## [0.8.99] - 2026-12-22

- PATCH（12-22，Web，GM3 请，Worker v0.1.76 已上线、正式库 decision_void_log 已建（Sheldon 12-22「好，留底」））：`DecisionsClient.void` 加 `by`／`reason`（随请求送给 Worker，记进撤销留档 decision_void_log）；新增 `void_log()`（查留档）与 `restore()`（放回，缺省演练）；`ruling_void` 真删时把 `--by`／`--reason` 带上，报告里带 Worker 返回的 `void_batch`（`--ids-file` 撤只在 text_decision 里的行时，Worker 留档是唯一底）。旧 Worker 忽略这两个字段，向后兼容。
- PATCH（12-22，另一线已合 dev）：`uid_book_diff`——页级「账和书是否同一次切分」扫描，空格口径分流（提交 9d81892f）。

## [0.8.98] - 2026-12-22

> 发版说明（GM2）：执行机每单结束清掉不在用的临时目录（一台机器约多出 27G，用户点名要的）；保留清单第 5、6 列执行、不认识的值报错；书文已作废的号不许复活；product_invalidate 标过期页的闸（出过 v0.1 的册不标、单次超 200 页停）；密钥仓落后告警。史記在「新行认旧号」（0.8.99）发出前继续不跑消费步骤。

- 提交信息「依据」行（接上条）：do_book 的 shadow 调用已接事件真查（evidence.lazy_event_check：有「事件」依据才连库，工作区 id 取 workspace.yaml；读不到按没依据）；land_gate 记「依据核对层数」，只核形状的（`类型:format`）单独计数，12-29 回放可看有多少没真查。
- 字格身份账：写 `revived`（作废号复活）之前先查 book-text 的 `u_retired`（含 dev 上的；`advance`／`promote`／`sync` 都经 `advance`，`guji uid revive` 也查）：号在名单里就拒写、一行不加，提示发新号；读不到 book-text 也停。逃生口 `GUJI_UID_SKIP_RETIRED_CHECK=1`。起因：后汉书 03:127 的 12 个号、04:120 的 u39616 复活后会和 book-text 校验（作废号不许复活）冲突。
- PATCH（12-22，GM2）：执行方领单前每小时查一次本机密钥仓（guji-dev-secret）落后 origin/main 几天，超过 1 天就在日志里警告，`guji job selfcheck` 也报；判不了（没克隆、取不到 main）同样告警。直接 `fetch origin main` 比提交时间，不依赖分支上游；只报天数，不读不打印任何值，也不拦单。起因：执行机的密钥仓克隆在会话分支、没设上游，`git pull --rebase` 一直失败而报错被丢掉，机器长期用旧密钥。
- pending_stats：doc.settle_hold（seg_defect/unrec/damaged）的卡单列（n_hold／by_hold），不算进待审数；旧数据没有该字段结果不变（GM2 12-22，配合 GM4 结案口径）。
- 每单结束和下一单开头，清本机所有不在用的临时目录：`guji-cold-*` 不分单成败、不看有没有 `.guji-job` 标记，只要没有进程在用（扫 /proc 的命令行、环境、工作目录、打开文件）、对应单不在排队／在跑、超过 2 分钟宽限就删，顶层 json／log 先拷到 ~/guji-cold-keep；登记过的其余临时目录（`cold_dirs.TEMP_PREFIXES`：guji-snap-、guji-idx-、guji-backup- 等）超 6 小时且没人用也清。原先要有标记且单已成功才清，旧目录、非 pipeline 单留下的都不清（12-22 cc-C-22 一单跑完 /tmp/guji-cold-* 27G 没动）。新建这类临时目录要把前缀登记进 TEMP_PREFIXES。
- PATCH（12-22，GM4）：`product_invalidate` 加两道闸，防「一次真跑 events route 把整册旧裁定的页全标过期、再被 rerun --stale 整册重跑」（史記 dry-run 5,466 页）：
  A 闸——出过 v0.1 的册不标（事件照记账）：名单取 progress_volume（stage 为 rough／fine／released 或登记了 text_version）、环境变量 `GUJI_INVALIDATE_FREEZE`（逗号册号，ALL＝整个工作区）、工作区 `config/product_invalidate_freeze.txt`（一行一册）；进度表 stage 不一定记着出过 v0.1（史記各册还是 pipeline），要手工补；
  B 闸——一次要标的页数超过 `GUJI_INVALIDATE_MAX`（缺省 200）整次停下，不标、不记账，errors 里写涉及哪些册各多少页；确认后设 `GUJI_INVALIDATE_ALLOW=1`。
  dry-run 同样报闸。测试见 `tests/from_cv/test_product_invalidate_key_fallback.py`。

## [0.8.97] - 2026-12-22

> 发版说明（GM2）：换包「旧页有真字、新包整页没了就保旧页」（一册最多保 2 页旧页，超过整册拦；页上的号在账里已作废就拦）；认用户本人票的名单改从环境变量 GUJI_OWNER_IDS 读，没设时退回内置名单并告警（内置名单这一版不删——**开工先导出密钥**，看到「用内置名单」的警告请回 GM2）；提交里写依据的解析（只记不拦）；三方差脚本（只读）；settle_sync 对切坏／认不出票的处理；collect 记 ai_stats。

- 提交信息「依据」行（GM4 定，GM2 实现，land_gate shadow）：新增 guji_manager/evidence.py，写法 `依据: 类型｜格号,格号｜位置`，类型五种（图／参校／同位／事件／点选）；写用户字只认事件、点选，少字放行只认图、参校、同位；解析时核真有（图路径在、事件 id 查得到——需调用方给 event_exists 回调，默认只核形状、checked=format；同位核邻格在新包同页且同字）；位置带会员号／邮箱／令牌依据作废（同 ai-team pre_push_check 规则）。land_gate 的 real_to_blank 遇有成立依据的格记 note（waived_by=提交依据），否则仍是 review。只记不拦。
  补：「事件」依据可真查中心库（evidence.make_event_check，只按 (ws, book, u) 走已有索引 text_decision_cell，不 LIKE、不整表扫）：事件在这格 u 上、用户级（human，或 reader 且已确认）、值＝要写的字、之后没被别的人裁／已确定裁定盖掉；读不到库按没依据。land_gate 记「依据核对层数」，只核了形状（format）的单独计数。do_book 的 shadow 调用暂不传回调（要有中心库 ws 与读令牌），转强制前必须接上。
- 换包：旧页有真字、新包这页不存在或没有任何真字（页缺、全空），不再拦整册，改成**保旧页、其余页照换**（do_book 里先把旧页的格与 cord 框原样放回新包，写 kept_old_pages.tsv、打一行提示，要看图确认）。一个真字也不许随整页消失。只有占位格的旧页缺失仍按原闸拦；GUJI_SWAP_PAGE_WAIVE／GUJI_ALLOW_PAGE_DROP 设了仍是真删页（行为同前）。近一周 159 个换包提交回放：只命中 11 页（全唐文 5、汉书 4、后汉书 2），都是真字页，没有误碰正常空白页（GM2 12-22，总管令）。
  补：一册保旧页最多 KEEP_PAGE_MAX=2 页（依据：159 个换包提交里一册最多 2 页），超过仍整册拦；保旧页后查编号账，页上 u 账里已作废（包里这页 0 格被记 gone）就拦、要先查包再 uid revive；新包完全没有这页时账不动、书账一致。保留页写进提交信息正文（⚠ 保留旧页）和 do_book 返回的 kept_pages，land_gate 记 note。
- PATCH（12-22，GM2）：用户本人的网站身份名单改由 `guji_manager/owner_ids.py` 统一读取（环境变量 `GUJI_OWNER_IDS`（JSON `{"member":[…],"anon":[…]}`）或 `GUJI_OWNER_IDS_FILE`，随密钥导出下发）；`voter.is_owner_by`、`land_web`、`decision_ai_gap.is_real_human`、`ops/exclusion_reconcile` 四处共用同一份。名单读不到／坏／空会报 `OwnerIdsMissing` 停下，不当空名单。过渡期没设环境时退回内置旧名单并在 stderr 告警（`GUJI_OWNER_IDS_LEGACY_OK=0` 可关）；后续版本去掉内置名单。测试与文档里的号全换成假号。判级无变化（史記、全唐文共 18.9 万行决定逐行新旧对照一致）。
- 新增只读脚本 `python -m guji_manager.ops.uid_book_diff`：按册对比中心编号账与 book-text 书文（u 搬家、作废号被复用、账有书无、页被清空），输出 TVQ jsonl 与明细 tsv，不写任何库。
收单留证：ledger.json 加 ai_stats（AI 候选、人裁已覆盖、被人跳过挡下、晚于人跳过放行、排除名单、放行闸挡下文意路/看图路）。
切坏／认不出／残坏票结案口径：settle_sync.plan 加可选 text_of，书文该格仍是普通实字时不结案并记 note 前缀（GUJI_SETTLE_KEEP=1＋GUJI_BOOK_TEXT_ROOT 才在 sync_workspace 里开，默认关；Web 过滤上线后开）。

## [0.8.96] - 2026-12-22

> 发版说明（GM2）：防撞号——发号读不到书文就停、发号与换包的最大号走同一入口；--from 缺上游产物拒交、册钉字形库却无文件时准备段报错（只有单元测试，第一批单请留意误拦，有就先撤）；换包保留清单（keep_human、唯一解析函数）、「用户最新裁定不是字」时包字不落（GUJI_SWAP_NONCHAR_HOLD，缺省关）；land_gate 统一书文写入检查入口（只记不拦）；表格格原因码 T01、表格页 --hint-only；prep 事件记拉库方式。

- 交单预检（所有书）：①`--from` 某步起跑时，铺底包缺本书 main 包里有的上游步产物就拒（`base_steps_check`）；上游步（`open_guji_cv/steps/<步>.py`）自铺底包的 cv 提交到本单 cv 之间改过则提示「产物沿用旧代码结果，要生效请把 --from 提前」，只提示不拒（`stale_upstream_steps`；全上古文 #30572 实测提示 border_detect 改了 8 个提交）。②执行机准备段后核工作区字形库：册钉了 glyph_pin 却没有 output/glyph-g<N>.db 就马上失败并写清补法，没钉字形库的新书不拦。另清理 submit_light.py 里 4bcb5a9f 误留的重复代码块。
- PATCH（12-22，GM2，总管令，**17 格撞号同类**）：发号读不到 book-text 就停，不再悄悄只看账。①`uid.booktext._remote` 取 main 的网络失败（含 5xx）改抛 `BookTextUnreadable`（原来无缓存时返回 None，被当成「没有这章」）；main 没有而 dev 有（还没合进 main）也取 dev 当下限；②`load_raw` 不再吞异常（原来任何异常都返回 None）；③`advance` 遇 `BookTextUnreadable` 报错停下，确认 main、dev 都没有这册（没出过书文的新书）才只看账发号并在日志写明，`--no-book-text` 也打警告；④发号与换包共用下限入口：`booktext.issue_floor`（账 u_max 与书文 main＋dev 取大），`swap.u_handoff` 写 char 顶层 u_max 时不低于账（`ledger_u_max`）。`GUJI_BOOK_TEXT_RAW` 改了源时沿用旧行为。真实册验证：汉书 31（988g89tszv，下限 30713）、后汉书 04（988g25ri0x，下限 39632）取到真值，断网时停下。
- review-pages char_grid 新增 hint_only（命令行 --hint-only）：预填字只提示、不默认选中、点了才算人裁，翻页不自动放行；缺省行为不变，只给表格页用（GM2 12-22）。
- land_gate（写 book-text 的统一检查入口，shadow 只记不拦，GM2 12-22）：新增 guji_manager/land_gate.py，换包／land-web／collect／land --text 四条路都经 do_book 调一次，把旧闸这次结论按规格检查名归类写 land_gate.jsonl（出到各路 out_dir），并行记 pack_vs_text、simplified_in_text；旧闸一条不变。入参按页集合（pages，缺省整册）。jiazhu_ai_ctx／multi_ruling_latest／book_id_u_check／codepoint_table_read／保留清单 action 列还没实现，列在记录头 pending_checks。12-31 前由 GM4 回放后转强制。
- PATCH（12-22，GM2）：执行机 prep 事件新增一条「拉库：增量／整拉（原因），取了 N 个文件，改动 M 个」（数据在 `data.prep_pull`），读自准备脚本 db-pull 段 `guji db pull` 的报告；`guji db pull` 报告里整拉时带 `pull_why`（new 新副本／force／excl 排除前缀变了／gap／seed／fallback 增量没成退回整拉）。起因：12-22 读回同册拉库耗时，98y4ks162q 的第二单起没走增量却看不出为什么。
- 待审原因新增 X07 ai_pin_alone（夹注半格 AI 级钉无第二证据，退待审；doubt 码 ai_pin_alone）。cv 侧精简副本需重导。旧 manager 读到未见过的原因值：parse() 给 unknown，不报错（启动时 yaml 与枚举不一致才报，仅同版本内）。（GM2 12-22，CV4 问）
- 待审原因新增 T01 table_unreviewed（category table）：表格格（col≥100000）排在所有原因之前，不再借 ref_none_solo／lib_unrecognized；cv 侧精简副本 ops/pending_reasons.json 需按 `python -m guji_manager.review.pending_reason --json` 重导（CV0）。预填字仍走 cv table_pre，不进原因表（GM2 12-22，CV4 问）。
- 直连中心库 /v1/sql 的 char_track、bench/release_sample、jobs/d1 补请求头 x-guji-src（复用 d1conn.query_src；20:40Z 起共享只读令牌必带）。其余读 pending 的地方已走 pending_live／按 item_id 取（GM2 12-22）
- PATCH（12-22，GM4，读量治理）：`pending_stats.load_majority` 的 SQL 加 `level = 'ai'`，走 text_decision_ws_level 索引，不再每次读该 ws 的整张表；汉书 994 行、全唐文 198 行改前改后集合逐行一致，其余书 0 行，多数票只在 AI 级。

## [0.8.95] - 2026-12-22

> 发版说明（GM2）：执行机清理第二部分——中心库副本只留最近两份，产物没存成的单留 24 小时给重试（0.8.94 里这类单会马上被清、重试只能从头跑），日志留存设上限。另带 dev 上已合的 char_grid 分段、并格嫌疑格、majority 近文意修正。

- MINOR（12-22，CV4）：`review-pages` 的 char_grid 升 1.5.0：`--sections "标题:格数,…"` 分段（每段末尾「本段看完」才算该段确认，没按的段不算全对）、`--big` 大图版（每格只显字图＋机器字）、页内加 `claude:search` meta、hint 可自定义；用于三史金标「快审页」（把盲版二选一金标页改成全对点错）。
- 执行机每单结束后再清三处（用户 12-22）：`$GUJI_DATA_HOME/<分支>/<工作区>` 中心库副本只留最近用到的 2 份（含本单；有没推改动、判不清的不删并在日志点名，`GUJI_JOBS_DATA_HOME_KEEP`）；要存包却没存成的单，该册产物保留 24 小时给重试、满了领单前清（`GUJI_JOBS_KEPT_HOURS`），重试存成功即清；`~/guji-cold-keep` 超 14 天或总量超 2 GB 从最旧清（`GUJI_COLD_KEEP_DAYS`／`GUJI_COLD_KEEP_MAX_GB`）。

## [0.8.94] - 2026-12-22

> 发版说明（GM2）：康熙换包修复（含 GUJI_SWAP_KEEP_LIST「按清单逐格保留」；真换仍要等 CV4 看完、GM3 解除夹注暂停、KX 签认）；执行机每单跑完自动清盘（不分成败）；人裁按 level 认；char_review 入库写 actor=model；新容器自检无分片时先自动取；torch<2.17、transformers<5.28 补装上限。

- 增（12-22，CV2，CV0 令「col_kind_pages 保险」第 2 条）：整列漏切自检 `check_page` 多记 `banxin_decl`（`check_pack` 汇成 `banxin_decl_text`）：列被判 banxin（src＝layout，`col_kind_pages` 点名也落这里）而定字层仍有 ≥5 个已放行字 → 告警，多半点错了列（三国志左缘 15 页无版心页误点第 1 列会清掉整列真字）或是点名前的旧页。阈值 `config/cut_conservation.json` 的 `banxin_decl.admit_min`（与 cv `core/col_kind_guard.ADMIT_MIN` 同值：三国志 17 页已核点名列最大 4）。发指标 `CUT.BANXIN_DECL_TEXT_COLS`（不看图，不 MISSING），warn-only，不进 close_check／round_check。人裁级别只能在推库前检查（cv `scripts/check_col_kind_pages.py`）按事件 level 查。
- `review_pages/char_review.py cmd_ingest`：`--level ai` 时 confirm 事件写 `actor=model`（原先缺省写 user，字貫等 AI 预判被记成 actor=user，CV0 12-22）；`--level human` 仍写 user。盘过 manager 里其它写事件的口：ctx_ruling／wenyi_batch／lib_backfill／vis_review／final_review 本来就写 model，land_web／cli_pick2／cli_refvotes／review_pages 审查页写的都是人点的 level=human，无需改。旧数据不动。
- 执行机每张单结束就清大头（用户 12-22：跑完一张单应删掉大部分内容）：本单冷启动缓存目录（/tmp/guji-cold-*，原先要等下一轮领单才清、失败单不清）、该册 cache／products／data_full（原先只在成功且存包时清）、bench 中间目录 work/<bench>/<书>（原先只有 ok 才删）、图缓存修剪到留量（原先只在存包后）。结果已落库、都是可重建的；不动工作区仓、册 yaml、feedback、output 与 ~/.guji-data 中心库副本。GUJI_JOBS_KEEP_ARTIFACTS=1 不清。
- 人裁真值按 level 认，不再只看 actor=user（CV0 12-22：AI 写成 actor=user 的事件字貫 57,741、康熙 1,228、全上古文 846、史記 400、朱楓林集 294、殿本 88 被当人裁）：新增 `feedback.levels.is_human_truth`（level=human 才算；level=ai／machine／看图等不算；**没写 level 的老事件仍按旧口径当人裁**，免得漏真人裁），用于金标 `label_origin_of`、`eval/round_check.load_verdicts`（round_check／group_view／collation_report／rate_history 的真值）、`exp/labels.load_human_events`、近似字撤标（render/approx、consumers._apply_approx）。旧数据不改。
- PATCH（12-22，GM2，CV0）：执行机自检缺依赖时补装的版本串加上限：`torch>=2.0,<2.17`、`transformers>=4.40,<5.28`（同 cv a1828abab、manager pyproject）。只在包缺时才装；已装了的不因加了上限被重装。
PATCH（12-22，GM2，EXE2 重装 cc-C-21 要）：`guji job selfcheck` 在本机没有 ctx_siku 分片（新容器）时也先跑一次 `guji model fetch` 再试，首次自检不再必红；仍不清盘、不补装依赖。
land-web 定时：放开汉书 33/34、后汉书 02/03/04 的暂停（账与文本格号不一致的格仍拒落）。

## [0.8.93] - 2026-12-22

> 发版说明（GM2）：**重跑、对照单不再推中心账**，中心账只由标 main、uidsync 单和人工 advance 写；遇到旧包会弄没号或并掉叠格，整个对账停下，人工核过才加 --allow-retire。另：夹注格对账不误关卡、入库来源按 level 写、执行机开跑一律 GUJI_CV_L2_STRICT=1、强简体候选过滤（缺省关）。不含康熙 -b、-c。

- 增（12-22，CV2）：整列漏切自检 `check_pack` 多记 `outer_strip_pages`（边外字）：border_detect 最外竖线到页图边的条带里有整条字列（字形块≥15、下半页大块≥8、竖向跨度≥0.6 页高、横向≥0.55 列距），版心占一窗、首末列不空的页 `edge_strip` 抓不到；按版心在哪侧标「对侧／同侧（邻叶，不算漏）／待看」。判据同 ai-team A22/整列漏切…/边外字扫描-1222.md，阈值见 `config/cut_conservation.json` 的 `outer_strip`；三国志 02/03/13 册对其扫描页逐页相同。发指标 `CUT.OUTER_STRIP_PAGES`（value＝对侧＋待看的页数，不含同侧，对侧／待看分开计数；没 opencv／没原图 MISSING），不进 close_check／round_check。需要 cv2（opencv），没有就不算。
- 字形库入库（glyphdb_admit）来源按事件 level 写：level=ai→provenance=auto、evidence 记 level；其余（human、会员票、user、来源不明）仍 human；AI 级不覆盖库里已有人裁刻例（ConsumeResult.ai_skip_human）；ConsumeResult 新增 ai_auto／no_level 计数。只管新入库，旧刻例不动（GM2 12-22，CV3 草稿）。
- PATCH（12-22，GM2，CV0）：执行机单子进程环境一律带 `GUJI_CV_L2_STRICT=1`（不再依赖自检探针结果；单上 env 写 0 可关）：文意 L2 编码器加载不了时 cv 抛 `EncoderUnavailable` 报错，不再悄悄弃权（cv<0.12.12 和 0.12.13／0.12.14 没有开跑前检查，探针通过之后 torch 被升级就会静默少一路文意）。没配 L2 小头的书不会走到这里，不受影响。严格报错（或 weights_only 读不了）记成环境类失败、换会话重排，并清掉自检的 30 分钟通过缓存让下一轮领单前立刻重探编码器。
- pending-settle：夹注格（a/b）AI 放行暂停期间不算落定、不关卡（settle_sync.load_events，settle_step／land_web_loop／pending_stats 都走它）；开关与 land-web 夹注格 AI 暂停共用 ai_hold.jiazhu_ai_paused()（tools/dianjiao/ai_hold/夹注格AI暂停.txt，缺省暂停，写 off 恢复）。人裁／读者票不受影响（GM2，WYG 12-22）。
- 字格身份账防旧包盖新账（12-22 康熙 03：A20 对照单 base=main，执行机准备段 uid_sync 用旧 main 包把 KX 补好的 8 页盖回并推中心库）。①`guji uid sync` 入账前先干跑，包要让账里已有的号合并（into）／消失（gone）、把某页退回账里早入过的旧切分、或把叠格（.1/.2）并回整格（叠格保护），就停下（status=blocked_retire，不写不推，命令退出码 1），人工核过加 `--allow-retire`（或 GUJI_UID_SYNC_ALLOW_RETIRE=1）放行；②rerun／ab 的准备段 uid_sync 只入本机账（--no-push），中心账只由标 main、uidsync 单、人工 advance 写；`advance` 返回多了 into_u／reverted_pages／stack_pages。

## [0.8.92] - 2026-12-22

> 发版说明（GM2）：**修 0.8.91 的隐患**：settle_sync 配原始点票时会跨册撞号（9e15956d、b71fe974）；用 0.8.91 且有复审单开着的册，对账请等 0.8.92 再跑。另带 alt_pivots 留痕、review-pages 新页型 line_check 等。不含康熙换包修复分支。

- alt_cands：alt_for_cards(pivots_out=) 与 attach(..., pivots) 把 pivots_of 的结果带来源（pivots_traced）写进 card.alt_pivots=[[字,来源],…]（≤24 条），只作统计；pivots_of 结果不变；close 出单带上（GM2，CV4 12-22）。
对账：有投票人却找不到原始读者票的复审单保持开着并计数（no_ballot_kept）；收单落字的版本记录补出处号（手写人裁批名前加 evt_）。
settle_sync 配原始点票时间按（书、归一册号、u、投票人）全一致才算同一张票，跨册同 u 不再配错（汉书 u11927）。

## [0.8.91] - 2026-12-22

> 发版说明（GM2）：执行机准备段核缺 geom 的整列钉（旧版 manager 交的单也拦）；表格格人裁不进字形库、落书文遇到就拦；换图守卫与刻例图恢复脚本；收单自动结案不碰复审单；旧票补落按原始点票时间算；bench 失败留痕。不含康熙换包修复分支。

- 增（12-22，CV2）：整列漏切自检读 border_detect 产物里 cv 的页旗 `col_wide_unsplit`（body 列窗宽>1.8 倍本页中位，疑漏界行并窗，汉书 23:4／23:6 型），发指标 `CUT.COL_WIDE_UNSPLIT_PAGES`（pages，detail 写「页:列×倍数」，window=pack:<标签>，只告警，不并进 UNCOVERED_INK_COLS，不进 close_check）。只算 gate 判 body 的页；页的 `border_detect/_manifest.jsonl` 的 `code_rev` 不含旗所在提交（阈值表 `col_wide_unsplit`）的旧包一律 value null＋MISSING，不报 0；部分页带旗时 quality=UNCERTAIN＋`partial`。`col_leak_daily.py` 取包时多取 `border_detect`。
- PATCH（12-22，CV4，**与 cv dev 同批，全书生效**）：cv `align_ref.gap_hint` 命中的格（`cell_ref_kind=gap`：两侧 ≥4 字 equal 锚、格数＝参校字数，字只作点校候选）不再报 S01／S02，落 R02：`Cell.gap_fill`（`reasons._gap_ok_ids`，与 cv `char_decide_reasons` 同口径）。认的条件：本格不是夹注半格、列内前后各一格也不是夹注、本格与前后格没有半截／宽扁／溢墨旗、本列没有切分疑问（seg_defect／jiazhu_uneven／seg_kind）；备选切法列（`align_for_seed`）不认。不新增原因码，不动放行。001 38 页 S01/S02 里 41 格改落 R02（看图切分对约 40/41），放行与字 0 变。
- bench 子进程崩（result.status=failed）时，把 `guji bench run` 输出末尾 40 行记进单子 warn 事件（12-22 #30663／#30666 全唐文 004 decide small：result 的 reason 只剩一句 CalledProcessError，真错看不到）。
- ops/glyph_refresh：刻例换图守卫（按 u 取格、新图与同字稳定刻例 NCC 不低于旧图才换、无稳定刻例不换、旧图存档、缺省干跑；GM2 12-22，殿本 125 刻例被换错的根因）。换图一律走它，不再直接调 refresh_instance_patch。
- 新增 `guji_manager.ops.glyph_restore_patch`：按清单把殿本刻例图从钉住的字形库快照（如 g24）恢复回库，默认只干跑出计划；真写要 `--apply --confirm <清单sha前12位>`，记 restore_log.jsonl。
- 交单预检 `guji job precheck` 加警告（不拦单）：字形库实例号 `v2:<册>:…` 的册段对不上现行册名（册 yaml 现名／aliases／唯一数值都认不到）时报「旧册名自己匹配自己」；按数值能对上的也报（匹配排除自身只认现名与 aliases）；`ops/glyph_book_names` 只读本机 glyph.db，按册段汇总。
- glyphdb_admit：带页状态戳的裁决，戳里切分 sha 与现行不同且没有按 u 对回现行格的可用绑定 → 不进字形库并列清单；有绑定的照常入库（GM2，CV4 12-22）。
- 换图守卫 `ops/glyph_refresh`：同字稳定刻例默认排除殿本 12-06 两批刷过的实例（updated_at 前缀 2026-12-06T11／T21），可用 `ref_png` 改取 g24 钉住快照里的原图；拆出 `compare()`。`glyph_restore_patch` 的参照同样排除这两批。
- 执行机准备段后、铺底包前新增「无 geom 钉」检查（`gate_no_geom`）：按单子页范围核同一套判据，缺 geom 的整列钉马上失败并写明钉、两种处理办法和「交单方 manager 旧于 0.8.87 或没写 submitted_with，请升级」；manual_nogeom: allow／waivers.no_geom 放行，检查自己出错只告警（12-22 #30712 旧版 manager 交单没预检，白跑到 row_segment）。
- review/reasons：表格列（cv core/table_cols.is_table_col，旧 cv 回退 col≥100000）按无参照页（ref_by_design）判；border_cards 同口径（GM2，CV4 12-22）。正文格不变。
- land：表格格（col≥100000）整类挂起，不出待审、不进网站队列，挂起格数单列（result.table_held）；正文格不变（GM2，CV4/CV0 12-22）。
- glyphdb_admit：表格格（col≥100000）人裁挂起不进字形库，书文照常落，事件原样留库可重放补入库；计 table_hold／table_hold_keys（GM2，CV4 12-22）。
- land_text.text_plan：导出里有表格格（col≥100000）就拦（blocked），表格格暂不落书文（GM2，CV0 12-22）。
cellvotes write：confirm 兜底去重——同格中心库最新人裁已是同字就不再写（脉經 1 册 u969 等 8 格 541 行重复；GUJI_CELLVOTES_REWRITE_CONFIRM=1 可关）。
收单自动结案（早先人裁已落文本）和对账自动关都不再关复审单（doc.recheck／pending_reason=recheck）；程序结案的 by 写「收单程序」，不再记成 sheldon（SJ 史記 01 u6904）。
settle_sync 对账判「复审重挂之后的新票」改用用户点票的原始时间（读者票 _vote.ts），旧票事后补落不再冒充新票关掉复审单（史記 38 u26833）。

## [0.8.90] - 2026-12-22

> 发版说明（GM2）：字形库入库按判字当时的切法取图（止住备选切法列错图入库）；交单预检拦缺 geom 的整列钉。

- glyphdb_admit 备选切法列取图（GM2，CV0 12-22）：按裁决 anchor.page_sha 的 @alt 列还原判字当时的切法，与现行一致才取图；不一致或旧裁定无戳且本列现用备选 → 不进字形库、书文照常，计 alt_cut 并列 alt_cut_keys；主切法列不变；GUJI_GLYPH_ALT_GATE=0 关。
- 交单预检：rerun／ab 的起跑步含 row_segment（缺省整条管线也算）、cv ≥ 0.11（含 #2696）或解不出版本、本册（和 --pages 范围）有缺 geom 的 active 整列钉 → 拦（12-22 #30596 史記 01 24 页、#30605 脉经 1 5 页：row_segment 拒切，后面九步全报「上游缺失」，36 分钟白跑）。单子 params／book_overrides 写 row_segment.manual_nogeom: allow、或 `--waive-no-geom "理由"`（记进 waivers）放行；问不到中心库只提示。钉从中心库 verdicts 表按 ws＋manual-cells 路径取。

## [0.8.89] - 2026-12-22

> 发版说明（GM2）：页状态戳——裁定盖 u 先认 `target.anchor.page_sha`（兼容 payload.page_sha、旧 cells_sha，两处不同按不一致整批拒）；`guji refvotes`／`guji pick2 votes` 加 `--products` 写页状态戳；`push_pending` 报无戳行数。

- 增（12-22，CV2，试验）：整列漏切自检 `check_pack` 多记 `edge_wide_text`：layout 判 edge 的 0 格列，窗宽≥1.5 倍正文列且墨≥页正文中位 0.7 倍（三国志 10:165:1／13:82:1／14:27:7、汉书 23:6:1 型：Step1 把最右或最左正文列判成页缘）。另登指标 `CUT.UNCOVERED_EDGE_COLS`（不并进 UNCOVERED_INK_COLS，CV0 12-22 定），不进 close_check／round_check 判定，阈值见 `config/cut_conservation.json` 的 `edge_wide`；三书 main 包全册只命中这 4 处，全是真漏。
- border_cards：headcol／colborder 出卡入口过滤表格格大列号（col≥100000），正文页结果不变（GM2，CV3 来信）。
- 命令失败时把输出尾 20 行、退出信号（负码／128+N，如 SIGKILL）和当时的资源（盘、内存、cgroup）记进单子 warn 事件（12-22 #30599 全唐文 001 row_segment 被 OOM 杀，只剩一行「返回码 1」，查不出原因）。
- 自拼人裁事件补页状态戳（GM2，Web 12-22 核出的绕开处）：`guji refvotes`、`guji pick2 votes` 加 `--products <产物根>`，给了就在每条事件 `target.anchor.page_sha` 写 `page_cells_sha`，取不到戳的照旧不带并报「没补上几条」，不拦人裁；没给 `--products` 提示一句。`push_pending` 的返回新增 `no_page_sha`（推库时没带页状态戳的行数），只报不拦；`cli_decision` 手工提交、`divert_event_files` 原样，不动。
- 裁定事件盖 u 的页状态戳读法（GM2，GM3／CV4 12-22）：`stamp_rulings` 先认 `target.anchor.page_sha`（GM3 写出的位置），再兼容 `payload.page_sha`、旧的 `payload.cells_sha`；anchor 与载荷两处都有却不同，按「不一致」逐格报、整批拒；对不上账的格仍逐格收齐、一次报全、整批拒，不跳过单格。
- PATCH（12-22，KX，叠格确认；**指纹变更：无**）叠格 `.n` 上的看图确认／人裁能用了：`review-pages char ingest` 认 `.n` 格号（框取整格）；`stacked.stack_rulings` 读决定表里 `.n` 的 confirm（人／读者票高于 AI 看图），导出叠格 glyph 时优先于圈读数（确认过的不再标 ring_unsure；整格已有人字但 `.n` 有确认时也按叠格出）；glyphdb_admit 消费者对叠格键直接跳过（图块是整圈，不入字形库）；`u_stamp.is_full_cell` 认 `.n`。

## [0.8.88] - 2026-12-22

> 发版说明（GM2）：自动重算对已出 v0.1 的册一律跳过并记原因（适用所有书；读不到 book-text 时这趟报错、不建单、不动游标）；uid 发号下限同时取 book-text 的 dev 和 main，取不到 dev 就停；基线缺模型闸。

- 增（12-22，CV2）：整列漏切自检对闸判 `blank` 的页单独查字：逐列看最浓 0.8 列宽一段的墨（≥0.05，6 个 blank 页上有字列 0.085–0.14、空列 ≤0.004），三国志 10:11、后汉书 16:55／21:88 的单字列由此能报；单独计 `blank_page_ink`／`BLANK_PAGE_INK_PAGES`，不混进正文列指标，缺省只告警。同时 `seal_detect` 偶给出盖住大半页的「印」框（后汉书 11:165）会把整列掩没，宽高同时超过页的 35% 的印框不再掩膜。
- 改（12-22，CV2）：整列漏切指标名按 CV0 接入契约 §3 登记名发：`CUT.UNCOVERED_INK_COLS`、`CUT.UNCOVERED_INK_COLS_MARGIN`（取代 `BANXIN_BY_CUT_COLS`）、`CUT.UNCOVERED_INK_PAGES6`（同页 ≥6 个被报正文列）、`CUT.EDGE_STRIP_PAGES`、`CUT.ZERO_CELL_INK_PAGES`、`CUT.BLANK_PAGE_INK_PAGES`；停发 `INTERIOR_ZERO_COLS`（改用 `ZERO_CELL_COLS`）；window＝`pack:<标签>`，unit cols／pages；summary 的 `col_leak_counts` 同口径。全部只告警。
- 冷启动缓存自动清理：单上把 GUJI_CACHE_DIR 指到 /tmp/guji-cold-* 的，开跑时在目录里写 `.guji-job`（单号）；领单前（空闲轮询，同一目录 5 分钟问一次库）按单状态清：成功就清，失败／拦下／取消留 48 小时，排队／在跑／问不到／没标记的不碰；删前把顶层 *.json／*.log（≤50 MB）拷到 ~/guji-cold-keep/<目录名>/。盘低于 15 GiB（`GUJI_COLD_PRESSURE_GB`）时不等 48 小时、最旧先清，清到够为止；仍不够再清默认持久缓存 ~/.cache/guji-jobs-cache（可重建）。旧目录没标记，手工往里写 `{"job": 单号}` 到 `.guji-job` 即纳入自动清理。
- 发号下限同时取 book-text 的 dev 和 main（GM2，Book 12-22 核发号代码）：本机没有 book-text 仓、从 GitHub raw 取书文时，原来只看 main，dev 上已发出但还没合进 main 的号会被再发一次（12-22 汉书 31／后汉书 04 撤回换包的 17 格就是这样撞的）。现在另取同一章 dev 分支的 u_max／最大 u／u_retired，发号下限取两边最大；dev 取不到（网络失败不退缓存）抛 `BookTextUnreadable` 停下，不悄悄只用一边或只用账。本机有仓的不变。
- 看板 progress_volume 补写 cv_version／text_version（GM2，契约第 7 项）：标 main 钩子 `online_lists.record_main` 顺手写 cv_version（取自 main 包 manifest 的 cv 正式版，dev 版／读不到不写）；回填工具 `python -m guji_manager.ops.progress_versions`（干跑出逐册清单；--write --backup 写，--rollback 还原；只写已有列，已有值不覆盖，查不到的留空并列出）。
- 自动重算跳过已出 v0.1 的册（GM2，QTW／CV0 12-22，依据用户 11-25、11-30「出过 v0.1 的册不重跑」，适用所有书）：`recompute/loop.py` 的排除判断在名单之外加一条，book-text main 现行 index 里这一册文本版本 ≥0.1.0 就不自动重算，原因写进跳过记录。只拦自动重算，用户批准的重跑仍手动交单并写明出处。读不到 book-text 时抛错：这趟不建单、不动游标，等下趟再试；`GUJI_RECOMPUTE_SKIP_V01=0` 关闭。

## [0.8.87] - 2026-12-22

> 发版说明（GM2）：派单缺省 1000（交单缺省变成 1000）；执行机失联退避；page_sha 三笔；pair-events 册号取格键首段。

- 修（12-22，CV2）：`CUT.UNCOVERED_INK_COLS` 不再含切字兜底判成版心的列（`banxin_by_cut`，另计 `CUT.BANXIN_BY_CUT_COLS`）：三国志版心「欽定四庫全書」列墨浓，12 个命中多半是版心，会冲掉真漏列信号。
- 待审条目带出卡时的页状态戳 `page_sha`（2026-12-22，CV4，应 Web／GM2／GM4）：`pending_cells` 多返 `stamps`＝{格号: 页状态戳}（`uid.source.page_cells_sha`，含备选列 `@alt…`），只在定字产物新鲜（`chars_fresh`）且产物里的 `alt_cols` 与现行页状态一致时给，取不到不给不报错；`reconcile(stamps=)` 把它写成条目**顶层**键 `page_sha`（同 `u`／`fp`，不进 doc，不影响键、去重、指纹），新条目带、已有条目只在挪格／图变／重开时换戳、单为补戳不重写；`land` 把 `res["stamps"]` 传下去；`export_sheet` 带出。
- 同上（GM2 复核 12-22）：`reconcile` 里卡变了（挪格／图变／重开）按这次的戳换（原来有没有戳都换）；只改字段（doc）时原来有戳的换新戳、给不出新戳就清掉（旧戳配新卡不对），原来没戳的不补；已裁不重开的不动。`merge_cands`：本轮给这格追加了候选、新戳给不出或对不上同一格 → 清旧戳，格号进返回的 `戳已清`；没追加候选的只报 `戳未刷`。
- pair-events／char_review ingest：unit=cell 事件的 book 取格键首段（刻例 id 的 v2: 前缀不算）；命令行 --book（或 result.book）与键首段不一致整批报错、一次列全，提示该填册号而不是书 ID（CV0 12-22：康熙线传了书 ID 988mhdsvsz，写出 36 行 book 与 cellKey 首段不一致；Worker 将加同口径校验 guji-workspace-data#261）。新增 guji_manager/book_key.py。其余写事件入口（glyph_audit_ai、keep_human、ctx_ruling、majority、ruling_anchor、swap/rulings_migrate）本来就取键首段或行内 book，没有照抄命令行 --book。
- 交单缺省走派单：`guji job submit` 不给 `--priority` 时优先级 1000（只接派单），明给的（插队 10 等）照旧；要自领立刻领加 `--self-claim`（＝100）；钉了 dispatch.TARGET 的单加 `--dispatch-only`（排再久也不降）。总开关：环境变量 `GUJI_JOBS_DEFAULT_PRIORITY=100` 改回。
- 优先级 1000 的单排满 10 分钟（按入队／重排时间）还没有 dispatch 事件，就放给自领机领（领单这侧判断，派单器停了单子也不会卡死）；`GUJI_JOBS_DISPATCH_WAIT_MIN=0` 关（纯派单）。
- 暂缓（hold）约定：排队中的单 bump 到优先级 2000 就永远不会被放给自领机（兜底只认 1000）；解除 bump 回 1000。
- `progress-sync` 加看板待审数对账告警（只读不写）：看板数与条目表现算 open 数相差 >50 格且 >10% 的册报 WARN，并显示看板待审数最后刷新时间。
- 自领机失联退避（恢复 12-16 取消的规则，用户 12-22 点头）：自领机（enabled=1，不含派单机）2 小时内失联 ≥3 次且这段时间没有一张跑成，停领 4 小时（`GUJI_JOBS_BACKOFF_N` 等可调，N=0 关）。进入／结束各记一条 backoff 事件，`guji job workers` 的备注显示「退避到…」；手动解除 `guji job machine unbackoff <机器>`。
- 退避下限：没在退避的在线自领机（5 分钟内报过到）扣掉这台后少于 5 台时不让它进退避，并记一条说明事件（`GUJI_JOBS_BACKOFF_MIN_LEFT`，0 关）；退避结束后失联从头算。
- PATCH（12-22，Web，CV4／GM4 请，**草稿**）：`land-web` 写人裁事件时，票里带 `page_sha`（投票当时那页的页状态戳，cv `rulings.page_cells_sha` 口径）就原样转抄进 `target.anchor.page_sha`；没带（旧票、条目没戳）就不写，不写空串，也不用落字当下的现行页状态去补。票的 `page_sha` 由待审条目（cv 写入）带到网页再随票送回（网页与边缘函数另有草稿 PR）。

## [0.8.86] - 2026-12-22

> 发版说明（GM2）：盖 u 的页状态戳核对扩面。事件带新产物戳而账未入时会整批报 UidMissing，先 `guji uid advance <册>` 再写。land-web 对 AI 事件遇人裁一律不落，除非带 override_human。

- MINOR（12-22，CV2）：页缘外侧漏切半列检查 `col_leak.edge_strip`（指标 `CUT.EDGE_STRIP_PAGES`，四层守恒监控 P1 `page_uncovered_strip`）：一侧最外列是空的（外框边距被当成整列）、另一侧最外竖线之外到页图边的条带里墨量≥页正文 0.7 倍、宽≥0.45 列宽才报；最外列是版心、对侧最外列有字的不报（邻叶漏进的字）。三国志 02/03/06/07/13 五册对 38 行核对表：16/16 真漏召回（窄缺口 13:148/186 召回不到）。接进 close_check 2f 与 round-check 判词，阈值在 `config/cut_conservation.json` 的 `edge_strip`，缺省只告警。
- 更正 0.8.85 发版说明里的对照口径（GM2，协调者追问）：「史記 42 册 145 页中 140 页有备选列、3968 格变化」里的「有备选列」是产物文件里存着 `alt_columns`，**不是定字步真用了备选**：按 `page_alt_cols`（char_decide.alt_cols）算，史記 42 册 0 页真用备选、脉经 1 册 33 页真用。新取列在没真用备选的页上与主 `columns` 一格不差；变化的格是**旧写法**（递归扫整个 glyph_match 文件，同号格主列、备选列后者覆盖前者）取到了没被采用的备选列候选，新写法才是对的，等于修了放行闸用错候选的老毛病。
land-web：AI 级夹注格（a/b）暂停落字，人裁不受影响（GM3 12-22，等 GM3 修好通知再放开）。
- `cell_ref(cell_id, cells_sha=None)` 可核对切分戳（GM2，CV4 建议）：给了 `cells_sha`就只认账里同页同 sha 的行（现行或历史行），账里没有该 sha 或该行没有这一格 → `UidMissing`，不回退同号格；不给则行为不变，但每进程每册日志提示一次。裁定盖 u（`stamp_rulings`，读 `payload.cells_sha`）和人裁盖 u（`stamp_human`，读 `anchor.cells_sha`）带了 sha 就核：没入账的重放包（备选切法）不再借同号主格的 u（真例后汉书 05:222:7:18b）。没带 sha 的旧数据照旧。紧急逃生口 `GUJI_UID_SKIP_SHA_CHECK=1`。
land-web：AI 级事件票遇到已有不同的人裁一律不落（人裁优先，不论时间先后）。
land-web：AI 事件带 override_human（或 cv 放行名单批次）可盖人裁，报告 override_human 列出；其余 AI 遇人裁仍拦。
- **文意裁定读不到时不再静默当 0 条（GM2，协调者 12-22）**：大模型文意裁定 12-15 起在中心库 `ctx_ruling` 表，本机 `<feedback>/rulings/*.jsonl` 靠 `db pull` 落出来；`collect._ai_ruling_chars_raw`（AI 放行落字）开头新加检查：本机该目录没有文件而中心库这个工作区这一册有裁定→报错退出（先 `guji db pull --only feedback/rulings/ --vol <册>`），问不到中心库→也报错退出（定时收单没人看警告），库里确实没有→照常；`GUJI_RULINGS_OPTIONAL=1` 跳过。读取路径本来没错：放行闸读的是本机 rulings 目录（不是 events/），db pull 已按 ctx_ruling 表落出文件（脉经 4 册 27 条核过）。
- 盖 u 的页状态戳核对扩面（GM2，CV4 12-22）：`stamp_human` 优先读 `anchor.page_sha`（cv `cell_anchor` 新增，含 @alt 状态），其次字符串形 `cells_sha`；`stamp_rulings` 读 `payload.cells_sha`。对不上账的格逐格收集，一次报全再整批拒（报错末尾写明先 `guji uid advance <册>`），不做「只跳过几格」。写入方：`wenyi_batch finish` 的 confirm 与 `ctx_ruling --nochar`（给了 --products 时）在 anchor 带 `page_sha`＝`page_cells_sha(册, 页, 本批用的产物根)`，老 cv／取不到不带不报错；ctx_ruling 裁定原来就带 `payload.cells_sha`。控制台、web_vote 写入口不在 manager（另请 Web 写 anchor.page_sha）。
- 补充（GM2，GM4 复核后）：①没带戳的格也 `UidMissing` 逐格收齐一次报全；②预置了 u 又带戳的事件，核「这个 u 在该戳那版里是不是这一格」，对不上逐格报；③`feedback/majority`（多数票放行）加 `--products`：给了就在 confirm 的 anchor 写 `page_sha`；④没带戳的旧事件不拦，进程内只提示一次计数；⑤`page_sha_of` 只接「旧 cv 没有该函数／产物缺失」并打一行警告，其他异常照抛。
- 补充（GM2，康熙 04 回放）：`cell_ref(cells_sha=)` 精确戳对不上时，认「切分段（含 @alt）相同、字块段不同」且含该格的账行（格身份由切分定，字块重渲染不改身份）；切分段不同仍拒。
- PATCH（12-22，GM3）：`gm3_metrics_nightly` 拉书层配置改进程内调 `cli_db.only_workspace`，不再起 `guji` 子进程（systemd 环境 PATH 里没有 guji，12-22 10:30Z 首次定时因此全书失败）。
- PATCH（12-22，GM3）：`gm3_metrics` 不再出 `BENCH.*`（bench 陈旧由 CV0 一处推）；只留 `GM3A.READ3A_GATE_AGE_D`（scada 门禁 read-3a* 类年龄）。
- PATCH（12-22，GM3）：release_bench 进 CI：新增 `tests/test_release_bench_gate.py` 与 `tools/dianjiao/release_bench/baseline.json`（v1213 放 69 错 5）；放错数比基线多就红，放行数少一成以上也红。登记表已写。
- PATCH（12-22，GM3）：release_bench 加规则 `v1213h`（v1213 放行后叠今天已进代码的全部拦，不带金标字；放 56 错 1），CI 量两条基线（v1213 旧口径对照放 69 错 5；v1213h 真实路径），案例表可带 `cand` 列。
- 新（GM4）：`cell_ref(cell_id, cells_sha=None)`：给了 cells_sha 就只认现行行或账里同页同 sha 的行，对不上报 UidMissing、不回退同号（没入账的备选切法重放包会借到同号主格的 u，后汉书 05:222:7:18b）；不传行为不变，每进程每册提示一次。

## [0.8.85] - 2026-12-22

> 发版说明（GM2）：备选切法（alt_cut）列取列统一（GM3、GM4，CV3 12-22）：库首位/候选/手挂卡/放行闸/待审原因/复核卡等处都经 `alt_cut.glyph_match_columns` 取列，备选列页不再互相覆盖。**备选列页上放行与待审原因分类可能与旧版不同**（旧版扫整个 glyph_match 文件、同号格取到哪份看遍历顺序；现在只取现行一份）。发版前按真包对了候选集：全唐文 004（无备选列）33185 格一格不变；脉经 1 册 68 页中 60 页有备选列、2624 格候选集变化、全在备选列页；史記 42 册 145 页中 140 页有备选列、3968 格变化、全在备选列页。

- PATCH（12-22，GM3）：pending 手挂卡补 alt：备选切法列取 glyph_match.alt_columns（1c827ce4）。
- PATCH（12-22，GM3）：`alt_cut.glyph_match_columns`：库首位／候选统一取列；text_crops、char_review 补第四、五处；加守卫测试禁止直接读 glyph_match 的 columns（99c5418b）。
- PATCH（12-22，GM3）：`collect._cell_rulings`（放行闸）、`review/reasons`、`closeout/lib_disagree`、`eval/group_replay` 改走 `glyph_match_columns`；守卫扩到读 glyph_match 页文件的模块（82387193）。
- 测试：`test_nofont_png_fallback` 本机字体缺 Jigmo3 时跳过（环境问题，非代码问题，GM3 12-22 报红）。
- PATCH（12-22，GM4）：cv v0.12.16 异体平票退待审：疑问码 `variant_tie` 归 variant_pair（V01，不再落 unknown）；卡带 `variant_tie`（evidence.variant_tie），候选 cands/1 并入 char 与 lib_top（`cands_attach.add_tie_partners`，无任何候选时不并）。
- 修（GM4）：备选切法（alt_cut）列上的待审卡重算候选，字块图改取备选键（`p…s…alt`），不再取主切法同号格的图（脉经 4 备选列重算追加 0 的原因）。`pending cands` 取不到字块图的日志把清单全列出。

## [0.8.84] - 2026-12-22

> 发版说明（GM2）：评测基线补丁线加 cv 0.12.14（三史补丁线）；换包缺格放行排除 col_empty／n≤0。

- 换包缺格放行条件（col_ref_len 收窄）：n≤0、src=col_empty、新格数 0 一律不放（CV4 12-22，col_ref_len 随 cv v0.12.15）；加 col_empty 三种写法的测试。
- 评测基线：补丁线表 `PATCH_LINES` 加 cv v0.12.14（三史补丁线，分支 patch/sanshi-registry，不进 main，不当别的版本的对照；基线仍对 0.12.3，CV0 12-22）。

## [0.8.83] - 2026-12-22

> 发版说明（GM2）：备选切法列读取修正（CV3、GM4、CV4）；评测可比性与断档只读 CV0 判定；registry 缺文件报错。

- PATCH（12-22，CV4）：`crop_cell_by_key` 的 `box='cell'` 也读备选切法（GM4 02c3a82e 只改了 `'char'`）；新增参数 `alt`（缺省开），切分复核要看主切法时 `alt=False`；加备选列用例。
- 备选切法列读取：final_review.pack._load_steps 读 glyph_match 补读 alt_columns（CV3），crop_cell_by_key 的 box='cell' 读备选切法，待审候选邻字等改读备选那份（GM4、CV4）。
- PATCH（12-22，GM4）：备选切法（alt_cut）列读备选那份：待审卡现算候选的左右文（`cands_attach` 邻字）、gold v2_align、collation_report、eval/quality、glyph_diff/vis_queue 的字框、cell_image 的 char 框，原先按格 id 读主切法，备选列里同号不是同一格（脉经 4 的 35 列、三国志 01 的 5 列）；新增 `alt_cut.alt_product`。
- **评测结果判「可比性」：不可比／无基线不再记 ok（GM2，CV2 提、CV0 12-22 定由 manager 判，cv 的 status 不动）**：发布到 bench_runs 前（`publish.insert`，`--publish`／`--job`／`periodic_bench` 都走它）对现行最新正式基线现算 `result.comparable`：`{ok, state, reason, n, n_base, vols, vols_base}`。**册集合不同或 n 相差超 10%＝「不可比」**（带两侧 n 与册集）；**没有基线＝「无基线」**；基线行自己记「基线」；status 列仍是 cv 写的 ok／regressed，**下游一律只认 status∈{ok,regressed} 且 comparable.ok≠False**。起因 #30540：脉经只跑册 1（n 680 对 1131）看着掉 10 个点却记 ok。同一版带齐读法：`classify` 加类「不可比」（护栏不拦、不算 ok 也不算退步）、`compare()` 现算 comparable（护栏单未发布时）、autoguard 不自动升不可比、`promote` 拒升不可比（无基线可升＝首个基线）、`bench show --central` 在行尾标【不可比】／【无基线】、`history()` 多回 comparable、`periodic_bench` 判落后时不把不可比的行算「跑过」。旧行不回改。没改 `tools/gm4_monitor.py`：`max(ran_at)` 要按 comparable 过滤得读 result 大字段，D1 上是全表读，等有列再改（要加列＝生产库 DDL，需用户点头）。
- **评测陈旧只认 CV0 的判定（GM2，CV0／协调者 12-22）**：新增 `bench/stale_feed.py` 读 ai-team `domain/CV/CV0/metrics/` 最新一天的 `BOOK.<册>.ALL.BENCH.<族>_STALE`（0 ok／1 黄／2 红，无基线＝未知）。`scripts/periodic_bench.py` 判落后改按它（该书该族 0 不补，1／2 补；读不到退回按 cv 版本落后，并打印来源）；`tools/gm4_monitor.py` 停用按 bench_runs `max(ran_at)` 判断档，改读同一份，读不到输出「未知」。
- **`guji corpus|model|font registry` 接住 cv 的 RegistryMissingFiles（GM2，CV0 12-22，cv dev 35fd48508 起）**：旧表登记的文件本机缺了，cv 保留旧条目并抛异常；这里打一行 `✗` 列出缺的文件、退出码非零（表已原样写好、没删）；`--drop-missing` 才真从表里删这些条目（传 `drop_missing=True`）。旧 cv 没有这个异常类也没有该参数，照旧能跑（按类名认异常）。
- PATCH（12-22，GM3）：`gm3_metrics` 放行字与对照字（候选／机器首选／整理本）先按本书码位表归一再比（`--norm-dir`，`charnorm.codepoints_of`；每晚入口随书层配置一并拉 config/codepoints.yaml），再折繁简；三国志「别→別」这类书级归一不算候选外。

## [0.8.82] - 2026-12-22

> 发版说明（GM2）：换包占位格页闸（旧页有格、新包 0 格就拦）；交单预检漏口、失联满 8 次停下、land-web 拦撤放行字、col_leak 自检等小线。

- MINOR（12-22，CV2）：整列漏切自检 `col_leak`（四层守恒监控 P0）：①有墨 0 格列（定字层某列 0 字而原图列窗口内有正文量级的墨，扣印、框线；汉书 14:141、13:24/26/32 型）②中间空洞列（0 字且带拒因、列号更大一侧仍有正文）。阈值在 `config/cut_conservation.json`（缺省只告警，`uncovered.mode: block` 才挡标 main）。`page_leak.check_pack` 带出 `col_leak`、round-check 判词加「有墨 0 格列」；`rejected_columns` 去掉「整页≥60 格」下限与「版心二字一刀切」豁免（切字兜底判的版心不再豁免）；看板 `cols_cut_nonbody` 单列计数切字兜底判版心／split 的拒列（暂不进待办）；`scripts/col_leak_daily.py` 出 TVQ metrics jsonl（缺输入发 null＋MISSING）。
- **磁盘线口径写明（GM2，EXE2 12-22）**：`disk_min_gb`、`machine.disk_free_gb`、领单闸（`_local_free_gb`）、准备段资源行的「GB」全是 **GiB（字节÷2^30）**；df -h 看到的 `G` 也是 GiB，`df -H`／厂商标称才是 10^9。例：14.62 GiB ≈ 15.7 GB，过不了 15 的线（15 指 15 GiB）。
- **失联满 8 次停下报人（GM2，12-22 数据回放）**：一张单租约过期失联满 8 次不再重排，判失败「执行会话失联 N 次（租约过期）」等人看（原来只按免费失联额度算，额度大时会一直排）。依据：失联 8 次的 161 张单只有 49% 最后跑成；3 次的 82% 会跑成，所以不早停。失联一次即转只派单（优先级 1000）的规则早已在，比「满 3 次」更早；`GUJI_JOBS_LOST_STOP_N` 可调（0＝不设）。
- **交单预检：解不出钉的 cv 版本时不再放行（GM2，12-22 #30517 的漏口）**：本机没有 cv 仓、或提交不在其中，原来 `cv_tag` 解不出就当「不判」放行，钉旧 cv 的有人裁册就这么交进来。现在 rerun／ab 单解不出版本时，该册有人裁或问不到人裁数都拦（写 `--cv vX.Y.Z` 或 `--waive-old-decisions "理由"`）；旧 cv 且问不到人裁数同样拦。另外单子记下 `submitted_with`（交单方 manager 版本、署名、会话号，不进指纹），豁免记 `waivers`。
- 换包：现行页有格（含只有占位格 □〓▣）而新包该页 0 格，1–2 页也拦（原先只提示）。land --text、swap book-text、自动对账三条路都过 `u_handoff`，同一闸；放行 `GUJI_SWAP_PAGE_WAIVE=<理由>`（≥3 页仍须 `GUJI_ALLOW_PAGE_DROP=1`）。后汉书 12:176、16:168、18:2 这类页由此拦住。（GM2）
AI 级落字也认撤放行格（land-web --from-batch 带 --include-ai 时拦已撤旧字）；061 u11872 己 登入撤放行格。
AI 放行落库常规化准备：已复核批名单 tools/dianjiao/ai_hold/已复核批.tsv（ai_hold.reviewed_batches／is_reviewed）、暂缓册.tsv、ai-gap --reviewed-list 干跑清单。收单／定时任务接名单由 GM4 改。GM2 12-22

## [0.8.81] - 2026-12-22

> 发版说明（GM2）：换包丢字事故的保护补齐（CV0 四处＋GM4 回放）：夹注半格缺格拦、列中／列首／列尾缺格拦（col_ref_len 接口，没字段仍拦）、整页真字没了拦、字变量闸、人裁格被改单独放行口、结构化记录；干跑不受暂缓；另带 dev 合集（执行机心跳与交单预检、AI 钉分辨、progress-sync 等）。仍不解除全书换包暂缓。

- PATCH（12-22，CV2）：新增 `guji cut-health <包里的册目录…>`（只读 row_segment／border_detect_gate，不看图、不要 torch）：页周期贴搜索下界 70、P 低于册中位 8%、弹性 DP 无解列、无列页、n_cells＝0 的中间空洞列、高／矮格列率、列尾高格率，按 WARN／BLOCK 阈值判，`--jsonl` 出 GM3 §5.2 格式 metrics（tag `BOOK.<id>.<册>.CUT.<指标>`，n<20 → UNCERTAIN）；`--flip 旧 新`：新旧两份包逐页逐列逐格纵向 IoU（缺省 0.85）、字格数变、新增无列页、新增 0 格列。依据与样本数见 ai-team domain/CV/A22/数据驱动报告-2026-12-22.md §4.3。
- PATCH（12-22，CV2）：`guji job precheck` 加「格位表与页钉位是否对得上」（`jobs/layout_pins_check.py`）：册配置开了 `row_segment.layout_prior`、语料里有 `page_pins.jsonl` 时，按该册页钉位**内容指纹**（不比时间戳）对表旁的 `layout_slots.meta.json`（cv `scripts/shiji_dzg_layout.py` 生成表时写）：不一致 → 拦交单（钉位改了、表没重生成，汉书 23 p5–7 `row_offset` 事故）；老表没有这份记录 → 只警告，并列出 `row_offset≠0` 且表与按钉位重生成不一致的页。重生成并推新表（带 meta）后才硬拦。
  **只查真读表的册**：册生效配置 `row_segment.page_map` 不是 off（loose／strict／pins，文渊阁组 wenyuange@25 是 pins）时，cv 把 `layout_prior` 置空、不算指纹，表没人读（`row_offset` 由 row_segment 运行时现算），预检跳过；只有 page_map=off 且写了 layout_prior 的册（如殿本）才查（CV0 12-22 更正）。
- 换包缺格拦接 align_ref.col_ref_len（CV4，整理本每列字数；cv 带该字段的版本发出、册升钉后才有）：n 为整数、新包该列格数（含 a/b 半格）≥ n、且该列每个带整理本字的格读字都等于整理本字，才把列中／列首／列尾缺格从硬拦降到零星档；n 为 null、没这页这列的键、没有字段一律仍拦。复制邻字、整理本对位字两条硬拦不变。`pack_col_ref_len` 读产物包页文件。
- **layout_pins_check 经 cv 门面取 cv 内部（GM2）**：`utils.daizhige`、`steps.row_segment_pagemap` 登记进 `_cv._FALLBACK`，不再直接 import（守卫 test_cv_surface 原来红）。
- **失联写原因（GM2，CV0 12-22，不加列）**：收回租约的那条语句现在把失联原因写进 `attempt.log_tail`（JSON `{"lost": {code: LEASE_LOST, stage, progress, last_heartbeat, silent_s, ran_s, worker, session, mode: dispatch|self, turn_ended: unknown}}`；丢掉的机器自己写不了，所以由收回方写；mode＝优先级 ≥1000 算派单、否则自领），`reap` 事件在原句后加「（派单/自领，阶段 X，跑了 N 秒后没了心跳）」。会话回合是否结束库里查不到，先填 unknown。
- **跑单时顺手刷新机器表（GM2，12-22）**：派单机不走空闲轮询，机器表的磁盘值只在 `work()` 起来时报一次，所以 Ops 看到的空闲磁盘是旧的（#30500 白派到只剩 12 GB 的 cc-B-48）。现在 Job 心跳里也调机器表心跳（10 分钟一次），派单机跑单期间磁盘／版本照常刷新；run-one 起头与收尾仍会再报一次。
- **旧 cv 单准备段不再因缺 `core.decision_rows` 白败（GM2，EXE1 12-22 #30517）**：钉 cv <0.10.68（没有决定表读口）的单，准备段 db-pull 在 `GUJI_DECISIONS_STRICT=1` 下会因 `No module named 'open_guji_cv.core.decision_rows'` 当拉库失败、退回重排两次。现在 `cli_db._decisions_pull` 认出「cv 太旧」就跳过拉决定、打一句人话；没人裁的册照常跑（原来是误伤）；有人裁的册由准备段的闸直接判配置类失败（不重排），理由写「cv 太旧、读不到人裁，请升到 ≥0.10.68」。
- **旧 cv 单的人裁核对失败时不放行；豁免要记人记理由（GM2，协调者 12-22）**：旧 cv 跳过拉决定后，中心库问不到「这册有没有人裁」按环境类失败重排，不当 0 条照跑；`--waive-old-decisions` 现在可带理由（`--waive-old-decisions "理由"`），谁、什么理由记进单子 `waivers.old_decisions`。
- 换包整页真字没了硬拦（GM2，GM4 12-22 后汉书 32 的 110:8）：现行该页有真字（1 个就算，不设 N；□〓▣ 不算）、换包后写出的正文这页缺或全空，一律拦并列出页、字数、首格；以最终写出的正文为准，不看包里有没有这一页（「整页不换」不是漏口）。放行口 `GUJI_SWAP_PAGE_WAIVE=<理由>`（逐页看图后），与 `GUJI_ALLOW_PAGE_DROP`（≥3 页导出不全那道）分开。回放：后汉书 32 的 110（7 字）拦住；汉书 05 p12（50 字）、07 p116（11 字）、11 p38／p52（28／22 字）表格页也会拦，要逐页看图后写理由放行。
- 换包量闸＋半格缺格硬拦＋结构化记录（GM2，CV0 四处保护＋GM4 回放 12-22）：①`lost_chars` 夹注 a/b 半格缺格同整格一样硬拦（a、b 各自按顺序看）；②`swap_change_gate`（已出 v0.1 的册）：字变字（两边真字、不同、非人裁）≥10 要人看、≥50 停换；人裁／手改格被改>0 拦；无耦合删单画字同册≥3 拦（新包没有这一页＝表格页整页删不计）；同一字对占字变字 30% 以上（字变字≥10）报码位归一漏了；单提交总改动≥600 停换。清单写 out_dir/swap_char_changes.tsv。放行口 `GUJI_SWAP_CHANGE_WAIVE=<理由>`（人看线）、`GUJI_SWAP_MASS_WAIVE=<理由>`（停换线）；③每次换包提交写一行 `booktext.swap_diff/1` 到 `<ws>/reports/<册>/_swap_records.jsonl`（commit、book_id、vol、changed、deleted、human_touched、single_stroke_deleted、published）。阈值来自 GM4 对 121 个换包提交的回放（已知问题册字变字最大 25）。
- 换包干跑（`swap book-text` 不带 `--push`）不受暂缓限制，只在 stderr 提示；真推才拦、才记「待对账」（总管／GM4 12-22）。读不到整理本对位数据时，零星删格并进同一张「正文字被删」清单一次列全（不再另起一条被截断，168:7:1 因此漏列）。
- 换包量闸：人裁／手改格被改>0 与「同一字对占 30%」对所有册生效，人裁格被改有单独放行口 `GUJI_SWAP_HUMAN_WAIVE=<格号,格号=理由>`（须点名每一格，不被其它放行口带过）；未出 v0.1 的册字变字≥10 只列清单。
- progress-sync 补 0（GM4 d2f09790）加护栏：条目表里至少有这部书别的册的行才补 0，整部书都没行（可能还没同步）不清零。
- PATCH（12-22，GM3）：新增 `tools/dianjiao/gm3_metrics.py`（只读、不连库）：放行字不在候选率、刻形字对命中率、AI 行 consumed 为空数、book-text 落地漏落率、撤回率、基准年龄，输出 guji-scada 的 TVQ jsonl（tag 五段式，STATION=GM3A/GM3L/GM3W/GM3C/BENCH）。输入是本机文件（事件行用 `DecisionsClient.rows_page` 串行拉到本机；也认 GM2 ai-gap all.json、scada gates.json）；`tests/test_gm3_metrics.py` 用 057 榮／末写串、康熙户戸、脉经漏落、全唐文撤回等真例回测。说明见 ai-team domain/GM/GM3/数据驱动报告-2026-12-22.md 第五节。
- PATCH（12-22，GM3）：`gm3_metrics.py` 的落地漏落把「待落」（放行晚于该册上次按包落字）与「真漏」分开：告警只看 LAND_GAP_RATE（真漏）和 LAND_PENDING_STALE（待落超 3 天）；`--hold-ws`／`--hold-batch` 暂缓批改报 *_HELD。
- PATCH（12-22，GM3）：`gm3_metrics.py` 加 `--hold-file`（读 ai-team metrics/hold-batches.txt，批名可带 *）与 `--hold-since`；暂缓满 7 天报 HOLD_AGE_DAYS overdue，防止豁免变永久。
- PATCH（12-22，GM3）：新增 `tools/dianjiao/gm3_metrics_nightly.py` （由 Ops 服务器 systemd 每天 UTC 10:30 跑并推 ai-team；不用 GitHub workflow）：按 seq 增量串行拉各书 AI 放行事件，出当天指标 jsonl；总写文件、第一行 RUN_STATUS，失败退出码 1，不静默。`gm3_metrics` 的放行字不在候选率先按繁→简折叠比对（机器首选常是简体、AI 录正字，如 单→單 不算候选外）。
- PATCH（12-22，GM3）：`gm3_metrics_nightly.py`：`--carve-tsv` 改为每书一张（`WS=路径`，不带 WS 的路径只给全唐文），没有表的书出 CARVE_TABLE_ROWS=−1、不出刻形命中率；同一天已有成功文件时，失败的重跑另存 `.failed.jsonl`、不覆盖；`--snapshot` 自动取活跃书。
- PATCH（12-22，GM3）：`gm3_metrics` 刻形字对改和放行闸同一来源（`--carve-from-config`＝`collect.carve_pairs_env(book=ws)`：书层 ref_carved_pairs ∪ 书名 TSV）；`gm3_metrics_nightly` 每书先只读拉 config/book_defaults.yaml＋books/（约 4 秒）。读不到书层配置又没书名 TSV 才写无表。
- PATCH（12-22，GM3）：`gm3_metrics` 对齐 CV0《接入契约》：读不到／无表／无门禁写 `value:null`（+`detail.nodata/nobase`，quality=UNCERTAIN），不再用 −1；基准年龄标签改 `BENCH.<READ|DEC|CUT>_AGE_D`（无门禁书 `BENCH.ANY_AGE_D`＝null）。
- PATCH（12-22，GM4）：cv v0.12.16 铁形近对降级：疑问码 `iron_near_pair` 归 near_form_guard（N01，不再落 unknown）；卡带 `iron_near_pair`，候选 cands/1 并入放行字、partner、ref（`cands_attach.add_tie_partners`）。
- PATCH（12-22，GM4）：新增 `tools/gm4_monitor.py`（只读、只报告）：看板待审对现算、看板陈旧册、open 无 u、自动重算成功率与同册重复停、bench 陈旧、未落地人裁与真漏候选（`--book-text`）、账有页而 book-text 无格页（排除 page 0 与 page_kinds 登记页）。每行一条指标 JSON，格式见 ai-team domain/GM/GM4/数据驱动报告-2026-12-22.md 第五节；阈值先只告警不拦流程。
- PATCH（12-22，GM4）：`progress-sync` 的待审数对账补上「条目表没有这册任何行、看板却有待审数」的册（康熙第 20 册 5,920），原先因没有 live 行被跳过、永远刷不掉；现按 0 补。
- PATCH（12-22，GM4）：自动重算「配方漂移」按方向分：账（钉子账末行）领先 main → `stop_gate=recipe_ledger_ahead`，账落后 → `recipe_ledger_behind`，其余配方问题仍 `recipe`；stop_reason 文本带「账领先 main／账落后 main」。数据：recompute_runs 59 条全停、30 条停在此闸且全是账领先（全书换包暂缓，main 号追不上），分开后能单独统计与告警。

## [0.8.80] - 2026-12-22

> 发版说明（GM2）：**cv≥0.12.13 要 manager≥0.8.80。**从 v0.8.79 切，只挑 2e963f42（异体平票 variant_tie 归 V01；cv v0.12.13 已在用这个码，旧版 manager 会落成 unknown）。


## [0.8.79] - 2026-12-22

> 发版说明（GM2）：换包丢字事故后续：列中／列首／列尾缺格硬拦（139 条回归过）、补落 AI 放行漏写的字的拦、撤回换包后字格编号补登、land-web 点名落字补出处等 dev 合集。仍不解除全书换包暂缓。

land-web：--cell-file 点名格直接落（册、u、字，过 canon）；--from-batch 认 evt_ 行 id；暂不落 AI 批次名单 tools/dianjiao/ai_hold（只拦 AI）；ai-gap 加早于/晚于按包落字列、--fill-ids；consumed-sweep --ai 按 seq 全量比、--apply 只标已落的现行 AI 行。GM2 12-22
swap／land_text 落文本前加 block_new 拦字（merge_chars；已撤放行的 47 格旧字、暂不落名单批次的 AI 字；人裁照收，报告 ai_held）；暂不落 AI 批次名单撤空，撤放行格见 tools/dianjiao/ai_hold/撤放行格.tsv。GM2 12-22
- 换包「列中／列首缺格」硬拦（GM2，换包丢单画字回归）：旧包整格（非 a/b 夹注半格）被删，新包这一列在这个行号没有格而后面还有格（格号按整理本位次给，缺号＝整理本有字没切出格），不看零星档、不依赖整理本数据一律拦。列尾缺格（后面没有格）判不出整理本在不在，也拦（权宜，误拦可接受；等 CV4 的 align_ref 每列整理本字数 `col_ref_len` 再收窄，该字段为 null 仍拦）。回归（CV2 139 条＋GM4 _land，对照表见 ai-team domain/GM/GM2/换包回归-139条对照表.tsv）：后汉书 01/02/05 的 A 类全拦；汉书 05/07/11/21 无新增拦。
- PATCH（12-22，GM2）：`guji uid adopt-book-text` 加 `--allow-gone u,u`：被顶掉的旧号在 book-text 里没去处也没记作废（账与 book-text 对同一格各发了号）、人看图确认后可退役；缺省仍拒绝。

## [0.8.78] - 2026-12-22

> 发版说明（GM2）：换包丢字事故后续：整理本对得上字就拦；dev 上 0.8.77 之后各线的小改动一并带上。仍不解除全书换包暂缓。

- 换包「整理本对得上字就一律拦」（GM2，换包丢单画字事故）：`lost_chars` 新增——被删旧格的字正是新包同列相邻格（行差≤1）的整理本对位字、而那格现读成别的字，不看零星档一律硬拦；整理本字取自导出旁 plan.json 指明的产物包 align_ref（`pack_ref_chars`），读不到时旧口径不变。
- 换包读不到整理本对位数据（没有整理本或产物包不可读）时，有删格就拦、记待对账（问题里单列原因）；放行写 GUJI_SWAP_ALLOW_CHAR_DELETE=1＋理由。
- **失联一次的单转「只派单」（优先级 1000）（GM2，协调者 12-22）**：cc-C 自领会话跑 8 分钟以上的长单必丢（一小时约 47 次租约过期，#30385 一单丢 5 次；同一时段 cc-B 派单 0 次）。回收租约时单子退回排队的同时优先级升到 1000（已是 1000 的、取消中的、次数用完的不动），自领领不到，只有 Ops 派单机领。原优先级不保留（要插队用 `guji job bump`）；`GUJI_JOBS_LOST_TO_DISPATCH=0` 关。
- PATCH（12-22，GM2）：cv 形近字组登记表（`config/near_groups/`，cv v0.12.16 起）进底库清单后，precheck／交单预检（`corpus_repo_drift`、`submit_gate`）只有登记表对不上时加一句「钉的底库与这版 cv 登记表版本不配，按 cv 报错里的底库号改钉或换 cv」；旧底库遇新 cv 的登记表文件仍只算新增、不报。其余读口、`guji corpus build-base`（经 cv `collect` 自动收登记表）不用改。
- **跑完回报改认 cv 的 `[stale_rulings]` 警告（GM2，接 CV2 38a7b453）**：cv 在页被判新鲜跳过、本机有晚于该页产物的定字裁定且产物里没吃进时打 `⚠ [stale_rulings] <步> pN:`（正式接口是报告的 stale_rulings／stale_ruling_pages；跑批不开 --json，认同关键字的日志行）。有它就按它的页清单写 warn 事件和结果 check/decide_noop；旧 cv 没有这行，仍按「定字收尾几步全跳过＋中心库该册有新裁定」兜底。
- 跑完回报再认 cv 的两种情况（接 CV2 8983814c，v0.12.14 起）：警告行里只有「另有 N 条…未判」（格号对不上产物，报告键 stale_rulings_unjudged）→ warn「有 N 条判不了，需人看」，不算空跑；`[stale_rulings] 读裁定失败` → 注明警告不可用并退回「定字收尾全跳过＋中心库有新裁定」的兜底判据。

## [0.8.77] - 2026-12-22

> 发版说明（GM2）：MINOR 之前的 PATCH 合集，从 dev 切（0.8.76 之后 dev 上各线已做完、CI 全绿的提交）。全书换包暂缓照旧（GUJI_SWAP_HOLD 缺省 *），本版不解除。主要：落地统一用字 canon_release（GM3，书码位表优先于拆判字组豁免，读不到 cv 即停）；换包 ai_hold（已落 AI 定字不被旧包改回，读不到中心库 AI 裁定该册不换并记待对账）；run-one 要有明确执行方名；page_leak 整页／半页漏切自检；uid adopt-book-text；land-web 暂停名单与格号一致性闸；没带 force 的重放遇新裁定拦下；其余见下。

- PATCH（12-22，GM2，#30289）：①执行机（runner 的环境带 `GUJI_DECISIONS_STRICT=1`，单上可覆盖）上 `guji db pull` 拉决定（text_decision→decisions/）失败按**失败**算，退出码非 0，准备段失败、单子退回重排；其它场合仍只警告；②开跑前核对：本机 `decisions/<册>.jsonl` 的人裁行数少于中心库该册的（只漏一部分，「读 0 条」闸挡不住），先 `guji decision pull <ws> --full` 整刷再记环境类失败退回重排；问不到中心库只警告不拦。
- 修：land-web 落 1.x 册前核人裁账（12-22）：补拉决定表后，守卫读到的人裁格数与中心库该册定字人裁格数对比，读不到、中心库有人而读到 0、读到不足 40%、读到的多数中心库没有，一律 guard-stop，报册号与两边条数；每次落 1.x 都打印两边条数；加测试。1.x 放行名单（workflow LAND_WEB_ALLOW_1X）仍暂空，待 ZM 01 册票验证后放开。
- 修：`swap.booktext.load_human` 同时读两位册段（`01:…`）和三位册段（`001:…`，12-13 起会员确认的网站票）的人裁，同格不同字取时间新的；此前只读两位，会漏掉网站确认的人裁（殿本 01 册 88:6:6b 務）。land-web 1.x 放行名单已放开（守卫在）。
- PATCH（12-22，GM2，#30289/#30330 等执行机准备「cv」段退出码 128）：执行机自更新（`_manager_outdated`／`_refresh_manager`）改跟**最新正式 tag**（vX.Y.Z，不含 rc；远端一个都没有才退回 main），并显式取该 tag。根因：v0.8.73 合 main 与打 tag 间有空档，种子仓 HEAD 在 main、不在任何 tag 上，cv `ensure_manager.sh` 的 `git describe --exact-match` 退出 128，`set -e` 整个准备脚本退出（cv ae473549 已加兜底与测试）。**发版规矩：合 main 后立刻打 tag，中间不插别的事；tag 读回（ls-remote）之前，不把新版本号告诉 Ops 当最低版本。**
decision ai-gap 加分类：landed_by_norm、人裁已盖(text_ok/differs)、无格(册不在/u作废/u缺)、漏落分 空位可补/已撤放行/格号错/较早AI/其他；--revoked-dir 排除已撤放行存档；归一表要本机装 cv＋guji（skeleton 要 guji 命令）。GM2 12-22
- PATCH（12-22，GM2，#30283／#30381 在跑时被「vm」取消、查不出是谁）：`guji job cancel` 没有明确名字（`GUJI_JOBS_WHO` 没设，或只是 vm／localhost／本机主机名）拒绝执行并提示怎么设；撤**在跑**的单还要 `--why "理由"`，名字和理由一起记进单子的 cancel 事件；撤排队中的单同样要名字（理由可选）。
- 修：`guji db pull --force` 丢弃本地改动前先和库里这次拉下来的新版按行比：本机 jsonl 的行都已在库里的，不再报「丢掉未推文件」（改报一行说明，仍备份）；有库里没有的行照旧报。备份挪到新版拉下来之后、装文件之前。
- 修：bench 基线挑选加补丁线标记表（`bench/baseline.py` `PATCH_LINES`：v0.12.13→v0.12.3、v0.10.55→v0.10.36，以后加一行即可）：补丁线 tag 不当别的版本的对照（v0.12.14 的对照是 v0.12.12），补丁线自己的对照取分出点；加测试。
- 修：ops/glyph_snapshot 的 min_manager 比较不再引 jobs.spec（它把 jobs.* 拉进 import 环主环，test_import_cycles 红）。
- PATCH（12-22，GM2）：`guji land-web` 加一道：身份账里这个 u 现行的格号 ≠ book-text 里这个 u 的格号（任何档）就不落、进「留给 collect」报告（理由「账与文本格号不一致」），等对齐。起因后汉书 01 撤回换包后 12 格账与 book-text 键位错位。票上格号 ≠ book-text 格号的旧规矩不变（切分档拦、字档按 u 认格同框改号不拦）。
- **从 char_decide 起重放不带 force 会空跑：交单拦、跑完报、自动重算补 force（GM2，CV2 12-22）**：新写的人裁／AI 裁定不进定字收尾各步（cell_state／group_decision／char_decide／decide_gate）的指纹，不带 force 时它们全报「新鲜，跳过」，包与上一版一字不差、单子却 succeeded（#29125 康熙 03；带 force 的 #29983 才吃进去）。① `job submit` 预检：起步在定字收尾几步、没带 force、而该册在现行 main 包之后有新裁定 → 拦（只问「有没有」，按册、取 1 条）；确实不需要的 `--allow-noforce-replay "理由"` 放行；② 执行机跑完：这几步页行全是「新鲜，跳过」且该册有晚于 main 的新裁定 → warn 事件＋结果 `check/decide_noop`，不挡单；③ 自动重算：ruling／ctx_ruling 触发也算 FORCE_KINDS（此前只有切分钉、钉状态、字形库）。近 1500 张成功单里按定义只找到 #29125 一例。
- **run-one 要有明确的执行方名（GM2，已写好、等 Ops 在派单命令里带 GUJI_JOBS_WHO 后随下一版发）**：`guji job run-one`（含 `--detach`）在 GUJI_JOBS_WHO 没设、或只是 vm／localhost／本机主机名时，领单前报错退出（退出码 4），不碰任务库；12-22 cc-B-9 因此在任务库里记成「vm」。自领的 `work` 起法不受影响；确要放行设 `GUJI_ALLOW_DEFAULT_WHO=1`。
- 增：`guji decision consumed-sweep <书ID> --ai`（只读）连 AI 级放行一起查，waiting 即推库后没落进 book-text 的 AI 放行（补落走 land-web --include-ai）。
- PATCH（12-22，GM2）：新增 `guji uid adopt-book-text <册>`（`--book-text 仓`／`--char 文件`，可 `--cell 页:列:格=u`、`--pages`）：以 book-text 为准，把书侧新发的 u（账 u_max 以上或账上没有的）登进该页现行行、被顶掉的旧号随 book-text 挪到同页别格或记 gone、`u_retired` 里账上没记的补退役；已占用／已作废的 u、对不上的格一律拒绝；缺省只试算，`--write` 先备份再追加并 verify。撤回换包后账缺号用（后汉书 01，GM4 12-22）。
- PATCH（12-22，GM4）：新增 `scripts/withdraw_left_solo_pending.py`：左行单行小注换包落账（uid advance 真退役）之后、发站之前，对账里 why=jiazhu_left_solo 的退役 u 撤下开着的待审条目（缺省 dry-run）。
- 修：land-web 1.x 人裁账核对加「按 u 跟到现格」：格号对不上（改过切分）的人裁按 u 找回，并入守卫读到的人裁；仍跟不上的（u 已不在现文本／无 u 且格号读不到）打印条数与格号；加测试。
round-check 新增整页／半页漏切自检（汉书 14:141 满页正文线上 0 格，12-22）：候选包某页 0 格而原图正文区有墨、且不是表页（内部长横线≥3）、不在册配置非正文页里→`pass` 为假、verdict 报「⛔整页漏切：pN」，不许标 main；格数不到同册中位 30% 而墨量不低于中位一半→「⚠半页漏切候选」只告警。读不到原图／册配置时不判、不挡。新模块 `guji_manager/page_leak.py`，summary.json 带 `page_leak`。
另：同一自检加「整列被闸拒」告警（`page_leak.rejected_columns`）：decide 层某列 0 格且带 error（如 non_body_column「假竖线劈开的半列」，版心列除外），而该页别的列有格（≥60）→ verdict「⚠整列被闸拒 N 列」，summary.json 的 `page_leak.rejected_cols`。汉书 13 册 24/26/32 页（律历志夹注页）整列丢字时轮检原先不报。只告警不挡。


## [0.8.76] - 2026-12-22

> 发版说明（GM2）：PATCH，只带换包删格硬拦一项（从 v0.8.75 切，不带 dev 上别的改动；canon、page_leak 等排下一版）。全书换包暂缓照旧（GUJI_SWAP_HOLD 缺省 *）。发版规矩：合 main 后立刻打 tag；tag 读回前不把新版本号当最低版本告诉 Ops。

- 修（12-22 后汉书「各一等」→「各等等」根因）：换包删格守卫 `lost_chars`——旧格被删、同页同列相邻位置新增一格且新增字与它邻格同字（单画字「一」「二」被删、复制邻字顶替）时，不看「零星放行」档，一律硬拦（旧文本不动、册记进清单）。此前零星一两格只记 notes 放行，所以这类坏格漏过。加测试 `test_lost_chars_blocks_single_stroke_replaced_by_duplicate_neighbor`。根因在新包少切／重切错格位（uid 按框配对认不出这格→记 gone），换包的字对账只是照单落；包的毛病归 CV0 的 tie_gap／夹注重切线。

## [0.8.75] - 2026-12-22

> 发版说明（GM2）：PATCH 紧急止血，只带换包暂缓这一项（从 v0.8.74 切，不带 dev 上别的改动）。发版规矩：合 main 后立刻打 tag；tag 读回前不把新版本号当最低版本告诉 Ops。

- 修（紧急，12-22 后汉书「一」格事故）：换包暂缓缺省全书（`GUJI_SWAP_HOLD` 缺省 `*`，设空串＝不暂缓；`书ID:册`、`书ID:*` 照旧）。判断收进 `swap/hold.py`，三条换包落 book-text 的路都拦：标 main 后自动跟进、`guji swap book-text`／`swap run`、`guji land --text-apply`（含 `GUJI_AUTO_LAND_TEXT=1`），统一在 `swap.booktext.do_book` 的换包分支（collect／land-web 落人裁定字不受影响）。拦下时写明原因并记 `<工作区>/reports/_swap_held.tsv`（待对账，`swap main-audit` 也会列出）；手动放行 `guji swap book-text --waive-hold <理由>` 或 `GUJI_SWAP_HOLD_WAIVE=理由`（理由必填）。测试夹具缺省放开暂缓；加 `tests/swap/test_swap_hold.py`。

## [0.8.74] - 2026-12-22

> 发版说明（GM2）：PATCH 热修，只带自更新跟正式 tag 一项（从 v0.8.73 切）。发版规矩：合 main 后立刻打 tag；tag 读回前不把新版本号当最低版本告诉 Ops。

## [0.8.73] - 2026-12-22

> 发版说明（GM2）：PATCH。执行机拉决定失败按失败算；开跑前核对本机人裁行数不少于中心库；land-web 落 1.x 册前核人裁账；load_human 读三位册段人裁。

- 加（12-22，CV4，殿本 g27）：`guji glyph-db snapshot --exclude-list FILE [--exclude-batch 批次,…]`——「不参与匹配」名单进快照清单（`exclude`：实例号、入库批次名、名单文件 sha，并入 digest），建钉版库时只在 `glyph-g<N>.db` 里摘这些刻例（字头计数与状态跟着减，空字头删），实例、准入台账、人裁、真源与中心库都不动，下一版可放回；`pin-build` 按清单重放。名单里有库里没有的实例号、批次名一条都对不上时拒出。测试 `tests/test_glyph_snapshot_exclude.py`。GM2 审后补：清单带 `exclude` 时写 `min_manager`（0.8.73），`build_pinned_db`／`pin-verify` 遇本机更低就拒；`job submit` 按册钉的清单自动把 `manager_min` 抬到该版（读不到清单就提示放过）；`apply_exclude` 返回 `emptied_glyphs`（摘空的字头）并写进清单 `exclude_applied`、屏幕警告；不带名单的快照清单键与 digest 不变（有测试）。

## [0.8.72] - 2026-12-22

> 发版说明（GM2）：PATCH。拉库被杀不再把已装的新文件当未推（待生效基准，有标记时不许推）；执行机单内临时 uid 账被杀后下一单还原。
- PATCH（12-22，GM2，#30289 康熙 04）：准备段读到人裁 0 条的闸（v0.8.69）在本机没有该册 `decisions/<册>.jsonl`、而中心库有人裁时，改记**环境类失败**（退回重排、重做准备段），不再当配置错误等人看——这是这次 db pull 没拉下决定（`_decisions_pull` 失败只警告，中心库 CPU 超限时发生）；本机文件在、仍读 0 条才按旧 cv 拦。
- 修：`guji db pull` 被杀后，已装上的库里新文件对着旧基准被当成「本机改了没推」（三国志册 16／17，下一次 `pull --force` 备份后丢掉）。现在装文件前先在状态里记「待生效基准」（`pending_pull`），装完写正式状态时一并去掉；`local_changes`／`--only` 拉取认它（文件等于旧基准或待生效基准都不算改动，两者都不等才算真改动）；有标记时 `db push`／`db sync`（含 `--only`）拒绝，先 `guji db pull` 做完；加三个被杀点（装前、装一半、装完未写状态）与真改动仍能认出的测试。
- 修：执行机单内临时补入字格身份账（只写本机、跑完还原）被杀时账没还原：现在先把原账暂存到 `~/.guji-jobs/uid-prejob/`，下一单开头先放回；加测试。
- 修：land-web 落 1.x 册前核人裁账（12-22）：补拉决定表后，守卫读到的人裁格数与中心库该册定字人裁格数对比，读不到、中心库有人而读到 0、读到不足 40%、读到的多数中心库没有，一律 guard-stop，报册号与两边条数；每次落 1.x 都打印两边条数；加测试。1.x 放行名单（workflow LAND_WEB_ALLOW_1X）仍暂空，待 ZM 01 册票验证后放开。

## [0.8.71] - 2026-12-22

> 发版说明（GM2）：PATCH。放行规则（dev 上 050d4a61 等六笔，已审）、db-pull 过载本机重试、--detach 启动慢不起第二个进程。
- 修：`admit_gate`、收单 `ai_ruling_chars`、`glyph_audit_ai.gate_check` 调 `carve_pairs_env` 时传书（书名 TSV 并集才在放行闸里生效）；加测试。
- PATCH（12-22，GM2）：`run-one --detach` 启动检查到时进程还活着就算起来了（升级、查中心库、磁盘下限、补装依赖可能比窗口慢，日志里暂时没「上线」）；原先把活着的进程当失败再起第二个，同一张单会有两个进程同时跑（cc-B-53 #30311 报「后台起不来」）。回退第二招前先结束第一招遗留进程。
- PATCH（12-22，GM2）：执行机准备阶段 db-pull 遇中心库 D1 过载（503／overloaded／429）先在本机退避重试 3 次（第 n 次等 n×30 秒±抖动，写 warn 事件好计数），不再立刻退回排队换机器重来（#30342 一晚三次）；中心库连接的退避加 ±30% 抖动，一批执行机不同秒重试。GUJI_PREP_OVERLOAD_RETRIES=0 可关。
- 收轮检查 round-check：册配置 page_kinds.cover 名单页，若 main 包该页有放行字而候选包该页 0 格，summary.json 记 cover_lost，收轮结论行加「⚠cover 页丢格」列页号与格数（只报不挡，落册前必须看图；有正文字就移出 cover 名单重放）。（WYG 汉书01线，三国志 P1 12-22 提）
- PATCH（12-22，GM2）：任务库／中心库的 D1 过载以 400 sql_error 回来（「D1 DB is overloaded」「exceeded its CPU time limit and was reset」）时，当作可重试的瞬时错（OperationalError），领单、写回、看板等经 DB 包装层退避重试，不再直接当语句错退出（#30311 领单整批回滚后 run-one 起不来）。
- PATCH（12-22，GM2）：收回过期领单时，同一次有 ≥5 条领单过期（多半是任务库自己卡了、心跳写不进去，不是这么多机器同时死）先缓 3 分钟再收，期间心跳续上就不判失联；过期很久的照收，少量过期立即收。GUJI_JOBS_MASS_REAP_N／GUJI_JOBS_MASS_REAP_GRACE_S 可调，N=0 关（12-22 03:19 大查询那几分钟 #30334 在好端端的机器上被收回）。
- PATCH（12-22，GM2，任务库 D1 CPU 超限 #30311）：①`list_jobs`（`guji job ls`、看板）不再把全表连同 spec 读出来排序（CV0 统计：每次约 5.9 万行、3–6 秒），改成在跑／排队／其余三段各取至多 limit 个号再按号取整行，顺序与原来一致；②`jobs/d1.py` 请求超过 `GUJI_JOBS_SLOW_S`（缺省 3 秒）或 Worker 回报 rows_read ≥ `GUJI_JOBS_SLOW_ROWS`（缺省 2 万）时，在 `GUJI_JOBS_SLOW_LOG`（缺省 ~/.guji-jobs-slow.log）记一行 JSON（语句头前 80 字、条数、耗时、duration／rows_read／rows_written；不含参数与令牌），失败的批一律记，设 0 关；Worker 回 meta 前只有耗时。派单器（ai-team tools/jobs-dispatcher）近 30／60 分钟 attempt 统计另缓存 90 秒（`DISPATCH_STATS_CACHE_S`）。attempt 的 finished_at 索引待用户点头，未建。
- PATCH（12-22，GM2）：执行方上线的「收回本执行方上个进程没收尾的 #N」只报**自己**的单（`store_d1.own_reaped`）。那批语句顺带收了全库过期租约，以前一股脑报成自己的（cc-B-13 上线时把 srv-gcp-1 冻结醒来前过期的 #30328 报成自己的）；库里没误收，只是日志误导。
- 修：land-web 落 1.x 册前先 `guji db pull --only feedback/events` 补齐人裁账（骨架只拉 books/，云端 1.x 守卫「取不到人裁事件」一直 guard-stop，殿本 01 册 12-22）；拉失败报出册号、守卫保留；加测试。

## [0.8.70] - 2026-12-22

> 发版说明（GM2）：PATCH。左行单行小注 manager 侧（收轮检查跳过旗标段、uid advance 排除假 a 并记 why、md 写 `<|字>`）；领单磁盘下限 disk_min_gb（decide 类缺省 15GB）；near-wenyi、看板重试、自检等累积片段。**左行小注只在后汉书 06 p53 第5列的真包上注入旗标做过模拟，cv 真出旗标的包还没有，cv 带旗标的版本出来后要用真包补验一次。**

- PATCH（12-22，GM2）：任务库看板（`jobs/board.publish`）写中心库遇 D1 overloaded 时退避重试 3 次（4/8 秒），仍失败不吃节流、下一拍马上再试，worker note 带本进程累计失败次数（`guji job workers` 可统计）；12-22 #30286 单成功后看板整批回滚没有重试。
- 修：`carve_pairs_env(book=…)` 给了书名时，书层刻形字对与 `tools/dianjiao/carve_pairs/<书名>.tsv` 取并集（此前书层配置一读到，TSV 就被忽略，全唐文刻形守卫实际没生效）。不给书名不读 TSV。
- PATCH（12-22，GM2，CV4 查 #30311）：单子可带 `disk_min_gb`（领单磁盘下限，GB；不进计算指纹）。D1 领单闸 `_PICK` 比本机家目录盘现有空闲，不够不领，`why_unclaimable` 会说明；decide／decide-groups 类 bench 单 normalize 时缺省写 15（整库嵌入要吃 5–6GB，#30311 在只剩 5GB 的机器上写满盘）。别的单不写，指纹不变。
- PATCH（12-22，GM2，CV0/CV2）：左行单行小注（夹注列只有左行 b、右半空；cv 列旗 `jiazhu_left_solo`）的 manager 侧准备：①收轮检查 `jiazhu_rates` 带这面旗、右行一格都没有的段不记漏半格（没旗的右行整段丢了照报）；②`guji uid advance` 末尾（stderr）报这次退役（gone）的 u 上还挂着多少人裁、人钉、待审条目（只报不改），`advance` 返回里加 `gone_u`。
- PATCH（12-22，GM2 审 CV4 near-wenyi）：`feedback.majority.GROUPS` 撤下 4 个可能含通假的新增字对 p:辦辨、p:簿薄、p:嚴巖、p:括栝（古书里互通，不算稳妥异义对；这些对的格仍留待审），其余 22 对保留。
- PATCH（12-22，GM2）：任务完成通知按现名发：提交人写旧名（A21）时映射到 CV1（`notify.RENAMED`），不再 404 丢通知；新改名在该表加一行。
- PATCH（12-22，GM2）：执行机自检探测脚本遇到元数据坏的包（`importlib.metadata.version` 返回 None）不再 TypeError 整个打挂（srv-gcp-1 的 /opt/guji-venv 因此一直没自检、没能力串）；自检已过但被 guard 等挡着不领单时，也把能力串报进 worker.runner（cc-C-6 guard 停了、caps 一直空，看上去像没自检）。
- PATCH（12-22，GM2）：新增 `guji job selfcheck`（**只读**：不清盘、不补装依赖、不下权重；查依赖版本和缺什么、文意 L2 编码器能否加载、盘余对下限、可用内存，没过退出 1），给重新启用的执行机核现状，别信库里旧的能力串。
- PATCH（12-22，GM3，CV 3c 按需触发配套）：待审卡现算候选 `review/cands_attach` 并刻形伙伴（与 cv 收尾 `glyph_analyzer.cand_src`／`carve` 同口径）：书配置开了 `cand_src` 且 `carve` 非空时，种子＝卡上 3a 候选前 topk＋3c 首位，伙伴 p=None、无 a／c 证据、排最后，`by` 加 `carve=<名>`；3c 一个候选都没有时不并（仍 why=none，推库闸照拒，不让伙伴掩盖权重／向量包故障）。没开 carve 的书行为不变。`_cv` 新登 `glyph_analyzer_mod`／`carve_pairs_table`。已有条目要 `guji pending cands` 重算才出。**指纹变更：无**。
- PATCH（12-22，GM4）：推库闸 `pending_cands_gate` 更正：空表一律拒推（含 `cands.why`＝none／no_patch／not_triggered），仅叠格无读字照旧例外；提示按 why 说明补法（取代同日放行 no_patch／not_triggered 的口径）。
- PATCH（12-22，GM4）：现算候选（`audit cands`／`pending cands`／land 自动补）表为空时写 `doc.cands.why`：`none`（算过没候选）、`no_patch`（无字块图）；空表不挡网站退回旧字段，推库闸仍视为没候选；真候选来了补上空表（CV3 按需 3c 对口）。
- PATCH（12-22，GM4）：换包「正文字被删」拦截（`swap.booktext.lost_chars`）按身份账 lineage 的 `why=jiazhu_left_solo` 豁免左行单行小注列退役的假 a（新增 `Ledger.retired_why()`；对照表按 u 出的「删」行带 `u`）。写 why 由 uid advance 另做。cv 方案 A 前置。
- PATCH（12-22，GM4）：`pending add`（含 --recheck）开卡后仍没候选字的格大声告警（点名格号、说明推库闸会拒推）；--no-cands 也提示。现算候选本来就在 `_attach_cands_to_added`（12-21 起），旧版 manager 没有——镜像要更新。

## [0.8.69] - 2026-12-22

> 发版说明（GM2）：PATCH，热修，从 v0.8.67 切，只带这一件。
- PATCH（12-22，QTW／CV0，全唐文 040 p93 #30306）：旧 cv（< 0.10.68）读不到决定表（text_decision）里的人裁——单字人裁 12-12 起搬出 events、12-14/15 全唐文旧事件转进决定表，cv ≤ 0.10.67 只读 `events/`，准备段「人裁 0 条」照跑，人判过的格回成机器字，单子还 succeeded。加两道闸：① 执行机：准备段读到人裁 0 条而本机 `decisions/<册>.jsonl`（没有该文件就问中心库）有 level=human 的 confirm 行，不许跑（配置类失败，不重试）；单上 `env.GUJI_ALLOW_OLD_CV_DECISIONS=1` 豁免；② 交单预检（`guji job submit`，自动重算同走）：rerun／ab 的 cv < 0.10.68 且中心库该册决定表有人裁就拒交；`--waive-old-decisions` 豁免（`--waive-old-cv` 不再顺带豁免它）。兼容写出（把决定表人裁临时写成旧 cv 读得到的本机 events）另发下一版。


- PATCH（12-21，KX 康熙字典）：`guji land --text-apply`（swap `do_book`）落文本时，标注层（圈、书名框，`NNN.annotation.json`）按**终稿 char**从本机产物的框重建（人加的条目保留），并同步章条目 `annotation_file`；此前只有首发出章（#2294）带标注，换包落文本不带，要手补。读不到本机产物时不动现有文件。测试 `tests/swap/test_sync_annotation.py`。

## [0.8.46] - 2026-12-21

> 发版说明（GM2）：PATCH，无代码改动，只补版本号。v0.8.45 的 tag 误指到 v0.8.44 的合并提交（9a441f8f），作废；0.8.45 的内容（guji bench merge、jobs --cv 认短提交）在 main 里，以 v0.8.46 tag 为准。
- PATCH（12-21，WYG 后汉书线 P0-F）：册号入口统一走 `volkey`——新增 `volkey.parse_vol_spec`／`only_arg` 与命令 `guji vol-key 8,10-12 --book-id <书ID>`（个位册自动补零，打印发站 inputs[only]）；`pending-stats --vols`、`final-review --vols` 认 `vol08`／`8`／全角逗号；`wenyi-batch prep` 的 cells.json 册号写 8／08／065 都能找到 `<册>.char.json`。指纹不变（只动 manager 命令）。
- PATCH（12-20，WYG 复盘 P0-3）：`guji db pull --force` 丢掉本地未推改动之前，先把这些文件原样备份到数据目录旁 `.<名>.pull-backup-<UTC 时间>/`，并在 stderr 报清单与找回办法（拷回数据目录再 `guji db sync`）。force 语义不变；状态损坏（本来就是要 force 重建）或无未推改动时不备份、不挡。起因：后汉书线 12-19、汉书02线 12-20 各被 `pull --force` 冲掉过未推的 seg pin。


## [0.8.42] - 2026-12-20

> 发版说明（GM2）：PATCH。round-check --collect 同册分段单追加合并行。
## [0.8.41] - 2026-12-20

> 发版说明（GM2）：PATCH。执行机领单前清盘更积极（门槛 10G，第二轮清 2 天没用的书仓检出）。
## [0.8.67] - 2026-12-22

> 发版说明（GM2）：PATCH。按需 3c 配合（cv 新步 glyph_candidate_late／glyph_final，manager 先于 cv 发；带按需 3c 的 cv 要求 manager ≥ 0.8.67）；并带 guji job selfcheck。
- PATCH（12-22，GM2，CV3 按需 3c 配合）：认 cv 新步 `glyph_candidate_late`（定字后只给未放行＋弱通道格算 3c）／`glyph_final`：`_cv` 门面登记 `glyph_candidate_late_mod`／`glyph_final_mod`；`hooks.prepare` 跑 `glyph_candidate_late` 时同样先拉全字表向量包；recompute 兜底步序已含两步。manager 里没有读 3c 页产物或收尾产物判缺的地方（`cands_attach`／`guji audit cands` 候选是按图现算，非触发格不受影响），旧包行为不变。要带按需 3c 的 cv（claude/project-thread-ydo7ps 合 dev 后的版本），manager 最低版本＝含本条的版本。
- PATCH（12-22，GM2）：新增 `guji job selfcheck`（现场跑 ML 环境／L2 编码器、能力串、盘闸、可用内存，不领单；有没过的退出 1），给重新启用的执行机核现状，别信库里旧的能力串。
- PATCH（12-22，GM4）：`recompute/triggers.py` 退路步序 `DEFAULT_ORDER` 末尾补 `glyph_candidate_late`、`glyph_final`（cv 按需 3c 新步；装了 cv 时以 load_pipeline 为准，旧包／全格书无影响）。

## [0.8.66] - 2026-12-22

> 发版说明（GM2）：PATCH。执行机文意 L2 编码器自检补「没有分片先 guji model fetch」（0.8.64 实测 cc-C-16／cc-C-20 因无分片仍 !noload）；close-check 新增 1d 读 `_deps.json`；带上 dev 上的 MJ 落框线。
- PATCH（12-22，GM2，CV4 cv 57db6efc）：`guji close-check` 新增 1d「文意依赖在场」：读册产物根下 `_deps.json`（cv 预检每次跑写，4b 填空模型与各 L2 小头的加载状态；册级文件，`pack push` 本来就随包带走、不进产物摘要）。有 `unavailable:…` 判未过（那次跑 L2／4b 没加载上，ctx_l2 悄悄弃权、否决放行通道失效）；旧包没有该文件记 skip。
- PATCH（12-22，GM2）：文意 L2 编码器自检补一步：本机没有 `models/ctx_siku_v1` 的 safetensors 分片（`ctx_fill._local_dir()` 返回 None）时，先按 cv 模型表 `guji model fetch` 取回再试，避免官方 .bin 读不了时无分片可换（v0.8.64 实测 cc-C-16、cc-C-20 能力串 `!noload` 的原因）。
- land 文本一步：字没变、只格框变（钉子修切分后重算）时也落 cord（`land_text.cord_box_changes`）。此前计划改字数为 0 就不调 text_apply，网站框一直是旧的（MJ 12-22 脉经 4:9:3 钉后重算发现）。

## [0.8.65] - 2026-12-22

> 发版说明（GM2）：PATCH。派单模式 run-one-wait 单次等待加上限。
- PATCH（12-21，GM2）：`run-one-wait` 缺省等 5 分钟，`--minutes` 超过 8 分钟按 8 算（环境变量 GUJI_RUNONE_WAIT_MAX_MIN 可改），免得单次等待顶到云会话前台命令时限（实测 ~400 s 被杀、600 s 转后台）而让会话误结束本轮。

## [0.8.64] - 2026-12-22

> 发版说明（GM2）：PATCH。执行机自检真构造文意 L2 编码器：官方权重读不了就自动换 R2 分片并传 GUJI_CTX_ENCODER_DIR，再不行给单设 GUJI_CV_L2_STRICT=1（用到 L2 的书整步报错、不再悄悄弃权）。
- PATCH（12-22，GM2，CV0 查）：执行机领单前自检（`_ml_env_gate`）新增「文意 L2 编码器真构造一次」（`open_guji_cv.groups.ctx_l2.Encoder`，之前只查权重进了 HF 缓存，不代表加载得上）。官方仓只有旧 .bin、torch≥2.6 读不了时 ctx_l2 会整批悄悄弃权（`abstain:no_encoder`），弃权后否决放行的通道也不起作用，文意组本该拦的字可能被放。现在：官方权重加载失败 → 自动取回 R2 safetensors 分片（`ctx_fill._local_dir()`，权重逐位相同）并把 `GUJI_CTX_ENCODER_DIR` 传给每个单子进程；仍失败 → 给单子进程设 `GUJI_CV_L2_STRICT=1`，用到文意 L2 的书整步报错、不再悄悄弃权，不用 L2 的书不受影响；永不挡领单。结果进能力串：`enc:bb25260d`（正常）／`+dir`（走分片）／`!noload`（加载不了），`guji job workers` 可见。cv 没有该模块的旧版跳过、不算失败。

## [0.8.63] - 2026-12-22

> 发版说明（GM2）：PATCH。WYG 要的 seg check 卷首题列不查 JZFLAT（291cac5）；并带上 dev 上的标注层 parts（b96d18a，spec 11 方案 A：不连续的 fid 框写成一条带 parts，schema 同步，无 changelog 片段，此处补记）。
- PATCH（12-22，标注层）：标注层导出把不连续的 fid 框写成一条带 `parts` 的标注（guji-format spec 11 方案 A，schema 副本同步 parts），合并按各片算覆盖。
- PATCH（12-22，汉书02线）：`seg_check.jz_geo_rows` 卷首题列（row_segment 列 flags 含 `cover_tpl`）不查 JZFLAT：cover_tpl_dp 一字一格，字块被印章噪点连宽不是夹注并格；整册 P1 轮检误挡汉书38:2:2。同页非题列照查（测试 test_jz_geo_rows_skips_cover_tpl_column）。

## [0.8.62] - 2026-12-22

> 发版说明（GM2）：PATCH。标注层导出认 cv `in_frame.pgedge`，把跨页续框合成一个标注（cv ≥ v0.12.9）。
- PATCH（12-22，GM2）：标注层导出认 cv `in_frame.pgedge`（'prev'｜'next'，框接上／下一页）：页 N 的 next 片与页 N+1 的 prev 片（页号连续、各恰一片、N 页片收在页尾格、N+1 页片从页首格起）合成一个跨页标注（锚点跨两页，id 仍按读序编、同输入同 id）；配不上的各片单列；没有 `pgedge`（旧产物）行为不变。要 cv ≥ v0.12.9（含 6f85bd2b）才有 `pgedge`。

## [0.8.61] - 2026-12-22

> 发版说明（GM2）：PATCH。guji text cluster 缺省不按机器首选字分组（QTW 79 格 23 簇与手工聚类一致）。
- PATCH（12-22，GM2，QTW 来信）：`guji text cluster` 缺省改为不按机器首选字分组、全部格一起聚类（机器会整类认错，分组会拆开同一真字）；原分组做法加 `--by-head`，`--all-in-one` 留作兼容。QTW 79 格：23 簇，与 QTW 手工聚类逐簇一致（原分组做法 37 簇）；簇内格机器字不同的 7 簇照样能出 char_card 页（`build --need-click` 23 卡）。

## [0.8.60] - 2026-12-22

> 发版说明（GM2）：PATCH。少见字头待审新流程固化（char_card --need-click、按字图簇成卡、guji text cluster，QTW 12-21）；db pull --force 增量还原，省同册小单重复拉库。
- PATCH（12-22，GM2，CV0 来信「省重复拉库」）：`guji db pull` 在排除前缀（`--exclude`／`GUJI_PULL_EXCLUDE`，执行机 rerun_prep 每单都带 `run`）与上次拉库记的一致时走增量，rev 没变不取任何文件（原先 exclude 非空一律整拉）；`--force`（rerun_prep 在同会话第二张单起带 `--reset`）排除前缀不变时也只还原：本机改了的文件换回库里版本、本机新加的删掉、再取 rev 之后的改动，glyph.db 指纹与账本都没变就不重建；还原后本机清单与库不一致则整拉。排除前缀变了、排除前缀碰到字形库／工作区配置、状态损坏仍整拉；`GUJI_DB_FULL_PULL=1`／`GUJI_DB_FORCE_FULL=1` 可强制整拉。原因：CV0 12-17～21 查任务库，近 4 天 prep 里 db-pull 共 94h（WYG 1,220 单）。真实册（纳兰词 988g6pbuo3，带 run 排除）核过：增量拉后数据目录、状态 base／rev／glyph_db_fp 与整拉逐项一致；同册复拉 4 s，改了册 yaml 再 `--force` 5 s 还原（整拉 34 s，冷拉 6 分 26 s）。测试 `tests/from_cv/test_datastore_workcopy_p5.py` 新增两条，改一条（force 不再整拉）。
- PATCH（12-22，GM2，QTW 12-21 少见字头待审新流程）：①`review-pages build char_card --need-click`（模板 1.7.0）：没点的卡不算回答——页头显示还剩几张卡、按钮改「保存」、不写「其余记对」的页文档；`review-pages expand` 对 need_click 卡只认 c_／k_ 文档、忽略页文档，跟随格仅在样例全点后才放，未点卡张数提示；缺省关，现有页行为不变。②char_card 支持按字图簇成卡：格带 `cluster` 时按（建议字，簇）成卡，卡带 `key`（`字~簇号`）／`cluster`，同字头不同刻形各一张卡。③新命令 `guji text cluster`（crops 之后）：按字图层次聚类＋簇心对库刻例，出簇表与 char_card 清单；`guji text crops` 另出干净单字图 `clean/` 与 items.tsv「净图」列。

## [0.8.59] - 2026-12-21

> 发版说明（GM2）：PATCH。派单模式补 `guji job update`／`--detach` 脱离 PATH 里的 guji；一并带上 KX 线书名框跨小行合并（#2333，seam_open）与 d5dc45f 测试。
- PATCH（12-21，GM2）：`run-one --detach` 子进程很快以 3 退出（没领到）时，把原因（同册互斥等）原样打出并返回 3，不再报「后台起不来」。
- PATCH（12-21，GM2）：`_cv` 门面登记 `eval_read_stats`（cv manager_api 新增，测试 test_fallback_matches_cv_facade 要求对齐）。
- PATCH（12-21，GM2）：新增 `guji job update`（受管检出落后 origin/main 或 runner 落后 origin/dev 才更新，已最新不动）；`run-one --detach` 起子进程前自动先更新，补上派单模式没有空闲轮询自更新的缺口。
- PATCH（12-21，GM2）：`run-one --detach` 一律用 `sys.executable -m guji_manager.jobs` 起后台进程，不再依赖 PATH 里的 guji（cc-B-53 等机没有该命令；原回退指向无入口的 guji_manager.cli，也起不来）。
- PATCH（12-21，KX）：标注层导出 `annotation_export.frames_of` 认 cv `frame_detect.seam_open` 的书名框续框：同 `in_frame.fid` 的各片（跨小行、跨列）合成一个标注，格按 `part`／`pos` 排；没有 `fid`（seam_open 关、圈）行为不变。

## [0.8.58] - 2026-12-21

> 发版说明（GM2）：PATCH。run-one --detach 起后核实进程活着、失败换法重试并非零退出。
- PATCH（12-21，GM2）：`run-one --detach` 起后台进程后先确认它真起来了（进程活着且日志里出现「上线」／结论），否则换 `setsid -f ＋ nohup` 再起一次，仍不行就非零退出并打印日志末尾、提示改用前台（EXE1 12-21：cc-B-53 上两次 --detach 进程立刻退出、日志为空，run-one-wait 误返回 1）。补真起子进程的测试。

## [0.8.57] - 2026-12-21

> 发版说明（WYG 复盘线）：PATCH。带上 round-check 对列几何变页的处理（P1 整册重放轮检不再报「N 列没有列图」）与 swap 正文字被删拦截。
- [PATCH 12-21 GM4] swap book-text：换包删格里的正文字在新包同页相邻格找不到时拦下（「正文字被删」，旧文本不动）；GUJI_SWAP_ALLOW_CHAR_DELETE=1 放行；人裁账：旧格被删、同页同行同字新增格唯一时人裁跟字走；scripts/swap_regress_check.py 换包回退核查
- round-check：对照包与候选包 `column_warp` 的 `warped_size` 不同的页（组配置换了切列参数，如 wenyuange@25 的 `column_warp.head_extend`）按换图页处理——对照包这些页不查、闸里结构列不算回退、页级错照挡。原因：对照包列图要按现行配置再生，尺寸对不上（cv StaleRenderError），`seg check` 报「N 列没有列图」拒跑（三国志 14 #30118 3 列、13 #30167 10 列，P1 整册重放，12-21）。

## [0.8.56] - 2026-12-21

> 发版说明（GM2）：PATCH。run-one --detach／run-one-wait（派单脱离前台时限）；并入 dev 上别线已合片段。
- PATCH（12-21，GM2）：`guji job run-one <单号> --detach` 脱离前台后台运行（新会话组、输出进 `~/.guji-jobs/run-one-<单号>.log`，不受会话前台命令时限影响）；新增 `guji job run-one-wait <单号> [--minutes 6]` 守到结束或到时：退出码 10＝还在跑（再调一次）、0＝单成功、1＝没成功、3＝没领到、11＝没找到这次 run-one。派单消息只需这两条固定命令（EXE1 12-21：会话前台命令 400 秒时限会杀掉长命令）。

## [0.8.55] - 2026-12-21

> 发版说明（GM2）：PATCH。run-one 领不到时打印具体原因；书仓 fetch 落后重取；cands_attach 走 _cv 门面；并入 dev 上 CV2/CV3/GM4 等已合片段。
- PATCH（12-21，GM2）：bench 拉库标记（.pulling-*）老过 45 分钟（`GUJI_BENCH_PULL_MARK_STALE_MIN`）就当死标记清，不管 pid 还在不在：会话失联后留下的孤儿进程让同机后来的单被「正被另一个 bench 进程拉取」拦下（12-21 #30139）。
`guji config lint` 新增 L5：`period_prior` 开着且 `period_prior_tol_kinds` 含 body 时，读本机主包 `cut_gate` 找页级周期估值偏离先验超 10% 的页，要求都在册 yaml `page_kinds.juanshou` 点名（否则整册重放会把卷末考證页／职名标题页周期拉回先验，列首多出 blank 槽、槽号整体后移一位；后汉书 20 册 P1 试点，12-21）。没取主包记「没扫」，不当零命中。
- PATCH（12-21，CV2，只改测试）：`tests/from_cv/test_code_deps_coverage.py` 改成薄壳，检查与登记表搬回 cv `tests/guards/test_code_deps_coverage.py`＋`code_deps_registry.py`（cv 482c1d97），这里读 cv 检出里那份再跑；配旧 cv（没有该文件）时跳过。新登记写 cv 那份，不再改 manager。
- PATCH（12-21，CV2，GM4 提）：新增 `guji decision exclusions <ws> [--apply] [--add] [--by-key]`（`ops/exclusion_reconcile.py`）：排除名单与人裁**状态式对账**，同一格以最新的人裁为准——较新的字裁（level=human 或被 editor 确认的读者票，单个汉字）撤掉较早的 figure／unrec／not_a_char／damaged 排除行（挪进 `crop_exclusions_retired.jsonl`，`retired_by=reconcile:latest_human`），较新的 figure 压过较早的字裁（名单行保留）；AI／模型事件、`actor=model`、非白名单 `anon:` 不参与；按 u 匹配（来源事件无 u 只能按格号的只列待核，`--by-key` 才撤）；缺省只演练。起因：12-12 后单字人裁走 `text_decision`、字裁不再触发 `crop_exclude` 的 lift，史記 04:10:2:18a／19a、40:97:5:2b 字裁（垣垣迅）压不过 11-16/17 的 figure，导出 □＋unk、换包报人裁账不平。不改 `crop_exclude`、不动任何事件（+11 测试）。
- PATCH（12-21，CV2，协调者定）：`guji db sync` 结束时只演练一遍上述对账，发现「更新的人裁字被旧图片格排除压着」就打一行提醒（含要跑的命令）并记进返回的 `exclusion_reconcile`，**不自动改名单**（改名单会让整个工作区 seed_admit 过期，由书线定何时撤）；读库失败静默跳过。
- `guji decision exclusions`：排除行的来源事件不在决定表里（网页读者票转成的 `evt_H-web-…`）时，改用同一格号、同一天的不是字类决定（读者 unrec 票）当来源去比时间；结果标 `src_fallback`。全唐文 001:80:6:3 因此可撤，其余没有更新人裁的仍保留。
- PATCH（12-21，CV3）：填空模型没加载的告警区分原因：没装 transformers／权重分片 `models/ctx_siku_v1/model.safetensors.part*` 不在（→ `guji model fetch`；缺它会退回官方 .bin，新 torch 读不了）／两者都在仍失败。不要改 weights_only=False。
- PATCH（12-21，GM2）：①`review/cands_attach.py` 改走 `_cv` 门面（`cv_root_dir`），去掉代码串里的 cv 内部 import（修 test_cv_surface 两条守卫，CV0 提）；②`book_repo.ensure`：fetch 成功但 origin/main 仍落后远端（12-21 cc-B-53 #30146 偶发）时隔几秒重取，最多 3 轮，3 轮都落后才报 stale。
- PATCH（12-21，GM2）：`jobs run-one` 领不到时（退出码 3）逐条打印没过的条件——状态不是 queued、依赖没成功、同册互斥（列出在跑的单号）、manager 版本不符——并写进该单事件（stage=dispatch），派单服务据此换机或跳过；查不到原因也照退出 3。
- PATCH（12-21，GM4）：`swap book-text` 的 `u_handoff`：book-text 已登记的 `u_retired` 记录与新包写法不同时以旧记录为准（作废记录只增不改）。原因：全唐文 118 册新包把 u7818 写成 into 7817，book-text 里是 gone，换包被 u 连续性检查拦下。

## [0.8.54] - 2026-12-21

> 发版说明（GM2）：PATCH。`guji job reap`（派单模式下收回过期领单）；code_deps 测试登记同步（cv v0.12.5 已发，border_detect→ink_center 登 NOT_IN_FP）。
- PATCH（12-21，GM2）：新增 `guji job reap`：收回租约过期的领单（失联的单回队列、worker 置 stopped）。派单模式下机器不再自领，没有人顺带做收回，由派单服务定时调用（要任务库写令牌）。
- PATCH（12-21，GM2）：`test_code_deps_coverage`：cv v0.12.5 已发（带 `utils.ref_script`），删掉 PENDING_CV 里 `align_ref→ref_script` 的登记，回到普通 NOT_IN_FP。

## [0.8.52] - 2026-12-21

> 发版说明（GM2）：PATCH。派单试单：优先级 ≥1000 只接派单。
- PATCH（12-21，GM2）：优先级 ≥1000 的单＝只接派单：自领（`job work`）领不到，指定单号（`jobs run-one`／`job work --id`）才领；派单试单用（交单加 `--priority 1000`）。

## [0.8.51] - 2026-12-21

> 发版说明（GM2）：PATCH。派单模式机器可排空而照接派单。
- PATCH（12-21，GM2）：派单模式的机器可「排空」（`machine` 表 enabled=0）＝不自领，只接派来的单：`claim` 对指定单号（`jobs run-one`／`job work --id`）不再因排空返回空，自领仍不领。

## [0.8.50] - 2026-12-21

> 发版说明（GM2）：PATCH。worker.session 改写云端会话号（派单要用）；顺带收 dev 上别线已合的片段（CV3 推库闸与候选、CV4 seg gate --allow／旧包无格、GM4 fmt-land／main-audit、WYG 3a 组）；code_deps 测试已登记，v0.8.48／49 带的红测随之消失。
- PATCH（12-21，CV3）：叠格卡（`.1/.2`，康熙字典字头圈）的候选：`guji pending cands` 把 `doc.stack.ring_char`（cv 圈内读字）作为一个候选并入（`by=ring_read@stack`，`src.ring=1`）；叠格没有独立字块图，3c 按图比对做不了。推库 cands 闸对「叠格且圈内没读出字」的卡不拦。
- PATCH（12-21，GM2）：AI 判「不是字／破损／图形」不再当人裁——`feedback/consumers.py` 的 crop_exclude、glyphdb_admit 撤票、gold_add 一律只认非 AI 票。
- PATCH（12-21，CV3）：手挂／复审待审卡也带候选字 cands/1。①`guji pending add` 新开卡后自动现算并并入 cands（前置条件 CNN 权重＋全字表向量包缺了、或算出错只告警不拦；`--no-cands` 关）。②`land` 的手加格补候选：开着且缺 cands（原只看缺 alt）的手加／复审格也并进 extra，由 `ensure_cands` 现算。起因：12-21 查中心库 open 待审 15,746 格，493 格无 cands，其中 recheck 卡 256 格（只补了 alt）。
- PATCH（12-21，CV3）：推库闸——新开的待审卡必须带候选字 cands/1。`db push`／`db sync` 里，这次新开（条目第一行是本次新增）、最后一版 open、`doc.cands.list` 为空的条目整批拒推（`datastore/pending_cands_gate.py`，同 `pending_u_gate` 位置；老条目追加新版本不翻旧账；`--dry-run` 只报 `ImportReport.pending_no_cands`）。补法：`guji cache pull-rare-index`＋`guji pending cands <册> -w <工作区>`；应急放行 `GUJI_ALLOW_PENDING_NO_CANDS=1`。tests/conftest.py 缺省放行（既有夹具不带 cands）。
- PATCH（12-21，CV4，全上古文 SGW 011:110:1）：`guji seg gate --allow 放行.tsv`——**看图放行**回退列。清单与 `seg premain --allow` 是同一份（`册<TAB>页<TAB>列[<TAB>原因]`），闸只认册、页、列都写死的行（页或列写 `*` 的行忽略并在 gate.json `allow_wildcard_ignored` 计数）：回退列在清单里就不算回退，gate.md 单列「看图放行」（带原因），gate.json 记 `n_allowed`／`allowed`，切分未定.tsv 该列「回退」标「看图放行」（仍在表里，不当作已修好）；页级错不受清单影响。`round-check --allow`／任务库 `--rc-allow` 的同一份清单现在也传给闸，不用多交一个文件。不给清单行为不变。此前闸没有任何放行记法（台账只登记、不影响挡不挡）。
- PATCH（12-21，CV4，同上，用户要「每个修复对所有书生效」）：`seg gate` 新包冒出来的结构列，若旧包**同页查过**（`格几何.tsv` 有该页记录）而**这一列旧包一格也没有**（整列丢了、新包切出来了），不再算回退，单列「旧包无格」（gate.md 一节、gate.json `n_base_empty`／`base_empty`，切分未定.tsv 回退栏标「旧包无格」，仍在表里）。所有书统一生效，不用清单。没有 `格几何.tsv`、或旧包这页整页无记录时照旧算回退。统计：任务库 1034 张收轮检查单（后汉书／汉书／三国志／全上古文，12-15 起）里这类回退只有 2 列（全上古文 010:96:13、011:110:1），其余三书 0。
- PATCH（12-21，GM2）：执行方写进 worker.session 的会话号改取云端会话号：`GUJI_SESSION_ID`，其次 `CLAUDE_CODE_REMOTE_SESSION_ID`（`cse_…` 换成 `session_…`），都没有才退到本地 UUID（Ops 派单 `--cloud` 只认 `session_…`；v0.8.49 写的是本地 UUID，发不了消息）。
- MINOR（12-20，GM4）：网站判字卡「字外的框」（票带 `fmt`：圈／八角书名框／方框／其他／无，独立于 choice）落进 book-text 标注层。新增 `guji fmt-land <书ID> [--apply]`（按 u 找格、人＞cv、选「无」撤 cv 误检、叠格圈框整组、text 随 char 现字重算、过 book-text F-OV-21 后只提交标注文件推 dev，不升 text_version）；`guji land-web --apply` 落完字顺带跑一次。新增 `output/annotation_merge.py`；`annotation_export.build` 加 `old_doc`／`decisions`，重导时 `source=human:*` 的条目带回、压过重叠的 cv 条目，`guji_format_export` 读输出目录里已有的标注层。**指纹变更：无**。
- MINOR（12-21，GM4）：根治「现行 main 包没落进 book-text」（SJ 史記 30 册 12-20 事故）。①新 `guji swap main-audit -w .. --book-text .. --books 01-42`：只读逐页比 book-text cord 的页产物 sha 与 ★main 包（列不一致册／页／格数，写 `reports/_main_audit.tsv`）；`--fix-text` 对不一致的 0.x 册自动 `land --text` 出导出＋`swap book-text --push`，1.x 只报。②标 main 后钩子（`online_lists.follow_main`）land 对账后自动做同一件事（`GUJI_AUTO_SWAP_TEXT=0` 关）；换不了的写 `reports/<册>/_land/text_gap.json`、打 ⚠、退出码 5。条目已对到 main 也照核 book-text。③`land-web`：票的 u 已在身份账退役、或切分档票所见格号≠book-text 现行格号（旧包的单）不落，转人审。④`swap book-text` 守卫：被删的受保护旧格若字落在相邻旧格改号来的新格上（重切挪框）人裁跟字走不停；after 标点跟字落到新增格（锚不变、u 刷成新增格）。
- PATCH（12-21，GM4）：`swap book-text` 标点跟字再加两条（挪框后断段）：被删格的 after 断段，若同页同列有同字的新增格（朱楓林集册1 9:6:14b 書→新 9:6:6b）或同列前一活格（25:2:6→新 25:2:1）则跟过去；`main-audit --fix-text`／标 main 钩子的出处缺省 `GUJI-637`（可用 `GUJI_PROVENANCE` 改）。
- feedback/majority：GROUPS 增 18 个异义字对（曰目、富當、水氷、閣閤、束東、畏長、夫失、全金、交父、穀縠、與興、泰秦、綱網、志忘、奏秦、因困、徒徙、大犬），12-21 后汉书线三书 3a 扫描里新见，各线自判不同字义（用户 12-19 定新增形近字组不用问）；异体对隷𨽻、専專、第苐不收。
- PATCH（12-21，CV3）：`guji pending cands` 起跑前先查前置条件，缺什么（CNN 权重／torch／字体／全字表向量包、cv 版本无对应包）和怎么修直接报，不再等到 3c 抛笼统 RuntimeError；取不到字块图的格列出格号并提示 remap／source pull（cv 同日 9b689cd 让前置检查认 emb_pack）。
- PATCH（12-21，CV3）：现算候选字时 4b 填空模型没加载（缺 transformers）会大声告警，说明这批 cands 只有图像序（by 带 noctx）。

## [0.8.49] - 2026-12-21

> 发版说明（GM2）：PATCH。派单用 `jobs run-one`；仅此一项（dev 上别线的 MINOR 等片段不在本版）。
- PATCH（12-21，GM2）：`guji job run-one <单号> [--token 码]`：派单用，前台只认领并跑指定一单，跑完写回退出；领不到（已被占／已结束／版本不符／本机自检不过）退出码 3，不空等。每约 9 分钟打一行进度（`GUJI_RUNONE_TICK_S` 可调）。领到后写事件「派单确认 token=…」与 worker.note，供中转站确认；会话号取环境变量 `GUJI_SESSION_ID`（缺省仍用 `CLAUDE_CODE_SESSION_ID`）写入 worker.session。自领模式（`job work`）不变。

## [0.8.48] - 2026-12-21

> 发版说明（GM2）：PATCH。Admin 急件：progress-sync 改读 pending_live＋pending_vol_at（无表退回视图），备份与分支复制跳过 pending_vol_at。
- PATCH（12-21，Admin，待审条目表瘦身）：`guji progress-sync`（`progress_sync.load`）每册待审数与最后变更时间改读中心库小表 `pending_live`＋`pending_vol_at`（新 `progress_sync.vol_pending`；没有这两张表的旧库退回视图 `pending_current`，12-20 每次约 45 万行读）；`schema_d1.sql` 同步 `pending_vol_at` 与触发器；整库备份与实验分支复制也跳过 `pending_vol_at`（WITHOUT ROWID）。**中心库迁移 2026-12-21-pending-vol-at.sql 要等本版发出后再执行。** 测试 `tests/test_progress_sync_vol_pending.py`。**指纹变更：无**。

## [0.8.47] - 2026-12-21

> 发版说明（GM2）：PATCH。reaper 收回过期领单时置 worker stopped；并带上 dev 上已合的 GM4、WYG 片段。
- PATCH（12-21，GM2，SCADA）：reaper 收回过期领单时（`store_d1._reap_stmts`），把挂着该单、还显示 busy 的 worker 行置 stopped 并清 job_id；顺带清「无进行中领单、24 小时没报到」的僵尸行（SCADA 12-21 手工清了 63 行）。执行方再报到时 worker_seen 会改回 idle/busy，不会误杀活机。
- MINOR（12-21，GM4，SCADA 巡检）：`guji-manager progress-sync` 补看板人审率的分母分子——①顶层列 `cells_total`（全册格数）、`human_judged`（现文里人裁过的格数）按 ★main 包统计补写，`stage` 空着时补（有 frozen_version 记 released，其余有 main 包记 pipeline，rough／fine 不覆盖）；标 main（`_promote_from_packs`）和包口径转写时也一并写。②局部页包重数：★main 包里 `seed_admit/`、`char_decide/` 并存（老册局部重跑几页）时，旧版 cv.pack.cells 只数了其中一个目录（史記 03／04／15／22／32／33／38 偏小）→ 自动下包（只解这两步）按并页整册口径重数；新 `--recount --book <书>` 整书强制重数。③`pack_stats.human_ruled_keys` 改读 `text_decision`（12-16 confirm 已切表，读事件日志是空，存包时人裁格全被算成待审）；cv.packs 条目多记 `judged`、`pages`。
- MINOR（12-20，WYG 复盘 P0-H，用户「P0、P1 都要开，修复永久生效」）：新命令 `guji config lint [<册>…]`（公共命令，只读）逐册查配置**静默无效／冗余**——L1 页开关行已进 `corpus/page_switches.jsonl` 而册配置没写 `page_switches:`（开关一行没生效）、L2 页型缺配套参数（`page_kinds.roster_cols` 缺 `params.row_segment.roster_em`；写了 `period_prior` 缺 `params.column_geometry.period_prior_tol_kinds`）、L3 与下层同值的键（册／基础层抄了组层的值，组升版时旧值压回新值）、L4 册 `cv_version` 低于组配置里写的「要 cv≥X」；L3b（册／基础层压了组层不同值，仅信息）。**每条规则每册都出一行：零命中／命中 n／没扫（写原因，如组副本没拉、没读到页开关表）／不适用**；同样内容的命中合并成「册 01–53」一条；`--rules L1,L4`、`--out 另存 JSON`；退出 1＝有错误级命中、2＝一册都没读到。新命令 `guji start new-book check [<册>…] [--group-min wenyuange@24] [--cv-min 0.11.28]`：开书／首跑清单——组配置已钉且 ≥最低版本、cv_version ≥最低、有参校本时 `params.align_ref.page_pins` 已声明且文件在、借库已定（`groups.glyph` ＋ `glyph_pin`／`glyph_lib.borrow`）、page_switches 声明、config lint 无错误；有未通过项退出 1（skip 不算）。实现在 `guji_manager/config_lint.py`（纯函数，入参是 cv `book_config.layers` 的低→高层列表）与 `cli_config_lint.py`；`_cv` 登记 `group_config_path`。不改任何产物指纹。
- PATCH（12-21，WYG 汉书02线 P0-C）：`seg premain` 的 SHORT 判据加「扁块不报」——字块宽／高 ≥ 2.0（一横的字「一」「二」，字身本来就矮）不报。汉书 01–53 册实扫 54 条 SHORT 命中，49 条是这类（宽高比 2.7–3.8、块高 0.3–0.5×中位），真 SHORT（32:131:2、32:181:5、52:127:8、53:6:3）宽高比 1.0–1.3，照报。此后「一」字行线格不再进放行单。指纹不变（只动 manager 命令）。
- MINOR（12-21，WYG 后汉书线 P0-E）：少见字／形近字出页工具链按 12-20 复盘补齐，**不动 cv 产物指纹**。
  ① `review-pages build char_card|char_grid` 默认排除 cut-gate≥0.5 的格（P-SEG／P-MISS；读工作区 `seg-hardgate/cq/<册>.tsv`，即 cv `cellq_scan.py --min 0.3` 的输出；manual 非空的人钉格不排除；缺扫描文件的册大声提示、不静默放过；`--no-cq-exclude`／`--cq-min`），新模块 `review_pages/cq_exclude.py`。
  ② char_card 模板 1.6.11：每按一次「下一页／完成」写页完成文档 `fin_<册>_p<页>`；难认字页（next_ok）未点格数在统计行提示「按页底完成才记对」；新命令 `review-pages char pull-card <db 导出> --cards X.cards.json --book 45 --out result.json`，把 c_／k_／fin_ 文档合成 ingest 吃的 result.json，**没按「完成」的页单列 unfinished_pages，不当全对**（12-20 汉书少见字第 4 页读回为空的根因：没点任何格直接走人、也没按完成）。
  ③ 新命令 `review-pages rare-merge`（多本书 pending-stats cells.tsv → 全套少见字合并表＋页池，≥5 格的字归「库问题」不上页）与 `rare-items`（页池 → cell_shrink 紧框裁图 pad 0、排除 cut-gate 高分格、每页 ≤80 格的 items_pN.jsonl，跨书的字先出），原 ai-team merge_rare.py 与书线各自的外扩裁图脚本不再用。
  ④ `seg_hardgate` 增检测函数口径证据（`guji pipeline seg hardgate <册> --record-detectors --pack … --cq-scanned N --detector 名=扫了/命中/已处置 --look-note …`）：用户 12-18「不随机抽，用检测函数筛可疑列」；要求 cut-gate 全册扫描文件真在 `seg-hardgate/cq/<册>.tsv`、各检测函数写明 scanned／hits／handled、open_hits=0；旧 col_exact／pinned_exact 口径仍可用。
- MINOR（12-20，WYG 复盘 P0-G，用户「P0、P1 都要开，修复永久生效」）：新命令 `guji pipeline seg audit <册…> [--products 根] [--images 根] [--scanners …] [--allow 放行.tsv] [--cells-tsv pending-stats 的 cells.tsv] [--strict]`——首跑出包后、`promote --main` 前的出口自检：把三书书仓里的扫描器统一接进 manager（`guji_manager/seg_audit.py`）：列首尾截字 tail_overrun（框外连续墨 e≥0.18 格高打旗 P1、≥0.4 要修 P0）、all_cut 疑切开/疑并格、wide_col（>1.6×中位列宽，P0）、seam（拼缝双横线）、T3 夹注/大字交界 R1、premain（TALL/FEWER/INK_BLANK/SHORT，P0）、cut-gate≥0.8（cv scripts/cellq_scan.py；≥0.99 P0）。出 `report.md`／`hits.tsv`／`summary.json`／叠框图（W−x，P0 优先）；有 P0 报「不建议标 main」（不硬拦，`--strict` 才退出 3）；**零命中与没扫分开写**（缺原图、缺 cv 脚本、torch 权重缺都记「没扫」，一页没读到退出 2）；无列的非正文页不扫。`guji pending-stats --cq-dir <目录>`：cells.tsv 加 `cq` 列（该格 cut-gate 最大分），报告加「切分类占比」＝P-SEG（原因 seg_*）＋P-MISS（cut-gate≥0.5 且原因非 seg_*）、「全册已跑」覆盖行（没有 cellq 结果的册点名，不当 0）。不改任何产物指纹。
- MINOR（12-21，WYG P1 对照指标，规划线通知）：`seg audit` 加 `--common3`（另跑 seg check）／`--common3-from <列清单.tsv>`：报告与 summary.json 出「共性病三项」列数——字块过高（CTALL）、格高离群（TALL／SHORT）、对位串错（ALIGN；整页／无逐列参校的提示另列），分册＋合计，P1 前后各量一次对照。不改产物指纹。

## [0.8.45] - 2026-12-21

> 发版说明（GM2）：PATCH。guji bench merge 合并页段 bench 单（脉经 cut-2d）；jobs --cv 认短提交。
- PATCH（12-21，GM2）：`guji bench merge <单号> <单号>… [--publish [--baseline]] [--out 目录]`：页段分开跑的 bench 单（如脉经 cut-2d `--arg pages=…`）取各段 result 与逐条明细，调 cv 的 `cut.merge_results` 合成一条整册结果并可发布（标基线仍只收正式版 cv）。要 cv 5884d81b 起。
- PATCH（12-21，GM2）：`guji_jobs submit --cv` 认短提交——本机没有 cv 仓（云端会话）时用 GitHub API 展开成 40 位（带环境里的 GH_TOKEN／GITHUB_TOKEN）；仍查不到才报找不到。

## [0.8.44] - 2026-12-21

> 发版说明（GM2）：PATCH。uid verify 加页末行时间自检。
- PATCH（12-21，GM2）：`guji uid verify` 加「页末行 ts 不得早于同页其他行」自检（旧行被合并追加到账文件尾会让现行错取旧切分，MBJ 册1 p113 事故）。

## [0.8.43] - 2026-12-21

> 发版说明（GM2）：PATCH。心跳可选列定时重查（补列后能自己写上）；char ingest AI 级「不对」出 not_a_char 事件。
- PATCH（12-21，GM2，CV2/CV4）：`review-pages char ingest --level ai` 对点了「不对」的格不再静默剔除，各出一条 confirm＋payload.v=not_a_char（actor=model、level=ai、channel=llm、shape＝被否的字，带格框）；放行闸读到 level=ai 的 not_a_char 退回待审归 CV4。human 级行为不变。
- PATCH（12-21，GM2）：machine 心跳的可选列（ml_deps／sklearn_ver）缓存「没有列」时隔 120 秒重查：12-20 生产补列后，已在跑的执行方进程一直缓存「无列」，心跳没写这两项。

- PATCH（12-20，GM2，Ops/SGW 建议）：执行机领单前清盘更积极：`GUJI_JOBS_SWEEP_GB` 缺省 8→10（盘余低于它先清各册 cache／products／data_full、长期不用的书仓检出、bench-cache 等）；14 天口径清完仍不够时，再清 2 天没用且无未推内容的别的书仓检出（`GUJI_JOBS_REPO_STALE_DAYS_TIGHT`，下次用到再浅克隆）。cc-C 机跑 roundcheck 时盘余掉到 5.8–6.8G，逼近 5G 门槛。**指纹变更：无**。
- PATCH（12-20，GM2，SGW）：`guji round-check --collect` 同一册有多张 roundcheck 单（`--pages` 分段交）时，汇总.tsv 每册追加一行「合并」：数值列（回退列、新页级错、人裁掉格、待审、正文待审等）求和，结论＝所有段都成功且都「通过」才「通过」。分段页范围别交叠。**指纹变更：无**。

## [0.8.40] - 2026-12-20

> 发版说明（GM2）：PATCH。cv_guard_auto 去掉脚本里写死的个人 git 邮箱；无 --dataset 时下限行落状态目录。
- PATCH（12-20，GM2）：cv_guard_auto 没给 --dataset（GitHub Actions 推不了 dataset 仓，cv-guard-auto.yml 目前也只手动触发）时，升基线的主指标下限行写到状态目录 `primary-guards/guards/primary.yaml`，由 GM2 搬进 dataset；去掉脚本里写死的个人 git 邮箱。

## [0.8.39] - 2026-12-20

> 发版说明（GM2）：PATCH。护栏总表标「未对照」；升基线写主指标下限行 guards/primary.yaml。
- PATCH（12-20，GM2，CV2 回复③）：发版护栏总表对「主指标有方向（cv primary.dir）却没带 --against」的单标「未对照」（判定 JSON 加 no_against，autoguard.verdict 出 unchecked，cv_guard_auto 总表与通知列出），不当作过；护栏单目前不带 --against，所以都会标，等补对照跑法。
- PATCH（12-20，GM2，CV2 回复②）：`cv_guard_auto tick --dataset <dataset 检出>`：自动升基线后，把升成功单里 primary.dir=min 的主指标写进 dataset `guards/primary.yaml`（{bench, ws, metric, dir:min, baseline, margin 0.05（cut-2d 0.02）, since}，同 bench+ws+metric 一行覆盖）并 commit 推；`promote-out` 的 promoted 项带 primary{name,value,dir}。「未对照」判法＝primary.dir 有值且 against 为空。
- PATCH（12-20，GM2，SGW 问）：新增 `guji seg unpin <册:页:列>…`：停用整列钉（manual-cells 条目 status active→retired，history 记 retired＋理由，cv 只采信 active）；缺省只列，`--write --why "…"` 才写，写后 `guji db pull --force` → `guji db sync` 推库。用于列窗纠偏（vline_overrides）后旧钉抛 ManualPinOffWindow。**指纹变更：无**。

## [0.8.38] - 2026-12-20

> 发版说明（GM2）：PATCH。SCADA 12-20 复盘：交单预检（已出 v0.1 拦旧 cv、同层双写收尾步、超 120 页提示）、心跳 ml_deps／sklearn_ver、禁脚本／AI 写 source=human、定期基准纳入四本书。
- PATCH（12-20，GM2，SCADA 复盘）：①执行机心跳可选字段 `ml_deps`（torch／paddleocr 等版本）、`sklearn_ver`（machine 表加两列，`init` 补列，补之前心跳照常、只是不写这两项；`guji job machine show` 可看）；②`job submit` 交单预检加三条：已出 v0.1（进度表 stage≥rough）的册拦 cv<0.11（`--waive-old-cv` 豁免）、同层同写 char_decide 与 seed_admit 拦、整册 rerun／roundcheck 超约 120 页提示按 `--pages` 拆；③`decisions_client` 脚本／AI 写 text_decision 禁填 `source=human`（带 `level=human` 的人裁代落除外）。
- PATCH（12-20，GM2，SCADA）：`scripts/periodic_bench.py` 纳入零基准活跃书 98y4ks162q（取册 01）、988mhdsvsz、988g2xjmdl、988g7bsxsc。只改脚本。

## [0.8.37] - 2026-12-20

> 发版说明（GM2）：PATCH。待审条目表 pending_live：整库备份与分支复制跳过该派生表（修每周备份读它报错中断）；land-web 手改守卫；progress-sync 写令牌。
- PATCH（12-20，Admin，待审条目表瘦身第 1 步）：中心库 12-20 起有 `pending_live`（每个开着的条目一行，pending_items 上触发器维护，guji-workspace-data d1/migrations/2026-12-20-pending-live.sql）。读开着条目的 `pending_stats.load_items`、`cli_parity.db_open_counts`、`recompute/triggers.glyph_hits` 改读它（新 `review.pending_items.live_table(conn)`，旧库没有这张表时退回视图 `pending_current`）；`schema_d1.sql` 同步建表与触发器。整库备份 `datastore backup` 与实验分支复制 `branchcopy` 跳过 `pending_live`（WITHOUT ROWID，按 rowid 分页会失败；恢复写回 pending_items 时触发器自动重建）。**指纹变更：无**。
- PATCH（12-20，GM4）：`guji land-web` 加手改守卫 `manual_edit_since`：旧网站票落字前查 book-text dev 在票之后有没有非自动提交把这格改成别的字，有就留给人、不回落（史記 30 册 2:7:10 被 12-05 旧票「第」覆盖 SJ 手改「十」）。
- PATCH（12-20，GM4）：`progress-sync --fix` 包口径补写不再把子进程的 GUJI_DATA_TOKEN 换成 GUJI_DATA_TOKEN_READ（云端同时设了 READ 时写看板全报 403「令牌 read 不能写分支 main」）。
- PATCH（12-20，CV0，中心库巡检）：看板 `progress.volume` 写入点（存包 `pack_stats.record`、标 main `online_lists.record_main`／`_promote_from_packs`）册号改按全书册号位数（`VolumeId.label`，史記 01–42），不再用 book-text 章号（曾为 001–042，同册两行并存）；新 `online_lists.board_ident`。`cv.packs`／`cv.pack` 的 `cells` 口径定为**全册格数**：局部页包（定字页数＜`_raw_index.json` 原图页数）不写看板。旧三位行由 SJ-batch 清理。
- PATCH（12-20，GM2，SCADA）：新增 `scripts/periodic_bench.py`：跨书定期基准自查（各书 cut-gate、cut-2d，有金标的加 decide-guards），最新 bench_runs 的 cv 比当前最新正式版落后一个 MINOR 以上或没有就交 bench 单（`--publish`，不标基线），同 bench 已排队/在跑不重交，`--max` 限每次张数。只加脚本，**指纹变更：无**。
- 文意多数票授权组增 `p:採棌` `p:闔闥` `p:删剛` `p:公分`（用户 12-20 PST：新增字组不用再问，按形近字处理；汉书01线）。

## [0.8.36] - 2026-12-20

> 发版说明（GM2）：PATCH。roundcheck 单把逐列清单与人裁掉格写回结果，job show --result 取回。
## [0.8.35] - 2026-12-20

> 发版说明（GM2）：PATCH。bench 开工前清本书旧中间文件（MJ 执行机磁盘满）；guard 不跑 context-guard。
## [0.8.34] - 2026-12-20

> 发版说明（GM2）：PATCH。看板册号按册号位数写、局部页包不写看板；补缺本第二意见；majority 新字组；cord 页内 frames 表；定期基准脚本等 dev 合入。
- PATCH（12-20，KX 康熙字典）：cord 框几何改成页内表：页 `frames:[{k,p}]`＋格 `fr` 写下标（原来每格重复整份几何，第4册 cord 从 3.1MB 涨到 4.9MB，会加重校对页冷取 522）。#2291 的 `fr` 对象写法作废（站上网页兼容读两种）。测试 `tests/from_cv/test_frame_geom_cord.py`。

- PATCH（12-20，KX 康熙字典）：`guji launch prepare`（`bt_add_chapter`）出章进 book-text 时，导出里有 `NNN.annotation.json`（圈、书名框）就一并拷入、条目写 `annotation_file`，没有就删旧文件；此前只拷 char/cord/norm/gaps，康熙第3、4册上站都没带标注层。测试 `tests/tools/test_chu_v01.py`。

## [0.8.33] - 2026-12-20

> 发版说明（GM2）：PATCH。空借库补建空 admissions.jsonl。
- PATCH（12-20，GM2）：空借库（被借库中心库无字形库文件）补建空 `admissions.jsonl`，scope=human 的借库不再报「没有 admissions.jsonl」（全上古文 roundcheck #29208／#29213）。

## [0.8.32] - 2026-12-20

> 发版说明（GM2）：PATCH。uid audit 不重交在跑单；取书仓前清陈旧 git 锁。
- PATCH（12-20，GM2，SCADA 巡检）：①`uid audit` 交单前先看同指纹 uidsync 单是否正排队／在跑，有就跳过，不再每台执行机自检各塞一条 duplicate 行（#29176–#29179 67 秒内重交）。②取书仓（`jobs/book_repo.fetch_main`）前清陈旧 `.git` 锁（shallow／index／HEAD／config／packed-refs .lock）：本仓没有 git 进程且锁老于 120 秒才删；fetch 报「.lock: File exists」时再清一次重试（cc-C-29 前漢書 shallow.lock 自 12-16 起 20 单失败）。**指纹变更：无**。
- PATCH（12-20，GM2，SGW/SCADA）：`job submit` 前置检查：目标册 R2 里没有 main 包（从没出过包）却给了 `--from`／`base: main` 时交单就拒，提示首跑从头跑（#28964–#28975 汉书 43–51、#29195/#29196 013/014 到执行机 prep 才 FileNotFoundError）。**指纹变更：无**。

## [0.8.31] - 2026-12-20

> 发版说明（GM2）：PATCH。借库字形库为空的工作区不再拦 prep。
- PATCH（12-20，GM2）：`borrow_stores` 被借库在中心库里没有字形库文件（如 siku-zongmu）时按空借库处理并警告，不再 MaterializeError 拦整单 prep（全上古文 003 #29184）；签名带 `@empty`。

## [0.8.30] - 2026-12-20

> 发版说明（汉书01线，WYG）：PATCH。带 char_card 1.6.10 `--next-ok`、majority 授权组 p:冇有／p:三二、uid.audit 文渊阁三书 uidsync cv 下限 0.11.29，以及 dev 上其余线的合入。

- PATCH（12-17，GM1，规划线汉书23 p5/p6/p7 错行）：页钉位 `page_pins.jsonl` 每行新增可选整数 `row_offset`（缺省 0，正负行；cv ≥ 本改动发版）：第 c 列对整理本「半叶头后第 c−1+offset 行」。`guji start page-edges` 认它（整理本半叶行区间整体挪 offset 行再比首末列）；`page-edges` 的「整行偏移:偏N行」里的 N 就是该填的 `row_offset`。**指纹变更：无**（只动 page-edges 只读检查）。
- PATCH（12-18，GM2）：collect 的 `db pull` 被本机未推的 `feedback/consumed`／`feedback/events` 台账挡住（上一趟半途断了留下的，脉经 12-18 连挂）时，先 `guji db sync` 把台账推上去（只追加台账自动合）再拉，不 `--force` 丢；sync 没成原样失败。
- PATCH（12-18，GM2，用户反馈 GUJI-793）：字形快审表（char_grid）里本机字体都没有的生僻字（如 𫑮 U+2B46E、𨚫 U+286AB、𧿶 U+27FF6）不再只显码位：出页时用 Jigmo／Jigmo2／Jigmo3（CC0，GUJI_FONT_DIR 或 cv 旁 fonts/，缺了先 `guji font fetch`）渲成小 PNG 内嵌，码位留作小字；CSS 字体栈补 SimSun-ExtB／MingLiU-ExtB／HanaMinB／Jigmo 兜底（`_common.css`、char_grid、review_grid 同步）。字体都没有的字仍显码位、红条只计这类。**指纹变更：无**。
- PATCH（12-18，GM2，接 CV0 删 cv scripts/zhengli 转发壳）：`swap.progress_script` 去掉回退 cv `scripts/zhengli/progress_report.py` 的一段，只认本仓 `tools/zhengli/`（执行机 manager 都是源码可编辑安装，已查）。**指纹变更：无**。
- PATCH（12-19，GM4，land-web）：匿名读者号（16 位十六进制）的票，与库里已有人裁不冲突（无人裁或同字）就走快道落字，按 sheldon 人裁（用户 12-19 定），source 留匿名号；与已有人裁不一致的不覆盖。**指纹变更：无**。
- PATCH（12-18，GM4，land-web）：`latest_votes` 不再让后到的匿名票盖住先到的成员／本人票（同条目有成员／本人票就取其中最新的）；脉经 2 册 5:2:7 的「祿」票因此一直没落。**指纹变更：无**。
- PATCH（12-18，KX）：修 dev 上 4 条原本就红的测试（tests/test_pending_stats_items.py::test_db_mode_requires_ws_and_text、tests/test_web_ballots.py 三条）：#1b6d266 殿本中心库工作区改名 siku-zongmu→96mid1ogzk 后代码已对（读票直接用书 ID、旧名折成新名），测试仍按旧名断言，改测试；pending-stats `--ws` 帮助文字同步。仅测试与帮助文字，**指纹变更：无**。
- PATCH（12-19，KX，叠格 land；**指纹变更：无**）落站待审单认叠格：`feedback/pending_cells.expand_stacks` 把 cv 的叠写大格（`in_frame.ring` 两字）一条待审拆成 `.1/.2` 各一条（同送审原因，带 `stack` 说明），字块图仍共用整格那张；`_CELL` 认 `.n` 后缀。此前 `guji land` 在有叠写圈的册上因整格号不在身份账里报 UidMissing。
- PATCH（12-18，KX，换参校本）：待审卡候选字 `cands/1` 接入补缺本读法：`review/causes.page_facts` 把 align_ref 的 `ref_hint`（page_fill: 3，与机器字不等的位）写成条目 doc 键 `refh`（只在没有整理本字 `refc` 时给，不进成因分类）；`cands_field.build_cands(hint=)` 把它插在第二位（不排第一，补缺本约四分之一与图不符），`src.ref_fill=1`。已开着条目要 `guji pending cands` 重算才出。**指纹变更：无**。
- PATCH（12-18，KX，叠格 char v0.8）：网站票的格号认叠格后缀 `.1`–`.9`（圈十五＝`27:7:5.1` 十、`27:7:5.2` 五）：`feedback/web_votes.A_RE`／`cell_order`（同格号下整格在前、叠格按 .1、.2 排）、`land_web.A_RE`（写事件 key 带 `.n`、slot 取整格号）、`u_web_backfill.A_RE`。每个叠格各有 u、各是一条票，落地仍按 u；没有叠格的票行为不变。**指纹变更：无**（只放宽票的格号校验）。
- PATCH（12-18，KX，叠格 char v0.8；**指纹变更：无**，manager 不影响产物指纹）叠格导出（配 guji-format#40 与 cv PR #2828）：cv 圈内读字（`frame_detect.ring_read`，缺省关）读出两字叠写的圈（圈十五）→ 导出 guji-page 时拆成 `…:5.1`／`…:5.2` 两个字（review=pending、flags `ring_read`，读数把握低再加 `ring_unsure`；人已给字的格不动），身份账入账也按 `.n` 拆格（旧整圈 u 由 match 的「拆」让一半继承），char v0.8／cord v0.4（带 `.n` 却没有身份账直接拒绝）。新增 `guji_manager/stacked.py`（三处共用）与 `output/annotation_export.py`：char-cord 带 u 时另写 `NNN.annotation.json`（圈 kind=circle、role=stroke_count／zeng；书名框 kind=shuming），text 取自已导出 char。没开圈内读字的册产物里没有 ring，行为不变。
- `feedback.majority` 授权组加 `p:冇有`（用户 12-19 PST 点名：冇、有按异形近字文意判；后汉书 22 格三路全判有）。
- `feedback.majority` 授权组加 `p:三二`（用户 12-19 PST 点名，汉书线）。
- `uid.audit` 文渊阁三书 uidsync 的 cv 下限 0.11.5 → 0.11.29（汉书书层 period_prior，v0.11.5 prep 报 BookConfigError，#29161）。

## [0.8.29] - 测试中

- PATCH（12-16，CV2，GM1-B／Agent 新唐书 12 补声明 table 页）：`seg check` 对 `page_kinds` 声明的非正文页（roster／table／cover），处置「公用清格」（只有 Lh／Lv／FOR 等装饰旗：表线、职名页格线落进格框）的列也改「非正文页（不处理）」，不再逐列标；原先只改结构类／看图类。**指纹变更：无**（只动 seg check 报告）。

- PATCH（12-17，CV0，三国志线交 cv v0.11.26 被交单预检拒「不含 wenyuange 组切分修复 4cb9af5/db0a0ff/9fd4508a」，其实三个都是 v0.11.26 的祖先）：`jobs/submit_gate.ensure_commit` 本机 cv 仓没有目标提交时，全量克隆改为连祖先一起取（原来 `--depth 1` 会把整个仓标成浅克隆，merge-base 在目标提交处断掉，修复都判「不含」，或只提示没核）；`_is_ancestor` 遇浅克隆先 `fetch --unshallow` 补全历史再判。新增测试 `test_seg_fix_target_fetched_with_history`。
- PATCH（12-17，CV4，QTW 全唐文 063 预检报「glyph_match.stages.pair.model 找不到 config/groups/pair_clf.json」）：`jobs/submit_gate` 的 `refs_check` 只扫配置里写出来的路径，看不到 cv 代码缺省引用的文件；中心库这部书／组里 `config/`、`models/` 下已有的文件（`CentralView.config_paths`）现在都登记进「已核到」，探针报「找不到」时降为提示（执行机会取回），不再拒单。用真中心库＋cv v0.11.20 跑 063 验证：problems 为空。测试 `test_config_paths_lists_central_config_and_models`。
- PATCH（12-17，CV4，QTW 全唐文 063 job 预检报「char_decide: 与 seed_admit: 同时写了」）：`jobs/submit_gate` 的参数探针（PROBE）合层时每层先用目标 cv 的 `fold_admit_params` 把收尾步新旧键并成 `char_decide` 再叠（同 cv 自己合层 `book_config._fold_admit_layer`），原先基础配置写 `seed_admit`、册层写 `char_decide` 会叠成同一层两个键、被误拒。老 cv 没有这个函数就不折叠；同一层自己两个键都写仍报错。已用真 cv v0.11.20 工作树复现并验证。测试 `tests/test_submit_gate.py::test_probe_folds_admit_keys_per_layer`。
- PATCH（12-17，GM2）：字形身份账 `Ledger` 的 `current`／`cell_of`／`page`／`latest` 按账行记住结果（原来每次查都排序、合并整册的账）。起因：12-17 04:42 的 `lenient_events` 修好后 collect 的 draft 看得见 `decisions/` 的人裁（事件约 6 倍），`latest_human` 对每条事件查一次 `cell_of`，每次扫全册，殿本册 01 一趟 draft 约 3 分钟里 90 秒耗在这；殿本整趟收单（-j 1、--max-books 6）由 26 分钟变成超 55 分钟被 `collect_all.py` 的 3300 秒上限杀（09:16、10:16 两轮 TimeoutExpired）。本机同册干跑：修前 draft 178 秒，修后 101 秒。
- PATCH（12-17，GM2）：`guji seg check` 多出 `受影响页.jsonl`（页级开关表同格式：book／step=seg_check／pages／set／why）与报告里一行计数；检测器 `clip_geom`＝CLIP＋几何类旗（TALL／CTALL／SHORT／PITCH／HALF／JZW／JZN／JZFLAT／CUT／BLOCK）同列的页，按页报、排除点名跳过／卷首页／非正文页（GUJI-792，Agent 12-17）。
- PATCH（12-17，KX，用户令「康熙字典候选太差」；不碰产物指纹）：`guji pending cands`／`audit cands`／`land --audit-cands` 现算 cands/1 改按本书 3c 配置（`glyph_candidate.ocr_fuse`／`font_rerank*`／`topk`）：`ocr_fuse`＞0 时每格再过 3f 单字识别并进 3c 候选，融合分（余弦＋λ·ln 识别分）也带进 4b 重排，识别名次进 `src.glyph_ocr`，`by` 带 `ocr=…/λ`；缺省（书配置没写）行为不变。康熙字典第 3 册 395 个人裁格含 4b 现算：首位 64.5%→80.7%、前 10 89.4%→96.5%（取得到图的格；旧 3b 首位 66.8%）。

## [0.8.28] - 2026-12-17

> 发版说明（CV0）：PATCH，配 cv 不变；执行机冻结醒来续跑、`guji_jobs guard` 守护、缺 events 先问中心库、checkout 不怕本地改动；另带 GM2 promote 拦混版本包。
- PATCH（12-17，CV0，EXE2 报 cc-C 失联／空跑／prep 冲突）：
  - 失联续跑：整机冻结醒来时租约已过期、但单还在排队没人领走，本机按单号重新领回、换新领单号接着跑，不再从准备段从头来（`Job._try_resume`；`GUJI_JOBS_NO_RESUME=1` 关）。失联免计次数 5→10（`GUJI_JOBS_LOST_FREE`）。
  - 新命令 `guji_jobs guard [--minutes 9.5]`：本机没执行方就自动起（setsid、日志接 worker.log），前台守护、死了重起；用过 guard 的机器只在有人守着（`guard.stamp` 120 秒内）时领新单，免得领了就被冻结。`--ensure-only` 只起不守。删 `~/.guji-jobs/guard.stamp` 或 `GUJI_JOBS_REQUIRE_GUARD=0` 退回旧行为。
  - 本机没有 `feedback/events/` 时先问中心库这工作区有没有事件：有就补拉一次（`guji db pull`），还没有或问不到就环境类失败退回重排，不空跑；库里确实没有（12-12 起人裁在 decisions/）才照跑，提示改成如实说明。
  - `safe_checkout`：已跟踪文件有本地改动（上次切版本被打断留下的）挡住切换时，备份（原文件＋local-changes.diff）到 `~/.guji-jobs/checkout-bak/` 后还原再切；非书单切 cv 前也先清；checkout-bak 超 14 天自动删。
- PATCH（12-17，GM2）：`pack promote` 拦存包时记了代码混版本（`purity.code_mixed` 非空）的包，确要标加 `--why`（CV0 经 GUJI-792：文渊阁批 D 按页重放，新旧页并存的包不得落库）；图源不一致仍只记不拦；冻结基线内部调用放过。

## [0.8.27] - 2026-12-17

> 发版说明（GM4）：PATCH，无代码改动。v0.8.26 的 tag 误打在 v0.8.25 的合并提交上（打 tag 时取了过期的 origin/main），tag 不改不删，故发 v0.8.27 作为含「收单坏事件跳过保留 decisions/」修复的正确版本；v0.8.26 的内容以 main 上标题「发 v0.8.26」的合并提交（fae1411）为准，用 v0.8.27 即可。
## [0.8.26] - 2026-12-17

> 发版说明（GM4）：PATCH，配 cv 不变；收单坏事件跳过不再丢 decisions/ 人裁（collect 每趟重写网站票的根因）。
- PATCH（12-17，GM4）：收单「坏事件跳过」（`GUJI_EVENTS_SKIP_INVALID`，collect 默认开）改成只换 cv `EventLog._read_file`（读 events 文件）这一层，不再整个换掉 `EventLog.read`。原来换掉后 `read` 不并 `decisions/`（text_decision 的人裁），collect 的 cellvotes draft 看不见上一趟写的网站票，该册有新票时把所有开着条目的票当新票重写（脉經第2册 12-14 起 11 批 H-web-2、每批 18–20 格同字，不改文本）。本机复现：设该变量时可写 63、不设写 0，修后写 0。

## [0.8.25] - 2026-12-17

> 发版说明（GM4）：PATCH，配 cv 不变；cellvotes write 跨批去重（脉經 H-web-2 重复切坏票），collect 要用。
- PATCH（12-17，GM4）：`guji cellvotes write` 跨批去重：不改文本的票（seg_defect／破损等非 confirm）中心库已有同格同类同字的网站票就不再写。成因：collect 每趟批名带分钟，cv write_events 只在同批内认 request_id，脉經第2册 20 格切坏票 12-14 起每约 7 小时重写一批（221 行）。读不到中心库时不去重（宁可重写不漏写）。

## [0.8.24] - 2026-12-17

> 发版说明（CV4）：PATCH，配 cv v0.11.22；R05 放行闸先按书层码位折叠（殿本 删→刪），GM4 consumed 扫描补零册名。
- PATCH（12-17，CV4，CV3／ZM 殿本 删→刪）：R05 放行闸硬拦 `ref_simplified_hold` 加 `same`：库首位与 AI 字经书层 codepoints 同字时不拦（与 cv `ref_simplified_veto` 先按码位折叠一致）。
- PATCH（12-17，GM4）：`guji decision consumed-sweep` 的待落地行补零／别名写法的 book（'02' 对册名 '2'）一并取（原只查册名原样，补零册的待落行 sweep 看不见）；`consumed-audit` 增查「标了 superseded 但这格已没有更新人裁」的过时标记（`--reset` 撤回重判）。脉經 實×2（02:29:2:13a、04:36:11:4b）因此补标。

## [0.8.23] - 2026-12-17

> 发版说明（CV4）：PATCH，配 cv 不变；新待审原因 R05 ref_simplified（网站要读到），其余为各线 PATCH。
- `seg check`：只带 CLIP 一种结构旗的列，处置由「需钉子」降成「单旗CLIP·看图」（汉书35 人核 7/7 好，CV2 同意只降不删；CLIP＋任何几何类旗仍走需钉子）。缺省开，册配置 `seg_check.clip_only_look: false` 关。不改 cv 产物与待审标签。
- PATCH（12-16，CV2，GUJI-792 第 4 项）：`pending-stats` 的 seg_defect 残留口径加 `ref_replace`——成因 G（对齐改字层，整理本这位是 replace 段）的 seg_defect 格单列、从切分净工作量里扣（成因判据里几何类排在 G 前，走到 G 说明几何无问题；汉书 32:1:7 lane_witness3 框是对的）。只改统计口径，不动待审标签与产物。
- PATCH（12-17，CV4）：新待审原因 R05 `ref_simplified`（参校本简体字，priority 54，route human）：`pending_reason.py` 枚举、`pending_reasons.yaml`、`reasons.py` RULES＋detail（简体字/库首位）、文档 `ref_simplified/README.md`；`collect.release_gate` 开头加简繁硬拦（`charnorm.ref_simplified_hold`，与 cv `seed_admit.ref_simplified_veto` 同一份清单 `config/dicts/simplified_strong.txt`、同一判法）。网站待审卡原因标签表要加一行（Web）。
- PATCH（12-17，CV4，同上 R05）：待审格写 book-text 首选字时（`guji_char_cord.first_choice`／`apply_pending`）：参校本字是强简体字、库首位是它的繁体 → 取繁体不抄简体；`apply_pending` 现字是强简体字（参校本抄来）而首选字是它的繁体、且格不是人裁 → 改成繁体（计 `simp_fixed`，不受「held_current 文本不动」约束），脉经 2:29:2:13a／4:36:11:4b 的「实」这类落地靠它。库首位不是繁体的格仍保持参校字（待审，人看图）。
- PATCH（12-16，GM3）：专名 type 对齐 book-index 分类，官署改称 collective（集体，GUJI-793）：新增 tools/dianjiao/type_align.py；entity_lint 加 R3（type 与 target subtype 不一致）；doc/3-文意与知识/专名类型对照.md。
- PATCH（12-16，GM4）：专名 type 认 `collective`（集体；官署由 office 改此值，GUJI-793）：entity_extract 实体库匹配、siku_extract 候选清单、punct_autojudge 实体类型、entity_lint R2 注释；schema 见 guji-format fc6f47e。
- PATCH: feedback.majority 授权组加入 12-16 码位口径页判为异义的 26 个字对（Sheldon 点选，QTW 全唐文）

## [0.8.22] - 2026-12-16

> 发版说明（GM2）：PATCH，配 cv 不变；执行机 prep 人裁>0 而 events 目录缺时退回重排。
- PATCH（12-16，GM2，Ops #27278）：执行机 prep 报「人裁 N：按编号」（N>0）而 db-pull 后 `feedback/events` 目录不存在、`decisions/` 也没有时，不再「当空事件照跑」，改记环境类失败（env=True）退回重排；目录缺且人裁 0／未报才照旧放行。另在 run 开头记一行「人裁目录 db-pull 后」：events／decisions 文件数、准备段报的人裁条数（结果 data：events_dir、events_files、decisions_files、prep_human）。prep 复用时人裁数取自 prepped.json 的 human_n。

## [0.8.21] - 2026-12-16

> 发版说明（GM2）：PATCH，配 cv 不变；换包落 book-text 提交信息补出处（拒无出处落库），并带 QTW 码位页字段、seg_cause 整页大图。
- review-pages seg_cause 1.3.0：卡里的格带 `big: true` 时按整页大图显示（单列、宽至 900px），用于「整页要不要按页声明」这类页级一问（原来格图只有 72px 高，整页缩略图看不清）。
- PATCH（12-16，GM2）：换包落 book-text（`guji swap book-text`／`guji land --text-apply`）的提交信息「版本记录:」行补出处：新加 `--provenance GUJI-n|evt_…|op_…|r 号`（缺省取环境变量 GUJI_PROVENANCE，或说明里已有的标记），没带标记的版本记录行补 `| <出处>`；换包没有出处就拒落库（blocked）。collect／land-web 路径缺出处只告警。原因：提交标题「NNN：换包增删格…」的版本记录行缺出处，book-text check_cell_provenance 判缺，全唐文 38 章卡住每日合并。
- PATCH（12-16，QTW）：码位页 `codepoint` 加 items 字段 `ctx`（待审格上下文图）、`sem`（同义/异义标签）、`no_unify`（不给「统一作／合并到别的字」，默认只分开）；分开两项改名「分开·互认（同义）」「分开·不同字（异义）」。
- PATCH（12-16，QTW）：码位页 `codepoint` 加关系模式（items `mode: "rel"`）：每对只选 异义／异体·区分开／异体·暂归一到某字／混用字；`codepoint.apply` 返回里多 near、variant_split、mixed 三项。

## [0.8.20] - 2026-12-15

> 发版说明（GM2）：PATCH，配 cv 不变；执行机缓存超 8GB 清空＋心跳记资源事件；交单对版预检的切分修复版本下限可用 --waive-seg-fix 豁免。
- PATCH（12-16，GM2）：执行机开跑前缺省持久缓存 ~/.cache/guji-jobs-cache 超 8 GB（GUJI_JOBS_CACHE_CAP_GB，0 关）就清空冷启动；SGW 006/007/012 整册重跑反复失联（缓存只增不清 3.5→18 GB）。单上 --env GUJI_CACHE_DIR=… 可强制冷启动目录。
- PATCH（12-16，GM2）：执行机每 3 拍心跳记一条「资源」事件（盘剩余、MemAvailable、cgroup 内存用量／上限），失联后可在任务库读最后一次值（Ops 要；GUJI_JOBS_RES_EVERY 调频率）。
- PATCH（12-16，GM2）：交单对版预检的「切分修复版本下限」加豁免口：`guji job submit --waive-seg-fix`（或 GUJI_SEG_FIX_WAIVE=1）改为只提示，其余对版项照核。
- PATCH（12-16，GM2）：修切分修复版本下限误报：修复发版是 cherry-pick（哈希不同），v0.11.16 被报不含 db0a0ff；改为目标 cv 含 `SEG_MIN_TAG`（wenyuange：v0.11.15）即齐，不含才逐个按提交哈希核；本机浅克隆判不了只提示。

## [0.8.19] - 2026-12-15

> 发版说明（GM2）：PATCH，配 cv 不变；交单前对版预检加切分修复版本下限（文渊阁组，GUJI-793）。
- PATCH（12-16，GM2）：交单前对版预检（submit_gate）加切分修复版本下限：文渊阁组 steps 含 row_segment 的重跑单，目标 cv 不含 4cb9af5／db0a0ff／9fd4508a 即拒（--no-precheck 跳过）；guji job precheck --book-id 同口径。GUJI-793。

## [0.8.18] - 2026-12-15
- MINOR（12-15，Agent）：`guji seg check` 认册配置 `page_kinds`（roster／table／cover）：声明的非正文页上的结构类／看图类列改处置「非正文页（不处理）」（原处置留在列清单外字段，不进需看图和退出码）；报告新增「整页型嫌疑」节与 `整页型嫌疑.tsv`（同页 ≥3 列结构类处置，单列钉治不了，先查页型声明、整页版框、列网）。此前只有 `seg gate` 认 page_kinds。
- PATCH（12-15，Agent）：`SELFCHECK_BOOKS` 补登记文淵閣本其余写本册（漢書、後漢書、三國志、元史、遼史、新唐書、南史、金史、舊唐書、舊五代史），用史記口径（clip_edge_ink 0.2、不查带框，enabled 仍 False）。此前 seg check 对它们退回殿本口径：三国志13 的 32 页 FRAME 22→8、FRAME重 12→0、带框线·看图 25→9。只影响 seg check 与带框判据开关，不动产物指纹。
- PATCH（12-16，CV2，GUJI-792 第2项）：`guji pagekinds-detect` 新增 `spread` 类——页闸旗 `page_size_odd：双叶横拼` 的页（册中间出现的书名叶＋校官职名叶拼页，汉书 32 p120；每册 p1 同式早已声明 cover）建议写进 `page_kinds.cover`，高信心（物理尺寸判据）。此前这类页版心列数对不上、按几何切必碎，seg check 报需钉子、premain 报 INK_BLANK。已点名的页不重复建议。
- seg premain 加第 4 条 SHORT（GUJI-792 第6项，CV2）：row_segment 格高 ≤ 0.6×本列中位、cell_shrink 后字块长回 ≥ 1.5×格高（行线落在字里、字压进邻格）报命中；TALL 只看收缩后字块高查不到这类。读 `<册>/row_segment/pNNNN.json`，缺了就不查。汉书 32 全册 2 条（32:131:2、181:5），三国志 13 旧包 44 页 7 条。
- PATCH（12-16，GM4）：`guji uid anchor-fill --ai`：给 level=ai、带 u、无框无档的 confirm 补锚档（重切后 AI 钉按时间戳掉绑的补救，WYG 三國志 33 格）；写 level=ai 的 confirm 时补 `anchor.bbox`（`u_stamp.stamp_ai_bbox`，尽力而为不挡写入）。
- PATCH（12-16，QTW）：码位页 `codepoint` 加 items 字段 `ctx`（待审格上下文图）、`sem`（同义/异义标签）、`no_unify`（不给「统一作／合并到别的字」，默认只分开）；分开两项改名「分开·互认（同义）」「分开·不同字（异义）」。

## [0.8.17] - 2026-12-16
- MINOR（12-15，Agent）：新增 `guji seg reconcile <册> --check <seg check 目录> [--pending <待审 json>]`：待审切分类条目与 seg check 列清单按列对账，出盲区（待审标切分、seg check 没报）／放行漏（seg check 报结构、该列无待审）／别的原因压着三张表；只读。切分检测梯子 L2，见 guji-agent 特殊情况《切分问题检测》。
- PATCH（12-16，Sheldon 定）：取消任务库「连续失联退避」（`lost_backoff`）与云机重型分级（`heavy_tier_ok`）；领单不再看 machine.pool 轻重，所有在线机器都能领任何单（`machine_heavy` 恒真）。machine 表的 pool 字段保留但领单不用。
- PATCH：待审分类 V01 的 `NOT_VARIANT_PAIRS` 加 虯蚪（科蚪与龙不同义，字典异体边错带入；Sheldon 12-15 定移出异体、按异义组走文意；QTW）。与 cv `char_decide_reasons.NOT_VARIANT_PAIRS` 同步。
- PATCH（12-15，QTW 切分/乱码类待审看图）：①并格嫌疑（宽高比）遇到「机器字＝库首位且分≥0.95」不再成立（65 册回测：宽高比命中 13,859 格，13,810 格库首位≥0.95，看图都是旦/且/之/王/人/入等扁字）；②`strong_agree` 按码位异体等价比较（宫/宮、彝/彞、淸/清）；③seg-verified.txt 核过的格不再归整页/整列对不上（S01/S02）。
- PATCH（12-15，Web，清理）：去掉已退役的 `pg-tunnel`（美国机 Postgres 经 wss 桥）连库 driver；databases.toml、文档与测试同步。目录库 `postgres` 登记保留。

## [0.8.16] - 2026-12-15

> 发版说明（GM2）：PATCH，配 cv 不变；Windows 上 `guji db pull` 重建 glyph.db 末步换名遇文件被占用（WinError 32）改为先 gc 再有限重试（CV3 报史記 743MB 库）。
- PATCH（12-15，Web）：清旧路径：importer 差分不再排除 events 里的 rulings（旧行已清）；字格身份账、裁定相关的注释与文档改指 uid_ledger／ctx_ruling。
- PATCH（12-15，Web）：删 `confirm_gate`（push 时拒收新的 events 单字人裁）：Worker v0.1.50／0.1.55 已在服务端硬拦（400 `confirm_moved`），events 里 confirm 已全删。`guji decision from-events` 出口保留，测试挪到 `tests/test_divert_event_files.py`。
- PATCH（12-15，GM2）：`guji db pull` 重建 glyph.db 末步换名遇 Windows WinError 32/33/5（文件被占用）时，先 gc 回收遗留 sqlite 连接再有限重试（0.5s 起指数退避、最多 8 次）；其他错误照旧抛出。

## [0.8.15] - 2026-12-15

> 发版说明（GM4）：PATCH，配 cv 不变；网站「磨损、污渍」勾选 no_glyph_lib 贯通 land-web／cellvotes（另带 Web 的 uid archive-ready）。不碰 pipeline 产物。
- PATCH（12-15，GM4，Sheldon 定）：网站精校卡「磨损、污渍」可选勾选 → 票里 `no_glyph_lib: true`；`web_votes.payload_of(..., no_glyph_lib)`／`land_web.vote_payload` 写进人裁事件 `payload.no_glyph_lib`（只对 confirm／seg_defect／damaged），字形库消费者（`glyphdb_admit`、cv `book_lib_sync`）早已认：照常算已裁、不进字形库。`same_verdict`／`same_ruling`：已有同字人裁没标而新票勾了算不同，补写；新票没勾不撤旧标记。配网站 kaiyuanguji-web #1284。
- PATCH（12-15，Web）：新增 `guji uid archive-ready`：按「整理完」五条（冻结、无待办、与 book-text 对得上、无在途任务、静置 30 天）报哪些册可归档的字格身份账；只报告，不归档、不删。

## [0.8.14] - 2026-12-15

> 发版说明（GM2）：PATCH，配 cv 不变；seg_gate 对位串错回退但旧包已降级的列不挡（单列计数不静默），另 pending-settle 跳过非书 id 目录。不碰 pipeline 产物。
- PATCH（12-15，GM2，CV2 判读 SGW 全上古文 cv0.11.3 轮检）：`guji seg gate`（含 round-check 的 seg_gate 步）对「对位串错回退」放行：新包新冒出的结构列若只因对位串错（pair，结构分＝3×ALIGN），且旧包本列已带对位串错、或旧包同页 ≥3 列带对位串错（整页被页级降级成提示、没进闸），记「已知（旧包同页降级）」，不算回退、不挡；gate.md 单列一节逐列列出、gate.json 加 `n_pair_known`／`pair_known`（列→原因）、`切分未定.tsv` 回退列标「旧包已降级」，不静默。新包除对位串错还带别的结构旗的列、旧包无 pair 的列照挡；页级错判定不动。起因：新包 pair 少 73%，每页剩 1–2 列低于降级门槛，反成结构列，12 册 597 列回退里 pair 320 列 94% 是这种假回退。
- PATCH（12-15，GM2）：`guji pending-settle` 遇到 `pending/<非书 id>/`（如殿本旧 bug 留下的 `pending/siku-zongmu/`）不再整个工作区报错，跳过并在结果里列 `skipped_dirs`、打一行 warning。起因：殿本 collect-all 待审对账 12-14 12:16Z 起连续失败（check_text_id 对工作区 id 抛 ValueError）。

## [0.8.13] - 2026-12-15

> 发版说明（Web）：PATCH，配 cv 不变；大模型文意裁定独立成 ctx_ruling 表，需先在库里建表（Worker v0.1.57 已发、正式库已建）。
- PATCH（12-15，Web，Sheldon 定，向后兼容）：大模型文意裁定 `feedback/rulings/<批次>.jsonl` 独立成 `ctx_ruling` 表（原归 events，stream=rulings；同 12-14 的 uid_ledger）。`scope.py` 加 TableSpec／`classify`／`EVENT_TABLES`；推库三道闸（册有账缺 u、换图源页表 rev、事件形状）和拉库的同 id 改号合并改按 `EVENT_TABLES` 认表，闸里「库里已有」的查询改 `known_event_ids`（events＋ctx_ruling 都查）；`ruling_void`、`human_ctx_backfill`、`ai_ctx_backfill`、`recompute/triggers` 改读新表；`importer.load_existing` 暂不把 events 里旧 rulings 行当「本地少了的行」（旧行清掉后再去掉）。文件布局不变，cv 读本机 jsonl 不用改。**发版前要先在正式库建表**（Worker `d1/migrations/2026-12-15-ctx-ruling.sql`）。

## [0.8.12] - 2026-12-15

> 发版说明（GM2）：PATCH，配 cv 不变；只改字格身份账自检交单用的 cv，不碰 pipeline 产物。
- PATCH（12-14，GM2）：字格身份账自检给文渊阁组三书（后汉书／三国志／汉书）交 uidsync 单时，cv 不低于 v0.11.5（`audit.CV_FLOOR_BY_WS`）。册钉的 cv 更早（0.10.62／0.11.4）会在 prep 的 status 段 GlyphMatchParams 校验失败（pair_clf_wyg 到 v0.11.5 才登记），失败单每台执行方轮流重交。uidsync 只把 main 包入账不重算，不改各书钉子。

## [0.8.11] - 2026-12-15

> 发版说明（GM2）：PATCH，配 cv 不变；只改字格身份账自检（失败单不再循环重交），不碰 pipeline 产物。
- PATCH（12-14，GM2）：字格身份账自检不再循环重交失败单——同一张 uidsync 单（指纹相同）6 小时内已失败 ≥2 次就跳过并打一行「先查原因再手交」（`GUJI_UID_AUDIT_FAIL_N`／`_H` 可调，N=0 关）。起因：失败单不算 duplicate，29 台执行方的自检轮流重交，三国志 11（cv 缺 pair_clf_wyg）和后汉书（events 残留旧 uid 行）每 7 分钟一张。

## [0.8.10] - 2026-12-15

> 发版说明（CV0）：PATCH，配 cv 不变；交单前对版预检（语料钉×目标 cv、组配置引用模型、用目标 cv 构造参数）不过即拒交，`--no-precheck` 跳过；另带 GM3 专名机检与 ref_gap 推翻硬拦。不碰 pipeline 产物。
- PATCH（12-15，CV0，后汉书／汉书／三国志 @19 整批 prep 失败）：`guji job submit`（含 `--dry-run`、`submit-round`）交单前做**对版预检**（`jobs/submit_gate.py`）：按中心库组／书／册配置与本单 cv 提交核语料钉（底库仓内文件 sha 对目标 cv、书库／册层对中心库，钉子账缺号）、配置引用的 `models/…` 在目标 cv 仓内或模型登记表、用目标 cv 工作树子进程构造各步参数（ValidationError 即拒）；不过就拒交，`--no-precheck` 跳过；核不成只提示。`guji job precheck --book-id <书> --books … --cv …` 不交单只核（不用本机工作区）。不碰 pipeline 产物。
- PATCH（12-15，GM3）：新增 `tools/dianjiao/entity_lint.py`，机检专名线两条口径：书名号内不识别非书名专名（R1）、机构名不算官名（R2）；只读，输出清单。
- PATCH（12-15，GM3）：`release_gate` 加硬拦：整理本无字（ref_gap）且 AI 字推翻机器首选不放（混用字组 A 档、K 档 coord 佐证除外）。依据：全唐文 241 格人裁回放，两路高置信同字放 33 格，AI＝机器首选 27 格 0 错、推翻 6 格全错（dataset decide-bench/ref-gap/replay-3a-1215）；待办 #46 错数 >2 触发。
- PATCH（12-15，GM3）：ref_gap 推翻机器首选硬拦按书例外：史記不套（SJ 看图抽样 AI 对 17、机器首选 0 对），`GUJI_REF_GAP_OVERTURN_OK_BOOKS` 可追加书 id；`ctx_ruling` 路径用 `GUJI_WENYI_BOOK=史記` 识别。

## [0.8.9] - 2026-12-15

> 发版说明（Web）：PATCH，配 cv 不变；清掉 events 里的旧 uid 账与读口回退，只认 uid_ledger（v0.8.8 起）。


## [0.8.8] - 2026-12-15

> 发版说明（Web，Sheldon 定）：PATCH，配 cv 不变；字格身份账独立成中央库 uid_ledger 表，**升到本版才能推拉 feedback/uid/**。
`，再改成 `## [X.Y.Z] - 测试中`，发版时改成日期。

## [未发版]
- MINOR（12-14，Web，Sheldon 定「统一压缩归档方案」）：身份账压缩与归档。①`guji uid compact [册] [--write] [--archive]`：每页只留最后一行＋指向它的别名行，老行（含原册级记号）并成一行册级汇总（page=0、`src: compact`，带 `u_max`、全部作废号、原账最晚 `ts`、`src_init`），压缩前后读者看到的（u_max、作废号、每页现行行、(页, cells_sha)→map）逐项核对，不一致不写；②`guji uid archive [册] [--list]`／`restore <册> --name`：账整本 gzip 存进私有 R2（Worker v0.1.47 `/v1/archive/uid`，按书 ID 分目录，只增不改）；③`booktext.required` 认 `src_init`（压缩后 init 行没了，仍要参考 book-text 的 u_max 与作废号）；④`guji db pull/push --only feedback/uid/`（及 rulings 等非 events 子目录）不再顺带拉／推单字决定（原来每次白读该工作区全部决定行）。实测 99k3i35yww 2,814→834 行、40→10 MB。
字格身份账（feedback/uid/<册>.jsonl）从中央库 events 表（stream=uid）拆成独立表 uid_ledger（Worker v0.1.48 已建）：scope 分类、推拉、audit/pending_u_gate/u_web_backfill/land_web 的读口都改读新表（搬家前的册回退读 events）。importer 差分忽略 events 里残留的旧 uid 行。新增 `guji uid compact --slim`（去保留行的 chars 与 lineage）。**升级到本版前，别推 feedback/uid/。**
PATCH（12-15，Web）：字格身份账旧行已从 events 表清掉，读口不再回退读 events（audit／推库闸门／u_web_backfill／land_web／importer 只认 uid_ledger）；**需 v0.8.8 以上**。

## [0.8.7] - 2026-12-14

> 发版说明（GM2，应 CV0 要求）：PATCH，配 cv ≥0.10.73 不变；只改 bench 取资源（老册钉底库自动副本改钉），不碰 pipeline 产物。
- PATCH（12-14，CV0）：bench 老册钉的底库只因引擎仓文件（如 variants.pairkind.tsv）与本机 cv 不符时，自动在缓存副本改钉到相符的最新底库（`--arg corpus_auto=0` 关）；护栏交单不用再手加 `--arg corpus_global=`。有册没钉 corpus、钉子干净、书仓语料也不符、没有相符底库时不自动改；结果 env 记 `corpus_global_auto`（v0.11.0 护栏 decide 系与 align-ref 成批 CorpusDrift 的修法，manager #edf761a；发版时顺手修 resources.py 直接 import cv 内部致 test_cv_surface 红，改走 `_cv`）。

## [0.8.6] - 2026-12-14

> 发版说明（CV0）：PATCH，配 cv ≥0.10.73 不变；只改 round-check／seg gate（换图页），不碰 pipeline 产物。
- PATCH（12-14，CV0，后汉书 21／22／28 重拆页 round-check 报「N 列没有列图」）：页图重拆／换图源后，对照包（★main）按旧图出的列几何拿本机新图再生列图尺寸对不上（cv StaleRenderError），对照包那份 seg check 报列无图拒跑。`guji round-check` 按两包 `_raw_index.json` 原图 sha 找换图页，对照包 seg check 不查这些页，闸带 `--resourced`；`guji seg gate` 新增 `--resourced 册:页…`：换图页上的结构列不算回退，gate.md 单列「换图页」、`切分未定.tsv` 回退列标「换图」、gate.json 加 `n_resourced`／`resourced_pages`；**页级错照挡**。summary.json 加 `resourced_pages`。不碰 pipeline 产物。

## [0.8.5] - 2026-12-14

> 发版说明（CV0）：PATCH，配 cv ≥0.10.73 不变；只改 seg gate／round-check（非正文页不挡），不碰 pipeline 产物。
- PATCH（12-14，CV0，三国志 10:91、15:163 卷首题名页声明 roster 后仍被切分闸挡）：`guji seg gate` 新增 `--nonbody-yaml <册 yaml…>`，册配置 `page_kinds` 声明为 roster／table／cover 的页上的结构列不算回退、不算页级错，gate.md 单列「非正文页（不挡）」、`切分未定.tsv` 回退列标「非正文」、gate.json 加 `n_nonbody`／`nonbody_pages`；`guji round-check` 自动带工作区（或 `--body` 给的）册 yaml。没声明的页、正文页照旧挡；premain 不变（仍按 `--allow` 放行）。

## [0.8.4] - 2026-12-14
- PATCH（12-14，GM2）：字格身份账入口按册 yaml 规整册名（`advance`／`init`／`sync` 的旧名 `01` → 现名 `1`），不再写出 `1:`／`01:` 两种键并存、同主键两行（朱楓林集册 1，87 页）；新增 `guji uid normalize <册> [--write]`：键统一成现名、同页相邻完全相同的行留后一行（先备份），不同的行都留、重复 id 照旧加 `-r<n>`。
- PATCH（12-14，GM4）：清扫册也读 AI 裁定库（rulings 流，RulingStore）：高把握且（看图路）admit_ok 的 AI 裁定所在册并入全量档（`collect.sweep_books`；12-10 版只读了 EventLog，AI 文意／看图裁定在 rulings 流里，汉书 115 格 admit_ok 的格因此没被挑中）。中低把握、admit_ok=0 的不拉册。

## [0.8.3] - 2026-12-14
- PATCH（12-14，CV0，GM2 报 12-14 周备份 OOM）：`datastore backup` 改流式导出——每张表边读边写本机临时文件、哈希逐行累加、收尾流式 gzip、上传按片读文件，内存与表大小无关；导出期间库一直在写时最多导 `MAX_ROUNDS`=4 轮，仍没停就照样收尾、清单记 `consistent: false`、`rev_start`／`rounds`（原来 8 轮后整个失败）。备份格式升 `guji-data-backup/3`（哈希改为各行 sha256 之和模 2^256，不用排序存行）；格式 2 的旧备份照样 fetch／restore／check。
- 库文一致核对（lib_text_check）挂的复审单现在带 pending_reason=recheck（原来只写 recheck:true，待审取数里 raw 缺原因码；GUJI-788，CV4 12-14）。
- PATCH（12-14，GM2）：`guji job submit` 等写操作署名（GUJI_JOBS_WHO）不是花名册能登记的名字（中文等）时在 stderr 提醒，完成通知会被中转站跳过。

## [0.8.2] - 2026-12-14
- PATCH（12-14，GM2）：执行方领单前的管线环境探测改按 import 名找包（scikit-learn→sklearn）。0.8.0 起用 find_spec("scikit-learn") 永远判缺，每轮 worker.log「缺 scikit-learn，补装中→补装完成」重装一遍、拖慢领单。+测试。
- PATCH（12-14，Web，Sheldon 发现 D1 读数大头，向后兼容）：`decision_consume.vol_rows` 里 `SELECT DISTINCT book FROM text_decision WHERE ws = ?`（每册调 2 次、每次扫整个工作区）改成跳读递归 CTE（每册只读约 2 行，借 `(ws, book, u)` 索引），并在进程内按 (库, 工作区) 缓存、合并成一次查询；`consumed-sweep`／`consumed-audit` 受益。线上实测结果与 DISTINCT 逐项相同（四库总目 198 册、全唐文 121 册）。

## [0.8.1] - 2026-12-14
- PATCH（12-14）：`guji decision consumed-sweep/consumed-audit` 扫不到 book 字段不是册名的行（全唐文 268 行 book＝书 ID，events 原样）；这类行的册改按 cell_key 的册段认（`decision_consume.vol_rows`，+测试）。
- 第三步：新增 `tools/dianjiao/residue_list.py`，生成 3→4 残留清单（待审格按网站 /api/pending、专名 new_candidate／ambiguous、汇总 md），汉书册 32、35 实跑通过（GM3 12-14）。
- 第三步：冷启动种子（source=cold_start_char_card）不再被 AI 放行当成「有人裁」：`latest_human(..., include_seed=False)`，`wenyi-batch finish`、`ctx_ruling` 判无字、`majority` 三处 AI 写入入口用它；待审扣除等其余读口保持原样（GM3 12-14，待办 #23 的 manager 部分）。
- `pending-stats --relabel-from <旧 cells.tsv>`：与旧一份按格（册＋u）对照，另写 relabel-matrix.md／.json（旧码→新码格数；分改标／未变／真减少／新增，行和＝旧总数）。待办 #42。
- PATCH（12-14，QTW 试跑 4a）：`guji text wenyi-batch` 支持开放填字（prep 不给 `--cand`＝参校缺字 R01／R02 的格没有固定字组）；`gate --require-machine`（两路文意字还须＝机器首选才放；看图抽 28 格 AI字≠机器首选约三成错）；prep／gate 把页:列:格补成 册:页:列:格（待审单格号不带册，原样写裁定会报「要格号」）；gate 报「过闸格里 AI字＝机器首选／整理本字」几格。`pending-stats` 的 cells.tsv 加 `u`、`rkind`（pending_reason_kind，重标前为空）两列。
- PATCH（12-14，QTW P01）：`pending-stats` 的 cells.tsv 加 `u`（字格永久编号）与 `reason_kind`（pending_reason_kind 细分：P01 no_top／shift／codepoint／near／other，R02 ref_unaligned／ref_absent，R01 box／dropped／pua）两列，`round-check` 逐格表同列；4a 按 kind 分路与按 u 写事件不用再自己查（QTW 4a 试跑 P01 清单 #5／#6）。
- PATCH（12-14，GM2）：`DecisionsClient.iter_since_ingested` 一整页都落在回退窗口内（批量入库）时不再抛 no_progress，改按页尾时刻前进；起因：自动重算放开人裁类触发、回放 6 天窗口时整趟崩。+测试。
- PATCH（12-14，QTW Z 类线）：`guji text wenyi-batch prep` 的 cells.json 里 cell 只有「页:列:格」时自动补「册:页:列:格」（pending-stats 的 cells.tsv 就是这种），否则 finish 写 rel.tsv 报「第 1 行要格号<TAB>字」；`tools/dianjiao/context_pairs/全唐文.tsv` 加 汩汨（纯文意，汨只用于汨罗）。
- PATCH（12-14，GM1）：`guji start book-check` 对 `steps.1d.page_edges` 记 done 的册，没写 `coverage`（0–1）提示补，<0.9 提示「覆盖不足」；`guji start new` 生成的进度表加 `coverage` 字段。
- PATCH（12-14，GM1）：`guji start page-edges` 每册报「扫／总页（覆盖率）」，覆盖 <90% 标「覆盖不足」，0 候选不等于全对；`cos-check` 等读不到书配置时不再静默回落缺省，打印一行警告并提示 `--iou-min`。
- PATCH（12-14，GM1）：冷启动快审第一层不再放戍戌、千干（12-13 起入混用字组，按文意判、归 3a，与己已巳、日曰同）。
- PATCH（12-14，GM4，text_decision 切换）：①`decisions_sync.pull(full=True)`／`guji decision pull <ws> --full` 整表重取后剔掉本机 `decisions/` 里中心库已没有的行（被撤、被删的决定；增量 pull 的 rowid 只增不减，剔不掉，cv 会把旧行读回来），返回 `pruned`；②`ruling_void --kind confirm`：新表一侧改按 id 撤（events 一侧已先撤掉也能撤新表残留；`--ids-file` 同样撤新表），撤完提示各机跑 `--full`；`tests/test_decisions_sync.py`、`tests/test_ruling_void.py` 补用例。
- PATCH（12-10，GM4）：`collect --books auto` 全量档（游标没有／`GUJI_COLLECT_SWEEP=1`）并上「清扫册」：开着的待审条目在库里已有人裁（带字）或 AI 文意裁定的册（`collect.sweep_books`，按册号归一的（册,u）对）。这些格不靠新票，以前册没被挑中就一直落不进 book-text。定时增量档不变。

## [0.8.0] - 2026-12-14

> 发版说明（Web，Sheldon 令「cv manager 都升一次 minor」）：MINOR，**与 cv v0.11.0 同期**（册名统一）。从 dev 切；含 `datastore` 读口／进度看板／人裁绑定统计改读 text_decision（#2248）、consumed-sweep 认册修复（#2247）等。
> 0.7 线的各节已原样挪进 [doc/changelog/0.7.md](doc/changelog/0.7.md)。

## 更早的版本

0.7 及以前各版见 [doc/changelog/](doc/changelog/)（[0.7](doc/changelog/0.7.md)、[0.6](doc/changelog/0.6.md)、[0.5](doc/changelog/0.5.md)、[0.4](doc/changelog/0.4.md)、[0.0–0.3](doc/changelog/0.0-0.3.md)）。
