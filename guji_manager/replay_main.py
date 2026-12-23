"""试跑／回放包当 main 的预检（换包、land 用）。"""
from __future__ import annotations


def nonformal_main_block(books, *, what: str) -> None:
    """换包／落书文前的预检：现行 main 是试跑／回放包（manifest.purpose=replay）就停下并说明（12-23 字貫 vol01 回放包被首包规则标成 main）。
    没有标记的旧包照旧放行；查不到也不挡。确要继续：GUJI_ALLOW_REPLAY_MAIN=<理由>。"""
    import os
    import sys
    if (os.environ.get("GUJI_ALLOW_REPLAY_MAIN") or "").strip():
        return
    from .datastore import packs as PK
    bad = []
    for b in books:
        why = PK.nonformal_reason(b)
        if why:
            bad.append(f"{b} 的 main 包 {why}")
    if bad:
        print(f"✗ {what}：现行 main 不是正式结果——" + "；".join(bad) +
              "。先另跑正式一版标 main；确要继续设 GUJI_ALLOW_REPLAY_MAIN=\"<理由>\"", file=sys.stderr)
        raise SystemExit(2)
