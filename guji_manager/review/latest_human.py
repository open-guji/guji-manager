"""「这条人裁要书文落成什么字」的唯一取法（12-27 殿本己／已／巳 30 格误报后定；GM4＋GM3 共用）。

- 旧控制台的裁定有两栏：``value`` 是图上刻的形，``extra.reading`` 是文意该读的字。**只有混用字组（己已巳 这类）里书文落的是文意栏**，
  拿 ``value`` 比书文会把「本来一致」报成不同；非混用字组（卽／即、厯／歷）书文跟刻形 value（殿本 12-28 实测 68:25）。取法见 ``effective_value``。
- 比较一律过本书归一表（``charnorm``）：登记过的归一（删→刪、內→内 …）不算差异。
- 找「有没有更新的裁定」只按（册＋u），不按旧格号：重编页号后一格的旧格号会等于别格的（殿本 12-27 查出 4 格撞号）。
"""
from __future__ import annotations

import json
from pathlib import Path


_MIXED: list | None = None


def same_mixed_group(a: str, b: str) -> bool:
    """a、b 是不是同一混用字组（cv 登记，己已巳、日曰、千干、戌戍、土士、天夭…）。读不到登记时退回己已巳（不缓存，下一次再试）。"""
    global _MIXED
    if _MIXED is None:
        try:
            from .._cv import wenyi_groups
            _MIXED = [set(c) for c in wenyi_groups().values()]
        except Exception as e:  # noqa: BLE001
            import sys
            print(f"⚠ 读不到 cv 混用字组登记（{type(e).__name__}: {e}），reading 暂只认己已巳，其它混用组按 value 落——请查 cv 版本", file=sys.stderr)
            return a in "己已巳" and b in "己已巳"
    return any(a in c and b in c for c in _MIXED)


def effective_value(value, extra=None) -> str:
    """人裁要落的字（全 manager 读人裁的唯一取法）：``extra.reading`` 与 ``value`` 同属一个混用字组（己已巳、日曰…）时取 reading（刻形「巳」、文意「已」），
    否则取 ``value``。**非混用字组的 reading 不取**：殿本 12-28 实测，value 卽／厯／𨽾／𠮓 配 reading 即／歷／隸／變 的 68 格，书文都是 value（跟刻形）；
    reading 里还有拼音首字母之类的杂值。extra 可以是 dict、JSON 串或 None；读不懂就当没有。"""
    ex = extra
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            ex = None
    if isinstance(ex, dict):
        rd = ex.get("reading")
        if isinstance(rd, str) and len(rd.strip()) == 1 and value and rd.strip() != value and same_mixed_group(value, rd.strip()):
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
