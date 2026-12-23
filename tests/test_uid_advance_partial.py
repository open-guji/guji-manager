"""执行机收尾前补账遇退出码 3（有平移页被跳过）：记 partial、列完整页号、不当失败（CV0 12-23）。"""
from guji_manager.jobs import runner as R


def _job():
    j = object.__new__(R.Job)
    j.spec = {"book": "12", "pages": "all"}
    j.ws, j.id, j.aid = "/ws", "j1", "a1"
    j.evs, j.res = [], []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    j.db = lambda fn, *a, **k: j.res.append((a, k))
    return j


def test_exit3_is_partial_not_failure():
    j = _job()
    pages = list(range(30, 70, 2))                   # 20 页，不被截断
    def g(*a, **k):
        raise R.StageError("failed", f"guji uid advance 退出码 3：✗ 退出码 3：已入账，跳过平移页 {pages}", 3)
    j.guji = g
    j._uid_advance_local()
    data = j.res[0][1]["data"]
    assert data == {"ok": "partial", "shift_skipped": pages}
    assert "跳过平移页" in j.evs[0][0] and j.evs[0][1]["level"] == "warn" and "失败" not in j.evs[0][0]


def test_other_failure_still_fails():
    j = _job()
    def g(*a, **k):
        raise R.StageError("failed", "boom", 1)
    j.guji = g
    j._uid_advance_local()
    assert j.res[0][1]["data"]["ok"] is False
