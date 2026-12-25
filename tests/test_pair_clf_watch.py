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


def test_merge_stop_only_grows():
    cur = {"B1": ["吕呂"]}
    merged, new = W.merge_stop(cur, "B1", [{"pair": "髙高"}, {"pair": "髙高"}])
    assert new == ["B1:髙高"] and merged == {"B1": ["吕呂", "髙高"]} and cur == {"B1": ["吕呂"]}
    assert W.merge_stop(merged, "B1", [{"pair": "髙高"}])[1] == []


def test_central_unreadable_or_malformed_means_nothing_accepted(monkeypatch, tmp_path):
    """中心名单读不到或格式坏＝全部停放（不放），不能当空名单。"""
    from guji_manager import pair_clf_gate as G
    for raw in (None, "not json", "[1,2]", '{"B1": "髙高"}'):
        G._CENTRAL.clear()
        monkeypatch.setattr(G, "_central_raw", lambda raw=raw: raw)
        assert G.central_stopped(fresh=True) is None and G._stopped("B1", "髙高") is True


def test_central_stop_applies_on_another_machine(monkeypatch):
    """中心名单里停放的对：没有任何本地文件／环境变量的另一台机器上，stopped／accepted 立刻为真／假；本地只许再加不许减。"""
    from guji_manager import pair_clf_gate as G
    monkeypatch.delenv("GUJI_PAIR_CLF_STOPPED", raising=False)
    G._CENTRAL.clear()
    monkeypatch.setattr(G, "_central_raw", lambda: '{"B1": ["髙高"]}')
    assert G._stopped("B1", "髙高") and not G._stopped("B2", "髙高") and not G._stopped("B1", "吕呂")
    monkeypatch.setattr(G, "_read_passlist", lambda p=None: ("fp", {("B1", frozenset("髙高"))}))
    assert G.accepted("B1", "髙高", "fp") is False
    G._CENTRAL.clear()
    monkeypatch.setattr(G, "_central_raw", lambda: "{}")
    assert G.accepted("B1", "髙高", "fp") is True                               # 中心名单不停放：照放


def test_local_file_can_only_add_stop(monkeypatch, tmp_path):
    from guji_manager import pair_clf_gate as G
    st = tmp_path / "s.json"
    st.write_text('{"B1": ["吕呂"]}', encoding="utf-8")
    monkeypatch.setenv("GUJI_PAIR_CLF_STOPPED", str(st))
    G._CENTRAL.clear()
    monkeypatch.setattr(G, "_central_raw", lambda: '{"B1": ["髙高"]}')
    assert G._stopped("B1", "髙高") and G._stopped("B1", "吕呂")               # 本地加的也停；中心的不能被本地减


def test_write_central_refuses_when_unreadable_and_checks_readback(monkeypatch, tmp_path):
    import pytest
    from guji_manager import pair_clf_gate as G
    monkeypatch.setattr(G, "_central_raw", lambda: None)
    with pytest.raises(SystemExit):
        W.write_central({"B1": ["髙高"]})                                         # 读不到：拒写，不当空名单
    G._CENTRAL.clear()
    monkeypatch.setattr(G, "_central_raw", lambda: '{"B1": ["吕呂"]}')
    with pytest.raises(SystemExit):
        W._write({"B1": ["髙高"]}, {"B1": ["吕呂"]})                              # 少了已有的：只许增，拒


def test_write_central_reads_back_after_sync(monkeypatch, tmp_path):
    """写前读回、写后读回：sync 之后中心库读口包含刚写的内容才算成功；读回对不上就报错。"""
    import pytest
    from guji_manager import pair_clf_gate as G
    import guji_manager.datastore.workcopy as WC
    monkeypatch.setattr(WC, "central_data_dir", lambda ws, br="main": tmp_path)
    box = {"raw": '{"B1": ["吕呂"]}'}
    monkeypatch.setattr(G, "_central_raw", lambda: box["raw"])
    G._CENTRAL.clear()

    def sync_ok(ws, verb, paths):
        box["raw"] = (tmp_path / G.STOP_PATH).read_text(encoding="utf-8")
        return 0
    W._write({"B1": ["吕呂", "髙高"]}, {"B1": ["吕呂"]}, sync=sync_ok)
    assert G.central_stopped(fresh=True) == {"B1": ["吕呂", "髙高"]}
    box["raw"] = '{"B1": ["吕呂"]}'
    with pytest.raises(SystemExit):                                             # 读回对不上
        W._write({"B1": ["吕呂", "髙高"]}, {"B1": ["吕呂"]}, sync=lambda ws, v, p: 0)


def test_central_stop_list_cache_expires(monkeypatch):
    """长跑进程里中心停放名单有 TTL：过期重读，新停放几分钟内生效；读不到＝None（全部停放）。"""
    import time
    from guji_manager import pair_clf_gate as G
    G._CENTRAL.clear()
    box = {"raw": '{"W": []}'}
    monkeypatch.setattr(G, "_central_raw", lambda: box["raw"])
    assert G.central_stopped() == {"W": []}
    box["raw"] = '{"W": ["髙高"]}'
    assert G.central_stopped() == {"W": []}                         # 缓存内
    G._CENTRAL["t"] = time.time() - G.CENTRAL_TTL - 1
    assert G.central_stopped() == {"W": ["髙高"]}                   # 过期重读
    G._CENTRAL["t"] = 0; box["raw"] = None
    assert G.central_stopped() is None
    G._CENTRAL.clear()
