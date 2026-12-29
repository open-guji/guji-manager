"""near-wenyi：挑格口径、三路汇总（放行条件）、写前再核（人裁／AI 钉／异体对不放）、花费账。"""
import json
import pytest
from guji_manager import book_policy as _BP

from guji_manager import near_wenyi as N

V2 = {"g_near": {"type": "near", "chars": ["夫", "失"]}, "g_var": {"type": "variant", "chars": ["専", "專"]}}

@pytest.fixture(autouse=True)
def _ref_only_off(monkeypatch):
    """这些测试早于「只放放行字＝整理本字」（CV0 12-24 暂定）：关掉这条，专门的测试在 test_cand_gate.py。"""
    monkeypatch.setitem(_BP.DEFAULTS, "ref.release_only_same", False)
    monkeypatch.setitem(_BP.DEFAULTS, "ref_diff.enabled", False)



def _cell(cell, reason="ref_ocr_diff", grp=None, lt=("夫", "失"), refc="失", u=1):
    return {"cell": cell, "u": u, "pending_reason": reason, "grp": grp, "lib_top": [{"c": c} for c in lt], "refc": refc}


def test_classify_near_variant_and_skip_reasons():
    doc = {"cells": [_cell("1:1:1"), _cell("1:1:2", reason="seg_page_unaligned"), _cell("1:1:3", grp="g_var", lt=("専", "專"), refc="專"),
                     _cell("1:1:4", grp="g_near")]}
    cells, stat = N.classify("01", doc, V2)
    assert [c["cell"] for c in cells] == ["01:1:1:1", "01:1:1:4"]
    assert cells[0]["src"] == "反查" and cells[0]["pair"] == "夫失" and cells[1]["src"] == "grp"


def _ctx(cell="1:1:1:1", cand="日曰", group="ry", u=1):
    return {"vol": "01", "cell": cell, "u": u, "cand": cand, "group": group, "L": "前文前文前文前文", "R": "后文后文后文后文", "machine": "日", "ref": "曰"}


def _out(c, ch="日", conf="high", both=0, isname=0, h=None):
    return {"idx": 0, "char": ch, "conf": conf, "both": both, "isname": isname, "why": "x", "h": h or N.ctx_hash(c)}


def _gate(c, outs):
    rows, stat = N.gate_rows([c], {r: [o] for r, o in zip("ABC", outs)}, lambda g: g in ("ry",))
    return rows, stat


def test_three_routes_same_high_released():
    c = _ctx()
    rows, _ = _gate(c, [_out(c), _out(c), _out(c)])
    assert rows[0]["same"] is True


def test_not_released_cases():
    c = _ctx()
    assert _gate(c, [_out(c), _out(c), _out(c, ch="曰")])[0][0]["same"] is False        # 一路不同
    assert _gate(c, [_out(c), _out(c), _out(c, conf="mid")])[0][0]["same"] is False      # 一路把握低
    assert _gate(c, [_out(c), _out(c, both=1), _out(c)])[0][0]["same"] is False          # 两读皆通
    assert _gate(c, [_out(c), _out(c), _out(c, isname=1)])[0][0]["same"] is False        # 人名
    cj = _ctx(cell="1:1:1:4a")
    assert _gate(cj, [_out(cj)] * 3)[0][0]["same"] is False                              # 夹注半格只判不放
    cw = _ctx(cand="候𠉀", group="ry")
    assert _gate(cw, [_out(cw, ch="候")] * 3)[0][0]["same"] is False                     # 判同也不放的字对（太大、問間 用户 12-22 10:57Z 选直接放，已移出）
    cu = _ctx(group="zz")
    assert _gate(cu, [_out(cu)] * 3)[0][0]["same"] is False                              # 字组不在授权组


def test_hash_mismatch_skipped():
    c = _ctx()
    rows, stat = _gate(c, [_out(c), _out(c, h="000000"), _out(c)])
    assert rows == [] and stat["哈希不符（判字代理串行，不放不写）"] == 1


def test_mark_held_human_ai_and_variant_not_overwritten():
    rows = [{"cell": "01:1:1:1", "same": True, "group": "ry"}, {"cell": "01:1:1:2", "same": True, "group": "ry"},
            {"cell": "01:1:1:3", "same": True, "group": "g_var"}, {"cell": "01:1:1:4", "same": True, "group": "ry"}]
    held = {"01:1:1:1": object(), "01:1:1:2": object()}         # 人裁、AI 钉各一格（latest_human 都返回在 held 里）
    st = N.mark_held(rows, held, variant_groups={"g_var"})
    assert [r["same"] for r in rows] == [False, False, False, True]      # finish 只对 same 的写 confirm：事件数＝只有最后一格
    assert st["异体对，不判字"] == 1


def test_spent_so_far_required_and_budget(tmp_path):
    import argparse
    a = argparse.Namespace(dir=str(tmp_path), book_text="x", spent_so_far=None, over_budget=False, chunk=250, width=25)
    with pytest.raises(SystemExit, match="spent-so-far"):         # 没有缺省，不传就停
        N.cmd_prep(a)
    assert N.spend_line("d", 1000).split("\t")[2:] == ["1000", "3.70"]
    assert 20 + 8000 * N.USD_PER_CELL > N.BUDGET_USD


def _sample(tmp_path, rows, verdicts, sha=None, src="用户点 页链接"):
    gp = tmp_path / "gate.json"
    gp.write_text(json.dumps(rows), encoding="utf-8")
    sha = sha or N._sha1(gp)
    (tmp_path / "sample.tsv").write_text(f"# gate.json sha1={sha}\n" + (f"# 结论来源={src}\n" if src else "") + "".join(f"{r['cell']}\t放夫\t{v}\n" for r, v in zip(rows, verdicts)), encoding="utf-8")
    return gp


def test_check_sample_gate(tmp_path):
    rows = [{"cell": f"1:1:1:{i}", "same": True, "maj": False} for i in range(3)]
    gp = _sample(tmp_path, rows, ["对", "对", "对"])
    assert N.check_sample(tmp_path, gp, 3) is None
    gp = _sample(tmp_path, rows, ["对", "错", "对"])
    assert "不是「对」" in N.check_sample(tmp_path, gp, 3)
    gp = _sample(tmp_path, rows, ["对", "", "对"])
    assert N.check_sample(tmp_path, gp, 3) is not None            # 空白不算过
    gp = _sample(tmp_path, rows, ["对", "对", "对"], sha="deadbeef")
    assert "sha1" in N.check_sample(tmp_path, gp, 3)              # 抽的不是这份 gate
    gp = _sample(tmp_path, rows[:2], ["对", "对"])
    assert "只抽了" in N.check_sample(tmp_path, gp, 3)
    assert "池子不足 30" in N.check_sample(tmp_path, gp, 3)       # 池 3 格＜30：须全看，少一格不过
    gp = _sample(tmp_path, rows, ["对", "对", "对"], src="")
    assert "用户点" in N.check_sample(tmp_path, gp, 3)            # 没有「结论来源=用户点」：AI 填的不算
    gp = _sample(tmp_path, [], [])
    assert "池为 0" in N.check_sample(tmp_path, gp, 0)            # 池子为 0 不真写



def test_make_chunks_routes_and_idx():
    ctx = [_ctx(u=i) for i in range(5)]
    f = N.make_chunks(ctx, chunk=2, prompt="P\n")
    assert sorted(f) == ["A00.txt", "A01.txt", "A02.txt", "B00.txt", "B01.txt", "B02.txt", "C00.txt", "C01.txt", "C02.txt"]
    assert f["A00.txt"].splitlines()[1].split("\t")[0] == "0"
    assert f["A00.txt"].splitlines()[1].split("\t")[1] == N.ctx_hash(ctx[0])


def test_majority_tier_and_guards():
    c = _ctx(cand="夫失", group="ry", cell="1:1:1:7")
    rows, _ = _gate(c, [_out(c, "夫"), _out(c, "夫", conf="mid"), _out(c, "失")])
    assert rows[0]["same"] is False and rows[0]["maj"] is False                                      # 12-23：2:1 不再放（MAJ_2OF3_ALLOWED=False）
    rows, _ = _gate(c, [_out(c, "夫"), _out(c, "失"), _out(c, "無字")])
    assert rows[0]["maj"] is False                                                                  # 三路各不同
    cj = _ctx(cand="夫失", group="ry", cell="1:1:1:7a")
    rows, _ = _gate(cj, [_out(cj, "夫"), _out(cj, "夫", conf="mid"), _out(cj, "失")])
    assert rows[0]["maj"] is False                                                                  # 夹注半格不进多数票档


def test_not_judged_pairs_skipped_in_classify():
    v2 = {"g": {"type": "near", "chars": ["未", "末"]}}
    doc = {"cells": [_cell("1:1:1", lt=("未", "末"), refc="末")]}
    cells, stat = N.classify("01", doc, v2)
    assert cells == [] and stat["不判的字对（未末、刺剌）"] == 1


def test_both_readings_not_majority():
    c = _ctx(cand="夫失", group="ry", cell="1:1:1:7")
    rows, _ = _gate(c, [_out(c, "夫", both=1), _out(c, "夫"), _out(c, "失")])
    assert rows[0]["same"] is False and rows[0]["maj"] is False


def _row(cell="01:1:1:1", ai="夫", cand="夫失", same=True, maj=False, major=None, machine="失", ref="夫"):
    return {"cell": cell, "vol": "01", "same": same, "maj": maj, "major": major, "ai": ai, "cand": cand, "machine": machine, "ref": ref}


def test_vision_hold_existing_reading_opposite_not_released(monkeypatch):
    from guji_manager import book_policy as BP
    monkeypatch.setitem(BP.DEFAULTS, "wenyi.correct_carve", False)      # 旧口径（关掉按文意改正）
    rows = [_row("01:1:1:1"), _row("01:1:1:2"), _row("01:1:1:3", same=False, maj=True, major="夫")]
    reads = {"01:1:1:1": {"失"}, "01:1:1:2": {"夫"}, "01:1:1:3": {"失"}}           # 1、3 号格看图读法与文意字相反；2 号一致
    st = N.vision_carve_hold(rows, reads, lambda v: {})
    assert [(r["same"], r["maj"]) for r in rows] == [(False, False), (True, False), (False, False)]   # 多数票档（M 档提前返回）也拦
    assert st["已有看图读法与文意相反，不放"] == 2 and "失" in rows[0]["hold"]
    assert "hold" not in rows[1]


def test_carve_pair_not_released_incl_majority_tier(monkeypatch):
    from guji_manager import book_policy as BP
    monkeypatch.setitem(BP.DEFAULTS, "wenyi.correct_carve", False)      # 旧口径（关掉按文意改正）
    rows = [_row("01:1:1:1", ai="夫", cand="夫失"), _row("01:1:1:2", ai="夫", cand="夫失", same=False, maj=True, major="夫"),
            _row("01:1:1:3", ai="天", cand="天夫", machine="夫", ref="天")]
    carve = {"夫": {"失"}, "失": {"夫"}}                                            # 夫失 按刻形记；天夫 不是
    st = N.vision_carve_hold(rows, {}, lambda v: carve)
    assert [(r["same"], r["maj"]) for r in rows] == [(False, False), (False, False), (True, False)]
    assert st["刻形字对，不放"] == 2 and "刻形" in rows[0]["hold"]


def test_ruling_vis_chars_reads_old_vision_not_wenyi_second_route():
    assert N._ruling_vis_chars({"vis": {"reads": [{"c": "失"}], "c": "失"}}) == ["失"]
    assert N._ruling_vis_chars({"vis_c": "夫"}) == ["夫"]
    assert N._ruling_vis_chars({"ab": ["夫", "夫"], "ev": ["wenyi"]}) == []


def test_classify_counts_variant_lib_top_separately():
    v2 = {"p:户戸": {"type": "variant", "chars": ["户", "戸"]}, "p:尸户": {"type": "near", "chars": ["尸", "户"]}}
    doc = {"cells": [_cell("1:1:1", lt=("戸", "尸"), refc="户")]}
    cells, st = N.classify("04", doc, v2)
    assert cells == [] and st["库首位与整理本互为异体形（单列，不当文意判同，不送判）"] == 1


def test_first_apply_of_reads_ledger(tmp_path):
    lg = tmp_path / "l.tsv"
    assert N.first_apply_of(lg, "995ejelvk0") is True                       # 账不存在＝没真写过
    lg.write_text("t\td\t1\t0.01\tapply:995ejelvk0\n", encoding="utf-8")
    assert N.first_apply_of(lg, "995ejelvk0") is False and N.first_apply_of(lg, "988g3f0wsu") is True


def test_no_apply_books_listed():
    # 12-27 WYG 书面同意汉书、后汉书放行（GM3 字对表答复）：这两本解除，三国志保留
    assert N.no_apply_reason("988g44mdch") and not N.no_apply_reason("988g25ri0x") and not N.no_apply_reason("988g89tszv") and not N.no_apply_reason("995ejelvk0")


def test_recheck_cells_lists_variant_carve_and_vision():
    from guji_manager.feedback import majority as M
    v = M.registry_variant_pairs()
    cells = [("04:50:2:6a", "户"), ("04:1:1:1", "户"), ("04:1:1:2", "夫"), ("04:1:1:3", "己")]
    info = {"04:50:2:6a": {"户", "戸", "尸"}, "04:1:1:1": {"户"}, "04:1:1:2": {"夫", "失"}, "04:1:1:3": {"己", "已"}}
    hits = N.recheck_cells(cells, info, {"04:1:1:3": {"已"}}, lambda vol: {"夫": {"失"}, "失": {"夫"}}, v)
    got = {h[0]: h[3] for h in hits}
    assert set(got) == {"04:50:2:6a", "04:1:1:2", "04:1:1:3"}           # 户 与库首位 戸 互为异体；夫失 刻形；己 已有看图读已
    assert "异体" in got["04:50:2:6a"] and "刻形" in got["04:1:1:2"] and "看图" in got["04:1:1:3"]


def test_image_only_pairs_include_tightened_ones():
    for p in ("専專", "偏徧", "候𠉀"):
        assert frozenset(p) in N.IMAGE_ONLY_PAIRS, p
    for p in ("太大", "問間", "祇祗", "傅傳", "丈文", "睢雎", "艮良", "其具", "且旦", "侯𠉀"):
        assert frozenset(p) not in N.IMAGE_ONLY_PAIRS, p          # 12-22 用户选「直接放行」/ 12-14 组级授权，已移出
    assert frozenset("冇有") not in N.IMAGE_ONLY_PAIRS            # 冇有 是用户点名按文意的形近字，不收紧


def test_recheck_cells_flags_char_not_in_candidates():
    hits = N.recheck_cells([("57:1:1:1", "榮"), ("57:1:1:2", "末")], {"57:1:1:1": {"末", "未"}, "57:1:1:2": {"末", "未"}}, {}, lambda v: {}, frozenset())
    assert [h[0] for h in hits] == ["57:1:1:1"] and "不在本格候选" in hits[0][3]


def test_readback_cells(tmp_path):
    cells = [{"a": "1:1:1", "c": "日", "u": 1}, {"a": "1:1:2", "c": "□", "u": 2, "lacuna": True}, {"a": "1:1:3", "c": "曰", "u": 3}]
    (tmp_path / "01.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}), encoding="utf-8")
    rows = [{"vol": "01", "cell": "01:1:1:1", "u": 1, "same": True, "ai": "日"}, {"vol": "01", "cell": "01:1:1:2", "u": 2, "maj": True, "major": "曰", "ai": "曰"},
            {"vol": "01", "cell": "01:1:1:3", "u": 3, "same": True, "ai": "日"}, {"vol": "01", "cell": "01:1:1:4", "u": 4, "same": False}, {"vol": "09", "cell": "09:1:1:1", "u": 1, "same": True, "ai": "日"}]
    bad, st = N.readback_cells(rows, tmp_path)
    assert st["已落"] == 1 and st["没落"] == 2 and st["册缺（book-text 里没这册）"] == 1
    assert [b[0] for b in bad] == ["01:1:1:2", "01:1:1:3"] and "待审占位" in bad[0][3] and "不同" in bad[1][3]


def test_classify_skips_cells_without_u():
    v2 = {"ry": {"chars": ["日", "曰"], "type": "near"}}
    doc = {"cells": [{"cell": "1:1:1", "pending_reason": "x", "lib_top": ["日"], "refc": "曰"},
                     {"cell": "1:1:2", "u": 5, "pending_reason": "x", "lib_top": ["日"], "refc": "曰"}]}
    cells, st = N.classify("01", doc, v2)
    assert [c["u"] for c in cells] == [5] and st["待审总数"] == 2


def test_readback_accepts_canon_char(tmp_path):
    cells = [{"a": "1:1:1", "c": "𠋫", "u": 1}]
    (tmp_path / "01.char.json").write_text(json.dumps({"pages": [{"page": 1, "columns": [{"col": 1, "cells": cells}]}]}), encoding="utf-8")
    rows = [{"vol": "01", "cell": "01:1:1:1", "u": 1, "same": True, "ai": "候"}]
    assert N.readback_cells(rows, tmp_path)[1]["没落"] == 1                                    # 不给 canon：放行字候≠现字𠋫
    assert N.readback_cells(rows, tmp_path, lambda ch, vol: "𠋫")[1]["已落"] == 1                # 给 canon（本书码位表候→𠋫）：算已落


def test_variant_tie_is_skipped_reason():
    from guji_manager import near_wenyi as N
    assert "variant_tie".startswith(N.SKIP_REASONS) and "variant_tie_x".startswith(N.SKIP_REASONS)


# 真实 /api/pending 卡片：variant_tie 归进 pending_reason=variant_pair，iron_near_pair 归进 near_form_guard，原码不会出现；
# 只有 cards.py 带出的 variant_tie／iron_near_pair 键（evidence 标记）能认出（复审 12-22）
def test_classify_blocks_by_evidence_flags_not_raw_reason():
    doc = {"cells": [{**_cell("1:1:1", reason="variant_pair"), "variant_tie": {"char": "夫", "lib_top": "失", "gap": 0.01}},
                     {**_cell("1:1:2", reason="near_form_guard"), "iron_near_pair": {"partner": "失", "gap": 0.0, "ref": "失"}},
                     _cell("1:1:3", reason="near_form_guard"),          # 无标记的 near_form_guard 照常送判
                     {**_cell("1:1:4", reason="near_form_guard"), "evidence": {"demoted_from": {"by": "iron_near_pair"}}}]}
    cells, stat = N.classify("01", doc, V2)
    assert [c["cell"] for c in cells] == ["01:1:1:3"]
    assert any("variant_tie标记" in k for k in stat) and any("iron_near_pair标记" in k for k in stat)


def test_majority_plan_skips_hold_flag_rows_and_gate_rejects():
    from types import SimpleNamespace as NS
    from guji_manager.charnorm import CharNorm
    from guji_manager.release_write_guard import check_event
    e = NS(target=NS(key="01:1:1:1", book="01", anchor={}), payload={"v": "confirm", "level": "ai", "shape": "夫", "cand": "夫失", "hold_flag": "iron_near_pair"})
    assert "iron_near_pair" in (check_event(e, norm=CharNorm({})) or "")
    e.payload.pop("hold_flag")
    assert check_event(e, norm=CharNorm({})) is None


def test_near_wenyi_reads_no_central_db_scan():
    """CV0 12-22 03:36Z／Web 19:41Z：near-wenyi 与多数票不得直连中心库做 LIKE 扫 extra、关联 pending_items／pending_current。
    决定行只走 /v1/decision/list 按 seq 翻页（rows_page）；待审单要读时用 pending_live（book,state,vol 索引）一次取回本机再比对。"""
    import inspect
    from guji_manager.feedback import majority as M
    for mod in (N, M):
        src = inspect.getsource(mod)
        code = "\n".join(l for l in src.splitlines() if not l.lstrip().startswith("#"))
        assert "pending_current" not in code and "pending_items" not in code
        assert " LIKE " not in code.upper().replace("UNLIKE", "")
    assert "rows_page" in inspect.getsource(N.cmd_recheck)


def test_release_no_apply_does_not_release_landing():
    """解除 near_wenyi.no_apply 只管 near-wenyi 命令自己的 --apply；land-web 落 AI 字另有「批须已复核」闸（GM2 12-27，WYG 只同意子集）。
    汉书、后汉书的近形批没登已复核批，其余格不会被自动落；要落子集须另起小批名＋单独登记，不动这些批。"""
    from guji_manager.ai_hold import is_reviewed
    for ws, b in (("988g25ri0x", "R-hhs-near-wenyi-1215"), ("988g89tszv", "R-hs-yiyi-1215"), ("988g89tszv", "R-hs-pairs-1215")):
        assert not is_reviewed(ws, b), f"{ws} {b} 被登成已复核批了：这会把整批（不止 WYG 同意的子集）放开，先找 GM2／WYG"
    assert not N.no_apply_reason("988g25ri0x")


def test_apply_needs_only_cells_or_reviewed_batch(tmp_path):
    """解除 no_apply 后，真写不许整批：要逐格清单或已复核批（总管 12-27）。"""
    import argparse
    import json
    import pytest
    from guji_manager import near_wenyi as nw
    (tmp_path / "run").mkdir()
    (tmp_path / "run" / "gate.json").write_text(json.dumps([{"vol": "07", "cell": "1:1:1", "same": True}]), encoding="utf-8")
    a = argparse.Namespace(batch="R-x-near-wenyi-1215", cv="/nonexistent", dir=str(tmp_path), apply=True, bookid="988g25ri0x",
                           ledger="/nonexistent", workspace=None, only_cells=None, book_name=None)
    with pytest.raises(SystemExit) as e:
        nw.cmd_apply(a)
    assert "不许整批真写" in str(e.value)


def _only_cells_args(tmp_path, lst_text, **kw):
    import argparse
    d = tmp_path / "w"
    (d / "run").mkdir(parents=True)
    (d / "run" / "gate.json").write_text(json.dumps([{"vol": "01", "cell": "1:1:1", "u": 1}]), encoding="utf-8")
    lst = tmp_path / "list.tsv"
    lst.write_text(lst_text, encoding="utf-8")
    base = dict(cv="x", dir=str(d), apply=True, bookid="995ejelvk0", ledger=str(tmp_path / "l.tsv"),
                only_cells=str(lst), expect_sha=None, max_cells=None, workspace=None, batch="R-x-near-wenyi-1228", book_name=None, no_carve_config=True)
    base.update(kw)
    return argparse.Namespace(**base), lst


def test_only_cells_expect_sha_mismatch_and_max_cells_stop(tmp_path, monkeypatch, capsys):
    """真写前核清单：sha 对不上、行数超 --max-cells 都在写库前就停（f2ed4f9c 打印 sha 就为了这个）。"""
    import hashlib
    monkeypatch.setattr(N, "no_apply_reason", lambda b: None)
    text = "01\t1:1:1\n01\t1:1:2\n"
    a, lst = _only_cells_args(tmp_path, text, expect_sha="0000000000")
    with pytest.raises(SystemExit) as e:
        N.cmd_apply(a)
    assert "不符" in str(e.value)
    out = capsys.readouterr().out
    sha = hashlib.sha256(lst.read_bytes()).hexdigest()[:16]
    assert sha in out and "2 行" in out                                       # 打印了行数与 sha，可核
    (tmp_path / "b").mkdir()
    a2, _ = _only_cells_args(tmp_path / "b", text, max_cells=1)
    with pytest.raises(SystemExit) as e2:
        N.cmd_apply(a2)
    assert "max-cells" in str(e2.value)


def test_correct_carve_releases_with_carved():
    """用户 12-29：异义字对按文意改正、原刻字记校记（缺省开）。"""
    rows = [_row("01:1:1:1"), _row("01:1:1:2", machine="夫", ref="夫", ai="天", cand="天夫")]
    st = N.vision_carve_hold(rows, {"01:1:1:1": {"失"}, "01:1:1:2": {"夫"}}, lambda v: {})
    assert rows[0]["same"] is True and rows[0]["carved"] == "失" and st["按文意改正、记原刻字"] == 1
    assert rows[1]["same"] is False and "carved" not in rows[1]                 # 机器首选＝整理本＝看图都是夫：照拦，不记
