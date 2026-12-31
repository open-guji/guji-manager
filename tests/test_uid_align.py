"""guji uid align-page：换页图后账和书文按页一起对齐（GM2 12-25）。"""
from guji_manager.uid.align import nw_align, plan, table_rows
from guji_manager.uid.ledger import Ledger, make_line, verify

B = "28"


def ledger(tmp_path, rows):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:{k}": u for k, u in rows.items()})])
    return led


def test_nw_wildcard_and_real_mismatch():
    A = [("a", "甲"), ("b", "□"), ("c", "丙")]
    Bx = [("x", "甲"), ("y", "乙"), ("z", "丙")]
    pr, same = nw_align(A, Bx)
    assert pr == [(0, 0), (1, 1), (2, 2)] and same == 2
    pr, _ = nw_align([("a", "甲")], [("x", "乙")])
    assert pr == []                                  # 两个不同实字不配


def test_column_shift_fill_and_write(tmp_path):
    # 书文 2–3 列 = 包 1–2 列（整体平移 -1）；2 列里有一个 □ 被包识出字
    led = ledger(tmp_path, {"5:2:1": 10, "5:2:2": 11, "5:2:3": 12, "5:3:1": 20, "5:3:2": 21})
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "□"), "5:2:3": (12, "丙"), "5:3:1": (20, "丁"), "5:3:2": (21, "戊")}
    pk = {"5:1:1": "甲", "5:1:2": "乙", "5:1:3": "丙", "5:2:1": "丁", "5:2:2": "戊"}
    r = plan(led, 5, bt, pk, decided_u=set())
    assert r["probs"] == [], r["probs"]
    assert r["shift"] == {-1: 2} and len(r["pairs"]) == 5
    assert r["map_after"]["5:1:2"] == 11 and r["fills"] == [("5:2:2", "5:1:2", 11, "乙")]
    led.append(r["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert verify(led2) == [] and led2.cell_of(11) == f"{B}:5:1:2"
    rows = table_rows(r, bt, pk)
    assert ["5:2:2", "5:1:2", "□", "乙", "改号", "", "", "", "按u；改字（□补字）"] in rows


def test_rejects(tmp_path):
    led = ledger(tmp_path, {"5:2:1": 10, "5:2:2": 11})
    pk = {"5:1:1": "甲"}
    # 书文有 u 的格没配上：整页拒
    p = plan(led, 5, {"5:2:1": (10, "甲"), "5:2:2": (11, "□")}, pk)
    assert any("没配上" in x for x in p["probs"]) and p["lines"] == []
    # 实字变：书文实字与包字不同
    p = plan(led, 5, {"5:2:1": (10, "甲")}, {"5:1:1": "乙"})
    assert any("实字" in x for x in p["probs"])
    # 人裁丢：账里不在书文的号有人裁，要被退役
    led2 = ledger(tmp_path / "b", {"5:1:1": 30, "5:2:1": 10})
    p = plan(led2, 5, {"5:2:1": (10, "甲")}, {"5:1:1": "甲"}, decided_u={30})
    assert any("人裁不能丢" in x for x in p["probs"])
    # u 超过 u_max / 并入的号不能复活
    p = plan(led, 5, {"5:2:1": (999, "甲")}, {"5:1:1": "甲"})
    assert any("u_max" in x for x in p["probs"])


def test_revive_gone_used_by_book(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:1:1": 50}, lineage=[]),
                make_line(B, 0, None, {}, lineage=[{"u": 10, "gone": True}])])
    # u10 gone；书文还在用它；账里该格现为 u50（错号）
    r = plan(led, 5, {"5:1:1": (10, "甲")}, {"5:1:1": "甲"})
    assert r["probs"] == [], r["probs"]
    assert r["revived"] == [10] and r["gone"] == [50]
    led.append(r["lines"])
    led2 = Ledger.load(B, tmp_path)
    assert verify(led2) == [] and led2.cell_of(10) == f"{B}:5:1:1" and 50 in led2.retired() and 10 not in led2.retired()


def _led_boxes(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11}, boxes={f"{B}:5:2:1": [0, 0, 10, 10], f"{B}:5:2:2": [0, 20, 10, 10]})])
    return led


def test_tail_blank_retired_when_covered(tmp_path):
    led = _led_boxes(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "□")}
    pk = {"5:1:1": "甲"}
    # 旧 5:2:2 的位置被新格盖住 → 退役 u11，不拒
    r = plan(led, 5, bt, pk, cut_boxes={"5:1:1": [0, 15, 12, 20]}, decided_u=set(), carded_u=set())
    assert r["probs"] == [] and r["tail_retired"] == [("5:2:2", 11)] and 11 in r["gone"]
    assert not set(r["gone"]) & set(r["map_after"].values())      # 退役号不许还留在新账里
    # 有卡：照旧拒
    r = plan(led, 5, bt, pk, cut_boxes={"5:1:1": [0, 15, 12, 20]}, carded_u={11})
    assert any("没配上" in x for x in r["probs"])
    # 没盖住／算不出位置：拒
    assert plan(led, 5, bt, pk, cut_boxes={"5:1:1": [50, 50, 5, 5]})["probs"]
    assert plan(led, 5, bt, pk)["probs"]


def test_align_page_write_refused_without_ok(monkeypatch):
    """--write 在用户答复前一律拒（GM2 12-25，总管令）：没设 GUJI_ALIGN_PAGE_WRITE_OK 就退出，一行都不写。"""
    import argparse
    import pytest
    from guji_manager.uid import cli
    monkeypatch.delenv("GUJI_ALIGN_PAGE_WRITE_OK", raising=False)
    a = argparse.Namespace(book="28", page=1, book_text=None, products="/nope", out=None, by=None, write=True, workspace=None)
    with pytest.raises(SystemExit) as e:
        cli.cmd_align_page(a)
    assert "只许干跑" in str(e.value)
def _pos_led(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11, f"{B}:5:2:3": 12},
                          boxes={f"{B}:5:2:1": [0, 0, 10, 10], f"{B}:5:2:2": [0, 20, 10, 10], f"{B}:5:2:3": [0, 40, 10, 10]})])
    return led


def test_pos_pairing_mismatch_listed(tmp_path):
    led = _pos_led(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "乙"), "5:2:3": (12, "丙")}
    pk = {"5:1:1": "甲", "5:1:2": "丁", "5:1:3": "丙"}
    bb = {"5:2:1": [100, 0, 10, 10], "5:2:2": [100, 20, 10, 10], "5:2:3": [100, 40, 10, 10]}
    cb = {"5:1:1": [101, 0, 10, 10], "5:1:2": [101, 20, 10, 10], "5:1:3": [101, 40, 10, 10]}
    r = plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bb)
    assert r["probs"] == [] and r["mism"] == [("5:2:2", "5:1:2")] and r["map_after"]["5:1:2"] == 11
    # 偏差超阈值整页拒
    cb2 = {"5:1:1": [101, 0, 10, 10], "5:1:2": [102, 20, 10, 10], "5:1:3": [105, 40, 10, 10]}
    assert plan(led, 5, bt, pk, cut_boxes=cb2, bt_boxes={"5:2:1": [100, 0, 10, 10], "5:2:2": [100, 20, 10, 10], "5:2:3": [100, 40, 10, 10]}, shift_tol=0.1)["probs"]


def test_pos_pairing_rescues_same_char_resized_box(tmp_path):
    """首末格框高变了（IoU<0.5）：字相同、格序配上、书文框中心落在新框里仍算配上（05 页 2 题列「異」「一」）；中心不在新框内仍不配。"""
    led = _pos_led(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "乙"), "5:2:3": (12, "丙")}
    pk = {"5:1:1": "甲", "5:1:2": "乙", "5:1:3": "丙"}
    bb = {"5:2:1": [100, 0, 10, 10], "5:2:2": [100, 20, 10, 10], "5:2:3": [100, 40, 10, 10]}
    cb = {"5:1:1": [100, -8, 10, 22], "5:1:2": [100, 20, 10, 10], "5:1:3": [100, 40, 10, 10]}    # 首格新框 y -8..14，IoU≈0.45
    r = plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bb)
    assert r["probs"] == [] and ("5:2:1", "5:1:1") in r["pairs"]


def test_pos_pairing_rescues_same_char_box_shrunk_inside(tmp_path):
    """尾格重新收框后变小、整个落在旧框里：字相同、格序配上仍算配上（汉书 21 页 59 列 3 末双行）；小框不在旧框内的不救。"""
    led = _pos_led(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "乙"), "5:2:3": (12, "丙")}
    pk = {"5:1:1": "甲", "5:1:2": "乙", "5:1:3": "丙"}
    bb = {"5:2:1": [100, 0, 10, 10], "5:2:2": [100, 20, 10, 10], "5:2:3": [100, 40, 10, 30]}
    cb = {"5:1:1": [100, 0, 10, 10], "5:1:2": [100, 20, 10, 10], "5:1:3": [105, 62, 4, 8]}        # 末格新框小，中心(107,66)在旧框(100..110,40..70)内，面积比 0.03
    r = plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bb)
    assert r["probs"] == [] and ("5:2:3", "5:1:3") in r["pairs"]


def test_two_chars_one_box_rejected(tmp_path):
    led = _pos_led(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "乙"), "5:2:3": (12, "丙")}
    pk = {"5:1:1": "甲", "5:1:2": "丙"}
    bb = {"5:2:1": [100, 0, 10, 10], "5:2:2": [100, 22, 10, 6], "5:2:3": [100, 30, 10, 10]}
    cb = {"5:1:1": [100, 0, 10, 10], "5:1:2": [100, 20, 10, 25]}   # 一个新框盖住乙丙
    r = plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bb)
    assert any("两字并一框" in x or "没配上" in x for x in r["probs"]) and r["lines"] == []
    # 若乙是无字无裁定无卡的□：盖住就退役
    bt2 = {"5:2:1": (10, "甲"), "5:2:2": (11, "□"), "5:2:3": (12, "□")}
    bb2 = {"5:2:1": [100, 0, 10, 10], "5:2:2": [100, 20, 10, 12], "5:2:3": [100, 32, 10, 12]}
    cb2 = {"5:1:1": [100, 0, 10, 10], "5:1:2": [100, 20, 10, 24]}
    r = plan(led, 5, bt2, {"5:1:1": "甲", "5:1:2": "丙"}, cut_boxes=cb2, bt_boxes=bb2)
    assert r["probs"] == [] and len(r["tail_retired"]) == 1


def test_clean_alias_drops_retired(tmp_path):
    from guji_manager.uid.alias import clean_lines
    led = Ledger.load(B, tmp_path)
    m = make_line(B, 5, "S", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11})
    led.append([m])
    v = make_line(B, 5, "V", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11}, src="alt-view")
    v["view"] = "alt_cand"; v["for_sha"] = "S"; v["id"] += "-alt_cand"
    led.append([v])
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 11, "gone": True}])])
    led = Ledger.load(B, tmp_path)
    out = clean_lines(led)
    assert len(out) == 1 and out[0][1] == [11] and out[0][0]["map"] == {f"{B}:5:2:1": 10}
    led.append([out[0][0]])
    led = Ledger.load(B, tmp_path)
    assert clean_lines(led) == []


def _two_cols(tmp_path, off2):
    led = Ledger.load(B, tmp_path)
    m, bx = {}, {}
    for c in (2, 3, 4):
        for r in (1, 2, 3):
            m[f"{B}:5:{c}:{r}"] = c * 10 + r
            bx[f"{B}:5:{c}:{r}"] = [c * 300, r * 100, 50, 50]
    led.append([make_line(B, 5, "S", m, boxes=bx)])
    chars = {2: "甲乙丙", 3: "丁戊己", 4: "庚辛壬"}
    bt = {f"5:{c}:{r}": (c * 10 + r, chars[c][r - 1]) for c in (2, 3, 4) for r in (1, 2, 3)}
    # 书文框：第 2 列旧图坐标（整页平移 +100 到新图），第 3 列
    bb = {f"5:{c}:{r}": [c * 300 - (0 if c == 3 else 100) + (off2 if c == 3 else 0), r * 100, 50, 50] for c in (2, 3, 4) for r in (1, 2, 3)}
    new_c = {2: 1, 3: 2, 4: 3}                      # 新包列号小 1
    cb = {f"5:{new_c[c]}:{r}": [c * 300, r * 100, 50, 50] for c in (2, 3, 4) for r in (1, 2, 3)}
    pk = {f"5:{new_c[c]}:{r}": chars[c][r - 1] for c in (2, 3, 4) for r in (1, 2, 3)}
    return led, bt, bb, cb, pk


def test_per_column_shift_ok_and_bad(tmp_path):
    led, bt, bb, cb, pk = _two_cols(tmp_path, 0)           # 第 2 列需 +100，第 3 列已是新图坐标（0）
    r = plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bb)
    assert r["probs"] == [] and len(r["pairs"]) == 9, r["probs"]
    led, bt, bb, cb, pk = _two_cols(tmp_path / "x", 60)     # 第 3 列偏 60：既不像整页 +100 也不像 0
    r = plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bb)
    assert any("既不接近" in x for x in r["probs"])


def test_retarget_into(tmp_path):
    from guji_manager.uid.cli import retire_into_line
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11, f"{B}:5:2:3": 12})])
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 20, "into": 10}])])
    led = Ledger.load(B, tmp_path)
    d, probs = retire_into_line(led, [(20, 11)], why="改并入目标")
    assert probs == [] and d["lineage"][0]["into"] == 11 and d["lineage"][0]["was"] == "into:10"
    led.append([d])
    led = Ledger.load(B, tmp_path)
    assert led.retired()[20]["into"] == 11 and verify(led) == []


def _into_setup(tmp_path, real: bool):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11},
                          boxes={f"{B}:5:2:1": [0, 0, 10, 10], f"{B}:5:2:2": [0, 20, 10, 10]})])
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 20, "into": 10}])])
    return Ledger.load(B, tmp_path)


def test_into_blank_covered_retires_and_uncovered_rejects(tmp_path):
    led = _into_setup(tmp_path, False)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (20, "□")}      # □ 用着已并入 u10 的号 u20
    bb = {"5:2:1": [100, 0, 10, 20], "5:2:2": [100, 8, 10, 8]}
    r = plan(led, 5, bt, {"5:1:1": "甲"}, cut_boxes={"5:1:1": [100, 0, 10, 20]}, bt_boxes=bb)
    assert r["probs"] == [] and r["into_retired"][0][:2] == ("5:2:2", 20), r["probs"]
    r = plan(led, 5, bt, {"5:1:1": "甲"}, cut_boxes={"5:1:1": [100, 0, 10, 10]}, bt_boxes={"5:2:1": [100, 0, 10, 10], "5:2:2": [500, 500, 10, 10]})
    assert any("没被新框盖住" in x for x in r["probs"])


def test_into_real_char_final_rules(tmp_path):
    led = _into_setup(tmp_path, True)
    bt = {"5:2:2": (20, "乙")}                          # 实字用着已并入 u10 的号；最终号 u10 现行在同页 5:2:1，书文没有别的格用它
    bb = {"5:2:2": [100, 20, 10, 10]}
    cb = {"5:1:1": [100, 20, 10, 10]}
    r = plan(led, 5, bt, {"5:1:1": "乙"}, cut_boxes=cb, bt_boxes=bb)
    assert r["probs"] == [] and r["into_final"] == [("5:2:2", 20, 10)] and r["map_after"]["5:1:1"] == 10, r["probs"]
    # 字不同：拒
    r = plan(led, 5, bt, {"5:1:1": "丙"}, cut_boxes=cb, bt_boxes=bb)
    assert any("≠包字" in x for x in r["probs"])
    # 书文别的格也在用最终号：拒
    r = plan(led, 5, {"5:2:2": (20, "乙"), "5:2:1": (10, "乙")}, {"5:1:1": "乙", "5:1:2": "乙"},
             cut_boxes={"5:1:1": [100, 20, 10, 10], "5:1:2": [100, 0, 10, 10]}, bt_boxes={"5:2:2": [100, 20, 10, 10], "5:2:1": [100, 0, 10, 10]})
    assert any("别的格也在用最终号" in x for x in r["probs"])
    # 最终号上有人裁／卡：拒
    r = plan(led, 5, bt, {"5:1:1": "乙"}, cut_boxes=cb, bt_boxes=bb, decided_u={10})
    assert any("人裁" in x for x in r["probs"])


def test_into_final_keeps_jump(tmp_path):
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:2:1": 10, f"{B}:5:2:2": 11}, boxes={f"{B}:5:2:1": [0, 0, 10, 10], f"{B}:5:2:2": [0, 20, 10, 10]})])
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 30, "into": 11}, {"u": 20, "into": 30}])])   # 20→30→11
    led = Ledger.load(B, tmp_path)
    bt = {"5:2:1": (20, "乙")}
    r = plan(led, 5, bt, {"5:1:1": "乙"}, cut_boxes={"5:1:1": [100, 0, 10, 10]}, bt_boxes={"5:2:1": [100, 0, 10, 10]})
    assert r["probs"] == [] and r["into_final"] == [("5:2:1", 20, 11)], r["probs"]
    assert r["map_after"]["5:1:1"] == 11 and r["jump"] == [(20, 11)]
    led.append(r["lines"])
    led = Ledger.load(B, tmp_path)
    assert led.retired()[20]["into"] == 11 and 20 not in led.current().values() and verify(led) == []


def test_tail_blank_keeps_number_for_real_char_cell(tmp_path):
    """书文 □ 尾格的号在账里属于包里一个有实字的格：号不退役、留给那个格（后汉书 25:25 5:15 賢 u3946，GM2 12-26）。"""
    led = _led_boxes(tmp_path)                       # 账：2:1=10、2:2=11（框 [0,20,10,10]）
    bt = {"5:2:1": (10, "甲"), "5:2:3": (11, "□")}  # 书文：u11 挂在 □ 格 2:3 上
    pk = {"5:1:1": "甲", "5:2:2": "乙"}               # 包：2:2 是实字「乙」（账里 u11 的格），2:3 没有
    r = plan(led, 5, bt, pk, cut_boxes={"5:1:1": [0, 15, 12, 20], "5:2:2": [0, 20, 10, 10]}, decided_u=set(), carded_u=set())
    assert r["probs"] == [], r["probs"]
    assert r["map_after"].get("5:2:2") == 11 and 11 not in r["gone"]
    assert not set(r["gone"]) & set(r["map_after"].values())


def test_real_char_cell_gets_new_number_when_old_number_tail_retired(tmp_path):
    """原址的号因 □尾格退役作废了，而包里该址是个未配上的实字格：要发新号，不能没号（后汉书 28:115:5:2 六，GM2 12-26）。"""
    led = _led_boxes(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "□")}
    pk = {"5:1:1": "甲", "5:2:2": "乙"}               # 包里 2:2 是实字，位置与书文 2:2 不同；书文 2:2 的位置被 1:1 的新框盖住
    r = plan(led, 5, bt, pk, cut_boxes={"5:1:1": [0, 15, 12, 20], "5:2:2": [0, 60, 10, 10]}, decided_u=set(), carded_u=set())
    assert r["probs"] == [], r["probs"]
    assert 11 in r["gone"] and r["map_after"].get("5:2:2") not in (None, 11)


def test_alias_replacements_drop_retired_u():
    """align-page 退役的 u 若在别名行里，重登别名行只留主行还在用的 u（后汉书 24:142、三国志 01:92，12-27）。"""
    from types import SimpleNamespace
    from guji_manager.uid import cli
    led = SimpleNamespace(book="9", lines=[
        {"page": "5", "view": "alt_base", "for_sha": "S", "id": "uid-9-p0005-x-alt_base", "ts": "2026-12-16T00:00:00Z",
         "map": {"9:5:1:1": 11, "9:5:1:2": 12}, "boxes": {"9:5:1:1": [0, 0, 1, 1], "9:5:1:2": [0, 1, 1, 1]}},
        {"page": "5", "view": "alt_cand", "for_sha": "S", "id": "uid-9-p0005-y-alt_cand", "ts": "2026-12-16T00:00:00Z", "map": {"9:5:1:1": 11}},
        {"page": "6", "view": "alt_base", "for_sha": "T", "id": "z", "ts": "2026-12-16T00:00:00Z", "map": {"9:6:1:1": 99}},
    ])
    out = cli._alias_replacements(led, 5, {"map_after": {"1:1": 11}})
    assert len(out) == 1 and out[0]["view"] == "alt_base" and out[0]["map"] == {"9:5:1:1": 11}
    assert out[0]["boxes"] == {"9:5:1:1": [0, 0, 1, 1]} and out[0]["for_sha"] == "S" and out[0]["id"] != led.lines[0]["id"]
    assert cli._alias_replacements(led, 5, {"map_after": {"1:1": 11, "1:2": 12}}) == []


def test_advance_no_label_hint_text():
    from guji_manager.uid.cli import _no_label_hint
    t = _no_label_hint("001")
    assert "--label" in t and "uid_push_gate" in t and "001" in t


def test_into_final_open_card_on_new_cell(tmp_path):
    """卡随号走（12-29 定）：最终号上开着的卡、旧号无卡、两号无人裁／读者票 → 放行（卡不在新格也放，随号挪）；缺一样或查不到卡格照旧拒。"""
    led = ledger(tmp_path, {"5:1:1": 21, "5:1:2": 30})
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 22, "into": 21}])])
    bt = {"5:1:1": (22, "甲"), "5:1:2": (30, "丙")}            # 书文还用旧号 22，账和卡都在最终号 21
    pk = {"5:1:1": "甲", "5:1:2": "丙"}
    boxes = {"5:1:1": [0, 0, 10, 10], "5:1:2": [0, 20, 10, 10]}

    def run(**kw):
        kw.setdefault("decided_u", set())
        return plan(led, 5, bt, pk, cut_boxes=boxes, bt_boxes=boxes, **kw)

    r = run(carded_u={21}, card_cells={21: ["5:1:1"]})
    assert r["probs"] == [], r["probs"]
    assert r["into_final"] == [("5:1:1", 22, 21)] and r["card_ok"] == [("5:1:1", 22, 21, "5:1:1")]
    assert r["map_after"]["5:1:1"] == 21
    for cells in (["5:1:2"], ["5:1:1", "5:1:2"]):                                    # 卡还在别格：随号走
        r = run(carded_u={21}, card_cells={21: cells})
        assert r["probs"] == [] and r["card_ok"] == [("5:1:1", 22, 21, "5:1:1")] and r["map_after"]["5:1:1"] == 21, r["probs"]
    refused = [dict(carded_u={21}),                                                  # 不知道卡在哪格
               dict(carded_u={21}, card_cells={}),
               dict(carded_u={21, 22}, card_cells={21: ["5:1:1"], 22: ["5:1:1"]}),   # 旧号还有开着的卡
               dict(carded_u={22}, card_cells={22: ["5:1:1"]}),
               dict(carded_u={21}, card_cells={21: ["5:1:1"]}, decided_u={21}),      # 有人裁／读者票
               dict(carded_u={21}, card_cells={21: ["5:1:1"]}, decided_u={22})]
    for kw in refused:
        r = run(**kw)
        assert any("开着的卡" in x for x in r["probs"]) and r["lines"] == [] and r["card_ok"] == [], (kw, r["probs"])
    # □ 走退役那条路：最终号在书文里没有 □ 格，照旧拒
    r = plan(led, 5, {"5:1:1": (22, "□"), "5:1:2": (30, "丙")}, pk, cut_boxes=boxes, bt_boxes=boxes,
             decided_u=set(), carded_u={21}, card_cells={21: ["5:1:1"]})
    assert any("开着的卡" in x for x in r["probs"])


def test_into_blank_merged_box_card_on_final(tmp_path):
    """两个 □ 并成一框（旧号 22 并入 21）：卡在最终号的新格上 → 旧号退役、21 配上并框，不报空位；缺一样照旧拒。"""
    led = ledger(tmp_path, {"5:1:1": 21, "5:1:2": 30, "5:1:3": 31})
    led.append([make_line(B, 0, None, {}, lineage=[{"u": 22, "into": 21}])])
    bt = {"5:1:1": (21, "□"), "5:1:2": (22, "□"), "5:1:3": (30, "甲"), "5:1:4": (31, "乙")}
    bt_boxes = {"5:1:1": [0, 0, 10, 10], "5:1:2": [0, 11, 10, 10], "5:1:3": [0, 24, 10, 10], "5:1:4": [0, 36, 10, 10]}
    pk = {"5:1:1": "", "5:1:2": "甲", "5:1:3": "乙"}
    cut = {"5:1:1": [0, 0, 10, 23], "5:1:2": [0, 24, 10, 10], "5:1:3": [0, 36, 10, 10]}   # 头框高两格，IoU<0.5

    def run(**kw):
        kw.setdefault("decided_u", set())
        return plan(led, 5, bt, pk, cut_boxes=cut, bt_boxes=bt_boxes, **kw)

    r = run(carded_u={21}, card_cells={21: ["5:1:1"]})
    assert r["probs"] == [], r["probs"]
    assert r["into_retired"] == [("5:1:2", 22, 21)] and r["card_ok"] == [("5:1:2", 22, 21, "5:1:1")]
    assert r["map_after"]["5:1:1"] == 21 and 22 not in r["map_after"].values()
    r = run(carded_u={21}, card_cells={21: ["5:1:2"]})                              # 卡在别格：随号走
    assert r["probs"] == [] and r["card_ok"] == [("5:1:2", 22, 21, "5:1:1")], r["probs"]
    for kw in (dict(carded_u={21}), dict(carded_u={21}, card_cells={}),
               dict(carded_u={21, 22}, card_cells={21: ["5:1:1"], 22: ["5:1:2"]}),
               dict(carded_u={21}, card_cells={21: ["5:1:1"]}, decided_u={22}),
               dict(carded_u={21}, card_cells={21: ["5:1:1"]}, decided_u={21})):
        r = run(**kw)
        assert any("开着的卡" in x for x in r["probs"]) and r["lines"] == [] and r["card_ok"] == [], (kw, r["probs"])


def test_blank_seen_retires_only_when_four_conditions_hold(tmp_path):
    """看图清单退号（用户 12-28「满足四条就自己退」）：没被盖住的空格，在清单里且无裁定无开卡才退，理由写进账行。"""
    led = _led_boxes(tmp_path)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (11, "□")}
    pk = {"5:1:1": "甲"}
    far = {"5:1:1": [50, 50, 5, 5]}
    seen = {11: "图/u11.png"}
    r = plan(led, 5, bt, pk, cut_boxes=far, blank_seen=seen)
    assert r["probs"] == [] and r["tail_retired"] == [("5:2:2", 11)] and r["blank_used"] == seen, r["probs"]
    assert "图/u11.png" in r["lines"][0]["why"]
    for kw in ({"carded_u": {11}}, {"decided_u": {11}}):      # 卡还开着、有裁定／读者票：保留
        r = plan(led, 5, bt, pk, cut_boxes=far, blank_seen=seen, **kw)
        assert r["probs"] and not r["tail_retired"] and not r["blank_used"]
    r = plan(led, 5, {"5:2:1": (10, "甲"), "5:2:2": (11, "乙")}, pk, cut_boxes=far, blank_seen=seen)      # 书文有字：清单不起作用
    assert r["probs"] and not r["tail_retired"]


def test_blank_seen_into_blank_uncovered(tmp_path):
    led = _into_setup(tmp_path, False)
    bt = {"5:2:1": (10, "甲"), "5:2:2": (20, "□")}
    kw = dict(cut_boxes={"5:1:1": [100, 0, 10, 10]}, bt_boxes={"5:2:1": [100, 0, 10, 10], "5:2:2": [500, 500, 10, 10]})
    r = plan(led, 5, bt, {"5:1:1": "甲"}, blank_seen={20: "图/u20.png"}, **kw)
    assert r["probs"] == [] and r["into_retired"][0][:2] == ("5:2:2", 20) and r["blank_used"], r["probs"]


def test_votes_recorded_by_card_id_only_count_as_decided(tmp_path, monkeypatch):
    """读者票只记卡号、不带 u：按卡号查到就算这个 u 有票（卡不许随号走）；AI 行不算。"""
    import sqlite3

    import guji_manager._cv as CV
    import guji_manager.datastore.connect as DC
    from guji_manager.uid import cli

    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE text_decision (ws TEXT, book TEXT, u INTEGER, item TEXT, level TEXT);"
                     "CREATE TABLE pending_live (ws TEXT, vol TEXT, item_id TEXT, u INTEGER, cell TEXT, state TEXT);")
    for i, u in (("pi_voted", 21), ("pi_ai", 30), ("pi_clean", 31)):
        db.execute("INSERT INTO pending_live VALUES ('w', '13', ?, ?, '5:1:1', 'open')", (i, u))
    db.execute("INSERT INTO text_decision VALUES ('w', '001', NULL, 'pi_voted', 'reader')")
    db.execute("INSERT INTO text_decision VALUES ('w', '13', NULL, 'pi_ai', 'ai')")
    monkeypatch.setattr(DC, "connect", lambda *a, **k: type("C", (), {"execute": lambda self, q, p: db.execute(q.replace("%s", "?"), p)})())
    (tmp_path / "workspace.yaml").write_text("id: w\n", encoding="utf-8")
    monkeypatch.setattr(CV, "workspace_root", lambda: tmp_path)
    dec, cards = cli._decided_and_cards("13", [21, 30, 31])
    assert dec == {21} and {c[0] for c in cards} == {"pi_voted", "pi_ai", "pi_clean"}


def test_by_order_ignores_bad_old_boxes(tmp_path):
    """盖章列旧框乱（WYG 12-30，后汉书 05:161）：带框位闸整页拒，按字序配（不给框）则一一同字就过；少于 3 个同字、实字丢／变、□ 无看图清单仍拒。"""
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:1:{i}": 10 + i for i in range(1, 7)})])
    bt = {f"5:1:{i}": (10 + i, c) for i, c in enumerate("欽定四庫全書", 1)}
    pk = {f"5:1:{i}": c for i, c in enumerate("欽定四庫全書", 1)}
    bad_old = {"5:1:1": [0, 464, 144, 99], "5:1:2": [0, 560, 124, 68], "5:1:3": [0, 626, 177, 86],
               "5:1:4": [0, 711, 142, 86], "5:1:5": [0, 796, 125, 96], "5:1:6": [0, 884, 127, 464]}
    cb = {f"5:1:{i}": [0, 82 + (i - 1) * 118, 200, 110] for i in range(1, 7)}
    assert plan(led, 5, bt, pk, cut_boxes=cb, bt_boxes=bad_old)["probs"]      # 带框：旧框乱，拒
    r = plan(led, 5, bt, pk, by_order=True)
    assert r["probs"] == [], r["probs"]
    assert len(r["pairs"]) == 6 and r["map_after"]["5:1:4"] == 14
    assert r["lines"] and "按字序配" in r["lines"][0]["why"]
    # 实字变：整页拒
    assert plan(led, 5, bt, dict(pk, **{"5:1:3": "丙"}), by_order=True)["probs"]
    # 同字太少：拒
    assert any("<3" in x for x in plan(led, 5, {"5:1:1": (11, "欽"), "5:1:2": (12, "定")}, {"5:1:1": "欽", "5:1:2": "定"}, by_order=True)["probs"])
    # 书文 □ 配不上包格：照旧报空位，不因按字序放松
    bt2 = dict(bt, **{"5:1:7": (99, "□")})
    assert plan(led, 5, bt2, pk, by_order=True)["probs"]


def test_by_order_seen_blank_excluded_from_alignment(tmp_path):
    """按字序配 + 看图清单：清单里无字的 □（无裁定无卡）先不参与对位，多出的 □ 由清单退号，指定的那个被退、其余配上；没清单则多出的 □ 照旧拒。"""
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:1:{i}": 10 + i for i in range(1, 7)})])
    bt = {"5:1:1": (11, "甲"), "5:1:2": (12, "□"), "5:1:3": (13, "□"), "5:1:4": (14, "丙"), "5:1:5": (15, "丁"), "5:1:6": (16, "戊")}
    pk = {"5:1:1": "甲", "5:1:2": "乙", "5:1:3": "丙", "5:1:4": "丁", "5:1:5": "戊"}
    assert plan(led, 5, bt, pk, by_order=True)["probs"]
    r = plan(led, 5, bt, pk, by_order=True, blank_seen={12: "图/u12.png"})
    assert r["probs"] == [], r["probs"]
    assert r["fills"] == [("5:1:3", "5:1:2", 13, "乙")] and r["blank_used"] == {12: "图/u12.png"}
    r = plan(led, 5, bt, pk, by_order=True, blank_seen={12: "图/u12.png"}, carded_u={12})      # 卡还开着：不排除也不退，整页拒
    assert r["probs"]


def test_by_order_forced_pairs_and_blank_seen(tmp_path):
    """书线看图指定落点：□ 没字序可对时按页图配；指定格不存在拒；指向同一新格拒；其余 □ 由看图清单退。"""
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:3:{i}": 20 + i for i in range(1, 6)})])
    bt = {"5:3:1": (21, "□"), "5:3:2": (22, "□"), "5:3:3": (23, "□"), "5:3:4": (24, "昭"), "5:3:5": (25, "補"), "5:3:6": (26, "并")}
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S2", {f"{B}:5:3:{i}": 20 + i for i in range(1, 7)})])
    pk = {"5:3:1": "梁", "5:3:2": "剡", "5:3:3": "令", "5:3:4": "劉", "5:3:5": "昭", "5:3:6": "補", "5:3:7": "并"}
    fp = {"5:3:1": "5:3:1", "5:3:2": "5:3:2", "5:3:3": "5:3:3"}
    r = plan(led, 5, bt, pk, by_order=True, forced_pairs=fp)
    assert r["probs"] == [], r["probs"]
    assert {(a, k) for a, k in r["pairs"]} >= {("5:3:1", "5:3:1"), ("5:3:3", "5:3:3"), ("5:3:4", "5:3:5")}
    assert plan(led, 5, bt, pk, by_order=True, forced_pairs={"5:3:1": "5:3:99"})["probs"]
    assert plan(led, 5, bt, pk, by_order=True, forced_pairs={"5:3:1": "5:3:1", "5:3:2": "5:3:1"})["probs"]
    assert plan(led, 5, bt, pk, forced_pairs=fp)["probs"] is not None


def test_plain_mode_forced_pairs_override(tmp_path):
    """普通模式（无框位）下指定配对覆盖字序配对：旧格 3 的「八」指定配新格 2 的「八」，不被配到「分」上。"""
    led = Ledger.load(B, tmp_path)
    led.append([make_line(B, 5, "S", {f"{B}:5:3:{i}": 30 + i for i in range(1, 5)})])
    bt = {"5:3:1": (31, "五"), "5:3:2": (32, "□"), "5:3:3": (33, "八"), "5:3:4": (34, "夜")}
    pk = {"5:3:1": "五", "5:3:2": "八", "5:3:3": "分", "5:3:4": "夜"}
    r = plan(led, 5, bt, pk, forced_pairs={"5:3:3": "5:3:2"})
    assert ("5:3:3", "5:3:2") in {(a, k) for a, k in r["pairs"]}
    assert not [1 for a, k in r["pairs"] if a != "5:3:3" and k == "5:3:2"]
    assert plan(led, 5, bt, pk, forced_pairs={"5:3:3": "5:3:99"})["probs"]
