"""cv #2322：pipeline 某步这批页全失败退 4——执行方照收输出、记第一条失败页，原因写失败的那几步。"""
import io

import pytest

from guji_manager.jobs import runner as R

OUT4 = """== row_segment Step3 单列文字切分：2 页
row_segment p1: 失败 TypeError: boom
row_segment p2: 失败 TypeError: boom
  ⚠ 2 页失败（如 p1、p2），没自动存包；见上面各步的「失败」行
  ✗ row_segment：2/2 页失败（p1、p2）；首条错误：TypeError: boom
  ✗ 有步骤整步失败，退出码 4
"""


def _job(out, code):
    j = object.__new__(R.Job)
    j.id, j.aid, j.ws, j.prep_override = 1, 1, "/ws", {}
    j.spec = {"pipeline": "keben_body_v2", "book": "01", "pages": "all", "force": False,
              "steps": {"from": None, "to": None}}
    j.log = io.StringIO()
    j.results = []
    j.db = lambda fn, *a, **kw: j.results.append((a, kw))
    j._migrate_decide_name = lambda: None

    def guji(*args, ok=(0,), **kw):
        assert R.EXIT_STEP_FAILED in ok
        j.last_code = code
        return out
    j.guji = guji
    return j


def test_exit4_names_failed_step_and_keeps_first_failures():
    j = _job(OUT4, 4)
    with pytest.raises(R.StageError) as e:
        j.run_pipeline()
    assert e.value.code == 4
    assert "row_segment：2/2 页失败" in str(e.value) and "有步骤整步失败" not in str(e.value)
    names = [a[3] for a, _ in j.results]
    assert "pipeline" in names and "first_failures" in names


def test_partial_failure_exit0_still_failed():
    out = OUT4.replace("  ✗ row_segment：2/2", "  ⚠ row_segment：2/3").replace("  ✗ 有步骤整步失败，退出码 4\n", "")
    j = _job(out, 0)
    with pytest.raises(R.StageError) as e:
        j.run_pipeline()
    assert "2 页失败" in str(e.value) and e.value.code is None
