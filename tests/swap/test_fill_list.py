import pytest
from guji_manager.swap import booktext as bt


def test_fill_list_roundtrip_and_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(bt, "fill_list_path", lambda t, v: tmp_path / t / f"fill_first_choice_vol{int(v):02d}.tsv")
    with pytest.raises(FileNotFoundError):
        bt.read_fill_list("tid", 3)                      # 读不到不当空
    bt._write_fill_list("tid", 3, [{"格": "1:1:1", "u": 5, "字": "日", "卡号": "pi_a"}], "abcdef1234567")
    bt._write_fill_list("tid", 3, [{"格": "1:1:1", "u": 5, "字": "月", "卡号": "pi_a"}, {"格": "1:1:2", "u": 6, "字": "星", "卡号": "pi_b"}], "fff")
    rows = bt.read_fill_list("tid", 3)
    assert [(r["格号"], r["填的字"], r["换包批或提交号"]) for r in rows] == [("1:1:1", "月", "fff"), ("1:1:2", "星", "fff")]


def test_shipped_fill_lists_parse():
    rows = bt.read_fill_list("988g44mdch", 14)
    assert len(rows) == 51 and {r["卡状态"] for r in rows} == {"开着", "已关/撤"}
