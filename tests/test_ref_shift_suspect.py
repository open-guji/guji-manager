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
    _fake(monkeypatch, {"1:1:5a": "宋"}, {"1:1:5a": "宋", "1:1:6a": "宋"})
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5a")
    _fake(monkeypatch, {"1:1:5a": "宋"}, {"1:1:5a": "宋", "1:1:6b": "宋"})        # a 侧的邻格是 6a，不看 6b
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5a") is None


def test_pack_readers_return_none_when_suspect(monkeypatch):
    _fake(monkeypatch, {"60:8:9a": "宋"}, {"60:8:9a": "宋", "60:8:10a": "宋"})
    monkeypatch.setattr(H, "_pack_cell", lambda ws, book, key, u: (Path("/x/39"), "39:60:8:9a"))
    assert H.pack_ref_char("ws", "39", "60:8:9a", 1) is None
    assert H.pack_machine_char("ws", "39", "60:8:9a", 1) is None
    assert H.pack_unreadable("ws", "39", "60:8:9a", 1) is False                   # 包读得到，不算「读不到」


def test_pack_cell_goes_by_u_not_key(monkeypatch, tmp_path):
    """CV0 12-25 1094：册有身份账时按 u 取包里的格（账现行切分的格号），取不到 u／账里没有这个 u 一律停，不退回按格号。"""
    d = tmp_path / "products" / "9"; d.mkdir(parents=True)
    monkeypatch.setattr(H, "_pack_vol_dir", lambda ws, book: d)
    monkeypatch.setattr(H, "_pack_main_problem", lambda ws, dd: None)
    monkeypatch.setattr(H, "_uid_ledger", lambda book: {7: "3:2:5", 8: "3:2:6"})
    assert H._pack_cell("ws", "9", "1:1:1", 7) == (d, "9:3:2:5")        # 书文旧切分格键 1:1:1，包里是 3:2:5：按 u
    assert H._pack_cell("ws", "9", "1:1:1", None) is None                # 取不到 u 就停
    assert H._pack_cell("ws", "9", "1:1:1", 99) is None                  # 账里没有这个 u
    monkeypatch.setattr(H, "_uid_ledger", lambda book: None)             # 册没账：老路（按格键＋书文现址）
    monkeypatch.setattr(H, "_cur_addr", lambda ws, book, u: "1:1:1")
    assert H._pack_cell("ws", "9", "1:1:1", 7) == (d, "9:1:1:1")


def test_only_listed_chars_are_suspect(monkeypatch):
    """全书扫描 185 格命中里 7 格是真重复字（氊、主…），只有「宋」（校记○被读成宋）才拦。"""
    for ch in ("氊", "主", "䕫", "揚"):
        _fake(monkeypatch, {"1:1:5": ch}, {"1:1:5": ch, "1:1:6": ch})
        assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5") is None
    _fake(monkeypatch, {"1:1:5": "宋"}, {"1:1:5": "宋", "1:1:6": "宋"})
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5")
    monkeypatch.setenv("GUJI_SHIFT_SUSPECT_CHARS", "氊宋")
    _fake(monkeypatch, {"1:1:5": "氊"}, {"1:1:5": "氊", "1:1:6": "氊"})
    assert H.shift_suspect_in_dir(Path("/x/9"), "9:1:1:5")
