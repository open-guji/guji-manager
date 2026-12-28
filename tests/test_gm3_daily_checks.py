import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools" / "dianjiao"))
import gm3_daily_checks as D  # noqa: E402
from guji_manager import prov as P  # noqa: E402

TS = "2026-12-27T00:00:00Z"


def test_fake_human_new_vs_old():
    rows = [{"kind": "confirm", "level": "human", "submitted_by": "claude-x", "u": 1, "book": "01", "ts": "2026-12-01T00:00:00Z"},
            {"kind": "confirm", "level": "human", "submitted_by": "claude-x", "u": 2, "book": "01", "ts": "2026-12-26T00:00:00Z"},
            {"kind": "confirm", "level": "human", "submitted_by": "sheldon", "u": 3, "book": "01", "ts": "2026-12-26T00:00:00Z"}]
    a, b = D.fake_human("w", rows, TS)
    assert a["value"] == 2 and b["value"] == 1


def test_u_integrity_book_mismatch():
    rows = [{"u": 1, "book": "02", "cell_key": "02:1:1:1"}, {"u": 2, "book": "03", "cell_key": "02:1:1:2"}, {"u": 1, "book": "03", "cell_key": "03:1:1:1"}]
    a, b = D.u_integrity("w", rows, TS)
    assert a["value"] == 1 and b["value"] == 1


def test_human_conservation():
    cur, prev = {"1|1"}, {"1|1", "1|2", "1|3"}
    r = D.human_conservation("w", cur, prev, {"1|3"}, TS)[1]
    assert r["value"] == 1 and r["detail"]["cells"] == ["1|2"]
    r0 = D.human_conservation("w", cur, None, set(), TS)[1]
    assert r0["value"] is None and r0["quality"] == "MISSING"


def test_prov_missing_and_check():
    good = P.build_prov([P.src("wenyi", "已", indep=True)], by="model", blind=None, view="text", cands="己已巳")
    assert P.check_prov(good) == []
    assert P.check_prov({"v": 1, "src": [{"k": "wenyi"}], "review": {"by": "model", "view": "text"}})   # 缺 indep、缺 blind
    rows = [{"kind": "confirm", "level": "ai", "u": i, "cell_key": f"1:{i}:1:1", "value": "已", "ts": "2026-12-28T00:00:00Z", "extra": {"batch": "b", **({"prov": good} if i < 3 else {})}} for i in range(10)]
    r = D.prov_missing("w", rows, "2026-12-27", TS)[0]
    assert r["value"] == 0.7 and r["detail"]["missing"] == 7
    assert D.prov_missing("w", rows, None, TS)[0]["value"] is None


def test_void_archive_parses_json_extra():
    v = [{"row": {"kind": "confirm", "level": "ai", "batch": "b", "u": 1, "book": "01", "extra": '{"batch": "b"}'}, "restored_at": None},
         {"row": {"kind": "confirm", "level": "ai", "batch": "c", "u": 2, "book": "01", "extra": "{}"}, "restored_at": "2026-12-27"}]
    assert len(D.void_archive(v)) == 1


def test_scada_watch_stale_and_ok():
    import scada_watch as W
    from datetime import datetime, timezone
    now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
    f = lambda t, c: {"status": "completed", "conclusion": c, "created_at": t, "updated_at": t}
    bad = [f("2026-12-27T07:00:00Z", "failure"), f("2026-12-27T06:00:00Z", "failure"), f("2026-12-25T12:00:00Z", "success")]
    e = W.evaluate(bad, now)
    assert e["stale"] and e["streak"] == 2 and e["age_h"] > 40
    ok = [f("2026-12-27T07:30:00Z", "success")]
    assert not W.evaluate(ok, now)["stale"]
    assert W.evaluate([], now)["stale"]


def test_prov_reaches_decision_row_extra_and_cands_flatten():
    """payload.prov 经 cv event_dict_to_row 落在决定行 extra.prov（payload 里非搬移键都进 extra 顶层）；候选串展平成单字。"""
    from guji_manager.feedback import majority as M
    from open_guji_cv.core.decision_rows import event_dict_to_row
    row = {"cell": "01:1:1:1", "u": 5, "group": "g", "ref": "已", "machine": "已", "cand": "己已巳", "ctx": {"left": "甲", "right": "乙"}}
    ev = M.build_event(row, "已", {"已": 3}, batch="b", seq=1, source_rev=1, release=True)
    r = event_dict_to_row(ev.model_dump() if hasattr(ev, "model_dump") else ev.dict(), "w")
    p = r["extra"]["prov"]
    assert P.check_prov(p) == [] and p["cands"] == ["己", "已", "巳"]


def test_scada_watch_manifest_age_and_heartbeat():
    import scada_watch as W
    from datetime import datetime, timezone
    now = datetime(2026, 12, 27, 8, 0, tzinfo=timezone.utc)
    assert W.manifest_age(now, "k", fetch=lambda: {"generated_at": "2026-12-27T04:00:00Z"}) == 4.0
    assert W.manifest_age(now, "k", fetch=lambda: 1 / 0) is None
    ev = {"age_h": 0.1, "streak": 0, "stale": False, "last_success": "x", "last_run": "x"}
    tags = [r["tag"] for r in W.rows(ev, "2026-12-27T08:00:00Z", {}, 4.0)]
    assert "SYS.SCADA.ALL.GM3W.MANIFEST_AGE_H" in tags and "SYS.SCADA.ALL.GM3W.WATCH_HEARTBEAT" in tags


def test_gold_excluded_only_unproven_model_tier_rows():
    from guji_manager.human_prov import gold_excluded as G
    base = {"level": "human", "kind": "confirm", "batch": "b", "note": "", "source": ""}
    assert G({**base, "submitted_by": "sheldon"}) is None                       # 真人账号不动
    assert G({**base, "submitted_by": "claude-A24", "note": "sheldon 10-24 看图确认"}).startswith("A2")   # 文字声称，无消息号
    assert G({**base, "submitted_by": "claude-A24", "note": "用户批准 cmsg_01ABCDEFGH"}) is None            # 有消息号
    assert G({**base, "submitted_by": "model", "batch": "H-mojibake-fix-1"}).startswith("M")
    assert G({**base, "submitted_by": "claude-newchar-review", "extra": {"via": "newchar_review"}}).startswith("P")
    assert G({**base, "submitted_by": "model"}).startswith("U")
    assert G({**base, "level": "ai", "submitted_by": "model"}) is None          # 只管 human 行


def test_land_due_only_drops_unreviewed_and_diff(monkeypatch):
    import gm3_metrics_nightly as nt
    import guji_manager.ai_hold as H
    monkeypatch.setattr(H, "held_vols", lambda ws: set())
    monkeypatch.setattr(H, "is_reviewed", lambda ws, b: b == "ok")
    import guji_manager.ops.ai_gap_daily as G
    monkeypatch.setattr(G, "_stop", lambda ws: (set(), set()))
    g = lambda why, b: {"cell_key": "01:5:1:1", "u": 1, "why": why, "batch": b}
    vols = {"01": {"gaps": [g("blank_fill_ok", "ok"), g("blank_fill_ok", "no"), g("diff_other", "ok")], "landed_ids": []}}
    out, dropped = nt.due_only("w", vols)
    assert len(out["01"]["gaps"]) == 1 and dropped == 2


def test_gold_excluded_nonclick_table():
    from guji_manager import human_prov as H
    H._NC = {("w", "1", "9", "zizhai/kan-merge"): "只有整批同意·用户定规则"}
    try:
        row = {"ws": "w", "book": "001", "u": 9, "level": "human", "submitted_by": "zizhai/kan-merge"}
        assert H.gold_excluded(row).startswith("N")
        assert H.gold_excluded({**row, "u": 10}) is None
    finally:
        H._NC = None


def test_user_ruling_rows_counts_only_owner_non_posmismatch(monkeypatch):
    import sys, types
    import gm3_metrics_nightly as N
    g = lambda u, why, tier="本人", ts="2026-12-01T00:00:00Z": {"u": u, "cell_key": f"01:1:1:{u}", "human": "王", "text": "玉", "why": why, "tier": tier, "ts": ts}
    fake = {"vols": {"01": {"tier_本人": 5, "gaps": [g(1, "diff_later_ai"), g(2, "diff_pos_mismatch"), g(3, "diff_other", "不明"), g(4, "diff_other")]}}}
    mod = types.ModuleType("guji_manager.decision_ai_gap")
    mod.human_census = lambda ws, root=None: fake
    mod.human_tier = lambda r: "本人"
    monkeypatch.setitem(sys.modules, "guji_manager.decision_ai_gap", mod)
    dcm = types.ModuleType("guji_manager.decisions_client")
    dcm.DecisionsClient = lambda: None
    monkeypatch.setitem(sys.modules, "guji_manager.decisions_client", dcm)
    later = [{"book": "01", "u": 4, "kind": "unrec", "ts": "2026-12-26T00:00:00Z", "submitted_by": "sheldon"}]
    monkeypatch.setattr(N, "pull_human_all", lambda c, ws, sleep_s=0: later)
    out = N.user_ruling_rows("w", "2026-12-27T00:00:00Z", Path("."))
    assert out[0]["value"] == 1 and out[1]["value"] == 1 and out[0]["n"] == 5     # u1 被 AI 盖；u2 错位、u3 非本人、u4 后有 unrec 都不算
    assert out[0]["detail"]["skipped"]["pos_mismatch"] == 1


def test_user_ruling_known_splits_list_and_keys_by_ws_vol_u(monkeypatch):
    import sys, types
    import gm3_metrics_nightly as N
    rows = [{"机制": "user_ruling_known", "ws": "w1", "覆盖对象": "020:16526,020:17506, 20:18063", "到期": "2999-01-01", "键": "EX-1", "原因": "x"},
            {"机制": "user_ruling_known", "ws": "w2", "覆盖对象": "104:9749", "到期": "2999-01-01", "键": "EX-2", "原因": "x"},
            {"机制": "user_ruling_known", "ws": "w1", "覆盖对象": "104:1", "到期": "2000-01-01", "键": "EX-3", "原因": "过期"}]
    ar = types.ModuleType("guji_manager.account_registry")
    ar.mechanisms = lambda: rows
    monkeypatch.setitem(sys.modules, "guji_manager.account_registry", ar)
    import guji_manager
    monkeypatch.setattr(guji_manager, "account_registry", ar, raising=False)
    k = N.user_ruling_known("w1")
    assert set(k) == {("20", "16526"), ("20", "17506"), ("20", "18063")}      # 拆列表、册去前导 0、按 ws 分开、过期不算
    assert ("104", "9749") not in k and set(N.user_ruling_known("w2")) == {("104", "9749")}


def test_whole_batch_not_gold_not_owner_click():
    from guji_manager import human_prov as H
    r = {"level": "human", "submitted_by": "anon:sheldon", "batch": "H-ZM-artifact-fgh-1225b", "extra": {}}
    assert H.gold_excluded(r).startswith("W")
    assert H.gold_excluded({**r, "batch": "H-other"}) is None


def test_fetch_book_config_drops_skeleton_state(tmp_path, monkeypatch):
    import json, sys, types
    import gm3_metrics_nightly as N
    d = tmp_path / "data-home" / "main" / "w"
    d.mkdir(parents=True)
    (d / "x.yaml").write_text("a")
    (d / ".central-state.json").write_text(json.dumps({"base": {}, "land_web_skeleton": True}))
    cli = types.ModuleType("guji_manager.cli_db")
    cli.only_workspace = lambda *a, **k: None
    monkeypatch.setitem(sys.modules, "guji_manager.cli_db", cli)
    N.fetch_book_config("w", tmp_path)
    assert not (d / "x.yaml").exists()      # 骨架清过基线的缓存目录被删，重拉


def test_pending_no_reason_rows(monkeypatch):
    import sys, types
    import gm3_metrics_nightly as N
    calls = []
    class LW:
        @staticmethod
        def _d1(): return None
        @staticmethod
        def q(db, sql, params=()):
            calls.append(sql)
            if sql.startswith("SELECT count"):
                return [{"n": 50}]
            return [{"vol": "07", "item_id": "a"}, {"vol": "07", "item_id": "b"}, {"vol": "08", "item_id": "c"}] if params[0] == "w1" else []
    import guji_manager
    monkeypatch.setattr(guji_manager, "land_web", LW, raising=False)
    monkeypatch.setitem(sys.modules, "guji_manager.land_web", LW)
    out = N.pending_no_reason_rows("2026-12-27T00:00:00Z", ["w1", "w2"])
    assert out[0]["value"] == 3 and out[0]["detail"]["by_vol"] == {"07": 2, "08": 1} and out[1]["value"] == 0
    assert not any("recheck" in c for c in calls)


def test_ai_ow_held_rows(monkeypatch):
    import sys
    import gm3_metrics_nightly as N
    class LW:
        @staticmethod
        def _d1(): return None
        @staticmethod
        def q(db, sql, params=()):
            assert "script:ai-ow-held" in sql
            return [{"n": 4 if params[0] == "w1" else 0}]
    monkeypatch.setitem(sys.modules, "guji_manager.land_web", LW)
    import guji_manager
    monkeypatch.setattr(guji_manager, "land_web", LW, raising=False)
    out = N.ai_ow_held_rows("t", ["w1", "w2"])
    assert [r["value"] for r in out] == [4, 0] and out[0]["tag"].endswith("AI_OW_HELD_N")


def test_require_book_config_missing(tmp_path, monkeypatch):
    import pytest
    import gm3_metrics_nightly as N
    monkeypatch.setattr(N, "fetch_book_config", lambda ws, state, home="data-home": None)
    with pytest.raises(RuntimeError, match="书配置目录缺失"):
        N.require_book_config("w1", tmp_path)
    (tmp_path / "d" / "books").mkdir(parents=True)
    monkeypatch.setattr(N, "fetch_book_config", lambda ws, state, home="data-home": str(tmp_path / "d"))
    with pytest.raises(RuntimeError, match="一个 yaml 都没有"):
        N.require_book_config("w1", tmp_path)
    (tmp_path / "d" / "books" / "1.yaml").write_text("x: 1")      # 只有 books/、没有 config/（脉经）也算拉到了
    assert N.require_book_config("w1", tmp_path) == str(tmp_path / "d")


def test_mixed_undecidable_and_reading():
    import gm3_metrics_nightly as N
    assert N.mixed_undecidable([{"extra": {}}], "己", "已") is True               # 混用字组、无 reading：判不了
    assert N.mixed_undecidable([{"extra": {"reading": "已"}}], "己", "已") is False   # 有 reading：走 reading_same
    assert N.mixed_undecidable([{"extra": {}}], "鎮", "鎭") is False                # 不在混用字组
    assert N.mixed_undecidable([{"extra": {}}], "己", "己") is False
    assert N.reading_same([{"extra": {"reading": "已"}}], "已") and not N.reading_same([{"extra": {"reading": "巳"}}], "已")


def test_mixed_noreading_three_cells():
    import gm3_metrics_nightly as N
    def r(book, u, val, reading=None, ts="1"):
        return {"book": book, "u": u, "kind": "confirm", "value": val, "ts": ts, "cell_key": f"{book}:1:1:1", "extra": {"reading": reading} if reading else {}}
    rows = [r("036", 5314, "巳"), r("16", 18244, "巳"), r("16", 13114, "巳"),   # 值等于书文也算判不了（没有 reading）
            r("16", 1, "巳", reading="己"), r("16", 2, "鎮"), r("16", 3, "巳", ts="1"), r("16", 3, "巳", reading="巳", ts="0")]
    out = N.mixed_noreading(rows, lambda x: True)
    assert [(c[0], c[1]) for c in out] == [("16", 13114), ("16", 18244), ("36", 5314)]


def test_no_ref_seg_rows(tmp_path, monkeypatch):
    import json, sys
    import gm3_metrics_nightly as N
    def ev(u, pl, ts="1"):
        return {"book": "01", "u": u, "ts": ts, "extra": {"_ev": {"p": pl}}}
    rows = [ev(1, {"group": "g", "gate": "[no_ref_seg] 缺参校", "gate_code": "no_ref_seg"}), ev(2, {"group": "g", "gate": "by_cell", "admit_ok": True}),
            ev(3, {"group": "g", "admit_ok": True})]          # 3＝旧事件没有 gate 字段
    (tmp_path / "w1.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    class LW:
        @staticmethod
        def _d1(): return None
        @staticmethod
        def ws_of(db, w): return w
        @staticmethod
        def open_cards(db, w, us): return {}
        @staticmethod
        def _vnorm(v): return str(v).lstrip("0")
    monkeypatch.setitem(sys.modules, "guji_manager.land_web", LW)
    import guji_manager
    monkeypatch.setattr(guji_manager, "land_web", LW, raising=False)
    out = {r["tag"].split(".")[-1]: r["value"] for r in N.no_ref_seg_rows("w1", "t", tmp_path)}
    assert out == {"NO_REF_SEG_GATED_N": 1, "NO_REF_SEG_NO_CARD_N": 1, "NO_REF_SEG_UNKNOWN_N": 1}


def test_ref_cover_rows_expiry_labels_and_sig():
    import gm3_metrics_nightly as N
    import json
    from pathlib import Path
    import guji_manager
    allreg = json.loads((Path(guji_manager.__file__).parent / "config" / "ref_coverage.json").read_text(encoding="utf-8"))["books"]
    reg = allreg["99k3i35yww"]["packs"]
    same = lambda vol, ws=None: allreg[ws]["packs"][vol]["label"]               # 标签没变＝同一个包，不下载
    rows = N.ref_cover_rows("t", "2027-01-24", main_label=same, pack_sig=lambda *a: 1 / 0)
    b = {r["tag"].split(".")[-1]: r["value"] for r in rows if ".99k3i35yww." in r["tag"]}
    assert b == {"REF_COVER_EXPIRED_VOLS_N": 0, "REF_COVER_SIG_MISMATCH_N": 0, "REF_COVER_UNVERIFIABLE_N": 0, "REF_COVER_EXPIRES_SOON_N": 1}
    changed = lambda vol, ws=None: "new-label"                       # 换了包：下载算指纹；vol 1 对得上、其余对不上
    sig = lambda ws, vol, label: allreg[ws]["packs"][vol]["sig"] if (ws == "99k3i35yww" and vol == "1") else "x"
    b = {r["tag"].split(".")[-1]: r["value"] for r in N.ref_cover_rows("t", "2027-01-01", max_fetch=10**6, main_label=changed, pack_sig=sig) if ".99k3i35yww." in r["tag"]}
    assert b["REF_COVER_SIG_MISMATCH_N"] == 5 and b["REF_COVER_UNVERIFIABLE_N"] == 0
    none = lambda vol, ws=None: None                                # 读不到 main 指针＝验不了，不并进对不上
    b = {r["tag"].split(".")[-1]: r["value"] for r in N.ref_cover_rows("t", "2027-01-01", main_label=none) if ".99k3i35yww." in r["tag"]}
    assert b["REF_COVER_UNVERIFIABLE_N"] == 6 and b["REF_COVER_SIG_MISMATCH_N"] is None      # 一册都没验成＝缺数，不报 0
    late = {r["tag"].split(".")[-1]: r["value"] for r in N.ref_cover_rows("t", "2027-02-01", main_label=same) if ".99k3i35yww." in r["tag"]}
    assert late["REF_COVER_EXPIRED_VOLS_N"] == 6 and late["REF_COVER_EXPIRES_SOON_N"] == 0


def test_swap_pending_rows():
    import gm3_metrics_nightly as N
    q = lambda sql, p: [("1", "swap_pending_before", 10.0, None), ("1", "swap_pending_after", 7.0, None),
                        ("2", "swap_pending_before", 5.0, None), ("2", "swap_pending_after", None, "缺"),
                        ("3", "swap_pending_before", 4.0, None), ("3", "swap_pending_after", 4.0, None)]
    out = {r["tag"].split(".")[-1]: r for r in N.swap_pending_rows("w", "t", q)}
    assert out["SWAP_PENDING_DROP_VOLS_N"]["value"] == 1 and out["SWAP_PENDING_MISSING_N"]["value"] == 1       # 缺不当 0：册 2 不进 drop
    empty = N.swap_pending_rows("w", "t", lambda s, p: [])[0]
    assert empty["value"] is None and empty["quality"] == "MISSING"


def test_user_ruling_known_pair_form(monkeypatch):
    import gm3_metrics_nightly as n
    from guji_manager import account_registry as AR
    monkeypatch.setattr(AR, "mechanisms", lambda *a, **k: [{"机制": "user_ruling_known", "ws": "w", "到期": "9999-01-01", "键": "EX-X", "原因": "核过", "覆盖对象": "1:10:巳>已, 2:20"}])
    k = n.user_ruling_known("w")
    assert ("1", "10", "巳>已") in k and ("2", "20") in k and ("1", "10") not in k


def test_ref_pack_content_rows_weekly():
    """登记内容自检每周一（洛杉矶）出行，其余日子不出；问题数进指标。"""
    from tools.dianjiao import gm3_metrics_nightly as N
    fake = lambda: {"w1": [], "w2": ["1 册：x", "2 册：y"]}  # noqa: E731
    assert N.ref_pack_content_rows("2026-12-29T10:30:00Z", "2026-12-29", run=fake) == []      # 周二
    r = N.ref_pack_content_rows("2026-12-28T10:30:00Z", "2026-12-28", run=fake)               # 周一
    assert len(r) == 2 and [x["value"] for x in r] == [0, 2]


def test_user_nochar_cells():
    import gm3_metrics_nightly as n
    own = lambda x: True  # noqa: E731
    text = {("1", 1): "摇", ("1", 2): "□", ("1", 3): "而", ("1", 4): "甲"}
    rows = [
        {"book": "01", "u": 1, "kind": "confirm", "ts": "2026-12-22T00:00:00Z", "cell_key": "1:a"},
        {"book": "01", "u": 1, "kind": "unrec", "ts": "2026-12-23T00:00:00Z", "cell_key": "1:a"},        # 认不出、书文仍是字 → 报
        {"book": "01", "u": 2, "kind": "figure", "ts": "2026-12-23T00:00:00Z"},                           # 书文 □ → 不报
        {"book": "01", "u": 3, "kind": "damaged", "ts": "2026-12-26T00:00:00Z"},
        {"book": "01", "u": 3, "kind": "confirm", "ts": "2026-12-24T00:00:00Z"},                         # 破损晚于定字 → 报
        {"book": "01", "u": 4, "kind": "not_a_char", "ts": "2026-11-01T00:00:00Z"},
        {"book": "01", "u": 4, "kind": "confirm", "ts": "2026-12-01T00:00:00Z"},                         # 后来又定了字 → 不报
    ]
    out = n.user_nochar_cells(rows, own, lambda b, u: text.get((b, u)))
    assert [(c[1], c[3]) for c in out] == [(1, "认不出"), (3, "破损")]


def test_ref_state_rows_counts():
    """运行时指纹状态册数：ok／old／strict，读不到指针（UNCHECKED 计数增加）的册单列、不并进 strict。"""
    from guji_manager import collect as C
    from tools.dianjiao import gm3_metrics_nightly as N

    def fake(book, vol):
        if book == "98y6h42f41" and vol == "1":
            C.UNCHECKED["n"] += 1                         # 朱楓林集 1 册读不到指针
            return ("strict", None, None)
        return {"98y6h42f41": ("old", None, None), "99k3i35yww": ("ok", {}, set())}.get(book, ("strict", None, None))
    v = {x["tag"].split(".")[1] + "." + x["tag"].split(".")[-1]: x["value"] for x in N.ref_state_rows("2026-12-28T10:10:00Z", state_of=fake)}
    assert v["99k3i35yww.REF_STATE_OK_VOLS"] == 6 and v["99k3i35yww.REF_STATE_STRICT_VOLS"] == 0
    assert v["98y6h42f41.REF_STATE_OLD_VOLS"] == 1 and v["98y6h42f41.REF_STATE_UNCHECKED_VOLS"] == 1 and v["98y6h42f41.REF_STATE_STRICT_VOLS"] == 0
    assert v["988g89tszv.REF_STATE_STRICT_VOLS"] == 53
