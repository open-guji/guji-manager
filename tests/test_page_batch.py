from guji_manager.swap import page_batch as P


def test_allowlist_only_pages_in_list():
    allow = {("w", 5, 75)}
    assert P.check_pages("w", 5, [75], allow) == []
    assert "不在新图页同批换页单" in P.check_pages("w", 5, [76], allow)[0]
    assert "拒绝" in P.plan_text("w", 5, [1]) or "不在" in P.plan_text("w", 5, [1])


def test_real_allowlist_file_loads():
    a = P.allowlist()
    assert ("988g44mdch", 18, 30) in a and ("988g89tszv", 23, 6) in a and len(a) == 43


def test_verify_all_ok():
    led = {"1:1": 10, "1:2": 11}
    new = {"1:1": (10, "甲"), "1:2": (11, "乙")}
    old = {"1:1": (10, "甲"), "1:2": (11, "乙")}
    assert P.verify_page(1, led, new, old, [{"u": 11, "value": "乙"}], [{"cell": "1:1", "u": 10}]) == []


def test_verify_catches_each_problem():
    led = {"1:1": 10, "1:2": 11, "1:3": 12}
    new = {"1:1": (10, "□"), "1:2": (99, "乙"), "1:4": (13, "丁")}
    old = {"1:1": (10, "甲")}
    kinds = {k for k, _ in P.verify_page(1, led, new, old, [{"u": 55, "value": "丙"}, {"u": 99, "value": "乙"}], [{"cell": "1:9", "u": 99}])}
    assert {"账有书文没有", "书文有账没有", "号不同", "有字变□无卡", "裁定挂空", "卡址错位"} <= kinds


def test_real_to_blank_ok_when_card_open():
    led = {"1:1": 10}
    new = {"1:1": (10, "□")}
    old = {"1:1": (10, "甲")}
    assert P.verify_page(1, led, new, old, [], [{"cell": "1:1", "u": 10}]) == []
    assert [k for k, _ in P.verify_page(1, led, new, old, [], [])] == ["有字变□无卡"]
