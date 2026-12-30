# -*- coding: utf-8 -*-
"""回归测试：
1. settle_sync._stamp_voted 遇偶发 DB 异常会重试并在持续失败时记录告警与 stats（不再静默吞错）；
2. land_web.admin_stale_same_ballot 仅放行 admin 会员、char_only=True、未确认 reader 票；
3. land_web.nothing_to_write 在仅存在待回填 admin 同字票时不会提前退出；
4. collect-all.yml「待审对账」步刷新 book-text 且传入 JOBSDB_TOKEN。
"""
from __future__ import annotations

from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guji_manager import land_web as LW
from guji_manager.review import settle_sync as SS


class _FakeRes:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FlakyConn:
    def __init__(self, fail_times: int, rows=None):
        self.fail_times = fail_times
        self.calls = 0
        self._rows = rows if rows is not None else []

    def execute(self, sql, params):
        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError(f"transient D1 500 #{self.calls}")
        if "e.u IS NULL" in sql:
            return _FakeRes([])
        return _FakeRes(self._rows)


def test_stamp_voted_retries_then_succeeds(capsys):
    rows = [(123, "KPMPK8HK", 1798663955663, "003", 1798663955663)]
    conn = _FlakyConn(fail_times=2, rows=rows)
    events = [{"u": 123, "key": "03:111:5:21", "voter": "KPMPK8HK", "ts": "2026-12-30T21:32:17Z", "shape": "毋"}]
    stats = {}
    sleeps = []
    SS._stamp_voted(conn, "988g3f0wsu", events, stats=stats, retries=2, sleep_fn=sleeps.append)
    assert events[0]["voted_ts"] == "2026-12-30T20:52:35Z"
    assert sleeps == [0.5, 1.0]
    assert "stamp_voted_errors" not in stats
    assert capsys.readouterr().err == ""


def test_stamp_voted_exhausted_warns_and_records_stats(capsys, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    conn = _FlakyConn(fail_times=5)
    events = [{"u": 123, "key": "03:111:5:21", "voter": "KPMPK8HK", "ts": "2026-12-30T21:32:17Z", "shape": "毋"}]
    stats = {}
    sleeps = []
    SS._stamp_voted(conn, "988g3f0wsu", events, stats=stats, retries=2, sleep_fn=sleeps.append)
    assert "voted_ts" not in events[0]
    assert conn.calls == 3
    assert len(stats["stamp_voted_errors"]) == 1
    err = capsys.readouterr().err
    assert "::warning title=settle_sync 读读者票失败::" in err
    assert "transient D1 500" in err


def test_stamp_voted_nu_ball_failure_warns(capsys):
    class _ConnNuFail:
        def __init__(self):
            self.n = 0

        def execute(self, sql, params):
            self.n += 1
            if "e.u IS NULL" in sql:
                raise RuntimeError("nu_ball timeout")
            return _FakeRes([])

    conn = _ConnNuFail()
    events = [{"u": 123, "key": "03:111:5:21", "voter": "KPMPK8HK", "ts": "2026-12-30T21:32:17Z", "shape": "毋"}]
    stats = {}
    SS._stamp_voted(conn, "988g3f0wsu", events, stats=stats, retries=1, sleep_fn=lambda _: None)
    assert len(stats["stamp_voted_errors"]) == 1
    assert "读无u读者票失败" in capsys.readouterr().err


def _sample_ballot(**overrides):
    v = {
        "voter": "KPMPK8HK",
        "role": "admin",
        "choice": "char",
        "char": "大",
        "_td": {"id": "cr:i:988g3f0wsu:pi_1:KPMPK8HK~1", "ws": "988g3f0wsu", "level": "reader", "confirmed": 0},
    }
    v.update(overrides)
    return v


def test_admin_stale_same_ballot_strict_guards():
    # staff 会员（admin / editor / reviewer）允许回填
    for role in ("admin", "editor", "reviewer", "Admin"):
        assert LW.admin_stale_same_ballot(_sample_ballot(role=role), {"char_only": True}) is True
    # 框／列没核过（非 char_only）：不自动确认
    assert LW.admin_stale_same_ballot(_sample_ballot(), {"char_only": False}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(), {}) is False
    # reader、空角色、匿名号：一律不自动确认
    assert LW.admin_stale_same_ballot(_sample_ballot(role="reader"), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(role=""), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(role=None), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(voter="0123456789abcdef", role="admin"), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(voter="0123456789abcdef", role="anon"), {"char_only": True}) is False
    # 无字票／已确认／非 reader 级／缺 _td：不重复回填
    assert LW.admin_stale_same_ballot(_sample_ballot(choice="unrec"), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(choice="figure"), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(_td={"id": "x", "ws": "w", "level": "reader", "confirmed": 1}), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(_td={"id": "x", "ws": "w", "level": "human", "confirmed": 0}), {"char_only": True}) is False
    assert LW.admin_stale_same_ballot(_sample_ballot(_td=None), {"char_only": True}) is False


def test_nothing_to_write_respects_extra():
    assert LW.nothing_to_write(False, [], [], extra=[_sample_ballot()]) is True
    assert LW.nothing_to_write(True, [], [], extra=[]) is True
    assert LW.nothing_to_write(True, [], [], extra=[_sample_ballot()]) is False


def test_collect_all_workflow_settle_step_refreshes_bt_and_has_jobsdb_token():
    wf = (Path(__file__).resolve().parents[1] / ".github" / "workflows" / "collect-all.yml").read_text(encoding="utf-8")
    idx = wf.index("- name: 待审对账")
    end = wf.index("- name: 刷看板待审数", idx)
    block = wf[idx:end]
    assert "JOBSDB_TOKEN: ${{ secrets.GUJI_DATA_TOKEN_PROD }}" in block
    assert "git -C \"$GUJI_BOOK_TEXT\" fetch --depth=1 origin dev" in block
    assert "git -C \"$GUJI_BOOK_TEXT\" reset --hard origin/dev" in block
    assert "删这个 false" not in block
