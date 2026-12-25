"""参校本（整理本）缺字占位的判定——manager 侧唯一入口（2026-12-12，Kanripo □ 当真参校字的彻底修复）。

与 cv `open_guji_cv/utils/gap.py::is_ref_missing` 同口径（manager 不硬依赖 cv，所以各存一份，改一处必改两处，测试 tests/test_refgap.py 钉住）：
〓（私用码未定字）、▣（以图代字）、□（Kanripo 等的阙字方框）、■ 等方块、缅甸文占位 U+1000–109F、私用区码。
None／空串是「无对位」，不是缺字。参照本原数据不改，只在判定处认。新增占位符号只改这里＋cv gap.py。"""
from __future__ import annotations

GAP_SYMBOLS = frozenset("〓▣□")
OTHER_BOX = frozenset("■▢◻◼⬤▲")   # Kanripo 全库普查（12-12，2880 部）：□ 12.7 万、■ 1461、⬤ 852、▲ 714；○ 是句读不算


def ref_missing(ch) -> bool:
    if not ch or not isinstance(ch, str):
        return False
    return any(c in GAP_SYMBOLS or c in OTHER_BOX or 0x1000 <= ord(c) <= 0x109F
               or 0xE000 <= ord(c) <= 0xF8FF or ord(c) >= 0xF0000 for c in ch)
