# 第一步　新书启动（start）

从一个 book ID 到先行册（2–3 册）能整册跑、能分批迭代。下一步：[第二步 自动化流程](../2-自动化流程/)。
怎么做见 Wiki [第一步-新书启动](../../wiki/第一步-新书启动.md)。命令前缀 `guji start`（[命令速查](../00-总览/命令速查.md)）。

## 小步

顺序固定：先有书目，再开仓；原图要登记到工作区下，所以开仓在原图之前；页钉位要页表，所以整理本在原图之后。

| 小步 | 输入 | 输出 | 命令 | 教程 |
|---|---|---|---|---|
| 1a 元数据 | book ID 或书名、已知资源 | 开书单（书、版本、资源、先行册、`src_w`）；book-index 有 Work／Book，Book 只挂一个原图资源；版本、参校本有歧义时一张决定卡 | book-index 仓 `check_schema.py`、`check_v2.py` | [元数据](../../wiki/新书启动/元数据.md) |
| 1b 开仓 | 1a 的 book ID；开书授权 | `guji-workspace` 组织下一书一仓（仓根即工作区，`workspace.yaml` 的 `id` 用书 ID）；`README.md`、`开书进度.yaml`（含授权 `approvals:`）；书仓 `code/` 出 `k1`；任务库书仓表登记；工作区进中心库 | `process/repo_create.py`（ai-team，云会话建仓）、`guji start code release`、`guji db init／push／status` | [开仓](../../wiki/新书启动/开仓.md) |
| 1c 原图与书影 | 原图来源（Commons 为根） | 拆页表与核对图（窄条页已修）；R2 页表 `r001`；页面范围旁车；国内书影进 COS `srcbw` 并记账 | `guji start source spreads／commons／ia／register／replace`、`guji start source cos-tier／cos-check` | [原图与书影](../../wiki/新书启动/原图与书影.md) |
| 1d 整理本与页钉位 | 参校本来源；1c 的页表 | 逐列整理本进中心库 `corpus/`；逐列格位表 `layout_slots`；页钉位 `page_pins` 一一对应；语料与 cv 版本对齐后钉 `corpus` | `guji start corpus init／build／verify／pin`、`guji start page-edges`（折口闸）、`guji start pins-sample／pins-ingest`（页钉位抽样与读回）、ai-team 模板 `make_page_pins.py`（本仓无） | [整理本与页钉位](../../wiki/新书启动/整理本与页钉位.md) |
| 1e 版式与参数 | 原图、整理本 | 版式档案（工作区 README）；页型声明；套书 `seg_set` 或配置组；cv 版本；书级代码；册 yaml 与书级开关；开书体检单、目标人审率 | `guji start pagekinds-detect`（自动探测目录页、表页）、`guji start pagekinds`、`guji pipeline binarize／calibrate／survey`、`guji pipeline round-check`（包口径诊断信号 `cells.tsv`）、`guji start suggest --cells`、`guji start config-group`（配置组出新版本） | [版式与参数](../../wiki/新书启动/版式与参数.md) |
| 1f 先行册试跑与冷启动 | 1e 的册配置；1d 的语料 | dev_set 试跑叠图；借库首跑；首批字形快审入库、钉 `glyph_pin`；重跑；改过切分的人裁已按 u 重绑 | `guji start source pull`、`guji pipeline <管线> <册> --pages dev_set --no-pack`、`guji pipeline product overlay`、`guji pipeline seg check`、`guji pipeline triage`、`guji review-pages`、`guji pipeline glyph-db snapshot／pin-verify` | [先行册试跑与冷启动](../../wiki/新书启动/先行册试跑与冷启动.md) |

册配置字段见 [册配置](../参考/册配置.md)；钉子与产物包见 [产物包与版本钉](../参考/产物包与版本钉.md)。

1e 出口的体检单照 [体检单模板](体检单模板.md) 写，`guji start book-check` 自检。

## 通用规矩：自家文本整理一律用 Book id（用户 2026-12-06 定）

自家的文本整理都针对**具体版本**，所以书仓、book-text 目录、位置表（页表、页钉位、`page_pins`、格位表）一律按 book-index 的 **Book id** 起名、做键，**不是 Work id**。Work id 只用在作品层（如单篇挂钩、分类、实体）。例：《全上古三代秦漢三國六朝文》黃岡王氏刻本，Book `98y4ks162q`，Work `d59f2nqql5hc`；仓、目录、位置表都叫 `98y4ks162q`。

补充（12-06）：book-text 放 `Book/…/<book id>/`，书仓名也用 Book id；**作品层位置**（Work＋卷＋序）和**版本层位置**（Book＋册＋页）要分开，不混写；维基文库等他人转录只作**参校本**，不能当本版文本。经验收件箱见 guji-agent PR #139。

整理的第一层是**册**（物理层），册之下是卷等逻辑层；分层方案由 Book 项目研究，第一步文档先不自定，沿用现行「书 id／册」两级。

本仓现有 Work id 用法（12-06 查 manager 本仓代码与文档，**没查** book-text、book-index 数据和各书仓）：

| 位置 | 用法 | 判断 |
|---|---|---|
| `guji_manager/cli_new.py`：`--work-id`、`开书进度.yaml` 的 `work_id`、书仓 README 的「作品 Work」行 | 只当信息字段记下，工作区 id 和键仍是 book ID | 合规（作品层指针）；不当键用即可，不用改 |
| `guji_manager/feedback/landing_policy.py` | 读 `Book.work_id`、`contained_in` 判「同作品所有版本」的落地范围 | 作品层，合规 |
| `guji_manager/render/entity_extract.py` | 实体挂 `book-index://Work/<id>` | 作品层，合规 |
| `guji_manager/opinions/textsrc.py` | 条目目录 `Book\|Work/<c1>/<c2>/<c3>/<书>/`，`c1..c3` 取书 id 末三位 | **待核**：Work 目录分支若被自家整理文本用到，要改成 Book 目录 |
| `wiki/新书启动/元数据.md` | `classification/…/members` 每行 `[work_id, source]` | 作品层分类，合规 |

出现新用法时按这条判：键是「这个版本的文本」就用 Book id；键是「这部作品」才用 Work id。

## 入口条件

- 用户给了 book ID（或书名）和已知资源。
- 书仓已建好空仓：云会话建不了组织仓（组织级接口 403），用 ai-team `process/repo_create.py`（relay `POST /repo`）；在克隆目录跑 `guji start new <书id> --title …` 一次出齐初始文件（`workspace.yaml`、`.gitignore`、`README.md`、`开书进度.yaml`、`layout_profile.yaml`、`经验/`、`tools/`），目录规范见 guji-agent `1-新书启动/书仓目录规范.md`。
- 有 book-index 写权限；R2、COS 写令牌在需要时临时设（[环境与令牌](../00-总览/环境与令牌.md)）。

## 出口（会话自判，不达标回对应小步）

| 小步 | 标志 | 怎么核 |
|---|---|---|
| 1a | book-index 有 Work／Book，Book 只挂一个最新原图资源 | `check_schema.py`、`check_v2.py` 过 |
| 1b | 工作区仓在、Claude 的 GitHub App 装好；册在中心库 | `guji db status`：behind 0、unpushed [] |
| 1b | 任务库能找到书仓 | `guji pipeline job submit --dry-run` 里仓地址正确 |
| 1c | 原图在 R2，页表页数对，拆页核对图看过；窄条页 0 | `guji start source commons … --dry-run`；拆页表里 h<2000 或 w<1500 的行逐张看过 |
| 1c | 国内书影已压缩上 COS：每册账在、对象数＝源图数、抽页 IoU 过书级阈值 | `guji start source cos-check <书id> <册>`（close-check 第 15 项同） |
| 1d | 有逐列整理本，或记下「没有」；格位表、页钉位已进语料，页钉位不多不少 | 中心库 `corpus/`；`corpus verify` 干净 |
| 1d | 折口闸：页钉位按行记的书（Kanripo 类），每页首末列与整理本半叶头尾字级比对，没有整页错位／整行偏移／折口候选（差 ≥5 字另标整页错位候选）；有候选的逐个看图判过 | `guji start page-edges`（只读，有候选退出码 1）；进度表 `steps.1d.page_edges`，`guji start book-check` 查 |
| 1e | 按页行款核过：每个异形页型（序文大字、目录、表）的列数与每列字数抽页叠图看过，`expected_cols_pages`、`chars_per_line_pages` 各处都写；边列宽按页量（< 中位数 80% 报）、待审率按列统计 | 叠图；`round-check` 的 `cells.tsv` 按列；做法与坑见 guji-agent `1-新书启动/常见坑.md` |
| 1e | 版式档案写好；每个新页型有叠图给用户看过（只告知）；卷首目录页、表页、校官职名短列页已探测并声明（新书不再逐册手数页范围） | `guji start pagekinds-detect <册> --sheet <目录>` 的建议并进册 yaml、联系表看过；`guji start pagekinds` 无漏 |
| 1e | 开书体检单出了，用户定了目标人审率 | 后台「迭代轮次」有目标线 |
| 1f | 先行册无整页／整列成片切分错（`cut_gate` 无整页拒，按页碎格数无异常页） | `guji pipeline seg check` |
| 1f | 放行 ≥90%、正文 ≥95%；常用字有 15–20 个本书刻例 | `guji pipeline round-check <册> --pack <包> --body`（dev_set 页范围，口径见 ai-team `domain/GM/GM1/1f放行率定义-2026-12-03.md`）；字形库深度 |

1f 的两条就是**第一步出口**：达标就铺开进第二步；连续两轮没有改善，出决定卡请用户定方向。

### 没有整理本的书（用户 2026-12-06 定；机检口径 CV2 暂定，阈值待用户认可）

这类书没有「正确答案」可对，1f 的放行率阈值不适用（书的 1d 记下「没有」，体检单列出）。无金标算不出真 `col_exact`，也不先建小金标，所以出口改为**机检＋人看图**，两步都过，缺一不算过（细则与依据：ai-team `domain/CV/A22/无金标册机检口径-2026-12-06.md`）：

| 顺序 | 标志 | 怎么核 |
|---|---|---|
| ① 机检（全册，先行册） | M1 `guji seg check` 硬错列没处理的＝0 | 清单每条要么修，要么看图判误报并记 |
| | M2 cut_gate 开 `cell_quality: cellq_v2`、`seam_mask: true`；拦截档（≥0.9）格全部看图，剩余真错＝0（阈值保持）；**护栏**：该档格数超过全册总格数 1% 时先查模型是否在这本书上漂了（印章墨团、版式），不逐格硬看、不直接记过 | 真错钉掉再重切；旗档只报数；金标上该档好格误报约 0.2–0.3%、查准约 0.93，但只拦到约一半坏格，不是召回保证 |
| | M3 列字数一致性：偏离「版式期望」的列占比 ≤2%（阈值保持），**护栏**：偏离列全部逐列看图，未解释的偏离＝0，序页等已知版式先用 `chars_per_line_pages` 排掉；它是看图清单，不单独当过关闸（无金标可校准误报率，最多抓 2/3 错列类型） | 有 `chars_per_line_pages`／`col_slots` 用之，否则取同页众数；只抓整列多切少切 |
| | M4 版框 `seg_box_check`／border 零失败页 | 上下边框带入、左右截半只作清单，随抽样页一并看 |
| | M5 扰动翻转率（cv `cut-2a-perturb`） | 只报数，不设门槛 |
| ② 人看图 | 抽 30 页，每页同时核**页钉位和切分**，错页 0 | 随机 15 页（按册、页型分层，固定种子）＋ 机检旗最高的难例 15 页；抽样页由 Book 出，用户标 |
| ③ 回收 | 看过的整列（只升「人看过整列」的）当天回收成金标 | 按 `cut-bench`／`cut-gate-cells` 格式开 dataset PR，键＝页号＋原图 sha；下一册开书就有这书的小金标。步骤与脚本：dataset `char-segmentation/cut-bench/build/recover_ungolded.py`（取包→写 spec→dry-run→`--write`→改 `testsets/<书>/pages.yaml`→`gen.py bench`／`check`），做法与坑见 ai-team `domain/GM/GM1/无整理本回收金标与阈值校准-1206.md`。AI 看的只记 `level=ai`、`checked_level=count`，不冒充 human |

先 ① 后 ②：机检没达标不用抽人看图。随机 15 页零坏列时坏列率 95% 上界约 2%，才写「达标」；有错页则不过，修后重抽。有整理本的书仍按上表 1f 的放行率出口，不变。

**首个样例：朱楓林集 册 1（12-06，Book 与 MBJ 做）**：规则＝机检＋抽 30 页（随机 15＋难例 15，种子 20261206），0 真错才过。

| 项 | 实测 |
|---|---|
| M3 列字数偏离 | 0.41%（阈值暂定 ≤2%） |
| cut_gate | 984 列里只有封面未放行 |
| 30 页 AI 预判（level=ai，先 0.69× 整页、可疑处 1× 逐格） | 0 真切分错；墨团／印章格（等网站判无字）、透墨粘连但框位置合理，都不算错 |
| 拿不准 3 处 | p91 首列 1.1–1.3 框伸出右边框线；p113 第 4 列空白列被切成一串薄片小格；p2 1.11「席」框下沿带进印章边框。CV2 复核判 30 页 0 真切分错，三处不钉 |
| 没覆盖 | 页钉位只看了版心卷页号，没逐页核；不在本次结论内 |

抽样页号（随机）：5、12、37、40、45、46、51、57、71、83、91、96、98、110、112。依据与全文：ai-team `domain/GM/Book/朱楓林集册1-开书体检-AI预判-2026-12-06.md`。M5 已跑通：keep=0.9887（n=447，64 个冻结页，只报数）。册 1 体检记「过（暂）」。30 页已回收成金标（level=ai，207 列），dataset #386。M2／M3 阈值的校准建议见 ai-team `domain/GM/GM1/无整理本回收金标与阈值校准-1206.md`，待 sheldon 定。


## 用户参与

| 时机 | 做什么 | 规模 |
|---|---|---|
| 1a | 给 book ID 和已知资源；有歧义时选版本、参校本 | 5 分钟；一张决定卡 |
| 1b | 给开书授权；云会话建不了仓时建仓、给组织装 GitHub App | 一次 |
| 1e | 看新页型叠图（不阻塞）；定目标人审率 | 每型 1 分钟；约 10 分钟 |
| 1f | 先行册首批字形快审（第一次进库的字必须人裁） | 每册 1–2 小时 |

## 谁做

各书线；切分不适配交 CV2，字形库 CV3，形近字 CV4；跨书框架 GM2。
