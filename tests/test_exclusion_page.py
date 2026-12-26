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


def test_default_sha_of_from_env(tmp_path, monkeypatch):
    import json
    ws = tmp_path / "w"; ws.mkdir(); (ws / "workspace.yaml").write_text("id: 988g25ri0x\n", encoding="utf-8")
    d = tmp_path / "bt/Book/x/0/1/988g25ri0x/default"; d.mkdir(parents=True)
    # text_id[-3..-1] = '0','x'... 按真实目录规则建
    t = "988g25ri0x"
    d = tmp_path / "bt" / "Book" / t[-3] / t[-2] / t[-1] / t / "default"; d.mkdir(parents=True)
    (d / "05.cord.json").write_text(json.dumps({"pages": [{"page": 10, "image": {"sha256": "ZZ"}}]}), encoding="utf-8")
    monkeypatch.setenv("GUJI_WORKSPACE", str(ws)); monkeypatch.setenv("GUJI_BOOK_TEXT", str(tmp_path / "bt"))
    f = X.default_sha_of()
    assert f("05", 10) == "ZZ" and f("05", 11) is None
    assert [r["instance_id"] for r in X.partition(ROWS, f)["rule_off"]] == ["05:10:1:1"]
    monkeypatch.delenv("GUJI_BOOK_TEXT"); assert X.default_sha_of() is None


def test_real_entrypoints_pass_sha_of():
    import inspect
    from guji_manager import cli_eval
    from guji_manager.output import guji_format_export as g
    assert "sha_of=default_sha_of()" in inspect.getsource(cli_eval)
    assert "sha_of=default_sha_of()" in inspect.getsource(g)
