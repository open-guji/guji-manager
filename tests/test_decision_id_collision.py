"""同 id 不同内容：中心库按同 id 幂等会静默吞掉，写入端必须报错（12-25 脉经 13 格）。至少两本书。"""
import pytest

from guji_manager.decisions_client import DecisionsClient, IdCollision
from guji_manager.event_ids import fp_id


class Stub(DecisionsClient):
    def __init__(self, table):
        self.table = table          # {(ws, book, u): [row]}
        self.posts = []

    def _call(self, method, path, **kw):
        if method == "POST":
            ds = kw["body"]["decisions"]; self.posts.append(ds)
            ids = {r["id"] for rows in self.table.values() for r in rows}
            new = [d for d in ds if d["id"] not in ids]
            for d in new:
                self.table.setdefault((d["ws"], d["book"], d["u"]), []).append(d)
            return {"submitted": len(ds), "inserted": len(new), "ids": []}
        q = kw["query"]
        return {"decisions": list(self.table.get((q["ws"], q["book"], int(q["u"])), [])), "next": None}


def row(ws, book, u, value, id_="evt_b_000001"):
    return {"id": id_, "ws": ws, "book": book, "unit": "cell", "u": u, "kind": "confirm", "value": value,
            "cellKey": f"{book}:1:1:{u}", "level": "human"}


@pytest.mark.parametrize("ws,book", [("988g44mdch", "13"), ("99k3i35yww", "06")])
def test_same_id_different_content_raises(ws, book):
    c = Stub({(ws, book, 5): [row(ws, book, 5, "之")]})
    with pytest.raises(IdCollision) as e:
        c.submit_many([row(ws, book, 5, "也")], by="t")
    assert e.value.ids == ["evt_b_000001"]


@pytest.mark.parametrize("ws,book", [("988g44mdch", "13"), ("99k3i35yww", "06")])
def test_same_id_same_content_is_plain_duplicate(ws, book):
    c = Stub({(ws, book, 5): [row(ws, book, 5, "之")]})
    r = c.submit_many([row(ws, book, 5, "之")], by="t")
    assert r["inserted"] == 0 and r["submitted"] == 1


def test_fp_id_distinguishes_content_and_is_idempotent():
    a, b = fp_id("evt_b_000001", "之"), fp_id("evt_b_000001", "也")
    assert a != b and fp_id(a, "也") == a and fp_id("evt_b_000001", "之") == a
