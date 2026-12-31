"""分表后 changes_since 不再经 cv 客户端直问 /v1/tables/changes（cv 不带 x-guji-client 头，Worker 回 426；12-30 重跑单 prep 全挂）。"""
from guji_manager.datastore import workcopy as wc


class _CvSrc:
    """模拟 cv 自带的数据源客户端：没有 conn；分表后直接问 changes 就 426。"""
    def changes_since(self, ws, rev, limit=1):
        raise RuntimeError("426 upgrade_required")


class _PerWs:
    def __init__(self):
        self.calls = []

    def changes_since(self, ws, rev, limit=1):
        self.calls.append((ws, rev, limit))
        return 0


class _Direct:
    conn = object()

    def changes_since(self, ws, rev, limit=1):
        return 7


def test_uses_per_ws_source_when_switched(monkeypatch):
    ps = _PerWs()
    monkeypatch.setattr(wc, "per_ws_source", lambda src: ps)
    assert wc.changes_since(_CvSrc(), "ws1", 5, limit=1) == 0
    assert ps.calls == [("ws1", 5, 1)]


def test_falls_back_to_src_before_switch(monkeypatch):
    monkeypatch.setattr(wc, "per_ws_source", lambda src: None)

    class Old:
        def changes_since(self, ws, rev, limit=1):
            return 3
    assert wc.changes_since(Old(), "ws1", 5, limit=1) == 3


def test_fake_source_without_token_not_probed():
    """测试里的假数据源没有令牌：不去连库（原先 d1conn 缺令牌抛 SystemExit，漏过 except Exception）。"""
    class Fake:
        def changes_since(self, ws, rev, limit=1):
            return 2
    assert wc.per_ws_source(Fake()) is None
    assert wc.changes_since(Fake(), "ws1", 5) == 2


def test_direct_conn_untouched(monkeypatch):
    monkeypatch.setattr(wc, "per_ws_source", lambda src: (_ for _ in ()).throw(AssertionError("不该探测")))
    assert wc.changes_since(_Direct(), "ws1", 5) == 7


def test_readonly_copy_goes_through_helper(monkeypatch, tmp_path):
    """readonly_copy（借字形库／底库清单，Ops 报的 refresh_corpus_base 路径）本机副本还新时不重拉，且不碰 cv 客户端的 changes_since。"""
    import json
    ps = _PerWs()
    monkeypatch.setattr(wc, "per_ws_source", lambda src: ps)
    monkeypatch.setattr(wc, "lender_source", lambda src, name, branch, bucket: (src, bucket))
    root = tmp_path / "b"
    (root / "corpus").mkdir(parents=True)
    (root / wc.BORROW_STATE).write_text(json.dumps({"rev": 9, "prefixes": ["corpus/"]}), encoding="utf-8")
    monkeypatch.setattr(wc, "borrowed_root", lambda name, branch: root)
    assert wc.readonly_copy(_CvSrc(), "wsX", "main", ("corpus/",)) == (9, False)
    assert ps.calls == [("wsX", 9, 1)]
