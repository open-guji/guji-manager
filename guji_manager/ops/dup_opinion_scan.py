"""同一条网站意见两次入库、落在不同格的事后扫描（只报不改；根治核查 14.11，ZM 12-25）。

起因：H-web-vol06-2026-11-13 批把 10-25 已落过的 13 条意见按旧页号（真格页＋2）又落了一遍，u 指到落点格，书文 9 格被带错字。
特征：同册、同列同格、同值、同来源（source 字串含意见来源票号）、页号不同（差 1–6 页）、u 不同，都是 H-web 批的人裁。
常见字会巧合：命中的只是候选，要再比图或参校本；本模块不改任何东西。入库时没有显式去重闸，只能事后扫。
用法：python -m guji_manager.ops.dup_opinion_scan <工作区 id> [--out x.tsv] [--max-gap 6]
"""
from __future__ import annotations

import argparse
import collections


def find_pairs(events, max_gap: int = 6) -> list[tuple]:
    """``events``：dict 序列（需 cellKey、u、value、batch、extra.source）。返回 (册, 页a, 页b, 列, 格, 值, u_a, u_b, 批a, 批b)。"""
    g: dict = collections.defaultdict(dict)
    for d in events:
        if not (d.get("batch") or "").startswith("H-web-") or not d.get("value") or d.get("u") is None:
            continue
        parts = (d.get("cellKey") or "").split(":")
        if len(parts) < 4 or not parts[1].isdigit():
            continue
        vol, page, col, slot = parts[:4]
        src = (d.get("extra") or {}).get("source") or ""
        g[(vol, col, slot, d["value"], src)].setdefault((int(page), int(d["u"])), d)
    out = []
    for (vol, col, slot, val, _src), m in g.items():
        for a in m:
            for b in m:
                if 0 < b[0] - a[0] <= max_gap and a[1] != b[1]:
                    out.append((vol, a[0], b[0], col, slot, val, a[1], b[1], m[a].get("batch"), m[b].get("batch")))
    return sorted(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ws")
    ap.add_argument("--out")
    ap.add_argument("--max-gap", type=int, default=6)
    a = ap.parse_args(argv)
    from ..decisions_client import DecisionsClient
    rows = find_pairs(DecisionsClient().iter(a.ws, level="human"), a.max_gap)
    head = "册\t页a\t页b\t列\t格\t值\tu_a\tu_b\t批a\t批b\n"
    text = head + "".join("\t".join(map(str, r)) + "\n" for r in rows)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(text)
    by = collections.Counter(r[0] for r in rows)
    print(f"{a.ws}：同一意见疑似重复入库 {len(rows)} 对（只报，需再比图／参校）；按册 {dict(by.most_common(8))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
