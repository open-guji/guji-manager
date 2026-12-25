"""账有书无的格里分出「空格」（GM2，12-24；SJ 报：史記账有书无约 8.6 万格多是空格）。

账给整张格网发号，book-text 只收有字的格，所以「账有书无」大多是本来没字的空格。这里用包产物判（不看字间位置本身）：
  INK_NO_TEXT  有墨无字：包 char_decide 里这格有字（放行或待审，说明切出了墨），书文却没有 —— 真缺字，单独列清单；
  BLANK_CELL   空格，有依据（三选一）：
               ① 包 cell_shrink 该格 cell_type=empty、或 cell_traits 该格 p_map.blank≥0.5（包自己标的无墨）；
               ② 整页：包该页 char_decide 一格都没有、且每列 ok（页空，不是列错）；
               ③ 格型：本列已有包切出的格，这一格在最后一个有墨格之后（列尾）或第一个有墨格之前（列首）；
  其余仍记原类（LEDGER_ONLY_CELL／PAGE_BOOK_SHORT_CELL）＝判不出：包里没这格、又夹在两个有墨格之间，或整列包里全无、或没有包产物。
              判不出的要看图（页图墨量）才能定，不并进空格，也不并进有墨无字。
没有 char_decide 的页（史記等旧包只留少数页）改用 cell_shrink：该格 cell_type=char 且 ink_ratio≥INK_MIN（0.10，字格墨量多在 0.17–0.30）算有墨；
cell_type=empty 或 ink_ratio<INK_LOW（0.03）算无墨；介于两者之间判不出。
包产物目录：<products>/<册>/<步骤>/pNNNN.json（fetch_products 的缓存布局）。没有包产物的册整册判不出，不当通过。
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

_ROW = re.compile(r"^(\d+)([ab]?)$")
INK_MIN, INK_LOW = 0.10, 0.03


class PackPages:
    def __init__(self, root: str | Path, vol: str):
        self.dir = Path(root) / vol
        self._cd: dict[int, dict | None] = {}
        self._shr: dict[int, set[str]] = {}
        self._trt: dict[int, set[str]] = {}

    def _load(self, step: str, pg: int):
        f = self.dir / step / f"p{pg:04d}.json"
        if not f.exists():
            return None
        try:
            return json.load(open(f, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            return None

    def char_decide(self, pg: int):
        if pg not in self._cd:
            d = self._load("char_decide", pg)
            if d is None:
                self._cd[pg] = None
            else:
                cols = (d.get("char_decide") or {}).get("columns") or []
                cells = {}
                ok = True
                for c in cols:
                    ok = ok and bool(c.get("ok", True))
                    for x in c.get("chars") or []:
                        cells[x["id"].split(":", 2)[2]] = x
                self._cd[pg] = {"cells": cells, "all_ok": ok, "ncols": len(cols)}
        return self._cd[pg]

    def shrink(self, pg: int):
        """cell_shrink 切出的格：{ '列:格': (cell_type, ink_ratio) }；没有该页返回 None。"""
        if not hasattr(self, "_sh"):
            self._sh = {}
        if pg not in self._sh:
            d = self._load("cell_shrink", pg)
            if d is None:
                self._sh[pg] = None
            else:
                m = {}
                ci = d.get("char_index") or {}
                for key in ("columns", "alt_columns"):
                    for col in ci.get(key) or []:
                        for c in col.get("chars") or []:
                            m[c["id"].split(":", 2)[2]] = (c.get("cell_type"), c.get("ink_ratio"))
                self._sh[pg] = m
        return self._sh[pg]

    def empty_cells(self, pg: int) -> set[str]:
        """包自己标的无墨格：cell_shrink 的 cell_type=empty、cell_traits 的 p_map.blank≥0.5。"""
        if pg not in self._shr:
            s: set[str] = set()
            d = self._load("cell_shrink", pg)
            if d:
                ci = d.get("char_index") or {}
                for key in ("columns", "alt_columns"):
                    for col in ci.get(key) or []:
                        for c in col.get("chars") or []:
                            if c.get("cell_type") == "empty":
                                s.add(c["id"].split(":", 2)[2])
            t = self._load("cell_traits", pg)
            if t:
                for col in (t.get("cell_traits") or {}).get("columns") or []:
                    for c in col.get("chars") or []:
                        pm = ((c.get("evidence") or {}).get("p_map") or {})
                        if (pm.get("blank") or 0) >= 0.5 and c.get("id"):
                            s.add(c["id"].split(":", 2)[2])
            self._shr[pg] = s
        return self._shr[pg]


def judge_fn(root: str | Path, vol: str):
    """→ judge(a) 返回 ('ink'|'blank'|None, 依据)；a＝「页:列:格[ab]」。没有任何包产物的页恒返回 None。"""
    pp = PackPages(root, vol)
    ext: dict[tuple[int, int], tuple[int, int]] = {}

    def inked(pg: int):
        """本页有墨的格 {列:格}：char_decide 里有字的 ∪ cell_shrink 里 char 且墨量够的。"""
        cd = pp.char_decide(pg); sh = pp.shrink(pg)
        s = {k for k, x in (cd or {"cells": {}})["cells"].items() if x.get("char")}
        s |= {k for k, (t, r) in (sh or {}).items() if t == "char" and (r or 0) >= INK_MIN}
        return s

    def extent(pg: int, col: int):
        k = (pg, col)
        if k not in ext:
            rows = [int(_ROW.match(i.split(":")[1]).group(1)) for i in inked(pg)
                    if i.split(":")[0] == str(col) and _ROW.match(i.split(":")[1])]
            ext[k] = (min(rows), max(rows)) if rows else (0, -1)
        return ext[k]

    def judge(a: str):
        parts = a.split(":")
        if len(parts) != 3 or not _ROW.match(parts[2]):
            return None, "格号不规范（叠格后缀等）"
        pg, col, row = int(parts[0]), int(parts[1]), parts[2]
        cd = pp.char_decide(pg); sh = pp.shrink(pg)
        if cd is None and sh is None:
            return None, "无包产物"
        key = f"{col}:{row}"
        x = (cd or {"cells": {}})["cells"].get(key)
        if x is not None:
            return ("ink", "包 char_decide 有字") if x.get("char") else (None, "包有此格但无字")
        if key in pp.empty_cells(pg):
            return "blank", "包标无墨"
        if sh is not None and key in sh:
            t, r = sh[key]
            if t == "empty":
                return "blank", "cell_shrink 标 empty"
            if (r or 0) >= INK_MIN:
                return "ink", f"cell_shrink 墨量 {r:.2f}"
            if (r if r is not None else 1) < INK_LOW:
                return "blank", f"cell_shrink 墨量 {r or 0:.2f}"
            return None, f"cell_shrink 墨量 {r:.2f} 介于有无之间"
        if not inked(pg):
            ok = cd["all_ok"] if cd is not None else True
            return ("blank", "整页无有墨格") if ok else (None, "整页无格但有列报错")
        lo, hi = extent(pg, col)
        if hi < 0:
            return None, "本列包里全无有墨格"
        r = int(_ROW.match(row).group(1))
        if r > hi:
            return "blank", "列尾"
        if r < lo:
            return "blank", "列首"
        return None, "夹在有墨格之间、包里无此格"
    return judge
