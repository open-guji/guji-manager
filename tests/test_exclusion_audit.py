from guji_manager.ops import exclusion_audit as X


def _row(iid, **kw):
    return {"instance_id": iid, "evidence": ["not_text", "banxin_col:欽定四庫全書"], **kw}


def test_position_rule_odd_left():
    cols = {("01", 5): [1, 2, 3, 8], ("01", 6): [1, 2, 3, 8], ("01", 7): [1, 2, 3, 8], ("01", 8): [2, 3, 8], ("01", 2): [1, 8]}
    rows = [_row("01:5:1:1"), _row("01:5:8:1"), _row("01:6:1:1"), _row("01:6:8:1"), _row("01:7:4:2")]
    r = X.audit(rows, lambda v, p: cols.get((v, p), []))
    c = r["columns"]
    assert c[("01", 5, 1)]["verdict"] == X.MISFIRE       # 奇数页右起第 1 列＝卷首叶题名
    assert c[("01", 5, 8)]["verdict"] == X.TRUE_BANXIN   # 奇数页左缘＝版心
    assert c[("01", 6, 1)]["verdict"] == X.TRUE_BANXIN   # 偶数页右缘＝版心
    assert c[("01", 6, 8)]["verdict"] == X.MISFIRE
    assert c[("01", 7, 4)]["verdict"] == X.MISFIRE       # 中间列
    assert X.audit([_row("01:8:1:1")], lambda v, p: cols.get((v, p), []))["columns"][("01", 8, 1)]["verdict"] == X.TRUE_BANXIN   # 右缘列无字也算外缘
    assert X.audit([_row("01:2:1:1")], lambda v, p: cols.get((v, p), []))["columns"][("01", 2, 1)]["verdict"] == X.UNKNOWN     # 卷首叶
    assert X.audit([_row("01:9:1:1")], lambda v, p: [])["columns"][("01", 9, 1)]["verdict"] == X.UNKNOWN


def test_page_sha_stale_and_stamp():
    rows = [_row("01:5:1:1", page_sha256="aaa"), _row("01:5:1:2")]
    r = X.audit(rows, lambda v, p: [1, 8], sha_of=lambda v, p: "bbb")
    d = r["columns"][("01", 5, 1)]
    assert d["stale"] == 1 and d["unstamped"] == 1 and r["count"][X.OLD_IMAGE] == 1
    assert X.stamp(rows, lambda v, p: "bbb") == 1 and rows[1]["page_sha256"] == "bbb" and rows[0]["page_sha256"] == "aaa"
    assert X.stamp([{"instance_id": "01:5:1:1", "evidence": ["figure"]}], lambda v, p: "x") == 0   # 非规则行不动
