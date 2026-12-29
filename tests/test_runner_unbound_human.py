"""#31329（12-23）：cv 报人裁过半没绑上现格，单子却 succeeded。整册单改 blocked，部分页单只提示。"""
import pytest

from guji_manager.jobs import runner as R

OUT = "human_chars(118)：60 条定字事件里 60 条没绑上现格（超过一半）——多半是本机缺这册的切分产物"


def _job(pages="all"):
    j = object.__new__(R.Job)
    j.dry, j.spec, j.id, j.aid = False, {"pages": pages, "book": "118"}, 1, 1
    j.evs, j.res = [], []
    j.ev = lambda msg, **kw: j.evs.append((msg, kw))
    j.db = lambda *a, **k: j.res.append(a)
    return j


def test_whole_volume_blocked(monkeypatch):
    monkeypatch.delenv("GUJI_JOBS_ALLOW_UNBOUND_HUMAN", raising=False)
    with pytest.raises(R.StageError) as e:
        _job()._check_unbound_human(OUT)
    assert e.value.outcome == "blocked" and "结果不可用" in str(e.value)


def test_partial_pages_only_info_and_no_warning_passes(monkeypatch):
    monkeypatch.delenv("GUJI_JOBS_ALLOW_UNBOUND_HUMAN", raising=False)
    j = _job("62,157")
    j._check_unbound_human(OUT)
    assert j.evs and j.evs[0][1].get("level") == "info"
    _job()._check_unbound_human("没有警告")          # 真没人裁的册 cv 不打警告：不拦
    monkeypatch.setenv("GUJI_JOBS_ALLOW_UNBOUND_HUMAN", "1")           # 放行口 12-28 已删：设了报错
    with pytest.raises(SystemExit, match="GUJI_JOBS_ALLOW_UNBOUND_HUMAN"):
        _job()._check_unbound_human(OUT)
