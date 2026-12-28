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
    return types.SimpleNamespace(book=types.SimpleNamespace(id="b", all_pages=lambda: [1, 2, 3, 4, 5, 6]), cache=types.SimpleNamespace(root=tmp_path),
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


def test_warm_subset_keeps_whole_book_total_and_skip_list(tmp_path, monkeypatch):
    import json
    import guji_manager._cv as _cv
    monkeypatch.setattr(_cv, "page_key", lambda p: f"p{p}", raising=False)
    monkeypatch.setattr(cw, "ProcessPoolExecutor", _Ex)
    monkeypatch.setattr(cw, "_stamp_pass", lambda *a, **k: set())
    monkeypatch.setattr(cw, "_warm_page", lambda pg: (pg, 1, "boom" if pg == 2 else None))
    ctx = _ctx(tmp_path)
    cw.warm(ctx, "pl", [1, 2], 1, log=lambda s: None)               # 只热 1、2 两页：总数仍按整册 6 页记
    path = cw.progress_path(ctx)
    d = json.loads(path.read_text(encoding="utf-8"))
    assert d["total"] == 6 and sorted(d["done"]) == ["1"] and list(d["failed"]) == ["2"] and cw.is_incomplete(path)
    (tmp_path / "b" / cw.SKIP_FILE).write_text("2", encoding="utf-8")     # 人工跳过一直失败的第 2 页
    r = cw.warm(ctx, "pl", [1, 2], 1, log=lambda s: None)
    d = json.loads(path.read_text(encoding="utf-8"))
    assert r["manual_skip"] == [2] and d["done"]["2"] == "skipped" and not d["failed"]
    cw.warm(ctx, "pl", [3, 4, 5, 6], 1, log=lambda s: None)
    assert len(json.loads(path.read_text(encoding="utf-8"))["done"]) == 6 and not cw.is_incomplete(path)   # 6 页（含人工跳过的第 2 页）都有记录＝整册完成
