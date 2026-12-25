"""pair-clf-watch：分类器放行的格被用户点成别字 → 该字对×书停放；只增不减；干跑不写；只认人裁。"""
import json

from guji_manager import pair_clf_watch as W
from guji_manager._cv import EventTarget, make_event


def _ev(key, shape, level="human", i=1):
    p = {"v": "confirm", "shape": shape, "level": level, "by": "x", "channel": "web_vote"}
    return make_event("H", i, "confirm", EventTarget(step="feedback", unit="cell", key=key, book="02", anchor={"u": i}), p, actor="user" if level == "human" else "model")


CELLS = {"02:5:3:7": {"char": "高", "pair": "髙高", "clf": "x"}, "02:5:3:8": {"char": "高", "pair": "髙高", "clf": "x"},
         "02:6:1:1": {"char": "呂", "pair": "吕呂", "clf": "x"}}


def test_mismatch_only_for_human_clicks_with_different_char():
    human = {"2:5:3:7": _ev("02:5:3:7", "髙"), "02:5:3:8": _ev("02:5:3:8", "高", i=2), "02:6:1:1": _ev("02:6:1:1", "吕", level="ai", i=3)}
    bad = W.find_mismatches(CELLS, human)
    assert [(m["key"], m["user_char"]) for m in bad] == [("02:5:3:7", "髙")]       # 册号 2／02 同一册；同字不算；AI 不算


def test_stop_pairs_dry_run_apply_and_only_grows(tmp_path):
    p = tmp_path / "stopped.json"
    p.write_text('{"B1": ["吕呂"]}', encoding="utf-8")
    bad = [{"pair": "髙高"}, {"pair": "髙高"}]
    assert W.stop_pairs("B1", bad, p, apply=False) == ["B1:髙高"]
    assert json.loads(p.read_text(encoding="utf-8")) == {"B1": ["吕呂"]}          # 干跑不写
    assert W.stop_pairs("B1", bad, p, apply=True) == ["B1:髙高"]
    assert json.loads(p.read_text(encoding="utf-8")) == {"B1": ["吕呂", "髙高"]}   # 原有的不删
    assert W.stop_pairs("B1", bad, p, apply=True) == []                            # 再跑不重复


def test_stopped_pair_blocks_acceptance(tmp_path, monkeypatch):
    from guji_manager import pair_clf_gate as G
    st = tmp_path / "s.json"
    monkeypatch.setenv("GUJI_PAIR_CLF_STOPPED", str(st))
    W.stop_pairs("B1", [{"pair": "髙高"}], st, apply=True)
    assert G._stopped("B1", "髙高") and not G._stopped("B2", "髙高")
