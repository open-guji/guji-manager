"""书性质表→规则表→行为（GM3 12-27，计划 P2）。回放口径：等价改写前后，放行与拦截的书名单 0 差异。"""
import json
from guji_manager import book_policy as P

HS, HHS, SGZ, MJ = "988g89tszv", "988g25ri0x", "988g44mdch", "99k3i35yww"
DB, QSG = "96mid1ogzk", "98y4ks162q"


def test_replay_matches_old_config_lists():
    # 下列集合是改写前 ref_coord_tier.json / auto_land_hold.json / land_stop.COVERED_BOOKS 的原值
    assert set(P.books_where("ref.release_only_same")) == {SGZ, HHS, HS}
    assert set(P.books_where("coord.relaxed")) == {HHS, HS}
    assert set(P.books_where("ref_diff.off_for_diff_meaning")) == {DB}
    assert set(P.books_where("land_stop.covered")) == {HS, HHS, SGZ, MJ}
    assert P.books_where("ai.overwrite_wenyi") == []
    # 换包暂停 12-27 起由账校准登记表（机制=auto_land_hold）给出，经 online_lists.auto_land_held 读，行为与迁移前一致
    from guji_manager import online_lists as OL
    assert OL.auto_land_held(HHS) == "后汉书：换包暂停" and OL.auto_land_held(HS) == "汉书：换包暂停" and OL.auto_land_held(SGZ) == "三国志：换包暂停"
    assert OL.auto_land_held(DB) is None
    assert P.behavior(QSG)["land.auto_hold"] == "全上古文：GUJI-862 不推 book-text、不上网站"
    assert P.behavior("zzz") == P.DEFAULTS            # 未登记＝全缺省＝最严
    assert P.names()["脉经"] == MJ and len(P.names()) >= 11


def test_lint_clean_on_shipped_tables():
    assert P.lint(today="2026-12-27")["error"] == []


def test_lint_flags_expired_missing_source_and_unknown_key():
    books = {"x": {"name": "甲", "traits": {"swap.state": {"value": "换包暂停", "source": "s", "date": "2026-01-01", "expires": "2026-02-01"},
                                          "ref.source": {"value": "v"}}}}
    rules = [{"id": "r", "when": {"swap.state": "换包暂停"}, "then": {"nope": True}, "source": "s", "since": "2026-01-01"}]
    errs = " ".join(P.lint(books, rules, today="2026-03-01")["error"])
    assert "已过期" in errs and "缺 source" in errs and "不在 DEFAULTS" in errs


def test_lint_flags_duplicate_rules_and_names():
    r = {"id": "a", "when": {"k": "v"}, "then": {"coord.relaxed": True}, "source": "s", "since": "d"}
    errs = " ".join(P.lint({"x": {"name": "甲"}, "y": {"name": "甲"}}, [r, dict(r, id="b")])["error"])
    assert "书名重复" in errs and "规则重复" in errs


def test_explain_by_name_and_unknown():
    e = P.explain("汉书")
    assert e["id"] == HS and e["why"]["coord.relaxed"] == ["R-coord-relax"]
    try:
        P.explain("没这本")
        assert False
    except KeyError:
        pass


def test_lint_unknown_key_and_exception_needs_expiry(monkeypatch):
    monkeypatch.setitem(P.KEY_CLASS, "tmp.state", "exception")
    tv = {"value": "v", "source": "s", "date": "2026-12-27"}
    books = {"x": {"name": "甲", "traits": {"glyph.db": dict(tv), "tmp.state": dict(tv)}}}
    errs = " ".join(P.lint(books, [], today="2026-12-27")["error"])
    assert "glyph.db 性质键没在 KEY_CLASS" in errs and "tmp.state 是例外类" in errs


def test_ref_gap_overturn_and_guard_exempt_migrated():
    from guji_manager import collect
    from guji_manager.review import reasons
    assert P.books_where("ref_gap.overturn_ok") == ["988g3f0wsu"]
    assert collect.ref_gap_overturn_hold_for("988g3f0wsu") is False and collect.ref_gap_overturn_hold_for("史記") is False
    assert collect.ref_gap_overturn_hold_for("995ejelvk0") is True and collect.ref_gap_overturn_hold_for(None) is True
    assert reasons.guard_exempt_groups("988g89tszv") == ()      # CV0 12-25 令：三史豁免全关


def _ow_book(verified):
    tr = {"ai.overwrite_wenyi": {"value": "允许", "source": "t", "date": "2026-12-27"}}
    if verified is not None:
        tr["ai.overwrite_verified"] = {"value": verified, "source": "t", "date": "2026-12-27", "measured_at": "2026-12-27"}
    books = {"b1": {"name": "试书", "traits": tr}}
    return books, P.load()[1]


def test_lint_overwrite_needs_100_cells_zero_errors():
    for bad in (None, {"n": 99, "errors": 0}, {"n": 200, "errors": 1}, {"n": "200", "errors": 0}):
        books, rules = _ow_book(bad)
        assert any("ai.overwrite_wenyi" in e and "核对" in e for e in P.lint(books, rules)["error"]), bad
    for ok in ({"n": 100, "errors": 0}, {"exception": "康熙：用户 12-25 00:55 PST（KX 转述）"}):
        books, rules = _ow_book(ok)
        assert not any("核对" in e for e in P.lint(books, rules)["error"]), ok


def test_overwrite_scope_only_registered_cells(monkeypatch, tmp_path):
    """缺省仅登记格：看图类通道改现字只认登记表 ai_overwrite_exempt 逐格；到期＝关闭；读不出＝没有例外。"""
    from guji_manager import ai_hold as A, account_registry as AR
    monkeypatch.setattr(P, "behavior", lambda b: dict(P.DEFAULTS, **{"ai.overwrite_exempt_only": b == "wsX"}))
    reg = {("12", "34", "乙", "甲"): {"x": 1}}
    monkeypatch.setattr(AR, "overwrite_exempt", lambda ws, **k: reg if ws == "wsX" else {})
    assert A._overwrite_scope_why("wsX", ("12", "34"), "甲", "乙") is None            # 登记过的格
    assert "不在 ai_overwrite_exempt" in A._overwrite_scope_why("wsX", ("12", "35"), "甲", "乙")
    assert A._overwrite_scope_why("wsY", ("12", "35"), "甲", "乙") is None            # 放开的书（开了 ai.overwrite_wenyi）：照旧
    def boom(ws, **k): raise AR.RegistryUnreadable("x")
    monkeypatch.setattr(AR, "overwrite_exempt", boom)
    assert A._overwrite_scope_why("wsX", ("12", "34"), "甲", "乙")                    # 读不出＝宁拦不放


def test_overwrite_exempt_reads_expiry(tmp_path):
    from guji_manager import account_registry as AR
    hdr = "\t".join(AR.HEADER)
    def row(exp):
        d = {k: "" for k in AR.HEADER}
        d.update({"书": "康熙", "ws": "wsX", "粒度": "机制", "键": "EX-900", "状态": "豁免", "机制": "ai_overwrite_exempt", "覆盖对象": "12:34:乙:甲", "到期": exp, "类型": "豁免"})
        return "\t".join(d[k] for k in AR.HEADER)
    f = tmp_path / "r.tsv"
    f.write_text(hdr + "\n" + row("2027-01-26") + "\n", encoding="utf-8")
    assert ("12", "34", "乙", "甲") in AR.overwrite_exempt("wsX", f, today="2026-12-28")
    assert AR.overwrite_exempt("wsX", f, today="2027-02-01") == {}
    assert AR.overwrite_exempt("wsOther", f, today="2026-12-28") == {}


def test_overwrite_default_is_exempt_only():
    assert P.DEFAULTS["ai.overwrite_exempt_only"] is True
    assert P.behavior("zzz")["ai.overwrite_exempt_only"] is True
    assert P.behavior(HS)["ai.overwrite_exempt_only"] is True


def test_seg_selfcheck_derived_from_traits_equals_old_dict():
    """P3 性质模型（12-28）：seg_defect.SELFCHECK_BOOKS 不再写书 id，由 set.group 推出；与迁移前逐书全等（13 本）。"""
    from guji_manager.review import seg_defect
    wy = dict(enabled=False, clip_edge_ink=0.2, frame=False, review_kinds=["clipped"])
    wu = dict(enabled=False, clip_edge_ink=0.0, frame=True, review_kinds=["clipped"])
    old = {"96mid1ogzk": wu, "988mhdsvsz": wu, "988g3f0wsu": wy}
    old.update({b: wy for b in ("988g89tszv", "988g25ri0x", "988g44mdch", "988g0zxp8q", "988g08gtg1",
                                "988g2xjmdl", "988g37ugas", "988g847j7k", "988g4wehor", "988g7bsxsc")})
    assert seg_defect.SELFCHECK_BOOKS == old
    assert seg_defect.book_opts("995ejelvk0") is None   # 没登记 set.group 的书仍是 None（调用方退回殿本口径）


def test_wide_window_skip_from_traits_equals_old_list():
    """P3 B1：col_leak 超宽窗整册不报的书由 layout.col_width_uneven 推出，与迁前 skip_books（汉书、史記）全等，其余书不跳。"""
    skip = {b for b in ("988g89tszv", "988g3f0wsu", "988g25ri0x", "988g44mdch", "99k3i35yww", "96mid1ogzk",
                        "995ejelvk0", "988mhdsvsz", "98y6h42f41", "98y4ks162q", "988g2xjmdl", "nobook")
            if P.behavior(b)["col_leak.wide_window_skip"]}
    assert skip == {"988g89tszv", "988g3f0wsu"}


def test_write_lock_keep_text_doctor_follow_policy():
    """GM3 12-28 迁移：写库锁表、换包保留书文、doctor 数据目录严格度都来自性质表，结果与迁移前写死的一致。"""
    from guji_manager import write_lock as WL
    from guji_manager.swap import booktext as B
    from guji_manager.swap import doctor as D
    assert sorted(WL.LOCKS) == ["96mid1ogzk", "995ejelvk0"]
    assert WL.LOCKS["96mid1ogzk"].endswith("domain/殿本/写库锁.md") and WL.LOCKS["995ejelvk0"].endswith("domain/全唐文/写库锁.md")
    assert "988g89tszv" not in WL.LOCKS
    assert B.swap_keep_text("01", "988mhdsvsz") and not B.swap_keep_text("01", "988g89tszv") and not B.swap_keep_text("01", None)
    assert D._datadir_strict("96mid1ogzk") and not D._datadir_strict("995ejelvk0") and not D._datadir_strict("988mhdsvsz")


def test_seg_hint_flags_follow_policy(monkeypatch):
    """seg_check 只当提示的旗来自书性质 seg.hint_flags（史記 BLOCK），workspace.yaml 写了仍优先；与迁移前写死表一致。"""
    from pathlib import Path
    from guji_manager import seg_check as S
    from guji_manager.review import seg_defect as sd
    monkeypatch.setattr(S, "book_config", lambda ws: {})
    for bid, want in (("988g3f0wsu", ("BLOCK",)), ("96mid1ogzk", ()), ("zzz", ())):
        monkeypatch.setattr(sd, "book_id_of", lambda ws, b=bid: b)
        assert S.book_hint_flags(Path("/x")) == want
    monkeypatch.setattr(S, "book_config", lambda ws: {"hint_flags": []})
    monkeypatch.setattr(sd, "book_id_of", lambda ws: "988g3f0wsu")
    assert S.book_hint_flags(Path("/x")) == ()


def test_wenyi_book_names_follow_policy(monkeypatch):
    """collect.WENYI_BOOK_NAMES 来自书性质 wenyi.registry_name，取值与迁移前写死的四本一致；性质表读不到用改写前的四本。"""
    from guji_manager import collect as C
    from guji_manager import book_policy as BP
    old = {"995ejelvk0": "全唐文", "988g3f0wsu": "史記", "99k3i35yww": "脉经", "96mid1ogzk": "殿本"}
    assert dict(C.WENYI_BOOK_NAMES.items()) == old and set(C.WENYI_BOOK_NAMES.values()) == set(old.values())
    assert C.WENYI_BOOK_NAMES.get("988g89tszv") is None and C._wenyi_scope("995ejelvk0", None)[0] == "全唐文"
    monkeypatch.setattr(BP, "_books_rules", lambda: (_ for _ in ()).throw(OSError("坏了")))
    assert dict(C.WENYI_BOOK_NAMES.items()) == old


def test_write_lock_guard_closed_when_policy_unreadable(monkeypatch, tmp_path):
    """书性质表读不到：写库锁检查从严——拦下（退出码 1），不能比迁移前写死表更松（总管 12-28）；带 lock_waive 才放行。"""
    import pytest
    from guji_manager import cli_db, book_policy as BP, waive as W
    monkeypatch.setattr("guji_manager._cv.workspace_id", lambda d: "96mid1ogzk")
    monkeypatch.setattr(BP, "_books_rules", lambda: (_ for _ in ()).throw(OSError("坏了")))
    with pytest.raises(SystemExit) as e:
        cli_db._write_lock_guard(tmp_path, "push", False)
    assert e.value.code == 1
    cli_db._write_lock_guard(tmp_path, "push", True)               # dry-run 不查
    cli_db._write_lock_guard(tmp_path, "pull", False)              # 只读动作不查
    monkeypatch.setattr(W, "reason", lambda k: "测试放行" if k == "lock_waive" else None)
    monkeypatch.setattr(cli_db, "_log_lock_waive", lambda *a, **k: None)
    cli_db._write_lock_guard(tmp_path, "push", False)               # 明示放行才过


def test_write_window_retired():
    """固定分钟写库窗口（write_window.py）12-28 删除：模块没了，GUJI_WRITE_WINDOW／_LOG 进已退役变量名单，--force-window 报错。"""
    from pathlib import Path
    import guji_manager
    from guji_manager import retired_env as R
    assert not (Path(guji_manager.__file__).parent / "write_window.py").exists()      # 看本仓这份包里的文件，不靠 import（别人环境里可能另装着老包，如 /opt 种子）
    assert R.scan({"GUJI_WRITE_WINDOW": "1"}) == ["GUJI_WRITE_WINDOW"] and R.scan({"GUJI_WRITE_WINDOW_LOG": "x"}) == ["GUJI_WRITE_WINDOW_LOG"]


def test_lib_fold_chars_from_traits_equals_old_constant():
    """P3：lib_backfill 书层归一字对跳过名单由 char.fold_skip 推出，与迁前 BOOK_FOLD_CHARS 一致（全唐文 巿市、殿本 刋刊），其余书为空。"""
    got = {b: P.behavior(b)["lib_backfill.fold_chars"] for b in ("995ejelvk0", "96mid1ogzk", "99k3i35yww", "988g89tszv", "988g3f0wsu", "988mhdsvsz", "nobook")}
    assert got == {"995ejelvk0": "巿市", "96mid1ogzk": "刋刊", "99k3i35yww": "", "988g89tszv": "", "988g3f0wsu": "", "988mhdsvsz": "", "nobook": ""}


def test_single_form_needs_ref_and_top_both_same():
    """「本书只有一种写法」只管整理本字与库首位都是它的格；库首位是另一写法、书没登记、字不在名单里都不算。"""
    P.reload()
    assert P.single_form_ok("988g89tszv", "能", "能", "能") and P.single_form_ok("988g14m9dw", "並", "並", "並")
    assert not P.single_form_ok("988g89tszv", "能", "能", "䏻") and not P.single_form_ok("988g89tszv", "能", None, "能")
    assert not P.single_form_ok("988g25ri0x", "能", "能", "能") and not P.single_form_ok("988g89tszv", "", "", "")
    for ws, chars in (("988g89tszv", "卿狀冒暴僭"), ("988g14m9dw", "卿暴鑒")):          # 用户看出不止一种写法的字不许进名单
        assert not set(chars) & set(P.behavior(ws)["near.single_form"])
