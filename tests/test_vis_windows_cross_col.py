"""T2（GM3 12-13）：裁定键窗口按整页读序拼接——列末格（槽 21、22）的右窗带下一列开头；整页最后一列的列末格右窗为空（不跨页）。"""
from guji_manager.final_review import pack


def _seq(cols):
    return [{"id": f"001:1:{c}:{s}", "char": ch, "admit": True} for c, chars in cols for s, ch in enumerate(chars, 1)]


def test_column_end_right_window_includes_next_column():
    seq = _seq([(1, "一二三四五"), (2, "六七八九十")])
    win = pack.vis_windows(seq, {}, 3, {"001:1:1:5", "001:1:2:5"})
    assert win["001:1:1:5"][1] == "六七八"      # 列末格右窗＝下一列前 3 字
    assert win["001:1:2:5"][1] == ""            # 页末不跨页
