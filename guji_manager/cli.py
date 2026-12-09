"""`guji-manager` 命令行：`version`、`check`，加上 `steps.PASSTHROUGH` 里的模块入口（与 `guji <命令>` 同一张表）和 `EXTRA`（只此处有的 `api`）。"""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .pipeline import IncompatiblePipeline, PipelineUnavailable, check_compatible, pipeline_version


#: 只 `guji-manager` 有、不并进 `guji` 的模块入口（格式同 `steps.PASSTHROUGH`）
EXTRA: dict[str, tuple[str, str]] = {
    "api": ("guji_manager.api.cli:main", "给插件调用的只读 JSON 接口；见 guji_manager.api"),
}


def main(argv: list[str] | None = None) -> int:
    from .steps import PASSTHROUGH, _main_of
    entries = {**PASSTHROUGH, **EXTRA}
    ap = argparse.ArgumentParser(prog="guji-manager")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("version", help="manager 版本")
    c = sub.add_parser("check", help="核对装着的 pipeline 与本 manager 兼容")
    c.add_argument("--json", action="store_true")
    for name, (_, help_) in entries.items():         # 模块入口：参数原样交给模块自己的 argparse（与 `guji <命令>` 同一张表）
        sub.add_parser(name, help=help_, add_help=False)
    a, rest = ap.parse_known_args(argv)
    if a.cmd in entries:
        return _main_of(entries[a.cmd][0])(rest)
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
