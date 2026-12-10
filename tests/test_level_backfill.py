"""level_backfill：写进去的 level 与现行 event_level 一致，回填前后读口结果不变；撤回逐字节还原。"""
import json

from guji_manager.datastore.level_backfill import BASIS, classify, plan_file
from guji_manager.feedback.levels import legacy_event_level as event_level


def ev(i, **kw):
    d = {"id": f"e{i}", "ts": "2026-11-01T00:00:00Z", "seq": i, "kind": "confirm", "actor": "user", "batch": "b",
         "target": {"unit": "cell", "key": "v:1:1:1", "step": "char_decide"},
         "payload": {"v": "confirm", "char": "之"}}
    d.update(kw)
    return d


CASES = [
    (ev(1), "human"),
    (ev(2, reviewer="claude-newchar-review"), "human"),            # 现行就算人裁，原样写死
    (ev(3, actor="model"), "ai"),
    (ev(4, actor="model", batch="r74-v01~x"), None),               # HUMAN_MODEL_BATCHES：事件闸不许，留批次表
    (ev(5, batch="SJ-settle-1127-03"), "ai"),                       # 覆盖表先于 actor
    (ev(6, batch="SJ-lac-1129-37", payload={"v": "confirm", "level": "human"}), "ai"),   # 订正
    (ev(7, payload={"v": "confirm", "level": "human"}), None),      # 已写对
    (ev(8, payload={"v": "confirm", "level": "machine"}), None),
    (ev(9, payload={"v": "confirm", "source": "auto"}), None),       # 模型判断来源
    (ev(10, kind="ctx_ruling"), None),
    (ev(11, kind="needs_review"), None),                             # 非裁定
]


def test_classify():
    for d, want in CASES:
        assert classify(d) == want, d["id"]


def test_plan_keeps_level_and_reverts():
    lines = [json.dumps(d, ensure_ascii=False) for d, _ in CASES]
    raw = ("\n".join(lines) + "\n").encode()
    before = [event_level(d) for d, _ in CASES]
    new, rows = plan_file("feedback/events/x.jsonl", raw)
    assert len(rows) == sum(1 for _, w in CASES if w)
    after = [json.loads(ln) for ln in new.decode().split("\n") if ln]
    assert [event_level(d) for d in after] == before
    for d in after:
        p = d["payload"]
        if p.get("level_backfill") == BASIS:
            assert p["level"] in ("human", "ai")
    assert after[5]["payload"]["level_was"] == "human" and after[5]["payload"]["level"] == "ai"
    # 无兜底读法（只认 payload.level）与现行一致（人授意批除外）
    for d, b in zip(after, before):
        if b is not None and d.get("kind") != "needs_review" and d["id"] != "e4":
            assert d["payload"]["level"] == b
    again, rows2 = plan_file("feedback/events/x.jsonl", new)
    assert again is None and rows2 == []
    back, _ = plan_file("feedback/events/x.jsonl", new, revert=True)
    assert back == raw


def test_only_events_dir():
    raw = (json.dumps(ev(1)) + "\n").encode()
    assert plan_file("feedback/rulings/x.jsonl", raw) == (None, [])


def test_invalid_rows_untouched():
    bad = ev(1, actor="MJ")
    assert classify(bad) is None


def test_fix_makes_row_valid():
    # SJ-歸一-1127：actor=model 却写了 level=human（原行不合闸），覆盖表判 ai，订正后合规，要改
    d = ev(12, actor="model", batch="SJ-歸一-1127", payload={"v": "confirm", "level": "human"})
    assert classify(d) == "ai"
