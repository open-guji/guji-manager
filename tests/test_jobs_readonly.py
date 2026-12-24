from guji_manager.jobs.readonly import is_readonly, write_surface

BASE = {"kind": "rerun", "book": "1", "ws_glob": "w-*", "cv": "abc1234",
        "steps": {"from": "border_detect", "to": "char_decide"}, "output": {"change": "cmp-a", "pack": True, "no_main": "对照"}}


def test_plain_compare_is_readonly():
    assert is_readonly(BASE) == (True, "只写本机和新包名")


def test_declaration_does_not_count():
    s = dict(BASE, why="只算不落", readonly=True, land=True)
    ok, why = is_readonly(s)
    assert not ok and "中心库" in why


def test_central_step_blocks():
    s = dict(BASE, steps={"from": "border_detect", "to": "land"})
    assert "central" in write_surface(s) and not is_readonly(s)[0]


def test_same_pack_name_blocks():
    other = dict(BASE)
    assert not is_readonly(dict(BASE), [other])[0]
    assert is_readonly(dict(BASE), [dict(BASE, output={"change": "cmp-b", "pack": True, "no_main": "x"})])[0]


def test_other_kind_not_readonly():
    assert not is_readonly(dict(BASE, kind="swap"))[0]


def test_rerun_without_no_main_is_not_readonly():
    s = dict(BASE, output={"change": "c", "pack": True})
    assert not is_readonly(s)[0]
