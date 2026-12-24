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


import json


def _row(pair="髙高", book="B1", n=300, k=0, clf="x", **kw):
    return {"clf": clf, "pair": pair, "book": book, "n_exam": n, "n_err": k, "upper95": 0.0099, "exam_list": "exam/a.tsv",
            "exam_sha256": "ab", "basis": "KX 转述", "passed": n >= 30 and k == 0, **kw}


def _pl(tmp_path, rows, clf="x"):
    p = tmp_path / "pair_clf_pass.json"
    p.write_text(json.dumps({"clf": clf, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    return str(p)


def test_unaccepted_without_passlist(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", str(tmp_path / "none.json"))        # 读不到
    assert G.unaccepted(_rec(), "988g89tszv")
    assert not G.unaccepted({"channel": "match_ref"}, "988g89tszv")


def test_passlist_accepts_only_listed_book_pair_and_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row()]))
    assert not G.unaccepted(_rec(), "B1")
    assert G.unaccepted(_rec(), "B2")                    # 别的书
    assert G.unaccepted(_rec(), None)
    assert G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "pair": "德徳"}}), "B1")     # 别的对
    assert G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "clf": "y"}}), "B1")         # 权重换了旧验收作废


def test_passlist_rejects_thin_wrong_missing_fields_and_row_fingerprint(tmp_path, monkeypatch):
    for rows in ([_row(n=29)], [_row(k=1)], [_row(n=100)],                    # 不足 30／有错／合并 N=100 上界>1%
                 [_row(exam_sha256="")], [_row(basis="")], [_row(exam_list="")],   # 缺项不收
                 [_row(clf="")]):
        monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, rows))
        assert G.unaccepted(_rec(), "B1"), rows
    p = tmp_path / "bad.json"
    p.write_text("not json", encoding="utf-8")
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", str(p))
    assert G.unaccepted(_rec(), "B1")
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(extra="1")]))                 # 多键不报错
    assert not G.unaccepted(_rec(), "B1")
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(passed=False)]))              # 清单写没过但数字够：以自己重算为准
    assert not G.unaccepted(_rec(), "B1")


def test_pair_is_unordered(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(pair="高髙")]))
    assert not G.unaccepted(_rec(), "B1")                 # 清单写「高髙」，记录写「髙高」


def test_unreadable_passlist_logs_reason(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", str(tmp_path / "none.json"))
    with caplog.at_level("WARNING"):
        assert G.unaccepted(_rec(), "B1")
    assert "读不到" in caplog.text


def test_merged_upper_across_pairs(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(n=150), _row(pair="吕呂", n=150)]))   # 合并 N=300
    assert not G.unaccepted(_rec(), "B1")


def test_stopped_pair_is_not_accepted(tmp_path, monkeypatch):
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row()]))
    st = tmp_path / "stopped.json"
    st.write_text('{"B1": ["髙高"]}', encoding="utf-8")
    monkeypatch.setenv("GUJI_PAIR_CLF_STOPPED", str(st))
    assert G.unaccepted(_rec(), "B1")                    # 停用名单只能减


def test_default_off_without_cv_passlist(monkeypatch):
    monkeypatch.delenv("GUJI_PAIR_CLF_PASSLIST", raising=False)
    assert G.unaccepted(_rec(), "B1")                    # 缺省关（cv 仓里没有过关清单也不放）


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


def test_data_dir_and_cv_repo_must_agree(tmp_path, monkeypatch):
    import guji_manager._cv as C
    import guji_manager.book_pairs as BP
    d, c = tmp_path / "data", tmp_path / "cv"
    for x in (d, c):
        (x / "config/groups").mkdir(parents=True)
    monkeypatch.delenv("GUJI_PAIR_CLF_PASSLIST", raising=False)
    monkeypatch.setattr(BP, "config_dir", lambda: d)
    monkeypatch.setattr(C, "cv_repo", lambda: c)
    (tmp_path / "a").mkdir(); (tmp_path / "b").mkdir()
    old = _pl(tmp_path / "a", [_row(n=299)]); new = _pl(tmp_path / "b", [_row(n=300)])
    (d / G.PASS_REL).write_text(open(old,encoding="utf-8").read(), encoding="utf-8")
    assert not G.unaccepted(_rec(), "B1")                 # 只有数据目录一份：读它
    (c / G.PASS_REL).write_text(open(new,encoding="utf-8").read(), encoding="utf-8")
    assert G.unaccepted(_rec(), "B1")                     # 两份不一致：一律不放
    (d / G.PASS_REL).write_text(open(new,encoding="utf-8").read(), encoding="utf-8")
    assert not G.unaccepted(_rec(), "B1")                 # 一致：放


def test_only_user_allowed_pairs(tmp_path, monkeypatch, caplog):
    for pair in ("髙高", "吕呂", "从從", "黃黄", "彙彚", "卽即", "増增"):
        monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(pair=pair)]))
        assert not G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "pair": pair}}), "B1"), pair
    for pair in ("徳德", "逺遠", "別别", "壯莊"):                     # 先不接的两对、清单里混进的名单外字对
        monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(pair=pair)]))
        with caplog.at_level("WARNING"):
            assert G.unaccepted(_rec(evidence={"pair_clf_admit": {**PCA, "pair": pair}}), "B1"), pair
    assert "不在用户准许的名单里" in caplog.text
    monkeypatch.setenv("GUJI_PAIR_CLF_PASSLIST", _pl(tmp_path, [_row(), _row(pair="別别")]))     # 名单外的行不放，名单内的不受影响
    assert not G.unaccepted(_rec(), "B1")
