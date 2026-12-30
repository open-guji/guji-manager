"""并进 `guji` 的子命令（入口点组 `guji.commands`，见 open-guji-cv `cli_v2.load_plugin_commands`）。

每批搬迁当天 manager 新增、cv 删除同时合（cv `doc/design/拆分-pipeline与manager.md`，2026-11-02 计划）；
cv 删除时在 `cli_v2.MOVED_TO_MANAGER` 登记，没装本包的机器上 `guji <命令>` 会给出装法。
"""

from __future__ import annotations

import argparse

from . import waive as _waive
from . import retired_env as _retired_env
_retired_env.startup_note()      # 已退役变量还设着就在 stderr 记名字（不含值；出错不影响启动）
_waive.load()      # 一次性豁免：入口处从 argv 摘掉 --waive／--ticket（GM3 12-27）

from . import cli_cut_health, cli_page_edges, cli_pagekinds_detect, cli_juanti, cli_page_zero, cli_pins_sample, cli_book_check, cli_book_effective, cli_env_check, cli_policy, cli_config_lint, cli_publish, cli_new, cli_close, cli_db, cli_eval, cli_exp, cli_feedback, cli_glyph, cli_glyph_db, cli_model, cli_ops
from .render import jiaoji as _jiaoji
from . import pin_state, cli_launch, cell_at, live_check, recut_precheck, cli_closeout, cli_code, cli_output, steps, cli_pending, cli_settle, cli_parity, cli_perf, cli_products, cli_runs, cli_seg, collect, ctx_ruling, wenyi_batch, near_wenyi, volkey, human_conflicts, land, round_check, ruling_hits, swap, wenyi_from_events
from .launch import staging as _staging
from . import basis_supplement, pair_clf_watch
from . import cli_exclusion_lift, cli_cellvotes, cli_decision, cli_freeze, cli_opinions, cli_pick2, cli_refvotes, cli_source, fmt_land, land_web
from .jobs import cli as _jobs_cli
from .bench import cli as _bench_cli
from .uid import cli as _uid_cli

COMMANDS: dict = {
    **cli_opinions.COMMANDS,   # opinions（P2 第一批，原 cv cli_opinions + opinions/）
    **cli_source.COMMANDS,     # source（P2 第二批，原 cv cli_source：原图、R2 源件、页表）
    **cli_cellvotes.COMMANDS,  # cellvotes（P2 第二批，原 cv cli_cellvotes：网站格级投票落事件）
    **cli_pick2.COMMANDS,      # pick2（二选一卡数据与收票，GM4 12-11）
    **cli_refvotes.COMMANDS,   # refvotes（参校本复核页点选落人裁事件，GM4 12-03）
    **fmt_land.COMMANDS,      # fmt-land（网站判字卡「字外的框」票落进标注层，GM4 12-20）
    **pair_clf_watch.COMMANDS,  # pair-clf-watch（异体分类器放行格被用户点成别字时自动停放，CV0 12-24，GM4）
    **basis_supplement.COMMANDS,  # basis-supplement（给 AI 级事件补依据，CV0 12-24 令，GM4）
    **land_web.COMMANDS,       # land-web（网站待审票快道落定，GM4 12-05）
    **cli_decision.COMMANDS,   # decision（文本决定 text_decision 的薄命令行，Web 12-12）
    **cli_exclusion_lift.COMMANDS,  # exclusion-lift（cv 重放、换包护真字：现算排除失效名单，GM3 12-28）
    **cli_freeze.COMMANDS,     # freeze（P2 第二批，原 cv cli_freeze：冻结登记）
    # P2 第三批（2026-11-04），原 cv 同名模块；一个模块几条命令共用一个 add_parser
    **cli_exp.COMMANDS,        # exp
    **cli_ops.COMMANDS,        # snap、archive
    **cli_feedback.COMMANDS,   # events、gold
    **cli_eval.COMMANDS,       # eval、check、groups、progress、collate
    **_bench_cli.COMMANDS,     # bench（benchmark 统一入口，CV0 11-28）
    # P2 第四批（2026-11-04），原 cv 同名模块
    **cli_close.COMMANDS,      # close-check、exit-check、audit、char-diff
    **cli_db.COMMANDS,         # db
    **cli_glyph.COMMANDS,      # recheck、glyphlib、pua-table、rekey-cells、promote、corpus
    **cli_glyph_db.COMMANDS,   # glyph-db
    **cli_model.COMMANDS,      # model、font
    **cli_new.COMMANDS,        # new（1b 新书仓初始文件）
    **cli_pins_sample.COMMANDS,  # pins-sample／pins-ingest（页钉位抽样与读回，GM1 12-06）
    **cli_book_check.COMMANDS,  # book-check（开书体检单自检，GM1 12-06）
    **cli_config_lint.COMMANDS,  # config lint／new-book check（配置体检与开书首跑清单，WYG 12-20 P0-H）
    **cli_book_effective.COMMANDS,  # book-effective（云端导出册生效配置，GM2 12-09）
    **cli_policy.COMMANDS,      # policy show/lint（书性质表→规则表→行为，GM3 12-27）
    **cli_env_check.COMMANDS,   # env-check（只列环境变量有/无，GUJI-846，GM2 12-23）
    **cli_publish.COMMANDS,     # publish-batch（带节流、可重复调用的发站，GM4 12-06）
    **cli_cut_health.COMMANDS,  # cut-health／cut-flip（只读产物包的切字体检，CV2 12-22）
    **cli_page_edges.COMMANDS,  # page-edges（页首末列字级比对，GM1 12-06）
    **cli_juanti.COMMANDS,            # juanti-check：卷号连续性检查（QTW／GM2 12-24）
    **cli_page_zero.COMMANDS,         # page-zero-check：整页清零检查（GM2 12-24）
    **cli_pagekinds_detect.COMMANDS,  # pagekinds-detect（开书体检自动探测目录页／表页，GM1 12-08）
    **cli_code.COMMANDS,       # code（书级代码，2026-11-09，cv v0.7.0）
    # P3 jobs（2026-11-04），原 cv jobs/cli.py
    **_jobs_cli.COMMANDS,      # job
    **cli_products.COMMANDS,   # products（拆分 P4）
    **cli_perf.COMMANDS,       # perf（拆分 P4）
    **cli_runs.COMMANDS,       # rerun、pagekinds、cache、product（拆分 P4）
    **cli_launch.COMMANDS,     # launch（2d 判停 --gate-only 与 3d 首发 prepare，GM4 11-28；12-30 迁 3d）
    **_staging.COMMANDS,       # stage-export（3a–3c 本地暂存导出，不写 book-text、不开待审，12-30）
    **recut_precheck.COMMANDS,  # recut-precheck（重切前预检，GM4 12-06）
    **cell_at.COMMANDS,        # cell at／cell gap（统一取格，GM2 12-24）
    **live_check.COMMANDS,     # live-check（「已上站」自检，GM4 12-06）
    **cli_closeout.COMMANDS,   # closeout（标 main 后收尾，A32 11-09）
    **swap.COMMANDS,           # swap（换单 driver，A32 11-05）
    **pin_state.COMMANDS,      # pinstate（钉状态流：删钉／过期／重新生效，GM4 11-26）
    **cli_pending.COMMANDS,    # pending（待审条目，一格一条，A31 11-10）
    **cli_parity.COMMANDS,     # pending-parity（网站待审数＝中心库 open 数对账，11-28）
    **cli_settle.COMMANDS,     # pending-settle（格已落定的开着条目标 resolved，清理计划 2.2，11-27）
    **cli_seg.COMMANDS,        # seg pin（整列写定 manual-cells，A22 11-12）
    **_uid_cli.COMMANDS,       # uid（字格身份账：字格永久编号 u，CV0 11-24）
    **collect.COMMANDS,        # collect（收单快路：人裁直接落 book-text，不重放，A31 11-19）
    **land.COMMANDS,           # land（出包后收尾：待审条目对账，GM4 11-24）
    **ctx_ruling.COMMANDS,     # ctx-ruling（按格号＋字写终审文意裁定，原 ZM 会话脚本，A31 11-21）
    **volkey.COMMANDS,         # vol-key（册号写法→两位册键＋发站 only 参数，WYG P0-F 12-21）
    **_jiaoji.COMMANDS,      # jiaoji（校记侧表：异义形近字按文意改正、原刻字另记，用户 12-29）
    **near_wenyi.COMMANDS,   # near-wenyi（退回待审的形近易混对格一条龙，CV4 12-22）
    **wenyi_batch.COMMANDS,    # wenyi-batch（小批文意判字一条龙：prep／gate／finish，QTW 12-13）
    **wenyi_from_events.COMMANDS,    # wenyi-from-events（从原 AI 事件生成重判 cells.json，带 from_ev；GM3 12-27）
    **human_conflicts.COMMANDS,  # human-conflicts（推库前跨批次人裁冲突，SJ 11-21）
    **ruling_hits.COMMANDS,    # rulings-hits（AI 文意裁定命中核对，A31 11-20）
    **round_check.COMMANDS,    # round-check（收轮检查：seg check×2→gate→premain→待审归层，A31 11-20）
    # 按步骤分组（start／auto／text／feedback／output）与并进 guji 的模块入口（2026-11-22，见 steps.py）
    **cli_output.COMMANDS,     # export、collation-report（第五步 排版输出，cv 原 Step9 搬来，11-23）
    **steps.COMMANDS,
}


def run(argv: list[str]) -> None:
    """不经 cv 的 `guji`，直接跑本包的子命令（测试与 `guji-manager <命令>` 用）。"""
    ap = argparse.ArgumentParser(prog="guji")
    sub = ap.add_subparsers(dest="command")
    seen = set()
    for add_parser, _ in COMMANDS.values():
        if add_parser not in seen:
            add_parser(sub)
            seen.add(add_parser)
    args = ap.parse_args(argv)
    COMMANDS[args.command][1](args)


def _dry_aware(fn):
    """子命令带 ``--dry-run`` 时先进演练只读模式（见 ``dryguard``）：之后任何外写出口直接报错；命令结束还原。"""
    def run_(args, *a, **kw):
        from . import dryguard
        with dryguard.scope(getattr(args, "dry_run", False) is True):
            return fn(args, *a, **kw)
    run_.__name__ = getattr(fn, "__name__", "run_")
    run_.__wrapped__ = fn
    return run_


COMMANDS = {k: (add, _dry_aware(fn)) for k, (add, fn) in COMMANDS.items()}
