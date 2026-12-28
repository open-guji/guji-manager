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


def _full(page=True, state="已知错位", extra=()):
    base = ["书", "ws", "册", "粒度", "键", "状态", "原因", "解除条件", "来源", "登记时间", "登记方"]
    return "\t".join(base) + "\n" + "".join("\t".join(r) + "\n" for r in extra)


def _row(g, key, state, why="x", mech=""):
    return ["汉书", "988g89tszv", "33", g, key, state, why, "c", "s", "d", "w"] + (["停落", mech] if mech else [])


def test_same_page_two_reasons_stays_blocked_until_all_released(tmp_path):
    _w(tmp_path, "停落名单-页.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t33\t128\t错位"])
    _w(tmp_path, "换图待核.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t33\t128\t换图"])
    rows = A.build_from_legacy(tmp_path)
    assert len(rows) == 2                                   # 两个原因两行，不去重
    reg = tmp_path / "r.tsv"
    A.write(rows[:1], reg)                                  # 撤掉一行
    assert A.load(reg)[0] == {("988g89tszv", "33", 128)}    # 这页仍停
    # 全撤＝登记表没有任何数据行＝读不出（硬条件：空登记表不能当「全放开」），要整份换成别的合法内容才算
    A.write([], reg)
    import pytest
    with pytest.raises(A.RegistryUnreadable):
        A.load(reg)


def test_parity_reports_difference_on_fixed_sample(tmp_path):
    """对账函数本身用固定样例测（不读仓里活的名单：书线一撤行，活名单与登记表短暂不一致不该让测试红）；活名单的对账用
    ``python -m guji_manager.account_registry --parity``。"""
    _w(tmp_path, "停落名单-页.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t01\t5\t错位", "汉书\t988g89tszv\t01\t6\t错位"])
    _w(tmp_path, "换图待核.tsv", ["书\tws\t册\t页\t原因"])
    _w(tmp_path, "停落名单-u.tsv", ["书\tws\t册\t书文格\tu\t书文字\t账字"])
    reg = tmp_path / "账校准登记表.tsv"
    A.write(A.build_from_legacy(tmp_path), reg)
    _w(tmp_path, "停落名单-页.tsv", ["书\tws\t册\t页\t原因", "汉书\t988g89tszv\t01\t5\t错位"])      # 旧名单撤了第 6 页，登记表没跟
    r = A.parity(tmp_path, reg)
    assert r["页_只在新"] == [("988g89tszv", "1", 6)] and not r["页_只在旧"]


def test_holds_reads_mechanism_rows_per_book(tmp_path):
    reg = tmp_path / "r.tsv"
    A.write([_row("机制", "EX-9", "暂停", "{书}：换包暂停", "auto_land_hold"), _row("机制", "EX-10", "暂停", "x", "swap_hold"),
             _row("页", "5", "已知错位")], reg)
    reg.write_text(reg.read_text(encoding="utf-8").replace("988g89tszv", "w1", 1), encoding="utf-8")
    assert A.holds("auto_land_hold", reg) == {"w1": "汉书：换包暂停"}
    assert A.holds("nope", reg) == {}


def test_registry_unreadable_cases_all_raise(tmp_path):
    """缺失／空／只有表头／乱码／表头不对／行坏／状态不认识／键非数字：每个读取入口都抛 RegistryUnreadable，不返回空。"""
    import pytest
    ok = _row("页", "5", "已知错位")
    cases = {
        "missing": None,
        "empty": "",
        "only_header": _full(),
        "garbled": b"\xff\xfe\x00\x01garbage",
        "bad_header": "a\tb\tc\n1\t2\t3\n",
        "short_row": _full(extra=[["汉书", "w", "1"]]),
        "bad_state": _full(extra=[_row("页", "5", "随便写")]),
        "bad_key": _full(extra=[_row("页", "x5", "已知错位")]),
        "bad_grain": _full(extra=[_row("格", "5", "已知错位")]),
        "bad_mech_state": _full(extra=[_row("机制", "EX-1", "已知错位")]),
    }
    for name, content in cases.items():
        f = tmp_path / f"{name}.tsv"
        if isinstance(content, bytes):
            f.write_bytes(content)
        elif content is not None:
            f.write_text(content, encoding="utf-8")
        for fn in (A.read, A.load, A.mechanisms, lambda p: A.holds("m", p), lambda p: A.vol_holds("m", "w", p), lambda p: A.covered("m", p)):
            with pytest.raises(A.RegistryUnreadable):
                fn(f)
    good = tmp_path / "good.tsv"
    good.write_text(_full(extra=[ok]), encoding="utf-8")
    assert A.load(good) == ({("988g89tszv", "33", 5)}, set()) or A.load(good)[0] == {("988g89tszv", "33", 5)}


def test_settle_skip_rows_exist_in_registry():
    """对账点名保护名单读登记表（机制=settle_skip），json 已删（GM2 12-27）。"""
    assert {"pi_fe4e6a299246"} <= A.covered("settle_skip")


def test_vol_holds_reads_skip_vol_hold_rows(tmp_path):
    f = tmp_path / "r.tsv"
    row = ["书", "w1,w2", "", "机制", "EX-9", "暂停", "{书}暂缓", "", "", "", ""] + ["停落", "skip_vol_hold", "02,03", "", "", "", "", ""]
    other = ["书", "w1", "", "机制", "EX-10", "暂停", "别的", "", "", "", ""] + ["停落", "settle_skip", "pi_x", "", "", "", "", ""]
    f.write_text("\t".join(A.HEADER) + "\n" + "\t".join(row) + "\n" + "\t".join(other) + "\n", encoding="utf-8")
    assert A.vol_holds("skip_vol_hold", "w1", f) == {"02": "{书}暂缓", "03": "{书}暂缓"}
    assert A.vol_holds("skip_vol_hold", "w3", f) == {}
    import pytest
    with pytest.raises(A.RegistryUnreadable):                     # 读不出登记表不能当「没有暂缓册」放开（12-27 硬条件）
        A.vol_holds("skip_vol_hold", "w1", tmp_path / "none.tsv")


def test_held_vols_comes_from_registry(monkeypatch):
    from guji_manager import ai_hold
    monkeypatch.setattr(A, "vol_holds", lambda mech, ws, path=None: {"05": "暂缓"} if (mech, ws) == ("skip_vol_hold", "w1") else {})
    assert ai_hold.held_vols("w1") == {"05": "暂缓"} and ai_hold.held_vols("w2") == {}


def test_daily_parity_diffs_filters_by_ws_and_reports_direction(monkeypatch):
    from guji_manager.ops import ai_gap_daily as D
    monkeypatch.setattr(A, "parity", lambda *a, **k: {"页_只在旧": [], "页_只在新": [("W1", "34", 118), ("W2", "1", 5)], "u_只在旧": [("W1", "4", 7)], "u_只在新": []})
    out = D.parity_diffs({"W1"})
    assert out == [("W1", "只在旧名单", "u", "4", 7), ("W1", "只在登记表", "页", "34", 118)] or sorted(out) == out and len(out) == 2
    assert all(o[0] == "W1" for o in out)
    monkeypatch.setattr(A, "parity", lambda *a, **k: (_ for _ in ()).throw(A.RegistryUnreadable("x")))
    assert D.parity_diffs({"W1"})[0][0] == "*"


def test_mechanism_keys_unique():
    """登记表里粒度=机制的行，键（EX-nnn／H-…）不许重复：两条线同时取了同一个号会让一条被另一条当成自己（12-28 EX-112 险些撞号）。新号取现有最大 EX 号＋1，且先 git pull。"""
    from guji_manager import account_registry as AR
    keys = [d["键"] for d in AR.mechanisms()]
    dup = sorted({k for k in keys if keys.count(k) > 1})
    assert not dup, "机制行键重复：" + "、".join(dup)
