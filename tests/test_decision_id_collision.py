"""同 id 不同内容：中心库按同 id 幂等会静默吞掉，写入端必须报错（12-25 脉经 13 格）。至少两本书。"""
from guji_manager import waive as _waive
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


# ── push_pending 撞号换号重交 ─────────────────────────────────────────────
import json

from guji_manager import decisions_sync as ds


def _pending(home, ws, ev_id, value, u=7, book="06"):
    from open_guji_cv.core import decision_rows as dr
    ev = {"id": ev_id, "ts": "2026-12-25T00:00:00Z", "batch": "NB", "seq": 1, "actor": "user", "kind": "confirm",
          "target": {"step": "web", "unit": "cell", "key": f"{book}:5:6:{u}", "anchor": {"u": u}},
          "payload": {"v": "confirm", "shape": value, "level": "human", "by": "S"}}
    root = home / "main" / ws / "feedback" / "decisions" / "pending"
    root.mkdir(parents=True, exist_ok=True)
    (root / "NB.jsonl").write_text(json.dumps(dr.event_dict_to_row(ev, ws), ensure_ascii=False) + "\n", encoding="utf-8")
    return root / "NB.jsonl"


class StubNet(Stub):
    fail_second = False

    def _call(self, method, path, **kw):
        if method == "POST" and self.fail_second and len(self.posts) == 1:
            self.posts.append(None)
            from guji_manager.decisions_client import DecisionError
            raise DecisionError(0, "network", "断了")
        return super()._call(method, path, **kw)


def _central_has(ws, book, u, value):
    return {(ws, book, u): [{"id": "evt_NB_000001", "ws": ws, "book": book, "unit": "cell", "u": u, "kind": "confirm",
                             "value": value, "cellKey": f"{book}:5:6:{u}", "level": "human"}]}


@pytest.mark.parametrize("ws,book", [("988g44mdch", "13"), ("99k3i35yww", "06")])
def test_push_pending_collision_keeps_both_human_rulings(tmp_path, monkeypatch, ws, book):
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path)); _waive.test_off(monkeypatch, "GUJI_OLDKEY_GUARD")
    c = StubNet(_central_has(ws, book, 7, "甲"))
    f = _pending(tmp_path, ws, "evt_NB_000001", "乙", u=7, book=book)
    r = ds.push_pending(tmp_path, ws, client=c)
    assert r["failed"] == [] and r["reid"] == ["evt_NB_000001"] and not f.exists()
    vals = sorted(x["value"] for x in c.table[(ws, book, 7)])
    assert vals == ["乙", "甲"]                               # 两条都在
    assert len({x["id"] for x in c.table[(ws, book, 7)]}) == 2


def test_push_pending_collision_interrupted_then_rerun_no_duplicates(tmp_path, monkeypatch):
    ws, book = "988g44mdch", "13"
    monkeypatch.setenv("GUJI_DATA_HOME", str(tmp_path)); _waive.test_off(monkeypatch, "GUJI_OLDKEY_GUARD")
    c = StubNet(_central_has(ws, book, 7, "甲")); c.fail_second = True
    f = _pending(tmp_path, ws, "evt_NB_000001", "乙", u=7, book=book)
    r1 = ds.push_pending(tmp_path, ws, client=c)
    assert r1["failed"] and f.exists() and len(c.table[(ws, book, 7)]) == 1      # 重交中途断了：文件留着，库里没多
    c.fail_second = False
    r2 = ds.push_pending(tmp_path, ws, client=c)
    assert r2["failed"] == [] and not f.exists()
    r3 = ds.push_pending(tmp_path, ws, client=c)                                 # 再跑：没有 pending
    assert r3["files"] == 0
    assert sorted(x["value"] for x in c.table[(ws, book, 7)]) == ["乙", "甲"]
