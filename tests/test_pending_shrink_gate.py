import json
from types import SimpleNamespace as R

from guji_manager.datastore import pending_shrink_gate as G

REL = "ws/feedback/lists/pending/b/085.items.jsonl"


def line(n, **d):
    return (REL, n, json.dumps(d, ensure_ascii=False))


def test_overwritten_by_small_file_lists_lost_cards():
    old = [line(1, id="a", cell="1:1:1", state="open"), line(2, id="b", cell="1:1:2", state="resolved"),
           line(3, id="c", cell="1:1:3", state="open")]
    new = [line(1, id="n", cell="9:9:9", state="open")]
    lost = G.lost_cards(old, new)
    assert {x["id"] for x in lost} == {"a", "b", "c"}
    assert {x["cell"] for x in lost if x["state"] == "open"} == {"1:1:1", "1:1:3"}


def test_append_new_version_and_new_card_ok():
    old = [line(1, id="a", state="open"), line(2, id="b", state="open")]
    new = old + [line(3, id="a", state="resolved"), line(4, id="n", state="open")]
    assert G.lost_cards(old, new) == []


def test_compaction_keeps_every_id():
    old = [line(1, id="a", state="open"), line(2, id="a", state="open"), line(3, id="b", state="open")]
    new = [line(1, id="a", state="open"), line(2, id="b", state="open")]
    assert G.lost_cards(old, new) == []


def test_file_missing_entirely_all_lost():
    old = [line(1, id="a", state="open")]
    assert [x["id"] for x in G.lost_cards(old, [])] == ["a"]


def test_unreadable_lines_skipped():
    old = [(REL, 1, "not json"), line(2, id="a", state="open")]
    assert [x["id"] for x in G.lost_cards(old, [line(1, id="a", state="open")])] == []


def test_check_push_uses_db_rows_and_only_given_paths():
    class Cur:
        def __init__(self):
            self.args = None

        def execute(self, sql, args):
            self.args = args

        def fetchall(self):
            return [(REL, 1, json.dumps({"id": "a", "cell": "1:1:1", "state": "open"})),
                    (REL, 2, json.dumps({"id": "b", "cell": "1:1:2", "state": "open"}))]

    cur = Cur()
    inc = [R(src_path=REL, src_line=1, raw=json.dumps({"id": "a", "state": "open"})),
           R(src_path="other.items.jsonl", src_line=1, raw="{}")]
    lost = G.check_push(cur, "ws", {REL}, inc)
    assert cur.args == ["ws", [REL]]
    assert [x["id"] for x in lost] == ["b"]
    assert G.check_push(cur, "ws", {"x.tsv"}, inc) == []


def test_message_lists_cells():
    msg = G.message([{"file": REL, "id": "b", "cell": "1:1:2", "state": "open"}])
    assert "085.items.jsonl" in msg and "1:1:2" in msg and "--allow-delete" in msg
