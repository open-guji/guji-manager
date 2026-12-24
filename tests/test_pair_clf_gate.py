"""异体分类器放行通道 pair_clf：没验收一律当待审、不进字形库、不算已放行（CV4 12-24 cv 988b3b65）。"""
from guji_manager import machine_audit as ma
from guji_manager import pair_clf_gate as G
from guji_manager.ops import lib_backfill as LB
from guji_manager.ops import lib_text_check as LT
from guji_manager.ops import pack_vs_booktext as PB
from guji_manager.review import reasons as R

PCA = {"clf": "x", "pair": "髙高", "tier": 3, "p": 0.99, "char": "高"}


def _rec(**kw):
    return {"char": "高", "admit": True, "channel": "pair_clf", "provenance": "match", "evidence": {"pair_clf_admit": PCA}, **kw}


def test_is_pair_clf_by_channel_or_evidence():
    assert G.is_pair_clf({"channel": "pair_clf"})
    assert G.is_pair_clf({"channel": "match_ref", "evidence": {"pair_clf_admit": PCA}})
    assert not G.is_pair_clf({"channel": "match_ref", "evidence": {}})
    assert not G.is_pair_clf(None)


def test_unaccepted_by_default_and_accepted_only_for_listed_book_pair(monkeypatch):
    assert G.unaccepted(_rec(), "988g89tszv")            # 名单空＝没验收
    assert not G.unaccepted({"channel": "match_ref"}, "988g89tszv")
    monkeypatch.setattr(G, "_accepted", lambda: {"988g89tszv": frozenset({"髙高"})})
    assert not G.unaccepted(_rec(), "988g89tszv")
    assert G.unaccepted(_rec(), "other")                 # 别的书不算
    assert G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "pair": "德徳"}}), "988g89tszv")   # 别的对不算
    assert G.unaccepted(_rec(), None)                    # 不知道是哪本书＝没验收


def test_conflict_code_counts_as_variant_reason():
    assert G.PAIR_CLF_CONFLICT_CODE in R._VARIANT


def test_lib_backfill_never_selects_pair_clf_even_if_channel_listed():
    cells = {"1:1:1:1": {"char": "高", "channel": "pair_clf", "provenance": "match", "evidence": {"pair_clf_admit": PCA}}}
    assert LB.released_by_pair_form(cells["1:1:1:1"])
    assert LB.released_by_pair_form({"channel": "match_ref", "evidence": {"pair_form": {"from": "髙", "to": "高"}}})


def test_machine_audit_lists_pair_clf_as_its_own_tier():
    sig = {"1:1:1": {"ref": "高", "char": "高", "channel": "pair_clf", "prov": "match", "pair_clf": True}}
    r = ma.audit_cells("v", {"1:1:1": "髙"}, {"1:1:1": "高"}, sig, None)
    assert [x["tier"] for x in r["rows"]] == ["E"]       # 本来「新字＝整理本」不列；分类器放行未验收要列出来


def test_pack_vs_booktext_skips_unaccepted_pair_clf():
    cols = [{"col": 1, "chars": [{"id": "1:1:1", "char": "高", "admit": True},
                                 _rec(id="1:1:2")]}]
    r = PB.page_report(cols, {"1:1:1": 1, "1:1:2": 2}, {1: "高"}, 1)
    assert r["n"] == 1 and r["A_miss"] == 0               # 分类器那格不当已放行，书文没有也不算漏


def test_lib_text_check_marks_unaccepted_pair_clf_pending():
    lib = {"1:1:1": {"label": "髙", "provenance": "machine", "at": "", "via": ""}}
    rows = LT.classify(lib, {"1:1:1": _rec()})
    assert rows[0]["cat"] == "pending"
