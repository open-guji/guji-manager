# -*- coding: utf-8 -*-
"""``guji start new``：新书仓一次出齐初始文件（2026-11-27 起，MBJ／WYG 开书经验；2026-11-30 对齐 1a–1f 小步号与书仓目录规范）。

    guji start new <书id> --title <书名（版本）> [-w <书仓目录>] [--work-id <Work ID>] [--ws-repo guji-workspace/<仓名>]
                         [--project <所属项目>] [--force] [--dry-run]

之前开新书是照上一本（全唐文、史記）手抄 `workspace.yaml`、`.gitignore`、README、`开书进度.yaml`，两本书抄出来的文件集合都不一样。
本命令把这些骨架一次写进书仓目录（缺省当前目录）：

    workspace.yaml        id＝book ID（2026-10-30 规矩），glyph_lib 注释位
    .gitignore            可再生的不进 git（含 _packs/、reports/、perf/）
    README.md             书目信息表、目录、新会话怎么起
    开书进度.yaml         开书流程当前状态（1a–1f 各小步 pending），会话换了读这份续上
    layout_profile.yaml   版式档案骨架（只写事实）
    经验/README.md        经验索引
    经验/开书经验.md      1a–1f 随做随记
    经验/决定记录.md      谁在哪天定了什么
    经验/实验记录/README.md  实验记录索引
    tools/                书仓自带小工具放这里

人写的经验统一放 `经验/`（guji-agent `plugins/guji/knowledge/1-新书启动/书仓目录规范.md`）；
迭代经验（`经验/迭代经验-<起>至<止>.md`）开始迭代后再建，模板在 guji-agent `plugins/guji/templates/book-repo/`。

已有的文件不覆盖（`--force` 才覆盖）。不建仓（建仓走 ai-team `process/repo_create.py`），不提交、不推，
不写中心库（册 yaml 与 `guji db init` 见 wiki 新书启动）。
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

BOOK_ID_RE = re.compile(r"^[0-9a-z]{10}$")

GITIGNORE = """\
# 可再生的不进 git；人产出的在中心库（guji db），原图在 R2（guji source pull）。
# 路径相对本书目录。gitignore 不认行尾注释，注释只能单独成行。

# 原图：R2 页表 <书id>/<册>，`guji source pull <册> -w <本目录>` 取
data_full/
# 产物、缓存、派生库
output/
products/
products_snap/
products_r*/
cache/
binarized/
_packs/
__pycache__/
*.pyc
# 出单、导出等报告（可由产物包重出；要留的拷进 实验记录/）
reports/
# 本机耗时记录
perf/
"""

WORKSPACE = """\
# 控制台 URL 上露出来的工作区 id（`/<ws>/<book>/step/...`）。工作区 id＝book ID（2026-10-30 规矩）。
id: {book_id}

# 字形库借用（新书字库为空时先猜同族；实测等 1c 首批人审后再做，见 wiki 借库写法）。
# glyph_lib:
#   borrow:
#     - {{from: <借库书 id>, scope: human+auto}}
"""

PROGRESS = """\
# 开书进度：本书开书流程的唯一当前状态（小步号 1a–1f 见 guji-manager doc/1-新书启动）。会话换了读这份续上。
book_id: {book_id}
work_id: {work_id}
title: {title}
ws_repo: {ws_repo}
project: {project}
goal: v0.1
vols: {{total: null, registered: "", pages: null}}
source:
  root: commons            # commons | ia | 其他；云会话连 Commons 429 时见 guji-agent 的 1-新书启动/常见坑
  files: []
  pages: []
  chosen_by:
  chosen_on:
  note: ""
reference: {{source: "", file: "", line_is_column: null, reference_trust: null, accuracy: "", decided_by: null, on: null}}
approvals: {{}}            # 开书授权（范围只限本书），见 guji-agent skill guji-new-book 第 3 节
steps:
  1a:                      # 元数据
    book_index: {{status: pending}}
    version_choice: {{status: pending, note: "同版本多套扫描：比册数、页数、藏印、附页、画质、序末刊记，用户看图定"}}
  1b:                      # 开仓
    ws_repo: {{status: done, on: {today}, note: "guji start new 生成初始文件"}}
    db_init: {{status: pending, note: "要先有最小 books/<册>.yaml；db init 之后立刻写 glyph_store/meta.jsonl 的 book_edition"}}
    code_k1: {{status: pending, note: "code/{{code.yaml,defaults.yaml,samples.yaml}} 加 k1 release"}}
    jobs_registry: {{status: pending, note: "`job submit` 在 WS_REPOS 没登记时会按本机书仓的 origin 或 gh 搜索自动补 ws_repo（找不到才报）；bench 同走 jobs.spec.ws_repo_of 自动找，不必手工登记；仓里要提交 .central.json"}}
  1c:                      # 原图与书影
    commons_sha1: {{status: pending, note: "云会话 Commons 429：Actions 取件、核 sha1；退而求其次浏览器下载"}}
    vol_split: {{status: pending, note: "册划分（末册排除封底、附书起点）、拆页、src-sizes"}}
    source_register: {{status: pending}}
    cos_tier: {{status: pending, note: "guji start source cos-tier；cos-check IoU≥0.9"}}
  1d:                      # 整理本与页钉位
    reference: {{status: pending, note: "参校本是 OCR 稿要先清书眉、版心；别当快审预选"}}
    corpus_pins: {{status: pending}}
    page_edges: {{status: pending, coverage: null, note: "折口闸：`guji start page-edges`（只读）扫页首末列；有候选就先修（挪半叶头，不改字）再扫，0 候选或候选逐个看图判过才 done，并把 page-edges 报的覆盖率（0–1）写进 coverage；没有整理本或页钉位按整页记的书写 skipped 并说明"}}
  1e:                      # 版式与参数
    layout: {{status: pending, file: layout_profile.yaml}}
    page_kinds: {{status: pending, note: "先跑 `guji start pagekinds-detect <册> --sheet <目录>` 自动探测卷首目录页、表页、校官职名短列页，看联系表确认后 --write（写进册 yaml 的 page_layout）；点名优先，书衣页 1 自己点名"}}
    row_layout: {{status: pending, note: "按页行款：expected_cols_pages 与 chars_per_line_pages 都核，列数字数各抽页叠图看；边列宽（<中位数 80% 报）"}}
    checkup: {{status: pending, note: "合格标准：cut_gate 无整页拒、按页碎格数无异常页；用户定目标人审率"}}
  1f:                      # 先行册试跑与冷启动
    borrow_run: {{status: pending}}
    glyph_review: {{status: pending}}
    book_text_entry: {{status: pending, note: "首次出包前建 book-text 条目骨架，再 u_migrate、uid init；首发前 GUJI_AUTO_ONLINE_LISTS=0"}}
"""

README = """\
# {book_id} {title}

| | |
|---|---|
| book-index 条目 | [`{book_id}`](https://www.kaiyuanguji.com/book-index?id={book_id}) |
| 作品 Work | `{work_id}` |
| 底本 | （待填：馆藏、扫描来源、册数页数、sha1 见 book-index 条目） |
| 册 | （待填：册号与源件对应关系） |
| 工作区 id | `{book_id}`（`workspace.yaml`，同 book ID） |
| 所属项目 | {project} |

{today} 开档（`guji start new`）。
仓根即工作区，`guji … -w <本仓克隆目录>`。册配置、语料、人裁等数据在中心库，不进本仓。
开书步骤见 guji-manager `doc/1-新书启动`。

## 新会话怎么起

1. 读 `开书进度.yaml`（当前状态）、`经验/README.md`（索引）、`经验/开书经验.md`（踩过的坑）。
2. 环境装配与令牌见 guji-manager `doc/00-总览/环境与令牌.md`；踩坑与做法见 guji-agent 的 `plugins/guji/knowledge/1-新书启动/`。
3. 从 `开书进度.yaml` 里第一个 `pending` 的步骤接着做，做完改状态再推。

## 目录

| 路径 | 内容 | git |
|---|---|---|
| `data_full/<册>/` | 原图 `<页>.png`，R2 取 | 不进 |
| `products/`、`output/`、`cache/`、`_packs/` | 产物、派生库 | 不进 |
| `reports/`、`perf/` | 报告、耗时（可重出） | 不进 |
| `开书进度.yaml` | 开书流程当前状态 | 进 |
| `layout_profile.yaml` | 版式档案 | 进 |
| `经验/` | 人写的经验：开书经验、决定记录、实验记录/、迭代经验（规范见 guji-agent 书仓目录规范） | 进 |
| `tools/` | 本书自带小工具（参校本清理、拆页等） | 进 |
| `experiments/` | 产物包页，`guji products pack` 自动生成，不手写 | 进 |
"""

EXPERIENCE = """\
# {title} 开书经验（随做随记）

> 按 guji-manager `doc/1-新书启动` 走。每个小步做完当天追加，一行一条：日期 · 小步与主题 · 现象与做法（带数字）· 对后续书的建议。
> 令牌、密码、内部地址、未公开书稿正文不写。跨书通用的另写一条到 guji-agent 收件箱。

## 1a 元数据

## 1b 开仓

## 1c 原图与书影

## 1d 整理本与页钉位

## 1e 版式与参数

## 1f 先行册试跑与冷启动
"""

EXP_INDEX = """\
# {title} 经验索引

> 本书（`{book_id}`）人写的经验、实验和决定都在这个目录。规范：guji-agent `plugins/guji/knowledge/1-新书启动/书仓目录规范.md`。每新增一个文件，在下表补一行。

| 文件 | 记什么 | 日期 |
|---|---|---|
| [开书经验.md](开书经验.md) | 1a–1f 随做随记 | {today} 起 |
| [决定记录.md](决定记录.md) | 谁在哪天定了什么 | {today} 起 |
| [实验记录/](实验记录/README.md) | 一个实验一份 | |

## 迭代经验

| 文件 | 起止 | 版本（cv／manager／code） | 一句话结论 |
|---|---|---|---|

## 已提炼到 guji-agent 的

| 本书条目 | guji-agent 页面 |
|---|---|
"""

DECISIONS = """\
# {title} 决定记录

谁在哪天定了什么。一行一条，只追加，不改旧条（改了就新写一条并指向旧条）。

| 日期 | 谁定 | 定了什么 | 备选与为什么 |
|---|---|---|---|
"""

LAYOUT = """\
# {title}（{book_id}）版式档案：这本书「长什么样」，只写事实不写开关。试跑叠图后再改。
layout_profile:
  script:                       # 刻本 | 写本 | 抄本 | 石印 …
  image:                        # 一图一半叶 | 合扫对开 …
  grid:                         # fixed（有界行格）| free
  slots_per_col:                # 每列字数；变动写 null 并在下面说明
  cols_per_page:
  frame:                        # 四周單边 | 左右雙邊 …
  banxin:
  jiazhu:                       # 有无双行小注、占比
  big_char_pages:               # 序文等大字页：页范围、列数、每列字数（按页行款要核列数与字数）
  toc:
  page_kinds: [cover, body]
  reference:                    # 参校本来源、是否 OCR 稿
  seg_set:
"""

EXP_README = """\
# 实验记录

开书与迭代中每一个实验一份：方案、参数、数字、结论、谁定的。文件名 `YYYY-MM-DD-主题.md`。产物包页在仓根 `experiments/`，由工具生成，不在这里写。

| 日期 | 记录 |
|---|---|
"""


def files_for(book_id: str, title: str, work_id: str, ws_repo: str, project: str, today: str) -> dict[str, str]:
    kw = dict(book_id=book_id, title=title, work_id=work_id or "（待填）", ws_repo=ws_repo or "（待填）",
              project=project or "（待填）", today=today)
    return {
        "workspace.yaml": WORKSPACE.format(**kw),
        ".gitignore": GITIGNORE,
        "README.md": README.format(**kw),
        "开书进度.yaml": PROGRESS.format(**kw),
        "layout_profile.yaml": LAYOUT.format(**kw),
        "经验/README.md": EXP_INDEX.format(**kw),
        "经验/开书经验.md": EXPERIENCE.format(**kw),
        "经验/决定记录.md": DECISIONS.format(**kw),
        "经验/实验记录/README.md": EXP_README,
        "tools/.gitkeep": "",
    }


def cmd_new(args) -> int:
    book_id = args.book_id
    if not BOOK_ID_RE.match(book_id):
        print(f"✗ 书 ID {book_id!r} 不像 book ID（10 位小写字母数字）", file=sys.stderr)
        return 2
    ws = Path(args.workspace or ".").expanduser().resolve()
    ws.mkdir(parents=True, exist_ok=True)
    out = files_for(book_id, args.title, args.work_id or "", args.ws_repo or "", args.project or "",
                    date.today().isoformat())
    wrote, skipped = [], []
    for rel, text in out.items():
        p = ws / rel
        if p.exists() and not args.force:
            skipped.append(rel)
            continue
        wrote.append(rel)
        if args.dry_run:
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    tag = "（dry-run，未写）" if args.dry_run else ""
    print(f"书仓 {ws}{tag}")
    for r in wrote:
        print(f"  + {r}")
    for r in skipped:
        print(f"  = {r}（已有，未覆盖；--force 覆盖）")
    print("下一步：补 README 底本与册表、开书进度.yaml 的 source；"
          "git add -A && git commit && git push；然后 guji start source … 登记原图，"
          "写 books/<册>.yaml 后 guji db init。书级代码 code/ 与 k1 见 guji code release。")
    return 0


def add_parser(sub) -> None:
    p = sub.add_parser("new", help="[v2] 新书仓一次出齐初始文件（workspace.yaml、.gitignore、README、开书进度.yaml…）")
    p.add_argument("book_id", help="book ID（10 位）")
    p.add_argument("--title", required=True, help="书名（版本），如 朱楓林集（明萬曆四十四年歙邑朱氏刻本）")
    p.add_argument("-w", "--workspace", default=None, help="书仓目录（缺省当前目录）")
    p.add_argument("--work-id", default="", help="Work ID")
    p.add_argument("--ws-repo", default="", help="如 guji-workspace/<书id>-<拼音>")
    p.add_argument("--project", default="", help="所属项目")
    p.add_argument("--force", action="store_true", help="覆盖已有文件")
    p.add_argument("--dry-run", action="store_true", help="只列要写的文件")


def _cmd(args) -> None:
    sys.exit(cmd_new(args))


COMMANDS = {"new": (add_parser, _cmd)}
