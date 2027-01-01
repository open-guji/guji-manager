"""item_reframe --restamp：只给开着、顶层 page_sha 为空的条目补现行戳；旧戳与现行不同不补（GM2 12-25）。"""
from guji_manager.ops.item_reframe import plan_restamp
from guji_manager.review import pending_items as P


def test_plan_restamp(tmp_path):
    old = "1" * 64 + "+" + "a" * 64
    cur = "2" * 64 + "+" + "b" * 64
    new = "3" * 64 + "+" + "c" * 64
    s = P.ItemStore.open(tmp_path, "995ejelvk0", "004")
    for cell, u in (("1:1:1", 11), ("1:1:2", 12), ("1:1:3", 13), ("1:1:4", None)):
        s.add(cell, {"why": ["x"]}, by="t", src="script:t", u=u)
    r2 = s.find("1:1:2")[0]
    s.put(r2, op="frame", by="t", why="f", page_sha=old, box={"cells_sha": old})
    r2 = s.find("1:1:2")[0]
    s.put(r2, op="stamp", by="t", why="clear", page_sha=None)       # 顶层被清，box.cells_sha 还是 old＝与现行不同
    r3 = s.find("1:1:3")[0]
    s.put(r3, op="frame", by="t", why="f", page_sha=cur, box={"cells_sha": cur})
    s.put(s.find("1:1:3")[0], op="stamp", by="t", why="clear", page_sha=None)   # 顶层被清，戳与现行相同 → 补

    def frame_of(book, u, memo, miss=None):
        if u == 13:
            return {"cells_sha": cur, "bbox": [0, 0, 1, 1]}
        if u == 12:
            return {"cells_sha": new, "bbox": [0, 0, 1, 1]}
        if miss is not None:
            miss.append("账里没有")
        return None
    todo, miss, stale = plan_restamp(s, "4", frame_of=frame_of)
    assert [(r["cell"], sha) for r, b, sha in todo] == [("1:1:3", cur)]
    assert [r["cell"] for r, _ in stale] == ["1:1:2"]
    assert sorted(r["cell"] for r, _ in miss) == ["1:1:1", "1:1:4"]


def test_plan_restamp_stale(tmp_path):
    """换旧戳（MJ 12-28）：只在旧行找得到、现行行是 promote/advance、u 现格＝卡格、框 IoU≥0.5 时换；uidsync 来由、卡没挪、框变了都不换。"""
    from guji_manager.ops.item_reframe import plan_restamp_stale
    s = P.ItemStore.open(tmp_path, "99k3i35yww", "6")
    for cell, u in (("49:3:23", 10608), ("49:2:20", 10569), ("49:3:21", 10600), ("49:4:1", 10700), ("50:1:1", 20)):
        s.add(cell, {"why": ["x"]}, by="t", src="script:t", u=u)
    for cell in ("49:3:23", "49:2:20", "49:3:21", "49:4:1"):
        s.put(s.find(cell)[0], op="frame", by="t", why="f", page_sha="old", box={"cells_sha": "old", "bbox": [0, 0, 1, 1]})
    s.put(s.find("50:1:1")[0], op="frame", by="t", why="f", page_sha="o50")
    b = [10, 10, 40, 40]
    old = {"kind": "uid_ledger", "page": 49, "ts": "1", "src": "advance", "cells_sha": "old",
           "map": {"6:49:3:22": 10608, "6:49:2:20": 10569, "6:49:3:21": 10600, "6:49:4:1": 10700},
           "boxes": {"6:49:3:22": b, "6:49:2:20": b, "6:49:3:21": b, "6:49:4:1": b}}
    cur = {"kind": "uid_ledger", "page": 49, "ts": "2", "src": "promote", "cells_sha": "new",
           "map": {"6:49:3:23": 10608, "6:49:2:20": 10569, "6:49:3:22": 10600, "6:49:4:1": 10700},
           "boxes": {"6:49:3:23": b, "6:49:2:20": b, "6:49:3:22": b, "6:49:4:1": [300, 300, 40, 40]}}
    o50 = {"kind": "uid_ledger", "page": 50, "ts": "1", "src": "advance", "cells_sha": "o50", "map": {"6:50:1:1": 20}, "boxes": {"6:50:1:1": b}}
    c50 = {"kind": "uid_ledger", "page": 50, "ts": "2", "src": "sync", "cells_sha": "n50", "map": {"6:50:1:1": 20}, "boxes": {"6:50:1:1": b}}
    view = {"kind": "uid_ledger", "page": 49, "ts": "3", "src": "alt-view", "view": "alt", "cells_sha": "v"}
    todo, skip = plan_restamp_stale(s, [old, o50, cur, c50, view])
    assert sorted((r["cell"], sha) for r, sha in todo) == [("49:2:20", "new"), ("49:3:23", "new")]
    why = {r["cell"]: w for r, w in skip}
    assert "先挪卡" in why["49:3:21"]          # 卡还在旧格：不换戳（先挪卡）
    assert "IoU" in why["49:4:1"]               # 框变了
    assert "sync" in why["50:1:1"]              # 现行行是 uidsync，不动
