"""统一取格：按 u 取书文现址、现址框、现书文字；核不上就报错并写原因，绝不静默取邻格（CV0 N11，GM2 12-24）。

`guji cell at <清单.tsv> [-o 结果.tsv]`：清单表头要 书、册、u（别的列随意）；可再带「页:列:格」（旧址）和 source_rev。
  · 有 u：按 u 在 book-text 现行 char.json 里找现址、现书文字；cord.json 同址取框 [x,y,w,h]（cord 坐标、左上原点）。
  · 只有旧址没有 u：必须带 source_rev，且与 cord 该页现行产物的 cv rev（或页图 sha 前缀）一致才按现址换成 u；不一致报错。
  · 核不上的行逐条列出结论＝错误＋原因；清单带的旧址与 u 现址不同时结论＝旧址已变（u 对、址变了，要按现址用）：u已退役／u并入别号／书文里没有这个u／u超过册u_max／现址在cord里没有框／旧址换算不了。
`guji cell gap <缺口.tsv>`：整列缺失（没有格也没有 u）用前后相邻格定位：字段 book、vol、prev_u、prev_addr、next_u、next_addr、
  prev_source_rev、next_source_rev、missing_n、ref_absent；册首册尾缺口那一侧留空；两头给了的 u 都核得上才返回位置，只供重认参考，不作落字依据。
读 book-text 的 dev（GUJI_BOOK_TEXT 指向检出，缺省 /home/user/open-guji/book-text；GUJI_BOOK_TEXT_REF 缺省 origin/dev，没有就试 dev）。
"""
from __future__ import annotations

import csv
import json
import os
import subprocess
import sys
from pathlib import Path

BOOK_IDS = {"汉书": "988g89tszv", "后汉书": "988g25ri0x", "三国志": "988g44mdch", "脉经": "99k3i35yww", "史記": "988g3f0wsu",
            "康熙": "988mhdsvsz", "全唐文": "995ejelvk0", "朱楓林集": "98y6h42f41", "殿本": "96mid1ogzk", "全上古文": "98y4ks162q"}
OUT_COLS = ["书", "册", "u", "source_rev", "页图sha256", "现址", "框x", "框y", "框w", "框h", "现书文字", "切法", "结论", "原因"]
CUT_IOU_MIN = 0.5      # cord 框与某一份切法的框重叠到这个比例才算「书文用的是这一份」


def book_id(b: str) -> str:
    b = (b or "").strip()
    return BOOK_IDS.get(b, b)


def _show(bid: str, vol: str, kind: str) -> dict | None:
    root = os.environ.get("GUJI_BOOK_TEXT", "/home/user/open-guji/book-text")
    refs = [os.environ["GUJI_BOOK_TEXT_REF"]] if os.environ.get("GUJI_BOOK_TEXT_REF") else ["origin/dev", "dev"]
    names = []
    for n in (str(vol).zfill(2), str(int(vol)), str(vol).zfill(3)):
        if n not in names:
            names.append(n)
    for ref in refs:
        for n in names:
            p = f"Book/{bid[-3]}/{bid[-2]}/{bid[-1]}/{bid}/default/{n}.{kind}.json"
            r = subprocess.run(["git", "-C", root, "cat-file", "-p", f"{ref}:{p}"], capture_output=True)
            if r.returncode == 0:
                return json.loads(r.stdout)
    return None


class Vol:
    """一册的 book-text 索引：u→(址, 字)、址→(u, 字)、退役表、cord 址→框与页信息。"""

    def __init__(self, bid: str, vol: str, loader=_show):
        self.bid, self.vol = bid, str(vol)
        ch, co = loader(bid, vol, "char"), loader(bid, vol, "cord")
        self.ok = ch is not None
        self.u_max = (ch or {}).get("u_max")
        self.retired = {int(r["u"]): r for r in (ch or {}).get("u_retired") or []}
        self.by_u: dict[int, tuple[str, str]] = {}
        self.by_addr: dict[str, tuple[int, str]] = {}
        for p in (ch or {}).get("pages", []):
            for col in p.get("columns", []):
                for c in col.get("cells", []):
                    if c.get("u") is not None:
                        self.by_u[int(c["u"])] = (c["a"], c.get("c") or "")
                        self.by_addr[c["a"]] = (int(c["u"]), c.get("c") or "")
        self.box: dict[str, list] = {}
        self.page: dict[int, dict] = {}
        for p in (co or {}).get("pages", []):
            self.page[int(p["page"])] = {"rev": ((p.get("producers") or {}).get("cv") or {}).get("rev"),
                                         "sha": (p.get("image") or {}).get("sha256"),
                                         "width": (p.get("image") or {}).get("width")}
            for c in p.get("cells", []):
                self.box[c["a"]] = c.get("box")
        self.has_cord = co is not None
        self.products: Path | None = None        # 一册的产物目录（含 cell_shrink/、char_decide/）；给了才能认备选切法
        self._cuts: dict[int, tuple] = {}

    def cut_boxes(self, page: int):
        """(主切法 {(列,格,半格): [x0,y0,x1,y1]}, 备选切法 {同}, 备选列 AltCols)；读不到 cell_shrink 返回 None。"""
        if page in self._cuts:
            return self._cuts[page]
        r = None
        f = self.products / "cell_shrink" / f"p{page:04d}.json" if self.products else None
        if f is not None and f.exists():
            from .alt_cut import page_alt_cols
            j = json.loads(f.read_text(encoding="utf-8"))
            j = j.get("cell_shrink", j)
            ci = j.get("char_index", j)

            def boxes(cols):
                return {(c["col"], ch["slot"], ch.get("sub") or ""): ch.get("bbox_page")
                        for c in cols or [] for ch in c.get("chars") or []}
            r = (boxes(ci.get("columns")), boxes(ci.get("alt_columns")), page_alt_cols(self.products, page))
        self._cuts[page] = r
        return r


def _iou_xywh(cord: list, b: list | None, width: float | None = None) -> float:
    """cord 框 [x,y,w,h] 与产物框 [x0,y0,x1,y1] 的 IoU；没有框＝0。
    cell_shrink 的 bbox_page 与 cord 的 x 轴方向相反（cord 以页宽右缘起算：x_cord ＝ 页宽 − x_产物），给了页宽就先翻一次。"""
    if not cord or not b:
        return 0.0
    if width:
        b = [width - b[2], b[1], width - b[0], b[3]]
    x0, y0, x1, y1 = cord[0], cord[1], cord[0] + cord[2], cord[1] + cord[3]
    iw, ih = min(x1, b[2]) - max(x0, b[0]), min(y1, b[3]) - max(y0, b[1])
    i = max(0.0, iw) * max(0.0, ih)
    u = (x1 - x0) * (y1 - y0) + (b[2] - b[0]) * (b[3] - b[1]) - i
    return i / u if u > 0 else 0.0


def which_cut(v: Vol, addr: str, box: list) -> tuple[str, str]:
    """这格书文用的是哪份切法。→ (切法, 原因)：切法＝主／备选／未核（没给产物目录）／核不上（两份都对不上，不猜）。
    这一列收尾定下改用备选（alt_cols）就拿 alt_columns 的框比，否则拿 columns 的框；cord 框只和「这一列该用的那一份」比，
    比不上就换另一份比一次，两份都比不上（IoU<CUT_IOU_MIN）按核不上报，不猜。"""
    pg, col, slot = addr.split(":")
    import re
    m = re.fullmatch(r"(-?\d+)([ab]*)", slot)        # 列首补插的格号是负数，如 19:8:-1a
    key = (int(col), int(m[1]), m[2])
    cuts = v.cut_boxes(int(pg))
    if cuts is None:
        return "未核", "没给产物目录（或没有这一页的 cell_shrink），不知道这一列用的是主切法还是备选切法"
    main, alt, alt_cols = cuts
    want_alt = int(col) in alt_cols
    first, second = (("备选", alt), ("主", main)) if want_alt else (("主", main), ("备选", alt))
    for name, bx in (first, second):
        if _iou_xywh(box, bx.get(key), (v.page.get(int(pg)) or {}).get("width")) >= CUT_IOU_MIN:
            return name, ""
    return "核不上", (f"cord 框与这一格的主切法框、备选切法框都对不上（IoU<{CUT_IOU_MIN}；收尾定的是"
                    f"{'备选' if want_alt else '主'}切法），不猜")


def locate(v: Vol, u: int) -> dict:
    """按 u 取现址：成功 → {结论:一致, 现址, 框, 现书文字, source_rev, 页图sha256}；失败 → {结论:错误, 原因}。"""
    if not v.ok:
        return {"结论": "错误", "原因": "书文里没有这一册（book-text dev 读不到 char.json）"}
    if u in v.by_u:
        a, ch = v.by_u[u]
        pg = int(a.split(":")[0])
        info = v.page.get(pg, {})
        box = v.box.get(a)
        out = {"现址": a, "现书文字": ch, "source_rev": info.get("rev") or "", "页图sha256": info.get("sha") or ""}
        if not v.has_cord:
            return {**out, "结论": "错误", "原因": "书文没有这一册的 cord.json，取不到框"}
        if not box:
            return {**out, "结论": "错误", "原因": f"现址 {a} 在 cord 里没有框"}
        cut, why = which_cut(v, a, box)
        if cut == "核不上":
            return {**out, "框": box, "切法": cut, "结论": "错误", "原因": why}
        return {**out, "框": box, "切法": cut, "结论": "一致", **({"原因": ""})}
    if u in v.retired:
        r = v.retired[u]
        return {"结论": "错误", "原因": f"u 已退役（并入 u{r['into']}）" if r.get("into") is not None else "u 已退役（gone）"}
    if v.u_max is not None and u > int(v.u_max):
        return {"结论": "错误", "原因": f"u 超过本册书文 u_max={v.u_max}：账比书文新，书文还没这个号"}
    return {"结论": "错误", "原因": "书文里没有这个 u（既不在现址表也不在退役表）"}


def from_old_address(v: Vol, addr: str, source_rev: str | None) -> tuple[int | None, str]:
    """只有旧址：必须带 source_rev，且与该页现行产物版本一致才换成 u。→ (u, 原因)。"""
    if not source_rev:
        return None, "只有旧地址、没有 u：必须带 source_rev 才能换算"
    try:
        pg = int(str(addr).split(":")[0])
    except ValueError:
        return None, f"旧地址 {addr!r} 不是 页:列:格"
    info = v.page.get(pg)
    if not info:
        return None, f"书文 cord 里没有第 {pg} 页"
    s = str(source_rev)
    if s != (info.get("rev") or "") and not (info.get("sha") and str(info["sha"]).startswith(s)):
        return None, f"旧地址的 source_rev={s} 与书文现行版本（cv {info.get('rev')}）不同，换算不了"
    if addr not in v.by_addr:
        return None, f"旧地址 {addr} 在书文现行版本里没有这一格"
    return v.by_addr[addr][0], ""


def resolve_rows(rows: list[dict], loader=_show, products: str | Path | None = None) -> list[dict]:
    cache: dict = {}
    out = []
    for r in rows:
        b = r.get("书") or r.get("book") or ""
        vol = str(r.get("册") or r.get("vol") or "")
        bid = book_id(b)
        key = (bid, vol)
        if key not in cache:
            cache[key] = Vol(bid, vol, loader)
            cache[key].products = _prod_dir(products, vol)
        v = cache[key]
        base = {"书": b, "册": vol, "u": r.get("u") or ""}
        u_raw = str(r.get("u") or "").strip()
        if u_raw.isdigit():
            res = locate(v, int(u_raw))
            old = r.get("页:列:格") or r.get("旧址")
            if old and res.get("现址") and res["现址"] != old:      # u 对、旧址变了：不算一致，调用方按现址用，别再用旧址
                res = {**res, "结论": "旧址已变", "原因": f"清单旧址 {old} 现在已不是这个 u，现址 {res['现址']}（按 u 取，旧址作废）"}
        else:
            u2, why = from_old_address(v, r.get("页:列:格") or r.get("旧址") or "", r.get("source_rev"))
            res = locate(v, u2) if u2 is not None else {"结论": "错误", "原因": why}
            if u2 is not None:
                base["u"] = u2
        box = res.get("框") or ["", "", "", ""]
        out.append({**base, "source_rev": res.get("source_rev", ""), "页图sha256": res.get("页图sha256", ""), "现址": res.get("现址", ""),
                    "框x": box[0], "框y": box[1], "框w": box[2], "框h": box[3], "现书文字": res.get("现书文字", ""), "切法": res.get("切法", ""),
                    "结论": res["结论"], "原因": res.get("原因", "")})
    return out


def _prod_dir(products, vol) -> Path | None:
    """产物根下这一册的目录（册号两位／不补零都认）；没给或不存在 → None。"""
    if not products:
        return None
    for n in (str(vol), str(vol).zfill(2), str(vol).zfill(3)):
        d = Path(products) / n
        if d.is_dir():
            return d
    return None


def resolve_gaps(rows: list[dict], loader=_show) -> list[dict]:
    """整列缺失：两头给了的 u 都核得上才返回位置；只给一头（册首／册尾）就只核那一头。"""
    cache: dict = {}
    out = []
    for r in rows:
        b = r.get("book") or r.get("书") or ""
        vol = str(r.get("vol") or r.get("册") or "")
        key = (book_id(b), vol)
        if key not in cache:
            cache[key] = Vol(key[0], vol, loader)
        v = cache[key]
        sides = {}
        for s in ("prev", "next"):
            u = str(r.get(f"{s}_u") or "").strip()
            if not u:
                continue
            res = locate(v, int(u)) if u.isdigit() else {"结论": "错误", "原因": f"{s}_u 不是数字"}
            old = r.get(f"{s}_addr")
            if res["结论"] == "一致" and old and res["现址"] != old:
                res = {**res, "提示": f"{s}_addr {old} 现在已不是这个 u（现址 {res['现址']}），定位只认 u"}
            sides[s] = res
        bad = [f"{s}：{x['原因']}" for s, x in sides.items() if x["结论"] != "一致"]
        if not sides:
            bad = ["prev_u、next_u 都没给：无法定位"]
        row = {"book": b, "vol": vol, "missing_n": r.get("missing_n", ""), "ref_absent": r.get("ref_absent", "")}
        for s in ("prev", "next"):
            x = sides.get(s, {})
            row[f"{s}_u"] = r.get(f"{s}_u", "")
            row[f"{s}_现址"] = x.get("现址", "")
            row[f"{s}_source_rev"] = x.get("source_rev", "")
        row["结论"] = "错误" if bad else "一致"
        row["原因"] = "；".join(bad + [x["提示"] for x in sides.values() if x.get("提示")])
        row["用途"] = "只供重认参考，不作落字依据"
        out.append(row)
    return out


def _read(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def _write(rows: list[dict], cols: list[str], path: str | None) -> None:
    f = open(path, "w", encoding="utf-8", newline="") if path else sys.stdout
    try:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t", lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    finally:
        if path:
            f.close()


def add_parser(sub) -> None:
    p = sub.add_parser("cell", help="统一取格：cell at 按 u 取书文现址／框／现字，cell gap 整列缺失按前后格定位（核不上报错）")
    p.add_argument("action", choices=["at", "gap"])
    p.add_argument("list", help="清单 tsv（at：书、册、u[、页:列:格、source_rev]；gap：book、vol、prev_u、next_u…）")
    p.add_argument("-o", "--out", default=None)
    p.add_argument("--products", default=None, help="产物根（<册>/cell_shrink、<册>/char_decide）：给了就按这一列用的切法核框、结果带「切法」列；核不上报错")


def cmd_cell(a) -> int:
    rows = _read(a.list)
    if a.action == "at":
        res = resolve_rows(rows, products=getattr(a, 'products', None))
        _write(res, OUT_COLS, a.out)
    else:
        res = resolve_gaps(rows)
        cols = ["book", "vol", "prev_u", "prev_现址", "prev_source_rev", "next_u", "next_现址", "next_source_rev", "missing_n", "ref_absent", "结论", "原因", "用途"]
        _write(res, cols, a.out)
    bad = [r for r in res if r["结论"] != "一致"]
    print(f"共 {len(res)} 行，一致 {len(res) - len(bad)}，错误 {len(bad)}", file=sys.stderr)
    for r in bad[:50]:
        print(f"  ✗ {r.get('书') or r.get('book')} {r.get('册') or r.get('vol')} u{r.get('u') or r.get('prev_u') or r.get('next_u')}：{r['原因']}", file=sys.stderr)
    return 1 if bad else 0


COMMANDS = {"cell": (add_parser, cmd_cell)}
