"""3a-cand-guard 负例套件（GM3 12-22，数据驱动报告 4.1）：本周真错例整理成负例，改坏任一道拦就红。
每类 ≥3～10 条；写入一致闸（release_write_guard）、hold_reason、IMAGE_ONLY_PAIRS、canon、码位表严格读、variant_tie 都在。"""
from types import SimpleNamespace as NS

import pytest

from guji_manager.charnorm import CharNorm, CodepointTableError, codepoints_strict, load_norm_strict
from guji_manager.codepoint_canon import canon_release
from guji_manager.release_write_guard import BatchInconsistent, check_batch, check_event, guard

NO_EXEMPT = lambda a, b: False  # noqa: E731
try:
    import open_guji_cv  # noqa: F401
    HAS_CV = True
except ImportError:
    HAS_CV = False
needs_cv = needs_cv_early = pytest.mark.skipif(not HAS_CV, reason="没装 open-guji-cv")


def ev(cell, shape, *, u=1, book="095", **fields):
    return NS(target=NS(key=cell, book=book, anchor={"u": u}), payload={"v": "confirm", "level": "ai", "shape": shape, "u": u, **fields})


# ① 候选外写串：真例 093:22:1:1 祇祗放揚、057 判末写榮，加 8 条同型
WRITE_CROSS = [
    ("093:22:1:1", "揚", "祗祇"), ("057:87:2:10", "榮", "末未"), ("065:43:5:20", "子", "于於"), ("069:35:9:1", "于", "子予"),
    ("070:148:3:17", "人", "入八"), ("112:39:7:15", "一", "二三"), ("073:79:7:21", "俟", "候侯"), ("103:122:2:15", "俟", "候侯"),
    ("063:98:9:2", "閶", "閭閻"), ("03:16:8:11b", "而", "面雨"),
]


@pytest.mark.parametrize("cell,ch,cand", WRITE_CROSS)
def test_write_cross_candidate_blocked(cell, ch, cand):
    assert "不在本格候选" in (check_event(ev(cell, ch, cand=cand), norm=CharNorm({}), hold=None) or "")


def test_write_cross_via_machine_ref():
    assert check_event(ev("a:1:1:1", "榮", machine="末", ref="未"), norm=CharNorm({})) is not None
    assert check_event(ev("a:1:1:1", "末", machine="末", ref="未"), norm=CharNorm({})) is None


# ② u 与格号串
@pytest.mark.parametrize("u,real", [(1, 2), (100, 101), (8428, 8429)])
def test_u_cell_mismatch_blocked(u, real):
    assert "不符" in (check_event(ev("065:43:5:20", "子", u=u, cand="子于"), norm=CharNorm({}), u_of=lambda k: real) or "")


# ③ 码位未归一
@pytest.mark.parametrize("old,new", [("侶", "侣"), ("戶", "戸"), ("陰", "隂"), ("巿", "市"), ("鎮", "鎭")])
def test_not_canon_blocked(old, new):
    n = CharNorm({old: new})
    assert "未按本书码位表归一" in (check_event(ev("c:1:1:1", old, cand=old + new), norm=n, hold=None, exempt=NO_EXEMPT) or "")
    assert check_event(ev("c:1:1:1", new, cand=old + new), norm=n, exempt=NO_EXEMPT) is None


# ④ 批级串
def test_batch_same_u_two_chars():
    with pytest.raises(BatchInconsistent):
        check_batch([ev("a:1:1:1", "子", u=5), ev("a:1:1:1", "于", u=5)])


def test_batch_cell_two_u_and_dup_cell():
    with pytest.raises(BatchInconsistent):
        check_batch([ev("a:1:1:1", "子", u=5), ev("a:1:1:1", "子", u=6)])
    with pytest.raises(BatchInconsistent):
        check_batch([ev("a:1:1:1", "子", u=5), ev("a:1:1:1", "子", u=5)])


def test_guard_returns_refused_with_reason():
    ok, bad = guard([ev("a:1:1:1", "揚", u=1, cand="祗祇"), ev("a:1:1:2", "祗", u=2, cand="祗祇")], norm=CharNorm({}))
    assert len(ok) == 1 and len(bad) == 1 and "疑写串" in bad[0][1]


# ⑤ 码位表读失败：不能当空表
def test_codepoint_table_read_failure(tmp_path):
    with pytest.raises(CodepointTableError):
        codepoints_strict(None)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "codepoints.yaml").write_text("codepoints: [1, 2\n", encoding="utf-8")       # 坏 YAML
    with pytest.raises(CodepointTableError):
        load_norm_strict(tmp_path, "x")
    (tmp_path / "config" / "codepoints.yaml").write_text("codepoints: abc\n", encoding="utf-8")         # 不是映射
    with pytest.raises(CodepointTableError):
        load_norm_strict(tmp_path, "x")


# ⑥ 候→𠋫 暂不归一；人裁不动；读不到 cv 抛错
def test_canon_hold_hou():
    assert canon_release("候", CharNorm({"候": "𠋫"}), exempt=NO_EXEMPT) == "候"
    assert canon_release("戶", CharNorm({"戶": "戸"}), level="human", exempt=NO_EXEMPT) == "戶"


# ⑦ variant_tie 当硬拦不挑
@needs_cv_early
def test_variant_tie_skip_reason():
    from guji_manager import near_wenyi as N
    assert "variant_tie".startswith(N.SKIP_REASONS)


# ── 以下要装 cv（hold_reason 读登记表）──
def _M():
    from guji_manager.feedback import majority
    return majority


def _hold(carve=None, variants=None):
    M = _M()
    return M.final_hold(lambda v: carve or {}, variants if variants is not None else M.registry_variant_pairs())


# 户/戸 异体形：康熙 04:50:2:6a、04:122:6:14b
@pytest.mark.parametrize("cell,ch,others", [
    ("04:50:2:6a", "户", {"戸", "尸"}), ("04:122:6:14b", "户", {"戸"}), ("04:1:1:1", "户", {"戶"}), ("04:1:1:2", "戶", {"户"}),
])
@needs_cv
def test_variant_form_blocked(cell, ch, others):
    assert _hold()(ev(cell, ch, cand="".join(others | {ch})), ch, others, None, None)


# 刻形字对（全唐文表）：榮滎 刺剌 嗚鳴 等 ≥10 对
CARVE = [("榮", "滎"), ("剌", "刺"), ("嗚", "鳴"), ("疎", "踈"), ("攢", "攅"), ("淸", "清"), ("靑", "青"), ("侯", "候"), ("日", "目"), ("木", "本"), ("奥", "奧")]


@pytest.mark.parametrize("a,b", CARVE)
@needs_cv
def test_carve_pair_blocked(a, b):
    carve = {a: {b}, b: {a}}
    assert _hold(carve)(ev("115:12:2:16a", a, cand=a + b, book="115"), a, {b}, None, None)


# 须看图字对：候𠉀 専專 偏徧（太大 問間 用户 12-22 10:57Z 选「全部直接放」，已移出，见下）
@pytest.mark.parametrize("pair", ["候𠉀", "専專", "偏徧"])
@needs_cv
def test_image_only_pairs_blocked(pair):
    a, b = pair
    assert _hold()(ev("95:74:2:5", a, cand=pair, book="95"), a, {b}, None, None)


# 机器首选与整理本一致、文意读成另一字 → 须看图（子于 等照拦）；太大、問間 用户 12-22 10:57Z 选直接放，免此拦
@pytest.mark.parametrize("cell,ch,mach", [("60:114:6:9", "子", "于"), ("01:1:1:1", "戌", "戊")])
@needs_cv
def test_machine_ref_agree_blocks_meaning_flip(cell, ch, mach):
    M = _M()
    assert M.hold_reason(cell, cell.split(":")[0], ch, {ch, mach}, {}, lambda v: {}, frozenset(), machine=mach, ref=mach, pure={})


# 太大、問間：12-22 11:50 PST 收紧——机器首选等于放行字才放，不等（含为空）留待审；原「直接放」的 10:57Z 口径已被取代
@pytest.mark.parametrize("cell,ch,mach", [("95:74:2:5", "大", "太"), ("22:139:2:9", "太", "大"), ("76:13:7:6", "間", "問"), ("4:60:9:9", "間", "閒"), ("16:107:2:11", "大", "")])
@needs_cv
def test_user_direct_pairs_need_machine_equal(cell, ch, mach):
    M = _M()
    why = M.hold_reason(cell, cell.split(":")[0], ch, {ch, mach}, {}, lambda v: {}, frozenset(), machine=mach, ref=mach, pure={})
    assert why and "机器首选" in why


@pytest.mark.parametrize("cell,ch", [("17:9:6:17", "大"), ("17:9:4:5", "太"), ("17:11:6:5", "間"), ("17:38:4:21", "問")])
@needs_cv
def test_user_direct_pairs_machine_equal_passes(cell, ch):
    M = _M()
    assert not M.hold_reason(cell, cell.split(":")[0], ch, {ch}, {}, lambda v: {}, frozenset(), machine=ch, ref=ch, pure={})


@needs_cv
def test_pair_machine_rule_can_be_off_for_recheck():
    M = _M()
    assert not M.hold_reason("95:74:2:5", "95", "大", {"大", "太"}, {}, lambda v: {}, frozenset(), pair_machine_rule=False)


# 本周 release_bench 里 v1213 放错的真错例（CV4 12-22 复算：金标 105 格里真错 9）：现有拦（hold_reason／IMAGE_ONLY）按 cell 复核。
# 出山（38:94:1:14）没有授权组，现在写不进去（majority/near-wenyi 都按授权组放），列在这里只记真错例；入八、面而 各只有 1 格错例，不加暂拦（总管 12-22），靠监控积累再议。
# 「已知漏」＝机器首选非空、整理本空、字对不在须看图名单，现有规则本来就拦不住（口径：机器、整理本都空/不一致的格维持原口径，
# 用户未改；见 重放-八对与六格-1222/README），用 xfail 记下来，不算红；将来补拦后会转 XPASS 提醒去掉标记。
REAL_ERRORS = [
    ("82:65:8:7", "呂", "吕", "吕", "㠯", False), 
    # 太大、問間 的 95:74:2:5、92:48:9:6、22:139:2:9、76:13:7:6：用户 12-22 10:57Z 选「全部直接放」，字对不再拦；这 4 格是金标已定字，靠人裁／金标压过 AI，不靠字对拦
    ("60:114:6:9", "子", "于", "于", "于", False),
    ("21:95:8:5", "入", "八", "八", "", True), ("87:41:6:3", "未", "末", "末", "", True), ("38:94:1:14", "出", "山", "山", "", True),
    ("18:115:3:20", "面", "而", "而", "", True),
]


@needs_cv
@pytest.mark.parametrize("cell,ai,truth,machine,ref,known_leak", REAL_ERRORS,
                         ids=[x[0] for x in REAL_ERRORS])
def test_real_bench_errors_blocked(cell, ai, truth, machine, ref, known_leak):
    M = _M()
    if known_leak:
        pytest.xfail("已知漏：机器首选≠文意字、整理本空、字对不在须看图名单，现行口径不拦（总管/CV4 12-22 定）")
    others = {c for c in (machine, ref, truth) if c} - {ai}
    e = ev(cell, ai, book=cell.split(":")[0], machine=machine, ref=ref, cand=ai + truth)
    why = M.final_hold(lambda v: {}, M.registry_variant_pairs())(e, ai, others, machine or None, ref or None) \
        or M.hold_reason(cell, cell.split(":")[0], ai, others | {machine, ref} - {""}, {}, lambda v: {}, M.registry_variant_pairs(),
                         machine=machine or None, ref=ref or None, pure={})
    assert why, f"{cell} {ai}（金标 {truth}）应被拦"


def test_ci_must_have_cv():
    """CI（环境变量 CI 非空）里必须装了 cv：否则上面的 cv 相关负例会静默跳过、CI 永远绿（总管 12-22）。本机没装 cv 不受影响。"""
    import os
    if os.environ.get("CI"):
        assert HAS_CV, "CI 里没装 open-guji-cv，3a-cand-guard 负例套件的 cv 用例全被跳过"


def test_trad_simp_fold_only_for_candidate_check(monkeypatch):
    """机器首选是简体（单）、AI 录繁体正字（單）：候选内比对按繁简折叠，不误拒；写入的字不变；真候选外仍拒。"""
    import guji_manager.charnorm as C
    monkeypatch.setattr(C, "_T2S", lambda c: {"單": "单"}.get(c, c))
    assert check_event(ev("c:1:1:1", "單", cand="单"), norm=CharNorm({}), exempt=NO_EXEMPT) is None
    assert check_event(ev("c:1:1:1", "揚", cand="祗祇"), norm=CharNorm({}), exempt=NO_EXEMPT) is not None
    ok, bad = guard([ev("c:1:1:1", "單", cand="单")], norm=CharNorm({}), exempt=NO_EXEMPT)
    assert ok[0].payload["shape"] == "單"        # 写入的字不变


# ── near-wenyi「三路全同」走 wenyi_batch.finish 的整条路径（CV4 审出：自拼 payload 不带候选，闸空转）──
def _finish_event(r):
    from guji_manager.wenyi_batch import confirm_payload
    q = {"char": r["ai"], "conf": "high"}      # 12-27：文意依据要带各路与模型（release_write_guard.wenyi_evidence_problem）
    p = confirm_payload({"L": "前文前文", "R": "后文后文", "a": q, "b": q, **r}, CharNorm({}), "claude-x", model="claude-sonnet-5-5", route_models=["claude-sonnet-5-5", "claude-opus-5-6"])
    return NS(target=NS(key=r["cell"], book=r["vol"], anchor={"u": r["u"]}), payload=p)


def test_finish_payload_carries_candidates():
    e = _finish_event(dict(vol="04", cell="04:50:2:6a", u=1, ai="户", machine="戸", ref="", cand="尸户", pending_reason=""))
    assert e.payload["machine"] == "戸" and e.payload["cand"] == "尸户" and "pending_reason" not in e.payload


@pytest.mark.parametrize("pending_reason", ["variant_tie", "iron_near_pair", "variant_tie_x"])
def test_finish_path_variant_tie_refused(pending_reason):
    e = _finish_event(dict(vol="04", cell="04:1:1:1", u=1, ai="户", machine="户", ref="", cand="户戸", pending_reason=pending_reason))
    ok, bad = guard([e], norm=CharNorm({}), exempt=NO_EXEMPT)
    assert not ok and "不能凭上下文放行" in bad[0][1]


def test_finish_path_no_candidates_refused_but_nochar_ok():
    e = _finish_event(dict(vol="04", cell="04:1:1:1", u=1, ai="户"))          # 三项全缺
    ok, bad = guard([e], norm=CharNorm({}), exempt=NO_EXEMPT)
    assert not ok and "缺 machine" in bad[0][1]
    e2 = NS(target=e.target, payload={**e.payload, "basis": "ai_nochar"})      # -nochar 等豁免
    assert guard([e2], norm=CharNorm({}), exempt=NO_EXEMPT)[0]
    e3 = NS(target=e.target, payload={**e.payload, "no_cand_ok": True})
    assert guard([e3], norm=CharNorm({}), exempt=NO_EXEMPT)[0]


@needs_cv
@pytest.mark.parametrize("ai,machine,cand", [("户", "戸", "尸户"), ("偏", "徧", "偏徧")])
def test_finish_path_hard_blocks_apply(ai, machine, cand):
    """整条路径：带了 machine／cand，户戸异体、偏徧 须看图都被一致闸拦住。"""
    e = _finish_event(dict(vol="04", cell="04:1:1:1", u=1, ai=ai, machine=machine, cand=cand))
    ok, bad = guard([e], norm=CharNorm({}), hold=_hold(), exempt=NO_EXEMPT)
    assert not ok and bad


@needs_cv
def test_not_judged_pairs_shared_by_majority_and_near_wenyi():
    from guji_manager import near_wenyi as N
    M = _M()
    assert N.NOT_JUDGED_PAIRS is M.NOT_JUDGED_PAIRS and frozenset("未末") in M.NOT_JUDGED_PAIRS
    ok, sk = M.plan([{"book": "28", "group": "wm", "cell": "28:1:1:1", "u": 1, "trials": [{"char": "末", "conf": "high"}] * 3, "cand": "末未"}],
                    {}, groups={"wm": "未末"}, vision_reads={}, carve_of=lambda v: {})
    assert not ok and "不判的字对" in sk[0][1]


# 脉经 3:35:6:15（MJ 回核 12-22）：候选是库排序的长串，第 4 位的「㓨」与刺是异体，但争点只有机器首选剌／整理本刺 → 不该拦
LONG = "剌刺刾㓨剩勅頼劇𰄯莿剧刦𠟵敕𭤜刻"


def test_variant_block_ignores_far_candidates_in_long_list():
    M = _M()
    V = frozenset({frozenset("刺㓨")})
    h = M.final_hold(lambda v: {}, V)
    e = ev("003:3:35:6:15", "刺", cand=LONG, machine="剌", ref="刺")
    assert check_event(e, norm=CharNorm({}), hold=h, exempt=NO_EXEMPT) is None


def test_variant_block_still_catches_machine_or_ref_and_short_cand():
    M = _M()
    V = frozenset({frozenset("刺㓨"), frozenset("吕呂")})
    h = M.final_hold(lambda v: {}, V)
    assert "互为异体" in (check_event(ev("a:1:1:1", "刺", cand=LONG, machine="㓨", ref="刺"), norm=CharNorm({}), hold=h, exempt=NO_EXEMPT) or "")
    assert "互为异体" in (check_event(ev("a:1:1:2", "吕", cand="吕呂", machine="呂", ref=""), norm=CharNorm({}), hold=h, exempt=NO_EXEMPT) or "")
    assert "互为异体" in (check_event(ev("a:1:1:3", "吕", cand=LONG, machine="呂", ref="吕"), norm=CharNorm({}), hold=h, exempt=NO_EXEMPT) or "")


# QTW 12-22 真例：086:21:9:4a（夹注格，全唐文书文格号不带 a／b，按格号取空上下文）三票只凭先验投「已」被放行，应为「紀」
def test_real_case_086_21_9_4a_empty_context_refused():
    e = _finish_event(dict(vol="086", cell="086:21:9:4a", u=4185, ai="已", machine="紀", ref="紀", cand="已己巳", L="", R=""))
    ok, bad = guard([e], norm=CharNorm({}), exempt=NO_EXEMPT)
    assert not ok and "上下文" in bad[0][1]


def test_majority_event_without_context_refused_and_with_context_passes():
    from guji_manager.feedback import majority as M
    row = {"book": "086", "cell": "086:21:9:4a", "u": 4185, "group": "jys", "cand": "已己巳", "machine": "已", "ref": "已", "ctx": {"left": "", "right": ""}}
    ev = M.build_event(row, "已", {"已": 3}, batch="b", seq=1, source_rev=None, release=True)
    assert "上下文" in (check_event(ev, norm=CharNorm({}), exempt=NO_EXEMPT) or "")
    row["ctx"] = {"left": "暴者言", "right": "困久得申"}
    tr = [{"char": "已", "conf": "high", "model": m} for m in ("claude-sonnet-5-5", "claude-opus-5-6", "claude-sonnet-5-5")]
    ev = M.build_event(row, "已", {"已": 3}, batch="b", seq=1, source_rev=None, release=True, trials=tr, model="claude-sonnet-5-5")
    assert check_event(ev, norm=CharNorm({}), exempt=NO_EXEMPT) is None
    ev0 = M.build_event(row, "已", {"已": 3}, batch="b", seq=1, source_rev=None, release=True)      # 没带模型和各路：不认标签
    assert "缺字段" in (check_event(ev0, norm=CharNorm({}), exempt=NO_EXEMPT) or "")


# 12-22 脉经备选列：放行字不是整理本字、候选里又没有整理本字＝候选取错（悸→季、羊→年）
@pytest.mark.parametrize("cell,ch,ref,cand", [("5:55:9:7", "季", "悸", "季李乖"), ("6:38:10:17", "年", "羊", "年牢革罕皁")])
def test_ref_missing_from_candidates_refused(cell, ch, ref, cand):
    e = ev(cell, ch, machine=ch, ref=ref, cand=cand)
    assert "整理本字" in (check_event(e, norm=CharNorm({}), exempt=NO_EXEMPT) or "")


def test_ref_check_not_triggered_when_ref_in_cand_equal_or_placeholder():
    n = CharNorm({})
    assert check_event(ev("a:1:1:1", "季", machine="季", ref="悸", cand="季悸李"), norm=n, exempt=NO_EXEMPT) is None   # 整理本字在候选
    assert check_event(ev("a:1:1:2", "悸", machine="季", ref="悸", cand="季李乖"), norm=n, exempt=NO_EXEMPT) is None   # 放行字＝整理本字
    assert check_event(ev("a:1:1:3", "那", machine="那", ref="〓", cand="那郍挪"), norm=n, exempt=NO_EXEMPT) is None    # 〓 占位不算
    assert check_event(ev("a:1:1:4", "熱", machine="熱", ref="热", cand="熱熟"), norm=n, exempt=NO_EXEMPT) is None      # 繁简折叠
