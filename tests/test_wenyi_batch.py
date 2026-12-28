"""wenyi-batch：gate 汇总两路盲判；ctx-ruling --wenyi-2lu 不再提示「只有一路」。"""
import pytest
from guji_manager import book_policy as _BP
import argparse, json
from guji_manager import wenyi_batch, ctx_ruling

@pytest.fixture(autouse=True)
def _ref_only_off(monkeypatch):
    """这些测试早于「只放放行字＝整理本字」（CV0 12-24 暂定）：关掉这条，专门的测试在 test_cand_gate.py。"""
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", False)
    monkeypatch.setitem(_BP.DEFAULTS, "ref_diff.enabled", False)



def _mk(tmp_path, A, B):
    (tmp_path / "ctx.json").write_text(json.dumps([{"vol": "001", "cell": "001:1:1:1", "u": 1, "cand": "己已巳"}, {"vol": "001", "cell": "001:1:1:2", "u": 2, "cand": "己已巳"}]))
    (tmp_path / "outA.json").write_text(json.dumps(A)); (tmp_path / "outB.json").write_text(json.dumps(B))


def _r(i, ch, conf="high", both=0, isname=0):
    return {"idx": i, "char": ch, "conf": conf, "both": both, "isname": isname, "why": "x"}


def test_gate(tmp_path):
    _mk(tmp_path, [_r(0, "己"), _r(1, "已")], [_r(0, "己"), _r(1, "已", both=1)])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="己已巳", require_machine=False)) == 0
    g = json.loads((tmp_path / "gate.json").read_text())
    assert [x["same"] for x in g] == [True, False]


def test_gate_missing_idx(tmp_path):
    _mk(tmp_path, [_r(0, "己")], [_r(0, "己"), _r(1, "已")])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="", require_machine=False)) == 2


def test_wenyi_2lu_no_one_path_note():
    rows = [{"id": "066:194:1:1", "char": "己", "conf": "high", "why": ""}]
    win = {"066:194:1:1": ("a", "b", "己")}
    _, n1 = ctx_ruling.build_events(rows, win, batch="t", subclass="A", model="m")
    ev, n2 = ctx_ruling.build_events(rows, win, batch="t", subclass="A", model="m", wenyi_2lu=True)
    assert any("只有一路" in x for x in n1) and not any("只有一路" in x for x in n2)
    assert ev[0].payload["ev"] == ["wenyi"] and ev[0].payload["ab"] == ["己", "己"]


def test_prep_adds_vol_to_cell(tmp_path):
    """pending-stats 的 cells.tsv 只有「页:列:格」：prep 补成「册:页:列:格」，否则 finish 写 rel.tsv 报「要格号<TAB>字」。"""
    bt = tmp_path / "bt"; bt.mkdir()
    cells = [{"a": f"1:1:{i}", "c": "汩", "u": i} for i in range(1, 9)]
    (bt / "065.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}))
    cj = tmp_path / "cells.json"
    cj.write_text(json.dumps([{"vol": "065", "cell": "1:1:3", "u": 3}]))
    d = tmp_path / "run"
    a = argparse.Namespace(dir=str(d), cells=str(cj), book_text=str(bt), cand="汩汨", width=2, no_nbr_mask=True)
    assert wenyi_batch.prep(a) == 0
    assert json.loads((d / "ctx.json").read_text())[0]["cell"] == "065:1:1:3"


def test_gate_char_outside_cand_not_released(tmp_path):
    """12-19：AI 只能在该格形近组里选；答候选外的字（如己已巳格答「輕」）不放行。"""
    _mk(tmp_path, [_r(0, "輕"), _r(1, "已")], [_r(0, "輕"), _r(1, "已")])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="", require_machine=False)) == 0
    g = json.loads((tmp_path / "gate.json").read_text())
    assert [x["same"] for x in g] == [False, True]
    rows = wenyi_batch._note_rows(g)["001"]
    assert rows[0]["状态"] == "unsure" and "輕" not in rows[0]["一句话"]


def test_prep_skips_cells_without_cand(tmp_path):
    """没有候选字（不在登记形近组）的格不交 AI 判。"""
    bt = tmp_path / "bt"; bt.mkdir()
    cells = [{"a": f"1:1:{i}", "c": "椿", "u": i} for i in range(1, 9)]
    (bt / "065.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}))
    cj = tmp_path / "cells.json"
    cj.write_text(json.dumps([{"vol": "065", "cell": "1:1:3", "u": 3}, {"vol": "065", "cell": "1:1:4", "u": 4, "cand": "己已巳"}]))
    d = tmp_path / "run"
    a = argparse.Namespace(dir=str(d), cells=str(cj), book_text=str(bt), cand="", width=2, no_nbr_mask=True)
    assert wenyi_batch.prep(a) == 0
    ctx = json.loads((d / "ctx.json").read_text())
    assert [c["u"] for c in ctx] == [4] and "候选:己已巳" in (d / "blindA.txt").read_text()


def test_prep_auto_cand_from_wenyi_json(tmp_path):
    bt = tmp_path / "bt"; bt.mkdir()
    cells = [{"a": f"1:1:{i}", "c": "己", "u": i} for i in range(1, 9)]
    (bt / "065.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}))
    wj = tmp_path / "wenyi.json"; wj.write_text(json.dumps({"groups": {"jys": {"chars": ["己", "已", "巳"]}}}))
    cj = tmp_path / "cells.json"
    cj.write_text(json.dumps([{"vol": "065", "cell": "1:1:3", "u": 3, "machine": "已"}, {"vol": "065", "cell": "1:1:4", "u": 4, "machine": "椿"}]))
    d = tmp_path / "run"
    a = argparse.Namespace(dir=str(d), cells=str(cj), book_text=str(bt), cand="", width=2, wenyi_json=str(wj), no_nbr_mask=True)
    assert wenyi_batch.prep(a) == 0
    ctx = json.loads((d / "ctx.json").read_text())
    assert [(c["u"], c["cand"]) for c in ctx] == [(3, "己已巳")]


def test_resolve_vol_pads_or_strips(tmp_path):
    """cells.json 写 `8` 而书文本是 `08.char.json`（P0-F）：补零找到；反过来 `065`／`65` 也认。"""
    import pytest
    (tmp_path / "08.char.json").write_text("{}")
    (tmp_path / "065.char.json").write_text("{}")
    assert wenyi_batch._resolve_vol(tmp_path, "8") == "08"
    assert wenyi_batch._resolve_vol(tmp_path, "08") == "08"
    assert wenyi_batch._resolve_vol(tmp_path, "65") == "065"
    assert wenyi_batch._resolve_vol(tmp_path, "vol8") == "08"
    with pytest.raises(SystemExit):
        wenyi_batch._resolve_vol(tmp_path, "9")


def test_norm_for_write_aborts_on_unreadable_table_when_applying(tmp_path):
    import pytest
    from guji_manager.charnorm import CodepointTableError
    from guji_manager.wenyi_batch import norm_for_write
    assert norm_for_write(tmp_path, "01", apply=True).map == {}            # 没有任何码位表：这本书没有表，可继续
    with pytest.raises(CodepointTableError):
        norm_for_write(None, "01", apply=True)                              # 真写没给工作区：中止
    assert norm_for_write(None, "01", apply=False).map == {}                # 干跑只是看看
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "codepoints.yaml").write_text("codepoints: [1, 2\n", encoding="utf-8")
    with pytest.raises(CodepointTableError):
        norm_for_write(tmp_path, "01", apply=True)                          # 有表但读失败：真写中止，不当空表
    assert norm_for_write(tmp_path, "01", apply=False).map == {}


def test_window_masks_open_card_neighbours():
    from guji_manager.ctx_window import window
    seq = [{"u": i, "a": f"1:1:{i}", "c": ch} for i, ch in enumerate("甲乙丙丁戊己庚辛")]
    w, _ = window(seq, u=4, width=3, mask_us={3, 5, 4}, min_ctx=0)
    assert w["L"] == "乙丙□" and w["R"] == "□庚辛"           # 邻格 3、5 换成 □；目标格自己不动
    assert w["cur"] == "戊"
    w2, why = window(seq, u=1, width=1, mask_us={0, 2}, min_ctx=2)
    assert w2 is None and "上下文太少" in why                  # 邻格都按 □ 后上下文不够 → 不送判


def test_nbr_mask_fill_list_and_substitute(tmp_path, monkeypatch):
    from guji_manager import wenyi_batch as WB
    monkeypatch.setattr(WB._NbrMask, "_open_us", lambda self, vol, us: {u for u in us if u in (3, 5, 6)})
    seq = [{"u": i, "a": f"1:1:{i}", "c": ch} for i, ch in enumerate("甲乙丙丁戊己庚辛")]
    fl = tmp_path / "fill_first_choice_vol01.tsv"
    fl.write_text("书\t册\tu\t卡状态\n三国志\t1\t3\t开着\n三国志\t1\t5\t已关/撤\n三国志\t1\t6\t关\n史記\t1\t2\t开着\n", encoding="utf-8")
    m = WB._NbrMask("ws", str(tmp_path / "fill_first_choice_vol*.tsv"), "三国志")
    assert m.mask_for("1", seq, 4, 3) == {3, 5}               # 开着、含「撤」的按 □；明写「关」的（6）照给；别的书（史記 u2）不算


def test_nbr_mask_default_list_live_card_state(monkeypatch, tmp_path):
    from guji_manager import wenyi_batch as WB
    from guji_manager.swap import booktext as BT
    rows = [{"书": "wsX", "册": "01", "格号": "1:1:3", "u": "3", "填的字": "丁", "卡号": "c3", "卡状态": "开着", "换包批或提交号": "x"},
            {"书": "wsX", "册": "01", "格号": "1:1:5", "u": "5", "填的字": "己", "卡号": "c5", "卡状态": "开着", "换包批或提交号": "x"},
            {"书": "wsX", "册": "01", "格号": "1:1:6", "u": "6", "填的字": "庚", "卡号": "c6", "卡状态": "开着", "换包批或提交号": "x"}]
    monkeypatch.setattr(BT, "read_fill_list", lambda t, v: rows)
    monkeypatch.setattr(WB._NbrMask, "_card_states", lambda self, items: {"c3": "open", "c5": "closed", "c6": "closed"})
    monkeypatch.setattr(WB._NbrMask, "_settled", lambda self, vol, u: u == 5)      # 5 号卡关了且有定字 → 照给；6 号卡关了但没人定字 → 仍按 □
    seq = [{"u": i, "a": f"1:1:{i}", "c": ch} for i, ch in enumerate("甲乙丙丁戊己庚辛")]
    m = WB._NbrMask("wsX")
    assert m.mask_for("1", seq, 4, 3) == {3, 6}
    monkeypatch.setattr(WB._NbrMask, "_card_states", lambda self, items: None)      # 读不到库：全按卡开着处理（5 也给 □）
    m2 = WB._NbrMask("wsX")
    assert m2.mask_for("1", seq, 4, 3) == {3, 5, 6}


def test_nbr_mask_missing_list_distinguishes_never_filled_from_unreadable(monkeypatch, tmp_path):
    import pytest
    from guji_manager import wenyi_batch as WB
    from guji_manager.swap import booktext as BT
    monkeypatch.setattr(BT, "read_fill_list", lambda t, v: (_ for _ in ()).throw(FileNotFoundError("x")))
    book = tmp_path / "wsY"; book.mkdir()
    monkeypatch.setattr(BT, "fill_list_path", lambda t, v: book / f"fill_first_choice_vol{int(v):02d}.tsv")
    m = WB._NbrMask("wsY")
    assert m._auto_us("07") == set()                         # 书目录在、这册没文件＝没填过：放行并提示
    monkeypatch.setattr(BT, "fill_list_path", lambda t, v: tmp_path / "nope" / "f.tsv")
    root = tmp_path / "nope"; root.mkdir()                   # 根目录在、这本书还没有目录：明显提示后放行，不停
    monkeypatch.setattr(BT, "fill_list_path", lambda t, v: root / t / "f.tsv")
    m2 = WB._NbrMask("wsZ")
    assert m2._auto_us("07") == set()
    monkeypatch.setattr(BT, "fill_list_path", lambda t, v: tmp_path / "gone" / t / "f.tsv")   # 根目录整个缺失：停
    with pytest.raises(SystemExit):
        WB._NbrMask("wsQ")._auto_us("07")
    monkeypatch.setattr(BT, "read_fill_list", lambda t, v: (_ for _ in ()).throw(ValueError("表头不对")))
    with pytest.raises(SystemExit):
        WB._NbrMask("wsY")._auto_us("08")


def test_pack_id_for_alt_col_needs_u(monkeypatch, tmp_path):
    from guji_manager import ai_hold as H
    monkeypatch.setattr(H, "_uid_ledger", lambda vol: {7: "215:4:1a"})
    monkeypatch.setattr(H, "_alt_col_of", lambda d, a: a.startswith("215:4:"))
    monkeypatch.setattr(H, "_uid_page_sha", lambda vol, a: "x@alt4")
    assert H.pack_id_for("01", "215:4:2a", 7, tmp_path) == "01:215:4:1a"      # 按 u 换成账里的备选号
    assert H.pack_id_for("01", "215:4:2a", None, tmp_path) is None            # 备选列没 u：停
    assert H.pack_id_for("01", "215:4:2a", 8, tmp_path) is None               # 账里没这个 u：停
    assert H.pack_id_for("01", "30:1:1", None, tmp_path) == "01:30:1:1"        # 普通格照旧
    monkeypatch.setattr(H, "_uid_page_sha", lambda vol, a: "x")
    assert H.pack_id_for("01", "215:4:2a", 7, tmp_path) is None               # 账这页不是备选切法：停
    monkeypatch.setattr(H, "_uid_ledger", lambda vol: None)
    assert H.pack_id_for("01", "215:4:2a", None, tmp_path) == "01:215:4:2a"    # 册没账：保持原行为


def _pin(level, eid="evt_x", **pl):
    from types import SimpleNamespace as NS
    return NS(id=eid, payload={"level": level, "v": "confirm", **pl}, kind="confirm", batch="b", actor="model" if level == "ai" else "user")


def test_held_block_human_always_blocks_even_with_from_ev():
    """人裁（human／reader）的格，重判行带 from_ev 也不盖。"""
    for lv in ("human", "reader"):
        assert wenyi_batch.held_block(_pin(lv, "evt_a"), {"from_ev": "evt_a"}) == "SKIP 有人裁"


def test_held_block_ai_pin_yields_only_to_its_own_redo():
    assert wenyi_batch.held_block(None, {}) is None
    assert wenyi_batch.held_block(_pin("ai", "evt_a"), {"from_ev": "evt_a"}) is None            # 重判：钉就是 from_ev 指的原事件
    assert wenyi_batch.held_block(_pin("ai", "evt_s", supplement_of="evt_a"), {"from_ev": "evt_a"}) is None   # 补依据事件指回原事件
    assert wenyi_batch.held_block(_pin("ai", "evt_a"), {}) == "SKIP 已有 AI 钉"                   # 没 from_ev：照旧不盖
    assert wenyi_batch.held_block(_pin("ai", "evt_b"), {"from_ev": "evt_a"}) == "SKIP 已有 AI 钉"  # 钉是别的 AI 事件：不盖


def _ev(kind, level, key, ts, u=7, v="confirm", actor="user", source=None):
    from types import SimpleNamespace as NS
    pl = {"level": level, "v": v}
    if source:
        pl["source"] = source
    return NS(id=f"evt_{ts}", kind=kind, ts=ts, actor=actor, batch="b", payload=pl,
              target=NS(unit="cell", key=key, anchor={"u": u}, step="char_decide", book=key.split(":")[0]))


def test_human_pinned_cells_ignores_order(monkeypatch):
    """人裁在前、AI 钉在后：latest_human 只取最新一条（AI）会漏，human_pinned_cells 不看先后都要认出（GM4 复核 12-27）。"""
    import guji_manager.u_stamp as us
    monkeypatch.setattr(us, "current_cell", lambda d: d["cell"])
    evs = [_ev("confirm", "human", "40:1:1:1", "2026-01-01"), _ev("confirm", "ai", "40:1:1:1", "2026-02-01", actor="model"),
           _ev("confirm", "ai", "40:1:1:2", "2026-02-01", u=8, actor="model")]
    assert wenyi_batch.human_pinned_cells(evs) == {"40:1:1:1"}
    # AI 在前、人裁在后同样算；种子不算人裁
    evs2 = [_ev("confirm", "ai", "40:2:1:1", "2026-01-01", u=9, actor="model"), _ev("confirm", "human", "40:2:1:1", "2026-03-01", u=9),
            _ev("confirm", "human", "40:3:1:1", "2026-03-01", u=10, source="cold_start_char_card")]
    assert wenyi_batch.human_pinned_cells(evs2) == {"40:2:1:1"}


def _row(cell, ai, ref):
    two = {"char": ai, "conf": "high", "both": 0, "isname": 0}
    return {"cell": cell, "ai": ai, "ref": ref, "machine": ai, "cand": "己已巳", "a": dict(two), "b": dict(two),
            "ctx_full": {"L": "今彭王", "R": "死臣生不如死"}}


def test_jiazhu_block_s25_at_write_door():
    assert wenyi_batch.jiazhu_block(_row("40:1:1:1", "己", "已")) is None            # 正文格不管
    assert wenyi_batch.jiazhu_block(_row("40:1:1:1a", "已", "已")) is None           # 夹注：AI＝整理本字＋两路高 → 过
    assert "§25" in wenyi_batch.jiazhu_block(_row("40:1:1:1b", "己", "已"))          # 夹注：AI≠整理本字 → 挡


def test_human_pinned_cells_reader_and_member_before_ai(monkeypatch):
    """会员／读者确认（落库后都是 level=human，who 区分）在前、AI 钉在后，同样挡；level 为 None 的非钉事件不算。"""
    import guji_manager.u_stamp as us
    monkeypatch.setattr(us, "current_cell", lambda d: d["cell"])
    rd = _ev("confirm", "human", "41:1:1:1", "2026-01-01", u=21); rd.payload["who"] = "reader"
    mb = _ev("confirm", "human", "41:1:1:2", "2026-01-01", u=22); mb.payload["who"] = "member"
    ai = [_ev("confirm", "ai", "41:1:1:1", "2026-02-01", u=21, actor="model"), _ev("confirm", "ai", "41:1:1:2", "2026-02-01", u=22, actor="model")]
    nopin = _ev("confirm", None, "41:1:1:3", "2026-01-01", u=23)
    assert wenyi_batch.human_pinned_cells([rd, mb, *ai, nopin]) == {"41:1:1:1", "41:1:1:2"}

def test_ever_ruled_block_human_first_then_ai_pin():
    """人裁在前、AI 钉在后：最新一条是 AI 钉且 from_ev 指向它，held_block 放行，但 ever_ruled_block 仍挡；反过来（只有 AI 钉）不挡。"""
    pin = _pin("ai", "evt_a")
    assert wenyi_batch.held_block(pin, {"from_ev": "evt_a"}) is None
    row = {"u": 5, "vol": "03", "from_ev": "evt_a"}
    assert wenyi_batch.ever_ruled_block("ws", row, check=lambda ws, v, u: True) == "SKIP 这格先有过人裁／读者票"
    assert wenyi_batch.ever_ruled_block("ws", row, check=lambda ws, v, u: False) is None
    assert wenyi_batch.ever_ruled_block("ws", {"vol": "03"}, check=lambda *a: True) is None     # 没 u：不在这里判


def test_ever_ruled_block_db_error_blocks():
    def boom(ws, v, u):
        raise RuntimeError("db")
    assert "查不到" in wenyi_batch.ever_ruled_block("ws", {"u": 5, "vol": "03"}, check=boom)


def test_ever_human_or_reader_filters_void_and_revert(monkeypatch):
    from guji_manager import cand_gate
    rows = [{"level": "human", "status": "void"}, {"level": "human", "batch": "revert-x"}, {"level": "ai"}]

    class C:
        def list_page(self, ws, book=None, u=None, **k):
            return rows, None
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient", C)
    assert cand_gate.ever_human_or_reader("ws", "03", 5) is False
    rows.append({"level": "reader", "status": "ok"})
    assert cand_gate.ever_human_or_reader("ws", "03", 5) is True
