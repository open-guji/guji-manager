from guji_manager.ops import norm_conflicts as N


def test_norm_map_book_override():
    cp = {"default": {"别": "別", "晩": "晚"}, "books": {"b1": {"别": None, "刋": "刊", "_vols": ["01"]}}}
    assert N.norm_map(cp, "b1") == {"晩": "晚", "刋": "刊"} and N.norm_map(cp, "other") == {"别": "別", "晩": "晚"}


def test_conflict_user_clicked_key_text_has_value():
    """殿本 12-23：用户点了「變」、书文现字是归一值「𠮓」→ 加键后点选被当没改动。"""
    norm = {"變": "𠮓", "刋": "刊"}
    cells = {("01", 7): ("1:1:1", "𠮓"), ("01", 8): ("1:1:2", "刊"), ("01", 9): ("1:1:3", "刋")}
    latest = {("01", 7): ("變", "2026-12-23T01:00"), ("01", 8): ("刊", "t"), ("01", 9): ("刋", "t")}
    rows = N.find_conflicts(norm, cells, latest)
    assert [(r["u"], r["人裁字(键)"], r["书文现字(值)"]) for r in rows] == [(7, "變", "𠮓")]
    assert N.find_conflicts(norm, cells, latest, keys={"刋"}) == []
