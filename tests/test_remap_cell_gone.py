"""重挂卡：按「格已不存在」非裁定关掉的空壳卡不占位（来信 #158／#159）。"""
from guji_manager.review import pending_items as P


class _Store:
    def __init__(self, *rows):
        self.items = {r["id"]: r for r in rows}

    def by_state(self, *states):
        return [r for r in self.items.values() if r["state"] in states]


def _moving():
    return {"id": "pi_move", "cell": "198:3:9", "u": 1, "state": "open", "doc": {}}


def _holder(**kw):
    return {"id": "pi_old", "cell": "198:3:10", "u": 2, "state": "resolved",
            "doc": {"review": "nonruling", "close_kind": "cell_gone"}, **kw}


def _plan(holder, gone_live=None):
    cells = {1: "198:3:10", 2: gone_live}
    return P.plan_remap(_Store(_moving(), holder), lambda u: cells.get(u))


def test_gone_shell_does_not_block():
    p = _plan(_holder())
    assert [n for _, n in p["move"]] == ["198:3:10"] and not p["conflict"]


def test_still_blocks_when_u_is_alive():
    assert _plan(_holder(), gone_live="198:3:10")["conflict"]


def test_still_blocks_when_resolved_by_ruling():
    assert _plan(_holder(doc={}))["conflict"]


def test_still_blocks_other_nonruling_kinds_and_open_cards():
    assert _plan(_holder(doc={"review": "nonruling", "close_kind": "misplaced"}))["conflict"]
    assert _plan(_holder(state="open"))["conflict"]
