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
    B._fails, B._last, B._retry_at = 0, 0.0, 0.0
    built = []

    def boom(fn):
        built.append(1)
        raise RuntimeError("D1 DB exceeded its CPU time limit")
    t0 = time.time()
    assert B.publish(boom, force=True) is None and len(built) == 1
    assert B._retry_at >= t0 + 59                    # 下一次至少要等一分钟左右，不是下一拍
    assert B.publish(boom, force=True) is None and len(built) == 1      # force 也等退避：不重新 build
    assert B.publish(boom, force=True, min_age=0) is None and len(built) == 2   # 手动一定试
    B._retry_at = 0.0


def test_skipped_force_gets_caught_up(monkeypatch):
    """force 因快照太新被跳过后，非 force 的下一次发布只要快照过了 30 秒就补写，不等 5 分钟。"""
    import time
    B._dirty, B._last = False, 0.0
    ages = iter([5.0, 40.0])
    monkeypatch.setattr(B, "_snapshot_age", lambda now=None: next(ages))
    built = []
    table = {"rows": [{"status": "在跑"}]}

    def db(fn, *a, **k):
        built.append(1)
        return table if fn is B.build else None
    monkeypatch.setattr(B, "_central", lambda fn, t, x: None)
    assert B.publish(db, force=True) is None and B._dirty and not built
    B._last = time.time() - B._MIN_GAP_S - 1                 # 节流已过（真实里由退避时间换算）
    assert B.publish(db) == table and not B._dirty          # 快照 40 秒前：补写


def test_event_floor_id_binary_search():
    from guji_manager.jobs import perf_push as P
    import datetime as dt
    now = dt.datetime.now(dt.timezone.utc)
    ev = [(i, (now - dt.timedelta(hours=100 - i)).strftime("%Y-%m-%dT%H:%M:%S.000Z")) for i in range(1, 101)]

    class C:
        def q(self, sql, args=None):
            if "ORDER BY id DESC" in sql:
                return [{"id": ev[-1][0]}]
            rows = [r for r in ev if r[0] >= args[0]][:1]
            return [{"id": r[0], "at": r[1]} for r in rows]
    # 近 10 小时：at >= now-10h 的最小 id 是 91（100-i<=10 → i>=90 的边界，允许差 1）
    got = P._event_floor_id(C(), 10 * 3600)
    assert 89 <= got <= 91


def test_success_resets_fails_and_adds_data_at(monkeypatch):
    B._fails, B._last, B._retry_at, B._dirty = 3, 0.0, 0.0, False
    monkeypatch.setattr(B, "_snapshot_age", lambda now=None: None)
    monkeypatch.setattr(B, "_central", lambda fn, t, x: puts.append(x))
    puts = []
    table = {"rows": [{"status": "在跑"}], "data_at": "12-28 01:00:00"}
    assert B.publish(lambda fn, *a, **k: table if fn is B.build else None, force=True) == table
    assert B._fails == 0 and "数据时刻 12-28 01:00:00" in puts[0]


def test_build_note_has_data_at():
    import datetime as dt
    import inspect
    src = inspect.getsource(B._table)
    assert "data_at" in src and "数据时刻" in src


def test_report_has_utc_stamp(monkeypatch, capsys):
    B._report(lambda fn: None, "看板写不上")
    err = capsys.readouterr().err
    assert err.startswith("[board] 20") and "Z 看板写不上" in err
