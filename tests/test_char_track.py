from guji_manager import char_track as ct


def test_collect_latest_human_and_disagree():
    td = [["001", 1, "躔", "2026-01-01", "human", None, None, None], ["001", 2, "簮", "2026-01-01", "human", None, None, None],
          ["1", 3, "罇", "2026-01-01", "human", None, None, None], ["001", 3, "鐏", "2026-02-01", "human", None, None, None],
          # 匿名号自己确认自己的读者票不算人裁（CV0 12-23）：这条最晚、值＝库首位，若误算人裁 罇 会变成 agree
          ["001", 3, "罇", "2026-03-01", "reader", "anon:aaaaaaaaaaaaaaaa", "anon:aaaaaaaaaaaaaaaa", ""]]
    import json
    pi = [["001", 1, json.dumps({"doc": {"lib_top": [{"c": "躔"}]}})], ["001", 2, json.dumps({"doc": {"lib_top": [{"c": "簪"}]}})],
          ["001", 3, json.dumps({"doc": {"lib_top": [{"c": "罇"}]}})]]

    def q(sql, params):
        rows = td if "text_decision" in sql else pi
        return rows if " OFFSET 0" in sql else []
    tab = ct.collect("w", "b", query=q)
    assert tab == {"躔": {"agree": 1, "disagree": 0}, "簪": {"agree": 0, "disagree": 1}, "罇": {"agree": 0, "disagree": 1}}
    assert ct.gold_cells(tab) == 3
