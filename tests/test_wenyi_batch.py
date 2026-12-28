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
    (tmp_path / "ctx.json").write_text(json.dumps([{"vol": "001", "cell": "001:1:1:1", "u": 1, "cand": "己已巳", "L": "天地玄黄宇宙洪荒", "R": "日月盈昃辰宿列张"}, {"vol": "001", "cell": "001:1:1:2", "u": 2, "cand": "己已巳", "L": "天地玄黄宇宙洪荒", "R": "日月盈昃辰宿列张"}]))
    (tmp_path / "outA.json").write_text(json.dumps(A)); (tmp_path / "outB.json").write_text(json.dumps(B))


def _r(i, ch, conf="high", both=0, isname=0, why=None):
    return {"idx": i, "char": ch, "conf": conf, "both": both, "isname": isname, "why": why or f"「宇宙洪荒？日月盈昃」，第{i}条"}


def test_gate(tmp_path):
    _mk(tmp_path, [_r(0, "己"), _r(1, "已")], [_r(0, "己"), _r(1, "已", both=1)])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="己已巳", require_machine=False)) == 0
    g = json.loads((tmp_path / "gate.json").read_text())
    assert [x["same"] for x in g] == [True, False]


def test_gate_reason_quote_must_match_ctx(tmp_path):
    """12-28 GM3（GM4【1679】）：理由里的引文对不上本格上下文／没有引文的路，该格不放。"""
    _mk(tmp_path, [_r(0, "己"), _r(1, "已", why="判为已")], [_r(0, "己"), _r(1, "已")])
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="己已巳", require_machine=False)) == 0
    g = json.loads((tmp_path / "gate.json").read_text())
    assert [x["same"] for x in g] == [True, False] and "理由核" in g[1]["hold"]


def test_gate_template_batch_stops(tmp_path):
    n = 12
    (tmp_path / "ctx.json").write_text(json.dumps([{"vol": "001", "cell": f"001:1:1:{i}", "u": i, "cand": "己已巳", "L": "天地玄黄", "R": "宇宙洪荒"} for i in range(n)]))
    tmpl = [_r(i, "已", why="依上下文文意判为「已」") for i in range(n)]
    (tmp_path / "outA.json").write_text(json.dumps(tmpl)); (tmp_path / "outB.json").write_text(json.dumps(tmpl))
    assert wenyi_batch.gate(argparse.Namespace(dir=str(tmp_path), cand="", require_machine=False)) == 2
    assert not (tmp_path / "gate.json").exists()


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


def _row(cell, ai, ref):
    two = {"char": ai, "conf": "high", "both": 0, "isname": 0}
    return {"cell": cell, "ai": ai, "ref": ref, "machine": ai, "cand": "己已巳", "a": dict(two), "b": dict(two),
            "ctx_full": {"L": "今彭王", "R": "死臣生不如死"}}


def test_jiazhu_block_s25_at_write_door():
    assert wenyi_batch.jiazhu_block(_row("40:1:1:1", "己", "已")) is None            # 正文格不管
    assert wenyi_batch.jiazhu_block(_row("40:1:1:1a", "已", "已")) is None           # 夹注：AI＝整理本字＋两路高 → 过
    assert "§25" in wenyi_batch.jiazhu_block(_row("40:1:1:1b", "己", "已"))          # 夹注：AI≠整理本字 → 挡


def test_ever_ruled_block_db_error_blocks():
    def boom(ws, v, u):
        raise RuntimeError("db")
    assert "查不到" in wenyi_batch.ever_ruled_block("ws", {"u": 5, "vol": "03"}, check=boom)


def test_ever_human_or_reader_filters_void_and_revert(monkeypatch):
    from guji_manager import cand_gate
    rows = [{"level": "human", "batch": "revert-x"}, {"level": "ai"}]

    class C:
        def list_page(self, ws, book=None, u=None, **k):
            return rows, None
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient", C)
    assert cand_gate.ever_human_or_reader("ws", "03", 5) is False
    rows.append({"level": "reader", "status": "ok"})
    assert cand_gate.ever_human_or_reader("ws", "03", 5) is True


def test_ever_ruled_block_ignores_order_reader_member_and_seed(monkeypatch):
    """GM3 的 human_pinned_cells 测试改写到共用读口上：人裁在前 AI 钉在后、AI 在前人裁在后、会员／读者票都挡；冷启动种子不算；void／revert 不算。"""
    from guji_manager import cand_gate
    rows = {5: [{"level": "human", "ts": "1"}, {"level": "ai", "ts": "2"}],
            6: [{"level": "ai", "ts": "1"}, {"level": "human", "ts": "3"}],
            7: [{"level": "reader", "ts": "1"}],
            8: [{"level": "human", "source": "cold_start_char_card"}],
            9: [{"level": "human", "batch": "revert-y"}, {"level": "ai"}]}

    class C:
        def list_page(self, ws, book=None, u=None, **k):
            return rows.get(u, []), None
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient", C)
    got = {u: cand_gate.ever_human_or_reader("ws", "03", u) for u in rows}
    assert got == {5: True, 6: True, 7: True, 8: False, 9: False}


def test_majority_main_blocks_cell_with_earlier_human_ruling(monkeypatch, tmp_path):
    """多数票路（不经 finish）：人裁在前 AI 钉在后的格，plan 放行了也要被 ever_ruled_block 挡；--apply 不给 --ws 不写。"""
    import json
    import pytest
    from guji_manager.feedback import majority as M
    rows = [{"book": "03", "cell": "03:1:1:1", "u": 5, "group": "ly", "trials": []}]
    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps(rows[0]) + "\n", encoding="utf-8")
    monkeypatch.setattr(M, "plan", lambda rows, held, **k: ([(rows[0], "論", {"論": 3})], []))
    monkeypatch.setattr("guji_manager.cand_gate.ever_ruled_block", lambda ws, row, check=None: "SKIP 这格先有过人裁／读者票")
    monkeypatch.setattr("guji_manager._cv.EventLog", lambda *a, **k: type("L", (), {"iter_all": lambda s: iter(())})())
    out = tmp_path / "o.tsv"
    assert M.main([str(inp), "--groups", "ly", "--ws", "wsx", "--upgrade-batch", "old-ai-batch", "--no-carve-config", "--out", str(out)]) == 0
    assert "先有过人裁" in out.read_text(encoding="utf-8")
    assert "論" not in out.read_text(encoding="utf-8")
    with pytest.raises(SystemExit) as e:
        M.main([str(inp), "--groups", "ly", "--batch", "b", "--apply", "--no-carve-config"])
    assert "--ws" in str(e.value)


import pytest as _pytest

_ORDERS = {
    "人裁在前AI在后": [{"level": "human", "ts": "1"}, {"level": "ai", "ts": "2"}],
    "人裁在后AI在前": [{"level": "ai", "ts": "1"}, {"level": "human", "ts": "2"}],
    "读者票在前": [{"level": "reader", "ts": "1"}, {"level": "ai", "ts": "2"}],
    "读者票在后": [{"level": "ai", "ts": "1"}, {"level": "reader", "ts": "2"}],
    "人裁读者票都有": [{"level": "reader", "ts": "1"}, {"level": "ai", "ts": "2"}, {"level": "human", "ts": "3"}],
    "网站有人裁本机没拉": [{"level": "human", "ts": "9"}],
}


@_pytest.mark.parametrize("name", list(_ORDERS))
@_pytest.mark.parametrize("upgrade", [False, True])
def test_majority_apply_blocks_any_order(monkeypatch, tmp_path, name, upgrade):
    """多数票（普通与 --upgrade-batch）：这格库里任何先后顺序有人裁或读者票都不写；本机事件日志为空（网站人裁没拉到）也挡。"""
    import json
    from guji_manager.feedback import majority as M
    inp = tmp_path / "in.jsonl"
    inp.write_text(json.dumps({"book": "03", "cell": "03:1:1:1", "u": 5, "group": "ly"}) + "\n", encoding="utf-8")
    monkeypatch.setattr(M, "plan", lambda rows, held, **k: ([(rows[0], "論", {"論": 3})], []))
    monkeypatch.setattr("guji_manager._cv.EventLog", lambda *a, **k: type("L", (), {"iter_all": lambda s: iter(())})())

    class C:
        def list_page(self, ws, book=None, u=None, **k):
            return _ORDERS[name], None
    monkeypatch.setattr("guji_manager.decisions_client.DecisionsClient", C)
    out = tmp_path / "o.tsv"
    argv = [str(inp), "--groups", "ly", "--ws", "wsx", "--no-carve-config", "--out", str(out)] + (["--upgrade-batch", "old"] if upgrade else [])
    assert M.main(argv) == 0
    t = out.read_text(encoding="utf-8")
    assert "先有过人裁" in t and "\t論\t" not in t

def test_check_outbound_rejects_leaks_but_not_book_text():
    """拒发检查（0.8.200）：候选或提示词里出现字段名／「整理本」「机器首选」必须拒；书文上下文里的同名词不误伤。"""
    from guji_manager import wenyi_batch as W
    ok = [(0, {"vol": "001", "cell": "3:4:5", "cand": "己已巳", "L": "按整理本", "R": "machine 之说"})]
    assert W.check_outbound(W._prompt(5), ok) == []
    bad = [(1, {"vol": "001", "cell": "3:4:6", "cand": "己已巳 machine=已", "L": "", "R": ""}),
           (2, {"vol": "001", "cell": "3:4:7", "cand": "机器首选：已", "L": "", "R": ""})]
    out = W.check_outbound(W._prompt(5), bad)
    assert len(out) == 2 and "3:4:6" in out[0] and "3:4:7" in out[1]
    assert W.check_outbound("请参考 lib_top 字", ok)



def test_ctx_doubt_noref_and_registered_page():
    """无参校页（登记 no_ref）不用「邻字和整理本相同率」（坐标猜的参校字会让它得 0.0），改看邻字是不是真字；没登记的维持现状（SGW 12-28）。"""
    from guji_manager import cand_gate as G
    from guji_manager.collect import registered_no_ref_page as R
    real = {j: "天" for j in range(-6, 7) if j}
    assert not G.ctx_doubt_noref(real)["hold"] and G.ctx_doubt_noref(real)["rate"] == 1.0
    mostly_ph = {j: ("□" if abs(j) <= 4 else "天") for j in range(-6, 7) if j}
    assert G.ctx_doubt_noref(mostly_ph)["hold"]                       # 邻字多为占位：照旧不送判
    assert G.ctx_doubt_noref({1: "天", 2: "地"})["hold"]                # 可信邻字不足 4 个：拦（GM4 12-28）
    # 登记页判定：全上古文 001 p4–33 无参校；p22 有；没登记的书维持现状
    assert R("98y4ks162q", "001:10:3:5", today="2026-12-28") and R("98y4ks162q", "001:30:3:5", today="2026-12-28")
    assert not R("98y4ks162q", "001:22:3:5", today="2026-12-28")
    assert not R("zzzzzzzzzz", "001:10:3:5", today="2026-12-28")
    assert not R("98y4ks162q", "001:10:3:5", today="2027-02-01")        # 过期：不当无参校（维持现状）
    # 正常有整理本的页：用旧的 ctx_doubt，ref 对不上就拦
    tw = {j: "天" for j in range(-6, 7) if j}
    assert G.ctx_doubt(tw, ["地"] * 40, 20)["hold"]


def test_ctx_doubt_noref_untrusted_neighbors():
    """开着待审卡、只有 AI 级落定没人核的邻格一律不算可信（GM2 12-28）；可信邻字不足 4 个拦（GM4 12-28，页边 3 个全是 AI 字也拦）。"""
    from guji_manager import cand_gate as G
    real = {j: "天" for j in range(-6, 7) if j}
    assert not G.ctx_doubt_noref(real)["hold"]
    unt = {1, 2, 3, 4, 5, 6}                                 # 一半邻格不可信：真字占比 0.5 < 0.6
    r = G.ctx_doubt_noref(real, untrusted=unt)
    assert r["hold"] and r["rate"] == 0.5 and r["bad"] == [1, 2, 3, 4, 5, 6]
    assert not G.ctx_doubt_noref(real, untrusted={1, 2})["hold"]      # 0.83 过线
    few = {1: "天", 2: "地", 3: "人"}
    assert G.ctx_doubt_noref(few)["hold"] and G.ctx_doubt_noref(few)["n"] == 3        # 页边只有 3 个邻字，全是真字也不够 4 个可信
    edge = {j: "天" for j in range(1, 7)}
    assert not G.ctx_doubt_noref(edge)["hold"] and G.ctx_doubt_noref(edge, untrusted={1, 2, 3})["hold"]   # 6 个邻字里 3 个不可信：只剩 3 个可信


def test_ai_only_reader_votes(monkeypatch):
    """读者票只有「已确认」才算核过；AI 级格只有未确认读者票仍不可信；只有机器字加读者票的格不进 AI 级集合，按有没有开着的待审卡算（GM4/GM2 12-28）。
    只按册读，每册每级只读一遍。"""
    from guji_manager import decisions_client as D
    from guji_manager.wenyi_batch import _NbrMask
    calls = []
    data = {"ai": [{"id": "a1", "kind": "confirm", "u": 1, "book": "1", "cell_key": "1:1:1:1"},
                   {"id": "a2", "kind": "confirm", "u": 2, "book": "1", "cell_key": "1:1:1:2"},
                   {"id": "a3", "kind": "confirm", "u": 3, "book": "1", "cell_key": "1:1:1:3"}],
            "human": [{"id": "h1", "kind": "confirm", "u": 3, "book": "1", "cell_key": "1:1:1:3"}],
            "reader": [{"id": "r1", "kind": "confirm", "u": 1, "book": "1", "confirmed": False},
                       {"id": "r2", "kind": "confirm", "u": 2, "book": "1", "confirmed": True},
                       {"id": "r3", "kind": "confirm", "u": 9, "book": "1", "confirmed": False}]}

    class FakeDC:
        def rows_page(self, ws, *, since_seq=0, level=None, book=None, limit=0):
            calls.append((level, book))
            return (data[level] if book == "1" else []), 0, False
    monkeypatch.setattr(D, "DecisionsClient", FakeDC)
    m = _NbrMask("ws")
    au, _ = m._ai_only("1")
    assert au == {1}                         # u1：AI 级＋只有未确认读者票→不可信；u2：已确认读者票→可信；u3：人裁→可信；u9 只有机器字＋读者票→不在集合里
    m._ai_only("01")
    assert len([c for c in calls if c[0] == "ai" and c[1] == "1"]) == 1     # 同一册不重读



def test_ever_human_or_reader_counts_empty_value_rulings(monkeypatch):
    """用户本人裁过「无法识别／图形」（kind=figure，票字为空）也算有过人裁：AI 钉不能顶上去（12-28 全唐文 012 u24046、史記 12 格查出：
    11-28 前的 AI 批填了字；闸只看有没有 level=human／reader 行，不看票里有没有字）。"""
    import guji_manager.decisions_client as DCm
    from guji_manager import cand_gate as CG

    class FakeDC:
        def list_page(self, ws, book=None, u=None, **k):
            return ([{"level": "human", "kind": "figure", "value": "", "source": "", "batch": "H-web-x"}] if book == "012" else []), None

    monkeypatch.setattr(DCm, "DecisionsClient", FakeDC)
    assert CG.ever_human_or_reader("995ejelvk0", "012", 24046) is True
    assert CG.ever_ruled_block("995ejelvk0", {"u": 24046, "vol": "012"}) is not None
    assert CG.ever_human_or_reader("995ejelvk0", "013", 1) is False


def test_noref_cell_stale_pack_label(monkeypatch):
    """wenyi_batch prep 的 _noref_cell 也按包标签核：标签对不上登记，登记册的有参校页也当无参校页（上下文闸走 ctx_doubt_noref）；没登记的书维持现状。"""
    from guji_manager import collect as C
    from guji_manager.wenyi_batch import _noref_cell
    import argparse
    a = argparse.Namespace(ws="98y4ks162q")
    c = {"cell": "001:23:2:3"}
    assert not _noref_cell(a, c, None)                                   # 标签一致、p23 有参校
    monkeypatch.setattr(C, "pack_labels_of", lambda book, vol: ["别的标签", "还有一个旧包"])
    assert _noref_cell(a, c, None)
    monkeypatch.setattr(C, "pack_labels_of", lambda book, vol: [])
    assert _noref_cell(a, c, None)
    assert not _noref_cell(argparse.Namespace(ws="zzzzzzzzzz"), c, None)  # 没登记：维持现状
    import json
    from pathlib import Path
    reg = json.loads((Path(C.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))["books"]["98y4ks162q"]["packs"]["1"]["label"]
    monkeypatch.setattr(C, "pack_labels_of", lambda book, vol: ["旧的空包标签", reg])      # 同一册两个包名（如全唐文 01／001）：登记标签是其一就算对得上
    assert not _noref_cell(a, c, None)
