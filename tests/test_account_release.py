import pytest

from guji_manager import account_release as X


def _r(state, why="x"):
    return ["汉书", "988g89tszv", "33", "页", "128", state, why, "", "src", "d", "w"]


def test_only_swapped_image_rows_may_be_auto_registered():
    X.check_gone([_r("换图待核")], "ai-team domain/CV/A22/换图核对-1227.md")           # 通过
    with pytest.raises(SystemExit):
        X.check_gone([_r("已知错位")], "ai-team domain/CV/A22/换图核对-1227.md")       # 别的状态不代登
    with pytest.raises(SystemExit):
        X.check_gone([_r("换图待核"), _r("整册停")], "ai-team domain/CV/A22/换图核对-1227.md")


def test_evidence_must_look_real(tmp_path):
    with pytest.raises(SystemExit):
        X.check_gone([_r("换图待核")], "已核过")
    with pytest.raises(SystemExit):
        X.check_gone([_r("换图待核")], "domain/CV/A22/不存在.md", ai_team=tmp_path)
    (tmp_path / "domain/CV/A22").mkdir(parents=True)
    (tmp_path / "domain/CV/A22/有.md").write_text("x")
    X.check_gone([_r("换图待核")], "domain/CV/A22/有.md", ai_team=tmp_path)


def test_plan_removes_only_matching_reason_row():
    rows = [_r("已知错位", "错位"), _r("换图待核", "换图")]
    keep, gone = X.plan(rows, [("988g89tszv", "33", "页", "128", "换图")])
    assert [r[5] for r in keep] == ["已知错位"] and [r[5] for r in gone] == ["换图待核"]      # 同页另一原因仍在，页仍停


def _row(ws, vol, grain, key, st, why):
    return ["汉书", ws, vol, grain, key, st, why, "x", "y", "t", "w"]


def _setup(tmp_path):
    reg = tmp_path / "账校准登记表.tsv"
    old = tmp_path / "换图待核.tsv"
    from guji_manager import account_registry as R
    rows = [_row("w", "1", "页", "5", "已知错位", "错位A"), _row("w", "1", "页", "5", "换图待核", "换图B"), _row("w", "2", "页", "9", "换图待核", "换图C")]
    R.write(rows, reg)
    old.write_text("书\tws\t册\t页\n三国志\tw\t1\t5\n三国志\tw\t2\t9\n", encoding="utf-8")
    return reg, old, rows


def test_legacy_removed_together_and_other_reason_stays(tmp_path):
    reg, old, rows = _setup(tmp_path)
    keep, gone = X.plan(rows, [("w", "1", "页", "5", "换图")])
    leg = X.legacy_text_after(gone, old)
    assert leg[1] == 1 and "\tw\t1\t5" not in leg[0] and "\tw\t2\t9" in leg[0]
    X.write_both(keep, leg, reg, old)
    from guji_manager import account_registry as R
    got = [r for r in R._rows(reg, len(R.HEADER))]
    assert any(r[4] == "5" and r[5] == "已知错位" for r in got)           # 同页另一原因仍停
    assert not any(r[4] == "5" and r[5] == "换图待核" for r in got)
    assert "\tw\t1\t5" not in old.read_text(encoding="utf-8")


def test_write_failure_leaves_both_unchanged(tmp_path, monkeypatch):
    reg, old, rows = _setup(tmp_path)
    before = (reg.read_bytes(), old.read_bytes())
    keep, gone = X.plan(rows, [("w", "1", "页", "5", "换图")])
    leg = X.legacy_text_after(gone, old)
    real = X.os.replace
    calls = {"n": 0}

    def boom(a, b):
        calls["n"] += 1
        if calls["n"] == 2:             # 登记表已替换、旧名单替换时失败
            raise OSError("disk")
        return real(a, b)
    monkeypatch.setattr(X.os, "replace", boom)
    import pytest
    with pytest.raises(OSError):
        X.write_both(keep, leg, reg, old)
    assert (reg.read_bytes(), old.read_bytes()) == before
