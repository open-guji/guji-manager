"""底包产物过期（StaleRenderError）出现一次就停，不跑完整册再失败（12-22 #31150 一张 20 分钟、24 页失败）。"""
import sys
import threading

import pytest

from guji_manager.jobs import runner as R


def _job(tmp_path):
    j = object.__new__(R.Job)
    j.dry, j.spec = False, {}
    j.cancel = threading.Event()
    j.proc = None
    j.progress = None
    j.dir = tmp_path
    j.evs = []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    j._w = lambda *a, **k: None
    j.env = lambda write=False: {"PATH": "/usr/bin:/bin"}
    return j


SCRIPT = ("import sys,time\n"
          "print('a p1: 完成',flush=True)\n"
          "print('a p2: 失败 PatchUnavailable: StaleRenderError: column_raw 尺寸不符',flush=True)\n"
          "time.sleep(60)\nprint('不该跑到这里',flush=True)\n")


def test_stale_render_aborts_early(tmp_path):
    j = _job(tmp_path)
    with pytest.raises(R.StageError) as e:
        j.sh([sys.executable, "-c", SCRIPT], abort_on=R.STALE_ABORT)
    assert "提前停止" in str(e.value) or "已提前停止" in str(e.value)
    assert e.value.outcome == "failed" and "column_warp" in str(e.value)
    assert j.proc is None and any("提前停止" in m for m, _k in j.evs)


def test_no_abort_without_stale_line(tmp_path):
    j = _job(tmp_path)
    out = j.sh([sys.executable, "-c", "print('a p1: 完成')"], abort_on=R.STALE_ABORT)
    assert "完成" in out


def test_stale_error_is_not_env_failure():
    assert not R._is_missing_pack("run", "StaleRenderError")
