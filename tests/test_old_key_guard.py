"""旧格号重录防线（A20 CV0 12-25）：殿本 06 册 11-13 批、01 册 u3722 的真实形态回放。"""
from guji_manager import waive as _waive
import pytest

from guji_manager import old_key_guard as G


def row(id, u, key, val, batch, level="human", mig=None):
    ev = {"target": {"anchor": {"migrated_from": {"key": mig}}}} if mig else {}
    return {"id": id, "u": u, "cellKey": key, "value": val, "batch": batch, "level": level, "kind": "confirm", "unit": "cell", "book": "06",
            "extra": {"_ev": ev}}


EXIST = [
    row("evt_A_000001", 1126, "06:10:3:19", "別", "A"),                          # 10-25 原票，旧号
    row("evt_A_000001~q", 1126, "06:8:3:19", "別", "A~q", mig="06:10:3:19"),      # rekey 后改到现号
    row("evt_B_000001", 3377, "01:22:6:10", "别", "B"),
    row("evt_B_000001~q", 3377, "01:20:6:10", "别", "B~q", mig="01:22:6:10"),
]


def idx():
    return {"06": G.index_rows([r for r in EXIST if r["id"].startswith("evt_A")]), "01": G.index_rows([r for r in EXIST if r["id"].startswith("evt_B")])}


def test_rekeyed_ticket_reentered_by_old_key_is_refused():
    new = [row("evt_C_000001", 1457, "06:10:3:19", "別", "C")]
    bad = G.conflicts(new, idx())
    assert len(bad) == 1 and "u1126" in bad[0]["with"][0]


def test_variant_char_keep_human_is_refused_and_needs_u():
    new = [dict(row("evt_K_000001", 3722, "01:22:6:10", "別", "H-keep-human-vol01-2026-11-27"), book="01")]
    assert len(G.conflicts(new, idx())) == 1          # 别／別 同义异体
    nou = [dict(row("evt_K_000002", None, "01:30:1:1", "掌", "H-keep-human-vol01-2026-11-27"), book="01")]
    assert G.conflicts(nou, idx())[0]["u"] is None    # keep-human 没有 u 不写


def test_first_entry_and_user_revision_pass():
    first = [row("evt_C_000002", 900, "06:99:1:1", "山", "C")]              # 正常首录
    revise = [row("evt_C_000003", 1457, "06:10:3:19", "弼", "C")]           # 用户改判新票：字不同
    same_u = [row("evt_C_000004", 1126, "06:10:3:19", "別", "C2")]           # 同 u 再投（同一格）
    for new in (first, revise, same_u):
        assert G.conflicts(new, idx()) == []


def test_no_u_ordinary_batch_passes_and_ai_level_ignored():
    nou = [row("evt_N_000001", None, "06:10:3:19", "別", "N")]
    assert G.conflicts(nou, idx()) == []
    ai = [row("evt_C_000005", 1457, "06:10:3:19", "別", "C", level="ai")]
    assert G.conflicts(ai, idx()) == []


def test_check_modes(monkeypatch):
    class FakeClient:
        def iter(self, ws, book=None, level=None, cache=False, **k):
            return [r for r in EXIST if r["level"] == level and r["book"] == book]
    new = [{**row("evt_C_000001", 1457, "06:10:3:19", "別", "C")}]
    _waive.test_on(monkeypatch, "GUJI_OLDKEY_GUARD")
    with pytest.raises(G.OldKeyConflict):
        G.check("96mid1ogzk", new, FakeClient())
    assert len(G.check("96mid1ogzk", new, FakeClient(), raise_=False)) == 1
    _waive.test_off(monkeypatch, "GUJI_OLDKEY_GUARD")
    assert G.check("96mid1ogzk", new, FakeClient()) == []


def test_push_pending_keeps_conflict_rows_and_writes_rest(monkeypatch, tmp_path):
    """pending 里一条旧号重录＋一条正常：正常的写入，重录的留在 pending 并出列单。"""
    import json
    from guji_manager import decisions_sync as S
    _waive.test_on(monkeypatch, "GUJI_OLDKEY_GUARD")
    root = tmp_path / "decisions"
    pend = root / "pending"
    pend.mkdir(parents=True)
    bad = row("evt_C_000001", 1457, "06:10:3:19", "別", "C")
    good = row("evt_C_000002", 900, "06:99:1:1", "山", "C")
    (pend / "C.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in (bad, good)) + "\n", encoding="utf-8")

    class C:
        def iter(self, ws, book=None, level=None, cache=False, **k):
            return [r for r in EXIST if r["level"] == level and r["book"] == book]

        def submit_many(self, inputs, by=None, caller_kind=None):
            self.sent = [i["id"] for i in inputs]
            return {"inserted": len(inputs), "rejected": []}

    monkeypatch.setattr(S, "_dirs", lambda ws_dir, ws, branch: (root, pend))
    monkeypatch.setattr("guji_manager._cv.decision_submit_input", lambda r: dict(r), raising=False)
    cl = C()
    res = S.push_pending(tmp_path, "96mid1ogzk", client=cl)
    assert cl.sent == ["evt_C_000002"]
    assert [b["id"] for b in res["old_key_conflicts"]] == ["evt_C_000001"]
    left = [json.loads(x)["id"] for x in (pend / "C.jsonl").read_text(encoding="utf-8").splitlines()]
    assert left == ["evt_C_000001"] and (pend / "C.jsonl.旧号重录.tsv").exists()


def test_same_request_siblings_refused():
    """整张单被按旧号再录：同单里已判重录 ≥2 条，同单其余（rekey 记录断了、认不出更早同票的）也拒；别的单不受影响。"""
    def r(id, u, key, val, rid, kind="confirm"):
        d = row(id, u, key, val, "C")
        d["kind"], d["extra"] = kind, {"request_id": rid}
        return d
    new = [r("e1", 1457, "06:10:3:19", "別", "R1"), r("e2", 1500, "06:8:3:19", "別", "R1"),
           r("e3", 6387, "06:41:3:12", "", "R1", kind="damaged"), r("e4", 7000, "06:50:1:1", "山", "R2")]
    ex = G.index_rows([row("evt_A_000001", 1126, "06:10:3:19", "別", "A"), row("evt_A_000002", 1127, "06:8:3:19", "別", "A")])
    got = {b["id"]: b for b in G.conflicts(new, {"06": ex})}
    assert set(got) == {"e1", "e2", "e3"} and "同一张单" in got["e3"]["why"]
    one = G.conflicts(new[:1] + new[2:], {"06": ex})          # 同单只有 1 条判重录：不连坐
    assert [b["id"] for b in one] == ["e1"]


def _empty(id, u, key, kind, batch, mig=None):
    r = row(id, u, key, "", batch, mig=mig)
    r["kind"] = kind
    return r


def test_seg_defect_and_unrec_are_guarded_like_figure():
    """GUJI-905：没有字的裁定（切坏、认不出、非字）按旧格号被重录，同样拒；同 u 的照用；不同结论不算同一票。"""
    for kind in ("seg_defect", "unrec", "not_a_char", "figure", "damaged"):
        exist = {"06": G.index_rows([_empty("evt_A_1", 1126, "06:10:3:19", kind, "A"), _empty("evt_A_1~q", 1126, "06:8:3:19", kind, "A~q", mig="06:10:3:19")])}
        assert len(G.conflicts([_empty("evt_C_1", 1457, "06:10:3:19", kind, "C")], exist)) == 1, kind          # 旧号上别的 u：拒
        assert not G.conflicts([_empty("evt_C_2", 1126, "06:8:3:19", kind, "C")], exist), kind                 # 同 u 照用
    exist = {"06": G.index_rows([_empty("evt_A_1", 1126, "06:10:3:19", "seg_defect", "A")])}
    assert not G.conflicts([_empty("evt_C_3", 1457, "06:10:3:19", "unrec", "C")], exist)                       # 结论不同不算同票
