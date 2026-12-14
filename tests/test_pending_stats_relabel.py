from guji_manager.pending_stats import relabel_matrix


def test_relabel_matrix_counts():
    old = [{"vol": "1", "cell": "1", "u": "10", "pending_reason": "lib_missing"},
           {"vol": "1", "cell": "2", "u": "11", "pending_reason": "lib_missing"},
           {"vol": "1", "cell": "3", "u": "12", "pending_reason": "seg_defect"}]
    new = [{"vol": "1", "cell": "1", "u": "10", "pending_reason": "lib_own_zero"},
           {"vol": "1", "cell": "2", "u": "11", "pending_reason": "lib_missing"},
           {"vol": "1", "cell": "9", "u": "99", "pending_reason": "seg_defect"}]
    m = relabel_matrix(old, new)
    assert (m["relabeled"], m["unchanged"], m["gone"], m["added"], m["net"]) == (1, 1, 1, 1, 0)
    assert m["relabeled"] + m["unchanged"] + m["gone"] == m["n_old"]
    assert m["matrix"]["seg_defect→(已无)"] == 1
