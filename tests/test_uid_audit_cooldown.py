from datetime import datetime, timedelta, timezone

from guji_manager.uid import audit


class _S:
    def __init__(self, rows):
        self.rows = rows

    def list_jobs(self, conn, **kw):
        return self.rows


def _row(h, hours_ago):
    t = (datetime.now(timezone.utc) - timedelta(hours=hours_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"spec_hash": h, "finished_at": t}


def test_recent_failures_counts_only_same_hash_in_window():
    s = _S([_row("a", 1), _row("a", 2), _row("a", 20), _row("b", 1)])
    assert audit._recent_failures(s, None, "bid", "11", "a") == 2
    assert audit._recent_failures(s, None, "bid", "11", "b") == 1


def test_recent_failures_query_error_does_not_block():
    class Bad:
        def list_jobs(self, *a, **k):
            raise RuntimeError("x")
    assert audit._recent_failures(Bad(), None, "bid", "11", "a") == 0


def test_cv_for_floor_for_wenyuange_books():
    ok = lambda tag: tag  # noqa: E731
    f = audit.cv_for
    assert f("cv0.10.73-c4-x", pinned="0.10.62", ws="988g25ri0x", resolve=ok) == "v0.11.29"
    assert f("cv0.11.5-c5-x", pinned="0.11.4", ws="988g44mdch", resolve=ok) == "v0.11.29"
    assert f("cv0.11.7-c5-x", pinned=None, ws="988g89tszv", resolve=ok) == "v0.11.29"
    assert f("cv0.10.73-c4-x", pinned="0.10.62", ws="995ejelvk0", resolve=ok) == "v0.10.62"   # 别的书不动


def test_inflight_finds_same_hash_only():
    s = _S([{"spec_hash": "a", "id": 7, "status": "running"}, {"spec_hash": "b", "id": 8, "status": "queued"}])
    assert audit._inflight(s, None, "bid", "11", "a")["id"] == 7
    assert audit._inflight(s, None, "bid", "11", "z") is None


def _urow(base, hours_ago, h="x", kind="uidsync"):
    r = _row(h, hours_ago)
    r["spec"] = {"kind": kind, "base": base, "cv": "v1"}
    return r


def test_base_failures_ignore_hash_and_cv_but_not_base_or_kind():
    s = _S([_urow("L1", 1, "a"), _urow("L1", 5, "b"), _urow("L1", 100, "c"), _urow("L2", 1), _urow("L1", 1, kind="swap")])
    assert audit._base_failures(s, None, "bid", "32", "L1") == 2     # 同 base、不同指纹也算；超窗和别的 base／别的单种不算
    assert audit._base_failures(s, None, "bid", "32", "L2") == 1
    assert audit._base_failures(s, None, "bid", "32", "") == 0


def test_need_human_failures_any_base_in_window():
    def r(base, hrs, err):
        x = _urow(base, hrs); x["error"] = err
        return x
    s = _S([r("L1", 1, '{"status": "blocked_retire"}'), r("L2", 20, "blocked_retire"), r("L3", 1, "别的错误"), r("L4", 2, "号上的旧字与新字对不上")])
    assert audit._need_human_failures(s, None, "bid", "5") == 2    # 不论 base；超窗和别的原因不算


def test_base_inflight_same_base_any_hash():
    s = _S([{"spec": {"kind": "uidsync", "base": "L1"}, "id": 9, "status": "running", "spec_hash": "z"},
            {"spec": {"kind": "swap", "base": "L2"}, "id": 10, "status": "queued"}])
    assert audit._base_inflight(s, None, "bid", "5", "L1")["id"] == 9
    assert audit._base_inflight(s, None, "bid", "5", "L2") is None


def test_need_human_same_base_blocks_for_30_days_but_other_base_only_12h():
    def r(base, hrs):
        x = _urow(base, hrs); x["error"] = "blocked_retire"
        return x
    s = _S([r("L1", 24 * 5)])
    assert audit._need_human_failures(s, None, "bid", "5", base="L1") == 1   # 同包同号，5 天前失败也不再交
    assert audit._need_human_failures(s, None, "bid", "5", base="L2") == 0   # 换了 main 包标签就放行
    assert audit._need_human_failures(s, None, "bid", "5") == 0
    assert audit._need_human_failures(_S([r("L1", 24 * 40)]), None, "bid", "5", base="L1") == 0


def test_uid_audit_paused_by_exception_registry():
    """汉书账修完之前自检不提单：例外登记 EX-128（机制 uid_audit_skip）；别的书照跑；读不出登记表当没有。"""
    p = audit.paused_books()
    assert {"988g89tszv", "988g44mdch", "988g25ri0x"} <= set(p) and "995ejelvk0" not in p        # 汉书、三国志、后汉书换包入账期间只查不提单；别的书照跑


def test_paused_books_unreadable_registry_means_none(monkeypatch):
    from guji_manager import account_registry
    monkeypatch.setattr(account_registry, "holds", lambda *a, **k: (_ for _ in ()).throw(OSError("x")))
    assert audit.paused_books() == {}


def test_run_reports_paused_book_gaps_but_does_not_submit(monkeypatch):
    """汉书暂停提单，但缺账照样报出来（CV0 复核：只跳过交单，不跳过检查）。"""
    from guji_manager.datastore import archived, d1conn, gitmode, packs

    class _Cur:
        def execute(self, *a, **k):
            return None

        def fetchall(self):
            return [("988g89tszv-x",), ("988g44mdch-x",)]

    class _Conn:
        def cursor(self):
            return _Cur()
    monkeypatch.setattr(d1conn, "connect", lambda *a, **k: _Conn())
    monkeypatch.setattr(packs, "_client", lambda: None)
    monkeypatch.setattr(archived, "git_books", lambda c: set())
    monkeypatch.setattr(gitmode, "audit_scope", lambda wss, gb, say: wss)
    monkeypatch.setattr(audit, "book_id_of", lambda ws: ws.split("-")[0])
    monkeypatch.setattr(audit, "paused_books", lambda: {"988g89tszv": "测试"})
    monkeypatch.setattr(audit, "missing", lambda conn, src, ws: [{"ws": ws, "book": "1", "label": "L", "promoted_at": "t"}])
    monkeypatch.setattr(audit, "promoted_by", lambda *a: "0.8.0")
    monkeypatch.setattr(audit, "pinned_cv", lambda *a: None)
    sent = []
    monkeypatch.setattr(audit, "submit_jobs", lambda gaps, **k: sent.extend(gaps) or [])
    out = []
    r = audit.run(submit=True, say=out.append)
    assert len(r["missing"]) == 2                                    # 两本都报缺
    assert [g["ws"] for g in sent] == ["988g44mdch-x"]               # 只给没暂停的交单
    assert any("不交单" in x and "988g89tszv-x" in x for x in out)
