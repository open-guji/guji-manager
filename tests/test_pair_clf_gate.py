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


HDR = "\t".join(G.PASSLIST_COLS)


def _pl(tmp_path, rows, hdr=HDR):
    p = tmp_path / "passlist.tsv"
    p.write_text(hdr + "\n" + "\n".join("\t".join(map(str, r)) for r in rows) + "\n", encoding="utf-8")
    return str(p)


def test_unaccepted_without_passlist(monkeypatch):
    monkeypatch.delenv("GUJI_PAIR_CLF_PASSLIST", raising=False)
    assert G.unaccepted(_rec(), "988g89tszv")            # 没有清单＝没验收
    assert not G.unaccepted({"channel": "match_ref"}, "988g89tszv")


def test_passlist_accepts_only_listed_book_pair_and_fingerprint(tmp_path, monkeypatch):
    f = _pl(tmp_path, [("x", "髙高", "B1", 300, 0, 0.0099, "exam/b1.tsv")])
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", f)
    assert not G.unaccepted(_rec(), "B1")
    assert G.unaccepted(_rec(), "B2")                    # 别的书
    assert G.unaccepted(_rec(), None)
    assert G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "pair": "德徳"}}), "B1")     # 别的对
    assert G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "clf": "y"}}), "B1")         # 权重换了旧验收作废


def test_passlist_rejects_thin_wrong_missing_cols_and_mixed_fingerprints(tmp_path, monkeypatch):
    for rows, hdr in [
        ([("x", "髙高", "B1", 29, 0, 0.1, "e")], HDR),                          # 考题不足 30
        ([("x", "髙高", "B1", 300, 1, 0.02, "e")], HDR),                        # 有错
        ([("x", "髙高", "B1", 100, 0, 0.03, "e")], HDR),                        # 合并上界 >1%（N=100）
        ([("x", "髙高", "B1", 300, 0, 0.01, "")], HDR),                         # 考题清单位置空
        ([("x", "髙高", "B1", 300, 0, 0.01, "e"), ("y", "德徳", "B1", 300, 0, 0.01, "e")], HDR),   # 指纹不止一个
        ([("x", "髙高", "B1", 300, 0)], "clf\tpair\tbook\tn_exam\tn_wrong"),    # 缺列
    ]:
        monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, rows, hdr))
        assert G.unaccepted(_rec(), "B1"), rows
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", str(tmp_path / "none.tsv"))              # 读不到
    assert G.unaccepted(_rec(), "B1")


def test_merged_upper_across_pairs(tmp_path, monkeypatch):
    f = _pl(tmp_path, [("x", "髙高", "B1", 150, 0, 0.02, "e"), ("x", "德徳", "B1", 150, 0, 0.02, "e")])   # 合并 N=300，上界≈0.0099
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", f)
    assert not G.unaccepted(_rec(), "B1")


def test_stopped_pair_is_not_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [("x", "髙高", "B1", 300, 0, 0.0099, "e")]))
    st = tmp_path / "stopped.json"
    st.write_text('{"B1": ["髙高"]}', encoding="utf-8")
    monkeypatch.setenv("GUJI_PAIR_CLF_STOPPED", str(st))
    assert G.unaccepted(_rec(), "B1")                    # 落过后用户点出不同字，该对在该书停放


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
