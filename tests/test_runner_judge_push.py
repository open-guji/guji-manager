"""判官包收尾：只有开跑前真取过（写了取回记录）才存；只跑下游的单不再白起子进程报「没有取回记录」（12-11 性能复查）。"""
from guji_manager.jobs import runner as R


def _job(pull_out):
    j = object.__new__(R.Job)
    j.dry, j.ws = False, "/ws"
    j.spec = {"book": "031", "steps": {"from": "char_decide", "to": None}, "pipeline": None}
    j.evs, j.calls = [], []
    j.ev = lambda msg, **kw: j.evs.append(msg)

    def guji(*args, **kw):
        j.calls.append(args[:2])
        return pull_out if args[1] == "pull-judge" else "判官包：存 1 份 1.0 MB，3 个窗口（本单新算 3），删旧 0 份"
    j.guji = guji
    return j


def test_push_skipped_when_pull_skipped(monkeypatch):
    monkeypatch.delenv("GUJI_JUDGE_SHARE", raising=False)
    j = _job("判官包：这一段不含 row_segment，不取")
    j.pull_judge()
    j.push_judge()
    assert ("cache", "push-judge") not in j.calls
    assert "不存" in j.evs[-1]


def test_push_runs_after_real_pull(monkeypatch):
    monkeypatch.delenv("GUJI_JUDGE_SHARE", raising=False)
    j = _job("判官包：取回 0 份 0.0 MB，0 个窗口（新写 0），本机已有跳过 0 份")
    j.pull_judge()
    j.push_judge()
    assert ("cache", "push-judge") in j.calls
    assert j.evs[-1].startswith("存 1 份")


def test_push_skipped_when_pull_failed(monkeypatch):
    monkeypatch.delenv("GUJI_JUDGE_SHARE", raising=False)
    j = _job("")

    def boom(*a, **k):
        j.calls.append(a[:2])
        if a[1] == "pull-judge":
            raise R.StageError("failed", "OSError: [Errno 28] No space left on device")
        return ""
    j.guji = boom
    j.pull_judge()
    j.push_judge()
    assert ("cache", "push-judge") not in j.calls
