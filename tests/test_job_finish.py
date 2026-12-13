"""跑单收尾自动检查并标 main（finish）：spec 校验与执行方收尾步（GM2 12-13，用户令）。"""
import pytest

from guji_manager.jobs import runner as RN
from guji_manager.jobs import spec as SP


def _spec(**kw):
    base = {"kind": "rerun", "book": "061", "ws_glob": "995ejelvk0-*", "cv": "v0.10.63", "why": "t"}
    base.update(kw)
    return SP.normalize(base)


def test_finish_only_whole_book_rerun():
    s = _spec(finish={"promote": True})
    assert s["finish"] == {"main": "main", "ledger_book": None, "promote": True}
    with pytest.raises(SP.SpecError):
        _spec(finish=True, pages="1-5")
    with pytest.raises(SP.SpecError):
        _spec(finish={"bogus": 1})


def test_finish_does_not_change_fingerprint():
    assert SP.spec_hash(_spec()) == SP.spec_hash(_spec(finish=True))


class _Fake:
    """只借 Job.auto_finish，不起真执行方。"""
    auto_finish = RN.Job.auto_finish
    dry = False

    def __init__(self, passed, calls):
        self.spec = {"book": "061", "finish": {"main": "main", "promote": True}}
        self.pushed, self.pack_label, self.ws = True, "cv0.10.63-job1", "/w"
        self.passed, self.calls, self.events = passed, calls, []

    def ev(self, m, **k):
        self.events.append(m)

    def run_roundcheck(self, rc):
        self.calls.append(("check", rc["pack"], rc["main"]))
        self.rc_summary = {"pass": self.passed}

    def guji(self, *a, **k):
        self.calls.append(a)
        return "已标 main：x\n"


def test_auto_finish_promotes_when_passed():
    calls = []
    f = _Fake(True, calls)
    f.auto_finish()
    assert calls[0] == ("check", "cv0.10.63-job1", "main")
    assert calls[1][:3] == ("products", "pack", "promote") and "cv0.10.63-job1" in calls[1]


def test_auto_finish_does_not_promote_when_failed():
    calls = []
    f = _Fake(False, calls)
    f.auto_finish()
    assert len(calls) == 1 and any("未通过" in e for e in f.events)
