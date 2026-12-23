from guji_manager.ops import ids_lookup as I

T = [("䶂", "U+4D82", "⿰鼠勺"), ("䂙", "U+4099", "⿰石阝"), ("磲", "U+78F2", "⿰石渠")]


def test_exact_and_left_right():
    assert I.lookup("⿰鼠勺", T)["exact"] == [("䶂", "U+4D82")]
    assert I.lookup("左石右阝", T)["exact"] == [("䂙", "U+4099")]
    r = I.lookup("左石右邪", T)
    assert r["exact"] == [] and r["near"] == []
