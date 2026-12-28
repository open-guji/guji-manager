from guji_manager.ai_hold import jiazhu_ai_allowed as A

CTX = {"L": "管蔡相武庚", "R": "商及旦攝政"}


R2 = [{"char": "舊", "conf": "high"}, {"char": "舊", "conf": "high"}]


def test_ok_with_ref_and_two_route_wenyi():
    """§25（12-27）：整理本同字＋basis=wenyi_2lu 两路 high 同字才放。"""
    assert A("舊", {"ctx": CTX, "ref": "舊", "machine": "售", "basis": "wenyi_2lu", "routes": R2}, variants=frozenset())[0]


def test_ref_only_or_machine_only_not_allowed():
    assert not A("舊", {"ctx": CTX, "ref": "舊", "machine": "售"}, variants=frozenset())[0]
    assert not A("舊", {"ctx": CTX, "machine": "舊", "ref": "", "cand": "舊售"}, variants=frozenset())[0]
    ok, why = A("九", {"ctx": CTX, "machine": "九", "ref": "", "cand": "九丸"}, variants=frozenset())
    assert not ok
    assert A("九", {"ctx": CTX, "machine": "丸", "ref": "九", "cand": "九丸", "basis": "wenyi_2lu",
                    "routes": [{"char": "九", "conf": "high"}] * 2}, variants=frozenset())[0]


def test_no_ctx_or_short_ctx_not_allowed():
    assert not A("舊", {"ref": "舊"}, variants=frozenset())[0]                         # 老事件没有 ctx
    assert not A("舊", {"ctx": {"L": "武", "R": "商"}, "ref": "舊"}, variants=frozenset())[0]
    assert not A("舊", {"ctx": {"L": "□□□", "R": "〓〓"}, "ref": "舊"}, variants=frozenset())[0]


def test_flags_and_variant_pairs_block():
    assert not A("舊", {"ctx": CTX, "ref": "舊", "hold_flag": "variant_tie"}, variants=frozenset())[0]
    assert not A("舊", {"ctx": CTX, "ref": "舊", "pending_reason": "diff_hold"}, variants=frozenset())[0]
    assert not A("户", {"ctx": CTX, "ref": "户", "machine": "戸"}, variants=frozenset({frozenset("户戸")}))[0]


def test_no_second_evidence():
    assert not A("甲", {"ctx": CTX, "ref": "乙", "machine": "丙"}, variants=frozenset())[0]


def test_jiazhu_batch_open_listed(monkeypatch, tmp_path):
    from guji_manager import ai_hold
    f = tmp_path / "批.txt"
    f.write_text("# x\nkx-a-1223\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_JB", f)
    assert ai_hold.jiazhu_batch_open("kx-a-1223") and ai_hold.jiazhu_batch_open("kx-a-1223~2")
    assert not ai_hold.jiazhu_batch_open("R-other") and not ai_hold.jiazhu_batch_open(None)


def test_batch_cell_ok_blocks_empty_ctx_and_mismatch():
    from guji_manager.ai_hold import jiazhu_batch_cell_ok as f
    ok = {"basis": "carved_form", "lib_gap": 0.05, "cand_id": "c1", "cand_origin": {"level": "human", "how": "cluster_pick", "event": "e1"}, "cand_u": 7, "u": 8, "lib1": "爲", "vision": "爲", "lib1_ref_only": False, "ctx": {"L": "子曰其", "R": "之謂也"}}
    assert f("爲", ok)[0] is True
    assert f("爲", {**ok, "ctx": {"L": "", "R": ""}})[0] is False          # 上下文为空
    assert f("爲", {**ok, "vision": "為"})[0] is False                      # 三字不同
    assert f("爲", {**ok, "lib1": "為"})[0] is False
    assert f("日", {"ctx": {"L": "", "R": ""}, "ref": "日"})[0] is False     # 非刻形：无上下文


def test_ai_no_land_cells_same_vol_forms(monkeypatch, tmp_path):
    from guji_manager import ai_hold
    f = tmp_path / "n.tsv"
    f.write_text("988g3f0wsu\t02\t104:8:19b\tx\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_N", f)
    assert "104:8:19b" in ai_hold.ai_no_land_cells("988g3f0wsu", "2")
