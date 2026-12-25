"""整簇点选（not_gold）识别：consumers._cluster_evidence、round_check.load_verdicts、exp/labels.load_human_events。"""
from guji_manager.feedback.levels import is_cluster_click


def test_forms():
    for p in ({"not_gold": True}, {"extra": {"not_gold": True}}, {"channel": "cluster_judge"}, {"source": "cluster_judge"},
              {"evidence": {"selection": "整簇点选"}}, {"extra": {"selection": "整簇点选"}}, {"label_level": "cluster_click_silver"}):
        assert is_cluster_click({"payload": p}), p
    for p in ({}, {"shape": "爲"}, {"not_gold": False}, {"channel": "human"}):
        assert not is_cluster_click({"payload": p}), p


def test_cluster_evidence_text_decision_form():
    from guji_manager.feedback.consumers import _cluster_evidence

    class E:
        payload = {"channel": "cluster_judge", "not_gold": True, "doc_id": "g1"}
    assert _cluster_evidence(E())["not_gold"] is True
    E.payload = {"shape": "爲"}
    assert _cluster_evidence(E()) == {}


def test_batch_prefix():
    assert is_cluster_click({"batch": "cluster2-1223-b3_988g44mdch_522576_c1", "payload": {}})
    assert is_cluster_click({"id": "evt_sanshi-bigpair-1223-x_02_5", "payload": {}})
    assert not is_cluster_click({"batch": "R-kx-requery-1224", "payload": {}})


def test_no_lib_batch():
    from guji_manager.feedback.levels import is_no_lib_batch
    assert is_no_lib_batch({"batch": "zm-split-bian-20261223"})
    assert is_no_lib_batch({"id": "evt_zm-ai-confirm-20261223i_x_1"})
    assert not is_no_lib_batch({"batch": "R-kx-requery-1224"})
    assert is_cluster_click({"batch": "R-kx-cluster-1224r"}) and is_cluster_click({"batch": "R-kx-cluster-1223-04a"})


def test_no_lib_batch_wildcard(tmp_path, monkeypatch):
    from guji_manager.feedback import levels as LV
    f = tmp_path / "n.txt"
    f.write_text("zuzi-ai-20261224*\nR-*-zuzi-ai-*\n*\n", encoding="utf-8")
    monkeypatch.setattr(LV, "_NOLIB_F", f)
    assert LV.is_no_lib_batch({"batch": "zuzi-ai-20261224a"})
    assert LV.is_no_lib_batch({"batch": "R-988g89tszv-zuzi-ai-20261223c"})
    assert LV.is_no_lib_batch({"id": "evt_zuzi-ai-20261224_000001"})
    assert not LV.is_no_lib_batch({"batch": "R-kx-requery-1224"})      # 裸 * 不生效


def test_kx_cluster_batch_names_exact():
    from guji_manager.feedback.levels import is_no_lib_batch
    for b, want in (("R-kx-cluster-1224", True), ("R-kx-cluster-1224r", True), ("R-kx-cluster-1224rb", False), ("R-kx-cluster-1223", False)):
        assert is_no_lib_batch({"batch": b}) is want, b
        assert is_no_lib_batch({"id": f"evt_{b}_000251"}) is want, b


def test_no_lib_exact_unless_star(tmp_path, monkeypatch):
    """不带 * ＝整批名全等；带 * 才前缀。事件号先还原批名再比（CV0／KX 12-24）。"""
    from guji_manager.feedback import levels as LV
    f = tmp_path / "n.txt"
    f.write_text("R-kx-cluster-1224\nR-kx-cluster-1224r\nzm-ai-confirm-20261223*\nR-*-zuzi-ai-*\n", encoding="utf-8")
    monkeypatch.setattr(LV, "_NOLIB_F", f)
    for b, want in (("R-kx-cluster-1224", True), ("R-kx-cluster-1224r", True), ("R-kx-cluster-1224rb", False),
                    ("R-kx-cluster-1223", False), ("zm-ai-confirm-20261223i", True), ("zm-ai-confirm-20261224a", False),
                    ("R-988g89tszv-zuzi-ai-20261223c", True), ("R-kx-requery-1224", False)):
        assert LV.is_no_lib_batch({"batch": b}) is want, b
        assert LV.is_no_lib_batch({"id": f"evt_{b}_000251"}) is want, b
        assert LV.is_no_lib_batch({"id": f"evt_{b}_000251", "batch": b}) is want, b


def test_nolib_added_batches_exact():
    from guji_manager.feedback.levels import is_no_lib_batch
    for b, want in (("gm2-lacuna-fill-1224", True), ("R-hs-n3653-near-1220", True), ("hs-title-imgblind-1224", True),
                    ("gm2-lacuna-fill-1224b", False)):
        assert is_no_lib_batch({"batch": b}) is want, b


def test_nolib_revert_and_near2_batches():
    from guji_manager.feedback.levels import is_no_lib_batch
    for b in ("R-hs-n3653-near2-1220", "revert-ZM-20261224", "revert-QTW-20261224", "SJ-sui-revert-1202"):
        assert is_no_lib_batch({"batch": b}), b
    assert not is_no_lib_batch({"batch": "SJ-sui-revert-1203"})


def test_nolib_revert_gm4_pair_undo():
    from guji_manager.feedback.levels import is_no_lib_batch
    assert is_no_lib_batch({"batch": "revert-GM4-pair-undo-20261225"})
    assert is_no_lib_batch({"id": "evt_revert-GM4-pair-undo-20261225_000001"})
    assert not is_no_lib_batch({"batch": "revert-GM4-other"})
