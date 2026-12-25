"""圈号格错位疑（12-25）：校记「○」整理本没有，邻格的字被对到圈格上，机器首选也读成同字：两条依据都当不信。"""
from pathlib import Path

from guji_manager import ai_hold as H


def _fake(monkeypatch, ref, mach):
    monkeypatch.setattr(H, "ref_char_in_dir", lambda d, cid: ref.get(cid.split(":", 1)[1]))
    monkeypatch.setattr(H, "machine_char_in_dir", lambda d, cid: mach.get(cid.split(":", 1)[1]))


def test_circle_cell_shifted_ref_is_suspect(monkeypatch):
    # 60:8:9a 图上是圈：整理本把后一格的「宋」对到它上面、机器也读成宋；10a 才是真宋，整理本无字
    _fake(monkeypatch, {"60:8:9a": "宋"}, {"60:8:9a": "宋", "60:8:10a": "宋"})
    assert "错位疑" in H.shift_suspect_in_dir(Path("/x/39"), "39:60:8:9a")
    assert H.shift_suspect_in_dir(Path("/x/39"), "39:60:8:10a") is None          # 真宋那格整理本无字，不命中


def test_real_double_char_not_suspect(monkeypatch):
    # 真叠字（往往）：相邻格整理本有字
    _fake(monkeypatch, {"1:1:5": "往", "1:1:6": "往"}, {"1:1:5": "往", "1:1:6": "往"})
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5") is None


def test_neighbor_other_char_or_missing_not_suspect(monkeypatch):
    _fake(monkeypatch, {"1:1:5": "甲"}, {"1:1:5": "甲", "1:1:6": "乙"})
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5") is None
    _fake(monkeypatch, {"1:1:1": "甲"}, {"1:1:1": "甲"})                         # 列首，前格不存在
    assert H.shift_suspect_in_dir(Path("/x/1"), "9:1:1:1") is None


def test_jiazhu_same_side_neighbor_only(monkeypatch):
    _fake(monkeypatch, {"1:1:5a": "甲"}, {"1:1:5a": "甲", "1:1:6a": "甲"})
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5a")
    _fake(monkeypatch, {"1:1:5a": "甲"}, {"1:1:5a": "甲", "1:1:6b": "甲"})        # a 侧的邻格是 6a，不看 6b
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5a") is None


def test_pack_readers_return_none_when_suspect(monkeypatch):
    _fake(monkeypatch, {"60:8:9a": "宋"}, {"60:8:9a": "宋", "60:8:10a": "宋"})
    monkeypatch.setattr(H, "_pack_cell", lambda ws, book, key, u: (Path("/x/39"), "39:60:8:9a"))
    assert H.pack_ref_char("ws", "39", "60:8:9a", 1) is None
    assert H.pack_machine_char("ws", "39", "60:8:9a", 1) is None
    assert H.pack_unreadable("ws", "39", "60:8:9a", 1) is False                   # 包读得到，不算「读不到」


import pytest

_REAL = [("98y4ks162q-quan-shang-gu-wen", "001", "62:1:23", "號"), ("98y4ks162q-quan-shang-gu-wen", "001", "174:6:2", "吳"),
         ("995ejelvk0-quan-tang-wen", "053", "138:5:4", "以")]


@pytest.mark.parametrize("ws,vol,key,ch", _REAL)
def test_real_pack_counterexamples_not_suspect(ws, vol, key, ch):
    """GM4 给的不该拦的反例（SGW 號／吳、QTW 以）：有本机取过的包才跑，没有就跳过。"""
    d = next((r / "guji-workspace" / ws / "products" / vol for r in (Path.home(), Path("/home/user")) if (r / "guji-workspace" / ws / "products" / vol / "glyph_match").is_dir()), Path("/nonexistent"))
    if not (d / "glyph_match").is_dir():
        pytest.skip("本机没取这册包")
    cid = f"{vol}:{key}"
    assert H.ref_char_in_dir(d, cid) == ch and H.machine_char_in_dir(d, cid) == ch
    assert H.shift_suspect_in_dir(d, cid) is None
