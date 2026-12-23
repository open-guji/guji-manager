"""看板书名走中心库连接、读失败退避（12-23 Web：任务库每 10 分钟 510 次 no such table: progress_volume）；DecisionsClient 带 x-guji-src。"""
from __future__ import annotations

import io
import json

from guji_manager.jobs import board as B


def _reset():
    B._titles.update(at=0.0, ok=False, v={})


def test_titles_use_central_not_jobs_and_cache(monkeypatch):
    _reset()
    calls = []

    def central(fn):
        calls.append(1)
        return [{"book_id": "99k3i35yww", "t": "脈經"}]
    monkeypatch.setattr(B, "_central_db", lambda: central)
    assert B._book_titles(now=1000.0) == {"99k3i35yww": "脈經"}
    assert B._book_titles(now=1000.0 + 600) == {"99k3i35yww": "脈經"} and len(calls) == 1      # 缓存期内不重读
    assert B._book_titles(now=1000.0 + B._TITLES_TTL_S + 1) and len(calls) == 2


def test_titles_failure_backs_off(monkeypatch):
    _reset()
    calls = []

    def central(fn):
        calls.append(1)
        raise RuntimeError("no such table: progress_volume")
    monkeypatch.setattr(B, "_central_db", lambda: central)
    for dt in (0, 30, 300, 800):                       # 退避期内每拍都来也只读一次
        assert B._book_titles(now=5000.0 + dt) == {}
    assert len(calls) == 1
    B._book_titles(now=5000.0 + B._TITLES_FAIL_S + 1)
    assert len(calls) == 2


def test_table_does_not_query_progress_on_jobs_conn():
    import inspect
    src = inspect.getsource(B._table)
    assert "progress.volume" not in src and "_book_titles(sync=False)" in src


def test_render_does_not_wait_for_titles(monkeypatch):
    """看板渲染（sync=False）缓存过期也立刻返回旧值，刷新放后台，run-one／work 不等中心库。"""
    import threading
    _reset()
    gate = threading.Event()
    started = threading.Event()

    def central(fn):
        started.set()
        gate.wait(5)
        return [{"book_id": "b", "t": "书"}]
    monkeypatch.setattr(B, "_central_db", lambda: central)
    assert B._book_titles(now=100.0, sync=False) == {}            # 立刻返回空，没卡在 gate 上
    assert started.wait(2)
    gate.set()
    for _ in range(100):
        if B._titles["ok"]:
            break
        import time as _t
        _t.sleep(0.02)
    assert B._book_titles(now=101.0, sync=False) == {"b": "书"}
