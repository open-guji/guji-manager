"""整库嵌入缓存跨机共用（datastore.lib_emb_share）：缺省关；取、推走 Worker /v1/cache/lib_emb；清理候选只列。"""
from datetime import datetime, timezone

from guji_manager.datastore import lib_emb_share as S


class FakeSrc:
    def __init__(self):
        self.store: dict[str, bytes] = {}
        self.calls = []

    def _call(self, method, path, *, query=None, raw=False, data=None, **kw):
        self.calls.append((method, path, query))
        if method == "PUT":
            import hashlib
            assert query["sha256"] == hashlib.sha256(data).hexdigest()
            self.store[path] = data
            return {}
        if path in self.store:
            return self.store[path]
        raise RuntimeError("中心库 404 not_found")


def test_get_put_roundtrip(tmp_path):
    src = FakeSrc()
    name = "0123456789abcdef.npz"
    f = tmp_path / name
    f.write_bytes(b"payload")
    assert not S.remote_get(name, tmp_path / "x", src=src, ws="988g89tszv")
    S.remote_put(name, f, 7, src=src, ws="988g89tszv")
    assert src.calls[-1][1] == "/v1/cache/lib_emb/988g89tszv/0123456789abcdef" and src.calls[-1][2]["rows"] == "7"
    assert S.remote_get(name, tmp_path / "y", src=src, ws="988g89tszv") and (tmp_path / "y").read_bytes() == b"payload"
    assert not S.remote_get("../etc.npz", tmp_path / "z", src=src, ws="988g89tszv")       # 名字不合规：不发请求


def test_install_off_by_default(monkeypatch):
    monkeypatch.delenv(S.ENV, raising=False)
    assert S.install() is False


def test_stale_lists_only_old_beyond_keep():
    now = datetime(2027, 3, 1, tzinfo=timezone.utc)
    items = [{"key": "a/1", "uploaded": "2027-02-28T00:00:00Z"}, {"key": "a/2", "uploaded": "2027-01-01T00:00:00Z"},
             {"key": "a/3", "uploaded": "2026-12-01T00:00:00Z"}, {"key": "a/4", "uploaded": "2027-02-20T00:00:00Z"},
             {"key": "b/1", "uploaded": "2026-01-01T00:00:00Z"}]
    got = sorted(x["key"] for x in S.stale(items, now=now, keep=2, days=30))
    assert got == ["a/2", "a/3"]                  # a 留最近两份（a/1、a/4）；b 只有一份，不动
