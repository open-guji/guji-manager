"""试跑／回放包当 main 的预检（换包、land 用）。"""
from __future__ import annotations


def nonformal_main_block(books, *, what: str) -> None:
    """换包／落书文前的预检：现行 main 是试跑／回放包（manifest.purpose=replay）就停下并说明（12-23 字貫 vol01 回放包被首包规则标成 main）。
    没有标记的旧包照旧放行；查不到也不挡。确要继续：--waive allow_replay_main=<理由> --ticket <号>。"""
    import os
    import sys
    from . import waive as _waive
    if _waive.on("allow_replay_main"):
        return
    from .datastore import packs as PK
    bad = []
    for b in books:
        why = PK.nonformal_reason(b)
        if why:
            bad.append(f"{b} 的 main 包 {why}")
    if bad:
        print(f"✗ {what}：现行 main 不是正式结果——" + "；".join(bad) +
              "。先另跑正式一版标 main；确要继续加 --waive allow_replay_main=<理由> --ticket <号>", file=sys.stderr)
        raise SystemExit(2)


def stale_main_block(books, what: str, pages: set[int] | None = None) -> None:
    """换包／落库前核现行 main 包的人裁新旧（ops/stale_human.main_block）；取不到工作区或包就跳过。"""
    from .datastore import packs as P
    from .ops.stale_human import main_block
    try:
        ws = P._ws_name()
    except BaseException:  # noqa: BLE001
        return
    main_block(books, what=what, load=lambda b: (P.pack_manifest(b, P.main_label(b)) if P.main_label(b) else None), ws=ws, pages=pages)
