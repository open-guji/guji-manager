from guji_manager import waive as _waive
import json

import pytest

from guji_manager.ops import pack_pages as PG


def _book(root, book="bk", pages=None, failed=(), blank=(), nodecide=False):
    base = root / book
    (base / "row_segment").mkdir(parents=True)
    with open(base / "row_segment" / "_manifest.jsonl", "w", encoding="utf-8") as f:
        for p in range(1, 6):
            st = "failed" if p in failed else "ok"
            f.write(json.dumps({"key": f"p{p:04d}", "status": st}) + "\n")
    if nodecide:
        return
    (base / "char_decide").mkdir()
    (base / "border_detect_gate").mkdir()
    for p in range(1, 6):
        chars = [] if p in (pages or ()) else ["字"]
        (base / "char_decide" / f"p{p:04d}.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 1, "chars": chars}]}}), encoding="utf-8")
        ptype = "blank" if p in blank else "body"
        (base / "border_detect_gate" / f"p{p:04d}.json").write_text(json.dumps({"border_detect_gate_manifest": {"page_type": ptype}}), encoding="utf-8")


def test_clean_pack_passes(tmp_path):
    _book(tmp_path)
    pc = PG.check(tmp_path, "bk")
    assert pc["zero_computed"] and PG.blocks(pc) == []


def test_failed_and_zero_text_block_and_allow(tmp_path):
    _book(tmp_path, pages=(2,), failed=(4,))
    pc = PG.check(tmp_path, "bk")
    assert pc["failed"] == {"row_segment": [4]} and pc["zero_text"] == [2]
    assert len(PG.blocks(pc)) == 2
    assert len(PG.blocks(pc, {2, 4})) == 2                 # 没写理由不放行
    assert PG.blocks(pc, {2, 4}, "看图确认是空白页／整页是图") == []
    assert PG.blocks(pc, {2}, "理由") != []


def test_registered_blank_and_nonbody_exempt(tmp_path):
    _book(tmp_path, pages=(1, 2, 3), blank=(1,))
    pc = PG.check(tmp_path, "bk", {"2": "cover"})
    assert pc["zero_text"] == [3]


def test_no_decide_layer_is_not_computed_not_zero(tmp_path):
    _book(tmp_path, nodecide=True, failed=(2,))
    pc = PG.check(tmp_path, "bk")
    assert pc["zero_computed"] is False and pc["zero_text"] == [] and "没算" in PG.note(pc)
    assert pc["failed"] == {"row_segment": [2]}             # 失败页照查


def test_manifest_page_check_blocks_promote_same_function():
    pc = {"failed": {"row_segment": [4]}, "zero_text": [], "allowed": [4], "allow_why": ""}
    assert PG.blocks(pc)                                     # 记了放行页但没理由：仍拦
    pc["allow_why"] = "看过图"
    assert PG.blocks(pc) == []
    assert PG.blocks(None) == [] and PG.blocks({}) == []     # 旧包没记：不查


def test_promote_refuses(monkeypatch):
    from guji_manager.datastore import packs as P
    man = {"cv_version": "0.12.17", "page_check": {"failed": {"row_segment": [4]}, "zero_text": []}}
    monkeypatch.setattr(P, "_client", lambda: object())
    monkeypatch.setattr(P, "_call", lambda *a, **k: json.dumps(man).encode())
    monkeypatch.setattr(P, "_bucket", lambda s: "exp")
    monkeypatch.setattr(P, "_ws_name", lambda: "ws")
    with pytest.raises(ValueError, match="失败页"):
        P.promote("bk", "lbl")


def test_shiji24_shadow_pack_real_structure(tmp_path):
    """SJ 史記影子 24 册真包结构：5 页后续步在 manifest 里 failed、没有页文件；p3 正常。"""
    import shutil
    src = tmp_path / "bk"
    for step in ("row_segment", "glyph_match", "char_decide"):
        (src / step).mkdir(parents=True)
        with open(src / step / "_manifest.jsonl", "w", encoding="utf-8") as f:
            for p in (2, 91, 97, 160, 176):
                f.write(json.dumps({"key": f"p{p:04d}", "status": "failed", "error": "ManualPinNoGeom"}) + "\n")
            f.write(json.dumps({"key": "p0003", "status": "ok"}) + "\n")
    (src / "char_decide" / "p0003.json").write_text(json.dumps({"char_decide": {"columns": [{"col": 1, "chars": ["字"]}]}}), encoding="utf-8")
    pc = PG.check(tmp_path, "bk")
    msg = PG.blocks(pc)
    assert len(msg) == 1 and "2、91、97、160、176" in msg[0] and "3" not in msg[0].split("（")[1].split("；")[0].replace("160", "")
    assert PG.blocks(pc, {2, 91, 97, 160, 176}, "看图确认") == []
    shutil.rmtree(src)


def test_registered_blank_page_exempt_but_failed_not(tmp_path):
    _book(tmp_path, pages=(2,), failed=(2,))
    blank = {"w1:bk:2": {"原因": "真空白", "依据": "看图"}}
    pc = PG.check(tmp_path, "bk", ws="w1", blank=blank)
    assert pc["zero_text"] == [] and pc["failed"] == {"row_segment": [2]}      # 失败页不认空白名单
    assert PG.check(tmp_path, "bk", ws="w2", blank=blank)["zero_text"] == [2]  # 别的书同名册不豁免
    assert PG.load_blank().get("988g3f0wsu:24:48")


def test_known_baseline_warns_new_blocks(tmp_path, monkeypatch):
    _book(tmp_path, pages=(2, 3))
    monkeypatch.setattr(PG, "load_known", lambda *a, **k: {"w1:bk:2"})
    pc = PG.check(tmp_path, "bk", ws="w1", blank={})
    assert pc["zero_known"] == [2] and pc["zero_text"] == [3]       # 已知基线只告警，新增才拦
    assert PG.blocks(pc) and "已知基线" in PG.note(pc)


def _man_promote(monkeypatch, man):
    from guji_manager.datastore import packs as P
    monkeypatch.setattr(P, "_client", lambda: object())
    monkeypatch.setattr(P, "_call", lambda *a, **k: json.dumps(man).encode())
    monkeypatch.setattr(P, "_bucket", lambda s: "exp")
    monkeypatch.setattr(P, "_ws_name", lambda: "ws")
    return P


def test_promote_refuses_incomplete_even_with_why(monkeypatch):
    """严格停的包：char_decide 是铺底旧产物、步骤不缺、purity 不报混版本，只靠 incomplete 拦；--why、--allow-pages 都放不过。"""
    P = _man_promote(monkeypatch, {"cv_version": "0.12.17", "incomplete": "严格停：平移页 [36]", "purity": {"pure": True},
                                   "page_check": {"failed": {}, "zero_text": []}})
    with pytest.raises(ValueError, match="没跑完"):
        P.promote("bk", "lbl", why="确认没问题", allow_pages="36", allow_why="看过图")


def test_promote_refuses_strict_stop_in_page_check_even_with_why(monkeypatch):
    P = _man_promote(monkeypatch, {"cv_version": "0.12.17", "page_check": {"strict_stop": {"pages": [36], "pins": ["12:36:1:1b"]}}})
    with pytest.raises(ValueError, match="严格停"):
        P.promote("bk", "lbl", why="x", allow_pages="36", allow_why="y")


def test_push_incomplete_reason_and_no_auto_main(tmp_path, monkeypatch):
    """新册首跑 pack push：有严格停标记就带 incomplete、不自动标 main。"""
    from types import SimpleNamespace as NS
    from guji_manager import cli_products as C
    PG.write_strict_stop(tmp_path, "bk", [36], ["12:36:1:1b"])
    r = C._incomplete_reason(NS(book="bk", incomplete=None), tmp_path)
    assert r and "严格停" in r
    assert C._incomplete_reason(NS(book="bk2", incomplete=None), tmp_path) is None
    assert C._incomplete_reason(NS(book="bk2", incomplete="手给"), tmp_path) == "手给"


def test_zero_pages_with_skipped_page_type_are_reported(tmp_path):
    _book(tmp_path, pages=(2, 3))
    (tmp_path / "bk" / "border_detect_gate" / "p0002.json").write_text(
        json.dumps({"border_detect_gate_manifest": {"page_type": "label"}}), encoding="utf-8")
    pc = PG.check(tmp_path, "bk")
    assert pc["zero_skipped"] == {"2": "label"} and "2:label" in PG.note(pc)


def test_partial_run_only_blocks_pages_this_job_ran(tmp_path):
    """#31235：只跑第 4 页，底包带来的第 2 页 0 字不拦（只告警）；本单跑的页变 0 字仍拦。"""
    _book(tmp_path, pages=(2,))
    pc = PG.check(tmp_path, "bk", ran_pages={4})
    assert pc["zero_text"] == [] and pc["zero_unrun"] == [2] and PG.blocks(pc) == [] and "不是本单跑的" in PG.note(pc)
    _book(tmp_path / "x", pages=(2, 4))
    pc = PG.check(tmp_path / "x", "bk", ran_pages={4})
    assert pc["zero_text"] == [4] and PG.blocks(pc)
    pc = PG.check(tmp_path / "x", "bk")                          # 整册单：照旧全拦
    assert pc["zero_text"] == [2, 4]


def test_zero_text_does_not_block_push_but_blocks_main(tmp_path):
    """#31236：整册跑 1 小时 46 分，存包被 1 页 0 字拦掉。改：存包不拦，记待核，标 main／换包仍拦。"""
    _book(tmp_path, pages=(2,), failed=(4,))
    pc = PG.check(tmp_path, "bk")
    push = PG.blocks(pc, for_push=True)
    assert len(push) == 1 and "失败页" in push[0]                    # 失败页照拦
    assert PG.pending_zero(pc) == [2] and "待核 0 字页" in PG.note(pc)
    assert any("0 字页" in b for b in PG.blocks(pc))                 # promote 口径：仍拦
    pc2 = dict(pc, allowed=[2], allow_why="SGW：卷末短页被判 label，原图有字")
    assert PG.pending_zero(pc2) == []


def test_cli_page_check_zero_page_with_allow_and_incomplete(tmp_path, monkeypatch):
    """EXE1 手工存包的命令：--allow-pages 129 --allow-why … 过得了存包检查；--incomplete 让 promote 一律拒。"""
    from types import SimpleNamespace

    from guji_manager import cli_products as CP
    _book(tmp_path, pages=(2,))
    monkeypatch.setattr("guji_manager.round_check.nonbody_pages", lambda b: ({}, None), raising=False)
    args = SimpleNamespace(book="bk", steps=None, pages="all", allow_pages="2", allow_why="原图有字，卷末短页被判 label，等重切")
    pc = CP._page_check(args, tmp_path)
    assert pc["allowed"] == [2] and "卷末短页" in pc["allow_why"]
    args = SimpleNamespace(book="bk", steps=None, pages="all", allow_pages=None, allow_why=None)
    pc = CP._page_check(args, tmp_path)                              # 不带放行：现在也能存（待核）
    assert PG.pending_zero(pc) == [2]


def test_uncut_cells_warns_not_blocks(tmp_path):
    _book(tmp_path)
    base = tmp_path / "bk"
    (base / "cell_shrink").mkdir()
    for p in range(1, 6):
        cells = [{"slot": 1, "sub": None, "kind": "char"}, {"slot": 2, "sub": "a", "kind": "jiazhu_a"}, {"slot": 3, "sub": None, "kind": "blank"}]
        (base / "row_segment" / f"p{p:04d}.json").write_text(json.dumps({"cells": {"columns": [{"col": 4, "cells": cells}]}}), encoding="utf-8")
        ids = [{"id": f"001:{p}:4:1"}] + ([] if p == 3 else [{"id": f"001:{p}:4:2a"}])
        (base / "cell_shrink" / f"p{p:04d}.json").write_text(json.dumps({"char_index": ids}), encoding="utf-8")
    pc = PG.check(tmp_path, "bk")
    assert pc["uncut"] == ["3:4:2a"] and PG.blocks(pc) == []
    assert "3:4:2a" in PG.note(pc)


def test_promote_refuses_replay_pack_and_nonformal_reason(monkeypatch):
    """12-23 字貫 vol01：回放包（purpose=replay）被新册首包规则标成 main。promote 默认拒，--allow-replay 才放；换包／land 预检认得它。"""
    man = {"cv_version": "0.12.17", "purpose": "replay", "purpose_why": "只供回放", "purity": {"pure": True},
           "page_check": {"failed": {}, "zero_text": []}}
    P = _man_promote(monkeypatch, man)
    with pytest.raises(ValueError, match="试跑／回放包"):
        P.promote("bk", "lbl", why="x")
    # 旧包（没有标记）不受影响
    P2 = _man_promote(monkeypatch, {k: v for k, v in man.items() if not k.startswith("purpose")})
    monkeypatch.setattr(P2, "main_label", lambda b, src=None, ws=None: "lbl")
    monkeypatch.setattr(P2, "pack_manifest", lambda b, l, ws=None: {k: v for k, v in man.items() if not k.startswith("purpose")})
    assert P2.nonformal_reason("bk") is None
    monkeypatch.setattr(P2, "pack_manifest", lambda b, l, ws=None: man)
    assert "只供回放" in P2.nonformal_reason("bk")
    from guji_manager.replay_main import nonformal_main_block
    with pytest.raises(SystemExit):
        nonformal_main_block(["bk"], what="swap run")
    _waive.grant(monkeypatch, "allow_replay_main")
    nonformal_main_block(["bk"], what="swap run")                       # 明说放行就过
    monkeypatch.setattr(P2, "pack_manifest", lambda b, l, ws=None: (_ for _ in ()).throw(RuntimeError("查不到")))
    _waive.revoke(monkeypatch, "allow_replay_main")
    nonformal_main_block(["bk"], what="swap run")                       # 查不到不挡


def test_uncut_cells_negative_slot_and_stack_ids_not_false_alarm(tmp_path):
    """列首多出的字格槽号是负的（-1、-2）、叠格 id 带 .N：cell_shrink 收了就不能报没收（Qing 12-25，纳兰词 01 册 16 格误报）；没收的负槽仍报。"""
    _book(tmp_path)
    base = tmp_path / "bk"
    (base / "cell_shrink").mkdir()
    cells = [{"slot": -2, "sub": None, "kind": "char"}, {"slot": -1, "sub": None, "kind": "char"}, {"slot": 1, "sub": None, "kind": "char"},
             {"slot": 2, "sub": None, "kind": "char"}]
    (base / "row_segment" / "p0001.json").write_text(json.dumps({"cells": {"columns": [{"col": 2, "cells": cells}]}}), encoding="utf-8")
    ids = [{"id": "001:1:2:-2"}, {"id": "001:1:2:1"}, {"id": "001:1:2:2.1"}, {"id": "001:1:2:2.2"}]      # -1 没收
    (base / "cell_shrink" / "p0001.json").write_text(json.dumps({"char_index": ids}), encoding="utf-8")
    assert PG.check(tmp_path, "bk")["uncut"] == ["1:2:-1"]


def test_formalize_replay_pack_clears_nonformal_and_promote(monkeypatch):
    """SGW 12-25：--no-main 存的重跑候选包验收后，pack formalize 写 accepted.json 转正：预检不再报试跑包，promote 不再要 --allow-replay；没写验收人／记录不收。"""
    man = {"cv_version": "0.12.17", "purpose": "replay", "purpose_why": "整册重跑候选", "purity": {"pure": True},
           "page_check": {"failed": {}, "zero_text": []}}
    P = _man_promote(monkeypatch, man)
    monkeypatch.setattr(P, "main_label", lambda b, src=None, ws=None: "lbl")
    assert "整册重跑候选" in P.nonformal_reason("bk")
    with pytest.raises(ValueError, match="验收"):
        P.mark_accepted("bk", "lbl", "", "")
    with pytest.raises(ValueError, match="验收"):
        P.mark_accepted("bk", "lbl", "SGW", "  ")
    store = {}
    monkeypatch.setattr(P, "_client", lambda: object())
    monkeypatch.setattr(P, "_ws_name", lambda: "ws1")

    def fake_call(src, method, path, data=None, raw=False, **kw):
        if method == "PUT":
            store[path] = data
            return b""
        if path.endswith("manifest.json"):
            return json.dumps(man).encode()
        if path in store:
            return store[path]
        raise RuntimeError("404")
    monkeypatch.setattr(P, "_call", fake_call)
    rec = P.mark_accepted("bk", "lbl", "SGW", "domain/x/验收记录.md")
    assert rec["accepted_by"] == "SGW"
    assert P.nonformal_reason("bk") is None                              # 转正后预检不再挡
    P.promote("bk", "lbl", why="x")                                      # 不再要 --allow-replay（后续检查与本测试无关，不抛试跑包的错即可）


def test_known_pages_with_text_blocks_again(tmp_path, monkeypatch):
    """基线页现行书文已有真字 → 不再只告警（后汉书 06:82 等，GM2 12-28）；没配书文照旧。"""
    import json
    from guji_manager.online_lists import book_text_dir
    from pathlib import Path
    d = Path(book_text_dir(str(tmp_path), "988gtestab")) / "default"
    d.mkdir(parents=True)
    (d / "01.char.json").write_text(json.dumps({"pages": [
        {"page": 2, "columns": [{"cells": [{"a": "1:2:1", "c": "天"}]}]},
        {"page": 3, "columns": [{"cells": [{"a": "1:3:1", "c": "□"}]}]}]}), encoding="utf-8")
    known = {"988gtestab:01:2", "988gtestab:01:3", "988gtestab:01:9"}
    assert PG.known_pages_with_text(known, str(tmp_path)) == {"988gtestab:01:2"}
    monkeypatch.delenv("GUJI_BOOK_TEXT", raising=False)
    assert PG.known_pages_with_text(known) == set()


def test_text_skip_pages_are_exempt_from_zero_text(tmp_path):
    """册配置 text_skip_pages 登记的页（重复叶、缺影像灰图占位）本来不出正文：0 字页不报也不拦，不用进已知基线。"""
    _book(tmp_path, pages=(2, 3))
    pc = PG.check(tmp_path, "bk", text_skip={2})
    assert pc["zero_text"] == [3] and pc["zero_text_skip"] == [2]
    assert PG.check(tmp_path, "bk", text_skip=set())["zero_text"] == [2, 3]
