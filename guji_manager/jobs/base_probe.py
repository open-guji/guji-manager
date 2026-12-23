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
    print(json.dumps(r, ensure_ascii=False, default=str))
    return 0 if r.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
