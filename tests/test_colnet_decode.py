"""`colnet` 的切分规则、权重登记与双模共识：不取权重、不要 torch。"""
import inspect

import numpy as np

from guji_manager.colnet import WEIGHTS, decode, dual_consensus, load, weights_path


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


def test_weights_register_g6_and_g6b_keeping_g5_default():
    assert WEIGHTS["g6"] == "ff1ed84279e2f48135acf00b923506035862aa17853bdc21eae99049fa3d95d9"
    assert WEIGHTS["g6b"] == "b536f5f0e801e655f2976b89e08b379212e238475574bc0a3bb3004c7c03b007"
    assert {"g4", "g5", "g6", "g6b"} <= set(WEIGHTS)
    assert inspect.signature(weights_path).parameters["model"].default == "g5"
    assert inspect.signature(load).parameters["model"].default == "g5"


def test_dual_consensus_without_ref():
    a = [("char", 0, 100), ("a", 100, 150), ("b", 102, 151)]
    b = [["b", 104, 149], ["a", 98, 152], ["char", 2, 99]]
    same = dual_consensus(a, b, tol_px=8.0)
    assert same["status"] == "agree" and same["models_agree"] is True
    assert same["strong"] is False and same["weak"] is False
    assert same["max_edge_diff"] == 2.0 and same["count_ref"] is None

    split = dual_consensus(a, [("char", 0, 100), ("char", 100, 150)], tol_px=8.0)
    assert split["status"] == "model_split" and split["models_agree"] is False
    assert split["max_edge_diff"] is None


def test_dual_consensus_with_ref_strong_vs_weak():
    ref = [("char", 0, 200), ("char", 200, 300)]
    m_split = [("char", 0, 100), ("char", 100, 200), ("char", 200, 300)]
    m_split_near = [("char", 1, 98), ("char", 102, 199), ("char", 201, 301)]

    # 两版一致且与现行一致
    ag = dual_consensus(ref, [("char", 2, 199), ("char", 201, 298)], ref_cuts=ref, tol_px=8.0)
    assert ag["status"] == "agree" and ag["a_matches_ref"] is True and ag["b_matches_ref"] is True

    # 两版一致但均与现行分歧 → strong_disagree
    strong = dual_consensus(m_split, m_split_near, ref_cuts=ref, tol_px=8.0)
    assert strong["status"] == "strong_disagree" and strong["strong"] is True and strong["weak"] is False
    assert strong["a_matches_ref"] is False and strong["b_matches_ref"] is False

    # 仅一版与现行分歧 → weak_disagree
    weak_one = dual_consensus(ref, m_split, ref_cuts=ref, tol_px=8.0)
    assert weak_one["status"] == "weak_disagree" and weak_one["weak"] is True and weak_one["strong"] is False
    assert weak_one["a_matches_ref"] is True and weak_one["b_matches_ref"] is False

    # 边界传递性：两版相差 <= tol，但仅一版偏离现行 > tol → weak_disagree
    weak_tol = dual_consensus(
        [("char", 0, 106)], [("char", 0, 112)], ref_cuts=[("char", 0, 100)], tol_px=8.0
    )
    assert weak_tol["models_agree"] is True and weak_tol["status"] == "weak_disagree"
