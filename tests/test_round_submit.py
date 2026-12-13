import argparse

import pytest

from guji_manager.jobs import cli, round_submit as R


def _args(extra=()):
    p = argparse.ArgumentParser()
    cli.fill(p)
    return p.parse_args(["submit-round", "--book-id", "995ejelvk0", "--vols", "061,062,063", "--cv", "v0.10.63",
                         "--why", "重标", *extra])


def test_vol_argv_dry_run_and_pin():
    a = _args(["--pin", "0.7.146", "--batch", "rb1", "--ws-repo", "o/r"])
    argv = R.vol_argv(a, "061")
    assert argv[:6] == ["--kind", "rerun", "--book", "061", "--book-id", "995ejelvk0"]
    assert "--dry-run" in argv and ["--manager-pin", "0.7.146"] == argv[argv.index("--manager-pin"):][:2]
    assert "--dry-run" not in R.vol_argv(_args(["--go"]), "061")


def test_pin_and_min_exclusive():
    with pytest.raises(SystemExit):
        _args(["--pin", "0.7.1", "--manager-min", "0.7.0"])


def test_main_continues_after_failure_and_writes_ledger(tmp_path, capsys):
    calls = []

    def fake(argv):
        calls.append(argv[argv.index("--book") + 1])
        if argv[argv.index("--book") + 1] == "062":
            raise SystemExit("✗ 没有这册")
        print("已排队 #%d：x" % (100 + len(calls)))

    led = tmp_path / "l.tsv"
    rc = R.main(_args(["--go", "--ledger", str(led)]), run_one=fake)
    assert rc == 1 and calls == ["061", "062", "063"]
    assert [l.split("\t")[:3] for l in led.read_text().splitlines()] == [["061", "rerun", "101"], ["063", "rerun", "103"]]
    assert "失败：062" in capsys.readouterr().out


def test_max_limits_and_dry_run_has_no_ledger(tmp_path):
    seen = []
    R.main(_args(["--max", "2", "--ledger", str(tmp_path / "l.tsv")]), run_one=lambda argv: seen.append(argv))
    assert len(seen) == 2 and not (tmp_path / "l.tsv").exists()


def test_vol_argv_finish_by_default_whole_book_only():
    assert "--finish" in R.vol_argv(_args(), "061")                       # 整册缺省带：跑单收尾自动检查并标 main
    assert "--finish" not in R.vol_argv(_args(["--no-finish"]), "061")
    assert "--finish" not in R.vol_argv(_args(["--pages", "1-10"]), "061")  # 局部页的包不能标 main
