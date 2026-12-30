"""形近字组定稿口径放行闸（near_group_rule）。"""
import json
from types import SimpleNamespace

from guji_manager import ai_basis as A
from guji_manager import near_group_rule as N
from guji_manager.release_write_guard import check_event

ROW = {"group": frozenset("爪瓜"), "rule": "follow_ref", "ver": "v1", "src": "GUJI-907 评论 99999", "since": "2027-01-01T00:00:00Z"}
WS = "988g89tszv"


def _p(**k):
    return {"v": "confirm", "level": "ai", "shape": "瓜", "basis": "near_group_rule", "basis_class": "用户定口径", "basis_note": "定稿 v1：GUJI-907 评论 99999",
            "ws": WS, "group": "爪瓜", "rule_ver": "v1", "ref": "瓜", "machine": "爪", "cur": "", "card_id": "pi_abc123", **k}


def _doc(**k):
    return {"pending_reason": "group_abstain", "why": ["group_flow_abstain"], "lib_top": [{"c": "爪", "s": 0.99}], "refc": "瓜", **k}


def _db(monkeypatch, *versions, answers=(), rows=(ROW,)):
    """假中心库：待审表给 versions，作答表给 answers。"""
    versions = versions or ({},)
    raw = [{"id": "pi_abc123", "at": "2027-01-02T03:04:05Z", "state": "open", "cell": "1:1", "u": 7, **v, "doc": v.get("doc", _doc())} for v in versions]

    def query(sql):
        if sql.startswith("SELECT src_path"):
            return [["feedback/lists/pending/x/1.items.jsonl", "pi_abc123", "1"]]
        if sql.startswith("SELECT raw FROM pending_items"):
            return [[json.dumps(r, ensure_ascii=False)] for r in raw]
        return [list(a) for a in answers]
    monkeypatch.setattr(N, "_query", query)
    monkeypatch.setattr(N, "rows", lambda: list(rows))


def _check(p, actor="model", key="1:1:1", u=7, **kw):
    e = SimpleNamespace(payload=p, actor=actor, target=SimpleNamespace(key=key, anchor={"u": u}), book="1")
    e.target.book = "1"
    return check_event(e, norm=None, **kw)


def test_empty_table_releases_nothing():
    assert N.rows() == []                                   # 仓里的登记表现在是空的
    assert "不在定稿口径登记表里" in _check(_p())


def test_passes_and_payload_checks(monkeypatch):
    _db(monkeypatch)
    assert _check(_p()) is None
    assert _check(_p(cur="□")) is None and _check(_p(cur="瓜", hold_flag="variant_tie")) is None
    assert "actor" in _check(_p(), actor="user")
    for bad, why in (({"ws": "songshu-x"}, "只限三史"), ({"rule_ver": "v2"}, "不在定稿口径"), ({"group": "日曰"}, "不在定稿口径"),
                     ({"shape": "刑", "ref": "刑"}, "不在定稿组"), ({"machine": "刑"}, "分歧出了组"), ({"ref": "爪"}, "整理本字"),
                     ({"hold_flag": "seal"}, "不在定稿口径放开"), ({"hold_flag": "cell_foreign"}, "不在定稿口径放开"),
                     ({"hold_flag": "vision_flag"}, "不在定稿口径放开"), ({"hold_flag": "iron_near_pair"}, "不在定稿口径放开"),
                     ({"cur": "刑"}, "不盖"), ({"basis_class": "整理本同字"}, "出处"), ({"basis_note": "GUJI-907"}, "出处"),
                     ({"card_id": "pi_ffff"}, "没有这张卡"), ({"card_id": ""}, "没有这张卡")):
        assert why in (_check(_p(**bad)) or ""), bad
    p = _p()
    del p["cur"]
    assert "现字" in _check(p)


def test_card_reason_and_marks_whitelist(monkeypatch):
    for bad in (dict(pending_reason="occluded_no_ref"), dict(pending_reason="seg_defect"), dict(pending_reason="human_skip"), dict(pending_reason=None),
                dict(pending_reason_also=["seg_defect"]), dict(why=["seg_defect"]), dict(why=["ref_lib_variant"]),
                dict(evidence={"iron_near_pair": True}), dict(ref_suspect=True), dict(occ={"k": 1}), dict(needs_human=True)):
        _db(monkeypatch, {"doc": _doc(**bad)})
        assert "留人审" in (_check(_p()) or ""), bad
    _db(monkeypatch, {"doc": _doc(pending_reason="variant_tie", why=["none"])})
    assert _check(_p()) is None


def test_card_time_state_and_identity(monkeypatch):
    _db(monkeypatch, {"at": "2026-12-28T00:00:00Z"})
    assert "旧卡" in _check(_p())
    _db(monkeypatch, {"at": "2026-12-28T00:00:00Z"}, {"at": "2027-01-03T00:00:00Z"})      # 旧卡重开不算新卡
    assert "旧卡" in _check(_p())
    assert "旧卡" in _check(_p(card_at="2027-01-05T00:00:00Z"))                             # 事件自报的时间不认
    _db(monkeypatch, {"state": "resolved"})
    assert "不是开着的" in _check(_p())
    _db(monkeypatch, {"cell": "2:2"})
    assert "对不上" in _check(_p())
    _db(monkeypatch, {"doc": _doc(refc="爪")})
    assert "不一致" in _check(_p())
    _db(monkeypatch)
    assert "串格" in N.problem(_p(), actor="model", key="1:1:1", u=7, u_of=lambda k: 8)


def test_human_answer_blocks(monkeypatch):
    _db(monkeypatch, answers=[(7, "confirm", "human", "爪", "2027-01-03T00:00:00Z", "someone", 1)])
    assert "已有人裁" in _check(_p())


def test_skip_and_char_answers_block(monkeypatch):
    """CV0 #257：人级 skip（跳过）、char（直接判字）不在 ANSWER_KINDS 里，也算已有人裁；reader 级、非本人的不算。"""
    _db(monkeypatch)
    base = N._query

    def q(row):
        return lambda sql: [list(row)] if "kind IN ('skip','char')" in sql else base(sql)
    for kind in ("skip", "char"):
        monkeypatch.setattr(N, "_query", q((7, kind, "human", "爪", "2027-01-03T00:00:00Z", "someone", 1)))
        assert "已有人裁" in _check(_p()), kind
    monkeypatch.setattr(N, "_query", q((7, "skip", "reader", "", "2027-01-03T00:00:00Z", "someone", 1)))
    assert _check(_p()) is None


def test_read_failure_refuses(monkeypatch):
    _db(monkeypatch)

    def boom(sql):
        raise OSError("down")
    monkeypatch.setattr(N, "_query", boom)
    assert "不放" in _check(_p())


def test_variant_and_carved_pairs_blocked(monkeypatch):
    row = {**ROW, "group": frozenset("候𠋫")}
    _db(monkeypatch, {"doc": _doc(lib_top=[{"c": "𠋫"}], refc="候")}, rows=(row,))
    assert "异体写法" in _check(_p(group="候𠋫", shape="候", ref="候", machine="𠋫"))
    import guji_manager.collect as C
    _db(monkeypatch)
    monkeypatch.setattr(C, "carve_pairs_env", lambda **k: {"瓜": {"爪"}})
    assert "刻形" in _check(_p())


def test_rule_unknown(monkeypatch):
    _db(monkeypatch, rows=({**ROW, "rule": "classifier"},))
    assert "还不认得" in _check(_p())


def test_other_paths_still_refuse_variant_tie():
    assert "variant_tie" in _check(_p(basis="ref_same", pair_kind="同义异体", pending_reason="variant_tie", cand="瓜爪"))


def test_registered_in_basis_table():
    assert A.basis_problem(_p()) is None
