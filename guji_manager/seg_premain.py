"""标 main 前的硬检查（ZM 11-16，用户「格高异常以后一定要强制检查」）。

`guji seg premain <册…> [--products <根>] [--allow <tsv>]`：对候选包的产物做四条**绝对**检查（不比旧 main，
老错也要报），任何一条命中且不在放行清单里，退出码 3，**不许标 main**：

1. TALL    正文格高 ≥ 1.6 × 本列正文格高中位数（一格含多字／并了邻格；vol14 32:7:14、题名列「法書要」）。
2. FEWER   align_ref 回退原因「格数少于整理本字数」（该列格数不够，整页对不齐、整列进待审；vol16 113:1）。
3. INK_BLANK 判空的正文格墨比 ≥ 0.10（有墨被判空：贴框的「二」、叠连字被并进邻格后留的空格）。
4. SHORT   row_segment 格高 ≤ 0.6 × 本列正文格高中位、cell_shrink 之后字块却长回 ≥ 1.5 × 格高（行线落在字里面、字压进邻格；
   TALL 只看收缩后的字块高，这类格收缩后高度正常，TALL 查不到。GUJI-792 第6项，汉书 32:131:2 第9格「侯」格高 63px、字块 107px）。
   **扁块不报**（12-21 WYG P0-C）：字块宽／高 ≥ `SHORT_FLAT_ASPECT`（2.0）是一横的字（「一」「二」、断句横），字身本来就矮，
   行线格矮是对的；汉书 53 册实扫 54 条 SHORT 命中里 49 条是这类（宽高比 2.7–3.8、块高 0.3–0.5× 中位），真 SHORT（32:131:2、32:181:5、52:127:8、53:6:3）
   字块长回近整字、宽高比 1.0–1.3。

放行清单 TSV：每行 `册<TAB>页<TAB>列[<TAB>原因]`（页或列写 * 通配），已看图确认无害的列放这里。
为什么是绝对检查：`guji seg gate` 只拦回退，main 里已有的老错、新增而不更坏的错它都不报，格高异常因此一直漏。
"""
from __future__ import annotations

import json
import statistics
from pathlib import Path

TALL_RATIO = 1.6
INK_BLANK = 0.10
SLIVER_RATIO = 0.4   # INK_BLANK 只查高度够得上一个字的空格；框线残片（vol01 157–203 列尾 11px 的格）不报
MIN_CELLS = 4
SHORT_RATIO = 0.6    # SHORT：row_segment 格高 ≤ 本列中位 × 此值
SHORT_GROW = 1.5     # SHORT：cell_shrink 字块高 ≥ 格高 × 此值（光是矮不报：列尾残格、「一」字格本来就矮）
SHORT_FLAT_ASPECT = 2.0   # SHORT：字块宽／高 ≥ 此值＝一横的字（「一」「二」），不报


def load_allow(path: str | Path | None) -> set[tuple[str, str, str]]:
    out: set[tuple[str, str, str]] = set()
    if not path:
        return out
    for ln in Path(path).read_text(encoding="utf-8").splitlines():
        p = ln.split("\t")
        if len(p) >= 3 and not ln.startswith("#"):
            out.add((p[0], p[1], p[2]))
    return out


def _allowed(allow, book: str, page: int, col: int) -> bool:
    return any(a[0] == book and a[1] in ("*", str(page)) and a[2] in ("*", str(col)) for a in allow)


def _body(y: dict) -> bool:
    # 字头大字并格（cv row_segment big_head，字典类刻本）本来占 2 格高：不进「正文格高中位」、不报 TALL
    return (y.get("slot", 0) > 0 and not y.get("sub") and y.get("step3_kind") != "jiazhu"
            and "big_head" not in (y.get("flags") or []))


def _flat(y: dict) -> bool:
    """字块扁（宽／高 ≥ SHORT_FLAT_ASPECT）：一横的字（「一」「二」），字身本来就矮。没有宽度数据当不扁。"""
    h, w = y.get("height") or 0, y.get("width") or 0
    return h > 0 and w / h >= SHORT_FLAT_ASPECT


def _raw_heights(row_segment: dict | None) -> dict[tuple[int, int], float]:
    """{(列, 格号): row_segment 格高}。"""
    out: dict[tuple[int, int], float] = {}
    for c in ((row_segment or {}).get("cells") or {}).get("columns", []):
        for y in c.get("cells", []):
            if y.get("kind") == "char" and y.get("y1") is not None and y.get("y0") is not None:
                out[(c["col"], y.get("slot"))] = float(y["y1"]) - float(y["y0"])
    return out


def scan_page(cell_shrink: dict, align_ref: dict | None, row_segment: dict | None = None) -> list[tuple[int, str, str]]:
    """返回 [(列, 类, 说明)]。"""
    hits: list[tuple[int, str, str]] = []
    raw = _raw_heights(row_segment)
    for c in (cell_shrink.get("char_index") or {}).get("columns", []):
        ch = [y for y in c.get("chars", []) if _body(y)]
        if len(ch) < MIN_CELLS:
            continue
        hs = [y["height"] for y in ch if y.get("cell_type") != "empty" and y.get("height")]
        if not hs:
            continue
        med = statistics.median(hs)
        for y in ch:
            if y.get("height", 0) >= TALL_RATIO * med and y.get("cell_type") != "empty":
                hits.append((c["col"], "TALL", f"格{y['slot']} 高 {y['height']:.0f}＝{y['height'] / med:.2f}×中位 {med:.0f}"))
            elif (y.get("cell_type") != "empty" and (c["col"], y.get("slot")) in raw
                  and raw[(c["col"], y["slot"])] <= SHORT_RATIO * med
                  and y.get("height", 0) >= SHORT_GROW * raw[(c["col"], y["slot"])]
                  and not _flat(y)):
                hits.append((c["col"], "SHORT", f"格{y['slot']} 行线格高 {raw[(c['col'], y['slot'])]:.0f}"
                             f"＝{raw[(c['col'], y['slot'])] / med:.2f}×中位 {med:.0f}，收缩后字块高 {y['height']:.0f}"))
            elif (y.get("cell_type") == "empty" and (y.get("ink_ratio") or 0) >= INK_BLANK
                  and y.get("height", 0) >= SLIVER_RATIO * med):   # 矮于正文格 0.4 倍的是框线残片（列尾 tail_junk），不是字
                hits.append((c["col"], "INK_BLANK", f"格{y['slot']} 判空但墨比 {y['ink_ratio']:.2f}"))
    fb = ((align_ref or {}).get("align_ref") or {}).get("coord_fallback") or {}
    for k, v in fb.items():
        if "格数少于" in str(v):
            hits.append((int(k), "FEWER", str(v)))
    return hits


def run(books: list[str], products: Path, allow: set, pages: set[int] | None = None, read: dict | None = None) -> list[tuple]:
    """``read`` 给了就填 {册: (读的目录, 读到的页数)}——一页都没读到不能算「0 命中＝过」（读错包根、册名对不上、包没取下来）。"""
    rows = []
    for b in books:
        d = products / b / "cell_shrink"
        n = 0
        for f in sorted(d.glob("p*.json")):
            pg = int(f.stem[1:])
            if pages and pg not in pages:
                continue
            n += 1
            ar = products / b / "align_ref" / f.name
            rs = products / b / "row_segment" / f.name
            hits = scan_page(json.loads(f.read_text(encoding="utf-8")),
                             json.loads(ar.read_text(encoding="utf-8")) if ar.exists() else None,
                             json.loads(rs.read_text(encoding="utf-8")) if rs.exists() else None)
            for col, kind, why in hits:
                if not _allowed(allow, b, pg, col):
                    rows.append((b, pg, col, kind, why))
        if read is not None:
            read[b] = (str(d), n)
    return rows
