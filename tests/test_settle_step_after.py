"""对账后接手看板待审数刷新与心跳（0.8.194 撤了 runner 对账后）。"""
import importlib.util
import pathlib
import subprocess

_p = pathlib.Path(__file__).resolve().parent.parent / "scripts" / "settle_step.py"
_spec = importlib.util.spec_from_file_location("settle_step", _p)
S = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(S)


def test_after_settle_refreshes_marked_books_and_beats():
    beats, cmds = [], []

    def run(cmd, **kw):
        cmds.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    S.after_settle([("w1", "ok", "标 resolved 3 条，写后重算为 0"), ("w2", "ok", "没有要标的条目"), ("w3", "fail", "x")],
                   False, run=run, beat=lambda t, m, dry_run=False: beats.append((t, m, dry_run)), last_full=lambda ws: 1.0)
    assert cmds == [["guji-manager", "progress-sync", "--fix", "--pending-only", "--book", "w1"]]      # w2 刚整册刷过，不刷
    assert beats[0][0] == "pending-settle" and "标 resolved 3 条" in beats[0][1] and "失败 1" in beats[0][1]
    assert beats[1][0] == "progress-sync-full:w1" and beats[-1][0] == "progress-sync" and "1/1" in beats[-1][1]


def test_after_settle_daily_full_refresh_for_unmarked_books():
    cmds, beats = [], []
    S.after_settle([("w1", "ok", "没有要标的条目"), ("w2", "ok", "没有要标的条目")], False,
                   run=lambda c, **k: cmds.append(c[-1]) or subprocess.CompletedProcess(c, 0, "", ""),
                   beat=lambda t, m, dry_run=False: beats.append(t), last_full=lambda ws: None if ws == "w1" else 25.0)
    assert cmds == ["w1", "w2"] and "progress-sync-full:w1" in beats and "progress-sync-full:w2" in beats


def test_after_settle_no_refresh_when_recently_full_and_nothing_marked():
    cmds = []
    S.after_settle([("w1", "ok", "没有要标的条目")], False, run=lambda c, **k: cmds.append(c),
                   beat=lambda *a, **k: None, last_full=lambda ws: 2.0)
    assert cmds == []


def test_after_settle_dry_run_writes_no_progress():
    beats, cmds = [], []
    S.after_settle([("w1", "ok", "演练：待标 3 条（--dry-run 不写）")], True, run=lambda c, **k: cmds.append(c),
                   beat=lambda t, m, dry_run=False: beats.append((t, dry_run)))
    assert cmds == [] and beats == [("pending-settle", True)]
