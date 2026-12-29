"""待审条目对账（review/settle_sync.py）：按 (书, 册, u) 配、复审格晚于复审开出才关、不碰非 open 条目。"""
from guji_manager import waive as _waive
import json
import pytest

from guji_manager.review import pending_items as P
from guji_manager.review import settle_sync as S

S_real_gate = S._pack_gate_why      # 模块导入时的真函数；autouse 夹具会把 S._pack_gate_why 换成放行
S_real_basis = S._hold_no_basis     # 同上：关卡依据这道也默认放行，专测它的用例改回

import pytest as _pytest_gate


@_pytest_gate.fixture(autouse=True)
def _close_rule_live(monkeypatch):
    """硬闸（CLOSE_RULE_LIVE）本身另有测试；这个文件测的是真关逻辑，先放开。"""
    from guji_manager.review import settle_sync as _S
    monkeypatch.setattr(_S, "CLOSE_RULE_LIVE", True)




@pytest.fixture(autouse=True)
def _pack_gate_open(monkeypatch, tmp_path):
    """对账现在要先核书文跟没跟上 main 包（text_pack_gate）：这些测试关心别的，默认放行；专测它的用例自己改回。"""
    from guji_manager.review import settle_sync as _S
    monkeypatch.setattr(_S, "_pack_gate_why", lambda *a, **k: None)
    monkeypatch.setattr(_S, "_hold_no_basis", lambda todo, *a, **k: todo)

def _it(i, u, cell, vol="046", state="open", recheck=False, at="2026-11-20T00:00:00Z"):
    return {"id": i, "u": u, "cell": cell, "state": state, "at": at, "_vol": vol, "src": "pipeline", "doc": {"recheck": True} if recheck else {}}


def _ev(i, u, key, ts="2026-11-27T10:00:00Z"):
    return {"id": i, "u": u, "key": key, "ts": ts}


def test_norm_vol_and_key_is_cell():
    assert S.norm_vol("vol046") == "46" and S.norm_vol("046") == "46" and S.norm_vol("01") == "1"
    assert S.key_is_cell("01:11:6:10", "001", "11:6:10")
    assert S.key_is_cell("vol46:2:4:10", "046", "2:4:10")
    assert not S.key_is_cell("01:11:6:10", "002", "11:6:10")         # 别的册同号 u／同格号
    assert not S.key_is_cell("01:11:6:10", "001", "11:6:1")          # 后缀要在冒号处对齐
    assert not S.key_is_cell(None, "001", "1:1:1")


def test_plan_matches_book_vol_u_not_u_alone():
    # u=26933 在 26 册和 38 册都有；只有 26 册有裁定
    items = [_it("a", 26933, "146:8:8", vol="026"), _it("b", 26933, "146:8:8", vol="038")]
    out = S.plan(items, [_ev("e1", 26933, "26:146:8:8")])
    assert [o["item"]["id"] for o in out] == ["a"] and out[0]["event"]["id"] == "e1"


def test_plan_takes_latest_event_and_skips_non_open():
    items = [_it("a", 1, "1:1:1"), _it("b", 2, "1:1:2", state="withdrawn"), _it("c", 3, "1:1:3", state="resolved"),
             _it("d", None, "1:1:4")]
    evs = [_ev("old", 1, "46:1:1:1", "2026-11-01T00:00:00Z"), _ev("new", 1, "46:1:1:1", "2026-11-02T00:00:00Z"),
           _ev("x", 2, "46:1:1:2"), _ev("y", 3, "46:1:1:3")]
    out = S.plan(items, evs)
    assert [(o["item"]["id"], o["event"]["id"]) for o in out] == [("a", "new")]


def test_recheck_needs_ruling_later_than_recheck_opened():
    it = _it("r", 9, "5:1:1", recheck=True, at="2026-11-25T00:00:00Z")
    assert S.plan([it], [_ev("early", 9, "46:5:1:1", "2026-11-20T00:00:00Z")]) == []        # 裁定在复审之前：留着
    assert S.plan([it], [_ev("same", 9, "46:5:1:1", "2026-11-25T00:00:00Z")]) == []         # 同刻不算晚于
    out = S.plan([it], [_ev("late", 9, "46:5:1:1", "2026-11-26T00:00:00Z")])
    assert out[0]["recheck"] and out[0]["event"]["id"] == "late"


def test_recheck_since_uses_start_of_latest_open_recheck_run():
    h = [{"state": "open", "doc": {}, "at": "t1"},
         {"state": "open", "doc": {"recheck": True}, "at": "t2"},
         {"state": "open", "doc": {"recheck": True}, "at": "t3"}]       # 改字段不重置
    assert S.recheck_since(h) == "t2"
    h += [{"state": "resolved", "doc": {"recheck": True}, "at": "t4"}, {"state": "open", "doc": {"recheck": True}, "at": "t5"}]
    assert S.recheck_since(h) == "t5"                                      # 裁完又被重开：从重开起算
    assert S.recheck_since([{"state": "closed", "doc": {"recheck": True}, "at": "t"}]) is None


class _Conn:
    """把 load_events 的查询结果伪造成库里读出的行。"""
    def __init__(self, rows, retracts=()):
        self.rows = rows
        self.retracts = list(retracts)
        self._cur = rows

    def execute(self, sql, params):
        self._cur = self.retracts if "retract" in sql else self.rows       # 撤回行另一条查询（SJ 12-25）
        return self

    def fetchall(self):
        return self._cur


def test_load_events_applies_manager_levels():
    rows = [("e_ok", 1, "2026-11-27T00:00:00Z", "confirm", "user", "H-x", "human", "46:1:1:1", "cell", "confirm", None, "human"),
            ("e_vis", 2, "2026-11-27T00:00:00Z", "confirm", "user", "H-x", "human", "46:1:1:2", "cell", "confirm", "vision", "human"),
            ("e_mach", 3, "2026-11-27T00:00:00Z", "confirm", "align", "H-x", "machine", "46:1:1:3", "cell", "confirm", None, "machine"),
            ("e_ai", 4, "2026-11-27T00:00:00Z", "confirm", "model", "SJ-ai~x", "ai", "46:1:1:4", "cell", "confirm", None, "ai"),
            # AI 判字、真人点按钮确认（actor=user、没写 level）：算 human
            ("e_click", 5, "2026-11-27T00:00:00Z", "confirm", "user", "SJ-settle-1127-ai2", "human", "46:1:1:5", "cell", "confirm", None, "human")]
    got = {e["id"] for e in S.load_events(_Conn(rows), "ws", [1, 2, 3, 4, 5])}
    assert got == {"e_ok", "e_ai", "e_click"}


def test_sync_workspace_apply_resolves_and_records_event(tmp_path):
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    a = s.add("1:1:1", {}, by="t", src="pipeline", u=7)
    s.add("1:1:2", {}, by="t", src="pipeline")
    s.save()
    conn = _Conn([("evt1", 7, "2026-11-27T00:00:00Z", "confirm", "user", "H-y", "human", "46:1:1:1", "cell", "confirm", None, "human")])
    dry = S.sync_workspace(conn, "ws", tmp_path, apply=False)
    assert dry["resolved"] == 1 and dry["open"] == 2
    assert P.ItemStore.open(tmp_path, "tbk0000000", "046").counts()["open"] == 2          # 只算不写
    res = S.sync_workspace(conn, "ws", tmp_path, apply=True)
    assert res["resolved"] == 1 and res["rows"][0]["event"] == "evt1"
    s2 = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    r = s2.items[a["id"]]
    assert r["state"] == "resolved" and r["event"] == "evt1" and r["by"] == S.BY and r["doc"]["review"] == "human"
    assert S.sync_workspace(conn, "ws", tmp_path, apply=True)["resolved"] == 0    # 幂等


def test_sync_workspace_skips_non_book_id_dirs(tmp_path):
    """12-15：pending/siku-zongmu/（工作区 id 目录，旧 bug 遗留）不能让整个工作区对账停摆。"""
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    s.add("1:1:1", {}, by="t", src="script:x", u=7)
    s.save()
    bad = tmp_path / "feedback" / "lists" / "pending" / "siku-zongmu"
    bad.mkdir(parents=True)
    (bad / "01.items.jsonl").write_text("{}\n", encoding="utf-8")
    res = S.sync_workspace(_Conn([]), "ws", tmp_path, apply=False)
    assert res["files"] == 1 and res["skipped_dirs"] == ["siku-zongmu"] and res["open"] == 1


def test_key_is_cell_honours_book_aliases():
    # 北行改册号 bxgb→1（11-28）：9 月人裁格键带旧册段
    assert not S.key_is_cell("bxgb:16:16:3", "1", "16:16:3")
    assert S.key_is_cell("bxgb:16:16:3", "1", "16:16:3", {"bxgb": "1"})
    assert S.key_is_cell("vol01:2:1:1", "01", "2:1:1", {"vol01": "01"})
    assert not S.key_is_cell("bxgb:16:16:3", "2", "16:16:3", {"bxgb": "1"})       # 旧名换成别册不算
    items = [_it("a", 5, "16:16:3", vol="1")]
    assert S.plan(items, [_ev("e", 5, "bxgb:16:16:3")]) == []
    assert [o["item"]["id"] for o in S.plan(items, [_ev("e", 5, "bxgb:16:16:3")], aliases={"bxgb": "1"})] == ["a"]


def test_sync_workspace_reads_aliases_from_books_yaml(tmp_path):
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "1.yaml").write_text("aliases: [bxgb]\n", encoding="utf-8")
    (tmp_path / "feedback").mkdir()
    assert S.alias_map_for(tmp_path) == {"bxgb": "1"}
    s = P.ItemStore.open(tmp_path, "tbk0000000", "1")
    s.add("16:16:3", {}, by="t", src="pipeline", u=4504)
    s.save()
    conn = _Conn([("evt9", 4504, "2026-09-20T00:00:00Z", "confirm", "user", "H-y", "human", "bxgb:16:16:3", "cell", "confirm", None, "human")])
    assert S.sync_workspace(conn, "ws", tmp_path, apply=False)["resolved"] == 1


def test_recheck_old_vote_replayed_later_does_not_close():
    """旧票事后补落：事件 ts（写入）晚于复审重挂，但原始点票时间早于重挂 → 不关（史記 38 u26833，GM4 12-22）。"""
    it = _it("r", 9, "5:1:1", recheck=True, at="2026-12-22T11:20:00Z")
    old = {**_ev("replay", 9, "46:5:1:1", "2026-12-22T12:20:43Z"), "voted_ts": "2026-12-05T01:41:22Z"}
    assert S.plan([it], [old]) == []
    new = {**_ev("fresh", 9, "46:5:1:1", "2026-12-22T12:20:43Z"), "voted_ts": "2026-12-22T12:00:00Z"}
    assert S.plan([it], [new])[0]["event"]["id"] == "fresh"


def test_stamp_voted_uses_latest_ballot_not_after_event():
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE text_decision (ws, u, level, extra)")
    ms = lambda iso: int(__import__("datetime").datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)   # noqa: E731
    for iso in ("2026-12-05T01:41:22Z", "2026-12-23T00:00:00Z"):
        c.execute("INSERT INTO text_decision VALUES ('w',9,'reader',?)", (json.dumps({"_vote": {"voter": "K", "ts": ms(iso), "vol": "038"}}),))
    evs = [{"id": "e", "u": 9, "key": "38:5:1:1", "ts": "2026-12-22T12:20:43Z", "voter": "K"},
           {"id": "f", "u": 9, "key": "38:5:1:1", "ts": "2026-12-22T12:20:43Z", "voter": "Z"}]
    S._stamp_voted(c, "w", evs)
    assert evs[0]["voted_ts"] == "2026-12-05T01:41:22Z" and "voted_ts" not in evs[1]


def test_recheck_kept_open_when_original_ballot_not_found_and_counted():
    it = _it("r", 9, "5:1:1", recheck=True, at="2026-12-22T11:20:00Z")
    st = {}
    ev = {**_ev("web", 9, "046:5:1:1", "2026-12-22T12:20:43Z"), "voter": "K"}          # 有投票人、没找到原始读者票：不能证明是新票
    assert S.plan([it], [ev], stats=st) == [] and st["no_ballot_kept"] == 1
    assert S.plan([_it("r2", 9, "5:1:1", recheck=False)], [ev])                          # 非复审单照关


def test_stamp_voted_ignores_volume_spelling_038_vs_38():
    """配票按 (u, 投票人)，册号写法（读者票 038／落字行 38）不参与比较；key 里的册段只在 key_is_cell 里归一。"""
    assert S.key_is_cell("38:113:6:8", "038", "113:6:8") and S.key_is_cell("038:113:6:8", "38", "113:6:8")


def test_stamp_voted_same_u_different_volume_not_matched():
    """同 u 不同册（汉书 01 与 25 册都有 u11927）：别册的票不能配上；038 对 38 要配上。"""
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE text_decision (ws, u, level, extra)")
    c.execute("INSERT INTO text_decision VALUES ('w',9,'reader',?)", (json.dumps({"_vote": {"voter": "K", "ts": 1796434882787, "vol": "025"}}),))
    c.execute("INSERT INTO text_decision VALUES ('w',9,'reader',?)", (json.dumps({"_vote": {"voter": "K", "ts": 1796434882787, "vol": "038"}}),))
    evs = [{"id": "a", "u": 9, "key": "01:1:1:1", "ts": "2026-12-22T12:00:00Z", "voter": "K"},     # 01 册没有这张票
           {"id": "b", "u": 9, "key": "vol38:1:1:1", "ts": "2026-12-22T12:00:00Z", "voter": "K"},  # 038 对 vol38
           {"id": "c", "u": 9, "key": "25:1:1:1", "ts": "2026-12-22T12:00:00Z", "voter": "K"}]
    S._stamp_voted(c, "w", evs)
    assert "voted_ts" not in evs[0] and "voted_ts" in evs[1] and "voted_ts" in evs[2]


def test_load_events_jiazhu_ai_paused_not_settle(monkeypatch, tmp_path):
    """夹注格（a/b）AI 放行暂停期间不算落定（WYG 12-22：后汉书 123 张被 AI 文意放行误关）；人裁／非夹注格照常；开关关了恢复。"""
    from guji_manager import ai_hold
    flag = tmp_path / "flag.txt"
    flag.write_text("on\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_J", flag)
    rows = [("ai_ab", 1, "t", "confirm", "model", "SJ-ai~x", "ai", "46:1:1:4a", "cell", "confirm", None, "ai"),
            ("ai_plain", 2, "t", "confirm", "model", "SJ-ai~x", "ai", "46:1:1:5", "cell", "confirm", None, "ai"),
            ("human_ab", 3, "t", "confirm", "user", "H-x", "human", "46:1:1:6b", "cell", "confirm", None, "human"),
            ("click_ab", 4, "t", "confirm", "user", "SJ-ai2", "human", "46:1:1:7a", "cell", "confirm", None, "human")]
    assert {e["id"] for e in S.load_events(_Conn(rows), "ws", [1, 2, 3, 4])} == {"ai_plain", "human_ab", "click_ab"}
    flag.write_text("off\n", encoding="utf-8")
    assert {e["id"] for e in S.load_events(_Conn(rows), "ws", [1, 2, 3, 4])} == {"ai_ab", "ai_plain", "human_ab", "click_ab"}


def test_jiazhu_switch_default_paused_and_shared(monkeypatch, tmp_path):
    from guji_manager import ai_hold
    monkeypatch.setattr(ai_hold, "_J", tmp_path / "none.txt")
    assert ai_hold.jiazhu_ai_paused() is True                       # 没文件＝暂停（同原先写死的行为）
    f = tmp_path / "j.txt"
    f.write_text("# x\n解除\n", encoding="utf-8")
    monkeypatch.setattr(ai_hold, "_J", f)
    assert ai_hold.jiazhu_ai_paused() is False
    assert ai_hold.is_jiazhu_key("1:2:3:4a") and not ai_hold.is_jiazhu_key("1:2:3:4")


# ---- 切坏／认不出／残坏票不结案（GM2 12-22 口径）----

def _evv(i, u, key, v, ts="2026-11-27T10:00:00Z"):
    return {"id": i, "u": u, "key": key, "ts": ts, "v": v}


def test_keep_open_when_text_still_has_char():
    items = [_it("a", 1, "13:8:2b", vol="004"), _it("b", 2, "14:6:23a", vol="004"), _it("c", 3, "15:6:2a", vol="004")]
    evs = [_evv("e1", 1, "4:13:8:2b", "seg_defect"), _evv("e2", 2, "4:14:6:23a", "unrec"), _evv("e3", 3, "4:15:6:2a", "damaged")]
    st = {}
    out = S.plan(items, evs, stats=st, text_of=lambda it: {"c": "天"})
    assert out == []
    assert (st["kept_seg_fix"], st["kept_unrec"], st["kept_damaged"]) == (1, 1, 1)
    assert {k: v[:2] for k, v in st["hold_set"].items()} == {"a": ("seg_defect", "待切分修·切坏票书文未改"), "b": ("unrec", "认不出·待识字补候选"), "c": ("damaged", "残坏·书文未改")}


def test_close_when_text_is_box_fig_lacuna_or_missing():
    for cell in ({"c": "□"}, {"c": "天", "fig": "x"}, {"c": "天", "lacuna": 1}, None):
        out = S.plan([_it("a", 1, "13:8:2b", vol="004")], [_evv("e1", 1, "4:13:8:2b", "seg_defect")], stats={}, text_of=lambda it, c=cell: c)
        assert [o["item"]["id"] for o in out] == ["a"]


def test_close_when_other_ruling_present_or_text_of_absent():
    it = [_it("a", 1, "13:8:2b", vol="004")]
    # 有 confirm：照常结案
    out = S.plan(it, [_evv("e1", 1, "4:13:8:2b", "seg_defect", ts="2026-11-01T00:00:00Z"), _evv("e2", 1, "4:13:8:2b", "confirm")], stats={}, text_of=lambda x: {"c": "天"})
    assert len(out) == 1 and out[0]["event"]["id"] == "e2"
    # 不传 text_of：看不出书文改没改，切坏／认不出／残坏票缺省不关（12-23）；GUJI_SETTLE_NOCHAR_CLOSE=1 退回旧行为
    st = {}
    assert S.plan(it, [_evv("e1", 1, "4:13:8:2b", "seg_defect")], stats=st) == [] and st["kept_nochar_no_text"] == 1


def test_book_text_reader(tmp_path):
    d = tmp_path / "Book" / "c" / "d" / "e" / "abcdefgcde" / "default"
    d.mkdir(parents=True)
    (d / "04.char.json").write_text(json.dumps({"pages": [{"page": 13, "columns": [{"cells": [{"a": "13:8:2b", "c": "天", "u": 1}, {"a": "13:8:3", "c": "□", "u": 2}]}]}]}), encoding="utf-8")
    rd = S.book_text_reader(tmp_path)
    assert S.is_plain_char(rd({"_text_id": "abcdefgcde", "_vol": "04", "cell": "13:8:2b"}))
    assert not S.is_plain_char(rd({"_text_id": "abcdefgcde", "_vol": "04", "cell": "13:8:3"}))
    assert rd({"_text_id": "abcdefgcde", "_vol": "05", "cell": "13:8:3"}) is None
    # 条目册号三位、书文文件名两位（宋書「022」对「22.char.json」）：照样读得到
    assert S.is_plain_char(rd({"_text_id": "abcdefgcde", "_vol": "004", "cell": "13:8:2b"}))


def test_hold_cleared_when_conditions_change():
    ev = [_evv("e1", 1, "4:13:8:2b", "seg_defect")]
    base = _it("a", 1, "13:8:2b", vol="004")
    held = dict(base, doc={S.HOLD_FIELD: "seg_defect", S.HOLD_FP: S._cands_fp({}), "note": "待切分修·切坏票书文未改"})
    plain = lambda it: {"c": "天"}
    # 条件不变：保持，且不重复清
    st = {}
    assert S.plan([held], ev, stats=st, text_of=plain) == [] and not st.get("hold_clear")
    # 书文已是 □：结案，同时清标记
    st = {}
    out = S.plan([held], ev, stats=st, text_of=lambda it: {"c": "□"})
    assert len(out) == 1 and st["hold_clear"] == {"a": "条件已变"}
    # 来了 confirm：结案，清标记
    st = {}
    assert len(S.plan([held], ev + [_evv("e2", 1, "4:13:8:2b", "confirm", ts="2026-11-28T00:00:00Z")], stats=st, text_of=plain)) == 1
    assert "a" in st["hold_clear"]
    # 挂了复审：标记清掉，走复审口径（裁定早于复审开出 → 复审单保持开着）
    rc = dict(held, doc=dict(held["doc"], recheck=True), at="2026-12-01T00:00:00Z")
    st = {}
    assert S.plan([rc], ev, stats=st, text_of=plain) == [] and st["hold_clear"] == {"a": "挂了复审"} and not st.get("hold_set")
    # 补了新候选：清标记，卡重新显示；同一套新候选下不再重挂
    # 切坏／残坏：候选变了也不放开（标记仍在、不摆给用户）
    for kind in ("seg_defect", "damaged"):
        h2 = dict(held, doc=dict(held["doc"], **{S.HOLD_FIELD: kind}, cands={"list": ["千"]}))
        st = {}
        assert S.plan([h2], [_evv("e1", 1, "4:13:8:2b", kind)], stats=st, text_of=plain) == []
        assert "a" in st["hold_set"] and not st.get("hold_clear")
    # 认不出：补了新候选才放开，之后同一套候选下不再重挂
    uev = [_evv("e1", 1, "4:13:8:2b", "unrec")]
    uheld = dict(held, doc={S.HOLD_FIELD: "unrec", S.HOLD_FP: S._cands_fp({}), "cands": {"list": ["千"]}})
    st = {}
    assert S.plan([uheld], uev, stats=st, text_of=plain) == []
    assert st["hold_clear"] == {"a": "候选已变"} and not st.get("hold_set") and st["hold_off"]["a"] == S._cands_fp(uheld["doc"])
    off = dict(base, doc={"cands": {"list": ["千"]}, S.HOLD_OFF: S._cands_fp({"cands": {"list": ["千"]}})})
    st = {}
    assert S.plan([off], uev, stats=st, text_of=plain) == [] and not st.get("hold_set")


# ---- 网站票 t（点选时刻）与同字歸並（同组 t 相同）----

def test_vote_time_prefers_t_and_tolerates_formats():
    from guji_manager.feedback.web_inbox import vote_time
    assert vote_time({"ts": 1000}) == 1000                                   # 旧票：ts
    assert vote_time({"ts": 1000, "t": 1797968323978}) == 1797968323978      # 毫秒
    assert vote_time({"ts": 1000, "t": 1797968323}) == 1797968323000         # 秒
    import datetime as _dt
    assert vote_time({"ts": 1000, "t": "2026-12-22T22:00:00Z"}) == int(_dt.datetime(2026, 12, 22, 22, tzinfo=_dt.timezone.utc).timestamp() * 1000)
    assert vote_time({"ts": 1000, "t": "x"}) == 1000                         # 读不出退回 ts
    assert vote_time({"ts": 5, "t": None}) == 5


def test_group_votes_same_t_all_kept_and_via_copied():
    from guji_manager import land_web as LW
    rows = [{"value": {"item": f"pi_{i}", "ver": 1, "ts": 1797968323978, "voter": "member:KP00ABC1", "char": "千", "choice": "char",
                       "via": "group", "u": 100 + i, "a": f"1:1:{i + 1}", "_vol": "04"}} for i in range(40)]
    out = LW.latest_votes(rows)
    assert len(out) == 40 and len({v["item"] for v in out}) == 40               # 同一时刻 40 张不同条目的票一张不丢
    ev = LW.event_rows(out, "H-web-x", "r", "2026-12-22T22:00:00Z")
    assert len(ev) == 40 and len({e["id"] for e in ev}) == 40
    assert all(e["payload"].get("via") == "group" for e in ev)
    # 同条目新旧两张：新的盖旧的（同组 t 相同不影响）
    two = [{"value": {"item": "pi_a", "ts": 1, "voter": "member:KP00ABC1", "char": "甲"}}, {"value": {"item": "pi_a", "ts": 2, "voter": "member:KP00ABC1", "char": "乙"}}]
    assert LW.latest_votes(two)[0]["char"] == "乙"


def _jz(i, u, cell, ch, ref="", mach="", doc_extra=None):
    d = {"ref": {"c": ref}, "lib_top": [{"c": mach}]}
    return {"id": i, "u": u, "cell": cell, "state": "open", "at": "2026-11-20T00:00:00Z", "_vol": "003", "doc": d}


def _jev(i, u, key, ch, lv="ai"):
    return {"id": i, "u": u, "key": key, "ts": "2026-12-20T00:00:00Z", "lv": lv, "shape": ch}


def test_jiazhu_ai_gate_b_closes_mixed_group_and_non_b_keep_open():
    # 夹注格 AI 级事件：字＝整理本字（B 档）且非混用字组 → 结案
    ok = S.plan([_jz("a", 1, "9:1:2a", "傳", ref="傳", mach="傳")], [_jev("e1", 1, "3:9:1:2a", "傳")])
    assert [o["item"]["id"] for o in ok] == ["a"]
    # 混用字组（曰）即使＝整理本字也留人审
    assert S.plan([_jz("b", 2, "9:1:3a", "曰", ref="曰", mach="曰")], [_jev("e2", 2, "3:9:1:3a", "曰")]) == []
    # 不在 B 档（AI 字既非机器首选也非整理本字）留人审
    assert S.plan([_jz("c", 3, "9:1:4b", "冠", ref="寇", mach="寇")], [_jev("e3", 3, "3:9:1:4b", "冠")]) == []
    # 人裁照常结案；正文格（无 a/b）不受影响
    assert len(S.plan([_jz("d", 4, "9:1:5a", "曰", ref="日")], [_jev("e4", 4, "3:9:1:5a", "曰", lv="human")])) == 1
    assert len(S.plan([_jz("e", 5, "9:1:6", "曰", ref="日")], [_jev("e5", 5, "3:9:1:6", "曰")])) == 1


def test_sync_workspace_filters_cells_vols_batch(tmp_path):
    """GM4 12-23：只关指定的格／册／批次（康熙 04 只关 88 格从，不连带关别的已落定格）；过滤外的条目不碰。"""
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    a = s.add("1:1:1", {}, by="t", src="pipeline", u=7)
    b = s.add("1:1:2", {}, by="t", src="pipeline", u=8)
    s.save()
    rows = [("evt_H-a_1", 7, "2026-11-27T00:00:00Z", "confirm", "user", "H-a", "human", "46:1:1:1", "cell", "confirm", None, "human"),
            ("evt_H-b_1", 8, "2026-11-27T00:00:00Z", "confirm", "user", "H-b", "human", "46:1:1:2", "cell", "confirm", None, "human")]
    conn = _Conn(rows)
    assert S.sync_workspace(conn, "ws", tmp_path, apply=False)["resolved"] == 2
    assert S.sync_workspace(conn, "ws", tmp_path, apply=False, only_cells={"1:1:1"})["resolved"] == 1
    assert S.sync_workspace(conn, "ws", tmp_path, apply=False, only_vols={"47"})["resolved"] == 0
    assert S.sync_workspace(conn, "ws", tmp_path, apply=False, only_vols={"46"}, only_batch="H-b")["resolved"] == 1
    res = S.sync_workspace(conn, "ws", tmp_path, apply=True, only_cells={"1:1:2"})
    assert res["resolved"] == 1 and res["rows"][0]["cell"] == "1:1:2"
    s2 = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    assert s2.items[a["id"]]["state"] == "open" and s2.items[b["id"]]["state"] == "resolved"


def test_nochar_close_switch_restores_old(monkeypatch):
    monkeypatch.setenv("GUJI_SETTLE_NOCHAR_CLOSE", "1")
    assert len(S.plan([_it("a", 1, "13:8:2b", vol="004")], [_evv("e1", 1, "4:13:8:2b", "seg_defect")], stats={})) == 1


def _evc(i, u, key, shape, lv, ts):
    return {"id": i, "u": u, "key": key, "ts": ts, "v": "confirm", "shape": shape, "lv": lv}


def test_conflict_old_human_vs_new_vote_not_closed_but_flagged():
    it = [_it("a", 4670, "28:10:10", vol="001")]
    evs = [_evc("old", 4670, "1:28:10:10", "卜", "human", "2026-11-20T00:00:00Z"), _evc("new", 4670, "1:28:10:10", "下", "reader", "2026-12-23T05:50:00Z")]
    st = {}
    assert S.plan(it, evs, stats=st) == []
    assert st["conflict_kept"] == 1 and st["conflict_cards"]["a"]["old"] == [("old", "卜")]


def test_same_value_or_recheck_still_closes():
    it = [_it("a", 1, "1:1:1", vol="001")]
    same = [_evc("old", 1, "1:1:1:1", "卜", "human", "2026-11-20T00:00:00Z"), _evc("new", 1, "1:1:1:1", "卜", "reader", "2026-12-23T05:50:00Z")]
    assert len(S.plan(it, same, stats={})) == 1
    rc = [_it("a", 1, "1:1:1", vol="001", recheck=True, at="2026-12-01T00:00:00Z")]
    diff = [_evc("old", 1, "1:1:1:1", "卜", "human", "2026-11-20T00:00:00Z"), _evc("new", 1, "1:1:1:1", "下", "reader", "2026-12-23T05:50:00Z")]
    assert len(S.plan(rc, diff, stats={})) == 1                # 复审卡的新票本来就是为了解分歧
    assert len(S.plan(it, [_evc("a1", 1, "1:1:1:1", "卜", "ai", "2026-11-20T00:00:00Z"), _evc("new", 1, "1:1:1:1", "下", "reader", "2026-12-23T05:50:00Z")], stats={})) == 1   # 只和旧「人裁」比，AI 不算


def test_latest_nochar_vote_not_closed_even_with_old_confirm():
    it = [_it("a", 8113, "48:8:13", vol="001")]
    evs = [_evc("old", 8113, "1:48:8:13", "疾", "human", "2026-11-20T00:00:00Z"), _evv("new", 8113, "1:48:8:13", "seg_defect", ts="2026-12-23T05:50:00Z")]
    st = {}
    assert S.plan(it, evs, stats=st) == [] and st["kept_nochar_no_text"] == 1


def test_skip_list_keeps_card_open(monkeypatch):
    monkeypatch.setattr(S, "skip_items", lambda path=None: frozenset({"a"}))
    st = {}
    out = S.plan([_it("a", 1, "1:1:1", vol="001"), _it("b", 2, "1:1:2", vol="001")], [_evc("e1", 1, "1:1:1:1", "卜", "human", "2026-11-20T00:00:00Z"), _evc("e2", 2, "1:1:1:2", "卜", "human", "2026-11-20T00:00:00Z")], stats=st)
    assert [o["item"]["id"] for o in out] == ["b"] and st["skip_list_kept"] == 1


def test_skip_registry_unreadable_closes_nothing(monkeypatch):
    def boom(path=None):
        raise S.SkipRegistryUnreadable("x")
    monkeypatch.setattr(S, "skip_items", boom)
    st = {}
    assert S.plan([_it("b", 2, "1:1:2", vol="001")], [_evc("e2", 2, "1:1:1:2", "卜", "human", "2026-11-20T00:00:00Z")], stats=st) == []
    assert "skip_registry_unreadable" in st


def test_skip_items_reads_registry_and_missing_file_raises(tmp_path):
    import pytest
    from guji_manager import account_registry as R
    f = tmp_path / "r.tsv"
    f.write_text("\t".join(R.HEADER) + "\n" + "\t".join(["脉经", "w", "1", "机制", "EX-1", "暂停", "原因", "", "", "", ""] + ["停落", "settle_skip", "pi_x", "", "", "", "", ""]) + "\n", encoding="utf-8")
    assert S.skip_items(f) == frozenset({"pi_x"})
    with pytest.raises(S.SkipRegistryUnreadable):
        S.skip_items(tmp_path / "none.tsv")


def test_recheck_card_closes_when_vote_equals_book_text_and_reports_why():
    """GM4 12-23：殿本 9 张复审卡，票字＝书文现字，裁定早于复审开出，对账一直不关且不说原因。"""
    from guji_manager.review import settle_sync as S
    it = {"id": "i1", "u": 5, "cell": "50:6:2", "state": "open", "_vol": "01", "doc": {"recheck": True, "recheck_intent": "verify_landed"}, "at": "2026-12-22T06:00:00Z"}
    hist = {"i1": [dict(it, at="2026-12-22T06:00:00Z")]}
    ev = [{"id": "e_old", "u": 5, "key": "01:50:6:2", "ts": "2026-09-07T00:00:00Z", "v": "confirm", "lv": "human", "shape": "八"},
          {"id": "e_new", "u": 5, "key": "01:50:6:2", "ts": "2026-11-10T00:00:00Z", "v": "confirm", "lv": "human", "shape": "人"}]
    text = lambda item: {"c": "人"}      # noqa: E731
    ok, why = S.make_recheck_text_rule(text)
    st = {}
    out = S.plan([it], ev, hist, {}, stats=st, recheck_text_ok=ok, recheck_text_why=why)
    assert len(out) == 1 and out[0]["event"]["id"] == "e_new"
    # 书文是别的字：不关，并说明原因
    st = {}
    ok2, why2 = S.make_recheck_text_rule(lambda item: {"c": "八"})
    assert S.plan([it], ev, hist, {}, stats=st, recheck_text_ok=ok2, recheck_text_why=why2) == []
    assert "≠书文现字" in st["why_open"]["i1"] and st["recheck_kept"] == 1
    # 更晚的相反裁定：不关
    ev2 = ev + [{"id": "e_late", "u": 5, "key": "01:50:6:2", "ts": "2026-11-11T00:00:00Z", "v": "confirm", "lv": "human", "shape": "八"}]
    ok3, why3 = S.make_recheck_text_rule(lambda item: {"c": "人"})
    assert S.plan([it], ev2, hist, {}, recheck_text_ok=ok3, recheck_text_why=why3) == []
    # 没有书文读口：保持旧行为并说明
    st = {}
    assert S.plan([it], ev, hist, {}, stats=st) == [] and "规则没开" in st["why_open"]["i1"]


def test_no_hit_reports_reason():
    from guji_manager.review import settle_sync as S
    it = {"id": "i2", "u": 9, "cell": "1:1:1", "state": "open", "_vol": "01", "doc": {}}
    st = {}
    S.plan([it], [{"id": "x", "u": 9, "key": "02:1:1:1", "ts": "t", "v": "confirm", "lv": "human", "shape": "字"}], {}, {}, stats=st)
    assert "格键都对不上" in st["why_open"]["i2"]
    st = {}
    S.plan([it], [], {}, {}, stats=st)
    assert "没有已确认" in st["why_open"]["i2"]


def test_recheck_without_intent_or_ask_again_never_closed_by_text():
    """复审卡可能是有人带着疑问挂的：存量卡没有 recheck_intent 一律当 ask_again，票字＝书文也不关（GM4／总管 12-23）。"""
    from guji_manager.review import settle_sync as S
    ev = [{"id": "e", "u": 5, "key": "01:50:6:2", "ts": "2026-11-10T00:00:00Z", "v": "confirm", "lv": "human", "shape": "人"}]
    ok, why = S.make_recheck_text_rule(lambda item: {"c": "人"})
    for doc in ({"recheck": True}, {"recheck": True, "recheck_intent": "ask_again"}):
        it = {"id": "i1", "u": 5, "cell": "50:6:2", "state": "open", "_vol": "01", "doc": doc, "at": "2026-12-22T06:00:00Z"}
        st = {}
        assert S.plan([it], ev, {"i1": [it]}, {}, stats=st, recheck_text_ok=ok, recheck_text_why=why) == []
        assert "开卡意图" in st["why_open"]["i1"]


def test_pick_time_recognizes_artifact_cluster_picks_only_for_human():
    f = ("cluster_judge", "整簇点选", None, "console", json.dumps({"clicked_at": "2026-12-23T22:47:38.657Z",
                                                                  "recheck_page": {"at": "2026-12-24T00:05:24.211Z"}}))
    assert S.pick_time("human", None, f, "2026-12-24T01:00:00Z") == "2026-12-24T00:05:24.211Z"     # 取 evidence 里最晚的点选时间
    assert S.pick_time("human", "artifact", (None,) * 5, "2026-12-24T01:00:00Z") == "2026-12-24T01:00:00Z"  # 没 evidence 时间退回事件 ts
    assert S.pick_time("human", None, ("requery_page", "逐格点选", None, "console", None), "2026-12-24T01:00:00Z") == "2026-12-24T01:00:00Z"   # 重问页逐格点选
    assert S.pick_time("human", None, (None,) * 5, "2026-12-24T01:00:00Z") is None                  # 不是点选事件
    assert S.pick_time("reader", "artifact", f, "2026-12-24T01:00:00Z") is None                     # 读者票不走这条
    assert S.pick_time("human", "artifact", (None,) * 5, None) is None                              # 没有可靠时间继续留


def test_recheck_closes_on_page_pick_newer_than_recheck_but_keeps_older():
    since = "2026-12-24T00:00:00Z"
    it = _it("r", 9, "5:1:1", recheck=True, at=since)
    new = {**_ev("p", 9, "046:5:1:1", "2026-12-24T03:00:00Z"), "voter": "sheldon", "pick_ts": "2026-12-24T00:07:02Z"}
    old = {**_ev("p", 9, "046:5:1:1", "2026-12-24T03:00:00Z"), "voter": "sheldon", "pick_ts": "2026-12-23T22:47:38Z"}   # 点选早于重挂
    st = {}
    assert len(S.plan([it], [new], stats=st)) == 1 and not st.get("no_ballot_kept")
    st = {}
    assert S.plan([it], [old], stats=st) == [] and not st.get("no_ballot_kept")


def test_cell_file_derived_event_takes_pick_time_of_its_source(monkeypatch):
    # load_events 里「点名落字」事件（note=evt_<批>）取出处点选事件的点选时间；这里只测 pick_time 对重问页的识别，派生匹配走集成干跑
    assert S.pick_time("human", None, ("requery_page", "逐格点选", None, "console", "{}"), "2026-12-24T06:43:47Z") == "2026-12-24T06:43:47Z"


def test_pick_time_accepts_verbal_correction_only_when_complete_and_human():
    """用户口头更正（KX 康熙増/增）：evidence.verbal_correction 写全且逐格字相符才认；缺项、AI 级、字对不上、时间在事件之后都不认。"""
    import json
    vc = {"msg_id": "cmsg_x", "at": "2026-12-24T21:46:00Z", "quote": "所有都是 增", "char": "增"}
    f = lambda v: (None, None, None, None, json.dumps({"verbal_correction": v}))      # noqa: E731
    ts = "2026-12-25T00:10:00Z"
    assert S.pick_time("human", None, f(vc), ts, shape="增") == "2026-12-24T21:46:00Z"
    for k in vc:
        assert S.pick_time("human", None, f({x: y for x, y in vc.items() if x != k}), ts, shape="增") is None   # 缺一样不认
    assert S.pick_time("ai", None, f(vc), ts, shape="增") is None                       # AI 级带标记也不认
    assert S.pick_time("human", None, f(vc), ts, shape="増") is None                    # 字对不上
    assert S.pick_time("human", None, f(vc), "2026-12-24T20:00:00Z", shape="增") is None  # 更正时间晚于事件写入
    assert S.pick_time("human", None, f(vc), ts) is None                                # 没给字


def test_events_route_all_alias_and_default_stays_dry():
    """events route：不给批次名缺省只演练；要全入得明写 --all（=--all-batches）。"""
    import argparse
    from guji_manager import cli_feedback
    ap = argparse.ArgumentParser(); sub = ap.add_subparsers(); cli_feedback.add_parser(sub)
    a = ap.parse_args(["events", "route", "--all"]); b = ap.parse_args(["events", "route", "--all-batches"]); c = ap.parse_args(["events", "route"])
    assert a.all_batches and b.all_batches and not c.all_batches and not c.batch


def _nu_db(rows):
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE text_decision (ws, u, cell_key, level, value, extra)")
    ms = lambda iso: int(__import__("datetime").datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000)   # noqa: E731
    for u, ck, voter, iso, val in rows:
        c.execute("INSERT INTO text_decision VALUES ('w',?,?,'reader',?,?)", (u, ck, val, json.dumps({"_vote": {"voter": voter, "ts": ms(iso), "vol": ck.split(":")[0]}})))
    return c


def test_stamp_voted_null_u_ballot_matched_by_cell_key():
    """缺 u 的老读者票（后补 u 的卡）：票行 u 为空时按（册、格键余段、投票人）配且票字＝事件字，并标 nu_vote；
    别的投票人／别册／晚于事件写入／票字不同的不配；有 u 的票不走这条（康熙 04 的 42 张，KX 12-25）。"""
    c = _nu_db([(None, "04:50:5:3a", "K", "2026-12-24T23:40:43Z", "收"), (None, "04:116:3:12a", "Z", "2026-12-24T23:40:43Z", "收"),
                (None, "04:9:1:1", "K", "2026-12-26T00:00:00Z", "收"), (None, "05:50:5:3a", "K", "2026-12-24T23:40:43Z", "收"),
                (None, "04:70:1:1", "K", "2026-12-24T23:40:43Z", "牧")])
    evs = [{"id": "a", "u": 14983, "key": "04:50:5:3a", "ts": "2026-12-25T02:06:40Z", "voter": "K", "shape": "收"},
           {"id": "b", "u": 38276, "key": "04:116:3:12a", "ts": "2026-12-25T02:06:40Z", "voter": "K", "shape": "收"},
           {"id": "c", "u": 1, "key": "04:9:1:1", "ts": "2026-12-25T02:06:40Z", "voter": "K", "shape": "收"},
           {"id": "d", "u": 2, "key": "04:60:5:3a", "ts": "2026-12-25T02:06:40Z", "voter": "K", "shape": "收"},
           {"id": "e", "u": 3, "key": "04:70:1:1", "ts": "2026-12-25T02:06:40Z", "voter": "K", "shape": "收"}]   # 票字不同
    S._stamp_voted(c, "w", evs)
    assert evs[0]["voted_ts"] == "2026-12-24T23:40:43Z" and evs[0]["nu_vote"]
    assert not any("voted_ts" in e for e in evs[1:])


def test_plan_nu_vote_needs_text_check_after_swap():
    """无 u 票行配上的复审单：换过包／格号挪过（卡 u≠书文格 u、书文现字≠票字、点票后有换包提交）一律不关（协调者 12-25，脉经 6／殿本 06 型）。"""
    it = _it("r", 9, "5:1:1", vol="004", recheck=True, at="2026-12-22T11:20:00Z")
    ev = {**_ev("web", 9, "04:5:1:1", "2026-12-25T02:06:40Z"), "voter": "K", "voted_ts": "2026-12-24T23:40:43Z", "nu_vote": True, "shape": "收"}
    st = {}
    assert S.plan([it], [ev], stats=st) == [] and st["nu_ballot_kept"] == 1                       # 没有核对函数：不关
    assert S.plan([it], [ev], nu_text_ok=lambda i, e: False) == []                                # 核不过：不关
    assert S.plan([it], [ev], nu_text_ok=lambda i, e: True)[0]["event"]["id"] == "web"            # 核过才关


def test_make_nu_text_ok_checks_u_char_and_swap(tmp_path):
    import subprocess
    tid = "988mhdsvsz"
    d = tmp_path / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default"
    d.mkdir(parents=True)
    f = d / "04.char.json"
    def wr(c, u):
        f.write_text(json.dumps({"pages": [{"columns": [{"cells": [{"a": "50:5:3a", "c": c, "u": u}]}]}]}, ensure_ascii=False), encoding="utf-8")
    def git(*a, date="2026-12-24T00:00:00+00:00"):
        subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True, env={**__import__("os").environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})
    git("init", "-q"); wr("收", 14983); git("add", "-A"); git("commit", "-qm", "初版")
    text_of = S.book_text_reader(tmp_path)
    ok = S.make_nu_text_ok(tmp_path, text_of)
    it = {"_text_id": tid, "_vol": "04", "cell": "50:5:3a", "u": 14983}
    ev = {"shape": "收", "voted_ts": "2026-12-24T23:40:43Z"}
    assert ok(it, ev)
    assert not ok({**it, "u": 14984}, ev)                              # 卡 u≠书文格 u
    assert not ok(it, {**ev, "shape": "牧"})                           # 书文现字≠票字
    f.write_text(f.read_text(encoding="utf-8") + "\n", encoding="utf-8"); git("add", "-A"); git("commit", "-q", "-m", "换包 04 册", date="2026-12-25T01:00:00+00:00")
    S_ok = S.make_nu_text_ok(tmp_path, S.book_text_reader(tmp_path))
    assert not S_ok(it, ev)                                            # 点票（12-24 23:40）之后换过包：不关
    assert S_ok(it, {**ev, "voted_ts": "2026-12-25T02:00:00Z"})        # 换包在点票之前：可以


def test_make_nu_text_ok_compares_u_at_vote_time_not_keywords(tmp_path):
    """点票后用不含关键词的提交（如「三史 50 页推送」）把格号挪了：靠比点票时与现在该格键的 u 挡住（协调者 12-25）。"""
    import subprocess, os
    tid = "988mhdsvsz"
    d = tmp_path / "Book" / tid[-3] / tid[-2] / tid[-1] / tid / "default"
    d.mkdir(parents=True)
    f = d / "04.char.json"
    env = lambda date: {**os.environ, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}   # noqa: E731
    def commit(u, msg, date):
        f.write_text(json.dumps({"pages": [{"columns": [{"cells": [{"a": "50:5:3a", "c": "收", "u": u}]}]}]}, ensure_ascii=False), encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True, capture_output=True, env=env(date))
        subprocess.run(["git", "commit", "-qm", msg], cwd=tmp_path, check=True, capture_output=True, env=env(date))
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    commit(100, "初版", "2026-12-20T00:00:00+00:00")
    commit(200, "04：推送一批页", "2026-12-25T01:00:00+00:00")           # 点票后，u 变了，说明里没有任何关键词
    ok = S.make_nu_text_ok(tmp_path, S.book_text_reader(tmp_path))
    ev = {"shape": "收", "voted_ts": "2026-12-24T23:40:43Z"}
    assert not ok({"_text_id": tid, "_vol": "04", "cell": "50:5:3a", "u": 200}, ev)      # 现 u＝卡 u，但点票时是 100：不关
    assert ok({"_text_id": tid, "_vol": "04", "cell": "50:5:3a", "u": 200}, {**ev, "voted_ts": "2026-12-25T02:00:00Z"})   # 点票在推送之后：可以


def test_recheck_not_closed_by_vote_without_char():
    """复审卡：看不清（unrec）／切坏／残坏／空值的新票不是答案，不能关单；有字的新票、用户明确结论（not_a_char）照旧关（KX 康熙 03:68:3:9b，GM2 12-25）。"""
    it = _it("r", 9, "68:3:9b", vol="003", recheck=True, at="2026-12-24T11:20:00Z")
    old = {"id": "old", "u": 9, "key": "03:68:3:9b", "ts": "2026-12-09T21:02:24Z", "v": "confirm", "shape": "丼", "lv": "human"}
    for v, shape in (("unrec", ""), ("seg_defect", ""), ("damaged", ""), ("confirm", "")):
        new = {"id": "new", "u": 9, "key": "03:68:3:9b", "ts": "2026-12-25T03:10:02Z", "v": v, "lv": "human", "voted_ts": "2026-12-25T03:10:02Z", **({"shape": shape} if shape else {})}
        st = {}
        assert S.plan([it], [old, new], stats=st) == [], v
        assert st["recheck_kept"] == 1 or st.get("noanswer_kept") == 1
    st = {}
    assert S.plan([it], [new := {"id": "n2", "u": 9, "key": "03:68:3:9b", "ts": "2026-12-25T03:10:02Z", "v": "unrec", "lv": "human", "voted_ts": "2026-12-25T03:10:02Z"}], stats=st)[0]["event"]["id"] == "n2"  # 无旧人裁有字冲突时，unrec＝无Unicode对应字图片字，是最终答案（用户 12-26 定）
    ok = {"id": "n3", "u": 9, "key": "03:68:3:9b", "ts": "2026-12-25T03:10:02Z", "v": "confirm", "shape": "井", "lv": "human", "voted_ts": "2026-12-25T03:10:02Z"}
    assert S.plan([it], [old, ok])[0]["event"]["id"] == "n3"                                  # 给出字的新票照旧关
    nac = {"id": "n4", "u": 9, "key": "03:68:3:9b", "ts": "2026-12-25T03:10:02Z", "v": "not_a_char", "lv": "human", "voted_ts": "2026-12-25T03:10:02Z"}
    assert S.plan([it], [old, nac])[0]["event"]["id"] == "n4"                                 # 明确「不是字」有结论


def _nod_ev(i="e1", shape="墐", ts="2026-12-25T09:05:00Z", **kw):
    return {"id": i, "u": 24594, "key": "04:77:6:12a", "ts": ts, "v": "confirm", "lv": "ai", "shape": shape, "nod": True, **kw}


def _nod_item(**doc):
    return {"id": "pi_x", "u": 24594, "cell": "77:6:12a", "state": "open", "at": "2026-12-24T00:00:00Z", "_vol": "04", "doc": doc}


def _txt(ch):
    return lambda it: {"c": ch}


def _pack(tmp_path, monkeypatch, guard=None, doubts=()):
    """假包：册 04 第 77 页 char_decide，含格 04:77:6:12a。"""
    d = tmp_path / "pk"
    (d / "char_decide").mkdir(parents=True, exist_ok=True)
    (d / "char_decide" / "p0077.json").write_text(json.dumps({"cells": [{"id": "04:77:6:12a", "doubts": list(doubts), "evidence": {"guard": guard}}]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr("guji_manager.ai_hold._pack_vol_dir", lambda ws, vol: d)
    return d


def test_nod_settle_closes_when_text_equals_event_and_no_other_opinion(monkeypatch, tmp_path):
    from guji_manager import land_stop
    monkeypatch.setattr(land_stop, "check", lambda *a, **k: None)
    _pack(tmp_path, monkeypatch)
    it, ev = _nod_item(), _nod_ev()
    assert S.nod_settle_block(it, ev, [ev], _txt("墐"), "ws") is None
    out = S.plan([it], [ev], text_of=_txt("墐"), ws="ws")
    assert [o["event"]["id"] for o in out] == ["e1"]


def test_nod_settle_keeps_open_on_each_blocker(monkeypatch, tmp_path):
    from guji_manager import land_stop
    monkeypatch.setattr(land_stop, "check", lambda *a, **k: None)
    _pack(tmp_path, monkeypatch)
    ev = _nod_ev()
    assert "书文现字" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("瑾"), "ws")            # 书文不是事件字
    assert "读不到书文" in S.nod_settle_block(_nod_item(), ev, [ev], None, "ws")
    human = {"id": "h", "u": 24594, "key": "04:77:6:12a", "ts": "2026-12-25T10:00:00Z", "v": "confirm", "lv": "human", "shape": "墐"}
    assert "以人的为准" in S.nod_settle_block(_nod_item(), ev, [ev, human], _txt("墐"), "ws")      # 有人的意见
    unrec = {"id": "r", "u": 24594, "key": "04:77:6:12a", "ts": "2026-12-25T10:00:00Z", "v": "unrec", "lv": "ai"}
    assert S.nod_settle_block(_nod_item(), ev, [ev, unrec], _txt("墐"), "ws")                    # 看不清票
    other = {"id": "o", "u": 24594, "key": "04:77:6:12a", "ts": "2026-12-25T10:00:00Z", "v": "confirm", "lv": "ai", "shape": "瑾"}
    assert "相反" in S.nod_settle_block(_nod_item(), ev, [ev, other], _txt("墐"), "ws")
    assert "疑点" in S.nod_settle_block(_nod_item(note="护栏:conflict 旧首选"), ev, [ev], _txt("墐"), "ws")
    assert "复审" in S.nod_settle_block(_nod_item(recheck=True), ev, [ev], _txt("墐"), "ws")
    monkeypatch.setattr(land_stop, "check", lambda *a, **k: "换图页 u 待核")
    assert "停落名单" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws")


def test_nod_row_requires_event_id_vol_u_char_and_changed_text(monkeypatch):
    from guji_manager import ai_hold
    rows = {"e1": {"vol": "04", "u": "24594", "ch": "墐", "cur": "瑾"}, "e2": {"vol": "04", "u": "24594", "ch": "墐", "cur": "墐"},
            "e3": {"vol": "04", "u": "24594", "ch": "墐", "cur": "□"}}
    monkeypatch.setattr(ai_hold, "user_nod_rows", lambda ws: rows)
    assert S._nod_row_for_event("ws", "e1", "04:77:6:12a", 24594, "墐")
    assert not S._nod_row_for_event("ws", "e1", "05:77:6:12a", 24594, "墐")      # 册不对
    assert not S._nod_row_for_event("ws", "e1", "04:77:6:12a", 1, "墐")         # u 不对
    assert not S._nod_row_for_event("ws", "e1", "04:77:6:12a", 24594, "瑾")     # 字不对
    assert not S._nod_row_for_event("ws", "e2", "04:77:6:12a", 24594, "墐")     # 原字＝新字：换包填进 □ 碰巧同字，不算
    assert not S._nod_row_for_event("ws", "e3", "04:77:6:12a", 24594, "墐")
    assert not S._nod_row_for_event("ws", "nope", "04:77:6:12a", 24594, "墐")


def test_nod_fill_list_excludes_cell(monkeypatch, tmp_path):
    from guji_manager import land_stop
    monkeypatch.setattr(land_stop, "check", lambda *a, **k: None)
    _pack(tmp_path, monkeypatch)
    f = tmp_path / "fill.tsv"
    f.write_text("书\t册\tu\t格号\n三国志\t04\t24594\t77:6:12a\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_SETTLE_FILL_LISTS", str(f))
    ev = _nod_ev()
    assert "填字清单" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws")
    monkeypatch.delenv("GUJI_SETTLE_FILL_LISTS")
    assert S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws") is None


def test_batch_has_no_nod_table_semantics(monkeypatch):
    from guji_manager import ai_hold
    monkeypatch.setattr(ai_hold, "user_nod_rows", lambda ws: {"e1": {"batch": "kx-1j"}})
    assert S._batch_has_no_nod_table("ws", "R-sanshi-b01") is True        # 点头表没这批：按批名认（逐格条件另核）
    assert S._batch_has_no_nod_table("ws", "kx-1j~basis") is False        # 点头表有这批：只认表里点名的事件


def test_nod_blocks_on_pack_guard_or_missing_pack(monkeypatch, tmp_path):
    from guji_manager import land_stop
    monkeypatch.setattr(land_stop, "check", lambda *a, **k: None)
    ev = _nod_ev()
    _pack(tmp_path, monkeypatch, guard="conflict")
    assert "护栏 conflict" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws")
    _pack(tmp_path, monkeypatch, doubts=["护栏:never_match"])
    assert "疑点" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws")
    _pack(tmp_path, monkeypatch, doubts=["库 unsure(cov=0.997)"])                       # 非护栏疑点不拦
    assert S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws") is None
    monkeypatch.setattr("guji_manager.ai_hold._pack_vol_dir", lambda ws, vol: None)
    assert "找不到该册产物目录" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws")
    d = tmp_path / "empty"; d.mkdir()
    monkeypatch.setattr("guji_manager.ai_hold._pack_vol_dir", lambda ws, vol: d)
    assert "读不到包" in S.nod_settle_block(_nod_item(), ev, [ev], _txt("墐"), "ws")


def test_hold_cell_u_mismatch_before_closing(tmp_path, monkeypatch):
    """卡格号在书文里不是这个 u（u 挪到别格）就不结案；一致的照结；夹注 a/b 半格不放宽（GM2 12-25）。"""
    import json as _j
    from guji_manager.review import settle_sync as S
    root = tmp_path
    d = root / "Book" / "6" / "6" / "6" / "w666" / "default"
    d.mkdir(parents=True)
    cells = [{"a": "127:7:2", "c": "□", "u": 22463}, {"a": "127:7:3", "c": "為", "u": 22464}, {"a": "5:1:1a", "c": "甲", "u": 7}, {"a": "5:1:1b", "c": "乙", "u": 8}]
    (d / "03.char.json").write_text(_j.dumps({"pages": [{"columns": [{"cells": cells}]}]}, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("GUJI_BOOK_TEXT_ROOT", str(root))
    _waive.test_on(monkeypatch, "GUJI_SETTLE_CELL_U_CHECK"); monkeypatch.delenv("GUJI_SETTLE_CELL_U_CHECK", raising=False)

    def t(cell, u):
        return {"item": {"id": f"pi_{cell}", "cell": cell, "u": u, "_text_id": "w666"}, "event": {"id": "e"}, "recheck": 0}
    todo = [t("127:7:3", 22463), t("127:7:3", 22464), t("5:1:1a", 8), t("9:9:9", 1)]
    res: dict = {}
    keep = S._hold_cell_u_mismatch(todo, "03", res)
    assert [(x["item"]["cell"], x["item"]["u"]) for x in keep] == [("127:7:3", 22464)]
    assert len(res["cell_u_held"]) == 3 and "没有这个格号" in res["cell_u_held"][2]["why"]
    _waive.test_off(monkeypatch, "GUJI_SETTLE_CELL_U_CHECK")
    assert S._hold_cell_u_mismatch(todo, "03", {}) == todo


def test_bt_root_falls_back_to_guji_book_text(monkeypatch):
    monkeypatch.delenv("GUJI_BOOK_TEXT_ROOT", raising=False)
    monkeypatch.setenv("GUJI_BOOK_TEXT", "/x/bt")
    assert S._bt_root() == "/x/bt"
    monkeypatch.setenv("GUJI_BOOK_TEXT_ROOT", "/y/bt")
    assert S._bt_root() == "/y/bt"


def test_drop_retracted_unrec_after_retract():
    """SJ 12-25：认不出 unrec 之后被 retract 撤回的格不算落定；撤回之后重新裁定的照算；别的格不动。"""
    from guji_manager.review.settle_sync import drop_retracted
    ev = [
        {"id": "evt_SJ-unrec-1130_1", "u": 23777, "key": "22:124:7:17a", "ts": "2026-11-30T07:00:00Z"},
        {"id": "evt_later", "u": 23777, "key": "22:124:7:17a", "ts": "2026-12-02T07:00:00Z"},
        {"id": "evt_other", "u": 5, "key": "22:1:1:1", "ts": "2026-11-30T07:00:00Z"},
        {"id": "evt_pad", "u": 9, "key": "022:3:3:3", "ts": "2026-11-30T07:00:00Z"},
    ]
    rts = [(23777, "22:124:7:17a", "2026-11-30T08:30:00Z"), (9, "22:3:3:3", "2026-11-30T08:30:00Z")]
    got = [e["id"] for e in drop_retracted(ev, rts)]
    assert got == ["evt_later", "evt_other"]
    assert drop_retracted(ev, []) == ev


def test_load_events_drops_event_covered_by_later_retract():
    rows = [("e_unrec", 23777, "2026-11-30T07:00:00Z", "confirm", "user", "SJ-unrec-1130", "human", "22:124:7:17a", "cell", "unrec", None, "human"),
            ("e_keep", 8, "2026-11-30T07:00:00Z", "confirm", "user", "H-x", "human", "22:1:1:1", "cell", "confirm", None, "human")]
    conn = _Conn(rows, retracts=[(23777, "22:124:7:17a", "2026-11-30T08:30:00Z")])
    got = {e["id"] for e in S.load_events(conn, "ws", [23777, 8])}
    assert got == {"e_keep"}


def _ask(i, u, cell, at, reason="hard_pair", src="script:sj-manual-cand", vol="005"):
    return {"id": i, "u": u, "cell": cell, "state": "open", "at": at, "_vol": vol, "src": src, "doc": {"pending_reason": reason}}


def test_ask_card_not_closed_by_decision_older_than_opening():
    """GM2 12-27：12-25 书线开的『请选定』卡，不能被 11 月的旧裁定关掉（原先靠 settle_skip_items 点名）。"""
    it = _ask("c1", 7, "56:3:5", "2026-12-25T17:18:23Z")
    stats = {}
    assert S.plan([it], [_ev("old", 7, "5:56:3:5", "2026-11-13T00:00:00Z")], stats=stats) == []
    assert stats["ask_kept"] == 1
    out = S.plan([it], [_ev("new", 7, "5:56:3:5", "2026-12-26T00:00:00Z")])           # 开卡之后的裁定照关
    assert [o["event"]["id"] for o in out] == ["new"]


def test_ask_card_reopened_uses_reopen_time_not_latest_update():
    hist = [{"id": "c2", "state": "open", "at": "2026-11-01T00:00:00Z"}, {"id": "c2", "state": "resolved", "at": "2026-11-10T00:00:00Z"},
            {"id": "c2", "state": "open", "at": "2026-12-25T00:00:00Z", "op": "reopen"},
            {"id": "c2", "state": "open", "at": "2026-12-26T00:00:00Z", "op": "frame"}]       # 之后只是补页图框，不算重开
    assert S.open_run_start(hist) == "2026-12-25T00:00:00Z"
    it = _ask("c2", 8, "1:1:1", "2026-12-26T00:00:00Z")
    assert S.plan([it], [_ev("mid", 8, "5:1:1:1", "2026-11-12T00:00:00Z")], {"c2": hist}) == []        # 重开前的裁定不关
    assert [o["event"]["id"] for o in S.plan([it], [_ev("late", 8, "5:1:1:1", "2026-12-25T12:00:00Z")], {"c2": hist})] == ["late"]


def test_machine_card_still_closed_by_existing_decision():
    """机器出单的普通卡（出单时裁定已存在、换包后重出）不受影响：照旧可被已有裁定关掉。"""
    it = _it("m1", 9, "2:2:2", vol="005", at="2026-12-25T00:00:00Z")
    out = S.plan([it], [_ev("old", 9, "5:2:2:2", "2026-11-13T00:00:00Z")])
    assert [o["event"]["id"] for o in out] == ["old"]


def test_ask_card_judged_by_nature_not_script_name():
    """人／书线主动开的卡（src 是 human:… 或任何 script:…，不是机器来源）都算「请选定」卡；机器来源（pipeline、land:、script:lib_text_check）不算。"""
    old = _ev("old", 9, "5:2:2:2", "2026-11-13T00:00:00Z")
    for src in ("human:SJ", "script:qtw-chalou-1226", "script:gm2-fill63", "script:sj-manual-cand"):
        it = {**_it("x", 9, "2:2:2", vol="005", at="2026-12-25T00:00:00Z"), "src": src}
        assert S.plan([it], [old]) == [], src
    for src in ("pipeline", "land:abc", "script:lib_text_check"):
        it = {**_it("y", 9, "2:2:2", vol="005", at="2026-12-25T00:00:00Z"), "src": src}
        assert len(S.plan([it], [old])) == 1, src


def test_empty_or_unknown_source_is_ask_card():
    from guji_manager.review.settle_sync import is_ask_card
    assert is_ask_card({"src": ""}, [{"src": ""}]) and is_ask_card({"id": "x"}, None)
    assert is_ask_card({"src": "human:ZM"}, None)
    assert not is_ask_card({"src": "pipeline"}, [{"src": "pipeline"}])


def test_hand_reopened_card_is_ask_card():
    """人（书线）用 add 重开的卡算「请选定」：开卡之前的旧裁定不能再关它；机器重开不算。"""
    from guji_manager.review.settle_sync import reopened_by_hand, is_ask_card
    h = [{"state": "open", "op": "add", "by": "pipeline"}, {"state": "resolved", "op": "resolve", "by": "settle-sync"},
         {"state": "open", "op": "add", "by": "WYG-HS20"}, {"state": "open", "op": "cands", "by": "x"}]
    assert reopened_by_hand(h) and is_ask_card(h[-1], h)
    h2 = [dict(h[0]), dict(h[1]), {"state": "open", "op": "add", "by": "pipeline"}]
    assert not reopened_by_hand(h2) and not is_ask_card({"src": "pipeline"}, [{"src": "pipeline", **x} for x in h2])
    h3 = [dict(h[0]), dict(h[1]), {"state": "open", "op": "cands", "by": "ZM-拆归一表"}]
    assert not reopened_by_hand(h3)


def test_recheck_since_skips_ghost_reopen():
    from guji_manager.review.settle_sync import recheck_since
    d = {"recheck": True}
    h = [{"state": "open", "op": "add", "at": "T1", "doc": d}, {"state": "resolved", "op": "resolve", "at": "T2", "doc": d},
         {"state": "open", "op": "cands", "at": "T3", "doc": d}]
    assert recheck_since(h) == "T1"
    h[2]["op"] = "add"
    assert recheck_since(h) == "T3"


def test_recheck_text_rule_uses_landed_char_not_fold(monkeypatch):
    """GM4 12-28：复审卡「票字＝书文」按落进书文后的字比，不折叠；別→别（全书归一）算一致，装／裝 不算。"""
    from guji_manager import codepoint_canon as CC
    from guji_manager.charnorm import CharNorm
    from guji_manager.review import settle_sync as S
    monkeypatch.setattr(CC, "force_pairs", lambda: frozenset({("別", "别")}))
    norm = CharNorm({"別": "别", "装": "裝"})
    it = {"doc": {"recheck_intent": "verify_landed"}}
    def run(cur, shape):
        ok, why = S.make_recheck_text_rule(lambda _it: {"c": cur}, None, norm_of=lambda _it: norm)
        ev = {"v": "confirm", "shape": shape, "lv": "human", "ts": "1", "id": "e"}
        return ok(it, ev, [ev])
    assert run("别", "別") is True
    assert run("裝", "装") is False


def test_sync_workspace_holds_cards_when_booktext_not_on_main_pack_then_recovers(tmp_path, monkeypatch):
    """书文没跟上现行 main 包（对不上／未检）：这册的卡本轮不结案、卡不丢；对上了下一趟自动补结（GM2 12-28 text_pack_gate）。"""
    from guji_manager import text_pack_gate as G
    monkeypatch.setenv("GUJI_BOOK_TEXT_ROOT", str(tmp_path / "bt"))
    monkeypatch.setattr(S, "_pack_gate_why", S_real_gate)
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    a = s.add("1:1:1", {}, by="t", src="pipeline", u=7)
    s.save()
    conn = _Conn([("evt1", 7, "2026-11-27T00:00:00Z", "confirm", "user", "H-y", "human", "46:1:1:1", "cell", "confirm", None, "human")])
    seen = {}
    monkeypatch.setattr(G, "skip_reason", lambda ws, vol, vdir, **kw: seen.setdefault("args", (ws, vol, str(vdir))) and "书文与现行 main 包对不上：测试")
    held = S.sync_workspace(conn, "ws", tmp_path, apply=True)
    assert held["resolved"] == 0 and held["pack_held"][0]["vol"] == "046" and held["pack_held"][0]["n"] == 1
    assert seen["args"][1] == "46" and seen["args"][2].endswith("Book/0/0/0/tbk0000000/default".replace("/0/0/0/", "/" + "tbk0000000"[-3] + "/" + "tbk0000000"[-2] + "/" + "tbk0000000"[-1] + "/"))
    assert P.ItemStore.open(tmp_path, "tbk0000000", "046").items[a["id"]]["state"] == "open"       # 卡还开着
    monkeypatch.setattr(G, "skip_reason", lambda *a, **k: None)                                  # 书文换好包、对上了
    ok = S.sync_workspace(conn, "ws", tmp_path, apply=True)
    assert not ok.get("pack_held") and ok["open"] == held["open"] == 1      # 不再被跳过（书文没有这格，是否结案由别的关卡管，不在这条里）


def test_sync_workspace_without_booktext_root_holds_as_unchecked(tmp_path, monkeypatch):
    """没设书文检出根＝读不到书文：按「未检」不结案，不悄悄放过（land-web 快道的对账原来没设，关错卡的正是这条路）。"""
    monkeypatch.delenv("GUJI_BOOK_TEXT_ROOT", raising=False)
    monkeypatch.delenv("GUJI_BOOK_TEXT", raising=False)
    monkeypatch.setattr(S, "_pack_gate_why", S_real_gate)
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    a = s.add("1:1:1", {}, by="t", src="pipeline", u=7)
    s.save()
    conn = _Conn([("evt1", 7, "2026-11-27T00:00:00Z", "confirm", "user", "H-y", "human", "46:1:1:1", "cell", "confirm", None, "human")])
    res = S.sync_workspace(conn, "ws", tmp_path, apply=True)
    assert res["resolved"] == 0 and "未检" in res["pack_held"][0]["why"]
    assert P.ItemStore.open(tmp_path, "tbk0000000", "046").items[a["id"]]["state"] == "open"


def test_sync_workspace_holds_only_u_mismatch_cells_when_vol_passes(tmp_path, monkeypatch):
    from guji_manager import text_pack_gate as G
    monkeypatch.setenv("GUJI_BOOK_TEXT_ROOT", str(tmp_path / "bt"))
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    a = s.add("1:1:1", {}, by="t", src="pipeline", u=7)
    b = s.add("1:1:2", {}, by="t", src="pipeline", u=8)
    s.save()
    conn = _Conn([("e1", 7, "2026-11-27T00:00:00Z", "confirm", "user", "H-y", "human", "46:1:1:1", "cell", "confirm", None, "human"),
                  ("e2", 8, "2026-11-27T00:00:00Z", "confirm", "user", "H-y", "human", "46:1:1:2", "cell", "confirm", None, "human")])
    monkeypatch.setattr(S, "_pack_gate_why", lambda *a_, **k: None)                  # 整册放行
    monkeypatch.setattr(G, "cell_holds", lambda *a_, **k: {"1:1:1"})          # 但 1:1:1 的 u 对不上
    res = S.sync_workspace(conn, "ws", tmp_path, apply=True)
    assert res["u_held"][0]["n"] == 1 and "1:1:1" in res["u_held"][0]["cells"]
    st = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    assert st.items[a["id"]]["state"] == "open"                                       # 卡不丢


def test_uid_paths_only_for_open_vols_empty(tmp_path):
    from guji_manager import cli_settle as C
    assert C.uid_paths_for_open_vols(tmp_path) == []          # 没有开着卡的册＝一个账文件也不拉


def test_ask_card_only_human_after_opening_closes_it():
    """总管 12-28：请选定卡本来就是问用户的，开卡后的 AI 级、种子级裁定不藏不关；人裁／读者票照关。"""
    it = _ask("k1", 9, "1:1:1", "2026-12-26T00:00:00Z", src="pipeline")
    after = lambda i, **k: dict(_ev(i, 9, "5:1:1:1", "2026-12-27T00:00:00Z"), **k)
    st = {}
    assert S.plan([it], [after("ai", lv="ai")], stats=st) == [] and st["ask_kept"] == 1
    assert S.plan([it], [after("seed", lv="human", src=S.SEED_SOURCE)]) == []
    assert [o["event"]["id"] for o in S.plan([it], [after("h", lv="human")])] == ["h"]
    # 人的票比更晚的 AI 优先
    later_ai = dict(_ev("ai2", 9, "5:1:1:1", "2026-12-28T00:00:00Z"), lv="ai")
    assert [o["event"]["id"] for o in S.plan([it], [after("h", lv="reader"), later_ai])] == ["h"]
    assert S.asks_user(it) and not S.asks_user({"src": "", "doc": {}}) and S.asks_user({"src": "human:x", "doc": {}})
    assert not S.asks_user({"src": "script:lib_text_check", "doc": {}})


def _real_basis(monkeypatch, text: dict, held: set = frozenset()):
    """用真的关卡依据；书文现字、归一表、停落名单、暂缓批给假的。"""
    import guji_manager.charnorm as CNM
    from guji_manager import account_registry as AR
    monkeypatch.setattr(S, "_hold_no_basis", S_real_basis)
    monkeypatch.setattr(S, "_text_chars", lambda *a: text)
    monkeypatch.setattr(S, "_gone_u_sets", lambda *a: None)
    monkeypatch.setattr(S, "_stopped_ids", lambda *a: set())
    monkeypatch.setattr(CNM, "load_norm_strict", lambda *a, **k: CNM.CharNorm({}))
    monkeypatch.setattr(AR, "batch_holds", lambda kind, ws: held)


def _one_card(tmp_path):
    s = P.ItemStore.open(tmp_path, "tbk0000000", "046")
    s.add("1:1:1", {}, by="t", src="pipeline", u=7)
    s.save()


def test_sync_holds_ai_without_second_basis(monkeypatch, tmp_path):
    """CV0 12-28 复现①：AI 点名行、无依据类别，书文同字：plan() 会关，对账要挡下（演练、真关一致）。"""
    _one_card(tmp_path)
    conn = _Conn([("e_ai", 7, "2026-11-27T00:00:00Z", "confirm", "model", "SJ-ai~x", "ai", "46:1:1:1", "cell", "confirm", "cell_file", "ai", "甲")])
    monkeypatch.setattr(S, "book_text_reader", lambda root: lambda item: {"c": "甲"})
    run = lambda apply=False: S.sync_workspace(conn, "ws", tmp_path, apply=apply, book_text_root=tmp_path)
    assert run()["resolved"] == 1                                                     # 不过依据时 plan() 要关
    _real_basis(monkeypatch, {7: "甲"})
    with monkeypatch.context() as m:                                                  # 对照：有第二依据时这张本来可关
        m.setattr(S, "ai_second_basis", lambda e: "整理本同字")
        assert run()["resolved"] == 1
    for apply in (False, True):
        res = run(apply)
        assert res["resolved"] == 0 and len(res["basis_held"]) == 1
        assert res["not_closed"][0]["why"].startswith("关卡依据不够")
    assert P.ItemStore.open(tmp_path, "tbk0000000", "046").counts()["open"] == 1


def test_sync_holds_cell_in_human_batch_hold(monkeypatch, tmp_path):
    """CV0 12-28 复现②：库记 human、非本人单点、在暂缓批里（全唐文 647 行这类）：整格不关；书文异字也不关。"""
    _one_card(tmp_path)
    conn = _Conn([("e_h", 7, "2026-11-27T00:00:00Z", "confirm", "user", "H-held", "human", "46:1:1:1", "cell", "confirm", None, "human", "甲")])
    _real_basis(monkeypatch, {7: "甲"})
    assert S.sync_workspace(conn, "ws", tmp_path, apply=False)["resolved"] == 1        # 对照：不在暂缓批、书文同字时可关
    for text, held in (({7: "甲"}, {"H-held"}), ({7: "乙"}, set())):                   # 暂缓批；书文异字
        _real_basis(monkeypatch, text, held=held)
        res = S.sync_workspace(conn, "ws", tmp_path, apply=False)
        assert res["resolved"] == 0 and len(res["basis_held"]) == 1


def _supp(chn="script", lv="ai", root="2026-12-29T02:12:21Z", **kw):
    """补依据事件：by=basis-supplement/…（会被记成 voter），批名在复审放行名单里。"""
    e = {**_ev("s", 9, "36:5:1:1", "2026-12-29T03:05:25Z"), "v": "confirm", "shape": "漢", "lv": lv, "chn": chn,
         "batch": "hs-title-imgblind-1224~basis", "voter": "basis-supplement/x", "supp": "orig", **kw}
    if root:
        e["root_ts"] = root
    return e


def _rc():
    return _it("r", 9, "5:1:1", vol="36", recheck=True, at="2026-12-27T00:00:00Z")


def test_recheck_script_ai_supplement_is_not_a_web_ballot():
    st = {}
    assert S.plan([_rc()], [_supp()], stats=st, recheck_batch_ok=lambda b: True)[0]["event"]["id"] == "s"
    assert not st.get("no_ballot_kept")


@pytest.mark.parametrize("kw", [{"lv": "human"}, {"lv": "reader"}, {"chn": "web_vote"}, {"chn": "opinion"}, {"chn": "console"}, {"chn": None}, {"supp": None}])
def test_recheck_voter_without_ballot_stays_open_unless_ai_supplement(kw):
    st = {}
    assert S.plan([_rc()], [_supp(**kw)], stats=st, recheck_batch_ok=lambda b: True) == []
    assert st["no_ballot_kept"] == 1


def test_recheck_supplement_uses_original_event_time():
    ok = lambda b: True                                                            # noqa: E731
    assert S.plan([_rc()], [_supp(root="2026-12-24T06:43:42Z")], recheck_batch_ok=ok) == []      # 老决定早于重挂：补记一次不算新裁定
    st = {}
    assert S.plan([_rc()], [_supp(root=None)], stats=st, recheck_batch_ok=ok) == [] and st["supp_root_kept"] == 1
    assert S.plan([_rc()], [_supp()], recheck_batch_ok=lambda b: False) == []      # 放行批闸照旧


def test_load_events_carries_channel_and_supplement_root_time():
    import sqlite3
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE text_decision (ws, id, u, ts, batch, level, cell_key, unit, kind, value, submitted_by, confirmed_by, confirmed, extra)")
    add = lambda i, ts, extra: c.execute("INSERT INTO text_decision VALUES ('w',?,9,?,'b','ai','36:5:1:1','cell','confirm','漢','x','auto',1,?)",   # noqa: E731
                                         (i, ts, json.dumps(extra, ensure_ascii=False)))
    base = {"basis": "user_rule", "basis_class": "用户定口径", "_ev": {"actor": "model", "p": {"v": "confirm", "shape": "漢", "level": "ai", "by": "basis-supplement/x", "channel": "script"}}}
    add("orig", "2026-12-29T02:12:21Z", {**base, "_ev": {**base["_ev"], "p": {**base["_ev"]["p"], "by": "s", "channel": "cell_file"}}})
    add("sup", "2026-12-29T03:05:25Z", {**base, "supplement_of": "orig"})
    got = {e["id"]: e for e in S.load_events(c, "w", [9])}
    assert got["sup"]["chn"] == "script" and got["sup"]["root_ts"] == "2026-12-29T02:12:21Z"
