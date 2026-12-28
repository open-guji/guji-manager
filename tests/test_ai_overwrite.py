"""AI 不改书文已有字（CV0 12-24 21:17Z／21:20Z）。"""
from guji_manager import waive as _waive
import pytest
from unittest import mock
from guji_manager import account_registry as AR

from guji_manager import ai_hold as H


_REAL_REGISTERED_VARIANT = H.registered_variant       # autouse 夹具会换掉它，要测真函数的用例用这个


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(H, "registered_variant", lambda a, b: frozenset((a, b)) == frozenset("搖摇"))


def test_blank_and_same_pass():
    assert H.ai_overwrite_hold("□", "子", "wenyi") is None          # 补字
    assert H.ai_overwrite_hold("", "子", "wenyi") is None
    assert H.ai_overwrite_hold("甲", "甲", "wenyi") is None
    assert H.ai_overwrite_hold("甲", "乙", "wenyi", same=lambda a, b: True) is None   # 码位归一后同字


def test_wenyi_keeps_existing_char_except_ji_yi_si(monkeypatch):
    # 自造混用字组表（不依赖本机 cv 的 wenyi.json 版本；天夭 cv v0.12.20 才有）：与 wenyi.json 里 mixed 的 global 组一致，全唐文日曰按书覆盖为 partial
    from guji_manager import cand_gate as G
    monkeypatch.setattr(G, "_MIXED_GROUPS", [(g, frozenset(c)) for g, c in (("jys", "己已巳"), ("ry", "日曰"), ("qg", "千干"), ("wushu", "戍戌"),
                                                                        ("p:汨汩", "汨汩"), ("zhou", "冑胄"), ("p:天夭", "天夭"))])
    monkeypatch.setattr(G, "_MIXED_OVERRIDES", [{"book": "全唐文", "group": "ry", "wenyi_kind": "partial"}])
    assert "留现字" in H.ai_overwrite_hold("木", "本", "wenyi")
    assert H.ai_overwrite_hold("日", "曰", "wenyi_majority") is None          # 日曰是 wenyi.json 的混用字组（GM3 12-24 取代「只放己已巳」）
    assert "留现字" in H.ai_overwrite_hold("日", "曰", "wenyi", book="全唐文")   # 全唐文日曰按书覆盖为 partial，不豁免
    assert "留现字" in H.ai_overwrite_hold("未", "末", "wenyi")                # 未末 partial 不豁免
    assert "留现字" in H.ai_overwrite_hold("予", "子", "wenyi")                # 其他形近异义组不豁免
    for a, b in (("千", "干"), ("戍", "戌"), ("汨", "汩"), ("冑", "胄"), ("天", "夭")):
        assert H.ai_overwrite_hold(a, b, "wenyi") is None
    for ph in ("□", "〓", "▣", "", "\ue000"):
        assert H.ai_overwrite_hold(ph, "子", "wenyi") is None                  # 缺字补字不被误挡
    assert "留现字" in H.ai_overwrite_hold("太", "大", "")                    # 老批没记 basis 按文意
    for a, b in (("己", "已"), ("已", "巳"), ("巳", "己")):
        assert H.ai_overwrite_hold(a, b, "wenyi") is None                      # 己已巳放开
    assert "留现字" in H.ai_overwrite_hold("己", "子", "wenyi")               # 只放组内互改


def test_vision_channels_pass_for_different_meaning_but_not_registered_variants():
    for b in ("vision", "carved_form", "blind2", "jiazhu_song"):
        # 12-27 起（GUJI-886）：整理本同字＋看图类通道也不改书文现字，缺省留现字挂待审；只认登记表逐格例外或开了 ai.overwrite_wenyi 的书
        assert "登记表逐格例外" in H.ai_overwrite_hold("木", "本", b, ref="本", basis_class="整理本同字", book="zzz", cell=("1", "2"))
        with mock.patch.object(AR, "overwrite_exempt", lambda ws, **k: {("1", "2", "本", "木"): {"x": 1}}):
            assert H.ai_overwrite_hold("木", "本", b, ref="本", basis_class="整理本同字", book="zzz", cell=("1", "2")) is None
            assert H.ai_overwrite_hold("木", "本", b, ref="本", basis_class="整理本同字", book="zzz", cell=("1", "3"))      # 别的格仍拦
        assert "同义异体" in H.ai_overwrite_hold("搖", "摇", b, ref="摇", basis_class="整理本同字")       # 登记的同义异体对：不论通道
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "wenyi")
    assert "留现字" in H.ai_overwrite_hold("木", "本", "wenyi", selfrev=True)  # 本书自审也过闸（GM3 12-24，CV0 令）
    assert H.ai_overwrite_hold("己", "已", "", selfrev=True) is None           # 自审里混用字组照放
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "", selfrev=True)     # 自审也不改同义异体


def test_env_switch(monkeypatch):
    monkeypatch.setenv("GUJI_AI_OVERWRITE", "1")                       # 一键放开已删：设了就报错，不悄悄放行也不悄悄忽略
    import pytest
    with pytest.raises(SystemExit):
        H.ai_overwrite_hold("木", "本", "wenyi")


def test_book_id_maps_to_book_name_for_partial_override():
    """land-web 传的是书 id：全唐文日曰按书覆盖为 partial，书 id 也要认（旧写法只认书名，id 会漏成豁免）。"""
    from guji_manager import cand_gate as G
    G._MIXED_GROUPS = None
    assert not G.keep_existing_exempt("日", "曰", book="995ejelvk0")
    assert not G.keep_existing_exempt("日", "曰", book="全唐文")
    assert G.keep_existing_exempt("日", "曰", book="988g89tszv")


def test_ai_vision_alone_is_not_evidence():
    """用户 12-24（CV0 经 A20 转述）：AI 只看图认字不算放行依据——看图／刻形／两路盲看／夹注宋，没有整理本／参校本同字就不放，补 □ 也一样。"""
    for b in ("vision", "carved_form", "blind2", "jiazhu_song"):
        assert "看图" in H.ai_overwrite_hold("木", "本", b)                     # 改现字：没 ref
        assert "看图" in H.ai_overwrite_hold("□", "本", b)                     # 补 □：没 ref
        assert "看图" in H.ai_overwrite_hold("□", "本", b, ref="木")           # ref 与 AI 字不同
        assert H.ai_overwrite_hold("□", "本", b, ref="本", basis_class="整理本同字") is None             # 参校本同字：独立依据在
        assert H.ai_overwrite_hold("木", "本", b, same=lambda x, y: True) is None   # 码位归一后同字，不是改字
    assert H.ai_overwrite_hold("□", "本", "wenyi") is None                     # 文意通道补 □ 不受影响
    assert H.ai_overwrite_hold("□", "子", "") is None


def test_vision_only_table_only_tightens(monkeypatch):
    """CV0 21:51Z：环境变量／配置只许往「只看图」表里加类别，不许删缺省那四类。"""
    base = {"vision", "carved_form", "blind2", "jiazhu_song"}
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "vision")
    assert H.vision_only_basis() >= base                                   # 少写不会删
    assert "看图" in H.ai_overwrite_hold("□", "本", "blind2")
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "")
    assert H.vision_only_basis() >= base and "看图" in H.ai_overwrite_hold("□", "本", "vision")
    monkeypatch.setenv("GUJI_VISION_ONLY_BASIS", "my_new_basis")
    assert H.vision_only_basis() == frozenset(base | {"my_new_basis"})      # 加得进去
    assert "看图" in H.ai_overwrite_hold("□", "本", "my_new_basis")
    monkeypatch.delenv("GUJI_VISION_ONLY_BASIS")
    assert H.vision_only_basis() >= base


def test_vision_only_unbacked_shared_helper():
    assert H.vision_only_unbacked("vision", "本", None) and H.vision_only_unbacked("blind2", "本", "木")
    assert not H.vision_only_unbacked("vision", "本", "本", basis_class="整理本同字") and H.vision_only_unbacked("vision", "本", "本") and H.vision_only_unbacked("vision", "本", "异", basis_class="整理本同字") and not H.vision_only_unbacked("wenyi", "本", None)
    assert H.vision_only_unbacked("vision", "本", "木", same=lambda a, b: True, basis_class="整理本同字")      # 整理本同字只认同一个字，登记同义不算（CV0 22:50Z）


def test_settle_does_not_close_card_for_vision_only_ai_event():
    """AI 只看图决定落不了字，对账也不能把卡关掉（CV0 21:51Z 第 3 点）。"""
    from guji_manager.review.settle_sync import _vision_only_event
    import json
    rest = lambda sh, p, b: [sh, None, json.dumps(p) if p is not None else None, None, None, None, None, None, None, None, None, b]
    assert _vision_only_event(rest("本", {"ref": "木"}, "vision"))
    assert _vision_only_event(rest("本", None, "blind2"))
    assert not _vision_only_event(rest("本", {"ref": "本", "basis_class": "整理本同字"}, "vision"))
    assert not _vision_only_event(rest("本", None, None))                  # 文意等别的依据照旧可结案
    assert not _vision_only_event(rest("本", {"basis": "wenyi"}, None))


def test_selfrev_batch_also_goes_through_keep_existing_gate():
    """GM3 12-24：自审批照样过「AI 不改书文已有字」闸，填了独立依据（整理本同字／上下文文意）也不例外。"""
    for b in ("vision", "wenyi", ""):
        assert "同义异体" in H.ai_overwrite_hold("搖", "摇", b, selfrev=True, ref="摇", basis_class="整理本同字")      # 登记的同义异体对：任何依据都不改现字
    assert "留现字" in H.ai_overwrite_hold("未", "末", "wenyi", selfrev=True, ref="末")      # 其他形近异义字：文意不改现字
    assert H.ai_overwrite_hold("千", "干", "wenyi", selfrev=True) is None                   # 混用字组照旧豁免
    assert H.ai_overwrite_hold("□", "子", "vision", selfrev=True, ref="子", basis_class="整理本同字") is None          # 补 □ 有整理本同字：可


def test_replay_dianben_17_carved_variants_all_held():
    """真实错例回放（12-24 ZM 根治核查）：殿本 12-21 起 AI 级落字改掉书文现字、图上其实是改前字的 17 格（王→主、春→舂、木→本…），
    不论依据是文意还是看图，现在都必须留现字挂待审。同批 359 条改现字记录整表回放：文意依据拦 350、其余 9 条是己已巳组（按口径放）；看图依据 359/359 拦。"""
    import csv
    from pathlib import Path
    from guji_manager.ai_hold import ai_overwrite_hold
    p = Path(__file__).parent / "fixtures" / "dianben_ai_overwrite_17.tsv"
    rows = list(csv.DictReader(p.open(encoding="utf-8"), delimiter="\t"))
    assert len(rows) == 17
    for r in rows:
        assert ai_overwrite_hold(r["改前"], r["改后"], "wenyi", book="96mid1ogzk"), r
        assert ai_overwrite_hold(r["改前"], r["改后"], "vision", book="96mid1ogzk"), r

def test_user_nod_exception_is_per_event_and_cell(monkeypatch, tmp_path):
    """用户点头的逐格例外：事件 id＋册＋u＋AI 字＋书文现字全对上才放；不是前缀通配；异体对要单独标 1。"""
    f = tmp_path / "nod.tsv"
    f.write_text("# c\nWS\tevt_a\t84\t9147\t允\t尤\tb\tGUJI-878#15366\tt\t0\n"
                 "WS\tevt_v\t01\t4416\t摇\t搖\tb\tGUJI-878#15366\tt\t1\n"
                 "WS\tevt_any\t05\t7\t本\t*\tb\tGUJI-878#15363\tt\t0\n", encoding="utf-8")
    monkeypatch.setattr(H, "_NOD", f)
    assert H.user_nod("WS", "evt_a", "84", 9147, "允", "尤")
    assert not H.user_nod("WS", "evt_a", "84", 9147, "允", "九")        # 现字变了
    assert not H.user_nod("WS", "evt_a", "85", 9147, "允", "尤")        # 册不同（u 跨册重号）
    assert not H.user_nod("WS", "evt_a", "84", 9147, "尢", "尤")        # AI 字变了
    assert not H.user_nod("WS", "evt_other", "84", 9147, "允", "尤")    # 别的事件，哪怕批名一样
    assert not H.user_nod("OTHER", "evt_a", "84", 9147, "允", "尤")
    assert H.user_nod("WS", "evt_any", "5", 7, "本", "任何字")          # 现字写 * 不限
    n = H.user_nod("WS", "evt_a", "84", 9147, "允", "尤")
    assert "留现字" in H.ai_overwrite_hold("尤", "允", "", ref="允") and H.ai_overwrite_hold("尤", "允", "", ref="允", nod=n) is None
    v = H.user_nod("WS", "evt_v", "01", 4416, "摇", "搖")
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "", nod=n)      # 没标异体对放行的例外不放同义异体
    assert H.ai_overwrite_hold("搖", "摇", "", nod=v) is None
    assert "看图" in H.ai_overwrite_hold("尤", "允", "vision", nod=n)    # 例外不免「只看图不算依据」


def test_user_nod_hanshu_title_only_placeholder_cur(monkeypatch, tmp_path):
    f = tmp_path / "nod.tsv"
    f.write_text("WS\tevt_t\t36\t7270\t漢\t□\tb\tGUJI-878#15363\tt\t0\n", encoding="utf-8")
    monkeypatch.setattr(H, "_NOD", f)
    assert H.user_nod("WS", "evt_t", "36", 7270, "漢", "□") and H.user_nod("WS", "evt_t", "36", 7270, "漢", "")
    assert not H.user_nod("WS", "evt_t", "36", 7270, "漢", "漠")        # 现字是别的字：不免闸，拦下来看


def test_registered_variant_excludes_tongjia_and_wenyi_group(monkeypatch):
    """通假／异义（已巳 解懈 渴竭 醫翳）不当同义异体；真异体照拦（CV0 12-24 22:14Z，MJ 重算表 97 格）。用真函数，不用夹具里的替身。"""
    monkeypatch.setattr(H, "registered_variant", _REAL_REGISTERED_VARIANT)
    assert not H.registered_variant("已", "巳")           # 混用字组（己已巳）：只按文意，放行
    import json
    from guji_manager.near_pairs import non_variant_pairs
    for a, b in ("解懈", "渴竭", "醫翳", "液掖", "薑姜", "齊齋"):
        assert H.registered_variant(a, b)               # 通假／异义对 0.8.141 整类照旧拦（CV0 22:29Z；带机器首选的放法 0.8.142）
    for pr in non_variant_pairs():                      # 清单里每一对（除混用字组）都照拦
        a, b = sorted(pr)
        if (a, b) != ("已", "巳") and (b, a) != ("已", "巳"):
            assert H.registered_variant(a, b), (a, b)
    for a, b in ("鐵鐡", "賓賔", "会㑹".replace("会", "會"), "増增"):
        assert H.registered_variant(a, b)
    for a, b in ("薑姜", "齊齋"):                         # 依据不足（有 yitizi／unihan 边）：不在 non_variant_pairs，照旧拦
        assert H.registered_variant(a, b)
    monkeypatch.setattr("guji_manager.near_pairs.registry_variant_pairs", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("读不到")))
    assert H.registered_variant("鐵", "鐡")                # 读不到登记表：偏严，当同义异体拦

def test_collect_basis_of_src_strict():
    """collect 按来源标签分依据：只有收单自己生成的「AI文意/…」才算文意；写成「AI文意」没斜杠、别的 AI 来源、空，一律按看图从严。"""
    from guji_manager.collect import ai_basis_of_src as f
    assert f("AI文意/G1/按格") == "wenyi"
    assert f("AI文意/G1/改版重键") == "wenyi"
    assert f("AI文意") == "vision"            # 标签写文意但不是收单生成的格式
    assert f("AI看图/x") == "vision"
    assert f("") == "vision" and f(None) == "vision"


def test_plan_edits_ai_label_without_basis_is_strict():
    """标签写「AI文意」但没有生成格式（等于读不到 basis）：按看图处理，整理本字不同就留现字挂待审。"""
    from guji_manager import collect as C
    char = {"pages": [{"columns": [{"cells": [{"a": "1:1:1", "c": "天"}]}]}]}
    plan = C.plan_edits(char, {"1:1:1": ("夭", "AI文意")}, None, None, book="988g25ri0x")
    assert plan["ai_keep"] and not plan["apply"]


def test_non_variant_pairs_config():
    """通假／异义（解懈 渴竭 醫翳 薑姜 齊齋）在 non_variant_pairs 里；已巳是混用字组，不在；真异体（鐵鐡 賓賔 會㑹）不在（CV0 12-24 22:29Z）。"""
    from guji_manager.near_pairs import non_variant_pairs
    nv = non_variant_pairs()
    for p in ("解懈", "渴竭", "醫翳", "薑姜", "齊齋"):
        assert frozenset(p) in nv
    assert frozenset("已巳") not in nv
    for p in ("鐵鐡", "賓賔", "會㑹"):
        assert frozenset(p) not in nv


def test_settle_vision_only_respects_basis_class():
    """对账与 land-web 同口径：载荷 basis_class＝文意／全书固定写法才不算只看图；说明文字不算。"""
    import json
    from guji_manager.review.settle_sync import _vision_only_event
    rest = lambda p: ["本", None, json.dumps(p), None, None, None, None, None, None, None, None, "blind2"]   # noqa: E731
    assert _vision_only_event(rest({"basis_class": "文意不明"})) and _vision_only_event(rest({"note": "文意"}))
    assert not _vision_only_event(rest({"basis_class": "文意"})) and not _vision_only_event(rest({"basis_class": "全书固定写法"}))


def test_pair_clf_is_machine_release_not_ref_evidence():
    """CV4 pair_clf 通道（provenance=match）：按机器放行对待，不是整理本同字的独立依据；冲突写成一句人话。"""
    from guji_manager import pair_clf_note as N
    from guji_manager.pair_clf_gate import is_pair_clf, unaccepted
    from guji_manager.ops.lib_backfill import released_by_pair_form
    ch = {"channel": "pair_clf", "provenance": "match", "evidence": {"pair_clf_admit": {"pair": "髙高", "char": "髙"}}}
    assert is_pair_clf(ch) and unaccepted(ch, "书") and released_by_pair_form({"channel": "pair_clf", "evidence": {}})       # 不入刻例
    # 事件载荷没有 ref（整理本字）时，basis 是看图类的不会因为 channel／provenance 变成有依据
    assert H.vision_only_unbacked("vision", "髙", None) and H.ai_overwrite_hold("高", "髙", "vision", ref=None) is not None
    note = N.conflict_note({"pair_clf_admit_conflict": {"pair": "髙高", "model": "髙", "ref": "高", "coord": "高", "lib_top": "高"}})
    assert "髙" in note and "整理本是「高」" in note and "没有自动放行" in note and "坐标" not in note   # 坐标＝整理本不重复写
    assert N.conflict_note({}) is None and N.conflict_note({"pair_clf_admit_conflict": "x"}) is None
    from guji_manager.review.cands_attach import add_tie_partners
    final = {"cands": [{"char": "髙", "p": 0.9, "evidence": {}}]}
    add_tie_partners(final, {"pair_clf_admit_conflict": {"model": "髙", "ref": "高", "lib_top": "𩫖"}})
    assert {c["char"] for c in final["cands"]} == {"髙", "高", "𩫖"}                                 # 分类器字、整理本字、库首位都摆出来


def test_tongjia_needs_machine_first_same_char(monkeypatch):
    """CV0 12-24 22:29Z：通假／异义对除文意外，机器首选也必须是这个字才放；首选另一个字／读不到都不放；整理本同字不算依据；混用字组照旧。"""
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    assert "机器首选是「解」" in H.ai_overwrite_hold("□", "懈", "wenyi", machine="解")     # 文意＝懈、首选＝解：拦
    assert H.ai_overwrite_hold("□", "懈", "wenyi", machine="懈") is None                  # 两者都是懈：放
    assert "读不到机器首选" in H.ai_overwrite_hold("□", "懈", "wenyi")                      # 读不到首选：不放
    assert "读不到机器首选" in H.ai_overwrite_hold("□", "懈", "wenyi", ref="懈")            # 只有整理本同字：不放
    assert "机器首选是「竭」" in H.ai_overwrite_hold("□", "渴", "wenyi", machine="竭", ref="渴")
    assert H.ai_overwrite_hold("□", "已", "wenyi") is None                                 # 混用字组（已巳）：文意高把握照放
    assert H.ai_overwrite_hold("□", "子", "wenyi") is None                                 # 不在通假表：不受影响
    assert H.ai_overwrite_hold("解", "解", "wenyi") is None                                # 没改字
    assert H.ai_overwrite_hold("□", "懈", "wenyi", nod={"variant": False}) is None         # 用户点头的逐格例外免
    assert "机器首选" in H.ai_overwrite_hold("□", "姜", "vision", machine="薑", ref="姜", basis_class="整理本同字")   # 看图通道同样要首选同字


def test_non_variant_pairs_prefers_cv_file_and_falls_back(tmp_path, monkeypatch):
    """清单与 cv 共用（cv v0.12.32 起有 config/dicts/non_variant_pairs.json）：有就读 cv 的；cv 版本钉在 .31（没有这个文件）或文件空，退回本仓那份，不报错。"""
    import json
    from types import SimpleNamespace
    from guji_manager import _cv
    from guji_manager.near_pairs import non_variant_pairs
    (tmp_path / "config" / "dicts").mkdir(parents=True)
    monkeypatch.setattr(_cv.near_registry_mod, "REPO", str(tmp_path), raising=False)
    mine = non_variant_pairs()
    assert frozenset("解懈") in mine and frozenset("已巳") not in mine           # 没有 cv 文件：本仓那份
    f = tmp_path / "config" / "dicts" / "non_variant_pairs.json"
    f.write_text(json.dumps({"pairs": []}), encoding="utf-8")
    assert non_variant_pairs() == mine                                            # cv 文件是空的：退回本仓
    f.write_text(json.dumps({"pairs": [{"pair": "甲乙", "source": "x"}]}), encoding="utf-8")
    assert non_variant_pairs() == frozenset({frozenset("甲乙")})                  # cv 有就读 cv 的

def test_swap_holds_unaccepted_pair_clf_cells():
    """换包合并后：pair_clf 放行但用户没验收的包字不落，改回旧书文字；有人裁的格不动；旧格 □ 就留 □。"""
    from guji_manager.swap.booktext import hold_unaccepted_pair_clf
    cell = lambda a, c: {"a": a, "c": c}           # noqa: E731
    new = {"pages": [{"columns": [{"cells": [cell("1:1:1", "髙"), cell("1:1:2", "髙"), cell("1:1:3", "髙"), cell("1:1:4", "甲")]}]}]}
    old = {"pages": [{"columns": [{"cells": [cell("1:1:1", "高"), cell("1:1:2", "□"), cell("1:1:3", "高"), cell("1:1:4", "甲")]}]}]}
    rows = [{"new": f"1:1:{i}", "old": f"1:1:{i}"} for i in (1, 2, 3, 4)]
    sig = {a: {"pair_clf": True, "char": "髙"} for a in ("1:1:1", "1:1:2", "1:1:3")}
    out = hold_unaccepted_pair_clf(new, rows, old, {"1:1:3": "髙"}, sig)       # 1:1:3 有人裁：不动
    got = {x["a"]: x["c"] for x in new["pages"][0]["columns"][0]["cells"]}
    assert got == {"1:1:1": "高", "1:1:2": "□", "1:1:3": "髙", "1:1:4": "甲"}
    assert [a for a, _o, _c in out] == ["1:1:1", "1:1:2"]


def test_tongjia_unreadable_list_blocks_ai_changes(monkeypatch):
    """两份通假清单都读不到：AI 改书文已有的字一律不放（不能只凭文意放过未登记的通假对）；补 □ 与没改字不受影响。"""
    from guji_manager import near_pairs
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(near_pairs, "non_variant_pairs", lambda: frozenset())
    assert "清单读不到" in H.ai_overwrite_hold("甲", "乙", "wenyi", machine="乙")
    assert H.ai_overwrite_hold("□", "乙", "wenyi") is None
    assert H.ai_overwrite_hold("乙", "乙", "wenyi") is None


def test_cv_hold_pair_queried_and_old_cv_tolerated(monkeypatch):
    # 注：末尾「五对在现有 are_variants 下也拦」的断言用自造的异体数据，不依赖本机 cv 的异体表版本
    """cv v0.12.32 的 is_variant_hold_pair（五对 near 白名单）：有就问，旧版 cv 没有就不报错；这五对在现有 are_variants 下也拦。"""
    import sys, types
    monkeypatch.undo(); _waive.test_off(monkeypatch, "GUJI_AI_HOLD_GUARD")
    assert H.cv_hold_pair("主", "王") in (True, False)                # 本机 cv 有无该函数都不报错
    from guji_manager import _cv
    monkeypatch.setitem(_cv.__dict__, "is_variant_hold_pair", lambda a, b: {a, b} == {"賓", "賔"})
    assert H.cv_hold_pair("賓", "賔") and not H.cv_hold_pair("甲", "乙")
    monkeypatch.delitem(_cv.__dict__, "is_variant_hold_pair")
    monkeypatch.setitem(_cv._FALLBACK, "is_variant_hold_pair", ("steps.no_such_mod", "x"))   # 旧版：取不到
    assert H.cv_hold_pair("賓", "賔") is False
    # 自造异体数据（不依赖本机 cv 的异体表版本）：把这五对放进 are_variants 的替身，registered_variant 都拦
    from guji_manager import _cv
    five = {frozenset(p) for p in ("賓賔", "宫宮", "塡填", "宼寇", "候𠉀")}
    monkeypatch.setattr(_cv, "are_variants", lambda a, b: frozenset((a, b)) in five, raising=False)
    monkeypatch.setattr("guji_manager.near_pairs.registry_variant_pairs", lambda *a, **k: frozenset())
    monkeypatch.setattr("guji_manager.near_pairs.non_variant_pairs", lambda: frozenset({frozenset("解懈")}))
    monkeypatch.setattr("guji_manager.cand_gate.keep_existing_exempt", lambda *a, **k: False)
    for a, b in ("賓賔", "宫宮", "塡填", "宼寇", "候𠉀"):
        assert H.registered_variant(a, b), (a, b)



def test_basis_class_six_kinds_and_pack_verification():
    """CV0 12-24 22:50Z：有没有依据只看 payload.basis_class（六类）；整理本同字／机器首选同字由闸对包再核，只认同一个字；用户定口径附出处；前五类不放同义异体。"""
    assert H.BASIS_CLASSES == ("文意", "全书固定写法", "整理本同字", "机器首选同字", "机器测量", "用户定口径")
    f = H.vision_only_unbacked
    assert f("vision", "乙", None, basis_class="文意") is False and f("vision", "乙", None, basis_class="全书固定写法") is False
    assert f("vision", "乙", None, basis_class="机器测量") is False
    assert f("vision", "乙", "乙", basis_class="整理本同字") is False and f("vision", "乙", "丙", basis_class="整理本同字") is True     # 对包核：包里读到的不是这个字不认
    assert f("vision", "乙", None, basis_class="整理本同字") is True                                                                  # 包里读不到不认
    assert f("vision", "乙", None, machine="乙", basis_class="机器首选同字") is False and f("vision", "乙", None, machine="丙", basis_class="机器首选同字") is True
    assert f("vision", "乙", "乙") is True and f("vision", "乙", None, machine="乙") is True                                          # 没有 basis_class：ref／首选再一致也不算
    assert f("vision", "乙", None, basis_class="用户定口径") is True                                                                  # 没附出处
    assert f("vision", "乙", None, basis_class="用户定口径", basis_note="cmsg_abc 用户原话") is False
    assert f("vision", "乙", None, basis_class="随便写") is True
    assert f("vision", "乙", "乙", same=lambda a, b: True, basis_class="整理本同字") is False
    assert f("vision", "乙", "丙", same=lambda a, b: True, basis_class="整理本同字") is True        # 登记同义不算同字，只认同一个字
    # 同义异体：前五类不放；用户定口径附出处放；机器测量只有过了 pair_clf 名单的才放（名单现为空）
    for bc in ("文意", "整理本同字", "机器首选同字", "全书固定写法"):
        assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "vision", ref="摇", machine="摇", basis_class=bc)
    assert H.ai_overwrite_hold("搖", "摇", "vision", basis_class="用户定口径", basis_note="cmsg_abc 用户原话") is None
    assert "同义异体" in H.ai_overwrite_hold("搖", "摇", "vision", basis_class="机器测量")


def test_supplement_batch_suffix_keeps_registration(tmp_path, monkeypatch):
    """GM4 basis-supplement 补写事件的批名＝老批名~basis：已复核批登记、暂不落名单按老批名认，登记过的批不会因补写变成没登记。"""
    f = tmp_path / "rev.tsv"
    f.write_text("WS\tb-1\t复核人\t\t\t书线\t位置\n", encoding="utf-8")
    monkeypatch.setattr(H, "_REV", f)
    assert H.is_reviewed("WS", "b-1") and H.is_reviewed("WS", "b-1~basis") and not H.is_reviewed("WS", "b-2~basis")
    assert H.base_batch("x~basis") == "x" and H.base_batch("x") == "x" and H.base_batch(None) is None
    monkeypatch.setattr(H, "hold_rules", lambda: [("WS", "hold-*", "暂不落")])
    assert H.held("WS", "hold-1~basis") and H.held("WS", "other~basis") is None


def test_measure_for_variant_reads_only_the_cv3_passlist(monkeypatch, tmp_path):
    """机器测量用于同义异体：只认 CV3 过关清单（pair_clf_gate 读的那一份），读不到／该书该对没过关＝不放；不另读别的名单。"""
    from guji_manager import pair_clf_gate as G
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    monkeypatch.setattr(H, "registered_variant", lambda a, b: True)
    assert H.pair_clf_listed("W", "高", "髙") is False                              # 清单读不到
    assert "同义异体" in H.ai_overwrite_hold("高", "髙", "x", basis_class="机器测量", book="W")
    monkeypatch.setattr(G, "_read_passlist", lambda path=None: ("fp", {("W", frozenset("髙高")): 60}))
    monkeypatch.setattr(G, "_stopped", lambda b, p: False)
    assert H.pair_clf_listed("W", "高", "髙") and not H.pair_clf_listed("X", "高", "髙")
    assert H.ai_overwrite_hold("高", "髙", "x", basis_class="机器测量", book="W") is None
    assert H.ai_overwrite_hold("高", "髙", "x", basis_class="机器测量", book="X")
    monkeypatch.setattr(G, "_stopped", lambda b, p: True)                          # 被停放
    assert H.ai_overwrite_hold("高", "髙", "x", basis_class="机器测量", book="W")


def test_measure_class_only_keeps_landed_cells_new_release_blocked(monkeypatch):
    """CV0 12-24：户/戸 33 格按「机器测量」补依据，只认已落字（现字已是 AI 字）；新放要过关清单，名单空＝放不了。"""
    from guji_manager import ai_hold as H
    monkeypatch.setattr(H, "pair_clf_listed", lambda book, a, b: False)
    assert H.ai_overwrite_hold("戸", "戸", "vision", book="全唐文", basis_class="机器测量") is None      # 已落字：不退
    assert H.ai_overwrite_hold("户", "戸", "vision", book="全唐文", basis_class="机器测量")              # 新放：挂待审
    monkeypatch.setattr(H, "pair_clf_listed", lambda book, a, b: True)
    assert "只认已落字" not in (H.ai_overwrite_hold("户", "戸", "vision", book="全唐文", basis_class="机器测量") or "")


def test_landed_only_event_does_not_close_cards():
    """landed_only 补记事件不拿来关卡；落字闸侧由 GM3 的「机器测量只认已落字」拦（现字≠AI 字且这对没过清单）。"""
    from guji_manager.review.settle_sync import _vision_only_event
    rest = ["户", None, '{"landed_only": true, "basis_class": "机器测量"}'] + [None] * 9
    assert _vision_only_event(rest) is True
    assert "已落字" in H.ai_overwrite_hold("戸", "户", "x", basis_class="机器测量", book="W")
    assert "landed_only" in H.ai_overwrite_hold("□", "户", "x", basis_class="机器测量", book="W", landed_only=True)   # 补 □ 也不行
    assert H.ai_overwrite_hold("户", "户", "x", basis_class="机器测量", book="W", landed_only=True) is None


def test_book_layer_mixed_group_only_for_that_book(monkeypatch):
    """书级混用字组（cv wenyi.json layer=book，如殿本士土）只对登记的书生效；别的书、没传书都不变（0.8.143）。"""
    from guji_manager import cand_gate as CG
    monkeypatch.setattr(CG, "_MIXED_GROUPS", [("p:己已巳", frozenset("己已巳"))])
    monkeypatch.setattr(CG, "_MIXED_OVERRIDES", [])
    monkeypatch.setattr(CG, "_BOOK_MIXED", [("殿本", frozenset("士土"))])
    assert CG.keep_existing_exempt("土", "士", book="96mid1ogzk")      # 殿本 ws id → 书名「殿本」
    assert CG.keep_existing_exempt("土", "士", book="殿本")
    assert not CG.keep_existing_exempt("土", "士", book="988g3f0wsu")  # 史記：不变
    assert not CG.keep_existing_exempt("土", "士")                     # 没传书：不变
    assert CG.keep_existing_exempt("己", "已", book="988g3f0wsu")      # 全局组照旧


def test_mixed_group_never_counts_as_tongjia_even_if_listed(tmp_path, monkeypatch):
    """己已巳等混用字组按文意放行：即使共用清单里误带了，也不当通假／异义（闸与补依据命令都不误伤）。"""
    import json
    from guji_manager import _cv, basis_supplement as B
    from guji_manager.near_pairs import non_variant_pairs
    (tmp_path / "config" / "dicts").mkdir(parents=True)
    (tmp_path / "config" / "dicts" / "non_variant_pairs.json").write_text(json.dumps({"pairs": [{"pair": "已巳"}, {"pair": "解懈"}]}), encoding="utf-8")
    monkeypatch.setattr(_cv.near_registry_mod, "REPO", str(tmp_path), raising=False)
    got = non_variant_pairs()
    assert frozenset("解懈") in got and frozenset("已巳") not in got
    assert "已" not in B._tongjia_chars() and not B._tongjia_pair("已", "巳")
    monkeypatch.delenv("GUJI_AI_OVERWRITE", raising=False)
    assert H.ai_overwrite_hold("□", "已", "wenyi") is None                 # 补 □：不要机器首选
    assert H.ai_overwrite_hold("己", "已", "wenyi", basis_class="文意") is None   # 混用字组按文意可改


def test_fill_placeholder_variant_pair_needs_more_than_wenyi():
    """补 □ 也守「异体照字形」（CV0 12-25）：AI 字与整理本字／机器首选是登记同义异体对时，文意不算依据；整理本同字（非异体）照放。"""
    q = "「搖手擺動不止」"
    why = H.ai_overwrite_hold("□", "搖", "wenyi", ref="摇", basis_class="文意", basis_note=q)
    assert why and "同义异体" in why
    assert H.ai_overwrite_hold("", "搖", "wenyi", machine="摇", basis_class="文意", basis_note=q)
    assert H.ai_overwrite_hold("□", "搖", "wenyi", ref="搖", basis_class="文意", basis_note=q) is None
    assert H.ai_overwrite_hold("□", "子", "wenyi", ref="丑", basis_class="文意", basis_note="「子丑寅卯辰」") is None


def test_non_variant_pairs_four_pairs_open_only_these(monkeypatch):
    """0.8.169（GM3 b8edc4b5＋91f613df）：揚楊、熊能、侯候、嘗當 四对进通假／异义表：整理本／机器首选／候选路不再当同义异体拦，交 tongjia_hold 看机器首选；
    候/𠋫、侯/𠋫 不在表里，仍按同义异体拦；书文现字路（include_tongjia=True）仍拦。"""
    monkeypatch.setattr(H, "registered_variant", _REAL_REGISTERED_VARIANT)
    from guji_manager.near_pairs import non_variant_pairs
    nv = non_variant_pairs()
    for p in ("揚楊", "熊能"):          # 侯候、嘗當 12-25 摘出（CV0 1326）
        assert frozenset(p) in nv
        a, b = p
        assert not H.registered_variant(a, b, include_tongjia=False)     # 整理本／首选／候选路放开（再看机器首选）
        assert H.tongjia_hold(a, b) and H.tongjia_hold(a, None) and H.tongjia_hold(a, a) is None   # 首选≠该字或读不到仍不放；首选同字才放
    for p in ("候𠋫", "侯𠋫", "侯候", "嘗當"):
        assert frozenset(p) not in nv
        assert H.registered_variant(p[0], p[1], include_tongjia=False)   # 异体对仍拦（汉书 49:86:4:20、49:86:6:10b 一类）


def test_registered_mixed_group_still_passes_vision_channel(monkeypatch):
    """用户明确：wenyi.json 的 mixed 混用字组（己已巳等）除外，看图类通道缺省收紧后仍可改现字；组外的字对被拦。"""
    from guji_manager import cand_gate as G
    monkeypatch.setattr(G, "_MIXED_GROUPS", [frozenset("己已巳")])
    monkeypatch.setattr(G, "_MIXED_OVERRIDES", [])
    monkeypatch.setattr(G, "_BOOK_MIXED", [])
    for b in ("vision", "carved_form"):
        assert H.ai_overwrite_hold("己", "已", b, ref="已", basis_class="整理本同字", book="zzz", cell=("1", "2")) is None
        assert H.ai_overwrite_hold("木", "本", b, ref="本", basis_class="整理本同字", book="zzz", cell=("1", "2"))


def test_held_cells_are_listed_not_dropped():
    """被拦的格（改书文现字）必须进 ai_keep（留现字挂待审），计划各类格数之和＝要落的格数，不能静默丢（GM2 12-27 条件）。"""
    from guji_manager import collect as C
    char = {"pages": [{"columns": [{"cells": [{"a": f"1:1:{i}", "c": c} for i, c in enumerate(["天", "甲", "□", "木"], 1)]}]}]}
    want = {"1:1:1": ("夭", "AI看图/x"), "1:1:2": ("甲", "AI看图/x"), "1:1:3": ("乙", "AI看图/x"), "1:1:4": ("本", "AI看图/x")}
    plan = C.plan_edits(char, want, None, None, book="zzz")
    assert {x[0] for x in plan["ai_keep"]} >= {"1:1:1", "1:1:4"}               # 现字≠AI 字：留现字，列在待审单里
    assert sum(len(v) for v in plan.values()) == len(want)                     # 账平：一格不丢


def test_fill_blank_variant_in_candidates_not_released_by_machine_same_or_measure():
    """补 □ 时，同义异体对藏在候选（cand）里、不是整理本字／机器首选，也不能凭「机器首选同字」「机器测量」放行（GM3 12-28，清理线报的缺口）。"""
    # 候选里有登记异体「搖」，AI 字「摇」，机器首选＝摇：机器首选同字不放
    assert "同义异体" in H.ai_overwrite_hold("□", "摇", "carved_form", machine="摇", basis_class="机器首选同字", cand="摇搖")
    assert "候选" in H.ai_overwrite_hold("□", "摇", "carved_form", machine="摇", basis_class="机器首选同字", cand="摇搖")
    assert "同义异体" in H.ai_overwrite_hold("□", "摇", "wenyi", basis_class="机器测量", cand="摇搖")
    # 候选里没有异体对：照旧
    assert "同义异体" not in (H.ai_overwrite_hold("□", "摇", "wenyi", machine="摇", basis_class="机器首选同字", cand="摇子") or "")
    # 用户定口径（附出处）仍可放同义异体
    assert H.ai_overwrite_hold("□", "摇", "wenyi", basis_class="用户定口径", basis_note="用户 12-24 cmsg_ab12", cand="摇搖") is None


def test_fill_blank_candidate_variant_only_when_competitive():
    """候选里的异体对只在「有竞争」时才拦（GM2 12-28 回放：前 4 全算过拦 12–13%）：无分数→只看排前 2 位；有分数→分数在决定字 0.01 以内。"""
    kw = dict(machine="摇", basis_class="机器首选同字")
    assert "同义异体" in H.ai_overwrite_hold("□", "摇", "carved_form", cand="摇搖子", **kw)          # 排第 2
    assert "同义异体" not in (H.ai_overwrite_hold("□", "摇", "carved_form", cand="摇子丑搖", **kw) or "")   # 排第 4：不算
    sc = {"摇": 0.97, "搖": 0.80, "子": 0.5}
    assert "同义异体" not in (H.ai_overwrite_hold("□", "摇", "carved_form", cand="摇子搖", cand_scores=sc, **kw) or "")   # 分差 0.17
    sc["搖"] = 0.965
    assert "同义异体" in H.ai_overwrite_hold("□", "摇", "carved_form", cand="摇子搖", cand_scores=sc, **kw)
