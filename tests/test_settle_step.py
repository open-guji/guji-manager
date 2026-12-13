import importlib.util
import subprocess
from pathlib import Path
import pytest


@pytest.fixture(autouse=True)
def _window_on(monkeypatch):
    monkeypatch.setenv("GUJI_WRITE_WINDOW", "1")    # 固定窗口缺省关；这里测开着时的判法


spec = importlib.util.spec_from_file_location("settle_step", Path(__file__).parent.parent / "scripts" / "settle_step.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

HEAD = "book\tvol\tcell\tu\titem\tevent\trecheck\n"


def fake(plan_rows, applied_rows=None, left_rows=(), apply_rc=0, apply_msg=""):
    calls = []

    def run(ws, rows, *flags):
        calls.append(flags)
        if "--apply" in flags:
            rs = plan_rows if applied_rows is None else applied_rows
            rows.write_text(HEAD + "".join(r + "\n" for r in rs), encoding="utf-8")
            return subprocess.CompletedProcess([], apply_rc, "", apply_msg)
        rs = plan_rows if len([c for c in calls if "--apply" not in c]) == 1 else left_rows
        rows.write_text(HEAD + "".join(r + "\n" for r in rs), encoding="utf-8")
        return subprocess.CompletedProcess([], 0, "", "")
    return run, calls


R = ["b\t1\t2:3\t5\ti1\te1\t0", "b\t1\t2:4\t6\ti2\te2\t0"]


def test_ok_parity():
    run, _ = fake(R)
    assert S.settle_one(Path("."), runner=run)[0] == "ok"


def test_nothing_to_do_never_applies():
    run, calls = fake([])
    assert S.settle_one(Path("."), runner=run)[0] == "ok"
    assert all("--apply" not in c for c in calls)


def test_dry_run_does_not_write():
    run, calls = fake(R)
    assert S.settle_one(Path("."), dry_run=True, runner=run)[0] == "ok"
    assert all("--apply" not in c for c in calls)


def test_window_skips_not_fails():
    run, _ = fake(R, apply_rc=1, apply_msg="✗ 现在是 殿本 写库窗口")
    assert S.settle_one(Path("."), runner=run)[0] == "skip"


def test_parity_mismatch_and_leftover_fail():
    run, _ = fake(R, applied_rows=R[:1])
    assert S.settle_one(Path("."), runner=run)[0] == "fail"
    run, _ = fake(R, left_rows=R[:1])
    assert S.settle_one(Path("."), runner=run)[0] == "fail"


def test_ensure_token_falls_back_to_prod():
    env = {"GUJI_DATA_TOKEN_PROD": "p"}
    S.ensure_token(env)
    assert env["GUJI_DATA_TOKEN"] == "p"
    env = {"GUJI_DATA_TOKEN": "r", "GUJI_DATA_TOKEN_PROD": "p"}
    S.ensure_token(env)
    assert env["GUJI_DATA_TOKEN"] == "r"           # 已给的不覆盖
    env = {}
    S.ensure_token(env)
    assert "GUJI_DATA_TOKEN" not in env


def test_report_error_annotation_and_summary(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))
    S.report([("w1", "fail", "x"), ("w2", "ok", "y")])
    assert "::error title=待审对账失败 w1::" in capsys.readouterr().out
    assert "❌ fail" in (tmp_path / "s.md").read_text(encoding="utf-8")


def test_no_token_fails_fast(monkeypatch):
    monkeypatch.delenv("GUJI_DATA_TOKEN", raising=False)
    monkeypatch.delenv("GUJI_DATA_TOKEN_PROD", raising=False)
    assert S.main(["--ws-root", "/nonexistent"]) == 1


def test_only_matches_book_id_prefix_of_dir():
    assert "96mid1ogzk" in S.book_ids("siku-zongmu", Path("/ws/96mid1ogzk-欽定四庫全書總目"))
    assert "siku-zongmu" in S.book_ids("siku-zongmu", Path("/ws/96mid1ogzk-欽定四庫全書總目"))
    assert "995ejelvk0" in S.book_ids("995ejelvk0", Path("/ws/995ejelvk0-quan-tang-wen"))
    assert "988g3f0wsu" not in S.book_ids("siku-zongmu", Path("/ws/96mid1ogzk-x"))


def test_wait_out_window_waits_until_minute_leaves():
    import datetime as dt
    ticks = iter([50, 55, 58, 3, 6, 7])
    now = lambda: dt.datetime(2026, 12, 7, 10, next(ticks), tzinfo=dt.timezone.utc)
    slept = []
    S.wait_out_window("995ejelvk0", now=now, sleep=slept.append)   # 全唐文 :45–:05
    assert len(slept) == 4
    assert S.wait_out_window("988g3f0wsu") == 0.0                   # 无窗口的书不等


def test_skip_gets_warning(capsys):
    S.report([("w", "skip", "在写库窗口内")])
    assert "::warning title=待审对账本轮被跳过 w::" in capsys.readouterr().out
