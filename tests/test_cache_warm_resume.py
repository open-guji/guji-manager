"""cache warm 可续跑：每页渲完记进度，被杀后重来只热没热的页（GM2 12-28 康熙 04）。"""
import types
from concurrent.futures import Future
from pathlib import Path

from guji_manager.ops import cache_warm as cw


class _Ex:
    def __init__(self, *a, **k): pass
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def submit(self, fn, *a):
        f = Future()
        try:
            f.set_result(fn(*a))
        except BaseException as e:   # noqa: BLE001
            f.set_exception(e)
        return f


def _ctx(tmp_path):
    return types.SimpleNamespace(book=types.SimpleNamespace(id="b"), cache=types.SimpleNamespace(root=tmp_path),
                                 cache_stamp=lambda kind, pk: "S1")


def test_warm_resumes_from_progress(tmp_path, monkeypatch):
    import guji_manager._cv as _cv
    monkeypatch.setattr(_cv, "page_key", lambda p: f"p{p}", raising=False)
    monkeypatch.setattr(cw, "ProcessPoolExecutor", _Ex)
    monkeypatch.setattr(cw, "_stamp_pass", lambda *a, **k: set())
    seen = []
    def fake(pg):
        seen.append(pg)
        return pg, 3, ("boom" if pg == 4 else None)
    monkeypatch.setattr(cw, "_warm_page", fake)
    ctx = _ctx(tmp_path)
    logs = []
    r = cw.warm(ctx, "pl", [1, 2, 3, 4], 2, log=logs.append)
    assert sorted(seen) == [1, 2, 3, 4] and r["failed"] == {4: "boom"} and r["skipped"] == 0
    path = cw.progress_path(ctx)
    assert cw.is_incomplete(path) is True                      # 4 页只完成 3 页：没跑完
    seen.clear()
    r = cw.warm(ctx, "pl", [1, 2, 3, 4], 2, log=logs.append)
    assert seen == [4] and r["skipped"] == 3                   # 重来只热没热完的页
    # 缓存戳变了（产物换了）：已记的页不再算数，全部重热
    ctx.cache_stamp = lambda kind, pk: "S2"
    seen.clear()
    cw.warm(ctx, "pl", [1, 2], 2, log=logs.append)
    assert sorted(seen) == [1, 2]
