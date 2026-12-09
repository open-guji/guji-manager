"""12-06 用户定：无法识别字事件从 v=figure＋unk 拆成 v=unrec。第一期读口两种写法都认（GM4）。"""
from guji_manager.feedback import levels as L
from guji_manager.feedback.lint import CONFIRM_V
from guji_manager.cli_cellvotes import EXCLUDE_VS


def test_unk_of_both_forms():
    assert L.unk_of({"v": "unrec", "unk": "左王右旦"}) == "左王右旦"
    assert L.unk_of({"v": "unrec"}) == "无法识别"
    assert L.unk_of({"v": "figure", "unk": "左王右旦"}) == "左王右旦"
    assert L.unk_of({"v": "figure", "alt": "印"}) == ""
    assert L.unk_of({"v": "confirm", "shape": "王"}) == ""


def test_unrec_settles_and_excluded():
    assert "unrec" in L.SETTLED_VS and "unrec" in CONFIRM_V and "unrec" in EXCLUDE_VS
    e = {"kind": "confirm", "target": {"unit": "cell", "key": "B:1:1:1"}, "actor": "user",
         "payload": {"v": "unrec", "unk": "左王右旦", "level": "human", "by": "sheldon", "channel": "web_vote"}}
    assert L.settles_cell(e)


def test_figure_want_unrec_not_landed():
    from guji_manager.collect import figure_want
    want, notes = figure_want({"1:1:1": "票", "1:1:2": "票"},
                              {"1:1:1": {"v": "unrec", "unk": "左王右旦"}, "1:1:2": {"v": "figure"}}, {})
    assert "1:1:1" not in want and any("无法识别字" in n for n in notes)
    assert want["1:1:2"][0] == "□"
