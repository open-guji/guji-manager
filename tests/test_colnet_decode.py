"""`colnet.decode` 的切分规则：logit 手写，不取权重、不要 torch。"""
import numpy as np

from guji_manager.colnet import decode


def _logit(ends, edge=6.0, n=None):
    """整字列：每格占用很确定，格界处界线 logit 为 `edge`，其余为负。`ends` 是各格的界（时间步）。"""
    n = n or ends[-1] + 4
    lg = np.full((6, n), -6.0, np.float32)
    lg[0, ends[0]:ends[-1]] = 6.0
    lg[3, ends] = edge
    return lg


def test_thin_yi_between_tall_chars_keeps_its_own_cell():
    """「一」只有邻字三成高、界线不算很强，也要自成一格。"""
    cells = decode(_logit([4, 14, 24, 34, 37, 47, 57]))
    assert [c[0] for c in cells] == ["char"] * 6
    assert (cells[3][1], cells[3][2]) == (34 * 4, 37 * 4)


def test_thin_yi_at_column_end_keeps_its_own_cell():
    assert len(decode(_logit([4, 14, 24, 34, 44, 47], n=60))) == 5


def test_weak_line_inside_a_char_does_not_split_it():
    lg = _logit([4, 14, 24, 34, 44])
    lg[3, 27] = 1.0
    assert len(decode(lg)) == 4
