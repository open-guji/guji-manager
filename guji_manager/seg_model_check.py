"""`guji seg model-check <册>`：拿切字模型（`colnet`）与一册现行产物逐列比字框位置，报可能漏框、并字的列（CV2，12-24）。

**只是复核提示**：不当放行闸、不自动改切（CV0 12-24）。真假由书线看图定，漏框、并字的由书线补整列钉。

- 产物的框取终裁视图：`char_decide.alt_cols` 有该列就读备选切分（`alt_cut.pick_columns`）。没墨的空框不算。
- 比位置，不比格数：多一个框线空格、少一个字，格数正好抵消（17 列真切错，比位置抓 16，比格数抓 8）。
- 不查：非正文页（目录、职名、表格页，`page_kinds`＋版面闸页型）、不到 `MIN_SHORT` 格的列（列窗量不准）。
- 「少字」列＝这里书文少几个字：漏框和两字并一框都算，先补这些。
- 类型分两档。**先看**：漏框、并字、一字两框。**另放**（误报多，不催）：框带进邻字、版框线、多框、整格半格写法不同。
- 每行带 u、现址、现址框（cord 坐标 [x,y,w,h]，左上原点）、source_rev（该页 cell_shrink 的 cv 提交）。漏框的地方本来没有格，u 留空，
  另给前后格的 u，现址框是模型认为该有字的位置。u 从身份账来，且账里的框要与产物的框对得上才写，对不上写明原因。
"""
from __future__ import annotations

import csv
import json
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MIN_CELLS = 6          # 一列至少几格才查
MIN_SHORT = 3          # 短列（段末、题名）至少几格；列宽借同页别的列
INK_MIN = 0.02         # 框内墨占比低于它当空框
INK_LEVEL = 0.35       # 比纸暗出本列明暗差的这么多就算墨
CORE = (0.12, 0.08)    # 判模型的格是不是空的，左右、上下各让开格宽、格高的这么多
CORE_LEVEL = 0.5       # 同上，墨色要比纸暗出明暗差的这么多
COVER = 0.5            # 盖住对方这么多算盖着
MIXED_COVER = 0.8      # 整格＋半格两种写法的模型格，都被盖住这么多才算并字
OVERRUN = 0.3          # 框边越过模型的格边这么多个格高才报「框带进邻字」
WHOLE, WHOLE_WEAK = "整列没框", "整列没框？字少"      # 逐列比对看不见的：整列落在列窗外，或有列窗却一个字都没有
FIRST = (WHOLE, "漏框", "并字", "一字两框")
SECOND = (WHOLE_WEAK, "框带进邻字", "版框线", "多框", "整格半格写法不同")
COLS = ["书", "册", "页:列", "类型", "u", "source_rev", "现址", "框x", "框y", "框w", "框h", "包里的字", "少字", "前格u", "后格u", "列文字", "说明"]


@dataclass
class Box:
    """产物的一格：side＝f 整格／a 右半／b 左半；x0,y0,x1,y1 是产物坐标（x 与原图镜像）。"""
    side: str
    box: list[float]
    slot: int
    sub: str
    cid: str = ""
    ink: float = 1.0

    @property
    def y0(self) -> float:
        return self.box[1]

    @property
    def y1(self) -> float:
        return self.box[3]


@dataclass
class Alarm:
    kind: str
    at: Box | None                       # 出问题的格；漏框没有
    y0: float
    y1: float
    side: str
    note: str = ""
    prev: Box | None = None
    next: Box | None = None
    also: list[Box] = field(default_factory=list)
    missing: int = 0                     # 这里少几个字


def _cover(a0: float, a1: float, b0: float, b1: float) -> float:
    """[b0,b1] 有多少落在 [a0,a1] 里。"""
    return max(0.0, min(a1, b1) - max(a0, b0)) / max(1.0, b1 - b0)


def compare(cells: list[Box], model: list[tuple[str, float, float]]) -> list[Alarm]:
    """一列的产物框与模型的格 → 报警。纯几何，两边 y 同一坐标。"""
    prod = [c for c in cells if c.ink > INK_MIN]
    mod = [({"char": "f", "a": "a", "b": "b"}[k], u, v) for k, u, v in model]
    if not prod or not mod:
        return []
    h = statistics.median(v - u for _, u, v in mod)
    top, bot = min(u for _, u, _ in mod), max(v for _, _, v in mod)
    ok = lambda p, m: p.side == m[0] or "f" in (p.side, m[0])
    covers = {i: [m for m in mod if ok(p, m) and _cover(p.y0, p.y1, m[1], m[2]) >= COVER] for i, p in enumerate(prod)}
    inside = {j: [i for i, p in enumerate(prod) if ok(p, m) and _cover(m[1], m[2], p.y0, p.y1) >= COVER] for j, m in enumerate(mod)}
    out, merged, blamed = [], set(), set()
    for i, p in enumerate(prod):
        ms = covers[i]
        halves = {m[0] for m in ms}
        stacked = [m for m in ms if m[0] == ms[0][0]] if ms else []
        pair = p.side == "f" and {"a", "b"} <= halves
        # 整格与半格叠在一起，多半是模型自己在同一个字上给了两种写法；两格都几乎整个在框里才算并字
        mixed = "f" in halves and len(halves) > 1 and all(_cover(p.y0, p.y1, m[1], m[2]) >= MIXED_COVER for m in ms)
        if len(stacked) > 1 or pair or mixed:
            out.append(Alarm("并字", p, p.y0, p.y1, p.side, f"一框占模型 {len(ms)} 格"))
            merged.update(id(m) for m in ms)
            blamed.add(i)
    for j, m in enumerate(mod):
        held = [i for i in range(len(prod)) if m in covers[i]]
        # 半格框本来只装半个字；整格标准的一个字被左右劈开也算一字两框，由同侧、上下叠着的几框判
        inn = [i for i in inside[j] if prod[i].side == m[0] or m[0] == "f"]
        if len(inn) > 1 and _distinct(prod, inn):
            out.append(Alarm("一字两框", prod[inn[0]], m[1], m[2], m[0], f"模型一格里有 {len(inn)} 框", also=[prod[i] for i in inn[1:]]))
            blamed.update(inn)
        elif not held and not inside[j] and id(m) not in merged:
            near = [c for c in prod if ok(c, m)]
            out.append(Alarm("漏框", None, m[1], m[2], m[0], "模型认为这里有字，包里没有框",
                             prev=max((c for c in near if c.y0 < m[1]), key=lambda c: c.y0, default=None),
                             next=min((c for c in near if c.y0 >= m[1]), key=lambda c: c.y0, default=None)))
    for i, p in enumerate(prod):
        if i in blamed:
            continue
        c = (p.y0 + p.y1) / 2
        same = [m for m in mod if m[0] == p.side and m[1] - .1 * h <= c <= m[2] + .1 * h]
        if not same:
            cross = [m for m in mod if ok(p, m) and m[1] <= c <= m[2]]
            if cross:
                out.append(Alarm("整格半格写法不同", p, p.y0, p.y1, p.side, f"包里{_side(p.side)}，模型{_side(cross[0][0])}"))
            else:
                edge = p.y1 <= top + .3 * h or p.y0 >= bot - .3 * h
                out.append(Alarm("版框线" if edge else "多框", p, p.y0, p.y1, p.side, "模型认为这里没有字"))
            continue
        m = min(same, key=lambda m: abs((m[1] + m[2]) / 2 - c))
        up, dn = m[1] - p.y0, p.y1 - m[2]
        if max(up, dn) > OVERRUN * h:
            edge = (up > OVERRUN * h and m[1] <= top + 1) or (dn > OVERRUN * h and m[2] >= bot - 1)
            out.append(Alarm("版框线" if edge else "框带进邻字", p, p.y0, p.y1, p.side, f"上边多 {max(0, up):.0f}、下边多 {max(0, dn):.0f} 像素"))
    return sorted(out, key=lambda a: (a.y0, a.side))


def missing(a: Alarm, cells: list[Box], model: list[tuple[str, float, float]]) -> int:
    """报警处少几个字：并字、漏框的地方连上下各一格，模型有几格、包里只有几框。字挤在一框里也是丢字（书文一框只出一个字），
    不能只看漏框（脉经「當溫之」的「之」、夹注「寸寸」，12-25）。框只是偏了的数得平，记 0。"""
    if a.kind not in ("并字", "漏框"):
        return 0
    prod = [c for c in cells if c.ink > INK_MIN]
    mod = [({"char": "f"}.get(k, k), u, v) for k, u, v in model]
    hit = [m for m in mod if _cover(a.y0, a.y1, m[1], m[2]) >= COVER and (a.side == "f" or m[0] in ("f", a.side))]
    if not hit:
        return 0
    pair = 1 if a.at is not None and a.at.side == "f" and {"a", "b"} <= {m[0] for m in hit} else 0
    best = 0
    for s in ("a", "b") if a.side == "f" else (a.side,):
        ms = sorted((m for m in mod if m[0] in ("f", s)), key=lambda m: m[1])
        idx = [i for i, m in enumerate(ms) if m in hit]
        if not idx:
            continue
        near = ms[max(0, idx[0] - 1):idx[-1] + 2]
        y0, y1 = near[0][1], near[-1][2]
        best = max(best, len(near) - sum(p.side in ("f", s) and y0 <= (p.y0 + p.y1) / 2 <= y1 for p in prod))
    # 邻格也丢了字时差数会把邻格的一起算进来（全唐文 039:54:8 半列连丢 12 字，每处都报 3）：一处最多算它自己的
    return min(max(0, best) + pair, 1 if a.kind == "漏框" else max(1, len(hit) - 1))


def _side(s: str) -> str:
    return {"f": "整格", "a": "右半格", "b": "左半格"}[s]


def _distinct(prod: list[Box], idx: list[int]) -> bool:
    """几框不是同一段夹注左右并排的一对（a 与 b 同高不算劈）。"""
    sides = [prod[i].side for i in idx]
    return any(sides.count(s) > 1 for s in sides) or "f" in sides


def column_boxes(col: dict) -> list[Box]:
    return [Box(q.get("sub") or "f", [float(v) for v in q["bbox_page"]], int(q["slot"]), q.get("sub") or "", q.get("id") or "")
            for q in col.get("chars") or [] if q.get("bbox_page") and q.get("cell_type") == "char"]


def emptied_at(col: dict, a: Alarm) -> tuple[Box, list[str]] | None:
    """漏框的地方包里其实有格、却判了空（`cell_type: empty`）→ (那格, 旗)。
    叠框图照样画得出它的框，但它不出字块、不识字，字进不了书文：只看框会误判成「有框，误报」（汉书 9 处「日」，12-25）。"""
    best, got = COVER, None
    for q in col.get("chars") or []:
        b = q.get("bbox_page")
        if not b or q.get("cell_type") != "empty" or a.side != "f" and (q.get("sub") or a.side) != a.side:
            continue
        c = _cover(a.y0, a.y1, float(b[1]), float(b[3]))
        if c >= best:
            best, got = c, (Box(q.get("sub") or "f", [float(v) for v in b], int(q["slot"]), q.get("sub") or "", q.get("id") or ""), list(q.get("flags") or []))
    return got


def _span(col: dict) -> tuple[np.ndarray, float, float] | None:
    """一列格框的 (框数组, 左边, 右边)，左右取稳健分位；没有框返回 None。"""
    a = np.array([q["bbox_page"] for q in col.get("chars") or [] if q.get("bbox_page")], float)
    return (a, float(np.percentile(a[:, 0], 10)), float(np.percentile(a[:, 2], 90))) if len(a) else None


def page_width(cols: list[dict]) -> float | None:
    """这一页的常见列宽（格数够的列的中位）；一列都不够返回 None。"""
    ws = [s[2] - s[1] for s in map(_span, cols) if s is not None and len(s[0]) >= MIN_CELLS]
    return statistics.median(ws) if ws else None


def check_column(col: dict, gray: np.ndarray, predict: Callable, width: float | None = None) -> tuple[list[Alarm], list] | None:
    """一列（cell_shrink 的列字典）＋整页灰度图 → (报警, 模型的格)；量不准列窗的不查，返回 None。
    格数不到 `MIN_CELLS` 的短列自己量不准宽，借 `width`（`page_width`）；不到 `MIN_SHORT` 格的不查。"""
    span = _span(col)
    if span is None or len(span[0]) < (MIN_SHORT if width else MIN_CELLS):
        return None
    a, x0, x1 = span
    w = gray.shape[1]
    wd, cx = (x1 - x0) * 1.15, (x0 + x1) / 2          # 列窗：格框左右边的稳健宽度，上下各外扩约一字
    if len(a) < MIN_CELLS:
        wd = max(wd, width * 1.15)
    l0, l1 = max(0, w - int(cx + wd * .62)), min(w, w - int(cx - wd * .62))
    y0, y1 = max(0, int(a[:, 1].min() - wd)), min(gray.shape[0], int(a[:, 3].max() + wd))
    if l1 - l0 < 40:
        return None
    lo, hi = np.percentile(gray[y0:y1:2, l0:l1:2], [2, 85])
    dark = hi - INK_LEVEL * max(30.0, float(hi - lo))      # 墨色阈按本列明暗定：淡印页的字也算墨

    def ink(yy0: float, yy1: float, xx0: float, xx1: float, dark: float = dark) -> float:
        z = gray[int(max(0, yy0)):int(yy1), int(max(0, xx0)):int(xx1)]
        return float((z < dark).mean()) if z.size else 0.0

    cells = column_boxes(col)
    for c in cells:
        c.ink = ink(c.y0, c.y1, w - c.box[2], w - c.box[0])
    # 大半空白的列，列内暗端取不到字墨（只取到界行、纸斑），空白会被当成有字；拿包里已有字框里的墨色作底（字貫 29:9 整列空白报 15 条）
    px = [gray[int(max(0, c.y0)):int(c.y1):2, int(max(0, w - c.box[2])):int(w - c.box[0]):2].ravel() for c in cells if c.ink > INK_MIN]
    px = np.concatenate(px) if px else np.empty(0)
    lo_in = min(float(lo), float(np.percentile(px, 2))) if px.size else float(lo)
    core_dark = hi - CORE_LEVEL * max(30.0, float(hi) - lo_in)
    model = [(k, u + y0, v + y0) for k, u, v in predict(gray[y0:y1, l0:l1])]
    # 模型画在空白上的格不算字。只量格的中间一块、按更深的墨色算：四边是界行、书名框线，灰度页的空半格里还有背面透过来的淡墨（康熙）
    left, right = w - x1, w - x0
    half = {"char": (left, right), "a": ((left + right) / 2, right), "b": (left, (left + right) / 2)}

    def has_ink(kind: str, u: float, v: float) -> bool:
        a0, a1 = half[kind]
        dx, dy = (a1 - a0) * CORE[0], (v - u) * CORE[1]
        return ink(u + dy, v - dy, a0 + dx, a1 - dx, core_dark) > INK_MIN

    model = [m for m in model if has_ink(*m)]
    got = compare(cells, model)
    for q in got:
        q.missing = missing(q, cells, model)
    return got, model


class UidIndex:
    """身份账的现行 u：按页、按框认（同页 IoU ≥ 0.5），不按格号猜。"""

    def __init__(self, led):
        self.pages = led.latest() if led is not None else {}

    def find(self, page: int, cord: list[float]) -> tuple[int | None, str, str]:
        """→ (u, 现址 页:列:格, 原因)。"""
        from .uid.match import iou, xywh_to_box
        d = self.pages.get(page)
        if d is None:
            return None, "", "身份账没有这一页"
        k, s = max(((k, iou(xywh_to_box(b), xywh_to_box(cord))) for k, b in (d.get("boxes") or {}).items() if b), key=lambda t: t[1], default=("", 0.0))
        if s < 0.5:
            return None, "", "身份账里没有对得上的框（账与这个包不是同一份切分）"
        return int(d["map"][k]), k.split(":", 1)[1], ""


def ledger_for(ws_id: str, vol: str):
    """这册的身份账：本机数据目录有就读本机，没有从中心库取这一册；都没有返回 None。"""
    from .uid.ledger import Ledger
    led = Ledger.load(vol)
    if led.exists:
        return led
    from .datastore import d1conn
    from .uid.archive_ready import _ledger_from_db
    led = _ledger_from_db(d1conn.connect(), ws_id, vol)
    return led if led.latest() else None


def _source_revs(vol_dir: Path) -> dict[int, str]:
    out = {}
    f = vol_dir / "cell_shrink" / "_manifest.jsonl"
    for line in f.read_text(encoding="utf-8").splitlines() if f.exists() else []:
        r = json.loads(line)
        if r.get("status") == "ok" and str(r.get("key", "")).startswith("p"):
            out[int(r["key"][1:5])] = str(r.get("cv_commit") or r.get("code_rev") or "")[:8]
    return out


def _texts(vol_dir: Path, page: int) -> dict[str, str]:
    from .products_io import decide_page_dir, layer_strict
    f = decide_page_dir(vol_dir, None, f"p{page:04d}") / f"p{page:04d}.json"
    try:
        lay = layer_strict(json.loads(f.read_text(encoding="utf-8")))
    except (OSError, ValueError, KeyError):
        return {}
    return {q["id"]: q.get("char") or "□" for c in lay.get("columns") or [] for q in c.get("chars") or []}


def check_volume(vol_dir: Path, get_image: Callable[[int], object | None], predict: Callable, *, book: str = "", vol: str = "",
                 nonbody: dict[str, str] | None = None, pages: set[int] | None = None, uids: UidIndex | None = None,
                 on_column: Callable | None = None, on_page: Callable | None = None) -> dict:
    """一册 → {rows: [清单行], checked, short, no_image: [页], skipped: [页], whole_unchecked: [页]}。
    `on_column(页, 列字典, 报警, 灰度图, 模型的格)`、`on_page(页, 整列没框的命中, 灰度图)` 给出图用。"""
    from .alt_cut import cell_shrink_columns
    from .page_leak import page_types
    ptypes, revs = page_types(vol_dir), _source_revs(vol_dir)
    res: dict = {"rows": [], "checked": 0, "short": 0, "alarmed": 0, "no_image": [], "skipped": [], "whole_unchecked": []}
    for f in sorted((vol_dir / "cell_shrink").glob("p*.json")):
        page = int(f.stem[1:5])
        if pages and page not in pages:
            continue
        if str(page) in (nonbody or {}) or ptypes.get(page, "body") != "body":
            res["skipped"].append(page)
            continue
        im = get_image(page)
        if im is None:
            res["no_image"].append(page)
            continue
        gray = np.asarray(im.convert("L") if hasattr(im, "convert") else im)
        whole = whole_columns(vol_dir, page, gray)
        if whole is None:
            res["whole_unchecked"].append(page)
        elif whole:
            res["rows"] += [_whole_row(q, book, vol, page, revs.get(page, "")) for q in whole]
            if on_page:
                on_page(page, whole, gray)
        text = _texts(vol_dir, page)
        cols = cell_shrink_columns(json.loads(f.read_text(encoding="utf-8")), vol_dir, page)
        width = page_width(cols)
        for col in cols:
            r = check_column(col, gray, predict, width)
            if r is None:
                res["short"] += 1
                continue
            got, model = r
            res["checked"] += 1
            if not got:
                continue
            res["alarmed"] += 1
            res["rows"] += [_row(a, col, gray.shape[1], book, vol, page, revs.get(page, ""), text, uids) for a in got]
            if on_column:
                on_column(page, col, got, gray, model)
    return res


def _cord(box: list[float], width: int) -> list[float]:
    """产物框（x 与原图镜像）→ cord 框 [x,y,w,h]。"""
    return [round(width - box[2], 1), round(box[1], 1), round(box[2] - box[0], 1), round(box[3] - box[1], 1)]


def _row(a: Alarm, col: dict, width: int, book: str, vol: str, page: int, rev: str, text: dict[str, str], uids: UidIndex | None) -> dict:
    boxes = [q["bbox_page"] for q in col["chars"] if q.get("bbox_page")]
    x0, x1 = min(b[0] for b in boxes), max(b[2] for b in boxes)
    mid = (x0 + x1) / 2
    where = a.at.box if a.at else [x0, a.y0, x1, a.y1]
    if a.at is None and a.side in "ab":                 # 产物坐标与原图镜像：右半行（a）x 小
        where = [x0, a.y0, mid, a.y1] if a.side == "a" else [mid, a.y0, x1, a.y1]
    cord = _cord(where, width)

    def u_of(b: Box | None) -> tuple[str, str, str]:
        if b is None or uids is None:
            return "", "", "" if b is None else "没取身份账"
        u, addr, why = uids.find(page, _cord(b.box, width))
        return ("" if u is None else str(u)), addr, why

    u, addr, why = u_of(a.at)
    note = "；".join(t for t in (a.note, why) if t)
    if a.also:
        note += "；另一框 u " + "、".join(u_of(b)[0] or "无" for b in a.also)
    here = f"{page}:{col['col']}:{a.at.slot}{a.at.sub}" if a.at else f"{page}:{col['col']}（无格）"
    emp = emptied_at(col, a) if a.at is None else None
    if emp:
        here = f"{page}:{col['col']}:{emp[0].slot}{emp[0].sub}（判空）"
        note = f"包里有这格的框，但判成空格（旗 {'、'.join(emp[1]) or '无'}），字进不了书文"
    return {"书": book, "册": vol, "页:列": f"{page}:{col['col']}", "类型": a.kind, "u": u, "source_rev": rev, "现址": addr or here,
            "框x": cord[0], "框y": cord[1], "框w": cord[2], "框h": cord[3],
            "包里的字": text.get(a.at.cid, "") if a.at else "", "少字": a.missing or "", "前格u": u_of(a.prev)[0], "后格u": u_of(a.next)[0],
            "列文字": "".join(text.get(q.get("id") or "", "") for q in col["chars"]), "说明": note}


def whole_columns(vol_dir: Path, page: int, gray: np.ndarray) -> list[dict] | None:
    """这一页整列没有框的地方：[{类型, 列, 框 [x0,y0,x1,y1]（原图左上原点）, 说明}]；缺 border_detect／column_warp 算不出返回 None（没查，不是没有）。

    判据全用 `col_leak` 现成的两项，不另立：网格外整列墨 `outer_ink`（A 档进先看；B 档条里有鱼尾，多半是版心，也进先看由人看；C 档字少，另放）、
    有列窗却 0 字的 `check_page` uncovered（版心、邻叶残字不算）。"""
    from . import col_leak as cl
    f = f"p{page:04d}.json"
    win_dir = next((vol_dir / d for d in cl.WIN_DIRS if (vol_dir / d / f).is_file()), None)
    bd = _json(vol_dir / "border_detect" / f)
    if bd is None or win_dir is None:
        return None
    wins = {c["col"]: c for c in ((_json(win_dir / f) or {}).get("column_windows") or {}).get("columns") or []}
    thr = cl.load_thresholds()
    oi = cl.outer_ink(bd, wins, gray, thr)
    if oi is None:
        return None
    w, out = gray.shape[1], []
    vs = bd["borders"]["verticals"]
    top, bot = (float(statistics.median(c[k] for c in wins.values())) for k in ("border_top_y", "border_bottom_y"))
    if oi["档"]:
        side = [k for k in "RL" if (oi[k]["rows"] >= 1 and oi[k]["frame"] is not None) or oi[k]["rows"] >= 3]
        weak = oi["档"] == "C"
        for k in side:
            x = w - float(cl._xat(vs[0] if k == "R" else vs[-1], (top + bot) / 2))
            x0, x1 = (x, x + oi["pit"]) if k == "R" else (x - oi["pit"], x)
            out.append({"类型": WHOLE_WEAK if weak else WHOLE, "列": "右缘外" if k == "R" else "左缘外", "框": [max(0.0, x0), top, min(float(w), x1), bot],
                        "说明": f"最外一条列线之外还有字墨 {oi[k]['rows']} 行（{oi['档']} 档）" + ("；条里有鱼尾，可能是版心" if oi[k]["tail"] else "")
                        + "。补不了钉，要改这页的列线"})
    from .products_io import decide_page_dir
    f_dec = decide_page_dir(vol_dir, None, Path(f).stem) / f      # 新旧目录名都认（GUJI-903）
    if f_dec.is_file() or (vol_dir / "cell_shrink" / f).is_file():
        from .products_io import layer_strict
        try:
            if f_dec.is_file():
                cols = layer_strict(json.loads(f_dec.read_text(encoding="utf-8"))).get("columns") or []
            else:      # 只重切到切字步的试跑没有定字层：用切字的列，不然整列 0 字会不声不响地漏报（新唐書 02 试切丢 7 列没报）
                cols = [{**c, "chars": [q for q in c.get("chars") or [] if q.get("cell_type") != "empty"]}
                        for c in (_json(vol_dir / "cell_shrink" / f) or {}).get("char_index", {}).get("columns") or []]
        except (ValueError, KeyError):
            cols = []
        geom = {c["col"]: c for c in ((_json(vol_dir / "column_geometry" / f) or {}).get("column_geometry") or {}).get("columns") or []}
        seals = [tuple(q["bbox"]) for q in ((_json(vol_dir / "seal_detect" / f) or {}).get("seals") or {}).get("seals") or []]
        for r in cl.check_page(cols, geom, wins, cl.canonical_gray(gray), seals, thr)["uncovered"] if cols else []:
            if r["原因"] in ("banxin_by_cut", "neighbor_leaf"):
                continue
            c = wins[r["列"]]
            xs = [w - float(cl._xat(c[k], (top + bot) / 2)) for k in ("left_line", "right_line")] if "left_line" in c else [0.0, float(w)]
            out.append({"类型": WHOLE, "列": r["列"], "框": [min(xs), top, max(xs), bot], "说明": f"有列窗，一个字都没有（{r['原因']}）"})
    return out


def _json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _whole_row(q: dict, book: str, vol: str, page: int, rev: str) -> dict:
    x0, y0, x1, y1 = q["框"]
    return dict.fromkeys(COLS, "") | {"书": book, "册": vol, "页:列": f"{page}:{q['列']}", "类型": q["类型"], "source_rev": rev, "现址": f"{page}:{q['列']}（无格）",
                                      "框x": round(x0, 1), "框y": round(y0, 1), "框w": round(x1 - x0, 1), "框h": round(y1 - y0, 1), "说明": q["说明"]}


def page_tile(gray: np.ndarray, hits: list[dict], title: str) -> np.ndarray:
    """整页小图，没框的那一列画红框（先看档）或橙框（字少）。"""
    import cv2
    k = min(1000 / gray.shape[0], 754 / gray.shape[1])
    im = cv2.cvtColor(cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_GRAY2BGR)
    for q in hits:
        p = [int(v * k) for v in q["框"]]
        cv2.rectangle(im, (p[0], p[1]), (p[2], p[3]), (0, 0, 230) if q["类型"] == WHOLE else (0, 140, 255), 3)
    out = np.full((1026, 760, 3), 255, np.uint8)
    out[26:26 + im.shape[0], :im.shape[1]] = im
    cv2.putText(out, title, (2, 18), cv2.FONT_HERSHEY_SIMPLEX, .6, (0, 0, 0), 1, cv2.LINE_AA)
    return out


def cuts_row(vol: str, page: int, col: int, model: list[tuple[str, float, float]]) -> dict:
    """模型的格 → `guji seg model-cuts` 收的切线行：书线看图认定模型对的列，`--only` 点名就能转成整列钉草稿。"""
    return {"id": f"{vol}:{page}:{col}", "cells": [[k, round(float(a), 1), round(float(b), 1)] for k, a, b in model]}


def write_rows(rows: list[dict], path: Path) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS, delimiter="\t", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


# ---- 看图：每列左边画包里的框、右边画模型的格，报警处标出来 ----

TILE_W, TILE_H = 150, 1000


def tile(col: dict, alarms: list[Alarm], gray: np.ndarray, model: list[tuple[str, float, float]], title: str) -> np.ndarray:
    """一列一张小图；报警在列里偏一处就只放大那一段（上下各留 4 字），看得清笔画。"""
    import cv2
    w = gray.shape[1]
    boxes = column_boxes(col)
    x0, x1 = min(b.box[0] for b in boxes), max(b.box[2] for b in boxes)
    wd = x1 - x0
    lo, hi = min(a.y0 for a in alarms) - 4 * wd, max(a.y1 for a in alarms) + 4 * wd
    y0, y1 = max(0, int(max(lo, min(b.y0 for b in boxes) - wd))), min(gray.shape[0], int(min(hi, max(b.y1 for b in boxes) + wd)))
    l0, l1 = max(0, int(w - x1 - wd * .12)), min(w, int(w - x0 + wd * .12))
    if y1 - y0 < 8 or l1 - l0 < 8:                   # 列的框本身就坏了（出页、没宽度），图画不出来，清单照出
        return np.full((TILE_H + 26, TILE_W * 2 + 12, 3), 255, np.uint8)
    k = min(TILE_W / (l1 - l0), TILE_H / (y1 - y0))
    one = cv2.resize(gray[y0:y1, l0:l1], (max(1, round((l1 - l0) * k)), max(1, round((y1 - y0) * k))), interpolation=cv2.INTER_AREA)
    pair = []
    bad = {id(b) for a in alarms for b in [a.at, *a.also] if b is not None}
    where = {(round(b.y0), b.side) for a in alarms for b in [a.at, *a.also] if b is not None}
    for which in (0, 1):
        im = cv2.cvtColor(one, cv2.COLOR_GRAY2BGR)
        if which == 0:
            for b in boxes:
                hot = id(b) in bad or (round(b.y0), b.side) in where
                p = [int((w - b.box[2] - l0) * k), int((b.y0 - y0) * k), int((w - b.box[0] - l0) * k), int((b.y1 - y0) * k)]
                cv2.rectangle(im, (p[0], p[1]), (p[2], p[3]), (0, 0, 230) if hot else (200, 160, 60), 2 if hot else 1)
        else:
            mid, right = im.shape[1] // 2, im.shape[1] - 3
            for q, u, v in model:
                a, b = (3, right) if q == "char" else (mid + 1, right) if q == "a" else (3, mid - 1)
                miss = any(x.kind == "漏框" and abs(x.y0 - u) < 2 for x in alarms)
                cv2.rectangle(im, (a, int((u - y0) * k)), (b, int((v - y0) * k)), (0, 140, 255) if miss else (60, 150, 40), 2 if miss else 1)
        pair.append(im)
    body = np.hstack([pair[0], np.full((len(one), 6, 3), 255, np.uint8), pair[1]])
    out = np.full((TILE_H + 26, max(TILE_W * 2 + 12, body.shape[1] + 6), 3), 255, np.uint8)
    out[26:26 + len(body), :body.shape[1]] = body[:TILE_H]
    cv2.putText(out, title, (2, 18), cv2.FONT_HERSHEY_SIMPLEX, .5, (0, 0, 0), 1, cv2.LINE_AA)
    return out


def write_sheets(tiles: list[np.ndarray], out_dir: Path, stem: str, per: int = 8) -> list[Path]:
    import cv2
    out_dir.mkdir(parents=True, exist_ok=True)
    made = []
    for i in range(0, len(tiles), per):
        p = out_dir / f"{stem}-{i // per + 1:02d}.jpg"
        cv2.imencode(".jpg", np.hstack(tiles[i:i + per]), [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tofile(str(p))
        made.append(p)
    return made
