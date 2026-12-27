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


def test_settle_skip_rows_in_registry_equal_json_list():
    """迁移期：登记表里 机制=settle_skip 的卡号必须与 config/settle_skip_items.json 一致（GM2 改读取前，两边不许漂）。"""
    from guji_manager.review import settle_sync as S
    assert A.covered("settle_skip") == set(S.skip_items())
