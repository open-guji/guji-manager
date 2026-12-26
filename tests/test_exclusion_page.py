from guji_manager import exclusion_page as X
from guji_manager.review.pending_reason import PendingReason, specs
from guji_manager.feedback.exclusion_check import stale_by_binding


def _sha(m):
    return lambda v, p: m.get((v, p))


ROWS = [
    {"instance_id": "05:10:1:1", "origin": "rule", "page_sha256": "aa"},       # 规则行、换图
    {"instance_id": "05:10:1:2", "origin": "human", "page_sha256": "aa"},      # 人裁行、换图
    {"instance_id": "05:11:1:1", "origin": "rule", "page_sha256": "bb"},       # 没换
    {"instance_id": "05:12:1:1", "origin": "rule"},                            # 没摘要：照旧
    {"instance_id": "05:13:1:1", "origin": "rule", "page_sha256": "cc"},       # 查不到现行摘要：照旧
]
CUR = _sha({("05", 10): "ZZ", ("05", 11): "BB", ("05", 12): "q"})


def test_partition():
    p = X.partition(ROWS, CUR)
    assert [r["instance_id"] for r in p["rule_off"]] == ["05:10:1:1"]
    assert [r["instance_id"] for r in p["human_pending"]] == ["05:10:1:2"]
    assert len(p["live"]) == 3
    assert [r["instance_id"] for r in X.effective_rows(ROWS, CUR)] == ["05:11:1:1", "05:12:1:1", "05:13:1:1", "05:10:1:2"]
    assert {r["instance_id"] for r in X.changed_rows(ROWS, CUR)} == {"05:10:1:1", "05:10:1:2"}
    assert X.effective_rows(ROWS, None) == ROWS              # 没给摘要源＝照旧


def test_reason_registered_and_classified():
    r = PendingReason.EXCL_PAGE_CHANGED
    s = specs()[r]
    assert s.code == "X08" and s.next.strip() and s.priority < specs()[PendingReason.RULING_CONFLICT].priority
    from guji_manager.review import reasons as RS
    assert RS.RULES[r](type("C", (), {"codes": {"excl_page_changed"}})(), None)


def test_stale_by_binding_respects_page_sha(tmp_path, monkeypatch):
    import json
    p = tmp_path / "x.jsonl"
    p.write_text("\n".join(json.dumps(r) for r in [
        {"instance_id": "05:10:1:1", "origin": "human", "source_event": "e1", "page_sha256": "aa"},
        {"instance_id": "05:10:1:2", "origin": "rule", "source_event": "e2", "page_sha256": "aa"}]), encoding="utf-8")
    b = {"e1": {"status": "void"}, "e2": {"status": "void"}}
    try:
        out = stale_by_binding("05", b, p, sha_of=CUR)
    except Exception as e:  # noqa: BLE001
        raise AssertionError(e)
    assert all(o["instance_id"] != "05:10:1:2" for o in out)       # 规则行换图后不再算
