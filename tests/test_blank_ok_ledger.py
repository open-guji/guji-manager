"""允许变空表台账校验：waive 里每格必须在台账里且状态「生效」；台账读不到、环境变量没设都报错（GM4 12-28）。"""
import pytest

from guji_manager import blank_ok as B

HEAD = "书\tws\t册\tu\t格号\t书文现字\t依据\t事件号\t看图人\t日期\t状态\t备注\t写法\n"
LEDGER = HEAD + "脉经\t99k3i35yww\t01\t9853\t58:11:20\t慁\tx\te\tMJ\t2026-12-28\t生效\t\tw\n" \
                "汉书\t988g89tszv\t01\t30938\t10:5:21a\t翳\tx\te\tWYG\t2026-12-28\t待确认，不放行\t\tw\n"


def _reason(*items):
    return ";".join(f"{i}=依据" for i in items)


def test_effective_row_passes_and_pending_or_missing_refused(tmp_path, monkeypatch):
    t = tmp_path / "t.tsv"
    t.write_text("# 注释\n" + LEDGER, encoding="utf-8")
    monkeypatch.setenv("GUJI_BLANK_OK_TABLE", str(t))
    assert B.allowed("99k3i35yww", "1", _reason("99k3i35yww:01:9853")) == {9853: "依据"}
    assert B.allowed("脉经", "01", _reason("脉经:01:9853")) == {9853: "依据"}                # 书名也认
    with pytest.raises(SystemExit, match="不在允许变空表台账"):
        B.allowed("988g89tszv", "01", _reason("988g89tszv:01:30938"))                          # 待确认不放行
    with pytest.raises(SystemExit, match="不在允许变空表台账"):
        B.allowed("99k3i35yww", "02", _reason("99k3i35yww:02:9853"))                           # 别册同号 u 不在台账
    assert B.allowed("x", "1", "") == {}                                                       # 没写放行格：不查台账


def test_unreadable_or_unset_table_refused(tmp_path, monkeypatch):
    r = _reason("99k3i35yww:01:9853")
    monkeypatch.delenv("GUJI_BLANK_OK_TABLE", raising=False)
    with pytest.raises(SystemExit, match="没设 GUJI_BLANK_OK_TABLE"):
        B.allowed("99k3i35yww", "01", r)
    monkeypatch.setenv("GUJI_BLANK_OK_TABLE", str(tmp_path / "nope.tsv"))
    with pytest.raises(SystemExit, match="读不到"):
        B.allowed("99k3i35yww", "01", r)
