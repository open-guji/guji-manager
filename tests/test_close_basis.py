"""对账关卡先核依据（3335834a）的测试。"""

def test_reconcile_close_missing_needs_basis(tmp_path):
    """新单没列的开卡：有够格裁定才关，没有就保持开着（305 张 pipeline 自动关卡，GM3／GM4 12-28）。"""
    from guji_manager.review import pending_items as P
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    cells = [{"cell": "1:1:1", "doc": {"x": 1}}, {"cell": "1:1:2", "doc": {"x": 2}}]
    P.reconcile(st, cells, src="pipeline", by="t", close_missing=False)
    open_ids = {r["cell"]: r["id"] for r in st.items.values() if r["state"] == "open"}
    assert len(open_ids) == 2
    has = lambda r: r["cell"].endswith(":1")
    res = P.reconcile(st, [], src="pipeline", by="t", close_missing=True, has_basis=has)
    st_of = {r["cell"]: r["state"] for r in st.items.values()}
    assert st_of["1:1:1"] == "closed" and st_of["1:1:2"] == "open"
    assert res["留（无合格依据）"] == ["1:1:2"]
    # 老行为（不给 has_basis）仍全关
    res2 = P.reconcile(st, [], src="pipeline", by="t", close_missing=True)
    assert {r["state"] for r in st.items.values()} == {"closed"}


def test_basis_checker_unreadable_db_returns_none(tmp_path, monkeypatch, capsys):
    """读不到中心库：basis_checker 返回 None（调用方一张也不关），有开卡但没 u 的返回恒假。"""
    from guji_manager.review import pending_items as P
    from guji_manager.review.settle_sync import close_basis_checker as basis_checker
    st = P.ItemStore(tmp_path / "items.jsonl", "tx", "01")
    P.reconcile(st, [{"cell": "1:1:1", "doc": {}}], src="pipeline", by="t", close_missing=False)
    for r in st.items.values():
        r["u"] = 7
    assert basis_checker(tmp_path, tmp_path, "tx", "01", st) is None
    assert "不关任何" in capsys.readouterr().err
    for r in st.items.values():
        r["u"] = None
    f = basis_checker(tmp_path, tmp_path, "tx", "01", st)
    assert f is not None and not any(f(r) for r in st.items.values())


def test_settle_apply_refused_until_new_close_rule_live(monkeypatch):
    """协调者 12-28：新关卡规则上线（0.8.208）前，pending-settle --apply 默认拒绝真关；只演练不受影响。"""
    import pytest
    from guji_manager.review import settle_sync as S
    assert S.CLOSE_RULE_LIVE is False
    with pytest.raises(RuntimeError, match="新关卡规则未上"):
        S.sync_workspace(None, "ws", None, apply=True)


def test_run_source_in_close_why(monkeypatch):
    from guji_manager.review.settle_sync import run_source
    monkeypatch.setenv("GITHUB_WORKFLOW", "land-web"); monkeypatch.setenv("GITHUB_RUN_ID", "123")
    assert "land-web #123" in run_source()
    monkeypatch.delenv("GITHUB_WORKFLOW")
    assert "运行来源" in run_source()
