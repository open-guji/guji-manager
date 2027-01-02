"""表册页「待录」清单（GUJI-836，用户按建议 A；GM2 12-23）：册配置 page_kinds.table 声明的页里，书文没有真字的页。

    python -m guji_manager.ops.table_todo -w <工作区> [--vols 05,06] [--book-text <book-text 检出根>] [--pages-only] [--apply]

清单由命令从册配置（中心库 books/<册>.yaml 的 page_kinds.table）和书文（book-text default/<册>.char.json）算出，不手写：
页号是 cord 页号（和册 yaml 的 page_kinds 同口径）。有真字的页（任一格有 c、且不是 □■／lacuna／fig）不进清单；
之后书文补上了，重跑命令该页就去掉。table_cols（半文半表）不是整页待录，不进。
写到中心库 ``feedback/lists/table_todo/<text_id>.json``（网站读）：``{"v":1,"kind":"待录","vols":{"05":[页号…]}}``，每书一个文件。
缺省干跑只列计划；``--apply`` 才写：写前把中心库现有文件备份到 ``reports/_table_todo/备份-<时间>.json``，写后拉回来读一遍核对。
只写不读的册（``--vols`` 以外）原样保留。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

NOCHAR = {"□", "■", "〓"}


def expand(spec) -> set[int]:
    """page_kinds 的页写法：整数、"6-40"、"6,8-9"、列表。"""
    out: set[int] = set()
    for x in spec if isinstance(spec, (list, tuple)) else [spec]:
        if isinstance(x, bool) or x is None:
            continue
        for part in str(x).split(","):
            part = part.strip()
            if not part:
                continue
            a, _, b = part.partition("-")
            out |= set(range(int(a), int(b or a) + 1))
    return out


def declared_table_pages(book_yaml: dict) -> set[int]:
    from ..page_kinds_of import kinds_of
    return expand(kinds_of(book_yaml).get("table") or [])


def has_real_text(page: dict) -> bool:
    """书文这页是不是有真字：任一格 c 非空，且不是 □■〓、没有 lacuna／fig。"""
    for col in page.get("columns") or []:
        for c in col.get("cells") or []:
            ch = c.get("c")
            if ch and ch not in NOCHAR and not c.get("lacuna") and not c.get("fig"):
                return True
    return False


def text_pages(book_text_root: Path, text_id: str, vol: str) -> dict[int, dict] | None:
    f = Path(book_text_root) / "Book" / text_id[-3] / text_id[-2] / text_id[-1] / text_id / "default" / f"{vol}.char.json"
    if not f.exists():
        return None
    return {int(p["page"]): p for p in json.load(open(f, encoding="utf-8")).get("pages") or []}


EXCLUDE_FILE = Path(__file__).resolve().parent.parent / "config" / "table_todo_exclude.json"


def excluded_pages(text_id: str, vol: str, path: Path | None = None) -> dict[int, str]:
    """人工点名不算待录的页（书文还没字、但图上有真字或不是表页；CV2 定稿剔除）：config/table_todo_exclude.json
    ``{"<text_id>": {"<册>": {"<页>": "原因"}}}``。读不到＝没有。"""
    try:
        d = json.loads((path or EXCLUDE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {int(k): str(v) for k, v in ((d.get(text_id) or {}).get(vol) or {}).items()}


def plan_vol(book_yaml: dict, pages_by_no: dict[int, dict] | None, exclude: dict[int, str] | None = None) -> dict:
    """→ {"declared": n, "todo": [页…], "with_text": [页…], "no_text_file": bool}。书文册文件读不到：不猜，按「没字」全算待录并标出。"""
    decl = declared_table_pages(book_yaml)
    ex = sorted(set(exclude or {}) & decl)
    if pages_by_no is None:
        return {"declared": len(decl), "todo": sorted(decl - set(ex)), "with_text": [], "excluded": ex, "no_text_file": True}
    wt = sorted(p for p in decl if has_real_text(pages_by_no.get(p) or {}))
    return {"declared": len(decl), "todo": sorted(decl - set(wt) - set(ex)), "with_text": wt, "excluded": ex, "no_text_file": False}


def main(argv=None) -> int:
    import yaml
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("-w", "--workspace", required=True)
    ap.add_argument("--vols", default=None, help="只算这些册（逗号分隔，规范册名如 05）；缺省＝工作区全部有 page_kinds.table 的册")
    ap.add_argument("--book-text", default=os.environ.get("GUJI_BOOK_TEXT_ROOT") or "/home/user/open-guji/book-text", help="book-text 检出根（要在 dev 最新）")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--no-pull", action="store_true")
    ap.add_argument("--out", default=None, help="明细目录（缺省 <工作区>/reports/_table_todo）")
    a = ap.parse_args(argv)
    from .. import land
    from .._cv import data_root
    from ..online_lists import ident
    ws = Path(a.workspace).resolve()
    os.environ["GUJI_WORKSPACE"] = str(ws)
    data = Path(data_root(ws) or ws)
    want = [v.strip() for v in a.vols.split(",")] if a.vols else None
    if not a.no_pull:
        rels = [f"books/{v}.yaml" for v in want] if want else None
        if rels is None:
            print("✗ 缺省全册需先整体 pull；请用 --vols 指定册，或先 `guji db pull`", file=sys.stderr)
            return 1
        if land.db_only(ws, "pull", rels, force=True) != 0:
            print("✗ 拉册配置失败", file=sys.stderr)
            return 1
    vols = want or sorted(p.stem for p in (data / "books").glob("*.yaml"))
    text_id = ident(vols[0], str(ws))[0]
    res: dict[str, dict] = {}
    for v in vols:
        y = yaml.safe_load((data / "books" / f"{v}.yaml").read_text(encoding="utf-8")) or {}
        if not declared_table_pages(y):
            continue
        res[v] = plan_vol(y, text_pages(Path(a.book_text), text_id, v), excluded_pages(text_id, v))
    out = Path(a.out or ws / "reports" / "_table_todo")
    out.mkdir(parents=True, exist_ok=True)
    for v, r in res.items():
        print(f"{v}：声明表页 {r['declared']}，待录 {len(r['todo'])}，有真字剔掉 {r['with_text']}，点名剔除 {r['excluded']}" + ("（书文册文件读不到，按没字算）" if r["no_text_file"] else ""))
    rel = f"feedback/lists/table_todo/{text_id}.json"
    f = data / rel
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    new = {"v": 1, "kind": "待录", "vols": {**((old or {}).get("vols") or {}), **{v: r["todo"] for v, r in res.items()}}}
    (out / f"计划-{text_id}.json").write_text(json.dumps(new, ensure_ascii=False, indent=1), encoding="utf-8")
    if not a.apply:
        print("（只列计划；--apply 才写）")
        return 0
    if land.db_only(ws, "pull", [rel], force=True) not in (0, 1):
        pass
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if old is not None:
        (out / f"备份-{text_id}-{time.strftime('%Y%m%dT%H%M%S')}.json").write_text(json.dumps(old, ensure_ascii=False, indent=1), encoding="utf-8")
        new["vols"] = {**(old.get("vols") or {}), **{v: r["todo"] for v, r in res.items()}}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(new, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if land.db_only(ws, "sync", [rel]) != 0:
        print("✗ 推清单失败（已写本机）", file=sys.stderr)
        return 1
    f.unlink()
    if land.db_only(ws, "pull", [rel], force=True) != 0 or not f.exists():
        print("✗ 读回失败", file=sys.stderr)
        return 1
    back = json.loads(f.read_text(encoding="utf-8"))
    ok = all(back["vols"].get(v) == r["todo"] for v, r in res.items())
    print("读回中心库：" + "；".join(f"{v} {len(back['vols'].get(v) or [])} 页" for v in res) + ("，一致" if ok else "，**不一致**"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
