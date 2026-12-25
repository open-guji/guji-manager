import pytest

from guji_manager import artifact_human as A

HEAD = "册\t格号\tu\t字\t点选时间\t页面链接\t点选记录\t线名\n"
ROW = "50\t50:195:2:20\t31466\t壽\t2026-12-24T06:16:37Z\thttps://claude.ai/artifacts/x\tzm_2b:rec_17\tZM\n"


def _w(tmp_path, body):
    f = tmp_path / "t.tsv"
    f.write_text(body, encoding="utf-8")
    return str(f)


def test_build_standard_human_row(tmp_path):
    rows = A.read_table(_w(tmp_path, HEAD + ROW))
    (d,) = A.build(rows, today="20261224")
    assert (d["level"], d["by"], d["source"], d["confirmed"], d["kind"]) == ("human", "sheldon", "artifact", True, "confirm")
    assert d["ts"] == "2026-12-24T06:16:37Z" and d["batch"] == "H-ZM-artifact-20261224" and d["id"] == "evt_H-ZM-artifact-20261224_50_31466"
    assert d["extra"]["artifact"] == {"url": "https://claude.ai/artifacts/x", "record": "zm_2b:rec_17", "clicked_at": "2026-12-24T06:16:37Z", "writer": "ZM"}


def test_needs_evidence_and_ascii_writer(tmp_path):
    for bad in (ROW.replace("https://claude.ai/artifacts/x", ""), ROW.replace("zm_2b:rec_17", ""), ROW.replace("\tZM\n", "\tanon:ZM\n"),
                ROW.replace("\tZM\n", "\tmember:1\n"), ROW.replace("壽", "壽壽"), ROW.replace("2026-12-24T06:16:37Z", "12-24")):
        with pytest.raises(SystemExit):
            A.read_table(_w(tmp_path, HEAD + bad))
    with pytest.raises(SystemExit):
        A.read_table(_w(tmp_path, "册\t格号\tu\t字\n50\t50:1:1:1\t1\t字\n"))


def test_cluster_click_adds_not_gold(tmp_path):
    rows = A.read_table(_w(tmp_path, "册\t格号\tu\t字\t点选时间\t页面链接\t点选记录\t线名\t整簇gid\n" + ROW.rstrip("\n") + "\tg1\n"))
    (d,) = A.build(rows, today="20261224")
    assert d["extra"]["selection"] == "整簇点选" and d["extra"]["gid"] == "g1" and d["extra"]["not_gold"] is True


def test_duplicate_cell_rejected(tmp_path):
    with pytest.raises(SystemExit):
        A.build(A.read_table(_w(tmp_path, HEAD + ROW + ROW)), today="20261224")


def test_envelope_carries_source_rev(tmp_path):
    (d,) = A.build(A.read_table(_w(tmp_path, HEAD + ROW)), today="20261224")
    A.with_envelope(d, {"50": 5})
    t = d["extra"]["_ev"]["target"]
    assert t["anchor"] == {"u": 31466, "source_rev": 5} and t["key"] == "50:195:2:20" and t["step"] == "char_decide"
    (d2,) = A.build(A.read_table(_w(tmp_path, HEAD + ROW)), today="20261224")
    A.with_envelope(d2, {})                       # 这册没设 source_rev：不加
    assert d2["extra"]["_ev"]["target"]["anchor"] == {"u": 31466}


def test_check_source_rev_fills_anchor(monkeypatch):
    from guji_manager import decisions_client as D
    monkeypatch.setitem(D._SRC_REVS, "w1", {"03": 7})
    d = {"id": "x", "ws": "w1", "book": "03", "unit": "cell", "level": "human",
         "extra": {"_ev": {"target": {"anchor": {"u": 1}}}}}
    D.check_source_rev(d)
    assert d["extra"]["_ev"]["target"]["anchor"] == {"u": 1, "source_rev": 7}
    d2 = {"id": "y", "ws": "w1", "book": "04", "unit": "cell", "extra": {"_ev": {"target": {"anchor": {"u": 1}}}}}
    D.check_source_rev(d2)                       # 这册没设 source_rev：不动
    assert "source_rev" not in d2["extra"]["_ev"]["target"]["anchor"]


def test_reanchor_check_same():
    from guji_manager import reanchor as R
    old = {"value": "商", "level": "human", "ts": "t", "u": 1, "cell_key": "a", "submitted_by": "s"}
    assert R.check_same(old, dict(old)) == []
    assert R.check_same(old, {**old, "value": "啇"}) == ["value"]


def test_check_actor_rejects_unknown(monkeypatch):
    from guji_manager import decisions_client as D
    monkeypatch.setattr(D, "cv_actors", lambda: frozenset({"user", "model", "align"}))
    good = {"id": "a", "extra": {"_ev": {"actor": "model"}}}
    D.check_actor([good, {"id": "n", "extra": {}}])                    # 没信封的不查
    with pytest.raises(ValueError) as ei:
        D.check_actor([good, {"id": "b", "extra": {"_ev": {"actor": "ai"}}}])
    assert "'b'" in str(ei.value) and "model" in str(ei.value)


def test_check_values_level_kind(monkeypatch):
    from guji_manager import decisions_client as D
    monkeypatch.setattr(D, "cv_actors", lambda: frozenset({"user", "model", "align"}))
    monkeypatch.setattr(D, "cv_kinds", lambda: frozenset({"confirm", "figure", "unrec"}))
    D.check_values([{"id": "a", "kind": "confirm", "level": "human"}, {"id": "b", "kind": "figure", "level": "reader"}, {"id": "c"}])
    for bad in ({"id": "x", "kind": "confirm", "level": "robot"}, {"id": "y", "kind": "zzz", "level": "ai"}):
        with pytest.raises(ValueError) as ei:
            D.check_values([bad])
        assert "合法值" in str(ei.value)


def test_readback_finds_dropped_and_changed(tmp_path):
    rows = A.read_table(_w(tmp_path, HEAD + ROW + ROW.replace("31466", "31467").replace("50:195:2:20", "50:195:2:21")))
    decs = A.build(rows, today="20261224")
    store = {(d["book"], d["u"]): [{"id": d["id"], "value": d["value"]}] for d in decs}
    assert A.readback_missing(decs, lambda b, u: store.get((b, u))) == []
    store.pop(("50", 31466))                                    # 第一条没落库
    store[("50", 31467)][0]["value"] = "別"                     # 第二条值被顶替
    bad = dict(A.readback_missing(decs, lambda b, u: store.get((b, u))))
    assert bad["50:195:2:20"] == "库里没有这条" and "≠点选字" in bad["50:195:2:21"]


def test_expect_count_mismatch_refuses(tmp_path):
    f = _w(tmp_path, HEAD + ROW)
    with pytest.raises(SystemExit):
        A.run("ws", f, expect=2)


def test_apply_goes_through_old_key_guard(monkeypatch, tmp_path):
    """点选写入（--apply）也要过旧格号重录闸，不绕过 decisions_sync（根治核查 14.13）。"""
    import guji_manager.artifact_human as AH
    from guji_manager import old_key_guard
    called = {}
    monkeypatch.setattr(old_key_guard, "check", lambda ws, decs, *a, **k: called.setdefault("n", len(decs)))
    src = open(AH.__file__, encoding="utf-8").read()
    assert "old_key_guard.check(ws, decs)" in src and src.index("old_key_guard.check(ws, decs)") < src.index('submit_many(decs, by="sheldon"')
