from guji_manager.ops import norm_consistency as N


def test_booktext_map_default_null_and_vols():
    cp = {"default": {"别": "別", "晩": "晚"}, "books": {"B": {"_vols": ["01"], "别": None, "別": "别"}}}
    assert N.booktext_map(cp, "X") == {"别": "別", "晩": "晚"}
    assert N.booktext_map(cp, "B", "01") == {"晩": "晚", "別": "别"}
    assert N.booktext_map(cp, "B", "02") == {"别": "別", "晩": "晚"}      # _vols 之外的册只吃 default


def test_workspace_layers_override_and_conflict():
    files = {"config/codepoints.yaml": "codepoints: {a: b, c: d}", "config/book_defaults.yaml": "codepoints: {a: x}", "books/01.yaml": "codepoints: {c: e}"}
    assert N.workspace_map(files, "01") == {"a": "x", "c": "e"}
    cf = N.layer_conflicts(N.workspace_layers(files, "01"))
    assert {r["键"] for r in cf} == {"a", "c"}


def test_chain_and_selfref():
    kinds = {r["类"] for r in N.chain_problems({"a": "b", "b": "c", "d": "d"})}
    assert kinds == {"链", "自指"}


def test_compare_three_kinds_and_expected_section():
    ws, bt = {"a": "1", "b": "2"}, {"b": "3", "c": "4"}
    assert {(r["类"], r["键"]) for r in N.compare(ws, bt)} == {("只在工作区", "a"), ("值不同", "b"), ("只在书文副本", "c")}
    assert N.expected_booktext_section({"别": "别", "x": "y"}, {"别": "別", "晩": "晚"}) == {"x": "y", "别": "别", "晩": None}


def test_apply_known_new_stale_expired():
    rows = [{"书": "B", "类": "只在工作区", "键": "a", "值A": "1", "值B": ""}, {"书": "B", "类": "只在工作区", "键": "z", "值A": "9", "值B": ""}]
    known = [{"书": "B", "类": "只在工作区", "键": "a", "值A": "1", "值B": "", "到期": "2027-01-31"},
             {"书": "B", "类": "只在工作区", "键": "gone", "值A": "1", "值B": "", "到期": "2027-01-31"}]
    new, ok, stale = N.apply_known(rows, known, "2026-12-28")
    assert [r["键"] for r in new] == ["z"] and [r["键"] for r in ok] == ["a"] and [r["键"] for r in stale] == ["gone"]
    new2, ok2, _ = N.apply_known(rows[:1], known, "2027-02-01")      # 过期＝红
    assert len(new2) == 1 and not ok2


def test_known_file_loads_and_has_owner_and_expiry():
    k = N.load_known()
    assert k and all(r["负责人"] and r["到期"] and r["原因"] for r in k)


def test_group_layer_is_lowest_and_overridden():
    files = {"config/book_defaults.yaml": "groups: {config: wenyuange@27}\ncodepoints: {x: y}", "config/codepoints.yaml": "codepoints: {別: 别b}"}
    groups = {"wenyuange@27": "codepoints: {別: 别, a: b}"}
    assert N.workspace_map(files, None, groups) == {"別": "别b", "a": "b", "x": "y"}     # 组层最低，工作区码位表覆盖它
    assert N.workspace_map(files) == {"別": "别b", "x": "y"}
