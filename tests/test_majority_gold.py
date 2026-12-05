from guji_manager.feedback.majority_gold import compare


def T(*cs):
    return [{"char": c} for c in cs]


def test_compare_counts():
    rows = [{"book": "033", "u": 1, "cell": "a", "group": "jys", "trials": T("己", "己", "已")},
            {"book": "033", "u": 2, "cell": "b", "group": "jys", "trials": T("已", "已", "已")},
            {"book": "033", "u": 3, "cell": "c", "group": "jys", "trials": T("已", "已", "已")},
            {"book": "033", "u": 4, "cell": "d", "group": "jys", "trials": T("己", "已")}]
    r = compare(rows, {("033", 1): "己", ("033", 2): "巳"})
    assert (r["match"], r["wrong"], r["no_gold"], r["no_majority"]) == (1, 1, 1, 1)
