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


def test_release_edits_all_legacy_lists_and_parity_stays_clean(tmp_path):
    """12-28 殿本撤 7 行只改了旧名单、登记表没跟：现在撤停一次同撤两处，对账保持为空；同页另一原因的旧名单行不动。"""
    from guji_manager import account_registry as R
    (tmp_path / "停落名单-页.tsv").write_text("书\tws\t册\t页\t原因\n殿本\tw\t43\t9\t框错\n殿本\tw\t43\t9\t别的原因\n殿本\tw\t34\t118\t框错\n", encoding="utf-8")
    (tmp_path / "换图待核.tsv").write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    (tmp_path / "停落名单-u.tsv").write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n殿本\tw\t43\t1:9:20\t125\t甲\t乙\n殿本\tw\t43\t1:9:21\t126\t丙\t丁\n", encoding="utf-8")
    reg = tmp_path / "账校准登记表.tsv"
    R.write(R.build_from_legacy(tmp_path), reg)
    rows = list(R._rows(reg, len(R.HEADER)))
    keep, gone = X.plan(rows, [("w", "43", "页", "9", "框错"), ("w", "43", "u", "125", "")])
    assert len(gone) == 2
    edits = X.legacy_edits(gone, tmp_path)
    assert {p.name: n for p, (_t, n) in edits.items()} == {"停落名单-页.tsv": 1, "停落名单-u.tsv": 1}
    X.write_all(keep, edits, reg)
    r = R.parity(tmp_path, reg)
    assert not (r["页_只在旧"] or r["页_只在新"] or r["u_只在旧"] or r["u_只在新"]), r
    assert "别的原因" in (tmp_path / "停落名单-页.tsv").read_text(encoding="utf-8")


def test_non_auto_state_needs_approved_by():
    with pytest.raises(SystemExit):
        X.check_gone([_r("已知错位")], "domain/殿本/停落41格核对-1228/README.md")
    X.check_gone([_r("已知错位")], "domain/殿本/停落41格核对-1228/README.md", approved_by="ZM 12-28 核过")


def test_hold_add_writes_both_and_parity_clean(tmp_path):
    from guji_manager import account_hold as H, account_registry as R
    (tmp_path / "停落名单-页.tsv").write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    (tmp_path / "换图待核.tsv").write_text("书\tws\t册\t页\t原因\n", encoding="utf-8")
    (tmp_path / "停落名单-u.tsv").write_text("书\tws\t册\t书文格\tu\t书文字\t账字\n", encoding="utf-8")
    row, src, leg = H.new_rows("汉书", "988g89tszv", "033", "页", "128", "已知错位", "页内错位", "WYG")
    assert src == "停落名单-页.tsv" and row[2] == "33" and row[8] == src
    (tmp_path / src).write_text((tmp_path / src).read_text(encoding="utf-8") + leg, encoding="utf-8")
    ur, usrc, uleg = H.new_rows("汉书", "988g89tszv", "33", "u", "7", "已知错位", "x", "WYG", cell="33:1:1:1", text="甲", ledger="乙")
    (tmp_path / usrc).write_text((tmp_path / usrc).read_text(encoding="utf-8") + uleg, encoding="utf-8")
    reg = tmp_path / "账校准登记表.tsv"
    R.write([row, ur], reg)
    r = R.parity(tmp_path, reg)
    assert not (r["页_只在旧"] or r["页_只在新"] or r["u_只在旧"] or r["u_只在新"]), r
    with pytest.raises(SystemExit):
        H.new_rows("汉书", "w", "1", "页", "1", "已知错位", " ", "WYG")
