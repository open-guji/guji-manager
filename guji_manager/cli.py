"""`guji-manager` 命令行。M4 前只有 `check`；`guji` 命令的接管见设计第七节 M4/M5。"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .pipeline import IncompatiblePipeline, PipelineUnavailable, check_compatible, pipeline_version


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="guji-manager")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("version", help="manager 版本")
    c = sub.add_parser("check", help="核对装着的 pipeline 与本 manager 兼容")
    c.add_argument("--json", action="store_true")
    sub.add_parser("pending-stats", help="全部待审格分类统计（查中心库）；参数见 guji_manager.pending_stats", add_help=False)
    sub.add_parser("central-gc", help="中心库定期清理（产物包按保留规则清）；见 guji_manager.central_gc", add_help=False)
    sub.add_parser("triage", help="参校字快审分流（skip/pass/withdraw/review）；见 guji_manager.review_triage", add_help=False)
    sub.add_parser("review-pages", help="人审页模板库（预选、一字一卡、版本、台账）；见 guji_manager.review_pages", add_help=False)
    sub.add_parser("progress-sync", help="后台看板自动对账：待审数／包口径／迭代轮次落后了就补；见 guji_manager.progress_sync", add_help=False)
    sub.add_parser("iterate", help="降人审迭代的轮报告、金标、抽检台账、杠杆排序、冻结日历；见 guji_manager.iterate", add_help=False)
    sub.add_parser("suggest", help="诊断信号→A 档开关建议，点头后写册 yaml；见 guji_manager.suggest", add_help=False)
    sub.add_parser("pair-attr", help="形近字对归属表（刻形／文意／暂归一）的查看与校验；见 guji_manager.pair_attribution", add_help=False)
    sub.add_parser("final-review", help="大模型只读文意终审跨书一键流水线；见 guji_manager.final_review", add_help=False)
    sub.add_parser("api", help="给插件调用的只读 JSON 接口；见 guji_manager.api", add_help=False)
    a, rest = ap.parse_known_args(argv)
    if a.cmd == "api":
        from .api.cli import main as api_main
        return api_main(rest)
    if a.cmd == "review-pages":
        from .review_pages.__main__ import main as rp_main
        return rp_main(rest)
    if a.cmd == "iterate":
        from .iterate.__main__ import main as iterate_main
        return iterate_main(rest)
    if a.cmd == "suggest":
        from .suggest import main as suggest_main
        return suggest_main(rest)
    if a.cmd == "final-review":
        from .final_review.__main__ import main as fr_main
        return fr_main(rest)
    if a.cmd == "pair-attr":
        from .pair_attribution import main as pa_main
        return pa_main(rest)
    if a.cmd == "triage":
        from .review_triage.__main__ import main as triage_main
        return triage_main(rest)
    if a.cmd == "central-gc":
        from .central_gc import main as gc_main
        return gc_main(rest)
    if a.cmd == "progress-sync":
        from .progress_sync import main as ps_main
        return ps_main(rest)
    if a.cmd == "pending-stats":
        from .pending_stats import main as stats_main
        return stats_main(rest)
    if rest:
        ap.error(f"不认识的参数：{' '.join(rest)}")
    if a.cmd == "check":
        # status：ok／incompatible（退出码 1）／not_installed、cannot_run（退出码 3）。没有 cv 时 pipeline 的键不变，值为空
        info = {"cv_version": None, "cv_commit": None, "contract_version": None, "steps": []}
        try:
            info = pipeline_version()
            check_compatible(info)
            status, why = "ok", ""
        except IncompatiblePipeline as e:
            status, why = "incompatible", str(e)
        except PipelineUnavailable as e:
            status, why = e.status, str(e)
        ok = status == "ok"
        found = status in ("ok", "incompatible")
        if a.json:
            # 只出 ASCII（中文转义）：Windows 上输出接管道时编码常不是 UTF-8，直接写中文会抛 UnicodeEncodeError
            print(json.dumps({"manager": __version__, "pipeline": info, "ok": ok, "why": why, "status": status}))
        else:
            if hasattr(sys.stdout, "reconfigure"):
                sys.stdout.reconfigure(errors="backslashreplace")      # 同上：编不出的字转义，不报错
            print(("✓ 兼容" if ok else f"✗ {why}")
                  + (f"（pipeline {info.get('cv_version')}，契约 v{info.get('contract_version')}）" if found else ""))
        return 0 if ok else 1 if found else 3
    print(f"guji-manager {__version__}")
    return 0
