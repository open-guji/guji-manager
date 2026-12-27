"""「这条人裁要书文落成什么字」的唯一取法（12-27 殿本己／已／巳 30 格误报后定；GM4＋GM3 共用）。

- 旧控制台的裁定有两栏：``value`` 是图上刻的形，``extra.reading`` 是文意该读的字（己／已／巳 这类才填）。书文落的是文意栏，
  所以拿 ``value`` 去比书文会把「本来一致」报成不同。**有 reading 就用 reading**，没有才用 value。
- 比较一律过本书归一表（``charnorm``）：登记过的归一（删→刪、內→内 …）不算差异。
- 找「有没有更新的裁定」只按（册＋u），不按旧格号：重编页号后一格的旧格号会等于别格的（殿本 12-27 查出 4 格撞号）。
"""
from __future__ import annotations

import json
from pathlib import Path


def effective_value(value, extra=None) -> str:
    """人裁要落的字：``extra.reading`` 非空取它，否则 ``value``。extra 可以是 dict、JSON 串或 None；读不懂就当没有。"""
    ex = extra
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = None
    if isinstance(ex, dict):
        rd = ex.get("reading")
        if isinstance(rd, str) and rd.strip():
            return rd.strip()
    return value or ""


def norm_for(ws: str, ws_root: str | Path | None = None, book: str | None = None):
    """本书归一表：先 cv 书配置，再在 ``ws_root`` 下找以工作区 id 开头的数据目录读 ``config/codepoints.yaml``；都读不到＝空表（按字面比）。"""
    from ..charnorm import CharNorm, codepoints_of, load_norm
    n = load_norm(ws)
    if n:
        return n
    if ws_root:
        for d in sorted(Path(ws_root).glob(f"{ws}*")):
            m = codepoints_of(d, book or ws)
            if m:
                return CharNorm(m)
    return n


def same_as_text(text, value, extra, norm) -> bool:
    """书文现字就是这条人裁要的字（读文意栏、过归一表）。"""
    return norm.same(text, effective_value(value, extra))
