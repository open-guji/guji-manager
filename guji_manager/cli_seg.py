"""`guji seg`：切分的人定与检查（A22，2026-11-12）。

- `guji seg pin <册:页:列> [编辑…]`：整列写定（manual-cells），见 `seg_pin.py` 模块头与 cv `doc/2-切字/切分覆盖.md` 第四节。
- `guji seg check <册…>`：切分核查（并了 SJ 史記快筛、cv seg_screen、待审原因码），见 `seg_check.py` 模块头。
- `guji seg ruler`：人修过的列（召回尺子），给 `seg check --recall`。
"""
from __future__ import annotations

import os
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

_EDITS = ("split", "merge", "move", "kind", "insert-after", "delete", "ys", "ys-half", "whole")


def add_parser(sub) -> None:
    import argparse

    class Collect(argparse.Action):
        def __call__(self, parser, ns, values, option_string=None):
            ns.edits = (ns.edits or []) + [(option_string.lstrip("-"), values)]

    p = sub.add_parser("seg", help="切分的人定与检查：pin（整列写定 manual-cells）、pins-lint（查钉子格表）、check（切分核查）、ruler（召回尺子）、gate（标 main 前不回退闸）")
    ss = p.add_subparsers(dest="seg_cmd", required=True)
    pin = ss.add_parser("pin", help="整列写定：从现行产物（或已有钉子）起稿、按编辑改、出草稿／叠框图／格号对照，--write 才写数据目录")
    pin.add_argument("target", help="册:页:列，如 vol01:88:4")
    pin.add_argument("-w", "--workspace", default=None, help="书的工作区（同 guji 其他命令）")
    for op in _EDITS:
        pin.add_argument(f"--{op}", action=Collect, dest="edits", metavar="ARG",
                         help={"split": "格@y：在 y 处拆", "merge": "a-b：并", "move": "格.y0|y1|x0|x1=值；格可写 7a、7-11、7-11a（只动夹注 a 或 b 半）",
                               "kind": "格=char|blank|jiazhu|solo：改格的种类，如 5=blank、7-9=blank、7a=blank（改回夹注半边写 jiazhu）、8=solo（單行小注）",
                               "insert-after": "格@y0:y1：在该格后插一格（0 插最前）", "delete": "格：删",
                               "ys": "y0,y1,…：整列按格线重排",
                               "whole": "格范围：夹注 a/b 半格对并回整格（正文大字被误切成夹注半格），如 10-21；格数不变",
                               "ys-half": "格范围半边=y0,y1,…：只重排夹注一半的 y（格数不变），如 7-21a=1228,1320,…"}[op])
    pin.add_argument("--why", default="", help="写进 history 的理由（--write 时必给）")
    pin.add_argument("--out", default="", help="草稿、叠框图、对照表的输出目录（缺省 ./seg-pin/<册>-<页>-<列>）")
    pin.add_argument("--write", action="store_true", help="写进本机数据目录的 manual-cells 分片（同 id 原地替换）")
    pin.add_argument("--allow-partial", default="", metavar="理由", help="钉子没盖住产物这一列的范围（会丢格）也要写：给理由，记进 history")
    pin.set_defaults(edits=[])

    up = ss.add_parser("unpin", help="停用整列钉（manual-cells）：status 置 retired（cv 不再采信、历史留着），可一次给多列；缺省只列，--write 才写；列窗纠偏（vline_overrides）后钉子错位抛 ManualPinOffWindow 时用")
    up.add_argument("targets", nargs="+", help="册:页:列，可多个，如 003:52:4 003:52:12 004:28:3")
    up.add_argument("-w", "--workspace", default=None, help="书的工作区（同 guji 其他命令）")
    up.add_argument("--why", default="", help="写进 history 的理由（--write 时必给）")
    up.add_argument("--shard", choices=("all", "manual-cells", "column-slots"), default="all",
                    help="撤哪类钉：manual-cells（含模型切线钉 model-cuts）、column-slots（列格数指定）；缺省 all＝两类里有这条 id 的都撤")
    up.add_argument("--write", action="store_true", help="写进本机数据目录的分片（只改 status＝retired 并加一条 history，原钉不删）；之后 guji db pull --force 再 guji db sync 推库")
    mc = ss.add_parser("model-cuts", help="模型切线（原图 y）→ 整列格表：换成列图坐标、配夹注 a／b，配不上的列明原因不转；"
                                          "缺省出草稿与叠框图，--write 写成带来源标记的钉（须用 --only 点名看过图的列），"
                                          "--alt-table 出 row_segment.alt_cuts 备选表，--list 列出现有的模型钉")
    mc.add_argument("cuts", nargs="?", default="", help="切线表 jsonl：{id: 册:页:列, cells: [[char|a|b, y0, y1], …]}")
    mc.add_argument("-w", "--workspace", default=None, help="书的工作区（同 guji 其他命令）")
    mc.add_argument("--only", nargs="+", default=[], metavar="册:页:列", help="只转这几列")
    mc.add_argument("--model", default="", help="切线是哪版模型出的，写进来源标记（--write 时必给）")
    mc.add_argument("--why", default="", help="写进 history 的理由（--write 时必给）")
    mc.add_argument("--out", default="model-cuts", help="草稿、叠框图、对照表的输出目录")
    mc.add_argument("--alt-table", default="", help="另把转成的列写成备选格表（row_segment.alt_cuts 的格式）")
    mc.add_argument("--write", action="store_true", help="写进本机数据目录的 manual-cells 分片；已有人钉的列不覆盖（除非 --replace）")
    mc.add_argument("--replace", action="store_true", help="--only 点名的列已有钉时照样转（换掉早先手工换算的模型切线钉用；真人钉不要换）")
    mc.add_argument("--list", action="store_true", help="只列现有的模型钉（撤：guji seg unpin）")

    mk = ss.add_parser("model-check", help="切字模型与现行产物逐列比字框位置：报可能漏框、并字的列给书线看图（只是复核提示，不当闸、不改切；目录、职名、表格页不查）")
    mk.add_argument("books", nargs="+", help="册 id")
    mk.add_argument("-w", "--workspace", default=None, help="书的工作区（同 guji 其他命令）")
    mk.add_argument("--root", default="", help="产物根（<册>/cell_shrink、<册>/char_decide；缺省本机产物根）")
    mk.add_argument("--pages", default="", help="只查这些页：1,5,10-20")
    mk.add_argument("--model", default="g5", help="哪一版模型（见 colnet.WEIGHTS）")
    mk.add_argument("--out", default="model-check", help="清单与看图的输出目录")
    mk.add_argument("--no-sheets", action="store_true", help="不出看图")
    mk.add_argument("--no-uid", action="store_true", help="不取身份账（清单不带 u，只供试看，不能拿去落钉）")

    ln = ss.add_parser("pins-lint", help="查钉子（manual-cells）格表：格式（cv check_manual_cells）＋夹注 a 在 b 右、格号自上而下、格框叠上（提示）；手改 items.jsonl 后、db sync 前跑；有错退出 3")
    ln.add_argument("targets", nargs="*", help="只查这些册或列（册、册:页:列；缺省全部 active）")
    ln.add_argument("-w", "--workspace", default=None)
    ln.add_argument("--items", default="", help="钉子文件（缺省本机数据目录的 manual-cells/items.jsonl）")

    ck = ss.add_parser("check", help="切分核查：按列出 类／处置（格号不符、版式不符、需钉子…）、需看图缩略图、报告；退出码 3＝有要看图的列")
    ck.add_argument("books", nargs="+", help="册 id")
    ck.add_argument("-w", "--workspace", default=None)
    ck.add_argument("--pages", default="", help="只查这些页：1,5,10-20（各册通用）")
    ck.add_argument("--skip", default="", help="点名跳过的页，册:页 或 册:起-止，逗号分隔；与 workspace.yaml 的 seg_check.skip 合并")
    ck.add_argument("--head-pages", type=int, default=None, help="每册前几页当卷首页单列（缺省读 workspace.yaml，再缺省 0）")
    ck.add_argument("--no-cell", action="store_true", help="不跑格级 flags（要读字块，慢）")
    ck.add_argument("--no-defect", action="store_true", help="不跑同字对照切坏检测（并格／切笔／带框，要读全册字块）")
    ck.add_argument("--no-causes", action="store_true", help="不读待审原因码（产物没有 seed_admit 时自动跳过）")
    ck.add_argument("--allow-incomplete", action="store_true", help="有检查没跑成（缺 torch／权重等）也照出报告：结论不完整（缺省报错，待办 #11）")
    ck.add_argument("--allow-no-image", action="store_true", help="没拉原图（列无图）也照跑：看图类检查整列跳过、结论不完整（缺省拒跑，T29）")
    ck.add_argument("--montage", type=int, default=60, help="缩略图最多几列")
    ck.add_argument("--recall", default="", help="召回尺子 TSV（guji seg ruler 出的），量各检查的查全")
    ck.add_argument("--out", default="", help="报告目录（缺省 ./seg-check）")
    ck.add_argument("--job", action="store_true",
                    help="任务单用：要看的列在前、计数与结论压最后（任务库只留输出尾巴），有要处理的列也退出 0")

    rl = ss.add_parser("ruler", help="中心库人修过的列（manual-cells、column-slots、抬头、拖线、solo-notes）＋第一次写的时间")
    rl.add_argument("books", nargs="*", help="只要这些册（缺省全部）")
    rl.add_argument("-w", "--workspace", default=None)
    rl.add_argument("--out", default="seg-ruler.tsv")

    ps = ss.add_parser("pins-stale", help="钉子（manual-cells）的上游列图变了没有：stale＝列图几何变了、坐标必须重核（退出 3）；maybe＝只是 column_warp 指纹变了；另报「未生效」＝钉子改了而该页 row_segment 没重跑")
    ps.add_argument("books", nargs="*", help="只查这些册（缺省全部 active 钉子）")
    ps.add_argument("-w", "--workspace", default=None)
    ps.add_argument("--products", default="", help="产物根（缺省工作区 products；候选包 pack fetch --to 的目录）")

    pb = ss.add_parser("pins-backfill-geom", help="一次性：给没记几何底的老钉子补 geom（只补列窗与钉子当时的底一致的；缺省只列，--write 才写）")
    pb.add_argument("books", nargs="*", help="只补这些册（缺省全部 active 钉子）")
    pb.add_argument("-w", "--workspace", default=None)
    pb.add_argument("--products", default="", help="产物根（缺省工作区 products）")
    pb.add_argument("--write", action="store_true", help="写回 manual-cells 分片（之后 guji db sync）")

    pr = ss.add_parser("pins-recheck", help="无几何底的老钉子在现行列图上逐条核（生效、在图内、不压墨、不跨两字、格外无墨）：全过补 geom（--write），不过的列清单重钉（退出 3）")
    pr.add_argument("books", nargs="+", help="册 id（全唐文→史記→脉经；殿本冻结不动）")
    pr.add_argument("-w", "--workspace", default=None)
    pr.add_argument("--products", default="", help="产物根（缺省工作区 products）")
    pr.add_argument("--cache", default="", help="列图缓存根（缺省工作区 cache）")
    pr.add_argument("--no-judge", action="store_true", help="不加载 U-Net 归属裁判（压墨只当提示）")
    pr.add_argument("--write", action="store_true", help="给通过的钉子补底写回 manual-cells 分片（之后 guji db sync）")

    pm = ss.add_parser("premain", help="标 main 前的硬检查（绝对、不比旧 main）：格高≥1.6倍、格数少于整理本字数、判空却有墨；命中退出 3，不许标 main")
    pm.add_argument("books", nargs="+", help="册 id")
    pm.add_argument("--products", default="", help="产物根（缺省取 GUJI 的 products 根；候选包先 guji products pack fetch --to <根>）")
    pm.add_argument("--allow", default="", help="放行清单 TSV：册\t页\t列[\t原因]（页、列可写 *），看过图确认无害的列")
    pm.add_argument("--pages", default="", help="只查这些页")
    pm.add_argument("--out", default="", help="命中清单 TSV 输出（缺省不写）")

    au = ss.add_parser("audit", help="首跑出口自检（标 main 前）：列首尾截字、all_cut 并格、wide_col、seam、T3、premain、cut-gate≥0.8 一次跑完，出分档报告＋叠框图；"
                       "有 P0 命中报「不建议标 main」（不硬拦，--strict 才退出 3）；零命中与没扫分开写（P0-G）")
    au.add_argument("books", nargs="+", help="册 id")
    au.add_argument("-w", "--workspace", default="", help="书的工作区（缺省取 GUJI_WORKSPACE）")
    au.add_argument("--products", default="", help="产物根（缺省取 GUJI 的 products 根；候选包先 guji products pack fetch --to <根>）")
    au.add_argument("--images", default="", help="原图根（<根>/<册>/<页>.png；缺省 <工作区>/data_full）")
    au.add_argument("--pages", default="", help="只查这些页")
    au.add_argument("--scanners", default="", help="逗号分隔，缺省全部：tail_overrun,unboxed,straddle,all_cut,wide_col,seam,t3,premain,cellq")
    au.add_argument("--allow", default="", help="premain 放行清单 TSV（同 seg premain --allow）")
    au.add_argument("--out", default="", help="报告目录（缺省 <工作区>/seg-audit/<UTC 时间>）：report.md、hits.tsv、summary.json、overlay/")
    au.add_argument("--overlays", type=int, default=40, help="最多出几张叠框图（P0 优先；0＝不出）")
    au.add_argument("--cv-root", default="", help="cv 仓根（要 scripts/cellq_scan.py；缺省找 GUJI_CV_ROOT、已装 cv、/opt/guji-cv-seed）")
    au.add_argument("--cells-tsv", default="", help="pending-stats 的 cells.tsv：给了就按本次 cellq 算待审里的切分类占比（P-SEG／P-MISS）")
    au.add_argument("--common3", action="store_true", help="另跑 seg check，出共性病三项列数（字块过高／格高离群／对位串错，P1 前后对照）；要原图与 cv 筛查依赖")
    au.add_argument("--common3-from", default="", help="不重跑，直接读已有 seg check 的 列清单.tsv 算共性病三项")
    au.add_argument("--strict", action="store_true", help="有 P0 命中退出 3（缺省只报告，退出 0；一页都没读到永远退出 2）")

    rc = ss.add_parser("reconcile", help="待审切分类 ↔ seg check 列清单按列对账：盲区（待审标切分、seg check 没报）、放行漏（seg check 报了、该列无待审）、别的原因压着；只读")
    rc.add_argument("book", help="册 id")
    rc.add_argument("--check", required=True, help="guji seg check 的输出目录（里面要有列清单.tsv）")
    rc.add_argument("--pending", default="", help="guji pending ls <册> --json --state open 的输出文件（缺省现取，要 -w）")
    rc.add_argument("-w", "--workspace", default=None)
    rc.add_argument("--out", default="", help="对账表输出目录（缺省写进 --check 目录）")

    ag = ss.add_parser("align-gate", help="2b 出口的整页／整列对不上闸：命中 S01／S02 的页列再看切分证据，分「对位缺·切分无恙」和「疑切分」；缺省只报告，--block 才对疑切分退出 3")
    ag.add_argument("books", nargs="+", help="册 id")
    ag.add_argument("--products", default="", help="已取好的产物根（给了就直接读，不取包）")
    ag.add_argument("--pack", default="main", help="不给 --products 时取哪个包：缺省 main＝各册 ★main 包；要复现老问题写包标签（只适用于一次一册）")
    ag.add_argument("-w", "--workspace", default="", help="工作区（取包用；缺省 GUJI_WORKSPACE）")
    ag.add_argument("--top-score", type=float, default=0.96, help="好证据：库首位分下限（缺省 0.96）")
    ag.add_argument("--ok-share", type=float, default=0.8, help="一页（列）里好证据格占比下限（缺省 0.8）")
    ag.add_argument("--legacy", action="store_true", help="复现旧判据（读字分当切分好证据），只作前后对照")
    ag.add_argument("--block", action="store_true", help="有疑切分的页列就退出 3（缺省只报告）")
    ag.add_argument("--out", default="", help="明细 TSV 输出（缺省不写）")

    hg = ss.add_parser("hardgate", help="出待审页／字审页前的切分硬闸：按最终产物 col_exact≥0.95、pinned_exact 100%、seg check 无未处置列、≥1 倍放大复核；不带 --record 只复核（不过退出 3）")
    hg.add_argument("book", help="册 id")
    hg.add_argument("--record", action="store_true", help="记证据（数字由评测方给）；再复核")
    hg.add_argument("--pack", default="", help="（--record）最终产物包标签")
    hg.add_argument("--col-exact", type=float, default=None, help="（--record）cut-2d 未钉列 col_exact")
    hg.add_argument("--pinned-exact", type=float, default=None, help="（--record）cut-2d 钉列 pinned_exact")
    hg.add_argument("--seg-check", default="", help="（--record）seg check 输出目录（或 列清单.tsv）：数需看图而未放行的列")
    hg.add_argument("--allow", default="", help="（--record）放行清单 TSV，同 seg premain")
    hg.add_argument("--zoom", type=float, default=None, help="（--record）放大复核倍率（要 ≥1）")
    hg.add_argument("--zoom-note", default="", help="（--record）逐格复核证据一句话（哪几页哪几格、看了什么）")
    hg.add_argument("--by", default="", help="（--record／--record-detectors）谁复核的")
    hg.add_argument("--record-detectors", action="store_true",
                    help="记检测函数口径证据（用户 12-18：不随机抽，用检测函数筛可疑列；要工作区 seg-hardgate/cq/<册>.tsv 的 cut-gate 全册扫描）")
    hg.add_argument("--from-audit", default="", metavar="DIR",
                    help="从 seg audit 输出目录记检测函数口径证据（整册、带 cellq）：P0 要么列进 --allow 要么修掉重扫；配 --pack")
    hg.add_argument("--cq-scanned", type=int, default=0, help="（--record-detectors）cut-gate 扫描的格数")
    hg.add_argument("--cq-min", type=float, default=0.3, help="（--record-detectors）cut-gate 扫描下限（缺省 0.3，要 ≤0.5）")
    hg.add_argument("--cq-hits", type=int, default=None, help="（--record-detectors）cut-gate≥0.5 的格数")
    hg.add_argument("--detector", action="append", default=[], metavar="名=扫了的列数或all/命中/已处置",
                    help="（--record-detectors）其余检测函数，可重复，如 tail_overrun=1800/68/68；扫了的数写 0＝没扫（不过）")
    hg.add_argument("--open-hits", type=int, default=0, help="（--record-detectors）命中而未处置的列数（要 0）")
    hg.add_argument("--look-note", default="", help="（--record-detectors／--from-audit）命中列的看图结论")
    hg.add_argument("-w", "--workspace", default="", help="工作区（缺省 GUJI_WORKSPACE）")

    gt = ss.add_parser("gate", help="标 main 前的切分不回退闸：比新旧两份 seg check，回退或新页级错退出 3，出切分未定清单")
    gt.add_argument("new", help="候选包的 guji seg check 输出目录（或其 列清单.tsv）")
    gt.add_argument("--base", required=True, help="现役 main 的 guji seg check 输出目录（同样页范围、同样开关）")
    gt.add_argument("--ledger", default="", help="切分根因台账 TSV（ai-team domain/CV/A22/切分根因台账.tsv）")
    gt.add_argument("--book", default="", help="台账里的书名（殿本／史記／全唐文…），给了 --ledger 必给")
    gt.add_argument("--page-cols", type=int, default=4, help="一页几列结构列且过半算页级错（缺省 4）")
    gt.add_argument("--new-label", default="", help="候选包标签，写进报告")
    gt.add_argument("--base-label", default="", help="现役 main 包标签，写进报告")
    gt.add_argument("--out", default="seg-gate", help="输出目录（gate.md、gate.json、切分未定.tsv）")
    gt.add_argument("--nonbody-yaml", nargs="*", default=[], help="册 yaml（文件名＝册号，如 books/10.yaml）：里面 page_kinds "
                    "声明的 roster／table／cover 页上的结构列不挡，单列「非正文页」（round-check 自动带）")
    gt.add_argument("--allow", default="", help="看图放行清单 TSV（与 seg premain --allow 同一份：册\t页\t列[\t原因]，册页列都写死；写 * 的行闸不认）："
                    "里面的回退列不算回退，单列「看图放行」，仍进切分未定.tsv；只写 ≥1× 原图带邻格看过确认没切坏的列")
    gt.add_argument("--resourced", nargs="*", default=[], help="换图页 册:页（可 册:起-止、逗号连写）：候选包原图与对照包不同、"
                    "无可比基线，上面的结构列不算回退（页级错照挡）；round-check 按两包 _raw_index.json 自动带")


def cmd_seg(args) -> None:
    if args.seg_cmd == "pin":
        _cmd_pin(args)
    elif args.seg_cmd == "check":
        _cmd_check(args)
    elif args.seg_cmd == "ruler":
        _cmd_ruler(args)
    elif args.seg_cmd == "gate":
        _cmd_gate(args)
    elif args.seg_cmd == "premain":
        _cmd_premain(args)
    elif args.seg_cmd == "align-gate":
        _cmd_align_gate(args)
    elif args.seg_cmd == "reconcile":
        _cmd_reconcile(args)
    elif args.seg_cmd == "pins-stale":
        _cmd_pins_stale(args)
    elif args.seg_cmd == "pins-backfill-geom":
        _cmd_pins_backfill(args)
    elif args.seg_cmd == "pins-recheck":
        _cmd_pins_recheck(args)
    elif args.seg_cmd == "pins-lint":
        _cmd_pins_lint(args)
    elif args.seg_cmd == "model-cuts":
        _cmd_model_cuts(args)
    elif args.seg_cmd == "model-check":
        _cmd_model_check(args)
    elif args.seg_cmd == "unpin":
        _cmd_unpin(args)
    elif args.seg_cmd == "hardgate":
        _cmd_hardgate(args)
    elif args.seg_cmd == "audit":
        _cmd_audit(args)


def _cmd_hardgate(args) -> None:
    from . import seg_hardgate as hg, seg_premain
    ws = _use_ws(args)
    if not ws:
        raise SystemExit("❌ 要工作区：-w 或 GUJI_WORKSPACE")
    if args.from_audit:
        if not args.pack:
            raise SystemExit("❌ --from-audit 要配 --pack <扫的是哪个包>")
        ev = hg.record_from_audit(ws, args.book, args.from_audit, pack=args.pack, allow=seg_premain.load_allow(args.allow or None),
                                  look_note=args.look_note, by=args.by)
        if ev["open_cols"]:
            print(f"未处置的 P0 列 {len(ev['open_cols'])}：" + "、".join(ev["open_cols"][:20]))
    elif args.record_detectors:
        dets = []
        for x in args.detector:
            name, _, v = x.partition("=")
            try:
                a_, b_, c_ = v.split("/")
                sc = True if a_ == "all" else int(a_)      # all＝整册都扫了（不知道确切列数时写，别编数字）
                hits, handled = int(b_), int(c_)
            except ValueError:
                raise SystemExit(f"❌ --detector 要 名=扫了(数字或 all)/命中/已处置：{x!r}")
            dets.append({"name": name, "scanned": sc, "hits": hits, "handled": handled})
        hg.record_detectors(ws, args.book, pack=args.pack, cq_scanned_cells=args.cq_scanned, cq_min=args.cq_min, cq_hits=args.cq_hits,
                            detectors=dets, open_hits=args.open_hits, look_note=args.look_note, by=args.by)
    elif args.record:
        hg.record(ws, args.book, pack=args.pack, col_exact=args.col_exact, pinned_exact=args.pinned_exact,
                  seg_check_dir=args.seg_check or None, allow=seg_premain.load_allow(args.allow or None),
                  zoom=args.zoom, zoom_note=args.zoom_note, by=args.by)
    ok, lines = hg.check(ws, args.book)
    print("\n".join(lines))
    print(f"seg hardgate：册 {args.book} " + ("过，可出字审页" if ok else "没过，不出字审页"))
    raise SystemExit(0 if ok else 3)


def _cmd_pins_lint(args) -> None:
    """手改 items.jsonl 的校验入口（ZM 12-03）：手改绕过了 seg pin 的检查，推库前跑这个。"""
    from . import seg_pin as sp
    _use_ws(args)
    path = Path(args.items) if args.items else sp.items_path()
    if not path.exists():
        print(f"❌ 没有 {path}", file=sys.stderr)
        raise SystemExit(2)
    fmt: list[str] = []
    try:
        from ._cv import check_manual_cells
        fmt = check_manual_cells(path)
    except Exception as e:  # noqa: BLE001 —— cv 太旧或取不到：只跑本仓的结构检查
        print(f"⚠️ 没跑 cv 的格式检查（{e}）", file=sys.stderr)
    want = [t for t in args.targets if t]

    def picked(r: dict) -> bool:
        if not want:
            return True
        a = r.get("anchor") or {}
        rid = str(r.get("id") or "")
        return any(t in (rid, str(a.get("book")), rid.split(":")[0]) for t in want)

    rows = []
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            r = json.loads(line)
        except ValueError:
            continue   # cv 那边已报「不是 JSON」
        if r.get("status") == "active" and picked(r):
            rows.append((n, r))
    if want and not rows:
        print(f"❌ {path} 里没有对上 {'、'.join(want)} 的 active 钉子（册名照 id 写，如 35、vol01、035）", file=sys.stderr)
        raise SystemExit(2)
    # cv 的格式检查查整个文件：只留选中的行；人工钉空位（kind=blank，manager #1671）、單行小注（jiazhu_solo，MJ 12-04）
    # cv row_segment 照 kind 原样套，旧 cv 的 check_manual_cells 不认（blank 自 cv #2589、solo 自 cv #2664 认），单列成提示不算错
    import re
    picked_lines = {n for n, _ in rows}
    blank_kind = [x for x in fmt if "kind='blank'" in x or "kind='jiazhu_solo'" in x]
    fmt = [x for x in fmt if x not in blank_kind]
    if want:
        fmt = [x for x in fmt if not (m := re.match(r"第 (\d+) 行", x)) or int(m.group(1)) in picked_lines]
        blank_kind = [x for x in blank_kind if (m := re.match(r"第 (\d+) 行", x)) and int(m.group(1)) in picked_lines]
    for x in blank_kind:
        print(f"   提示 格式：{x}（cv 切分认，本机 cv 的格式检查还不认，不算错；升 cv 后消失）")
    n_err = 0
    for line_no, r in rows:
        errs, hints = sp.lint_item(r)
        n_err += bool(errs)
        for e in errs:
            print(f"❌ 第 {line_no} 行（{r.get('id')}）：{e}")
        for h in hints:
            print(f"   提示 第 {line_no} 行（{r.get('id')}）：{h}")
    for p in fmt:
        print(f"❌ 格式：{p}")
    bad = n_err + len(fmt)
    print(f"seg pins-lint {path}：查 {len(rows)} 条 active 钉子，结构有错 {n_err} 条、格式问题 {len(fmt)} 处"
          + ("，改好再 db sync" if bad else "，通过"), file=sys.stderr)
    raise SystemExit(3 if bad else 0)


def _cmd_pins_backfill(args) -> None:
    from . import seg_pin as sp
    _use_ws(args)
    store = None
    if args.products:
        from ._cv import ProductStore
        store = ProductStore(Path(args.products))
    path = sp.items_path()
    items = [r for r in sp.read_items(path) if r.get("status") == "active"
             and (not args.books or (r.get("anchor") or {}).get("book") in args.books)]
    done = 0
    print("钉子\t结果")
    for r in items:
        new, why = sp.backfill_geom(r, store)
        if new is None:
            print(f"{r.get('id')}\t不补：{why}")
            continue
        done += 1
        print(f"{r.get('id')}\t补 geom")
        if args.write:
            sp.write_item(path, new)
    print(f"共 {len(items)} 条，可补 {done} 条" + ("，已写回（记得 guji db sync）" if args.write and done else
                                              ("；加 --write 写回" if done else "")), file=sys.stderr)


def _cmd_pins_stale(args) -> None:
    from . import seg_pin as sp
    from ._cv import ProductStore, page_key
    from ._cv import steps as _s  # noqa: F401 —— 注册产物种类
    from .seg_pin_recheck import effective
    _use_ws(args)
    store = ProductStore(Path(args.products)) if args.products else ProductStore()
    items = [r for r in sp.read_items(sp.items_path()) if r.get("status") == "active"
             and (not args.books or (r.get("anchor") or {}).get("book") in args.books)]
    n = {"ok": 0, "stale": 0, "maybe": 0, "unknown": 0}
    idle = 0
    pages: dict = {}
    print("钉子\t状态\t说明")
    for r in items:
        st, why = sp.basis_status(r, store)
        n[st] += 1
        # 钉子改了而该页 row_segment 没重跑（GM2 11-26）：比产物这一列与钉子的格，不比时间（取包会改时间）
        a = r.get("anchor") or {}
        k = (a.get("book"), int(a.get("page")))
        if k not in pages:
            try:
                pages[k] = store.read(k[0], "row_segment", page_key(k[1]), "cells")
            except Exception:  # noqa: BLE001
                pages[k] = None
        pc = pages[k]
        eff = ""
        if pc is not None:
            ok, ewhy = effective((r.get("expected") or {}).get("cells") or [],
                                 next((c for c in pc.columns if c.col == int(a.get("col"))), None))
            if not ok:
                idle += 1
                eff = f"未生效：{ewhy}，需重跑 {a.get('book')} p{a.get('page')}"
        if st != "ok" or eff:
            print(f"{r.get('id')}\t{st}{'＋未生效' if eff else ''}\t" + "；".join(x for x in (why, eff) if x))
    print(f"共 {len(items)} 条：" + "、".join(f"{k} {v}" for k, v in n.items() if v)
          + (f"；未生效 {idle} 条（钉子改了而该页没重跑）" if idle else ""), file=sys.stderr)
    if n["stale"]:
        print("stale 的钉子坐标对不上现在的列图：guji seg pin <册:页:列> 重起稿看叠框图、重写（--write 会记新底）", file=sys.stderr)
        raise SystemExit(3)


def _cmd_pins_recheck(args) -> None:
    from . import seg_pin as sp
    from . import seg_pin_recheck as rc
    from ._cv import ImageCache, ProductStore
    _use_ws(args)
    store = ProductStore(Path(args.products)) if args.products else ProductStore()
    cache = ImageCache(Path(args.cache)) if args.cache else ImageCache()
    judge = None
    if not args.no_judge:
        try:
            from ._cv import get_judge
            judge = get_judge()
        except Exception:  # noqa: BLE001
            judge = None
    path = sp.items_path()
    items = [r for r in sp.read_items(path) if rc.needs_recheck(r)
             and (r.get("anchor") or {}).get("book") in args.books]
    n = {"ok": 0, "fail": 0, "skip": 0}
    print("钉子\t结果\t说明")
    for r in items:
        res = rc.recheck_item(r, store, cache, judge)
        n[res.status] += 1
        note = "；".join(res.problems or [])
        if res.hints:
            note += ("；" if note else "") + "提示：" + "；".join(res.hints)
        print(f"{res.id}\t{ {'ok': '通过、补底', 'fail': '不过、要人核或重钉', 'skip': '没核'}[res.status] }\t{note}")
        if res.status == "ok" and args.write:
            sp.write_item(path, res.item)
    print(f"共 {len(items)} 条没记几何底的钉子：通过 {n['ok']}、不过 {n['fail']}、没核 {n['skip']}"
          + ("，通过的已补底（记得 guji db sync）" if args.write and n["ok"] else ("；加 --write 给通过的补底" if n["ok"] else ""))
          + ("；不过的用 guji pipeline seg pin <册:页:列> 重钉" if n["fail"] else ""), file=sys.stderr)
    if n["fail"]:
        raise SystemExit(3)


def _cmd_reconcile(args) -> None:
    import argparse
    import contextlib
    import io
    from . import cli_pending, seg_reconcile
    pj = args.pending
    if not pj:
        ns = argparse.Namespace(book=args.book, workspace=args.workspace, data=None, text_id=None, chapter=None,
                                action="ls", state="open", json=True, by="", refs=[])
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            cli_pending.cmd_pending(ns)
        tmp = Path(args.check) / "_pending_open.json"
        tmp.write_text(buf.getvalue(), encoding="utf-8")
        pj = str(tmp)
    print(seg_reconcile.run(args.book, pj, args.check, args.out or None))


def _cmd_premain(args) -> None:
    from . import seg_check, seg_premain
    if args.products:
        root = Path(args.products)
    else:
        from ._cv import products_root
        root = Path(products_root())
    read: dict = {}
    rows = seg_premain.run(args.books, root, seg_premain.load_allow(args.allow or None),
                           seg_check.parse_pages(args.pages) if args.pages else None, read=read)
    for b, (d, n) in read.items():
        print(f"seg premain：读了 {d}：{n} 页")
    empty = [b for b, (_, n) in read.items() if n == 0]
    if empty:
        print(f"❌ seg premain：{'、'.join(empty)} 一页都没读到（包根 {root} 下没有 <册>/cell_shrink/p*.json；读错包根、册名对不上或包没取下来）——不能算通过", file=sys.stderr)
        raise SystemExit(2)
    try:                                    # 列首缺字（口径 F，只告警不拦）：首次出书没有书文，用候选包字序对参校本（GM2 12-24）
        from .ops import head_gap_report as HG
        from .datastore.pull import workspace_id
        _ws_dir = os.environ.get("GUJI_WORKSPACE")
        for b in args.books:
            doc = HG.pack_char_doc(root, b)
            if not _ws_dir or doc is None:
                print(f"seg premain：{b} 列首缺字：未核（{'没有工作区 GUJI_WORKSPACE' if not _ws_dir else '候选包没有 char_decide、也没有书文'}）")
            else:
                print(f"seg premain：{b} " + HG.head_gap_line(HG.head_gap_check(doc, workspace_id(Path(_ws_dir)), b)) + "（用候选包字序，未放行格按 □）")
    except Exception as _e:                 # noqa: BLE001
        print(f"seg premain：列首缺字：未核（{type(_e).__name__}: {_e}）")
    if args.out:
        Path(args.out).write_text("册\t页\t列\t类\t说明\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows), encoding="utf-8")
    for r in rows:
        print(f"{r[0]}:{r[1]}:{r[2]}\t{r[3]}\t{r[4]}")
    n = len({(r[0], r[1], r[2]) for r in rows})
    print(f"seg premain：{'、'.join(args.books)} 命中 {len(rows)} 条（{n} 列）" + ("，不许标 main；看图确认无害的列写进 --allow 清单" if rows else "，通过"))
    raise SystemExit(3 if rows else 0)


def _cmd_audit(args) -> None:
    import datetime
    from . import seg_audit as SA, seg_check, seg_premain
    ws = _use_ws(args) or Path(".").resolve()
    if args.products:
        root = Path(args.products)
    else:
        from ._cv import products_root
        root = Path(products_root())
    scanners = tuple(x for x in args.scanners.split(",") if x) or SA.SCANNERS
    bad = [x for x in scanners if x not in SA.SCANNERS]
    if bad:
        raise SystemExit(f"❌ seg audit：不认识的扫描器 {bad}（有：{','.join(SA.SCANNERS)}）")
    out = Path(args.out) if args.out else ws / "seg-audit" / datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out.mkdir(parents=True, exist_ok=True)
    images = Path(args.images) if args.images else ws / "data_full"
    pages = seg_check.parse_pages(args.pages) if args.pages else None
    res = SA.audit(args.books, root, ws, images=images, scanners=scanners, pages=pages, allow=seg_premain.load_allow(args.allow or None),
                   cv_root=args.cv_root or None, workdir=out, cq_pages=args.pages)
    res["pages_filter"] = args.pages
    empty = [v for v in args.books if all(c["status"] == "skipped" for c in res["coverage"][v].values())]
    if empty:
        print(f"❌ seg audit：{'、'.join(empty)} 的扫描器全部没扫成（读错包根 {root}、册名对不上或包没取下来）——不能算通过", file=sys.stderr)
        for v in empty:
            for s_, c in res["coverage"][v].items():
                print(f"   {v} {s_}：{c['why']}", file=sys.stderr)
        raise SystemExit(2)
    split = None
    if args.cells_tsv:
        from . import pending_stats as PS
        rows = PS.read_cells_tsv(Path(args.cells_tsv))
        PS.attach_cq(rows, PS.load_cq(out, args.books))
        split = PS.seg_split([r for r in rows if PS.vol_key(r["vol"]) in {PS.vol_key(v) for v in args.books}])
    if args.common3_from or args.common3:
        lst = Path(args.common3_from) if args.common3_from else None
        if lst is None:
            seg_check.run(args.books, out / "common3", pages=pages, causes=False, defect=False, ws=ws, allow_incomplete=True)
            lst = out / "common3" / "列清单.tsv"
        res["common3"] = SA.common3_counts(SA.read_col_list(lst))
    overlays = SA.render_overlays(res, root, images, out, limit=args.overlays) if args.overlays else []
    SA.write_outputs(res, args.books, out, overlays, split)
    p0 = [h for h in res["hits"] if h.tier == SA.P0]
    p1 = [h for h in res["hits"] if h.tier == SA.P1]
    skipped = sorted({f"{v}:{s_}" for v, d in res["coverage"].items() for s_, c in d.items() if c["status"] == "skipped"})
    print(f"seg audit：{'、'.join(args.books)}：P0 {len(p0)} 条（{len({(h.vol, h.page, h.col) for h in p0})} 列）、P1 {len(p1)} 条 → {out}/report.md")
    if skipped:
        print(f"⚠ 没扫（不是零命中）：{'、'.join(skipped)}（原因见报告「覆盖」表）")
    if p0:
        print("✗ 不建议标 main：P0 命中见报告；看图确认后钉子／修算法，无害的 premain 列写进 --allow")
    else:
        print("✓ 无 P0 命中" + ("（但有没扫的项，不能当全过）" if skipped else ""))
    raise SystemExit(3 if (p0 and args.strict) else 0)


def _cmd_align_gate(args) -> None:
    from . import seg_align_gate as ag
    import os
    import tempfile
    from . import round_check as rc
    read: dict = {}
    if args.products and args.pack != "main":
        raise SystemExit(f"❌ align-gate：--products（读 {args.products} 下现成的包）与 --pack {args.pack}（取老包）不能同给，"
                         "否则 --pack 被悄悄忽略、读的不是你要复现的那个包")
    if args.products:
        rows = ag.run(args.books, Path(args.products), args.top_score, args.ok_share, read=read, legacy=getattr(args, 'legacy', False))
        where = {b: str(Path(args.products) / b) for b in args.books}
    else:
        ws = args.workspace or os.environ.get("GUJI_WORKSPACE") or ""
        if not ws:
            raise SystemExit("❌ 取包要工作区：-w 或 GUJI_WORKSPACE（或直接给 --products）")
        if args.pack != "main" and len(args.books) != 1:
            raise SystemExit("❌ --pack 给了包标签就只能一次查一册")
        rows = []
        where = {}
        with tempfile.TemporaryDirectory(prefix="align-gate-") as td:
            for b in args.books:
                got = rc._fetch(b, args.pack, ws, Path(td))
                print(f"align-gate：{b} 读包 {got}")
                rows += ag.run([b], Path(td), args.top_score, args.ok_share, read=read, legacy=getattr(args, 'legacy', False))
                where[b] = f"包 {got}"
    for b in args.books:
        print(f"align-gate：读了 {where.get(b, b)}：{read.get(b, 0)} 格")
    nothing = [b for b in args.books if not read.get(b)]
    if nothing:
        print(f"❌ align-gate：{'、'.join(nothing)} 一格都没读到（读了 {'；'.join(where.get(b, b) for b in nothing)}；读错包根、册名对不上或包没取下来）——不能算通过", file=sys.stderr)
        raise SystemExit(2)
    if args.out:
        Path(args.out).write_text("册\t类\t页或列\t格数\t好证据格\t占比\t判定\t格\n" + "".join(
            "\t".join(map(str, [r["book"], r["kind"], r["key"], r["n"], r["n_ok"], r["share"], r["verdict"], " ".join(r["cells"][:30])])) + "\n"
            for r in rows), encoding="utf-8")
    sus = [r for r in rows if r["verdict"] == "疑切分"]
    for r in rows:
        print(f"{r['book']} {r['kind']} {r['key']}：{r['n']} 格，好证据 {r['n_ok']}（{r['share']:.0%}）→ {r['verdict']}")
    print(f"seg align-gate：{'、'.join(args.books)} 命中 {len(rows)} 处，疑切分 {len(sus)} 处，其余（未对位·待审／对位缺·切分无恙／空位格）{len(rows) - len(sus)} 处"
          + ("；疑切分的先看图修切分，对位缺的钉整理本页（page_pins）" if rows else ""))
    raise SystemExit(3 if (args.block and sus) else 0)


def _cmd_gate(args) -> None:
    from . import seg_gate
    text, code = seg_gate.run(Path(args.new), Path(args.base), Path(args.out),
                              ledger_path=Path(args.ledger) if args.ledger else None, page_cols=args.page_cols,
                              new_label=args.new_label, base_label=args.base_label, book=args.book,
                              nonbody=seg_gate.read_nonbody([Path(f) for f in args.nonbody_yaml]),
                              resourced=seg_gate.parse_resourced(args.resourced),
                              allow_path=Path(args.allow) if args.allow else None)
    print(text)
    raise SystemExit(code)


def _use_ws(args) -> Path | None:
    import os
    if args.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).resolve())
    w = os.environ.get("GUJI_WORKSPACE")
    return Path(w) if w else None


def _cmd_check(args) -> None:
    from . import seg_check as sc
    ws = _use_ws(args)
    cfg = sc.book_config(ws)
    try:
        skip = sc.parse_skip(",".join(f"{v}:{p}" for v, ps in (cfg.get("skip") or {}).items()
                                      for p in str(ps).split(",") if p.strip()))
        for v, ps in sc.parse_skip(args.skip).items():
            skip.setdefault(v, set()).update(ps)
    except ValueError as e:
        print(f"❌ {e}", file=sys.stderr)
        raise SystemExit(2)
    head = args.head_pages if args.head_pages is not None else int(cfg.get("head_pages") or 0)
    text, code = sc.run(args.books, Path(args.out or "seg-check"), pages=sc.parse_pages(args.pages) or None,
                        skip=skip, head_pages=head, cell_checks=not args.no_cell, causes=not args.no_causes,
                        montage_limit=args.montage, ruler_tsv=Path(args.recall) if args.recall else None,
                        defect=not args.no_defect, ws=ws, allow_no_image=args.allow_no_image, allow_incomplete=args.allow_incomplete)
    if args.job:
        print(sc.job_text(text))
        raise SystemExit(0)
    print(text)
    raise SystemExit(code)


def _cmd_ruler(args) -> None:
    import csv

    from . import seg_check as sc
    _use_ws(args)
    rows = sc.ruler_rows(args.books or None)
    with open(args.out, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["book", "page", "col", "source", "status", "ts"], delimiter="\t")
        w.writeheader()
        w.writerows(rows)
    import collections
    cnt = collections.Counter(r["source"] for r in rows)
    print(f"{args.out}：{len(rows)} 列（" + "，".join(f"{k} {v}" for k, v in cnt.most_common()) + "）")


_UNPIN_SHARDS = {"manual-cells": None, "column-slots": "char-segmentation/column-slots"}


def _cmd_unpin(args) -> None:
    import os

    from . import seg_pin as sp
    if args.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).resolve())
    if args.write and not args.why.strip():
        print("❌ --write 要给 --why（写进 history）", file=sys.stderr)
        raise SystemExit(2)
    from ._cv import verdicts_root
    paths = {"manual-cells": sp.items_path(),
             "column-slots": Path(verdicts_root()) / _UNPIN_SHARDS["column-slots"] / "items.jsonl"}
    shard = getattr(args, "shard", "all")
    kinds = list(paths) if shard == "all" else [shard]
    try:
        targets = [sp.parse_target(t) for t in args.targets]
    except sp.PinError as e:
        print(f"❌ {e}", file=sys.stderr)
        raise SystemExit(2)
    ids = [f"{b}:{p}:{c}" for b, p, c in targets]
    from . import model_cuts as mcu
    pages: dict[str, set[int]] = {}
    done = 0
    for kind in kinds:
        path = paths[kind]
        rows = sp.read_items(path)
        for (b, pg, _c), i in zip(targets, ids):
            row = next((r for r in rows if r.get("id") == i), None)
            tag = kind + ("（模型钉）" if kind == "manual-cells" and row and mcu.is_model_pin(row) else "")
            if row is None:
                if getattr(args, "shard", "all") != "all":
                    print(f"{i}\t{tag} 没有这条钉子")
            elif row.get("status") != "active":
                print(f"{i}\t{tag} 已是 {row.get('status')}，不动")
            else:
                done += 1
                pages.setdefault(b, set()).add(int(pg))
                print(f"{i}\t{tag} 停用（active → retired）")
                if args.write:
                    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                    hist = list(row.get("history") or []) + [{"ts": ts, "change": "retired", "why": args.why}]
                    sp.write_item(path, {**row, "status": "retired", "history": hist})
    if not done:
        print(f"共 {len(ids)} 条，没有可停用的（没有这条 id 或已不是 active）", file=sys.stderr)
        return
    aff = "；".join(f"{b} 第 {','.join(map(str, sorted(ps)))} 页" for b, ps in sorted(pages.items()))
    msg = f"共 {len(ids)} 条，可停用 {done} 条；影响：{aff}；要从 row_segment 起重跑这些页（steps.from=row_segment，pages=上面的页）才生效。"
    if args.write:
        msg += "已写回（只改 status、加 history，原钉没删）。下一步：guji db pull --force 后 GUJI_ACTOR=<你> guji db sync，推完读回；再按新列号 guji seg pin 重钉"
    else:
        msg += "现在是干跑，没写；加 --write --why \"…\" 写回。"
    print(msg, file=sys.stderr)


def _cmd_pin(args) -> None:
    import os

    from . import seg_pin as sp
    if args.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).resolve())
    try:
        book, page, col = sp.parse_target(args.target)
        try:
            d, prev = sp.draft_from_data(book, page, col)
        except sp.PinError:
            if not args.edits or args.edits[0][0] != "ys":
                raise
            raise sp.PinError("没有现行产物时 --ys 也要本列内容宽：先 products pack fetch 本册")
        before = [dict(c) for c in d.cells]
        cells = d.cells
        for e in args.edits:
            cells = sp.apply_edit(cells, e, d.content_x)
        d.cells = cells
        if args.write and not args.why.strip():
            raise sp.PinError("--write 要给 --why（写进 history）")
        item = sp.make_item(d, args.why or "（草稿）", prev)
    except sp.PinError as e:
        print(f"❌ {e}", file=sys.stderr)
        raise SystemExit(2)

    out = Path(args.out or f"seg-pin/{book}-{page}-{col}")
    out.mkdir(parents=True, exist_ok=True)
    (out / "item.json").write_text(json.dumps(item, ensure_ascii=False, indent=1), encoding="utf-8")
    rows = sp.slot_map(before, d.cells)
    (out / "格号对照.tsv").write_text("旧格号\t新格号\t变化\n" + "".join(
        f"{'' if a is None else a}\t{'' if b is None else b}\t{k}\n" for a, b, k in rows), encoding="utf-8")
    png = sp.overlay(d, before, out / "overlay.png")

    # 格式检查（cv 的 check_manual_cells，对单行临时文件）
    from ._cv import check_manual_cells
    tmp = out / "_check.jsonl"
    tmp.write_text(json.dumps(item, ensure_ascii=False) + "\n", encoding="utf-8")
    problems = check_manual_cells(tmp)
    tmp.unlink()

    lint_errs, _ = sp.lint_item(item)
    partial = None
    pcs = sp.product_cells(book, page, col)
    if pcs is not None and not pcs[1]:        # 产物这一列本身就是照钉子切的（已被钉过）没法当基准
        partial = sp.extent_problem(d.cells, pcs[0])
    changed = [r for r in rows if r[2] != "同"]
    print(f"{d.item_id}：起稿自 {d.source}（{len(before)} 格）→ {len(d.cells)} 格；格号有变 {len(changed)} 处")
    print(f"  草稿 {out / 'item.json'}；对照 {out / '格号对照.tsv'}" + (f"；叠框图 {png}" if png else "（没有列图缓存，未出叠框图）"))
    if problems:
        print("❌ 格式不对：\n  " + "\n  ".join(problems), file=sys.stderr)
        raise SystemExit(2)
    for e in lint_errs:
        print(f"  ⚠️ {e}（看叠框图确认是有意的再写）", file=sys.stderr)
    if partial:
        if not (getattr(args, "allow_partial", "") or "").strip():
            print(f"❌ {partial}", file=sys.stderr)
            raise SystemExit(2)
        item.setdefault("history", []).append({"change": "allow-partial", "why": args.allow_partial.strip()})
        print(f"  ⚠️ {partial}（已按 --allow-partial 放行）", file=sys.stderr)
    if not args.write:
        print("  只出草稿；看过叠框图没问题加 --write --why \"…\" 写进数据目录。")
        return
    path = sp.items_path()
    sp.write_item(path, item)
    print(f"✓ 已写 {path}（{'替换' if prev else '新增'} {d.item_id}）。下一步：")
    print(f"  0. 之后若手改 {path}，先 guji seg pins-lint {d.item_id} 再推库")
    print(f"  1. python <cv>/scripts/seg_pins_check.py --book {book} --items {path}   # 沙箱核：静默丢字、人裁失锚、补锚草稿")
    print("  2. guji db pull --force 后 GUJI_ACTOR=<你> guji db sync -w <工作区>          # 推中心库（别人也在写，先拉）")
    print(f"  3. 交单 steps.from=row_segment、pages=\"{page}\"；出包后格号有变按 {out / '格号对照.tsv'} 走 guji swap")


def _cmd_model_cuts(args) -> None:
    import hashlib
    import os

    from . import model_cuts as mcu
    from . import seg_pin as sp
    if args.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).resolve())
    path = sp.items_path()
    pins = {r.get("id"): r for r in sp.read_items(path) if r.get("status") == "active"}
    if args.list:
        for i, r in sorted(pins.items()):
            if mcu.is_model_pin(r):
                print(f"{i}\t{r['input']['cut_source'].get('model')}\t{(r.get('history') or [{}])[-1].get('ts')}")
        return
    if not args.cuts:
        print("❌ 要给切线表", file=sys.stderr)
        raise SystemExit(2)
    if args.write and not (args.only and args.model.strip() and args.why.strip()):
        print("❌ --write 要同时给 --only（看过图的列）、--model、--why", file=sys.stderr)
        raise SystemExit(2)

    if args.alt_table and not args.model.strip():
        print("❌ --alt-table 要同时给 --model（哪一版模型切的；有的页不许用某一版，靠它拦）", file=sys.stderr)
        raise SystemExit(2)

    from ._cv import ColumnMapper, ProductStore, page_key
    from ._cv import steps as _s  # noqa: F401 —— 先注册 Step，store.read 才认得产物种类
    from .colview import merged_windows
    from .datastore.pull import workspace_id
    ws = workspace_id(Path(os.environ.get("GUJI_WORKSPACE") or "."))
    raw = Path(args.cuts).read_bytes()
    table = {r["id"]: r["cells"] for r in (json.loads(l) for l in raw.decode("utf-8").splitlines() if l.strip())}
    ids = args.only or list(table)
    st, out = ProductStore(), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    rows, alt, bad = [], [], 0
    for i in ids:
        try:
            if i not in table:
                raise mcu.CutsError("切线表里没有这一列")
            book, page, col = sp.parse_target(i)
            mcu.check_model_page(args.model, ws, book, page)
            if i in pins and not mcu.is_model_pin(pins[i]) and not (args.replace and args.only):
                raise mcu.CutsError("已有人钉，不动")
            wins = merged_windows(st, book, page_key(page))
            wrec = None if wins is None else wins.column(col)
            if wrec is None:
                raise mcu.CutsError("本机没有这一列的列窗（先 products pack fetch 全步骤）")
            pc = st.read(book, "row_segment", page_key(page), "cells")
            cur = None if pc is None else next((c for c in pc.columns if c.col == col), None)
            if cur is None or not cur.content_x:
                raise mcu.CutsError("现行产物里没有这一列")
            mapper = ColumnMapper.of(wins.page_size[0], wrec)
            before = [{"slot": int(c.slot), "sub": c.sub, "kind": c.kind, "x0": float(c.x0), "x1": float(c.x1),
                       "y0": float(c.y0), "y1": float(c.y1)} for c in cur.cells if c.kind != "blank"]
            cells = mcu.to_cells(table[i], mapper, tuple(cur.content_x), mcu.gap_of(cur), before)
            errs, _ = sp.lint_cells(cells)
            if errs:
                raise mcu.CutsError("；".join(errs))
        except (mcu.CutsError, sp.PinError) as e:
            bad += 1
            rows.append((i, "不转", "", "", str(e)))
            continue
        d = sp.Draft(book, page, col, cells, tuple(cur.content_x), "model")
        stem = f"{book}-{page}-{col}"
        sp.overlay(d, before, out / f"{stem}.png")
        (out / f"{stem}-格号对照.tsv").write_text("旧格号\t新格号\t变化\n" + "".join(
            f"{'' if a is None else a}\t{'' if b is None else b}\t{k}\n" for a, b, k in sp.slot_map(before, cells)), encoding="utf-8")
        alt.append({"vol": book, "page": page, "col": col, "col_h": int(mapper.out_h), "src": f"model:{args.model or '?'}",
                    **({} if cur.border_bottom is None else {"border_bottom": round(float(cur.border_bottom), 1)}), "cells": cells})
        done = "已转"
        if args.write:
            item = sp.make_item(d, args.why, pins.get(i))
            item["label_origin"] = "model"
            item["input"]["cut_source"] = {"kind": "model", "model": args.model, "table_sha": hashlib.sha256(raw).hexdigest()[:16]}
            sp.write_item(path, item)
            done = "已写"
        rows.append((i, done, mcu.counts(before), mcu.counts(cells), ""))
    (out / "转换结果.tsv").write_text("册:页:列\t结果\t现行 整/右/左\t新格表 整/右/左\t不转的原因\n"
                                 + "".join("\t".join(r) + "\n" for r in rows), encoding="utf-8")
    if args.alt_table:
        Path(args.alt_table).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in alt), encoding="utf-8")
    for r in rows:
        print("\t".join(r))
    print(f"共 {len(rows)} 列，转成 {len(rows) - bad}，不转 {bad}；叠框图与对照在 {out}（灰＝现行、红＝模型）", file=sys.stderr)
    if args.write:
        print("下一步：guji seg pins-lint → guji db pull --force 后 guji db sync → 交单 from=row_segment 重放这些页 → 新包再叠图核；"
              "格号有变的列按对照表走 guji swap", file=sys.stderr)


def _cmd_model_check(args) -> None:
    from . import colnet
    from . import seg_model_check as mk
    from ._cv import products_root
    from .datastore.pull import workspace_id
    from .page_leak import raw_image_fn
    from .round_check import _book_yaml, nonbody_pages
    from .seg_check import parse_pages
    if args.workspace:
        os.environ["GUJI_WORKSPACE"] = str(Path(args.workspace).resolve())
    ws = Path(os.environ.get("GUJI_WORKSPACE") or ".")
    book, root, out = workspace_id(ws), Path(args.root or products_root()), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pages = parse_pages(args.pages) or None
    try:
        predict = colnet.load(args.model)
    except (ImportError, colnet.WeightsMissing) as e:
        print(f"❌ 模型用不了：{e}（要装 torch、能连中心库）", file=sys.stderr)
        raise SystemExit(2)
    failed = False
    for vol in args.books:
        if not (root / vol / "cell_shrink").is_dir():
            print(f"❌ {vol}：{root / vol} 里没有 cell_shrink（先 guji products pack fetch）", file=sys.stderr)
            failed = True
            continue
        led = None if args.no_uid else mk.ledger_for(book, vol)
        tiles = {True: [], False: []}
        cuts: list[dict] = []

        def keep(page, col, alarms, gray, model):
            first = [a for a in alarms if a.kind in mk.FIRST]
            if first:
                cuts.append(mk.cuts_row(vol, page, col["col"], model))
            if args.no_sheets:
                return
            tiles[bool(first)].append(mk.tile(col, first or alarms, gray, model, f"{vol} {page}:{col['col']}"))

        pages_out: list = []

        def keep_page(page, hits, gray):
            if not args.no_sheets and any(q["类型"] == mk.WHOLE for q in hits):
                pages_out.append(mk.page_tile(gray, hits, f"{vol} {page}"))

        r = mk.check_volume(root / vol, raw_image_fn(ws, _book_yaml(vol)), predict, book=book, vol=vol, nonbody=nonbody_pages(vol)[0],
                            pages=pages, uids=None if led is None else mk.UidIndex(led), on_column=keep, on_page=keep_page)
        for name, kinds in (("先看", mk.FIRST), ("另放", mk.SECOND)):
            mk.write_rows([x for x in r["rows"] if x["类型"] in kinds], out / f"{vol}-{name}.tsv")
        for first, name in ((True, "先看"), (False, "另放")):
            mk.write_sheets(tiles[first], out / "看图", f"{vol}-{name}")
        mk.write_sheets(pages_out, out / "看图", f"{vol}-整列没框", per=5)
        (out / f"{vol}-切线.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cuts), encoding="utf-8")
        n = {k: sum(x["类型"] == k for x in r["rows"]) for k in mk.FIRST + mk.SECOND}
        summary = {"book": book, "vol": vol, "model": args.model, "checked": r["checked"], "alarmed": r["alarmed"], "first_cols": len(
            {x["页:列"] for x in r["rows"] if x["类型"] in mk.FIRST}), "kinds": n, "short_cols": r["short"], "skipped_pages": r["skipped"],
            "whole_pages": sorted({int(x["页:列"].split(":")[0]) for x in r["rows"] if x["类型"] == mk.WHOLE}), "whole_unchecked": r["whole_unchecked"],
            "no_image": r["no_image"], "uid": led is not None}
        (out / f"{vol}-汇总.json").write_text(json.dumps(summary, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"{vol}：整列没框 {len(summary['whole_pages'])} 页" + (f"（⚠ {len(r['whole_unchecked'])} 页没查：包里缺 border_detect／column_warp）" if r["whole_unchecked"] else "")
              + f"；逐列查 {r['checked']} 列，先看 {summary['first_cols']} 列（" + "、".join(f"{k} {n[k]}" for k in mk.FIRST)
              + f"），另放 {len({x['页:列'] for x in r['rows'] if x['类型'] in mk.SECOND})} 列；格太少没查 {r['short']} 列，"
              f"非正文页没查 {len(r['skipped'])} 页" + (f"；⚠ 缺原图 {len(r['no_image'])} 页没查" if r["no_image"] else "")
              + ("" if led is not None or args.no_uid else "；⚠ 没有身份账，清单没有 u"))
        failed = failed or bool(r["no_image"])
    print("只是复核提示：看图定真假，真切错且模型格对的列，用 <册>-切线.jsonl 转整列钉（guji seg model-cuts … --only 册:页:列）", file=sys.stderr)
    if failed:
        raise SystemExit(3)


COMMANDS = {"seg": (add_parser, cmd_seg)}
