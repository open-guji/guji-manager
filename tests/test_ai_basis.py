from datetime import date

from guji_manager import ai_basis as A


_BASE = dict(A.table())


def _p(**k):
    return {"v": "confirm", "level": "ai", "shape": "曰", **k}


def test_unregistered_basis_refused_free_text_and_empty():
    assert "必须是登记过的类别" in A.basis_problem(_p(basis="AI 字＝现行包整理本字", basis_class="整理本同字"))
    assert "ref_same" in A.basis_problem(_p(basis="整理本同字＋文意", basis_class="整理本同字"))
    assert "必须是登记过的类别" in A.basis_problem(_p())
    assert A.basis_problem({"v": "confirm", "level": "human", "shape": "曰"}) is None      # 人裁不走


def test_wenyi_payload_values_checked():
    ok = _p(basis="wenyi_2lu", ref="曰", machine="日")
    assert A.basis_problem(ok) is None
    assert "ref" in A.basis_problem({**ok, "ref": ""})                 # 键在、值空：旧闸放过，现在拒
    assert "ref" in A.basis_problem({**ok, "ref": "曰日"})
    assert "machine" in A.basis_problem({**ok, "machine": "〓"})
    assert A.basis_problem({**ok, "ref": "", "no_cand_ok": True}) is None


def test_ref_same_machine_same_and_user_rule():
    assert A.basis_problem(_p(basis="ref_same", ref="曰", cand_scores={"曰": 0.9}, pair_kind="无异字")) is None
    assert A.basis_problem(_p(basis="ref_same", ref="日", pair_kind="无异字"))
    assert A.basis_problem(_p(basis="machine_same", machine="曰", cand_scores={"曰": 0.9}, pair_kind="无异字")) is None
    assert A.basis_problem(_p(basis="machine_same", machine="日"))
    assert A.basis_problem(_p(basis="user_rule", basis_note="用户口径"))
    assert A.basis_problem(_p(basis="user_rule", basis_note="用户 12-24 口径 cmsg_ab12"))is None


def test_mode_warn_does_not_block_enforce_does(monkeypatch, capsys):
    p = _p(basis="自由文本")
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "warn", "warn_until": "2099-01-01"})
    assert A.mode() == "warn" and A.gate(p, where="k") is None and "警告档" in capsys.readouterr().err
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "warn", "warn_until": "2020-01-01"})
    assert A.mode(date(2026, 12, 28)) == "warn" and A.overdue(date(2026, 12, 28)) and A.gate(p) is None     # 到期不自动转拦，只升级告警（总管 12-28）
    monkeypatch.setattr(A, "table", lambda: {**_BASE, "mode": "enforce"})
    assert A.gate(p)


def test_registry_covers_codes_used_in_guard():
    """闸里写死比较的 basis 代码都要登记，防登记表落后于代码。"""
    import re
    from pathlib import Path
    src = (Path(A.__file__).parent / "release_write_guard.py").read_text(encoding="utf-8")
    used = set(re.findall(r'basis"\)\s*(?:==|in \()\s*\(?"([a-z_0-9]+)"', src)) | {"ai_nochar", "nochar_ack"}
    assert not [b for b in used if A.code_of(b) is None], used


def test_basis_supplement_writes_registered_code():
    from guji_manager import ai_basis as AB, basis_supplement as BS, basis_class as BC
    for cls in BC.ALL_CLASSES:
        assert AB.code_of(BS._basis_code(cls)) is not None, cls


def test_pair_kind_recomputed_not_trusted():
    # 日曰是混用字组：自报「形近异义」会被复算顶回，自报「混用」也不放（走文意规则）
    assert A.pair_kind("曰", "日曰") == "混用"
    w = A.basis_problem(_p(basis="ref_same", ref="曰", cand="日曰", cand_scores={"曰": 0.9, "日": 0.9}, pair_kind="形近异义"))
    assert w and "不符" in w
    assert "混用" in A.basis_problem(_p(basis="ref_same", ref="曰", cand="日曰", cand_scores={"曰": 0.9, "日": 0.9}, pair_kind="混用"))
    assert A.pair_kind("曰", "曰") == "无异字"
    assert A.basis_problem(_p(basis="ref_same", ref="曰", cand="曰", cand_scores={"曰": 0.9}, pair_kind="无异字")) is None
    assert "pair_kind" in A.basis_problem(_p(basis="ref_same", ref="曰"))


def test_revert_needs_event_ids_and_reason():
    ok = _p(basis="revert", revert_of=["evt_1"], revert_reason="撤回：读错")
    assert A.basis_problem(ok) is None
    assert A.basis_problem({**ok, "revert_of": []}) and A.basis_problem({**ok, "revert_reason": ""})


def test_pair_kind_competitive_candidates_need_scores():
    base = _p(basis="ref_same", ref="曰", pair_kind="无异字")
    assert A.basis_problem({**base, "cand": "曰", "cand_scores": {"曰": 0.99}}) is None            # 候选只有它自己
    assert "cand_scores" in A.basis_problem({**base, "cand": "曰"})                         # 没分数也不放：看不见竞争字
    assert "cand_scores" in A.basis_problem({**base, "cand": "曰日子"})                      # 有异字候选却没分数：不放
    b2 = _p(basis="ref_same", ref="後", pair_kind="无异字")
    assert A.basis_problem({**b2, "shape": "後", "cand": "後丑后", "cand_scores": {"後": 0.9, "后": 0.5, "丑": 0.1}}) is None   # 分差大：不算竞争
    assert "不符" in A.basis_problem({**b2, "shape": "後", "cand": "後丑后", "cand_scores": {"後": 0.9, "后": 0.895, "丑": 0.1}})  # 分差 0.005：算，同义异体


def test_pair_kind_uses_registered_variant_and_separates_tongjia():
    """GM2 12-28：只查 class=same 漏了 補𥙷／後后／還还／體体／熱热；被彼、薑姜是通假，单列且不放（不归形近异义）。"""
    for a, b in ("後后", "還还", "體体", "熱热"):          # 補𥙷 用户 12-24 定一般形近字，cv v0.12.52 起不算异体
        assert A.pair_kind(a, b) == "同义异体", (a, b)
    for a, b in ("被彼", "薑姜"):
        assert A.pair_kind(a, b) == "通假", (a, b)
    assert A.pair_kind("曰", "日") == "混用"
    for a, b in ("後后", "被彼", "薑姜"):          # 三类都不放 ref_same／machine_same
        kw = dict(basis="ref_same", ref=a, cand=a + b, cand_scores={a: 0.9, b: 0.9})
        assert A.basis_problem(_p(shape=a, pair_kind=A.pair_kind(a, b), **kw)), (a, b)
    assert "通假" in A.basis_problem(_p(shape="被", basis="ref_same", ref="被", cand="被彼", cand_scores={"被": 0.9, "彼": 0.9}, pair_kind="通假"))


def test_mixed_group_candidates_count_regardless_of_score():
    """混用字组（日曰）只按文意：候选分数再低也算，ref_same 不能放。"""
    assert A.relevant_cands("曰", "曰日", {"曰": 0.99, "日": 0.1}) == "日"
    assert "混用" in A.basis_problem(_p(basis="ref_same", ref="曰", cand="曰日", cand_scores={"曰": 0.99, "日": 0.1}, pair_kind="混用"))


def test_ai_basis_is_write_time_only():
    """basis 登记闸只在写入时用（release_write_guard.check_event／补依据命令算 pair_kind）；落书文、换包、收单的读口
    （ai_hold／land_text／swap.booktext／collect 的 load_ai_hold）不得 import 它，否则转强制后没带 cand 的旧事件会被重读成「无依据」、
    换包时已落的字可能成批退成 □（总管 12-28 核实项）。"""
    import re
    from pathlib import Path
    pkg = Path(A.__file__).parent
    allowed = {"ai_basis.py", "release_write_guard.py", "basis_supplement.py"}
    users = set()
    for f in pkg.rglob("*.py"):
        s = f.read_text(encoding="utf-8")
        if re.search(r"from \.+ import ai_basis|from \.+ai_basis import|import ai_basis|import_module\(.guji_manager\.ai_basis", s):
            users.add(f.relative_to(pkg).as_posix())
    assert users <= allowed, users - allowed


def test_cand_scores_must_be_complete_and_numeric():
    """GM4 复核 12-28：{}、缺放行字、非数值、NaN、cand 有异字却缺它的分数，都不放（原来只查是不是 dict，後/后 被放过）。"""
    base = _p(shape="後", basis="ref_same", ref="後", cand="後后", pair_kind="无异字")
    assert "cand_scores" in A.basis_problem({**base, "cand_scores": {}})                       # 空
    assert "放行字" in A.basis_problem({**base, "cand_scores": {"后": 0.9}})                    # 缺放行字
    assert "「后」" in A.basis_problem({**base, "cand_scores": {"後": 0.9}})                    # cand 有「后」缺它的分数
    assert "不是有限的数" in A.basis_problem({**base, "cand_scores": {"後": 0.9, "后": "x"}})   # 非数值
    assert "不是有限的数" in A.basis_problem({**base, "cand_scores": {"後": 0.9, "后": float("nan")}})
    assert "不是有限的数" in A.basis_problem({**base, "cand_scores": {"後": 0.9, "后": float("inf")}})
    assert "不是有限的数" in A.basis_problem({**base, "cand_scores": {"後": True, "后": 0.9}})
    assert "不符" in A.basis_problem({**base, "cand_scores": {"後": 0.9, "后": 0.895}})         # 完整了：按分差判出同义异体，自报无异字不符
    ok = _p(shape="後", basis="ref_same", ref="後", cand="後", cand_scores={"後": 0.9}, pair_kind="无异字")
    assert A.basis_problem(ok) is None


def test_book_level_mixed_group_ts_for_dianben():
    """殿本 士/土 是书级混用字组（cv wenyi.json layer=book，用户 12-24）：之前 pair_kind 只查全局组，把它判成形近异义放行（ZM 反证）。"""
    assert A.pair_kind("土", "士", "96mid1ogzk") == "混用"          # 殿本 ws id（经 WENYI_BOOK_NAMES 换书名）
    assert A.pair_kind("土", "士", "殿本") == "混用"
    assert A.pair_kind("土", "士") == "混用"                          # 没传书：从严，任何书的书级组都算
    assert A.pair_kind("土", "士", "988g89tszv") != "混用"            # 汉书：书级组不适用
    assert A.relevant_cands("土", "土士", {"土": 0.9, "士": 0.1}, "96mid1ogzk") == "士"      # 混用候选不论分数
    p = _p(shape="土", basis="ref_same", ref="土", cand="土士", cand_scores={"土": 0.9, "士": 0.1}, ws="96mid1ogzk", pair_kind="形近异义")
    assert "不符" in A.basis_problem(p) and "混用" in A.basis_problem({**p, "pair_kind": "混用"})


def test_glyph_wenyi_mixed_group_book_from_ws_not_volume():
    """GM4 12-28：glyph_wenyi_problem 原读 p["book"]（常是册号），殿本士土只带 ws／book_id 时放过。统一用 cand_gate.payload_book（册号不算书；取不到从严）。"""
    from guji_manager import cand_gate as CG
    from guji_manager.release_write_guard import glyph_wenyi_problem
    assert CG.payload_book({"book": "03"}) is None and CG.payload_book({"book": "03", "ws": "96mid1ogzk"}) == "96mid1ogzk"
    assert CG.payload_book({"book_id": "96mid1ogzk"}) == "96mid1ogzk" and CG.payload_book({"book": "殿本"}) == "殿本"
    base = dict(basis="glyph_wenyi", shape="土", cand="土士", ref="土", machine="土", level="ai", v="confirm")
    w = {"ctx": {"L": "天地玄黄宇宙洪荒", "R": "日月盈昃辰宿列張"}, "wenyi": {"char": "土", "conf": "high"}}
    for extra in ({"ws": "96mid1ogzk"}, {"book_id": "96mid1ogzk"}, {"book": "03", "ws": "96mid1ogzk"}, {"book": "殿本"}, {}):   # 带书或不带书（从严）都拦
        why = glyph_wenyi_problem({**base, **w, **extra})
        assert why and "混用字组" in why, (extra, why)
    why = glyph_wenyi_problem({**base, **w, "ws": "988g89tszv"})                  # 汉书：书级组不适用，不因士土挡
    assert not why or "混用字组" not in why


def test_partial_groups_not_released_by_ref_same():
    """总管/GM4 12-28：partial 组（全局未末；全唐文日曰按书覆盖成 partial）刻形只有一点区分度，ref_same／machine_same 不放；殿本士土（书级混用）也不放。"""
    from guji_manager import ai_basis as A
    for ws, a, b in (("995ejelvk0", "日", "曰"), ("995ejelvk0", "曰", "日"), ("988g89tszv", "未", "末"), ("96mid1ogzk", "士", "土"), ("995ejelvk0", "未", "末")):
        sc = {a: 0.9, b: 0.5}                                  # 候选分数远低于决定字也算（混用／部分混用不看分数）
        cs = A.relevant_cands(a, b, sc, ws)
        assert b in cs, (a, b)
        assert A.pair_kind(a, cs, ws) in ("混用", "部分混用"), (ws, a, b)
        p = {"basis": "ref_same", "shape": a, "ref": a, "cand": b, "cand_scores": sc, "ws": ws, "pair_kind": "形近异义", "level": "ai", "v": "confirm"}
        assert A.basis_problem(p), (ws, a, b)
    # 汉书日曰仍是全局混用；非混用的形近异义不受影响
    assert A.pair_kind("日", "曰", "988g89tszv") == "混用"


def test_old_cv_registry_without_book_groups_still_strict(tmp_path, monkeypatch):
    """GM4 12-28：旧版 cv 登记没有 layer=book 组时，殿本士土不能悄悄放过——manager 自带保底表（config/book_mixed_floor.json）并入。
    本测试自带固定的旧版登记样例，不依赖本机 cv 版本。"""
    import json
    from guji_manager import _cv, cand_gate as CG, ai_basis as A
    d = tmp_path / "config" / "near_groups"; d.mkdir(parents=True)
    (d / "wenyi.json").write_text(json.dumps({"groups": {"jys": {"chars": ["己", "已", "巳"], "wenyi_kind": "mixed", "layer": "global"},
                                                         "wm": {"chars": ["未", "末"], "wenyi_kind": "partial", "layer": "global"}},
                                              "overrides": [{"book": "全唐文", "group": "ry", "wenyi_kind": "partial"}]}), encoding="utf-8")
    monkeypatch.setattr(_cv.near_registry_mod, "REPO", tmp_path, raising=False)
    monkeypatch.setattr(CG, "_MIXED_GROUPS", None); monkeypatch.setattr(CG, "_MIXED_OVERRIDES", []); monkeypatch.setattr(CG, "_BOOK_MIXED", [])
    try:
        assert any({"士", "土"} <= g for g in CG.mixed_groups("殿本"))
        assert A.pair_kind("土", "士", "殿本") == "混用"
        assert A.pair_kind("土", "士", None) == "混用"
        assert not any({"士", "土"} <= g for g in CG.mixed_groups("汉书"))        # 书级组只对殿本
    finally:
        CG._MIXED_GROUPS = None                                                    # 让后面的测试重读真登记


def test_book_floor_groups_found_in_current_cv_registry():
    """保底表里的书级组必须在当前 cv 登记里找得到（cv 仍是真源，保底表只补不删）；找不到＝cv 太旧或登记被改，红灯提醒。"""
    from guji_manager import cand_gate as CG
    assert CG.book_floor_missing() == [], f"保底表有组在 cv 登记里找不到：{CG.book_floor_missing()}（升 cv 或核对登记）"
