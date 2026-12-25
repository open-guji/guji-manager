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


def _col(chars, refs, head="9:1:1", sub=""):
    mach = {f"{head}:{i + 1}{sub}": c for i, c in enumerate(chars)}
    ref = {f"{head}:{i + 1}{sub}": c for i, c in enumerate(refs)}
    return mach, ref


def test_column_shift_runs_both_directions_and_two_cells():
    # 机器：甲乙丙丁戊；整理本整段错后一格（ref[s]＝mach[s-1]）→ e=-1：mach[s]＝ref[s+1]
    mach, ref = _col("甲乙丙丁戊己", "子甲乙丙丁戊")
    got = H.shift_run_cells(mach, ref)
    assert set(got) == {"9:1:1:1", "9:1:1:2", "9:1:1:3", "9:1:1:4", "9:1:1:5"} and set(got.values()) == {1}
    mach, ref = _col("甲乙丙丁戊己", "乙丙丁戊己子")                         # 反方向
    assert set(H.shift_run_cells(mach, ref).values()) == {-1}
    mach, ref = _col("甲乙丙丁戊己", "子丑甲乙丙丁")                         # 错开两格
    assert set(H.shift_run_cells(mach, ref).values()) == {2}


def test_column_shift_swap_pair_and_short_run_not_flagged():
    mach, ref = _col("甲翟瞿乙丙", "甲瞿翟乙丙")                              # 两字互换（汉书 02 册 翟／瞿）：只 2 格、方向相反
    assert H.shift_run_cells(mach, ref) == {}
    mach, ref = _col("甲乙丙丁", "甲乙丙丁")
    assert H.shift_run_cells(mach, ref) == {}
    mach, ref = _col("甲乙丙丁", "甲甲乙丁")                                  # 连续只 2 格
    assert H.shift_run_cells(mach, ref) == {}


def test_column_shift_jiazhu_sides_are_separate():
    machA, refA = _col("甲乙丙丁", "子甲乙丙", sub="a")
    machB, refB = _col("戊己庚辛", "戊己庚辛", sub="b")
    got = H.shift_run_cells({**machA, **machB}, {**refA, **refB})
    assert got and all(k.endswith("a") for k in got)


def test_pack_ref_none_in_shift_column_but_machine_kept(monkeypatch):
    mach, ref = _col("甲乙丙丁戊己", "子甲乙丙丁戊")
    monkeypatch.setattr(H, "_page_streams", lambda d, pg: (mach, ref))
    monkeypatch.setattr(H, "_final_stream", lambda d, pg, fb: fb)
    monkeypatch.setattr(H, "_coord_ref", lambda d, pg: ref)
    monkeypatch.setattr(H, "ref_char_in_dir", lambda d, cid: ref.get(cid))
    monkeypatch.setattr(H, "machine_char_in_dir", lambda d, cid: mach.get(cid))
    monkeypatch.setattr(H, "_pack_cell", lambda ws, book, key, u: (Path("/x/9"), "9:1:1:3"))
    assert H.pack_ref_char("ws", "9", "1:1:3", 1) is None
    assert H.pack_machine_char("ws", "9", "1:1:3", 1) == "丙"                  # 机器首选本身是对的，不动
    assert "错位" in H.pack_shift_suspect("ws", "9", "1:1:3", 1)


def test_pack_cell_stops_on_alt_cut_column(monkeypatch, tmp_path):
    """备选切法列：包里的格号和书文（主切）差一格（首格 slot=-1），按号取会取到邻格 → 先停（CV4 1159）。"""
    monkeypatch.setattr(H, "_pack_vol_dir", lambda ws, book: tmp_path)
    monkeypatch.setattr(H, "_uid_ledger", lambda book: {7: "142:1:1", 8: "142:2:1"})
    monkeypatch.setattr(H, "_pack_main_problem", lambda ws, d: None)
    import guji_manager.alt_cut as AC
    monkeypatch.setattr(AC, "page_alt_cols", lambda root, page: {1})
    assert H._pack_cell("ws", "24", "142:1:1", 7) is None
    assert H._pack_cell("ws", "24", "142:2:1", 8) == (tmp_path, f"{tmp_path.name}:142:2:1")


def test_backing_verdict_card_open_cur_is_not_landed():
    """换包把有字图证据的机器首选填进 □、卡保持打开：现字不算「已落」，「只保留不新放」两条例外不适用（CV0 12-25）。"""
    kw = dict(variant=lambda a, b: {a, b} == {"戸", "户"}, tongjia_chars=frozenset(), tongjia_pair=lambda a, b: False)
    from guji_manager.basis_class import MACHINE_SAME
    ok = H.backing_verdict(MACHINE_SAME, "戸", "戸", "户", "戸", ["戸", "户"], **kw)
    assert ok["ok"] and ok["landed_only"]                                   # 卡已关、书文已落：照旧只保留
    bad = H.backing_verdict(MACHINE_SAME, "戸", "戸", "户", "戸", ["戸", "户"], card_open=True, **kw)
    assert not bad["ok"]                                                    # 卡开着：不收
    tj = H.backing_verdict(MACHINE_SAME, "鼓", "鼓", None, "鼓", ["鼓"], variant=lambda a, b: False, tongjia_chars=frozenset("鼓"), tongjia_pair=lambda a, b: False, card_open=True)
    assert not tj["ok"]
