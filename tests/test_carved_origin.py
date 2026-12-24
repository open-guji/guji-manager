from guji_manager.carved_origin import classify_event, origin_for_candidate
from guji_manager.release_write_guard import carved_form_problem

ME = "member:KPMPK8HK"


def ev(**kw):
    p = {"level": "human", "by": ME, "shape": "擊"}
    ex = kw.pop("extra", {})
    return {"p": p, "extra": ex, **kw}


def test_classes():
    assert classify_event(ev(extra={"cluster": "c1"}))[0] == "cluster_pick"
    assert classify_event(ev(extra={"dwell_ms": 1800}))[0] == "card_self_judged"
    assert classify_event(ev())[0] is None                                                  # 无任何痕迹：可能默认写入
    assert classify_event(ev(extra={"dwell_ms": 0}))[0] is None
    assert classify_event(ev(extra={"cluster": "c1"}), key=("03", 5), requery={("03", 5)})[0] is None   # 待重问的疑错格
    assert classify_event(None)[0] is None
    assert classify_event(ev(voided=True, extra={"cluster": "c1"}))[0] is None
    assert classify_event({"p": {"level": "ai", "by": ME}, "extra": {"cluster": "c"}})[0] is None
    assert classify_event({"p": {"level": "human", "by": "anon:zzz"}, "extra": {"cluster": "c"}})[0] is None   # 不是用户本人


def test_anchor_replay():
    orig = ev(extra={"cluster": "c1"})
    store = {"o1": orig}
    rp = ev(extra={"replay_of": "o1"})
    assert classify_event(rp, event_of=store.get)[0] == "anchor_replay_same_char"
    assert classify_event(ev(extra={"replay_of": "nope"}), event_of=store.get)[0] is None            # 查不到原事件
    assert classify_event(rp, event_of=None)[0] is None
    bad = ev(extra={"replay_of": "o1"}); bad["p"]["shape"] = "撃"
    assert classify_event(bad, event_of=store.get)[0] is None                                       # 重落锚后换了字
    store["o2"] = ev()                                                                              # 原事件自己就是默认写入
    assert classify_event(ev(extra={"replay_of": "o2"}), event_of=store.get)[0] is None


def test_origin_for_candidate_feeds_gate():
    adm = {"c1": {"provenance": "human", "evidence": {"level": "human", "event": "e1", "u": 7, "book": "03"}, "u": 7}}
    evs = {"e1": ev(extra={"cluster": "k"})}
    got = origin_for_candidate("c1", admission_of=adm.get, event_of=evs.get)
    assert got["cand_origin"]["how"] == "cluster_pick" and got["cand_u"] == 7 and got["cand_id"] == "c1"
    base = {"shape": "擊", "lib1": "擊", "vision": "擊", "lib1_ref_only": False, "lib_gap": 0.05, "u": 8}
    assert carved_form_problem({**base, **got}) is None
    assert carved_form_problem({**base, **got, "u": 7})                                             # 刻例就是本格
    # 来路查不清 → 不给 cand_origin → 闸待审
    evs["e1"] = ev()
    got2 = origin_for_candidate("c1", admission_of=adm.get, event_of=evs.get)
    assert "cand_origin" not in got2 and carved_form_problem({**base, **got2})
    # 库里不是 human 来路
    adm["c1"]["provenance"] = "auto"
    assert "cand_origin" not in origin_for_candidate("c1", admission_of=adm.get, event_of=evs.get)
    assert origin_for_candidate(None, admission_of=adm.get, event_of=evs.get) == {}
    assert origin_for_candidate("zz", admission_of=adm.get, event_of=evs.get) == {}


def test_candidate_retired_from_current_lib():
    adm = {"c1": {"provenance": "human", "evidence": {"level": "human", "event": "e1", "u": 7}, "u": 7}}
    evs = {"e1": ev(extra={"cluster": "k"})}
    assert origin_for_candidate("c1", admission_of=adm.get, event_of=evs.get, in_current_lib=lambda i: False) == {}
    assert origin_for_candidate("c1", admission_of=adm.get, event_of=evs.get, in_current_lib=lambda i: True)["cand_origin"]["how"] == "cluster_pick"


def test_db_shaped_rows_match_cv0_trial(monkeypatch):
    """库里 text_decision 行的真实形状（CV0 12-24 试跑核过）：source=cluster_judge／整簇点选批名／web_vote 算本人；网格卡、逐格复核页、机器级不算。"""
    monkeypatch.setenv("GUJI_OWNER_IDS", "Sheldon")
    def row(**kw):
        return {"level": "human", "submitted_by": "Sheldon", "source": "", "batch": "", "value": "擊", "extra": {}, **kw}
    assert classify_event(row(source="cluster_judge"))[0] == "cluster_pick"
    assert classify_event(row(batch="cluster2-1223-a"))[0] == "cluster_pick"
    assert classify_event(row(extra={"selection": "整簇点选"}))[0] == "cluster_pick"
    assert classify_event(row(source="web_vote"))[0] == "card_self_judged"
    assert classify_event(row(source="cold_start_char_card", batch="H-cold-sj-1115q"))[0] is None       # 字格网格卡
    assert classify_event(row(batch="char-review-1"))[0] is None
    assert classify_event(row(level="machine", submitted_by="model", source="witness3"))[0] is None
    assert classify_event(row(source="cluster_judge"), inst_char="撃")[0] is None                       # 来源事件写的字与刻例标的字不同
    assert classify_event(row(source="cluster_judge", submitted_by="anon:zzz"))[0] is None
    monkeypatch.delenv("GUJI_OWNER_IDS")
    assert classify_event(row(source="cluster_judge"))[0] is None                                       # 没配本人账号：不认
