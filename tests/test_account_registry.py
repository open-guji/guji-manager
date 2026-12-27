from guji_manager import account_registry as A


def _w(d, name, lines):
    (d / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_registry_parity_and_blocking_states(tmp_path):
    _w(tmp_path, "停落名单-页.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t01\t5\t错位"])
    _w(tmp_path, "换图待核.tsv", ["书\tws\t册\t页\t原因", "后汉书\t988g25ri0x\t10\t58\t换图"])
    _w(tmp_path, "停落名单-u.tsv", ["书\tws\t册\t书文格\tu\t书文字\t账字", "汉书\t988g89tszv\t2\t02:1:1:1\t42130\t四\t1:1:1a"])
    rows = A.build_from_legacy(tmp_path)
    reg = tmp_path / "账校准登记表.tsv"
    A.write(rows, reg)
    p, u = A.load(reg)
    assert p == {("988g89tszv", "1", 5), ("988g25ri0x", "10", 58)} and u == {("988g89tszv", "2", 42130)}
    r = A.parity(tmp_path, reg)
    assert not (r["页_只在旧"] or r["页_只在新"] or r["u_只在旧"] or r["u_只在新"])


def test_unknown_state_is_error_not_silent(tmp_path):
    import pytest
    reg = tmp_path / "r.tsv"
    A.write([["汉书", "988g89tszv", "1", "页", "9", "已核对", "", "", "x", "d", "w"]], reg)
    with pytest.raises(ValueError):
        A.load(reg)


def test_same_page_two_reasons_stays_blocked_until_all_released(tmp_path):
    _w(tmp_path, "停落名单-页.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t33\t128\t错位"])
    _w(tmp_path, "换图待核.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t33\t128\t换图"])
    rows = A.build_from_legacy(tmp_path)
    assert len(rows) == 2                                   # 两个原因两行，不去重
    reg = tmp_path / "r.tsv"
    A.write(rows[:1], reg)                                  # 撤掉一行
    assert A.load(reg)[0] == {("988g89tszv", "33", 128)}    # 这页仍停
    A.write([], reg)
    assert A.load(reg) == (set(), set())                    # 全撤才放开


def test_committed_registry_matches_legacy_lists():
    """登记表要和旧名单一致：别的线改了旧名单、没重生成登记表，这里报红。重生成：python -m guji_manager.account_registry"""
    r = A.parity()
    assert not (r["页_只在旧"] or r["页_只在新"] or r["u_只在旧"] or r["u_只在新"]), r


def test_holds_reads_mechanism_rows_per_book(tmp_path):
    head = A.HEADER_FULL if hasattr(A, "HEADER_FULL") else None
    reg = tmp_path / "r.tsv"
    cols = ["书", "ws", "册", "粒度", "键", "状态", "原因"] + ["机制"]
    rows = [cols, ["汉书", "w1", "*", "机制", "EX-9", "暂停", "{书}：换包暂停", "auto_land_hold"],
            ["后汉书", "w2", "*", "机制", "EX-10", "暂停", "{书}：换包暂停", "swap_hold"],
            ["汉书", "w3", "1", "页", "5", "已知错位", "x", ""]]
    reg.write_text("\n".join("\t".join(r) for r in rows) + "\n", encoding="utf-8")
    assert A.holds("auto_land_hold", reg) == {"w1": "汉书：换包暂停"}
    assert A.holds("nope", reg) == {} and A.holds("auto_land_hold", tmp_path / "none.tsv") == {}


def test_settle_skip_rows_exist_in_registry():
    """对账点名保护名单读登记表（机制=settle_skip），json 已删（GM2 12-27）。"""
    assert {"pi_fe4e6a299246"} <= A.covered("settle_skip")


def test_vol_holds_reads_skip_vol_hold_rows(tmp_path):
    f = tmp_path / "r.tsv"
    row = ["书", "w1,w2", "", "机制", "EX-9", "暂停", "{书}暂缓", "", "", "", ""] + ["停落", "skip_vol_hold", "02,03", "", "", "", "", ""]
    other = ["书", "w1", "", "机制", "EX-10", "暂停", "别的", "", "", "", ""] + ["停落", "settle_skip", "pi_x", "", "", "", "", ""]
    f.write_text("\t".join(A.HEADER) + "\n" + "\t".join(row) + "\n" + "\t".join(other) + "\n", encoding="utf-8")
    assert A.vol_holds("skip_vol_hold", "w1", f) == {"02": "{书}暂缓", "03": "{书}暂缓"}
    assert A.vol_holds("skip_vol_hold", "w3", f) == {} and A.vol_holds("skip_vol_hold", "w1", tmp_path / "none.tsv") == {}


def test_held_vols_comes_from_registry(monkeypatch):
    from guji_manager import ai_hold
    monkeypatch.setattr(A, "vol_holds", lambda mech, ws, path=None: {"05": "暂缓"} if (mech, ws) == ("skip_vol_hold", "w1") else {})
    assert ai_hold.held_vols("w1") == {"05": "暂缓"} and ai_hold.held_vols("w2") == {}
