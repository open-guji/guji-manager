"""item_reframe --restamp：只给开着、顶层 page_sha 为空的条目补现行戳；旧戳与现行不同不补（GM2 12-25）。"""
from guji_manager.ops.item_reframe import plan_restamp
from guji_manager.review import pending_items as P


def test_plan_restamp(tmp_path):
    s = P.ItemStore.open(tmp_path, "995ejelvk0", "004")
    for cell, u in (("1:1:1", 11), ("1:1:2", 12), ("1:1:3", 13), ("1:1:4", None)):
        s.add(cell, {"why": ["x"]}, by="t", src="script:t", u=u)
    r2 = s.find("1:1:2")[0]
    s.put(r2, op="frame", by="t", why="f", page_sha="old", box={"cells_sha": "old"})
    r2 = s.find("1:1:2")[0]
    s.put(r2, op="stamp", by="t", why="clear", page_sha=None)       # 顶层被清，box.cells_sha 还是 old＝与现行不同
    r3 = s.find("1:1:3")[0]
    s.put(r3, op="frame", by="t", why="f", page_sha="cur", box={"cells_sha": "cur"})
    s.put(s.find("1:1:3")[0], op="stamp", by="t", why="clear", page_sha=None)   # 顶层被清，戳与现行相同 → 补

    def frame_of(book, u, memo, miss=None):
        if u == 13:
            return {"cells_sha": "cur", "bbox": [0, 0, 1, 1]}
        if u == 12:
            return {"cells_sha": "new", "bbox": [0, 0, 1, 1]}
        if miss is not None:
            miss.append("账里没有")
        return None
    todo, miss, stale = plan_restamp(s, "4", frame_of=frame_of)
    assert [(r["cell"], sha) for r, b, sha in todo] == [("1:1:3", "cur")]
    assert [r["cell"] for r, _ in stale] == ["1:1:2"]
    assert sorted(r["cell"] for r, _ in miss) == ["1:1:1", "1:1:4"]
