"""首发判停接 align-gate（GUJI_V01_ALIGN_GATE=1，缺省关）：未对位·待审的页／列转留人审，疑切分和别的算法原因照停。"""
from pathlib import Path

from guji_manager import seg_align_gate as ag
from guji_manager.launch import v01


def _rows():
    mk = lambda cell, reason: {"cell": cell, "reason": reason, "fate": "算法再处理"}
    return [mk("2:35:1:2", "seg_page_unaligned"), mk("2:44:3:1", "seg_col_unaligned"),
            mk("2:90:1:1", "seg_page_unaligned"), mk("2:35:2:2", "seg_defect"), mk("2:44:4:1", "seg_col_unaligned")]


def test_relief(monkeypatch):
    monkeypatch.setattr(ag, "run", lambda books, root, **k: [
        {"key": "2:35", "verdict": "未对位·待审"}, {"key": "2:44:3", "verdict": "未对位·待审"},
        {"key": "2:90", "verdict": "疑切分"}])
    rows = _rows()
    assert v01.align_relief(Path("/x"), "2", rows) == 2
    fates = [r["fate"] for r in rows]
    assert fates[0].startswith("留人审") and fates[1].startswith("留人审")
    assert fates[2] == "算法再处理"            # 疑切分照停
    assert fates[3] == "算法再处理"            # seg_defect 不动
    assert fates[4] == "算法再处理"            # 同页另一列没被判未对位
