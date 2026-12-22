"""人裁真值按 level 认（CV0 12-22）：AI 写成 actor=user 的事件（level=ai）不当人裁；没写 level 的老事件按旧口径（非 model 当人裁）。"""
import json
from types import SimpleNamespace

from guji_manager.feedback.consumers import label_origin_of
from guji_manager.feedback.levels import is_human_truth


def _ev(actor="user", batch="b", kind="confirm", **p):
    return SimpleNamespace(kind=kind, actor=actor, batch=batch, payload={"v": "confirm", "shape": "公", **p})


def test_is_human_truth_matrix():
    assert is_human_truth(_ev(level="human"))
    assert not is_human_truth(_ev(level="ai"))                       # 字貫 5.7 万条那种：actor=user、level=ai
    assert is_human_truth(_ev())                                     # 没写 level、actor=user：来源不明按人裁
    assert not is_human_truth(_ev(actor="model"))                    # 没写 level、model 写的：不是
    assert is_human_truth(_ev(actor="model", batch="r77-重绑"))      # 人授意批
    assert not is_human_truth(_ev(level="machine"))
    assert not is_human_truth(_ev(source="vision"))
    assert not is_human_truth(_ev(kind="vision_check"))
    assert not is_human_truth(_ev(batch="ZM-cmpqc-0101"))            # 批次覆盖表：一律 ai
    assert is_human_truth({"actor": "user", "kind": "confirm", "payload": {"level": "human"}, "batch": "x"})   # dict 也行
    assert not is_human_truth({"actor": "user", "kind": "confirm", "payload": {"level": "ai"}, "batch": "x"})


def test_label_origin_of():
    assert label_origin_of(_ev(level="human")) == "human"
    assert label_origin_of(_ev(level="ai")) == "model"
    assert label_origin_of(_ev()) == "human"
    assert label_origin_of(_ev(source="vision")) == "vision"
    assert label_origin_of(_ev(actor="align", level="ai")) == "align"


def _write(d, rows):
    d.mkdir(parents=True)
    (d / "vol01-x-decide.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")


def _row(key, shape, ts, **p):
    return {"actor": "user", "kind": "confirm", "ts": ts, "batch": "vol01-x-decide", "seq": 1,
            "target": {"key": key, "unit": "cell", "step": "char_decide", "book": "vol01"},
            "payload": {"v": "confirm", "shape": shape, **p}}


def test_load_verdicts_only_human_level(tmp_path):
    from guji_manager.eval import round_check as rc
    root = tmp_path / "ws"
    _write(root / "feedback" / "events", [
        _row("vol01:1:1:1", "甲", "1", level="human"), _row("vol01:1:1:2", "乙", "1", level="ai"),
        _row("vol01:1:1:3", "丙", "1"),                                # 没写 level 的老事件：按人裁
        _row("vol01:1:1:1", "丁", "2", level="ai")])                   # AI 后写的不盖人裁
    assert rc.load_verdicts("vol01", root=root) == {"vol01:1:1:1": "甲", "vol01:1:1:3": "丙"}


def test_exp_load_human_events_by_level(tmp_path):
    from guji_manager.exp import labels as L
    d = tmp_path / "events"
    _write(d, [_row("vol01:1:1:1", "甲", "1", level="human"), _row("vol01:1:1:2", "乙", "1", level="ai")])
    labs = L.load_human_events({"path": str(d)}, ["vol01"])
    assert [x.cell for x in labs] == ["vol01:1:1:1"]
