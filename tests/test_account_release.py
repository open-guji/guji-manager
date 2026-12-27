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
