"""执行方定期把本进程的 manager 版本报到机器表（machine.manager_version），派单按表里的版本判断。"""
from guji_manager.jobs import runner as R
from guji_manager.jobs import store as S


class _DB:
    def __init__(self):
        self.calls = []

    def __call__(self, fn, *a, **kw):
        self.calls.append((fn, a))


def _setup(monkeypatch, backend="d1", uid="u-1"):
    monkeypatch.setattr(S, "backend", lambda: backend)
    monkeypatch.setattr(R, "_machine_uuid", lambda: uid)
    monkeypatch.setattr(R, "_machine_beat_next", 0.0)


def test_beat_reports_running_manager_version(monkeypatch):
    _setup(monkeypatch)
    db = _DB()
    R._machine_beat(db, "cc-B-7", force=True)
    (fn, (m,)), = db.calls
    assert fn is S.machine_report
    assert m["id"] == "cc-B-7" and m["uuid"] == "u-1"
    from guji_manager import __version__
    assert m["manager_version"] == __version__


def test_beat_is_rate_limited(monkeypatch):
    _setup(monkeypatch)
    now = [1000.0]
    monkeypatch.setattr(R.time, "time", lambda: now[0])
    db = _DB()
    R._machine_beat(db, "cc-B-7")          # 第一次报
    now[0] += R.MACHINE_BEAT_S - 1
    R._machine_beat(db, "cc-B-7")          # 没到间隔，不报
    now[0] += 2
    R._machine_beat(db, "cc-B-7")          # 到了，再报
    assert len(db.calls) == 2


def test_beat_skipped_without_d1_or_machine_id_or_uuid(monkeypatch):
    db = _DB()
    _setup(monkeypatch, backend="pg")
    R._machine_beat(db, "cc-B-7", force=True)
    _setup(monkeypatch)
    R._machine_beat(db, "worker-7", force=True)          # 不是机器 id 的老名字
    _setup(monkeypatch, uid=None)
    R._machine_beat(db, "cc-B-7", force=True)           # 没有 uuid
    assert db.calls == []


def test_beat_failure_does_not_raise(monkeypatch):
    _setup(monkeypatch)
    said = []

    def boom(fn, *a, **kw):
        raise RuntimeError("D1 不通")

    R._machine_beat(boom, "cc-B-7", say=said.append, force=True)
    assert any("心跳没成" in s for s in said)
