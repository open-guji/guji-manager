"""底包预检探针：在执行机的 cv 环境里跑（`python -m guji_manager.jobs.base_probe …`），调 cv 的 `stale_upstream`（CV2 12-23，
cv dev `open_guji_cv/base_check.py`）判底包的上游产物相对本单 cv 过期了没有。只读，最后一行输出 JSON。

退出码：0＝新鲜；1＝过期（JSON 里有 stale_pages／first_stale_step／steps／size_mismatch）；2＝预检自己出错；3＝这个 cv 没有该函数（跳过）。
manager 进程里不直接调：manager 进程载入的 cv 可能不是本单钉的那版，必须在子进程里用本单的 cv 跑。
"""
from __future__ import annotations

import argparse
import json
import sys


def pages_arg(s: str | None) -> list[int] | None:
    """单子的 pages（`all`／`auto…`／空 → 全部；`1,2,5-9` → 列表）。"""
    s = (s or "").strip()
    if not s or s == "all" or s.startswith("auto"):
        return None
    out: list[int] = []
    for part in s.split(","):
        a, _, b = part.strip().partition("-")
        out += range(int(a), int(b or a) + 1)
    return out


def _gate1_policy(base_root, book: str, page: int):
    """底包里闸 1（border_detect_gate）这页的 ``page_type_policy``；读不到回 None（调用方按「不是 skip」处理）。"""
    from pathlib import Path
    f = Path(base_root) / book / "border_detect_gate" / f"p{page:04d}.json"
    try:
        doc = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    def find(x):
        if isinstance(x, dict):
            if "page_type_policy" in x:
                return x["page_type_policy"]
            for v in x.values():
                r = find(v)
                if r is not None:
                    return r
        elif isinstance(x, list):
            for v in x:
                r = find(v)
                if r is not None:
                    return r
        return None
    return find(doc)


def ignore_extra_cols_on_empty_base(r: dict, base_root, book: str) -> dict:
    """底包 ``column_windows`` 里一列都没有的页（正文外的页：闸 1 是 skip，column_warp 本来就产出空列表），
    预检照算窗口，把现算的列全当成「多出来的列」报尺寸不符（全上古文 001 的 p1、2、3、7、13、15、43、176，#33254）。
    这种页只有「多出来的列」（product 为空）的差，忽略；有真列对不上的页（如 p48 宽 242→200）仍留着。
    cv dev 599e5f92b 已从源头修，这里给旧 cv 兜底。只在这些页没有别的问题（步骤过期／缺失）时才把页从结果里摘掉。"""
    from pathlib import Path
    sm = r.get("size_mismatch") or {}
    if not sm:
        return r
    other = set()
    for v in (r.get("steps") or {}).values():
        for k in ("stale", "missing", "failed"):
            other |= {int(x) for x in (v.get(k) or [])}
    keep, dropped = {}, []
    for pg, diffs in sm.items():
        pgi = int(pg)
        empty = False
        if diffs and all(d.get("product") is None for d in diffs) and pgi not in other:
            f = Path(base_root) / book / "column_warp" / f"p{pgi:04d}.json"
            try:
                cols = ((json.loads(f.read_text(encoding="utf-8")).get("column_windows") or {}).get("columns"))
                # 还要闸 1（border_detect_gate）判这页 page_type_policy=skip：有正文的页 column_windows 却为空是整页漏切，不能当误报放过
                empty = cols == [] and _gate1_policy(base_root, book, pgi) == "skip"
            except (OSError, ValueError):
                empty = False
        if empty:
            dropped.append(pgi)
        else:
            keep[pg] = diffs
    if not dropped:
        return r
    r = dict(r)
    r["size_mismatch"] = keep
    r["size_ignored_empty_base"] = sorted(dropped)
    bad = {int(x) for x in r.get("stale_pages") or []} - set(dropped) | set(int(k) for k in keep) | other
    r["stale_pages"] = sorted(bad)
    if not keep and not r.get("steps"):
        r["first_stale_step"] = None
    r["ok"] = not bad
    return r


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("book")
    ap.add_argument("--base", required=True, help="底包产物根（本机 products 根）")
    ap.add_argument("--from", dest="from_step", required=True)
    ap.add_argument("--pages", default="")
    ap.add_argument("--pipeline")
    ap.add_argument("--no-size", action="store_true")
    a = ap.parse_args(argv)
    try:
        from .._cv import stale_upstream
    except (AttributeError, ImportError, ModuleNotFoundError) as e:
        print(json.dumps({"skipped": f"这个 cv 没有 base_check：{type(e).__name__}"}, ensure_ascii=False))
        return 3
    try:
        r = stale_upstream(a.book, a.base, a.from_step, pages_arg(a.pages), check_size=not a.no_size, pipeline_id=a.pipeline)
    except Exception as e:  # noqa: BLE001
        print(json.dumps({"error": f"{type(e).__name__}: {str(e)[:300]}"}, ensure_ascii=False))
        return 2
    r = ignore_extra_cols_on_empty_base(r, a.base, a.book)
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
