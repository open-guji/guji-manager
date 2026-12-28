"""`guji recut-precheck -w <工作区> [--books …]`：升 cv／升钉后重切局部页**之前**的只读预检（GM4 12-06，派单 #3）。

三类反复踩的坑，有就报、不跑：
1. 整列钉缺 `geom`：cv #2696 起 `row_segment.manual_nogeom: refuse` 缺 geom 的钉会拒切本页（史記 19／23／25／29 册 p2）。
   清单与补法见 cv `scripts/pins_geom_backfill.py`（本命令只列）。
2. 大印页 `seal_detect.stain_fit`：缺省开（贴污迹），殿本约定是版框正方形、书层必须显式 `stain_fit: false`；
   殿本没写 false ＝ ✗；其余书没显式写 ＝ ⚠（有卷首大印页的书框会变，重切后对一遍大印页）。
3. 旧 `seed_admit/` 与新 `char_decide/` 产物目录并存：旧目录比新目录新 ＝ ✗（有人还往旧名写、读的人会读错）；仅并存 ＝ ⚠。
4. （可选 `--char-json`）`ghost_u_jump` 幽灵格预检：连续三格 `(prev, cur, next)` 满足 `|next.u - prev.u| <= 2` 且 `|cur.u - prev.u| > 100`（忽略 `a/b` 双行夹注子格对）＝ ⚠（提示人工核图／并格删格，不拦现有退出码）。
退出码：有 ✗ 为 1，只有 ⚠ 为 0。只读，不写库、不写钉。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

DIANBEN = "96mid1ogzk"
_CELL_ADDR_RE = re.compile(r"^(\d+):(\d+):(\d+)([ab]?)$", re.IGNORECASE)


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


def _parse_cell_addr(addr) -> tuple[int, int, int, str] | None:
    if not isinstance(addr, str):
        return None
    m = _CELL_ADDR_RE.match(addr.strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4).lower()


def _is_ab_subcell_pair(addr_x, addr_y) -> bool:
    px, py = _parse_cell_addr(addr_x), _parse_cell_addr(addr_y)
    if px is None or py is None:
        return False
    return px[:2] == py[:2] and {px[3], py[3]} == {"a", "b"}


def _is_int_u(val) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def ghost_u_jumps(
    cells: list[dict],
    *,
    book: str = "",
    vol: str = "",
    max_gap: int = 2,
    min_jump: int = 100,
) -> list[dict]:
    """只读检测 `ghost_u_jump`：连续三格 `(prev, cur, next)` 满足
    `|next.u - prev.u| <= max_gap` 且 `|cur.u - prev.u| > min_jump`，
    并正确忽略同一列内的 `a/b` 双行夹注子格对。
    """
    out: list[dict] = []
    for i in range(1, len(cells) - 1):
        prev_c, cur_c, next_c = cells[i - 1], cells[i], cells[i + 1]
        u_prev, u_cur, u_next = prev_c.get("u"), cur_c.get("u"), next_c.get("u")
        if not (_is_int_u(u_prev) and _is_int_u(u_cur) and _is_int_u(u_next)):
            continue
        if _is_ab_subcell_pair(prev_c.get("a"), cur_c.get("a")) or _is_ab_subcell_pair(cur_c.get("a"), next_c.get("a")):
            continue
        if abs(u_next - u_prev) <= max_gap and abs(u_cur - u_prev) > min_jump:
            out.append({
                "kind": "ghost_u_jump",
                "book": book,
                "vol": vol,
                "cell": cur_c.get("a"),
                "u": u_cur,
                "char": cur_c.get("c"),
                "prev_cell": prev_c.get("a"),
                "prev_u": u_prev,
                "next_cell": next_c.get("a"),
                "next_u": u_next,
            })
    return out


def ghost_u_jumps_in_doc(doc: dict, *, book: str = "", vol: str = "") -> list[dict]:
    """从 `book-text` `.char.json` 文档提取连续字格并运行 `ghost_u_jumps`。"""
    cells: list[dict] = []
    for pg in doc.get("pages") or ():
        for col in (pg or {}).get("columns") or ():
            for cl in (col or {}).get("cells") or ():
                if isinstance(cl, dict):
                    cells.append(cl)
    if not vol and doc.get("volume") is not None:
        v = doc["volume"]
        vol = f"{v:03d}" if isinstance(v, int) else str(v)
    if not book and doc.get("book_id"):
        book = str(doc["book_id"])
    return ghost_u_jumps(cells, book=book, vol=vol)


def _iter_char_json_files(paths: list[str | Path]) -> list[Path]:
    found: list[Path] = []
    for raw in paths:
        p = Path(raw)
        if p.is_file():
            found.append(p)
        elif p.is_dir():
            cjs = sorted(p.rglob("*.char.json"))
            if cjs:
                found.extend(cjs)
            else:
                found.extend(
                    q for q in sorted(p.rglob("*.json"))
                    if q.name != "index.json" and not q.name.endswith((".punct.json", ".entity.json"))
                )
    return found


def run(
    ws: str | None,
    books: list[str] | None = None,
    *,
    rows=None,
    cfgs=None,
    products: Path | None = None,
    char_cells=None,
    char_jsons: list[str | Path] | None = None,
) -> int:
    """rows／cfgs／products／char_cells／char_jsons 可注入（测试用）；缺省从 cv 与工作区读。"""
    if ws:
        os.environ["GUJI_WORKSPACE"] = ws
    bset = set(books) if books else None
    if rows is None:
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
    ghost_hits: list[dict] = []
    if char_cells is not None:
        if isinstance(char_cells, dict):
            for label, cells in sorted(char_cells.items()):
                ghost_hits.extend(ghost_u_jumps(cells, vol=str(label)))
        else:
            ghost_hits.extend(ghost_u_jumps(char_cells))
    if char_jsons:
        for jp in _iter_char_json_files(char_jsons):
            doc = json.loads(jp.read_text(encoding="utf-8"))
            if isinstance(doc, dict) and "pages" in doc:
                vol = jp.name
                for suf in (".char.json", ".json"):
                    if vol.endswith(suf):
                        vol = vol[: -len(suf)]
                        break
                ghost_hits.extend(ghost_u_jumps_in_doc(doc, vol=vol))
    for g in ghost_hits:
        loc = f"{g['vol']}:{g['cell']}" if g["vol"] else str(g["cell"])
        print(f"⚠ ghost_u_jump {loc}（u={g['u']}，前后 u={g['prev_u']}→{g['next_u']}，现字「{g['char'] or ''}」）：疑多余切分幽灵格，重切前核图确认")
        warn += 1
    print(f"{'✗ ' + str(bad) + ' 项要先处理再重切' if bad else '没有拦重切的项'}（⚠ {warn} 项提示）")
    return 1 if bad else 0


def add_parser(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("recut-precheck", help="升 cv／升钉后重切前预检：缺 geom 的整列钉、stain_fit 与大印页、seed_admit/char_decide 并存、可选 ghost_u_jump（只读）")
    p.add_argument("-w", "--workspace", default=None, help="工作区；不给读 GUJI_WORKSPACE")
    p.add_argument("--books", nargs="*", help="只查这些册（缺省：钉子与产物目录里出现的全部）")
    p.add_argument("--char-json", nargs="*", default=None, help="可选：book-text .char.json 文件或目录，顺带查 ghost_u_jump 幽灵格（只读提示）")


def cmd_recut_precheck(a) -> int:
    ws = a.workspace or os.environ.get("GUJI_WORKSPACE")
    if not ws:
        sys.exit("✗ 要 -w <工作区> 或 GUJI_WORKSPACE")
    char_jsons = getattr(a, "char_json", None)
    rc = run(ws, a.books, char_jsons=char_jsons) if char_jsons else run(ws, a.books)
    if rc:
        sys.exit(rc)      # 外层 guji 不一定取子命令返回值（SJ 12-06 实测有 ✗ 退出码 0）
    return rc


COMMANDS = {"recut-precheck": (add_parser, cmd_recut_precheck)}
