"""入库图的切分旗（一框吞两字 tall_box、划痕 scratch_suspect）：只读产物、只记旗。
叶子模块：lib_backfill（放行格回库）和 feedback.consumers（人裁入库）共用，不依赖二者。"""
from __future__ import annotations

import collections
import json
from pathlib import Path


def seg_flags(root: Path, book: str, keys) -> dict[str, dict]:
    """放行格回库的「切分旗」：格键 → {"tall_box": {...}} 和／或 {"scratch_suspect": True}。**只读产物、只记旗，不决定跳不跳**
    （CV0 12-24：纯看图的一框两字检查精度约 5%，误跳率超 1% 先只记旗）。判据全部调 cv 的函数（`tall_box_defects`、
    `SCRATCH_FLAG`），不抄：cv 改判据，这里跟着变。读不到页产物的格不报（不当没问题也不当有问题）。
    旧包（v0.12.25 之前）里这些格 `seed_admit` 仍 admit=True，所以回库时要在这里补记；新包里已被降级，不会进候选。"""
    try:
        from ._cv import SCRATCH_FLAG, tall_box_defects
    except (ImportError, AttributeError):      # 装的 cv 太旧没有这两个名字：不记旗（报告里 stat 也不会出现）
        return {}
    by_page: dict[int, set[str]] = collections.defaultdict(set)
    for k in keys:
        try:
            by_page[int(k.split(":")[1])].add(k)
        except (ValueError, IndexError):
            continue
    out: dict[str, dict] = {}
    for pg, ks in by_page.items():
        f = root / book / "cell_shrink" / f"p{pg:04d}.json"
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            from .alt_cut import cell_shrink_columns      # 备选切法列读 alt_columns（脉经 3／5 册，MJ 12-24），不直接读 columns
            cols = cell_shrink_columns(d[next(iter(d))], root / book, pg)
        except Exception:      # noqa: BLE001
            continue
        ref: set[str] = set()
        try:
            a = json.loads((root / book / "align_ref" / f"p{pg:04d}.json").read_text(encoding="utf-8"))
            a = a[next(iter(a))]
            ref = {str(x.get("id")) for x in (a.get("chars") or []) if x.get("align_char")}
            ref |= {str(x.get("id")) for x in (a.get("coord") or []) if x.get("ref_char")}
        except Exception:      # noqa: BLE001 —— 整理本字读不到：tall_box 不判（同 cv：缺 align_ref 就不判）
            cols_for_tall = []
        else:
            cols_for_tall = cols
        for cid, why in tall_box_defects(cols_for_tall, ks, lambda i: i in ref).items():
            out.setdefault(cid, {})["tall_box"] = why
        for col in cols:
            for c in col.get("chars") or []:
                if c.get("id") in ks and SCRATCH_FLAG in (c.get("flags") or []):
                    out.setdefault(c["id"], {})[SCRATCH_FLAG] = True
    return out
