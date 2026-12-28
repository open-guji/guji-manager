"""basis-supplement：给 AI 级事件补依据（CV0 12-24 令）：六类、同义异体、对包核 ref、已有人裁跳过、可重复跑、干跑不写。"""
import pytest

from guji_manager import basis_supplement as BS
from guji_manager._cv import EventLog, EventTarget, make_event

WS, VOL, U = "988g3f0wsu", "02", 777


def _ai(shape="高", u=U, vol=VOL, batch="B-ai", seq=1, **pl):
    p = {"v": "confirm", "shape": shape, "level": "ai", "by": "x", "channel": "llm", "u": u, **pl}
    return make_event(batch, seq, "confirm", EventTarget(step="feedback", unit="cell", key=f"{vol}:5:3:7", book=vol, anchor={"u": u, "v": 1}), p, actor="model", ts="2026-12-24T00:00:00Z")


def _human(shape="髙", u=U, vol=VOL):
    p = {"v": "confirm", "shape": shape, "level": "human", "by": "sheldon", "channel": "web_vote", "u": u}
    return make_event("H-web", 1, "confirm", EventTarget(step="feedback", unit="cell", key=f"{vol}:5:3:7", book=vol, anchor={"u": u, "v": 1}), p, actor="user", ts="2026-12-24T01:00:00Z")


class FakeLog:
    def __init__(self, evs):
        self.evs = list(evs)
        self.appended = []

    def iter_all(self):
        return iter(self.evs)

    def latest_seq(self, b):
        return max((e.seq for e in self.evs if e.batch == b), default=0)


class _Scores(dict):
    """测试替身：任何字都有分数（放行字 0.97，其余 0.5）。"""
    def __contains__(self, c):
        return True

    def __bool__(self):
        return True

    def __getitem__(self, c):
        return 0.97 if c in "高液掖" else 0.5


class Ctx:
    def __init__(self, cur="高", ref="高", mach="高", clf=False, nosc=False):
        self.cur_, self.ref_, self.mach_, self.clf, self.nosc = cur, ref, mach, clf, nosc

    def cur(self, vol, u):
        return ("5:3:7", self.cur_) if self.cur_ else None

    def pack_ref(self, *a):
        return self.ref_

    def pack_machine(self, *a):
        return self.mach_

    def pack_cands(self, *a):
        return [self.mach_] if self.mach_ else None      # 现行包机器候选（12-28：字对类型要用，取不到就不写）

    def pack_cand_scores(self, *a):
        return None if self.nosc else _Scores()

    def clf_ok(self, pair):
        return self.clf


def _row(cls="整理本同字", ai="高", expl="整理本册2第5页同字「高」", src="products/02/align_ref/p0005.json", u=U, vol=VOL):
    return {"书": "史記", "册": vol, "u": str(u), "AI字": ai, "basis_class": cls, "说明": expl, "出处": src}


def one(row, evs, ctx, **k):
    return BS.check_row(row, evs, ctx, "now")


def test_ref_same_writes_with_ref_from_pack():
    r, why, oid, plan = one(_row(), [_ai()], Ctx())
    assert r == "写" and plan["payload"]["basis_class"] == "整理本同字" and plan["payload"]["ref"] == "高" and plan["payload"]["shape"] == "高"
    assert plan["payload"]["supplement_of"] == oid and plan["payload"]["level"] == "ai"        # 不改字、不改级别


def test_hand_filled_ref_is_dropped_and_pack_ref_wins():
    r, why, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_ai(ref="手填")], Ctx(ref=None))
    assert r == "跳过" and plan is None and "整理本字和机器首选" in why        # 12-28：文意类包里取不到整理本字就不写（手填的 ref 不当依据）
    r, _, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_ai(ref="手填")], Ctx(ref="高", mach="高"))
    assert r == "写" and plan["payload"]["ref"] == "高" and plan["payload"]["machine"] == "高" and plan["payload"]["basis"] == "wenyi"
    r, why, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_ai()], Ctx(ref="高", mach=None))
    assert r == "跳过"                                                           # 机器首选取不到：不写
    _, _, _, plan = one(_row(), [_ai(ref="手填")], Ctx(ref="高"))
    assert plan["payload"]["ref"] == "高"


def test_rejects_unknown_class_and_missing_fields():
    assert one(_row(cls="看图"), [_ai()], Ctx())[0] == "拒收"
    assert one(_row(expl=""), [_ai()], Ctx())[0] == "拒收"
    assert one(_row(src=""), [_ai()], Ctx())[0] == "拒收"
    assert one(_row(cls="文意", expl="没有引文只有话"), [_ai()], Ctx())[0] == "拒收"
    assert one(_row(cls="用户定口径", src="用户说的"), [_ai()], Ctx())[0] == "拒收"      # 出处没有路径或消息号
    assert one(_row(cls="用户定口径", src="ai-team/process/x.md"), [_ai()], Ctx())[0] == "写"


def test_ref_must_equal_same_char_not_registered_synonym():
    r, why, *_ = one(_row(ai="高"), [_ai()], Ctx(ref="髙"))
    assert r == "跳过" and "只认同一个字" in why                  # 髙高登记同义也不算同字
    assert one(_row(ai="高"), [_ai()], Ctx(ref=None))[0] == "跳过"       # 包里取不到


def test_machine_same_checks_pack():
    assert one(_row(cls="机器首选同字", expl="首选高", src="a.json"), [_ai()], Ctx(mach="高"))[0] == "写"
    assert one(_row(cls="机器首选同字", expl="首选高", src="a.json"), [_ai()], Ctx(mach="髙"))[0] == "跳过"
    assert one(_row(cls="机器首选同字", expl="首选高", src="a.json"), [_ai()], Ctx(mach=None))[0] == "跳过"


def test_synonym_variant_only_measure_with_clf_or_user_rule():
    c = Ctx(cur="髙", ref="髙", mach="髙")
    for cls in ("文意", "全书固定写法", "整理本同字", "机器首选同字"):
        r, why, *_ = one(_row(cls=cls, expl="「高」说明" if cls == "文意" else "说明", ai="高"), [_ai()], Ctx(cur="髙", ref="高", mach="高"))
        assert r == "跳过" and "同义异体" in why, cls
    assert one(_row(cls="机器测量", ai="高"), [_ai()], Ctx(cur="髙", ref=None, mach=None, clf=False))[0] == "跳过"
    assert one(_row(cls="机器测量", ai="高"), [_ai()], Ctx(cur="髙", ref=None, mach=None, clf=True))[0] == "写"
    assert one(_row(cls="用户定口径", ai="高", src="ai-team/process/x.md"), [_ai()], c)[0] == "写"


def test_skips_human_ruling_wrong_u_wrong_char_and_wrong_vol():
    assert one(_row(), [_ai(), _human()], Ctx())[0] == "跳过"
    assert "对不上" in one(_row(u=999), [_ai()], Ctx())[2:] or one(_row(u=999), [_ai()], Ctx())[0] == "跳过"
    assert one(_row(ai="低"), [_ai()], Ctx())[0] == "跳过"                          # AI 字对不上
    assert one(_row(vol="03"), [_ai()], Ctx())[0] == "跳过"                         # u 只在同册内唯一：别册同 u 不算


def test_dry_run_writes_nothing_and_is_idempotent(tmp_path):
    log = FakeLog([_ai()])
    res = BS.run([_row()], log, WS, Ctx(), apply=False, out_path=tmp_path / "o.tsv")
    assert res[0]["结果"] == "写" and res[0]["新事件"].startswith("evt_B-ai~basis_") and log.appended == []
    assert (tmp_path / "o.tsv").read_text(encoding="utf-8").startswith("书\t册")
    res2 = BS.run([_row(), _row()], FakeLog([_ai()]), WS, Ctx(), apply=False)
    assert [r["结果"] for r in res2] == ["写", "跳过"] and "已补" in res2[1]["原因"]


def test_apply_appends_backs_up_and_reads_back(tmp_path):
    log = EventLog(tmp_path / "feedback")
    log.append([_ai()])
    res = BS.run([_row()], log, WS, Ctx(), apply=True)
    assert res[0]["结果"] == "写"
    evs = list(EventLog(tmp_path / "feedback").iter_all())
    new = [e for e in evs if e.payload.get("supplement_of")]
    assert len(new) == 1 and new[0].payload["shape"] == "高" and new[0].payload["basis_class"] == "整理本同字"
    assert [e for e in evs if e.id == "evt_B-ai_000001"][0].payload.get("basis_class") is None       # 老事件原样
    # 再跑一遍：不重写
    res = BS.run([_row()], EventLog(tmp_path / "feedback"), WS, Ctx(), apply=True)
    assert res[0]["结果"] == "跳过" and "已补" in res[0]["原因"]
    assert len([e for e in EventLog(tmp_path / "feedback").iter_all() if e.payload.get("supplement_of")]) == 1


def test_read_list_needs_columns(tmp_path):
    p = tmp_path / "a.tsv"
    p.write_text("书\t册\tu\n史記\t2\t5\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        BS.read_list(p)


def test_untrusted_pack_says_fetch_current_pack():
    class C(Ctx):
        def pack_problem(self, vol):
            return "本机没有该册包（products/02）。请先取现行包：guji products pack fetch 02 -w X"
    for cls, kw in (("整理本同字", dict(ref=None)), ("机器首选同字", dict(mach=None))):
        r, why, *_ = one(_row(cls=cls, expl="说明", src="a.json"), [_ai()], C(**kw))
        assert r == "跳过" and "请先取现行包" in why and "guji products pack fetch" in why
    r, why, *_ = one(_row(), [_ai()], C(ref="髙"))              # 包可读、字不同：不是包的问题
    assert "只认同一个字" in why


def test_session_caches_vol_index_and_main_label(monkeypatch):
    from guji_manager import ai_hold as H
    calls = {"vol": 0, "main": 0}

    class V:
        def __init__(self, *a):
            calls["vol"] += 1
            self.by_u = {5: ("1:1:1", "高")}
    import guji_manager.cell_at as CA
    monkeypatch.setattr(CA, "Vol", V)
    monkeypatch.setattr(H, "_pack_vol_dir", lambda ws, b: __import__("pathlib").Path("/x/products/02"))
    monkeypatch.setattr(H, "_pack_main_problem", lambda ws, d: calls.__setitem__("main", calls["main"] + 1))
    with H.pack_session():
        for _ in range(5):
            assert H._pack_cell("w", "02", "02:1:1:1", 5) is not None
    assert calls == {"vol": 1, "main": 1}
    H._pack_cell("w", "02", "02:1:1:1", 5)
    H._pack_cell("w", "02", "02:1:1:1", 5)
    assert calls["vol"] == 3 and calls["main"] == 3                  # 会话外照旧每次核


def test_apply_rechecks_pack_before_writing(tmp_path):
    class C(Ctx):
        def recheck(self, vols):
            return ["02：本机包是 a，中心 main 是 b（旧包或副本）"]
    log = EventLog(tmp_path / "feedback")
    log.append([_ai()])
    with pytest.raises(SystemExit) as ei:
        BS.run([_row()], log, WS, C(), apply=True)
    assert "写之前再核包" in str(ei.value)
    assert not [e for e in EventLog(tmp_path / "feedback").iter_all() if e.payload.get("supplement_of")]


def test_measure_on_unlisted_variant_only_when_already_landed_and_three_items(monkeypatch):
    monkeypatch.setattr(BS, "_variant", lambda a, b: {a, b} == {"户", "戸"})
    base = dict(cls="机器测量", ai="户", expl="分类器测得", src="ai-team/x.md")
    c_landed = Ctx(cur="户", ref="戸", mach=None, clf=False)      # 现字＝AI 字户，整理本是戸
    row = {**_row(**base), "分类器版本": "v1", "概率": "0.97", "核数表": "ai-team/tbl.tsv"}
    r, why, oid, plan = one(row, [_ai(shape="户")], c_landed)
    assert r == "写" and plan["payload"]["landed_only"] is True and plan["payload"]["prob"] == 0.97     # 记录标明不让闸放行新格
    # 书文现字不是 AI 字：新放行，不收
    assert one(row, [_ai(shape="户")], Ctx(cur="戸", ref="戸", mach=None, clf=False))[0] == "跳过"
    # 三样缺一不收
    for k in ("分类器版本", "概率", "核数表"):
        assert one({**row, k: ""}, [_ai(shape="户")], c_landed)[0] == "拒收", k
    assert one({**row, "概率": "高"}, [_ai(shape="户")], c_landed)[0] == "拒收"
    assert one({**row, "概率": "1.5"}, [_ai(shape="户")], c_landed)[0] == "拒收"
    # 过了清单的照收，不带 landed_only，也不要求三样
    r, _, _, plan = one(_row(**base), [_ai(shape="户")], Ctx(cur="戸", ref="戸", mach=None, clf=True))
    assert r == "写" and "landed_only" not in plan["payload"]


def test_unlanded_volume_hint():
    from guji_manager import basis_supplement as BS
    class V:  by_u = {}
    ctx = BS.Ctx.__new__(BS.Ctx); ctx._vols = {"2": V()}
    assert ctx.vol_unlanded("2")


@pytest.mark.parametrize("suffix", ["~u", "~r"])
def test_supplement_of_copy_event_carries_provenance_and_passes_strict_write(tmp_path, suffix):
    """SJ 12-25：老事件是 ~u／~r 抄件、payload 没有 by／channel；补写件必须自己带齐三字段，干跑和真写都过严格校验。"""
    from guji_manager._cv import Event
    old = _ai(batch="r62-ctx2e" + suffix)
    pl = {k: v for k, v in (old.payload or {}).items() if k not in ("by", "channel")}
    old = Event.model_validate({**old.model_dump(mode="json"), "payload": pl})
    log = EventLog(tmp_path)
    log.append([old])                       # ~u／~r 豁免写入
    res = BS.run([_row()], log, WS, Ctx(), apply=True)
    assert res[0]["结果"] == "写", res
    new = [e for e in EventLog(tmp_path).iter_all() if e.batch.endswith("~basis")]
    assert len(new) == 1
    p = new[0].payload
    assert p["level"] == "ai" and p["channel"] == "script" and p["by"].startswith("basis-supplement/")
    assert p["supplement_of"] == old.id


def test_dry_run_rejects_what_write_would_reject(monkeypatch):
    class StrictLog(FakeLog):
        def _strict_provenance(self, evs):
            raise ValueError("来源三字段不合格")
    res = BS.run([_row()], StrictLog([_ai()]), WS, Ctx(), apply=False)
    assert res[0]["结果"] == "拒收" and "写入校验不过" in res[0]["原因"]


class UnlandedCtx(Ctx):
    """册还没首发入库：书文里没有这格；按身份账＋现行包对 u。"""
    ok = True

    def cur(self, vol, u):
        return None

    def vol_unlanded(self, vol):
        return True

    def unlanded_ok(self, vol, key, u):
        return self.ok


def test_unlanded_volume_writes_basis_only_by_identity_ledger():
    r, why, oid, plan = one(_row(), [_ai()], UnlandedCtx())
    assert r == "写" and plan["payload"]["basis_class"] == "整理本同字" and plan["payload"]["shape"] == "高"
    c = UnlandedCtx(); c.ok = False
    r, why, *_ = one(_row(), [_ai()], c)
    assert r == "跳过" and "身份账" in why


def test_unlanded_volume_never_landed_only_measure():
    """未首发册没有「已落的字」：同义异体的机器测量（户/戸 类，不在清单）不收。"""
    ev = _ai(shape="户")
    row = {**_row(cls="机器测量", ai="户", expl="分类器测得", src="cv 核数表"), "分类器版本": "v1", "概率": "0.99", "核数表": "t"}
    r, why, *_ = one(row, [ev], UnlandedCtx(ref="戸", mach="戸"))
    assert r == "跳过"


def test_no_u_old_event_reports_anchor_fill_hint():
    ev = _ai(u=U)
    ev = ev.model_copy(update={"target": ev.target.model_copy(update={"anchor": {}})})     # 老事件没有 u
    r, why, *_ = one(_row(), [ev], Ctx())
    assert r == "跳过" and "因没 u 跳过" in why and "anchor-fill --ai" in why


def test_tongjia_char_needs_wenyi_plus_machine(monkeypatch):
    import guji_manager.basis_supplement as B
    monkeypatch.setattr(B, "_tongjia_chars", lambda: frozenset("液掖"))
    monkeypatch.setattr(B, "_variant", lambda a, b: False)
    ev = _ai(shape="液")
    r, why, *_ = one(_row(ai="液"), [ev], Ctx(cur="液", ref="液", mach="液"))
    assert r == "跳过" and "通假" in why                                   # 整理本同字不够
    r2, _w, _o, plan2 = one(_row(ai="液", cls="机器首选同字", expl="机器首选", src="事件备注"), [ev], Ctx(cur="液", ref="液", mach="液"))
    assert r2 == "写" and plan2["payload"]["keep_only"] is True            # 已落＝AI字＝机器首选：只保留不新放
    assert one(_row(ai="液", cls="机器首选同字", expl="机器首选", src="事件备注"), [ev], Ctx(cur="掖", ref="液", mach="液"))[0] == "跳过"
    row = _row(cls="文意", ai="液", expl="上文「津液」下文「所生」", src="事件备注")
    assert one(row, [ev], Ctx(cur="液", ref="液", mach="液"))[0] == "写"       # 文意＋机器首选同字
    assert one(row, [ev], Ctx(cur="液", ref="液", mach="掖"))[0] == "跳过"      # 机器首选不是该字


def test_candidates_with_variant_or_tongjia_block_machine_same(monkeypatch):
    import guji_manager.basis_supplement as B
    monkeypatch.setattr(B, "_tongjia_chars", lambda: frozenset())
    monkeypatch.setattr(B, "_variant", lambda a, b: {a, b} == {"衞", "衛"})
    class C(Ctx):
        def pack_cands(self, *a):
            return ["衞", "衛", "衝"]
    ev = _ai(shape="衞")
    row = _row(cls="机器首选同字", ai="衞", expl="机器首选", src="事件备注")
    r, why, oid, plan = one(row, [ev], C(cur="衞", ref="衞", mach="衞"))
    assert r == "写" and plan["payload"]["keep_only"] is True           # 已落＝AI字＝机器首选：只保留不新放
    r, why, *_ = one(row, [ev], C(cur="衛", ref="衞", mach="衞"))        # 书文现字不是它：不收
    assert r == "跳过" and "候选前 4" in why


def test_keep_only_marks_landed_only_for_candidates_with_variant(monkeypatch):
    """候选前4含登记异体、机器首选＝AI字、书文已落：写，但标 landed_only＋keep_only（只保留不新放）；没落字（未首发）不标、不收。"""
    import guji_manager.basis_supplement as B
    monkeypatch.setattr(B, "_tongjia_chars", lambda: frozenset())
    monkeypatch.setattr(B, "_variant", lambda a, b: {a, b} == {"虚", "虛"})

    class C(Ctx):
        def pack_cands(self, *a):
            return ["虚", "虛"]
    ev = _ai(shape="虚")
    row = _row(cls="机器首选同字", ai="虚", expl="机器首选", src="事件备注")
    r, why, oid, plan = one(row, [ev], C(cur="虚", ref="虚", mach="虚"))
    assert r == "写" and plan["payload"]["landed_only"] is True and plan["payload"]["keep_only"] is True
    r, *_ = one(row, [ev], C(cur="虛", ref="虚", mach="虚"))              # 书文现字不是 AI 字：不收
    assert r == "跳过"


def test_keep_only_for_synonym_variant_same_as_machine(monkeypatch):
    import guji_manager.basis_supplement as B
    monkeypatch.setattr(B, "_tongjia_chars", lambda: frozenset())
    monkeypatch.setattr(B, "_variant", lambda a, b: {a, b} == {"數", "数"})
    ev = _ai(shape="數")
    row = _row(cls="机器首选同字", ai="數", expl="机器首选", src="事件备注")
    r, why, oid, plan = one(row, [ev], Ctx(cur="數", ref="数", mach="數"))
    assert r == "写" and plan["payload"]["keep_only"] is True
    assert one(row, [ev], Ctx(cur="数", ref="數", mach="數"))[0] == "跳过"


def test_chinese_batch_name_gets_ascii_id_and_roundtrips(tmp_path):
    """SJ 12-25：老批名带汉字（SJ-L4-文意r1~u 等），补写件 id 必须是 ASCII（决定接口 ID_RE），批名／supplement_of 仍指老批；写入、读回、撤批连带都管用。"""
    import re
    ID_RE = re.compile(r"^[A-Za-z0-9_.:~-]{1,80}$")
    old = _ai(batch="SJ-L4-文意r1~u")
    log = EventLog(tmp_path)
    log.append([old])
    res = BS.run([_row()], log, WS, Ctx(), apply=True)
    assert res[0]["结果"] == "写", res
    new = [e for e in EventLog(tmp_path).iter_all() if e.batch.endswith("~basis")]
    assert len(new) == 1 and ID_RE.match(new[0].id) and new[0].batch == "SJ-L4-文意r1~u~basis"
    assert new[0].payload["supplement_of"] == old.id
    # 同一格重跑：id 不变（幂等）
    assert new[0].id.startswith(BS.safe_event_id("SJ-L4-文意r1~u~basis", 1) + "-") and ID_RE.match(new[0].id)    # id 末尾带内容指纹（防撞号，MJ 12-25）
    # 撤批连带：按 supplement_of 认，不靠 id
    from guji_manager.datastore import ruling_void as RV
    r_old = (0, 0, {"id": old.id, "batch": old.batch, "payload": {}})
    r_new = (0, 0, {"id": new[0].id, "batch": new[0].batch, "payload": {"supplement_of": old.id}})
    assert RV._linked_supplements([r_old, r_new], [r_old]) == [r_new]


def test_safe_event_id_keeps_valid_ids_and_shortens_long_ones():
    assert BS.safe_event_id("MJ-ai-1210-v2-jz~basis", 7) == "evt_MJ-ai-1210-v2-jz~basis_000007"      # 合规的不变，已写的 id 不动
    long = BS.safe_event_id("x" * 90 + "~basis", 1)
    assert len(long) <= 80 and long.startswith("evt_h")


def test_old_event_book_field_is_ws_id_vol_taken_from_key():
    """WYG 12-25：汉书老批 book 字段写成书 ID，按册找不到；改从格键首段取册，仍核 u／AI 字；补写件写正确册号并注明。"""
    ev = _ai()
    ev = ev.model_copy(update={"target": ev.target.model_copy(update={"book": WS})})       # key 仍是「02:5:3:7」
    c = Ctx(); c.ws = WS
    r, why, oid, plan = BS.check_row(_row(), [ev], c, "now")
    assert r == "写" and plan["book"] == "2" and "册号按格键" in plan["payload"]["vol_from"]
    # 键首段取不出册（3 段）→ 单列不写，不猜
    ev2 = ev.model_copy(update={"target": ev.target.model_copy(update={"key": "5:3:7"})})
    assert BS.check_row(_row(), [ev2], c, "now")[0] == "跳过"
    # u 对不上仍不写
    assert BS.check_row(_row(u=999), [ev], c, "now")[0] == "跳过"


def test_run_writes_fixed_book_on_new_event(tmp_path):
    ev = _ai()
    ev = ev.model_copy(update={"target": ev.target.model_copy(update={"book": WS})})
    log = EventLog(tmp_path)
    log.append([ev])
    c = Ctx(); c.ws = WS
    res = BS.run([_row()], log, WS, c, apply=True)
    assert res[0]["结果"] == "写", res
    new = [e for e in EventLog(tmp_path).iter_all() if e.batch.endswith("~basis")]
    assert new[0].target.book == "2" and new[0].payload["supplement_of"] == ev.id


def test_run_refuses_when_tongjia_table_unreadable(monkeypatch):
    """装包缺 non_variant_pairs.json：通假那一条没法核，命令一律不写（不当空表放过）。"""
    import guji_manager.basis_supplement as B
    monkeypatch.setattr(B, "_tongjia_chars", lambda: frozenset())
    with pytest.raises(SystemExit):
        B.run([_row()], FakeLog([_ai()]), WS, Ctx(), apply=False)


def test_exemplar_is_self_helper():
    from guji_manager import ai_hold as H
    assert H.exemplar_is_self("v2:02:5:1:3", "2:5:1:3")
    assert not H.exemplar_is_self("v2:02:5:2:14", "2:5:2:20")
    assert H.exemplar_is_self("v2:02:5:1:3a", "2:5:1:3b")


def _old_nolevel(vol, ws_key, book="", u=U, shape="高"):
    """11-27 老事件：actor=model、payload 没有 level，book 可能为空。"""
    p = {"v": "confirm", "shape": shape, "u": u}
    return make_event("SJ-ai-release-1127b", 1, "confirm", EventTarget(step="feedback", unit="cell", key=ws_key, book=book, anchor={"u": u, "v": 1}), p, actor="model", ts="2026-11-27T00:00:00Z")


class CentralCtx(Ctx):
    def __init__(self, ids, **k):
        super().__init__(**k)
        self.ids = ids

    def central_ai_ids(self, vol):
        return self.ids


@pytest.mark.parametrize("vol,key", [("17", "17:91:8:1"), ("31", "31:5:3:7")])
def test_old_event_without_level_uses_central_level(vol, key):
    """本地认不出 AI 级的老事件：中心库同格 level=ai 就当 AI 级；book 为空时补写件写清单行的册号（两本书回放）。"""
    old = _old_nolevel(vol, key)
    row = _row(vol=vol)
    r, why, oid, plan = BS.check_row(row, [old], CentralCtx({old.id}), "now")
    assert r == "写", why
    assert plan["payload"]["level"] == "ai" and plan["book"] == vol


def test_old_event_without_level_refused_when_central_has_none():
    old = _old_nolevel("17", "17:91:8:1")
    for ids in (set(), None):
        r, why, *_ = BS.check_row(_row(vol="17"), [old], CentralCtx(ids), "now")
        assert r == "跳过" and "对不上" in why


def test_old_event_without_level_actor_user_never_ai():
    """actor=user 的无级别老事件按人裁看：即使中心库同格有 level=ai 的行，也不当 AI 补依据。"""
    old = _old_nolevel("17", "17:91:8:1")
    old.actor = "user"
    r, why, *_ = BS.check_row(_row(vol="17"), [old], CentralCtx({old.id}), "now")
    assert r == "跳过"


def test_old_event_without_level_book_not_guessed():
    """book 为空而格键首段与清单行册号对不上：不补册号、不放。"""
    old = _old_nolevel("17", "18:91:8:1")
    r, why, *_ = BS.check_row(_row(vol="17"), [old], CentralCtx({old.id}), "now")
    assert r == "跳过"


def _nokey(vol, u=U, shape="高"):
    """~u 批老事件：按 u 写的，target.key 为空。"""
    p = {"v": "confirm", "shape": shape, "level": "ai", "by": "x", "channel": "llm", "u": u}
    return make_event("r59-ctx2~u", 1, "confirm", EventTarget(step="feedback", unit="cell", key="", book=vol, anchor={"u": u, "v": 1}), p, actor="model", ts="2026-12-24T00:00:00Z")


@pytest.mark.parametrize("vol", ["01", "17"])
def test_old_u_batch_without_key_gets_current_addr_from_ledger(vol):
    """两本书回放：老事件 target.key 为空→按 u 取现行格号填上（带册前缀）；写出的事件过 key 非空检查。"""
    old = _nokey(vol)
    r, why, oid, plan = BS.check_row(_row(vol=vol), [old], Ctx(), "now")
    assert r == "写", why
    assert plan["key"] == f"{vol}:5:3:7"
    ev = make_event("r59-ctx2~u~basis", 1, "confirm", old.target.model_copy(update=BS._target_update_for_key(plan["key"])), plan["payload"], actor="model", ts="now")
    assert ev.target.key and BS._write_check(FakeLog([]), ev) is None


def test_old_u_batch_without_key_and_no_current_addr_is_refused():
    r, why, *_ = BS.check_row(_row(), [_nokey("02")], type("C", (Ctx,), {"cur": lambda s, v, u: ("", "高"), "vol_unlanded": lambda s, v: False})(), "now")
    assert r in ("拒收", "跳过")


def test_write_check_rejects_empty_key():
    old = _nokey("02")
    ev = make_event("r59-ctx2~u~basis", 1, "confirm", old.target, {"v": "confirm", "shape": "高", "level": "ai", "by": "x", "channel": "llm", "u": U}, actor="model", ts="2026-12-25T00:00:00Z")
    assert "key 为空" in (BS._write_check(FakeLog([]), ev) or "")


def test_ref_same_payload_passes_ai_basis_gate_with_pair_kind():
    """补写件的 pair_kind 与闸复算一致（候选并进载荷 cand，两边同一份）。"""
    from guji_manager import ai_basis as AB
    class WithScores(Ctx):
        def pack_cand_scores(self, vol, key, u):          # 闸现在一律要 cand_scores（GM3 12-28）：取得到包分数才写
            return {c: 0.5 for c in (self.pack_cands(vol, key, u) or "")}
    r, _, _, plan = one(_row(), [_ai()], WithScores())
    assert r == "写"
    pl = plan["payload"]
    assert pl["pair_kind"] in AB.PAIR_KINDS and pl["basis"] == "ref_same"
    assert AB.basis_problem({**pl, "level": "ai", "v": "confirm"}) is None


def test_ref_same_without_any_candidates_is_skipped_not_default_no_variant():
    class NoCand(Ctx):
        def pack_cands(self, *a):
            return None
    r, why, _, plan = one(_row(), [_ai()], NoCand())
    assert r == "跳过" and "候选取不到" in why


def test_ref_same_writes_cand_scores_including_decided_char():
    r, _, _, plan = one(_row(), [_ai()], Ctx())
    assert r == "写" and plan["payload"]["cand_scores"]["高"] == 0.97


def test_ref_same_without_pack_scores_is_skipped():
    r, why, _, plan = one(_row(), [_ai()], Ctx(nosc=True))
    assert r == "跳过" and "cand_scores" in why


def test_already_supplemented_ref_same_without_cand_scores_is_supplemented_again():
    old = _ai(basis_class="整理本同字", supplement_of="evt_root", ref="高", cand="高")
    r, _, oid, plan = one(_row(), [old], Ctx())
    assert r == "写" and plan["payload"]["supplement_of"] == "evt_root" and plan["payload"]["cand_scores"]
    done = _ai(basis_class="整理本同字", supplement_of="evt_root", ref="高", cand="高", cand_scores={"高": 0.97})
    r, why, _, _ = one(_row(), [done], Ctx())
    assert r == "跳过" and "已补过" in why


# ---- 文意事件只补 cand_scores（GM4 12-28 令，0.8.205）----
def _wenyi_done(**pl):
    base = dict(basis_class="文意", basis="wenyi", basis_note="上下文「甲乙高丙」", supplement_of="evt_orig", ref="高", machine="高", cand="高液掖", prov={"x": 1})
    return _ai(**{**base, **pl})


def test_wenyi_scores_only_adds_nothing_but_scores():
    old = _wenyi_done()
    r, why, oid, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [old], Ctx())
    assert r == "写" and plan["payload"]["scores_only"] is True
    new, was = plan["payload"], old.payload
    assert "cand_scores" in new and "高" in new["cand_scores"]
    changed = {k for k in set(new) | set(was) if new.get(k) != was.get(k)}
    assert changed <= {"cand_scores", "scores_only", "source", "note", "ts", "by", "channel", "prov_ts"} | {k for k in changed if k in ("by", "channel", "level", "source")}, changed
    for k in ("shape", "level", "basis", "basis_class", "basis_note", "ref", "machine", "cand", "supplement_of", "prov"):
        assert new.get(k) == was.get(k), k          # 不动字、级别、依据类别、引文、整理本字、机器首选、候选


def test_wenyi_scores_only_skips_when_pack_scores_missing_or_already_have():
    r, why, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_wenyi_done()], Ctx(nosc=True))
    assert r == "跳过" and plan is None and "候选分数" in why
    r, why, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_wenyi_done(cand_scores={"高": 0.97, "液": 0.5, "掖": 0.5})], Ctx())
    assert r == "跳过" and "已补过" in why
    r, why, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_ai(basis_class="文意", ref="高", machine="高")], Ctx())
    assert plan is None or "scores_only" not in plan["payload"]      # 没补过依据的文意事件走原路径，不是只补分数


def test_wenyi_scores_only_does_not_touch_human_ruling():
    r, why, _, plan = one(_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), [_wenyi_done(), _human("髙")], Ctx())
    assert r == "跳过" and plan is None


def test_later_event_with_other_char_blocks_supplement():
    """补记是现在时间的新事件：同格有更晚、字不同的裁定事件时不补（否则把字翻回旧字）。两条路（只补分数／整理本同字）都要挡。"""
    later = _ai(shape="液", seq=9, level="ai")
    later = later.model_copy(update={"ts": "2026-12-27T00:00:00Z"})
    for row, old in ((_row(cls="文意", expl="上下文「甲乙高丙」", ai="高"), _wenyi_done()), (_row(), _ai())):
        r, why, _, plan = one(row, [old, later], Ctx())
        assert r == "跳过" and plan is None and "更晚" in why
    same = _ai(shape="高", seq=9).model_copy(update={"ts": "2026-12-27T00:00:00Z"})      # 更晚但同字：不挡
    r, why, _, plan = one(_row(), [_ai(), same], Ctx())
    assert "更晚" not in why


def test_later_event_without_shape_blocks_supplement():
    nos = _ai(shape="", seq=9).model_copy(update={"ts": "2026-12-27T00:00:00Z"})
    r, why, _, plan = one(_row(), [_ai(), nos], Ctx())
    assert r == "跳过" and plan is None and "更晚" in why
