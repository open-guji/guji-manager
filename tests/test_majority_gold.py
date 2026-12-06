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


def test_source_class_and_by_source():
    from guji_manager.feedback.majority_gold import source_class
    assert source_class("anon:sheldon") == "用户本人" and source_class("anon:010088dcf43c462b") == "用户本人"
    assert source_class("anon:010088dc") == "其他匿名" or source_class("anon:010088dc") == "线自判"   # 只比完整 16 位
    assert source_class("SJ-sheldon-bot") == "来源不明"                     # 不做子串匹配
    assert source_class("member:KPMPK8HK", "sheldon") == "用户本人"        # 本人会员号（Sheldon 12-06）
    assert source_class("member:ABCD1234") == "member"
    assert source_class("anon:SJ-cmp-1201") == "线自判"                  # 各线自判不是人裁（#1919）
    assert source_class("anon:0123456789abcdef") == "其他匿名"            # 其他匿名单列（Book 12-06）
    assert source_class(None, "sheldon") == "用户本人" and source_class(None, "local-dev@127.0.0.1") == "来源不明"
    rows = [{"book": "033", "u": 1, "cell": "a", "group": "jys", "trials": T("己", "己", "已")},
            {"book": "033", "u": 2, "cell": "b", "group": "jys", "trials": T("已", "已", "已")}]
    r = compare(rows, {("033", 1): "己", ("033", 2): "巳"}, source={("033", 1): "用户本人", ("033", 2): "member"})
    assert r["by_source"] == {"用户本人": {"match": 1, "wrong": 0}, "member": {"match": 0, "wrong": 1}}
