"""殿本「AI 文意改书文已有字」（缺省关，按书开）与「字不同」档按书关（协调者 12-25）。"""
from guji_manager import ai_hold as H, cand_gate as G

EV = {"wenyi": {"char": "宮", "conf": "high"}, "lm": {"char": "宮", "p": 0.99}, "vision_reads": [{"char": "宮"}]}
Q = "芙蓉「宮中無石欄」"


def _hold(monkeypatch, **kw):
    monkeypatch.setattr(H, "registered_variant", lambda a, b, include_tongjia=True: False)
    monkeypatch.setattr(H, "tongjia_hold", lambda *a, **k: None)
    base = dict(basis="wenyi", book="96mid1ogzk", basis_class="文意", basis_note=Q, machine="官X", ow_ev=EV, human=False)
    base.update(kw)
    return H.ai_overwrite_hold("官", "宮", **base)


def test_off_by_default(monkeypatch):
    monkeypatch.setattr("guji_manager.cand_gate._policy_books", lambda k: set())
    assert H.wenyi_overwrite_books() == frozenset()
    assert "不改书文已有字" in _hold(monkeypatch, basis="xx")


def test_on_needs_all_five(monkeypatch):
    monkeypatch.setattr("guji_manager.cand_gate._policy_books", lambda k: {"96mid1ogzk"} if k == "ai.overwrite_wenyi" else set())
    assert H.wenyi_overwrite_why("官", "宮", book="96mid1ogzk", basis_class="文意", basis_note=Q, machine="官X", ow_ev=EV, human=False) is None
    assert _hold(monkeypatch, basis="vision") is None                                             # 条件齐全：放
    assert _hold(monkeypatch, book="别的书", basis="vision")                                       # 没开的书不放
    assert _hold(monkeypatch, basis="vision", basis_note="文意很通")                                # ② 没有原文引句
    assert _hold(monkeypatch, basis="vision", basis_class="整理本同字")                              # ② 不是文意类
    assert _hold(monkeypatch, basis="vision", ow_ev={**EV, "lm": {"char": "宮", "p": 0.5}})        # ③ 单路／不高
    assert _hold(monkeypatch, basis="vision", ow_ev={**EV, "wenyi": {"char": "宮", "conf": "mid"}})
    assert _hold(monkeypatch, basis="vision", ow_ev={**EV, "vision_reads": [{"char": "官"}]})      # ③ 看图一路读现字
    assert _hold(monkeypatch, basis="vision", human=True) and _hold(monkeypatch, basis="vision", human=None)   # ④ 有人裁／不知道
    assert "疑刻本异文" in _hold(monkeypatch, basis="vision", machine="官")                        # ⑤ 机器首选＝现字
    assert _hold(monkeypatch, basis="vision", machine=None)                                       # ⑤ 读不到


def test_synonym_variant_and_tongjia_still_block(monkeypatch):
    monkeypatch.setattr("guji_manager.cand_gate._policy_books", lambda k: {"96mid1ogzk"} if k == "ai.overwrite_wenyi" else set())
    monkeypatch.setattr(H, "registered_variant", lambda a, b, include_tongjia=True: True)
    assert "同义异体" in H.ai_overwrite_hold("官", "宮", "vision", book="96mid1ogzk", basis_class="文意", basis_note=Q, machine="官X", ow_ev=EV, human=False)


def test_ref_diff_off_only_for_empty_or_same_and_not_variant(monkeypatch):
    monkeypatch.setattr("guji_manager.cand_gate._policy_books", lambda k: {"96mid1ogzk"} if k == "ref_diff.off_for_diff_meaning" else set())
    monkeypatch.setattr(G, "in_wenyi_group", lambda a, b: False)
    monkeypatch.setattr(H, "registered_variant", lambda a, b, include_tongjia=True: (a, b) in {("甲", "乙")})
    monkeypatch.setattr("guji_manager.near_pairs.non_variant_pairs", lambda: {frozenset("丙丁")})
    f = lambda v, r, cur, book="96mid1ogzk": G.ref_policy_hold(v, r, "chars", book, None, cur)
    assert f("本", "木", "") is None and f("本", "木", "□") is None and f("本", "木", "本") is None        # 现字空／占位／已是该字：关
    assert "ref_differs" in f("本", "木", "木")                       # 现字是另一个字：照旧
    assert "ref_differs" in f("本", "木", None)                       # 不知道现字：照旧
    assert "ref_differs" in f("本", "木", "", book="别的书")           # 没开的书照旧
    assert "ref_differs" in f("甲", "乙", "")                         # 同义异体照旧
    assert "ref_differs" in f("丙", "丁", "")                         # 通假／异义照旧
