from guji_manager.datastore.workcopy import ws_yaml_lost_keys

REMOTE = "id: 99k3i35yww\nglyph_lib:\n  borrow:\n    - 988g25ri0x\nround_check:\n  auto: true\n"


def test_shrunk_to_id_only_is_refused():
    assert ws_yaml_lost_keys(REMOTE, "id: 99k3i35yww\n") == ["glyph_lib", "glyph_lib.borrow", "round_check", "round_check.auto"]


def test_value_change_or_added_key_is_fine():
    assert ws_yaml_lost_keys(REMOTE, REMOTE.replace("988g25ri0x", "988g89tszv") + "extra: 1\n") == []


def test_two_books_same_rule():
    r2 = "id: 988g44mdch\nglyph_lib:\n  borrow: [a]\nseg_check:\n  x: 1\n"
    assert ws_yaml_lost_keys(r2, "id: 988g44mdch\nglyph_lib:\n  borrow: [a]\n") == ["seg_check", "seg_check.x"]
