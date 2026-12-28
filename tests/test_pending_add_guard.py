"""条目写入层（ItemStore.add）默认拦「已有人答过又没写重开理由」的 ask_again 复审卡（GM2 12-27，0.8.199）。
13 张实例：汉书 988g89tszv 36／51 册 12-25 用 pending add 开的 recheck+ask_again 卡，同格 12-24／12-23 已有用户人裁。"""
import json
import pytest

from guji_manager.review import pending_items as P

ANSWERED = {"kind": "confirm", "value": "𢿙", "ts": "2026-12-24T20:15:00Z"}
# (册, u, 格号, 已答字)：取自 汉书未上站册-重复卡与已有人裁卡-1227.tsv（ai-team domain/GM/GM4/数据驱动-1227/）
CASES = [("36", 1516, "8:6:20a"), ("36", 2894, "14:4:8"), ("36", 20006, "95:7:7"), ("36", 1454, "8:4:8"), ("36", 5229, "25:1:12b"),
         ("36", 1975, "10:2:9b"), ("36", 1014, "6:7:5b"), ("51", 4232, "24:1:11"), ("51", 18889, "99:2:8"), ("51", 3976, "22:8:20"),
         ("51", 30575, "158:4:16"), ("51", 7215, "40:1:5"), ("51", 6549, "36:6:21")]


def _store(tmp_path, vol="36"):
    data = tmp_path / "ws"
    (data / "feedback" / "lists" / "pending" / "988g89tszv").mkdir(parents=True)
    return P.ItemStore.open(data, "988g89tszv", vol)


def _ask(**kw):
    return {"recheck": True, "pending_reason": "recheck", "recheck_intent": "ask_again", **kw}


@pytest.mark.parametrize("vol,u,cell", CASES)
def test_thirteen_cards_refused_without_reason(tmp_path, vol, u, cell):
    P.set_answer_source(lambda data, tid, ch, us: {x: ANSWERED for x in us})
    st = _store(tmp_path, vol)
    with pytest.raises(P.ReopenRefused):
        st.add(cell, _ask(), by="t", src="human:t", u=u)
    assert not st.pending                      # 一行都没写


def test_reason_or_verify_landed_passes(tmp_path):
    P.set_answer_source(lambda data, tid, ch, us: {x: ANSWERED for x in us})
    st = _store(tmp_path)
    st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516, reopen_reason="有新依据")
    st.add("14:4:8", {"recheck": True, "recheck_intent": "verify_landed"}, by="t", src="human:t", u=2894)
    assert len(st.pending) == 2


def test_unanswered_and_plain_cards_pass(tmp_path):
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516)
    st.add("14:4:8", {"pending_reason": "ref_ocr_diff"}, by="t", src="pipeline", u=2894)   # 普通卡不走这道
    assert len(st.pending) == 2


def test_unreadable_answers_refuse(tmp_path):
    def boom(*a):
        raise RuntimeError("读不到")
    P.set_answer_source(boom)
    st = _store(tmp_path)
    with pytest.raises(P.ReopenRefused, match="读不到"):
        st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516)


def test_batch_skips_only_refused_and_fetches_once_per_vol(tmp_path):
    calls = []

    def src(data, tid, ch, us):
        calls.append(sorted(us))
        return {u: ANSWERED for u in us if u in (1516, 20006)}
    P.set_answer_source(src)
    st = _store(tmp_path)
    cells = [("8:6:20a", 1516), ("14:4:8", 2894), ("95:7:7", 20006), ("8:4:8", 1454)]
    st.prefetch_answers([u for _c, u in cells])
    n_ok = n_skip = 0
    for c, u in cells:
        try:
            st.add(c, _ask(), by="t", src="human:t", u=u)
            n_ok += 1
        except P.ReopenRefused:
            n_skip += 1
    assert (n_ok, n_skip) == (2, 2) and calls == [[1454, 1516, 2894, 20006]]     # 只取了一次，没逐张查库


def test_updating_open_card_not_blocked_and_reason_saved(tmp_path):
    """同步作业更新已经开着的卡不拦；重开带理由时理由随卡存下来（审计）。"""
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516)
    P.set_answer_source(lambda data, tid, ch, us: {x: ANSWERED for x in us})     # 之后这格有了人裁
    st.add("8:6:20a", _ask(note="补候选"), by="t", src="human:t", u=1516)          # 已开着：只是更新，不拦
    r = st.add("14:4:8", _ask(), by="t", src="human:t", u=2894, reopen_reason="有新依据")
    assert r["doc"]["reopen_reason"] == "有新依据"
    st._answered.clear()                # 缓存只在一个进程的一批开卡里有效；这里换了数据，清掉
    first = st.find("8:6:20a")[0]
    st.put(first, op="resolve", by="t", why="", state="resolved", doc=first["doc"])     # 关掉后再重开 → 要拦
    with pytest.raises(P.ReopenRefused):
        st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516)


# ---- 0.8.199：检查收口到 put，add 以外的开卡入口也管到（GM4 复核意见 20:46Z） ----
def _answered():
    P.set_answer_source(lambda data, tid, ch, us: {x: ANSWERED for x in us})


def test_restore_withdrawn_recheck_card_refused(tmp_path):
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    r = st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516)
    st.withdraw(r["id"], by="t")
    _answered(); st._answered.clear()
    with pytest.raises(P.ReopenRefused):
        st.restore(r["id"], by="t")
    assert st.items[r["id"]]["state"] == "withdrawn"           # 没被放回


def test_reconcile_new_recheck_card_skipped_not_whole_batch(tmp_path):
    _answered()
    st = _store(tmp_path)
    cells = [{"cell": "8:6:20a", "why": ["x"], "recheck": True, "recheck_intent": "ask_again", "u": 1516},
             {"cell": "9:1:1", "why": ["x"]}]                    # 普通卡不走检查
    res = P.reconcile(st, cells, src="import:t", by="t", us={"8:6:20a": 1516, "9:1:1": 77})
    assert res.get("被拦（已有人答过）") == ["8:6:20a"] and "9:1:1" in res["开"]
    assert [r["cell"] for r in st.items.values()] == ["9:1:1"]


def test_remap_move_and_repair_reopen_exempt(tmp_path):
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    r = st.add("8:6:20a", _ask(), by="t", src="human:t", u=1516)
    _answered(); st._answered.clear()
    plan = {"move": [(r, "8:6:21")], "done": [], "conflict": [], "no_u": [], "retired": [], "same": 0}
    assert P.apply_remap(st, plan, by="t")                     # 同一张卡挪格不是新问
    st.put(st.items[r["id"]], op="machine:restore-resolved", by="t", state="open")      # land.repair_reopened 还原放行


def test_prior_alone_is_not_a_reason(tmp_path):
    """复审清单（land_enrich.read_recheck）会自动写 doc.prior：只带 prior 的卡必须被拦（GM4 22:03Z）。"""
    _answered()
    st = _store(tmp_path)
    with pytest.raises(P.ReopenRefused):
        st.add("8:6:20a", _ask(prior={"c": "𢿙", "id": "evt1"}), by="t", src="list:recheck", u=1516)


def test_reopen_cause_cannot_be_self_filled(tmp_path):
    _answered()
    st = _store(tmp_path)
    with pytest.raises(P.ReopenRefused):
        st.add("8:6:20a", _ask(reopen_cause="image_changed"), by="t", src="x", u=1516)
    with pytest.raises(P.ReopenRefused):
        st.add("8:6:20a", _ask(), by="t", src="x", u=1516, _cause="随便写")


def test_internal_cause_passes_and_is_stored(tmp_path):
    _answered()
    st = _store(tmp_path)
    r = st.add("8:6:20a", _ask(), by="t", src="u-migrate", u=1516, _cause="u_migrate_voided")
    assert r["doc"]["reopen_cause"] == "u_migrate_voided"


def test_recheck_list_reason_column(tmp_path):
    from guji_manager import land_enrich as E
    f = tmp_path / "r.tsv"
    f.write_text("8:6:20a\t说明\tevt1\t𢿙\t2026-12-24\t图换了\n9:1:1\t说明\tevt2\tx\t2026-12-24\n", encoding="utf-8")
    rc = E.read_recheck(f, "988g89tszv")
    assert rc["8:6:20a"]["reopen_reason"] == "图换了" and "reopen_reason" not in rc["9:1:1"]
    _answered()
    st = _store(tmp_path)
    st.add("8:6:20a", _ask(**rc["8:6:20a"]), by="t", src="list:recheck", u=1516)             # 有理由放行
    with pytest.raises(P.ReopenRefused):
        st.add("9:1:1", _ask(**rc["9:1:1"]), by="t", src="list:recheck", u=1516)             # 没理由、只带 prior：拦


def test_reconcile_image_changed_reopen_passes(tmp_path):
    """reconcile 里「已裁的格因图真变重开」自己写 reopen_cause，放行。"""
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    r = st.add("8:6:20a", {"pending_reason": "x"}, by="t", src="pipeline", u=1516, fp="a")
    st.put(r, op="resolve", by="t", state="resolved", doc=r["doc"], event="evt1")
    _answered(); st._answered.clear()
    res = P.reconcile(st, [{"cell": "8:6:20a", "why": ["x"], "u": 1516}], src="import:t", by="t", us={"8:6:20a": 1516}, fps={"8:6:20a": "b"})
    it = [x for x in st.items.values() if x["cell"] == "8:6:20a"][0]
    assert not res["被拦（已有人答过）"] and it["state"] == "open" and it["doc"].get("reopen_cause") == "image_changed"


def test_u_migrate_add_recheck_merge_into_resolved_passes_with_cause(tmp_path):
    """u_migrate 自己写 reopen_cause=u_migrate_voided（人裁挂的 u 作废了，这就是重问理由），并盖 reopen_at。"""
    from guji_manager import u_migrate as UM
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    r = st.add("8:6:20a", {"pending_reason": "x"}, by="t", src="pipeline", u=1516)
    st.put(r, op="resolve", by="t", state="resolved", doc=r["doc"])
    _answered(); st._answered.clear()
    x = UM.add_recheck(st, "8:6:20a", {"recheck": True, "pending_reason": "recheck"}, u=1516, now_char="x", by="t", src="u-migrate")
    assert x["state"] == "open" and x["doc"]["reopen_cause"] == "u_migrate_voided" and x["doc"]["reopen_at"]


# ---- GM4 12-28 01:33Z 三处 ----
def _resolve(st, r):
    return st.put(st.items[r["id"]], op="resolve", by="t", state="resolved", doc={**st.items[r["id"]]["doc"], "review": "human"})


def test_reason_is_cleared_on_resolve_and_old_reason_does_not_last_forever(tmp_path):
    """① 用户答完关卡后：理由清掉；restore／对账重开时旧理由不放行。"""
    P.set_answer_source(lambda data, tid, ch, us: {})
    st = _store(tmp_path)
    r = st.add("8:6:20a", _ask(), by="t", src="x", u=1516, reopen_reason="图换了")      # 没人答过，放行，理由盖时间
    assert r["doc"]["reopen_reason"] == "图换了" and r["doc"]["reopen_at"]
    st.withdraw(r["id"], by="t")
    r2 = _resolve(st, st.items[r["id"]]) if False else st.items[r["id"]]
    # 用户之后作答（晚于理由时间）→ 旧理由不算，restore 被拦
    P.set_answer_source(lambda data, tid, ch, us: {x: {**ANSWERED, "ts": "2999-01-01T00:00:00Z"} for x in us}); st._answered.clear()
    with pytest.raises(P.ReopenRefused):
        st.restore(r["id"], by="t")
    # 关卡后理由被清
    st2 = _store(tmp_path / "b")
    P.set_answer_source(lambda data, tid, ch, us: {})
    q = st2.add("8:6:21", _ask(), by="t", src="x", u=1517, reopen_reason="图换了")
    z = _resolve(st2, q)
    assert not any(k in z["doc"] for k in ("reopen_reason", "reopen_prior", "reopen_cause", "reopen_at"))


def test_cause_stripped_at_put_entry(tmp_path):
    """② put／reconcile 的调用方（cv 产物、merge_recheck）带的 reopen_cause 一律剥掉，只有 _cause 能写。"""
    _answered()
    st = _store(tmp_path)
    with pytest.raises(P.ReopenRefused):
        st.put(None, op="open", by="t", id="pi_x", cell="8:6:20a", state="open", u=1516, src="x",
               doc=_ask(reopen_cause="image_changed", reopen_at="2999-01-01T00:00:00Z"))
    res = P.reconcile(st, [{"cell": "8:6:20a", "why": ["x"], "recheck": True, "recheck_intent": "ask_again", "reopen_cause": "image_changed", "u": 1516}],
                      src="import:t", by="t", us={"8:6:20a": 1516})
    assert res[P.BLOCKED_KEY] == ["8:6:20a"]


def test_blocked_cells_visible_in_summarize():
    from guji_manager import land as LD
    res = {k: [] for k in LD.CHANGE_KEYS} | {"不变": 3, "changed": False, P.BLOCKED_KEY: ["8:6:20a", "9:1:1"]}
    assert "被拦" in LD.summarize(res) and "2 格" in LD.summarize(res)


def test_same_second_and_missing_ts(tmp_path):
    """作答与重开理由同一秒不误拦；作答缺时间有理由就放行；旧理由早于作答仍拦。"""
    st = _store(tmp_path)
    P.set_answer_source(lambda data, tid, ch, us: {x: {**ANSWERED, "ts": "2026-12-28T01:00:00Z"} for x in us})
    doc = _ask(reopen_reason="图换了", reopen_at="2026-12-28T01:00:00Z")
    st._guard_reopen("8:6:20a", doc, 1516, None)                       # 同一秒：放
    with pytest.raises(P.ReopenRefused):
        st._guard_reopen("8:6:20a", {**doc, "reopen_at": "2026-12-28T00:59:59Z"}, 1516, None)
    st._answered.clear()
    P.set_answer_source(lambda data, tid, ch, us: {x: {**ANSWERED, "ts": ""} for x in us})
    st._guard_reopen("8:6:20a", doc, 1516, None)                       # 缺时间：有理由就放


def test_reopen_blocked_metric_row_and_failure_nonfatal():
    from guji_manager.review import reopen_metrics as RM
    got = []
    RM.set_sink(got.append)
    assert RM.write("988g89tszv", "36", {P.BLOCKED_KEY: ["8:6:20a", "9:1:1"]})
    assert RM.write("988g89tszv", "37", {P.BLOCKED_KEY: []})                 # 跑了但 0 张：也写
    r = got[0]
    assert r[:4] == ("988g89tszv", "36", "review", "reopen_blocked") and r[5] == 2 and r[7] == "pending-reconcile"
    assert json.loads(r[9])["cells"] == ["8:6:20a", "9:1:1"] and got[1][5] == 0

    def boom(_):
        raise RuntimeError("D1 不通")
    RM.set_sink(boom)
    assert RM.write("988g89tszv", "36", {}) is False                         # 写失败只告警、不抛


def test_swap_pending_counts_rows(monkeypatch):
    from guji_manager.review import reopen_metrics as RM
    from guji_manager.swap import pending_counts as PC
    got = []
    RM.set_sink(got.append)
    PC.record("988g89tszv", "36", "before", 120)
    PC.record("988g89tszv", "36", "after", None)                      # 没量到：记缺，不写 0
    assert got[0][3] == "swap_pending_before" and got[0][5] == 120 and got[0][8] is None
    assert got[1][3] == "swap_pending_after" and got[1][5] is None and got[1][8] == "缺"
