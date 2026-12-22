# -*- coding: utf-8 -*-
"""审阅卡「相似字」alt：近似字 → 三家异体族合并 → 按字块图排序 → pending 字段。

数据全在测试里造（字统网响应、部件檢索表、向量），不联网、不需要 torch；
只有 `family_pool` 读本仓 `config/variants/variants.json` 的现成边（弊—𡚁）。
"""
from __future__ import annotations

import io
import json

import numpy as np

from guji_manager.review import variant_sources as vs
from guji_manager.review.alt_cands import attach, pivots_of, rank_pool
from guji_manager.review.proof_fields import pending_fields


def _zi_doc(q: str, forms: list[str]) -> dict:
    """仿字统网 /api/zi/<q>：一个字形＝q 的节点，连到若干节点（字形各为 forms 里的字）。"""
    def node(k, form, zheng=""):
        n = [k, "TVAR", k, "0", form, form, form, "", None, None, zheng]
        return n + [None] * 6
    nodes = {"Q": node("Q", q)}
    edges = []
    for i, f in enumerate(forms):
        nodes[f"N{i}"] = node(f"N{i}", f)
        edges.append(["Q", f"N{i}"])
    nodes["FAR"] = node("FAR", "遠")                  # 两跳外，不收
    edges.append(["N0", "FAR"])
    return {"yi": {"nodes": nodes, "edges": edges}}


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_pivots_of_priority_and_dedup():
    card = {"ref": {"char": "弊", "form": "獘"}, "ctx": {"char": "弊", "llm_suggestion": None},
            "db": {"candidates": [["敝", 0.9], ["幣", 0.8], ["蔽", 0.7], ["x", 0.1]]},
            "form": {"forms": ["𡚁"]}, "jys": None, "char": "敝"}
    assert pivots_of(card, ["斃"]) == ["弊", "獘", "敝", "幣", "蔽", "𡚁", "斃"]


def test_rank_pool_orders_by_cosine_and_drops_unrenderable():
    q = np.array([1.0, 0.0])
    vec = {"甲": np.array([0.6, 0.8]), "乙": np.array([1.0, 0.0]), "丙": np.array([0.0, 1.0])}
    pool = {c: {"p": "乙", "src": "v"} for c in ("甲", "乙", "丙", "丁")}       # 丁 渲染不出
    got = rank_pool(q, pool, lambda cs: {c: vec[c] for c in cs if c in vec}, k=2)
    assert [a["c"] for a in got] == ["乙", "甲"]
    assert got[0] == {"c": "乙", "s": 1.0, "p": "乙", "src": "v"}


def test_pending_fields_carries_alt():
    card = {"id": "b:1:2:3", "doubts": [], "ref": {"char": "弊", "op": "equal"}}
    attach([card], {"b:1:2:3": [{"c": "𡚁", "s": 0.912345, "p": "弊", "src": "v,zi"}]})
    out = pending_fields(card)
    assert out["alt"] == [{"c": "𡚁", "s": 0.9123, "p": "弊", "src": "v,zi"}]
    assert "alt" not in pending_fields({"id": "x", "doubts": []})


def test_alt_eval_ranks_and_hard_tier():
    from guji_manager.review.alt_cands import alt_eval
    cards = [
        {"id": "b:1", "ref": {"char": "弊"}, "alt": [{"c": "弊"}, {"c": "𡚁"}]},          # 整理本字即答案：不算难格
        {"id": "b:2", "ref": {"char": "弊"}, "db": {"candidates": [["敝", 0.9]]},
         "alt": [{"c": "斃"}, {"c": "獘"}, {"c": "𡚁"}]},                                 # 难格，排第 3
        {"id": "b:3", "ref": {"char": "歷"}, "alt": [{"c": "歷"}]},                      # 难格，没找到
        {"id": "b:4", "alt": [{"c": "甲"}]},                                             # 没人裁，不算
    ]
    res = alt_eval(cards, {"b:1": "弊", "b:2": "𡚁", "b:3": "厯"})
    assert res["all"]["n"] == 3 and res["all"]["top1"] == 1 and res["all"]["top3"] == 2
    assert res["hard"] == {"n": 2, "top1": 0, "top3": 1, "top5": 1, "top10": 1, "in_alt": 1, "mean_rank_when_hit": 3.0}
    assert res["hard_examples"][0] == {"g": "𡚁", "rank": 3, "old": "弊敝"}


def test_alt_for_cards_cuts_patch_when_cache_missing(monkeypatch):
    """缓存里没有字块图（从产物包出单）时走 ctx 现切；没有 ctx 就跳过并记数。"""
    from open_guji_cv.clustering import rare_panel
    from guji_manager.review import alt_cands as ac

    class Bank:
        available = True
        def embed(self, img):
            return np.array([1.0, 0.0])
        def vectors(self, chars):
            return {c: np.array([1.0, 0.0]) if c == "已" else np.array([0.0, 1.0]) for c in chars}

    class Ctx:
        keys = []
        def image(self, kind, key):
            self.keys.append((kind, key))
            return np.zeros((8, 8), np.uint8)

    monkeypatch.setattr(rare_panel, "rare_patch", lambda *a, **k: None)
    monkeypatch.setattr(rare_panel, "_book_norm_stroke", lambda b: None)
    monkeypatch.setattr("open_guji_cv.clustering.normalize.normalize_patch", lambda img, stroke_width=None: img)
    monkeypatch.setattr(vs, "family_pool", lambda piv, zi=None: {"已": {"p": "己", "src": "v"}, "巳": {"p": "己", "src": "v"}})
    card = {"id": "b:3:1:6", "page": 3, "col": 1, "slot": 6, "char": "己"}
    logs = []
    assert ac.alt_for_cards("b", [card], bank=Bank(), log=logs.append) == {}
    assert any("取不到字块图" in m for m in logs)
    ctx = Ctx()
    got = ac.alt_for_cards("b", [card], bank=Bank(), ctx=ctx)
    assert [a["c"] for a in got["b:3:1:6"]] == ["已", "巳"] and ctx.keys == [("char_patch", "p0003c01s6")]


def test_symbol_hint_threshold():
    """图像与某个符号模板够像（≥ SYM_MIN）才提示符号，否则不提示（设计 4.3 兜底）。"""
    from guji_manager.review.alt_cands import SYM_MIN, symbol_hint
    q = np.array([1.0, 0.0])
    near = np.array([SYM_MIN + 0.01, (1 - (SYM_MIN + 0.01) ** 2) ** 0.5])
    far = np.array([SYM_MIN - 0.1, (1 - (SYM_MIN - 0.1) ** 2) ** 0.5])
    assert symbol_hint(q, lambda cs: {c: (near if c == "○" else far) for c in cs}) == "○"
    assert symbol_hint(q, lambda cs: {c: far for c in cs}) is None




def test_alt_scrubs_strong_simplified_keeps_machine_char(monkeypatch):
    """强简体过滤（12-22，GM4 报候选自带简体）：总开关开时，整理本带进来的简体（piv）换繁体、一简多繁都给；
    卡上机器字照留；关着（cv 缺省）时原样。"""
    from open_guji_cv.clustering import rare_panel
    from guji_manager.review import alt_cands as ac

    class Bank:
        available = True
        def embed(self, img):
            return np.array([1.0, 0.0])
        def vectors(self, chars):
            return {c: np.array([1.0, 0.0]) for c in chars}

    monkeypatch.setattr(rare_panel, "rare_patch", lambda *a, **k: np.zeros((8, 8), np.uint8))
    monkeypatch.setattr(rare_panel, "_book_norm_stroke", lambda b: None)
    monkeypatch.setattr("open_guji_cv.clustering.normalize.normalize_patch", lambda img, stroke_width=None: img)
    monkeypatch.setattr(vs, "family_pool", lambda piv, zi=None: {"尽": {"p": "尽", "src": "piv"}, "删": {"p": "删", "src": "piv"}})
    monkeypatch.setattr(ac, "simp_scope", lambda: ("x", None))
    card = {"id": "b:1:1:1", "page": 1, "col": 1, "slot": 1, "ref": {"char": "尽"}, "char": "删"}
    monkeypatch.setenv("GUJI_STRONG_SIMP_FILTER", "off")
    assert {a["c"] for a in ac.alt_for_cards("b", [card], bank=Bank())["b:1:1:1"]} == {"尽", "删"}
    monkeypatch.setenv("GUJI_STRONG_SIMP_FILTER", "on")
    got = {a["c"] for a in ac.alt_for_cards("b", [card], bank=Bank())["b:1:1:1"]}
    assert got == {"盡", "儘", "删"}                        # 整理本字不进保留集；机器字 删 照留


def test_keep_of_has_machine_human_votes_not_ref():
    from guji_manager.review.alt_cands import keep_of
    card = {"char": "甲", "human": "乙", "votes": {"丙": 2}, "ref": {"char": "丁"}}
    assert keep_of(card, ["戊"]) == frozenset("甲乙丙戊")


def test_keep_of_reader_field_shown_cands_and_alt():
    """保留集读读者改字意见 reader（[{c,n,note}]）、cands.list（含 src.reader）、卡上已显示过的 alt（GM2/CV3 12-22）。"""
    from guji_manager.review.alt_cands import keep_of
    card = {"reader": [{"c": "删", "n": 2}], "cands": {"list": [{"c": "尽", "src": {"reader": 1}}, {"c": "万", "src": {}}]},
            "alt": [{"c": "热"}]}
    assert keep_of(card) == frozenset("删尽万热")


def test_vote_chars_reads_web_votes_and_picks(tmp_path):
    """该格已有的点票、二选一票字进保留集；别的来源（批脚本）不算；册名按数值认。"""
    import json as _j
    from guji_manager.review.alt_cands import vote_chars
    d = tmp_path / "decisions"
    d.mkdir()
    rows = [{"id": "1", "cell_key": "001:3:4:5", "value": "删", "source": "web_vote"},
            {"id": "2", "cell_key": "01:3:4:6", "value": "尽", "source": "", "kind": "pick2"},
            {"id": "3", "cell_key": "01:3:4:7", "value": "热", "source": "console"},
            {"id": "4", "cell_key": "02:3:4:5", "value": "数", "source": "web_vote"}]
    (d / "01.jsonl").write_text("\n".join(_j.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    got = vote_chars("01", tmp_path)
    assert got == {"01:3:4:5": frozenset("删"), "01:3:4:6": frozenset("尽")}


def test_keep_of_shown_false_for_recompute_old_cards():
    """重算旧卡（shown=False）：不读旧 alt／cands.list；没人投过的简体换掉，有票的留，读者提的留（CV3 12-22）。"""
    from guji_manager.review.alt_cands import keep_of
    card = {"char": "盡", "alt": [{"c": "尽"}, {"c": "热"}], "cands": {"list": [{"c": "万"}]},
            "reader": [{"c": "删", "n": 1}]}
    k = keep_of(card, extra=("热",), shown=False)
    assert "尽" not in k and "万" not in k          # 没人投过：不保，会被换掉
    assert "热" in k                                 # 有票：留
    assert "删" in k and "盡" in k                   # 读者提的、机器字：留
    assert {"尽", "万"} <= keep_of(card)            # 新出卡缺省 shown=True：显示过的都留


def test_vote_chars_warns_or_raises_when_decisions_missing_or_stale(tmp_path, capsys):
    """读不到本机 decisions/（没目录、没文件、太旧）告警；strict（重算旧卡）拒跑；读到了打印「N 格有票字进保留集」。"""
    import json as _j
    import os
    import pytest
    from guji_manager.review.alt_cands import StaleVotes, vote_chars
    assert vote_chars("01", tmp_path) == {}
    assert "本机没有" in capsys.readouterr().err
    with pytest.raises(StaleVotes):
        vote_chars("01", tmp_path, strict=True)
    d = tmp_path / "decisions"
    d.mkdir()
    assert vote_chars("01", tmp_path) == {} and "没有决定文件" in capsys.readouterr().err
    f = d / "01.jsonl"
    f.write_text(_j.dumps({"cell_key": "01:3:4:5", "value": "删", "source": "web_vote"}, ensure_ascii=False), encoding="utf-8")
    assert vote_chars("01", tmp_path) == {"01:3:4:5": frozenset("删")}
    assert "1 格有票字进保留集" in capsys.readouterr().err
    old = f.stat().st_mtime - 3 * 86400
    os.utime(f, (old, old))
    assert vote_chars("01", tmp_path) == {"01:3:4:5": frozenset("删")}     # 太旧：告警，但照用
    assert "小时没更新" in capsys.readouterr().err
    with pytest.raises(StaleVotes):
        vote_chars("01", tmp_path, strict=True)


def test_filter_off_reads_no_votes(monkeypatch, capsys):
    """开关关着：不读票字、不告警（输出逐条不变）。"""
    monkeypatch.setenv("GUJI_STRONG_SIMP_FILTER", "off")
    from guji_manager.review.alt_cands import filter_on
    assert filter_on() is False


def test_scrub_passes_codepoint_config_dir(monkeypatch, tmp_path):
    """manager 把书仓配置目录传给 cv：本书码位表目标字（全唐文 侶→侣）不当简体过滤。"""
    from guji_manager.review import alt_cands as AC
    (tmp_path / "codepoints.yaml").write_text("codepoints:\n  侶: 侣\n", encoding="utf-8")
    monkeypatch.setenv("GUJI_STRONG_SIMP_FILTER", "on")
    monkeypatch.setattr(AC, "simp_scope", lambda: ("995ejelvk0x", None))
    monkeypatch.setitem(AC._CFG, "", str(tmp_path))
    monkeypatch.delenv("GUJI_WORKSPACE", raising=False)
    S = AC._strong_mod()
    if S is None or not hasattr(S, "codepoint_targets"):
        import pytest
        pytest.skip("cv 太旧")
    assert [a["c"] for a in AC.scrub_alt([{"c": "侣", "s": 1.0}])] == ["侣"]
    monkeypatch.setitem(AC._CFG, "", None)
    assert [a["c"] for a in AC.scrub_alt([{"c": "侣", "s": 1.0}])] == ["侶"]
