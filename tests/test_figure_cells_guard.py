"""0.8.206：读排除名单时护住真字（用户 12-28，认不出不改字）。真实 12 格的形状见 ai-team 书文真字却在排除名单-1228.tsv。"""
import json
from types import SimpleNamespace as NS

from guji_manager.feedback import figures as F


def _row(unk=None, alt=None):
    ev = []
    if unk:
        ev.append(f"unk={unk}")
    if alt:
        ev.append(f"alt={alt}")
    return {"reason": "figure", "evidence": ev}


def _ev(key, v, ts, **p):
    return NS(kind="confirm", payload={"v": v, **p}, target=NS(key=key), ts=ts, id=f"e{ts}", level="human", actor="user", seq=1)


def _patch(monkeypatch, rows, evs):
    import guji_manager._cv as cv
    monkeypatch.setattr(cv, "load_exclusions", lambda path: rows, raising=False)
    monkeypatch.setattr(cv, "default_path", lambda: "x", raising=False)
    monkeypatch.setattr(cv, "iter_events_readonly", lambda log: evs, raising=False)
    monkeypatch.setattr(cv, "EventLog", lambda: None, raising=False)
    monkeypatch.setattr(cv, "replay_key", lambda e: e.ts, raising=False)
    monkeypatch.setattr("guji_manager.feedback.levels.counts_as_pin", lambda e: True)


def test_unrec_cell_with_real_text_char_is_skipped_and_reported(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    sk = []
    out = F.figure_cells("022", text_char_of=lambda k, u=None: "䴬", skipped=sk)
    assert out == {} and sk == ["022:146:5:12"]


def test_unrec_cell_with_placeholder_text_still_unk(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    out = F.figure_cells("022", text_char_of=lambda k, u=None: "□")
    assert isinstance(out["022:146:5:12"], F.UnkDesc)                  # 书文本来是 □：照旧标 unk


def test_real_nonchar_figure_kept_when_text_has_char_unless_own_and_pack_agrees(monkeypatch):
    """MJ 12-28 脉经 1:18:9:20a「頭」：非本人会员答非字、对图是字：书文有字时只有本人票且新包也判非字才照非字走，否则留字、报数。"""
    k = "001:18:9:20a"
    mk = lambda by: NS(kind="confirm", payload={"v": "figure", "by": by, "channel": "web_vote"}, target=NS(key=k, anchor={"u": 2505}), ts="2026-12-20", id="e", level="human", actor="user", seq=1)
    _patch(monkeypatch, {k: _row(alt="图形符号")}, [mk("member:NOTME")])
    kept = []
    assert F.figure_cells("001", text_char_of=lambda key, u=None: "頭", nonchar_confirmed=lambda key: True, kept_for_review=kept) == {} and kept == [k]
    own = []
    _patch(monkeypatch, {k: _row(alt="图形符号")}, [mk("sheldon")])
    assert F.figure_cells("001", text_char_of=lambda key, u=None: "頭", nonchar_confirmed=lambda key: False, kept_for_review=own) == {} and own == [k]   # 本人但新包不判非字：留字
    ok = []
    out = F.figure_cells("001", text_char_of=lambda key, u=None: "頭", nonchar_confirmed=lambda key: True, kept_for_review=ok)
    assert k in out and ok == []                                         # 本人票＋新包也判非字：照非字走


def test_real_nonchar_figure_with_placeholder_text_still_written(monkeypatch):
    _patch(monkeypatch, {"022:1:1:1": _row(alt="图形符号")}, [])
    out = F.figure_cells("022", text_char_of=lambda k, u=None: "□")
    assert out == {"022:1:1:1": "图形符号"}


def test_unreadable_text_char_keeps_pack_char_and_is_listed(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    def boom(k, u=None): raise OSError("x")
    un = []
    out = F.figure_cells("022", text_char_of=boom, unreadable=un)
    assert out == {} and un == ["022:146:5:12"]       # 宁停不改：读不出书文现字，保留包里原字、单列，不导成 □/unk


def test_later_human_char_overrides_old_exclusion_row(monkeypatch):
    k = "035:143:1:14"
    _patch(monkeypatch, {k: _row()}, [_ev(k, "figure", "2026-12-05"), _ev(k, "confirm", "2026-12-20", shape="隸")])
    sk = []
    assert F.figure_cells("035", skipped=sk) == {} and sk == [k]


def test_figure_after_char_still_excluded(monkeypatch):
    k = "035:143:1:14"
    _patch(monkeypatch, {k: _row()}, [_ev(k, "confirm", "2026-12-01", shape="隸"), _ev(k, "figure", "2026-12-20")])
    assert k in F.figure_cells("035")


def test_renumbered_book_looks_up_text_by_u_not_old_address(monkeypatch):
    """换过包的册：名单里的格号是进名单当时的，书文现格按事件锚上的 u 找，不拿旧格号对现包（GM4 12-28）。"""
    k = "022:146:5:12"
    ev = NS(kind="confirm", payload={"v": "figure", "unk": "无法识别"}, target=NS(key=k, anchor={"u": 24985}), ts="2026-12-23", id="e", level="human", actor="user", seq=1)
    _patch(monkeypatch, {k: _row(unk="无法识别")}, [ev])
    by_u = {24985: "䴬"}
    old_addr_char = {"146:5:12": "别的字"}          # 换包后旧格号指向邻格
    out = F.figure_cells("022", text_char_of=lambda key, u=None: by_u.get(u) if u is not None else old_addr_char.get(key.split(":", 1)[1]))
    assert out == {}                                  # 按 u 找到 䴬（真字）→ 留字
    un = []
    out2 = F.figure_cells("022", text_char_of=lambda key, u=None: {}.get(u), unreadable=un)
    assert out2 == {} and un == [k]                   # 按 u 找不到书文现格：宁停不改，单列


def test_no_existing_text_first_export_keeps_unk(monkeypatch):
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])
    out = F.figure_cells("022", text_char_of=lambda k, u=None: "")      # 书文确认没有（首次出册）
    assert isinstance(out["022:146:5:12"], F.UnkDesc)


def test_user_written_unk_description_is_exported_not_protected(monkeypatch):
    """GM4 12-28：用户写了部件描述（左王右旦）是本人明确作答，最新人裁照导，不护书文代用字，列给书线看；默认「无法识别」才护。"""
    k = "007:77:9:15"
    ev = NS(kind="confirm", payload={"v": "figure", "unk": "左王右旦"}, target=NS(key=k, anchor={"u": 12862}), ts="2026-11-13", id="e", level="human", actor="user", seq=1)
    _patch(monkeypatch, {k: _row(unk="左王右旦")}, [ev])
    d = []
    out = F.figure_cells("007", text_char_of=lambda key, u=None: "王", described=d)
    assert isinstance(out[k], F.UnkDesc) and str(out[k]) == "左王右旦" and d == [k]


def test_unreadable_event_log_stops_when_list_has_figure_rows(monkeypatch):
    """名单里有图片格／认不出行而事件日志读不到：停下，不当没有事件照导（会把书文真字导成 □，GM4 2090）。"""
    import pytest
    import guji_manager._cv as cv
    _patch(monkeypatch, {"022:146:5:12": _row(unk="无法识别")}, [])

    def boom(log):
        raise FileNotFoundError("events.jsonl")
    monkeypatch.setattr(cv, "iter_events_readonly", boom, raising=False)
    with pytest.raises(F.FigureLogUnreadable):
        F.figure_cells("022", text_char_of=lambda k, u=None: "䴬")


def test_missing_event_log_is_fine_when_book_has_no_figure_rows(monkeypatch):
    """确实没有事件的新书（名单里没这册的图片格行）照常导出，不受上面那条影响。"""
    import guji_manager._cv as cv
    _patch(monkeypatch, {}, [])

    def boom(log):
        raise FileNotFoundError("events.jsonl")
    monkeypatch.setattr(cv, "iter_events_readonly", boom, raising=False)
    assert F.figure_cells("022") == {}


def test_no_prev_char_refused_unless_book_text_confirmed_absent():
    """--no-prev-char 只有确认书文里没有这册（首次出册）才许；已有、或读不出有没有，一律拒绝（GM4 2085）。"""
    import pytest
    from guji_manager.output.guji_format_export import check_no_prev_char as chk
    chk("022", None)                                        # 确认没有：放行
    chk("022", [])
    with pytest.raises(SystemExit):
        chk("022", [{"pages": []}])                         # 已有书文：拒
    with pytest.raises(SystemExit):
        chk("022", None, OSError("读不出"))                  # 读不出有没有：拒
