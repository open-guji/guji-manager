"""`guji recut-precheck -w <工作区> [--books …]`：升 cv／升钉后重切局部页**之前**的只读预检（GM4 12-06，派单 #3）。

三类反复踩的坑，有就报、不跑：
1. 整列钉缺 `geom`：cv #2696 起 `row_segment.manual_nogeom: refuse` 缺 geom 的钉会拒切本页（史記 19／23／25／29 册 p2）。
   清单与补法见 cv `scripts/pins_geom_backfill.py`（本命令只列）。
2. 大印页 `seal_detect.stain_fit`：缺省开（贴污迹），殿本约定是版框正方形、书层必须显式 `stain_fit: false`；
   殿本没写 false ＝ ✗；其余书没显式写 ＝ ⚠（有卷首大印页的书框会变，重切后对一遍大印页）。
3. 旧 `seed_admit/` 与新 `char_decide/` 产物目录并存：旧目录比新目录新 ＝ ✗（有人还往旧名写、读的人会读错）；仅并存 ＝ ⚠。
退出码：有 ✗ 为 1，只有 ⚠ 为 0。只读，不写库、不写钉。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

DIANBEN = "96mid1ogzk"


def no_geom_pins(items: list[dict], books=None) -> list[dict]:
    """active、没 `input.column_basis.geom` 的整列钉（同 cv scripts/pins_geom_backfill.no_geom_items）。"""
    out = []
    for r in items:
        a = r.get("anchor") or {}
        if r.get("status") != "active" or a.get("col") is None:
            continue
        if books and str(a.get("book")) not in books:
            continue
        if (r.get("expected") or {}).get("layout") == "free":      # 页面坐标，格网链不读，也就没有「缺 geom」
            continue
        g = ((r.get("input") or {}).get("column_basis") or {}).get("geom")
        if not isinstance(g, dict):
            out.append(r)
    return out


def find_key(d, key: str):
    """配置字典里递归找 key，返回 (找到, 值)；找到多处取第一处。"""
    if isinstance(d, dict):
        if key in d:
            return True, d[key]
        for v in d.values():
            f, x = find_key(v, key)
            if f:
                return True, x
    elif isinstance(d, list):
        for v in d:
            f, x = find_key(v, key)
            if f:
                return True, x
    return False, None


def stain_fit_verdict(cfg: dict, book: str) -> tuple[str, str]:
    """('ok'|'warn'|'fail', 说明)。"""
    found, val = find_key(cfg, "stain_fit")
    is_dian = DIANBEN in {str(cfg.get(k)) for k in ("book_id", "text_id", "id")} or "殿本" in str(cfg.get("title", ""))
    if found and val is False:
        return "ok", "stain_fit: false（版框正方形约定）" if is_dian else "stain_fit: false"
    if is_dian:
        return "fail", f"殿本 {book} 没显式写 stain_fit: false（现为{'写了 true' if found else '缺省开'}）：大印页框会变，书层先写 false 再重切"
    if found:
        return "warn", f"stain_fit 显式 {val}：重切后对一遍卷首大印页的框"
    return "warn", "stain_fit 缺省开（贴污迹）：有卷首大印页的册重切后对一遍大印页的框"


def _newest(p: Path) -> float:
    ts = [f.stat().st_mtime for f in p.rglob("*") if f.is_file()] if p.is_dir() else []
    return max(ts) if ts else 0.0


def dual_dirs(products_root: Path, books) -> list[tuple[str, str, str]]:
    """每册 (book, 'fail'|'warn', 说明)：seed_admit 与 char_decide 并存。"""
    out = []
    for b in books:
        old, new = products_root / b / "seed_admit", products_root / b / "char_decide"
        no, nn = _newest(old), _newest(new)
        if no and nn:
            if no > nn:
                out.append((b, "fail", f"seed_admit/ 比 char_decide/ 新（旧名还在被写／读口会读错）：{products_root / b}"))
            else:
                out.append((b, "warn", "seed_admit/ 与 char_decide/ 并存（旧目录不新）：别按旧目录读，清旧目录前先确认没人用"))
    return out


def run(ws: str | None, books: list[str] | None = None, *, rows=None, cfgs=None, products: Path | None = None) -> int:
    """rows／cfgs／products 可注入（测试用）；缺省从 cv 与工作区读。"""
    if ws:
        os.environ["GUJI_WORKSPACE"] = ws
    bset = set(books) if books else None
    if rows is None:
        import json
        from ._cv import gold_store_verdict_store
        from .seg_pin import MANUAL_CELLS_SHARD
        path = gold_store_verdict_store().items_path(MANUAL_CELLS_SHARD)
        rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()] if path.exists() else []
    if products is None:
        from ._cv import products_root
        products = products_root()
    pins = no_geom_pins(rows, bset)
    book_ids = sorted(bset or {str(r["anchor"]["book"]) for r in rows if r.get("anchor")} |
                      ({p.name for p in products.iterdir() if p.is_dir()} if products.is_dir() else set()))
    cfg_err: dict[str, str] = {}
    if cfgs is None:
        from ._cv import book_config_effective as effective_book_dict, book_yaml_path as _book_yaml_path
        cfgs = {}
        for b in book_ids:
            try:
                cfgs[b] = effective_book_dict(_book_yaml_path(b))
            except Exception as e:       # 不吞：读不到册配置 stain_fit 就没查，必须说出来（SJ 12-06 回放：组配置副本缺失被吞）
                cfg_err[b] = f"{type(e).__name__}: {str(e)[:200]}"
    bad = warn = 0
    mark = {"ok": "✓", "warn": "⚠", "fail": "✗"}
    print("读了：" + f"manual-cells 钉 {len(rows)} 条、产物根 {products}、册配置 {len(cfgs)} 本")
    for r in pins:
        a = r["anchor"]
        print(f"✗ 缺 geom 的整列钉 {a['book']}:{a['page']}:{a['col']}（{r.get('id')}）：重切会被拒；补法见 cv scripts/pins_geom_backfill.py")
    bad += len(pins)
    for b in book_ids:
        if b in cfgs:
            lv, msg = stain_fit_verdict(cfgs[b], b)
            print(f"{mark[lv]} {b} {msg}")
            bad += lv == "fail"
            warn += lv == "warn"
    for b, err in cfg_err.items():
        print(f"✗ {b} 读不到册配置，stain_fit 没查：{err}（组配置副本缺失？先 guji db pull 配置）")
    bad += len(cfg_err)
    for b, lv, msg in dual_dirs(products, book_ids):
        print(f"{mark[lv]} {b} {msg}")
        bad += lv == "fail"
        warn += lv == "warn"
    print(f"{'✗ ' + str(bad) + ' 项要先处理再重切' if bad else '没有拦重切的项'}（⚠ {warn} 项提示）")
    return 1 if bad else 0


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("recut-precheck", help="升 cv／升钉后重切前预检：缺 geom 的整列钉、stain_fit 与大印页、seed_admit/char_decide 并存（只读）")
    p.add_argument("-w", "--workspace", default=None, help="工作区；不给读 GUJI_WORKSPACE")
    p.add_argument("--books", nargs="*", help="只查这些册（缺省：钉子与产物目录里出现的全部）")


def cmd_recut_precheck(a) -> int:
    ws = a.workspace or os.environ.get("GUJI_WORKSPACE")
    if not ws:
        sys.exit("✗ 要 -w <工作区> 或 GUJI_WORKSPACE")
    rc = run(ws, a.books)
    if rc:
        sys.exit(rc)      # 外层 guji 不一定取子命令返回值（SJ 12-06 实测有 ✗ 退出码 0）
    return rc


COMMANDS = {"recut-precheck": (add_parser, cmd_recut_precheck)}
