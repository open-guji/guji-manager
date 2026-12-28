"""看板发布：快照时间读得出（d1conn 游标 description 是元组）、force 也不重发太新的快照、失败不立刻重试。"""
from __future__ import annotations

from guji_manager.jobs import board as B


class _Cur:
    def __init__(self, cols, rows):
        self.description = [(c,) for c in cols]
        self._rows = rows

    def fetchall(self):
        return self._rows


def test_dict_rows_accepts_tuple_description():
    assert B._dict_rows(_Cur(["at"], [("2026-12-28T09:00:00Z",)])) == [{"at": "2026-12-28T09:00:00Z"}]


def test_force_skips_fresh_snapshot(monkeypatch):
    built = []
    monkeypatch.setattr(B, "_snapshot_age", lambda now=None: 5.0)
    B._last = 0.0
    assert B.publish(lambda fn: built.append(1), force=True) is None and not built
    assert B.publish(lambda fn: built.append(1), force=True, min_age=0) is None and built      # 手动：一定发（这里 build 返回 None 报错被吞，只看确实去 build 了）


def test_failure_backs_off_not_immediate(monkeypatch):
    import time
    monkeypatch.setattr(B, "_snapshot_age", lambda now=None: None)
    monkeypatch.setattr(B, "_report", lambda *a, **k: None)
    B._fails, B._last = 0, 0.0

    def boom(fn):
        raise RuntimeError("D1 DB exceeded its CPU time limit")
    t0 = time.time()
    assert B.publish(boom, force=True) is None
    assert B._last > t0 - B._MIN_GAP_S + 30          # 下一次至少要等一分钟左右，不是下一拍
